/**
 * SnapGrade — legatura frontend <-> backend (FastAPI, /api).
 * Inlocuieste mock-store.js: aceleasi pagini, date reale.
 * Autentificarea foloseste cookie-ul setat de /api/auth/login, deci fetch() trimite doar credentials.
 */

const LETTERS = "ABCDEF";

const API = {
  async request(method, path, body) {
    const opts = { method, credentials: "same-origin", headers: {} };
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(`/api${path}`, opts);
    if (res.status === 401 && !document.body.hasAttribute("data-public")) {
      window.location.href = "login.html";
      throw new Error("Autentificare necesară");
    }
    if (res.status === 204) return null;
    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const data = isJson ? await res.json() : await res.text();
    if (!res.ok) throw new Error(errorText(data) || `Eroare ${res.status}`);
    return data;
  },
  get(path) { return this.request("GET", path); },
  post(path, body) { return this.request("POST", path, body); },
  put(path, body) { return this.request("PUT", path, body); },
  del(path) { return this.request("DELETE", path); },
};

function errorText(data) {
  if (!data) return "";
  if (typeof data === "string") return data;
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) {
    return data.detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
  }
  return JSON.stringify(data);
}

/** Escapare HTML pentru orice text venit de la utilizatori (nume, mesaje, titluri). */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function letter(index) {
  return index === null || index === undefined ? "—" : LETTERS[index];
}

function fmtDate(iso) {
  if (!iso) return "";
  // The server stores UTC; SQLite returns it without an offset, PostgreSQL with one.
  const hasZone = /([zZ]|[+-]\d\d:?\d\d)$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`).toLocaleString("ro-RO", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Testul selectat ramane acelasi intre pagini. */
const SelectedQuiz = {
  get() { try { return Number(localStorage.getItem("sg_quiz")) || null; } catch { return null; } },
  set(id) { try { localStorage.setItem("sg_quiz", String(id)); } catch { /* fara localStorage */ } },
};

let CURRENT_USER = null;

async function currentUser() {
  if (!CURRENT_USER) CURRENT_USER = await API.get("/auth/me");
  return CURRENT_USER;
}

/** Pagini de profesor: studentii sunt trimisi in portalul lor. */
async function requireStaff() {
  const user = await currentUser();
  if (user.role === "student") {
    window.location.href = "student_portal.html";
    throw new Error("redirect");
  }
  return user;
}

/** Meniul: badge-ul cozii, link-urile pe roluri si iesirea din cont. */
async function initNav() {
  document.querySelectorAll('.main-nav a[href="login.html"]').forEach((a) => {
    a.addEventListener("click", async (e) => {
      e.preventDefault();
      try { await API.post("/auth/logout"); } catch { /* deja delogat */ }
      window.location.href = "login.html";
    });
  });
  const user = await currentUser();
  if (user.role === "student") {
    document.querySelectorAll(".main-nav a").forEach((a) => {
      const href = a.getAttribute("href");
      if (!["student_portal.html", "assistant.html", "login.html"].includes(href)) a.style.display = "none";
    });
    document.querySelectorAll(".logo-link").forEach((a) => a.setAttribute("href", "student_portal.html"));
    return;
  }
  const badge = document.getElementById("nav-review-badge");
  if (badge) {
    const { kpi } = await API.get("/dashboard");
    badge.textContent = String(kpi.needs_review);
    badge.style.display = kpi.needs_review > 0 ? "inline-block" : "none";
  }
}

/** Completeaza un <select> cu testele profesorului si intoarce id-ul ales. */
function fillQuizSelect(select, quizzes, preferred) {
  if (!select) return null;
  if (!quizzes.length) {
    select.innerHTML = '<option value="">— niciun test încă —</option>';
    return null;
  }
  select.innerHTML = quizzes
    .map((q) => `<option value="${q.id}">${esc(q.title)} · ${esc(q.course)} (${q.num_questions} întrebări)</option>`)
    .join("");
  const wanted = preferred && quizzes.some((q) => q.id === preferred) ? preferred : quizzes[0].id;
  select.value = String(wanted);
  return wanted;
}
