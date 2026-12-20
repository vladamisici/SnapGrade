/**
 * SnapGrade Frontend UI Controller
 * Gestioneaza randarea dinamica in paginile HTML5, cu date reale din API (api.js):
 * - Meniu responsive mobil + badge coada de verificare
 * - Dashboard (KPI, curs si studenti, teste si foi PDF, upload PDF, istoric job-uri)
 * - Coada de verificare OMR (confirmare cu 1 click, contestatii, pagini respinse)
 * - Note & Statistici (filtrare live, dificultatea intrebarilor, Export CSV)
 * - Portal Student (foaia scanata, raspunsuri vs barem, contestatii)
 */

document.addEventListener("DOMContentLoaded", async () => {
  initResponsiveNav();
  const page = document.body.getAttribute("data-page");
  if (!page) return;
  try {
    await initNav();
    if (page === "dashboard") await initDashboardPage();
    if (page === "review") await initReviewQueuePage();
    if (page === "grades") await initGradesPage();
    if (page === "student") await initStudentPortalPage();
    if (page === "sheet") await initSheetPage();
  } catch (err) {
    if (err.message !== "redirect" && err.message !== "Autentificare necesară") console.error(err);
  }
});

function initResponsiveNav() {
  const navToggle = document.getElementById("nav-toggle");
  const mainNav = document.getElementById("main-nav");
  if (navToggle && mainNav) {
    navToggle.addEventListener("click", () => {
      const expanded = mainNav.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(expanded));
    });
  }
}

function showAlert(el, msg, ok = true) {
  if (!el) return;
  el.textContent = msg;
  el.className = `alert-box show ${ok ? "alert-ok" : "alert-err"}`;
}

function parseKey(raw, numOptions) {
  const allowed = LETTERS.slice(0, numOptions);
  return raw
    .toUpperCase()
    .split(/[\s,;]+/)
    .filter(Boolean)
    .map((x) => {
      if (x.length !== 1 || !allowed.includes(x)) throw new Error(`„${x}” nu este o opțiune validă (${allowed.split("").join(", ")}).`);
      return x;
    });
}

const STATUS_RO = {
  done: '<span class="badge badge-ok">Finalizat</span>',
  processing: '<span class="badge badge-warn">În lucru</span>',
  queued: '<span class="badge badge-neutral">În coadă</span>',
  failed: '<span class="badge badge-err">Eșuat</span>',
};

/* =========================================================
   1. DASHBOARD PAGE
   ========================================================= */
let DASH = null;

async function initDashboardPage() {
  const user = await requireStaff();
  document.getElementById("welcome-text").textContent =
    `Bun venit, ${user.name}. Încarcă PDF-ul scanat al sesiunii, gestionează baremele și monitorizează coada de verificare.`;
  await renderDashboard();

  const dropzone = document.getElementById("pdf-dropzone");
  const fileInput = document.getElementById("pdf-file-input");
  const fileLabel = document.getElementById("selected-file-label");
  if (dropzone && fileInput) {
    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") fileInput.click(); });
    dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("dragover"); });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      if (e.dataTransfer?.files?.length) {
        fileInput.files = e.dataTransfer.files;
        fileLabel.textContent = `Fișier selectat: ${fileInput.files[0].name}`;
      }
    });
    fileInput.addEventListener("change", () => {
      if (fileInput.files?.length) fileLabel.textContent = `Fișier selectat: ${fileInput.files[0].name}`;
    });
  }

  document.getElementById("upload-pdf-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertBox = document.getElementById("upload-alert");
    const quizId = Number(document.getElementById("quiz-select").value);
    const file = fileInput?.files?.[0];
    if (!quizId) return showAlert(alertBox, "Creează mai întâi un test.", false);
    if (!file) return showAlert(alertBox, "Alege fișierul PDF cu lucrările scanate.", false);
    if (!file.name.toLowerCase().endsWith(".pdf")) return showAlert(alertBox, "Te rugăm să selectezi un fișier cu extensia .pdf.", false);

    const btn = document.getElementById("upload-btn");
    btn.disabled = true;
    try {
      SelectedQuiz.set(quizId);
      const form = new FormData();
      form.append("file", file);
      showAlert(alertBox, `Se încarcă „${file.name}”...`, true);
      let batch = await API.post(`/quizzes/${quizId}/scans`, form);
      while (batch.status === "queued" || batch.status === "processing") {
        showAlert(alertBox, `Job #${batch.id}: ${batch.processed_pages} pagini procesate...`, true);
        await new Promise((r) => setTimeout(r, 1000));
        batch = await API.get(`/scans/${batch.id}`);
      }
      if (batch.status === "failed") throw new Error(`Procesarea a eșuat: ${batch.error || "eroare necunoscută"}`);
      const pages = batch.pages || [];
      const count = (s) => pages.filter((p) => p.status === s).length;
      showAlert(alertBox,
        `Job #${batch.id} finalizat: ${pages.length} pagini — ${count("graded")} notate automat, ` +
        `${count("needs_review")} cu răspunsuri de verificat, ${count("rejected")} respinse cu motiv.`, true);
      fileInput.value = "";
      fileLabel.textContent = "";
      await renderDashboard();
      await initNav();
    } catch (err) {
      showAlert(alertBox, err.message, false);
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("create-course-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertBox = document.getElementById("course-alert");
    try {
      const course = await API.post("/courses", {
        name: document.getElementById("course-name").value.trim(),
        code: document.getElementById("course-code").value.trim() || null,
      });
      showAlert(alertBox, `Cursul „${course.name}” a fost creat. Importă acum lista de studenți.`, true);
      e.target.reset();
      await renderDashboard(course.id);
    } catch (err) {
      showAlert(alertBox, err.message, false);
    }
  });

  document.getElementById("import-students-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertBox = document.getElementById("course-alert");
    const courseId = Number(document.getElementById("course-select").value);
    const file = document.getElementById("students-file").files[0];
    if (!courseId) return showAlert(alertBox, "Creează mai întâi un curs.", false);
    if (!file) return showAlert(alertBox, "Alege fișierul CSV.", false);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await API.post(`/courses/${courseId}/students/import`, form);
      const extra = res.errors.length ? ` Erori: ${res.errors.join("; ")}` : "";
      showAlert(alertBox, `${res.added} studenți adăugați, ${res.already_members} existau deja.${extra}`, !res.errors.length);
      e.target.reset();
      await renderDashboard(courseId);
    } catch (err) {
      showAlert(alertBox, err.message, false);
    }
  });

  document.getElementById("create-quiz-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertBox = document.getElementById("quiz-alert");
    try {
      const courseId = Number(document.getElementById("quiz-course").value);
      if (!courseId) throw new Error("Creează mai întâi un curs.");
      const numOptions = Number(document.getElementById("quiz-options").value);
      const keyA = parseKey(document.getElementById("quiz-key").value, numOptions);
      if (keyA.length < 3) throw new Error("Baremul trebuie să conțină cel puțin 3 răspunsuri.");
      const rawB = document.getElementById("quiz-key-b").value.trim();
      const variants = [{ label: "A", answer_key: keyA }];
      if (rawB) {
        const keyB = parseKey(rawB, numOptions);
        if (keyB.length !== keyA.length) throw new Error(`Baremul B are ${keyB.length} răspunsuri, A are ${keyA.length}.`);
        variants.push({ label: "B", answer_key: keyB });
      }
      const quiz = await API.post("/quizzes", {
        course_id: courseId,
        title: document.getElementById("quiz-title").value.trim(),
        num_questions: keyA.length,
        num_options: numOptions,
        variants,
      });
      SelectedQuiz.set(quiz.id);
      showAlert(alertBox, `Testul „${quiz.title}” a fost salvat (${quiz.num_questions} întrebări, ${variants.length} variante). Generează acum foile.`, true);
      e.target.reset();
      await renderDashboard();
    } catch (err) {
      showAlert(alertBox, err.message, false);
    }
  });

  document.getElementById("quiz-select").addEventListener("change", (e) => SelectedQuiz.set(Number(e.target.value)));
}

async function renderDashboard(preferredCourse) {
  DASH = await API.get("/dashboard");
  const { kpi, courses, quizzes, recent_batches: batches } = DASH;

  document.getElementById("kpi-quizzes").textContent = kpi.quizzes;
  document.getElementById("kpi-submissions").textContent = kpi.results;
  document.getElementById("kpi-rejected-note").textContent = `${kpi.rejected_pages} pagini respinse cu motiv explicit`;
  document.getElementById("kpi-pending").textContent = kpi.needs_review;
  document.getElementById("kpi-appeals-note").textContent = `${kpi.open_appeals} contestații deschise`;
  document.getElementById("kpi-avg").textContent = kpi.avg_grade === null ? "—" : kpi.avg_grade.toFixed(2);
  document.getElementById("kpi-pass-note").textContent = kpi.pass_rate === null ? "Încă nicio lucrare notată" : `Promovabilitate: ${kpi.pass_rate}%`;
  document.getElementById("cta-review-count").textContent = kpi.needs_review;

  const courseOptions = courses.length
    ? courses.map((c) => `<option value="${c.id}">${esc(c.name)} (${c.students} studenți)</option>`).join("")
    : '<option value="">— creează un curs —</option>';
  ["course-select", "quiz-course"].forEach((id) => {
    const sel = document.getElementById(id);
    const previous = preferredCourse || Number(sel.value);
    sel.innerHTML = courseOptions;
    if (previous && courses.some((c) => c.id === previous)) sel.value = String(previous);
  });

  fillQuizSelect(document.getElementById("quiz-select"), quizzes, SelectedQuiz.get());

  const tbody = document.getElementById("quizzes-tbody");
  tbody.innerHTML = quizzes.length
    ? quizzes.map((q) => `
      <tr>
        <td><strong>${esc(q.title)}</strong></td>
        <td>${esc(q.course)}</td>
        <td class="mono">${q.num_questions} × ${q.num_options}</td>
        <td class="mono">${q.variants.map((v) => esc(v.label)).join(", ")}</td>
        <td class="mono">${q.students}</td>
        <td class="mono">${q.sheets}</td>
        <td class="mono">${q.results}${q.needs_review ? ` <span class="badge badge-warn">${q.needs_review} de verificat</span>` : ""}</td>
        <td class="mono">${q.avg_grade === null ? "—" : q.avg_grade.toFixed(2)}</td>
        <td style="white-space:nowrap;">
          <button type="button" class="btn btn-outline" data-generate="${q.id}">Generează foi</button>
          ${q.sheets ? `<a class="btn btn-primary" href="/api/quizzes/${q.id}/sheets.pdf" target="_blank" rel="noopener">PDF foi</a>` : ""}
        </td>
      </tr>`).join("")
    : '<tr><td colspan="9" style="text-align:center;color:var(--text-muted);">Niciun test încă. Creează un curs, importă studenții și salvează un barem.</td></tr>';

  tbody.querySelectorAll("[data-generate]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const alertBox = document.getElementById("sheets-alert");
      const quizId = Number(btn.getAttribute("data-generate"));
      try {
        const sheets = await API.post(`/quizzes/${quizId}/sheets`, { mode: "round_robin" });
        showAlert(alertBox, sheets.length
          ? `${sheets.length} foi pregătite (câte una pentru fiecare student). Descarcă PDF-ul și tipărește-l.`
          : "Cursul nu are încă studenți: importă lista mai întâi.", sheets.length > 0);
        await renderDashboard();
      } catch (err) {
        showAlert(alertBox, err.message, false);
      }
    });
  });

  const quizTitle = Object.fromEntries(quizzes.map((q) => [q.id, q.title]));
  document.getElementById("recent-jobs-tbody").innerHTML = batches.length
    ? batches.map((b) => `
      <tr>
        <td class="mono"><strong>#${b.id}</strong></td>
        <td>${esc(b.filename)}<br><small style="color:var(--text-muted);">${esc(quizTitle[b.quiz_id] || "")}</small></td>
        <td>${STATUS_RO[b.status] || esc(b.status)}</td>
        <td class="mono">${b.pages}</td>
        <td><span class="badge ${b.needs_review > 0 ? "badge-warn" : "badge-ok"}">${b.needs_review} lucrări</span></td>
        <td><span class="badge ${b.rejected > 0 ? "badge-err" : "badge-ok"}">${b.rejected}</span></td>
        <td class="mono">${fmtDate(b.created_at)}</td>
      </tr>`).join("")
    : '<tr><td colspan="7" style="text-align:center;color:var(--text-muted);">Niciun PDF încărcat încă.</td></tr>';
}

/* =========================================================
   2. REVIEW QUEUE PAGE (Confirmare cu 1 click)
   ========================================================= */
const REASON = {
  multiple: "Bule duble — două opțiuni completate la aceeași întrebare",
  unclear: "Marcaj în afara bulei (încercuire, bifă sau X) — citirea automată nu e sigură",
  blank: "Posibil răspuns lipsă — o bulă e ușor marcată",
  ok: "Scor de încredere sub prag — marcaj slab sau urme de ștersătură",
};
const resolvedLog = [];
const QUIZ_OPTIONS = {};

async function initReviewQueuePage() {
  await requireStaff();
  const { quizzes } = await API.get("/dashboard");
  quizzes.forEach((q) => { QUIZ_OPTIONS[q.id] = q.num_options; });
  const select = document.getElementById("review-quiz-select");
  const withWork = quizzes.find((q) => q.needs_review > 0);
  const preferred = SelectedQuiz.get() && quizzes.find((q) => q.id === SelectedQuiz.get())?.needs_review
    ? SelectedQuiz.get() : withWork?.id || SelectedQuiz.get();
  const quizId = fillQuizSelect(select, quizzes, preferred);
  select.addEventListener("change", () => {
    SelectedQuiz.set(Number(select.value));
    renderReviewQueue(Number(select.value));
  });
  if (quizId) await renderReviewQueue(quizId);
  else document.getElementById("review-list-container").innerHTML =
    '<section class="card"><p class="card-desc">Niciun test încă. Creează unul din Dashboard.</p></section>';
}

async function renderReviewQueue(quizId) {
  const [items, appeals, rejected] = await Promise.all([
    API.get(`/quizzes/${quizId}/review`),
    API.get(`/quizzes/${quizId}/appeals`),
    API.get(`/quizzes/${quizId}/rejected`),
  ]);

  document.getElementById("pending-count-pill").textContent = `${items.length} cazuri în așteptare`;
  const container = document.getElementById("review-list-container");
  if (!items.length) {
    container.innerHTML = `
      <section class="card" style="text-align:center;padding:40px 20px;">
        <h2 style="color:var(--ok-text);">✔ Toate lucrările au fost verificate!</h2>
        <p class="card-desc" style="margin-top:8px;">Nu mai există răspunsuri incerte la acest test. Poți exporta catalogul CSV.</p>
        <a href="grades.html" class="btn btn-primary">Mergi la Note &amp; Export CSV</a>
      </section>`;
  } else {
    container.innerHTML = items.map((item, idx) => {
      const opts = item.fills.map((ratio, o) => `
        <div class="bubble-cell">
          <div class="bubble-circle" title="Grad umplere ${Math.round(ratio * 100)}%">
            <span class="bubble-fill" style="opacity:${Math.min(1, ratio * 1.25)};"></span>
            <span class="bubble-letter" style="color:${ratio > 0.45 ? "#ffffff" : "var(--sg-navy)"};">${LETTERS[o]}</span>
          </div>
          <span class="bubble-pct mono">${Math.round(ratio * 100)}%</span>
        </div>`).join("");
      const buttons = item.fills.map((_, o) => `
        <button type="button" class="btn ${o === item.detected ? "btn-primary" : "btn-outline"}" data-idx="${idx}" data-answer="${o}">
          Confirmă ${LETTERS[o]}
        </button>`).join("");
      return `
        <article class="review-card">
          <div class="omr-preview">
            <div class="omr-preview-header mono">
              <span>Varianta ${esc(item.variant)}</span>
              <span>Întrebarea #${item.question + 1}</span>
            </div>
            <img src="${item.crop_url}" alt="Rândul întrebării ${item.question + 1} de pe foaia scanată"
                 style="width:100%;image-rendering:auto;border:1px solid var(--border-color);border-radius:6px;background:#fff;margin:6px 0;">
            <div class="bubble-row" aria-label="Grad de umplere bule OMR">${opts}</div>
          </div>
          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
              <h2 style="font-size:1.1rem;color:var(--sg-navy);"><a href="lucrare.html?id=${item.result_id}" title="Vezi toată foaia">${esc(item.student_name)}</a></h2>
              <span class="badge ${item.confidence < 0.25 ? "badge-err" : "badge-warn"} mono">
                Încredere OMR: ${Math.round(item.confidence * 100)}%
              </span>
            </div>
            <p style="font-size:.9rem;color:var(--text-muted);margin-top:4px;">
              Citit automat: <strong class="mono">${letter(item.detected)}</strong>
            </p>
            <p style="margin-top:10px;font-size:.92rem;"><strong>Motiv semnalare:</strong> ${REASON[item.status] || esc(item.status)}</p>
            <div class="decision-bar">
              ${buttons}
              <button type="button" class="btn btn-danger" data-idx="${idx}" data-answer="none">Fără răspuns valid</button>
            </div>
          </div>
        </article>`;
    }).join("");

    container.querySelectorAll("[data-answer]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const item = items[Number(btn.getAttribute("data-idx"))];
        const raw = btn.getAttribute("data-answer");
        const answer = raw === "none" ? null : Number(raw);
        btn.disabled = true;
        try {
          await API.post(`/results/${item.result_id}/review`, { question: item.question, answer });
          resolvedLog.unshift({ name: item.student_name, question: item.question + 1, decision: answer === null ? "Fără răspuns" : LETTERS[answer], reason: REASON[item.status] });
          await renderReviewQueue(quizId);
          await initNav();
        } catch (err) {
          btn.disabled = false;
          alert(err.message);
        }
      });
    });
  }

  renderAppeals(quizId, appeals);

  const rejectedSection = document.getElementById("rejected-section");
  rejectedSection.style.display = rejected.length ? "block" : "none";
  document.getElementById("rejected-tbody").innerHTML = rejected.map((p) => `
    <tr>
      <td class="mono">#${p.batch_id}</td>
      <td class="mono">${p.page_index + 1}</td>
      <td>${esc(p.reject_reason)}</td>
      <td><a href="/api/pages/${p.id}/image.png" target="_blank" rel="noopener">Vezi pagina</a></td>
    </tr>`).join("");

  const resolvedSection = document.getElementById("resolved-section");
  resolvedSection.style.display = resolvedLog.length ? "block" : "none";
  document.getElementById("resolved-tbody").innerHTML = resolvedLog.map((r) => `
    <tr>
      <td>${esc(r.name)}</td>
      <td class="mono">#${r.question}</td>
      <td><span class="badge badge-ok mono">${esc(r.decision)}</span></td>
      <td>${esc(r.reason)}</td>
    </tr>`).join("");
}

function renderAppeals(quizId, appeals) {
  const section = document.getElementById("appeals-section");
  section.style.display = appeals.length ? "block" : "none";
  const box = document.getElementById("appeals-container");
  box.innerHTML = appeals.map((a, idx) => `
    <div style="padding:12px;border:1px solid var(--border-color);border-radius:8px;margin-bottom:10px;background:var(--bg-subtle);">
      <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:.88rem;">
        <strong>${esc(a.student_name)} · Întrebarea #${a.question + 1}</strong>
        <span class="mono" style="color:var(--text-muted);">${fmtDate(a.created_at)}</span>
      </div>
      <p style="font-size:.9rem;margin:6px 0;">${esc(a.message)}</p>
      <p style="font-size:.84rem;margin:6px 0;">
        <a href="/api/results/${a.result_id}/questions/${a.question}/crop.png" target="_blank" rel="noopener">Vezi întrebarea pe foaia scanată</a>
      </p>
      <div class="form-group" style="margin:8px 0;">
        <label for="appeal-resp-${idx}">Răspuns către student</label>
        <input type="text" id="appeal-resp-${idx}" placeholder="ex: Corect, se vede pe lucrare.">
      </div>
      <div class="decision-bar">
        <span style="font-size:.85rem;align-self:center;">Acceptă și înregistrează:</span>
        ${LETTERS.slice(0, QUIZ_OPTIONS[quizId] || 4).split("").map((L, o) => `<button type="button" class="btn btn-outline" data-appeal="${idx}" data-accept="${o}">${L}</button>`).join("")}
        <button type="button" class="btn btn-primary" data-appeal="${idx}" data-accept="keep">Acceptă fără schimbare</button>
        <button type="button" class="btn btn-danger" data-appeal="${idx}" data-accept="reject">Respinge</button>
      </div>
    </div>`).join("");

  box.querySelectorAll("[data-appeal]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.getAttribute("data-appeal"));
      const a = appeals[idx];
      const choice = btn.getAttribute("data-accept");
      const body = { accept: choice !== "reject", response: document.getElementById(`appeal-resp-${idx}`).value.trim() };
      if (!["keep", "reject"].includes(choice)) body.answer = Number(choice);
      try {
        await API.post(`/appeals/${a.id}/resolve`, body);
        await renderReviewQueue(quizId);
      } catch (err) {
        alert(err.message);
      }
    });
  });
}

/* =========================================================
   3. GRADES & EXPORT CSV PAGE
   ========================================================= */
async function initGradesPage() {
  await requireStaff();
  const { quizzes } = await API.get("/dashboard");
  const select = document.getElementById("grades-quiz-select");
  const filterInput = document.getElementById("grades-filter");
  const statusSelect = document.getElementById("grades-status-filter");
  const exportBtn = document.getElementById("export-csv-btn");
  let results = [];

  const redrawTable = () => {
    const q = (filterInput?.value || "").trim().toLowerCase();
    const st = statusSelect?.value || "all";
    const status = { graded: "evaluat", needs_review: "necesita_verificare" };
    const filtered = results.filter((s) => {
      const matchText = !q || s.student_name.toLowerCase().includes(q) || s.student_email.toLowerCase().includes(q) ||
        s.sheet_code.toLowerCase().includes(q);
      return matchText && (st === "all" || status[s.status] === st);
    });
    document.getElementById("filter-status-text").textContent = `Afișate: ${filtered.length} din ${results.length} lucrări.`;
    document.getElementById("grades-tbody").innerHTML = filtered.map((s) => {
      const badge = s.status === "graded"
        ? '<span class="badge badge-ok">Evaluat</span>'
        : '<span class="badge badge-warn">Necesită verificare</span>';
      return `
        <tr>
          <td><a href="lucrare.html?id=${s.id}"><strong>${esc(s.student_name)}</strong></a><br><small class="mono" style="color:var(--text-muted);">${s.score} / ${s.max_score} p · <a href="lucrare.html?id=${s.id}">vezi foaia</a></small></td>
          <td>${esc(s.student_email)}</td>
          <td class="mono" style="font-size:.82rem;">${esc(s.sheet_code)}</td>
          <td class="mono">${esc(s.variant)}</td>
          <td class="mono">${Math.round(s.avg_confidence * 100)}%</td>
          <td>${badge}</td>
          <td class="mono"><strong style="font-size:1rem;">${s.grade.toFixed(2)}</strong></td>
        </tr>`;
    }).join("");
  };

  const load = async (quizId) => {
    if (!quizId) {
      document.getElementById("grades-summary-text").textContent = "Niciun test încă.";
      return;
    }
    exportBtn.href = `/api/quizzes/${quizId}/export.csv`;
    const [res, stats] = await Promise.all([API.get(`/quizzes/${quizId}/results`), API.get(`/quizzes/${quizId}/stats`)]);
    results = res;
    const grades = results.map((r) => r.grade);
    const pass = grades.length ? (100 * grades.filter((g) => g >= 5).length / grades.length).toFixed(1) : "0";
    document.getElementById("grades-summary-text").innerHTML = stats.count
      ? `Media: <strong class="mono">${stats.mean_grade.toFixed(2)}</strong> · Mediana: <strong class="mono">${stats.median_grade.toFixed(2)}</strong> · Rată promovare: <strong class="mono">${pass}%</strong> · ${stats.needs_review} lucrări încă de verificat`
      : "Încă nicio lucrare notată la acest test.";

    const buckets = { "1-4": 0, "5-6": 0, "7-8": 0, "9-10": 0 };
    grades.forEach((g) => { buckets[g < 5 ? "1-4" : g < 7 ? "5-6" : g < 9 ? "7-8" : "9-10"] += 1; });
    document.getElementById("dist-grid").innerHTML = Object.entries(buckets).map(([label, count]) => `
      <div class="dist-item">
        <div style="display:flex;justify-content:space-between;font-size:.88rem;">
          <strong>Note ${label}</strong><span class="mono">${count} stud.</span>
        </div>
        <div class="dist-bar-track"><div class="dist-bar-fill" style="width:${Math.round((count * 100) / Math.max(1, grades.length))}%;"></div></div>
      </div>`).join("");

    document.getElementById("questions-grid").innerHTML = stats.questions.map((qs) => `
      <div class="dist-item">
        <div style="display:flex;justify-content:space-between;font-size:.88rem;">
          <strong>Întrebarea ${qs.question + 1}</strong>
          <span class="mono">${Math.round(qs.correct_rate * 100)}% corect${qs.blank_rate ? ` · ${Math.round(qs.blank_rate * 100)}% gol` : ""}</span>
        </div>
        <div class="dist-bar-track"><div class="dist-bar-fill" style="width:${Math.round(qs.correct_rate * 100)}%;"></div></div>
      </div>`).join("");
    redrawTable();
  };

  const quizId = fillQuizSelect(select, quizzes, SelectedQuiz.get());
  select.addEventListener("change", () => { SelectedQuiz.set(Number(select.value)); load(Number(select.value)); });
  filterInput?.addEventListener("input", redrawTable);
  statusSelect?.addEventListener("change", redrawTable);
  exportBtn.addEventListener("click", (e) => { if (!results.length) { e.preventDefault(); alert("Nu există note de exportat."); } });
  await load(quizId);
}

/* =========================================================
   4. STUDENT PORTAL PAGE
   ========================================================= */
const APPEAL_STATUS = {
  open: '<span class="badge badge-warn">În analiză</span>',
  accepted: '<span class="badge badge-ok">Acceptată</span>',
  rejected: '<span class="badge badge-err">Respinsă</span>',
};

async function initStudentPortalPage() {
  const user = await currentUser();
  const results = await API.get("/me/results");
  const empty = document.getElementById("student-empty");
  if (!results.length) {
    document.getElementById("student-content").style.display = "none";
    empty.style.display = "block";
    empty.innerHTML = user.role === "student"
      ? '<h2 class="card-title">Încă nu ai lucrări corectate</h2><p class="card-desc">Lucrarea apare aici după ce profesorul încarcă scanările.</p>'
      : '<h2 class="card-title">Portalul este pentru studenți</h2><p class="card-desc">Autentifică-te cu un cont de student ca să vezi lucrarea, nota și contestațiile.</p>';
    return;
  }

  document.getElementById("cont-student-name").value = user.name;
  document.getElementById("cont-student-email").value = user.email;

  const select = document.getElementById("student-result-select");
  if (results.length > 1) {
    document.getElementById("student-select-card").style.display = "block";
    select.innerHTML = results.map((r) => `<option value="${r.id}">${esc(r.quiz_title)} — nota ${r.grade.toFixed(2)}</option>`).join("");
    select.addEventListener("change", () => renderStudentResult(Number(select.value)));
  }

  document.getElementById("contestation-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertBox = document.getElementById("contestation-alert");
    const resultId = Number(document.getElementById("cont-submission-id").value);
    const question = Number(document.getElementById("cont-question").value);
    const message = document.getElementById("cont-message").value.trim();
    if (message.length < 10) return showAlert(alertBox, "Descrierea contestației trebuie să aibă cel puțin 10 caractere.", false);
    try {
      await API.post(`/results/${resultId}/appeals`, { question: question - 1, message });
      showAlert(alertBox, `Contestația pentru întrebarea #${question} a fost înregistrată!`, true);
      document.getElementById("cont-message").value = "";
      await renderStudentResult(resultId);
    } catch (err) {
      showAlert(alertBox, err.message, false);
    }
  });

  await renderStudentResult(results[0].id);
}

async function renderStudentResult(resultId) {
  const [r, appeals] = await Promise.all([API.get(`/results/${resultId}`), API.get(`/results/${resultId}/appeals`)]);
  document.getElementById("cont-submission-id").value = r.id;
  document.getElementById("cont-question").max = String(r.num_questions);
  document.getElementById("student-quiz-title").textContent = r.quiz_title;
  document.getElementById("student-meta").innerHTML =
    `Student: <strong>${esc(r.student_name)}</strong> · Varianta <span class="mono">${esc(r.variant)}</span> · Cod foaie <span class="mono">${esc(r.sheet_code)}</span>` +
    (r.status === "needs_review" ? ' · <span class="badge badge-warn">în verificare la profesor</span>' : "");
  const grade = document.getElementById("student-grade-value");
  grade.textContent = `${r.grade.toFixed(2)} / 10`;
  grade.style.color = r.grade >= 5 ? "var(--ok-text)" : "var(--err-text)";

  const img = document.getElementById("student-sheet-img");
  const link = document.getElementById("student-sheet-link");
  img.src = `/api/results/${r.id}/image.png`;
  link.href = `lucrare.html?id=${r.id}`;

  document.getElementById("student-answers-tbody").innerHTML = r.answers.map((a, i) => {
    const expected = r.answer_key[i];
    return `
      <tr>
        <td class="mono">Q${i + 1}</td>
        <td class="mono"><strong>${letter(a.answer)}</strong>${a.reviewed_by || (a.answer !== a.detected) ? ' <small title="Confirmat de profesor">✔</small>' : ""}</td>
        <td class="mono">${letter(expected)}</td>
        <td class="mono">${Math.round(a.confidence * 100)}%</td>
        <td><span class="badge ${a.correct ? "badge-ok" : "badge-err"}">${a.correct ? "Corect" : a.needs_review ? "În verificare" : "Greșit"}</span></td>
      </tr>`;
  }).join("");

  document.getElementById("contestations-list").innerHTML = appeals.length
    ? appeals.map((c) => `
      <div style="padding:12px;border:1px solid var(--border-color);border-radius:8px;margin-bottom:10px;background:var(--bg-subtle);">
        <div style="display:flex;justify-content:space-between;font-size:.84rem;">
          <strong>Întrebarea #${c.question + 1}</strong>
          ${APPEAL_STATUS[c.status] || esc(c.status)}
        </div>
        <p style="font-size:.88rem;margin-top:6px;">${esc(c.message)}</p>
        ${c.response ? `<p style="font-size:.86rem;margin-top:6px;"><strong>Răspuns profesor:</strong> ${esc(c.response)}</p>` : ""}
        <small style="color:var(--text-muted);">${fmtDate(c.created_at)}</small>
      </div>`).join("")
    : '<p style="font-size:.88rem;color:var(--text-muted);">Nu ai depus nicio contestație pentru această lucrare.</p>';
}

/* =========================================================
   5. LUCRARE (foaia unui student, cu raspunsurile desenate peste)
   ========================================================= */
const SHEET_COLORS = { correct: "#16a34a", wrong: "#dc2626", review: "#d97706" };

async function initSheetPage() {
  const user = await currentUser();
  const resultId = Number(new URLSearchParams(location.search).get("id"));
  const back = document.getElementById("back-link");
  if (user.role === "student") {
    back.href = "student_portal.html";
    back.textContent = "← Înapoi la portal";
  }
  if (!resultId) {
    document.getElementById("sheet-title").textContent = "Lucrare inexistentă";
    return;
  }
  await renderSheet(resultId);
}

function answerState(a, key) {
  const reviewed = a.reviewed_by !== null && a.reviewed_by !== undefined;
  if (a.needs_review) return { kind: "review", label: "În verificare", badge: "badge-warn" };
  if (reviewed) return { kind: "review", label: a.correct ? "Corect (corectat de profesor)" : "Greșit (corectat de profesor)", badge: a.correct ? "badge-ok" : "badge-err" };
  if (a.answer === null) return { kind: "wrong", label: "Fără răspuns", badge: "badge-err" };
  return a.correct ? { kind: "correct", label: "Corect", badge: "badge-ok" } : { kind: "wrong", label: "Greșit", badge: "badge-err" };
}

async function renderSheet(resultId) {
  const [r, geo] = await Promise.all([API.get(`/results/${resultId}`), API.get(`/results/${resultId}/layout`)]);

  document.getElementById("sheet-title").textContent = r.student_name;
  document.getElementById("sheet-meta").innerHTML =
    `${esc(r.quiz_title)} · Varianta <span class="mono">${esc(r.variant)}</span> · Cod foaie <span class="mono">${esc(r.sheet_code)}</span> · ${esc(r.student_email)}`;
  const grade = document.getElementById("sheet-grade");
  grade.textContent = r.grade.toFixed(2);
  grade.style.color = r.grade >= 5 ? "var(--ok-text)" : "var(--err-text)";
  document.getElementById("sheet-score").textContent = `${r.score} / ${r.max_score} puncte`;

  const states = r.answers.map((a, i) => answerState(a, r.answer_key[i]));
  const count = (f) => r.answers.filter(f).length;
  document.getElementById("sheet-stats").innerHTML = [
    `<span class="badge badge-ok">${count((a) => a.correct)} corecte</span>`,
    `<span class="badge badge-err">${count((a) => !a.correct && a.answer !== null)} greșite</span>`,
    `<span class="badge badge-neutral">${count((a) => a.answer === null)} fără răspuns</span>`,
    `<span class="badge badge-warn">${count((a) => a.needs_review || (a.reviewed_by !== null && a.reviewed_by !== undefined))} verificate / de verificat</span>`,
    `<span class="badge ${r.status === "graded" ? "badge-ok" : "badge-warn"}">${r.status === "graded" ? "Notată" : "În verificare"}</span>`,
  ].join("");

  const img = document.getElementById("sheet-img");
  if (geo.has_image) img.src = `/api/results/${resultId}/image.png`;

  // Overlay in millimetres: the aligned scan is exactly one A4 page.
  const svg = document.getElementById("sheet-overlay");
  svg.setAttribute("viewBox", `0 0 ${geo.page_w_mm} ${geo.page_h_mm}`);
  const R = geo.bubble_radius_mm + 0.9;
  svg.innerHTML = r.answers.map((a, i) => {
    const key = r.answer_key[i];
    const color = SHEET_COLORS[states[i].kind];
    const parts = [];
    if (a.needs_review) {  // the whole row is still waiting for the teacher
      const first = geo.bubbles[i][0];
      const last = geo.bubbles[i][geo.bubbles[i].length - 1];
      parts.push(`<rect class="mark" x="${first.x - R - 0.6}" y="${first.y - R - 0.5}" width="${last.x - first.x + 2 * R + 1.2}" height="${2 * R + 1}" rx="1.5" fill="${SHEET_COLORS.review}" fill-opacity="0.10" stroke="${SHEET_COLORS.review}" stroke-width="0.6" stroke-dasharray="1.2 0.8"/>`);
    }
    if (a.answer !== null) {
      const b = geo.bubbles[i][a.answer];
      parts.push(`<circle class="mark" cx="${b.x}" cy="${b.y}" r="${R}" fill="${color}" fill-opacity="0.12" stroke="${color}" stroke-width="0.7"/>`);
    }
    if (a.answer !== key) {
      const k = geo.bubbles[i][key];
      parts.push(`<circle class="mark" cx="${k.x}" cy="${k.y}" r="${R}" fill="none" stroke="${SHEET_COLORS.correct}" stroke-width="0.5" stroke-dasharray="1 0.8"/>`);
    }
    const tip = `Întrebarea ${i + 1}: citit ${letter(a.detected)}, final ${letter(a.answer)}, barem ${letter(key)}, încredere ${Math.round(a.confidence * 100)}%`;
    return `<g id="q-mark-${i}"><title>${esc(tip)}</title>${parts.join("")}</g>`;
  }).join("");

  const canEdit = geo.can_edit;
  document.getElementById("override-head").style.display = canEdit ? "" : "none";
  if (canEdit) document.getElementById("answers-desc").textContent =
    "„Citit” este ce a detectat OMR-ul; „Final” este răspunsul care se notează. Poți corecta orice răspuns din ultima coloană; nota se recalculează imediat.";

  const tbody = document.getElementById("answers-tbody");
  tbody.innerHTML = r.answers.map((a, i) => {
    const s = states[i];
    const options = ['<option value="none">— gol —</option>']
      .concat(Array.from({ length: r.num_options }, (_, o) => `<option value="${o}"${a.answer === o ? " selected" : ""}>${LETTERS[o]}</option>`));
    if (a.answer === null) options[0] = '<option value="none" selected>— gol —</option>';
    return `
      <tr data-q="${i}">
        <td class="mono">Q${i + 1}</td>
        <td class="mono">${letter(a.detected)}</td>
        <td class="mono"><strong>${letter(a.answer)}</strong></td>
        <td class="mono">${letter(r.answer_key[i])}</td>
        <td class="mono">${Math.round(a.confidence * 100)}%</td>
        <td><span class="badge ${s.badge}">${s.label}</span></td>
        ${canEdit ? `<td><select class="override" data-q="${i}" aria-label="Corectează întrebarea ${i + 1}">${options.join("")}</select></td>` : ""}
      </tr>`;
  }).join("");

  tbody.querySelectorAll("tr").forEach((tr) => {
    const g = () => document.getElementById(`q-mark-${tr.dataset.q}`);
    tr.addEventListener("mouseenter", () => { tr.classList.add("hl"); g()?.classList.add("hl"); });
    tr.addEventListener("mouseleave", () => { tr.classList.remove("hl"); g()?.classList.remove("hl"); });
  });

  tbody.querySelectorAll("select.override").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const question = Number(sel.dataset.q);
      const answer = sel.value === "none" ? null : Number(sel.value);
      const alertBox = document.getElementById("sheet-alert");
      try {
        await API.post(`/results/${resultId}/review`, { question, answer });
        showAlert(alertBox, `Întrebarea ${question + 1} a fost setată la ${letter(answer)}. Nota a fost recalculată.`, true);
        await renderSheet(resultId);
        await initNav();
      } catch (err) {
        showAlert(alertBox, err.message, false);
      }
    });
  });
}
