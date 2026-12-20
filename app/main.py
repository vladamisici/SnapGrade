"""SnapGrade API.  Run: uvicorn app.main:app --reload   (interactive docs at /docs)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db import init_db
from .routers import auth, courses, dashboard, quizzes, results, scans


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.secret_key == "change-me-in-production":
        logging.getLogger("snapgrade").warning("SNAPGRADE_SECRET_KEY is the default; set it before any real use")
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(title="SnapGrade API", version="0.1.0", lifespan=lifespan)

settings = get_settings()
if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

for router in (auth.router, courses.router, quizzes.router, scans.router, results.router, dashboard.router):
    app.include_router(router, prefix="/api")


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}


# The frontend (Frontend/: HTML, CSS, JS) is served as static files under /app, so its relative
# links (../CSS/style.css) work unchanged. Pages talk to the API with fetch() and the login cookie.
if settings.frontend_dir.is_dir():
    app.mount("/app", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")

    @app.get("/", include_in_schema=False)
    def index():
        return RedirectResponse("/app/HTML/login.html")
