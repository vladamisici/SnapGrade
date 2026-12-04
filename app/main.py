"""SnapGrade API.  Run: uvicorn app.main:app --reload   (interactive docs at /docs)."""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import get_settings
from .db import init_db
from .deps import optional_user
from .models import User
from .routers import auth, courses, quizzes, results, scans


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

for router in (auth.router, courses.router, quizzes.router, scans.router, results.router):
    app.include_router(router, prefix="/api")


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}


# Pages from the frontend branch: web/templates/*.html (Jinja2) and web/static/*.
# GET /           -> index.html
# GET /p/{name}   -> {name}.html
# Templates receive `request` and `user` (None when not logged in); data comes from /api.
_templates_dir = settings.web_dir / "templates"
_static_dir = settings.web_dir / "static"
if _static_dir.is_dir():
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")
if _templates_dir.is_dir():
    templates = Jinja2Templates(directory=_templates_dir)

    def _render(name: str, request: Request, user: User | None):
        if not (_templates_dir / f"{name}.html").is_file():
            return HTMLResponse("Pagina nu există", status_code=404)
        return templates.TemplateResponse(request, f"{name}.html", {"user": user})

    @app.get("/", include_in_schema=False)
    def index(request: Request, user: User | None = Depends(optional_user)):
        return _render("index", request, user)

    @app.get("/p/{name}", include_in_schema=False)
    def page(name: str, request: Request, user: User | None = Depends(optional_user)):
        if not name.replace("-", "").replace("_", "").isalnum():
            return HTMLResponse("Pagina nu există", status_code=404)
        return _render(name, request, user)
