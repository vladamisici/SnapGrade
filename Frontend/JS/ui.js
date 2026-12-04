/**
 * SnapGrade Frontend UI Controller
 * Gestioneaza randarea dinamica in paginile HTML5:
 * - Meniu responsive mobil + badge coada de verificare
 * - Dashboard (KPI, upload PDF mock, creare test, istoric job-uri)
 * - Coada de verificare OMR (confirmare cu 1 click)
 * - Note & Statistici (filtrare live + Export CSV cu Blob din Lab 5)
 * - Portal Student (raspunsuri vs barem + contestatii)
 */

document.addEventListener("DOMContentLoaded", () => {
  initResponsiveNav();
  updateNavReviewBadge();

  const page = document.body.getAttribute("data-page");
  if (page === "dashboard") initDashboardPage();
  if (page === "review") initReviewQueuePage();
  if (page === "grades") initGradesPage();
  if (page === "student") initStudentPortalPage();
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

function updateNavReviewBadge() {
  const badge = document.getElementById("nav-review-badge");
  if (!badge) return;
  const { pendingReviews } = SnapGradeAPI.getStats();
  badge.textContent = String(pendingReviews);
  badge.style.display = pendingReviews > 0 ? "inline-block" : "none";
}

function showAlert(el, msg, ok = true) {
  if (!el) return;
  el.textContent = msg;
  el.className = `alert-box show ${ok ? "alert-ok" : "alert-err"}`;
}

/* =========================================================
   1. DASHBOARD PAGE
   ========================================================= */
function initDashboardPage() {
  renderDashboard();

  const dropzone = document.getElementById("pdf-dropzone");
  const fileInput = document.getElementById("pdf-file-input");
  const fileLabel = document.getElementById("selected-file-label");
  const uploadForm = document.getElementById("upload-pdf-form");
  const uploadAlert = document.getElementById("upload-alert");

  if (dropzone && fileInput) {
    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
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
      if (fileInput.files?.length) {
        fileLabel.textContent = `Fișier selectat: ${fileInput.files[0].name}`;
      }
    });
  }

  if (uploadForm) {
    uploadForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const quizId = document.getElementById("quiz-select").value;
      const filename = fileInput?.files?.[0]?.name || "lot_scanat_demo.pdf";
      if (!filename.toLowerCase().endsWith(".pdf")) {
        showAlert(uploadAlert, "Te rugăm să selectezi un fișier cu extensia .pdf.", false);
        return;
      }

      // Simulare front-end (colegul de backend va inlocui cu POST /api/upload-pdf)
      const job = SnapGradeAPI.simulatePdfUpload(quizId, filename);
      showAlert(
        uploadAlert,
        `Simulare OMR finalizată (${job.jobId}): ${job.sheetsProcessed} foi procesate din "${filename}", ${job.flaggedForReview} caz trimis în coada de verificare.`,
        true
      );
      if (fileInput) fileInput.value = "";
      if (fileLabel) fileLabel.textContent = "";
      renderDashboard();
      updateNavReviewBadge();
    });
  }

  const quizForm = document.getElementById("create-quiz-form");
  const quizAlert = document.getElementById("quiz-alert");
  if (quizForm) {
    quizForm.addEventListener("submit", (e) => {
      e.preventDefault();
      try {
        const quiz = SnapGradeAPI.addQuiz(
          document.getElementById("quiz-title").value,
          document.getElementById("quiz-course").value,
          document.getElementById("quiz-key").value
        );
        showAlert(quizAlert, `Testul ${quiz.id} a fost adăugat în listă (salvat în localStorage).`, true);
        quizForm.reset();
        renderDashboard();
      } catch (err) {
        showAlert(quizAlert, err.message, false);
      }
    });
  }

  const resetBtn = document.getElementById("reset-demo-btn");
  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      SnapGradeAPI.resetDemo();
      renderDashboard();
      updateNavReviewBadge();
    });
  }
}

function renderDashboard() {
  const state = SnapGradeAPI.getState();
  const stats = SnapGradeAPI.getStats();

  document.getElementById("kpi-quizzes").textContent = stats.totalQuizzes;
  document.getElementById("kpi-submissions").textContent = stats.totalSubmissions;
  document.getElementById("kpi-rejected-note").textContent = `${stats.rejectedCount} respinse cu motiv explicit`;
  document.getElementById("kpi-pending").textContent = stats.pendingReviews;
  document.getElementById("kpi-avg").textContent = stats.avgGrade.toFixed(2);
  document.getElementById("kpi-pass-note").textContent = `Promovabilitate: ${stats.passRate}%`;
  const ctaBtn = document.getElementById("cta-review-count");
  if (ctaBtn) ctaBtn.textContent = stats.pendingReviews;

  const select = document.getElementById("quiz-select");
  if (select) {
    select.innerHTML = state.quizzes
      .map((q) => `<option value="${q.id}">${q.id} — ${q.title} (${q.answerKey.length} întrebări)</option>`)
      .join("");
  }

  const jobsTbody = document.getElementById("recent-jobs-tbody");
  if (jobsTbody) {
    jobsTbody.innerHTML = state.recentJobs
      .map(
        (j) => `
      <tr>
        <td class="mono"><strong>${j.jobId}</strong></td>
        <td>${j.filename}</td>
        <td class="mono">${j.sheetsProcessed}</td>
        <td>
          <span class="badge ${j.flaggedForReview > 0 ? "badge-warn" : "badge-ok"}">${j.flaggedForReview} cazuri</span>
        </td>
        <td class="mono">${j.timestamp}</td>
      </tr>`
      )
      .join("");
  }
}

/* =========================================================
   2. REVIEW QUEUE PAGE (Confirmare cu 1 click)
   ========================================================= */
function initReviewQueuePage() {
  renderReviewQueue();
}

function renderReviewQueue() {
  const state = SnapGradeAPI.getState();
  const pending = state.reviewQueue.filter((r) => !r.resolved);
  const resolved = state.reviewQueue.filter((r) => r.resolved);

  const countPill = document.getElementById("pending-count-pill");
  if (countPill) countPill.textContent = `${pending.length} cazuri în așteptare`;

  const container = document.getElementById("review-list-container");
  if (container) {
    if (!pending.length) {
      container.innerHTML = `
        <section class="card" style="text-align:center;padding:40px 20px;">
          <h2 style="color:var(--ok-text);">✔ Toate lucrările au fost verificate!</h2>
          <p class="card-desc" style="margin-top:8px;">Nu mai există bule incerte în coada de verificare. Poți exporta catalogul CSV.</p>
          <a href="grades.html" class="btn btn-primary">Mergi la Note &amp; Export CSV</a>
        </section>`;
    } else {
      container.innerHTML = pending
        .map((item) => {
          const previewHtml =
            item.question > 0
              ? `
                <p style="font-size:.86rem;font-weight:700;color:var(--sg-navy);">
                  Întrebarea #${item.question} · Barem: <span class="mono">${item.expected}</span>
                </p>
                <div class="bubble-row" aria-label="Grad de umplere bule OMR">
                  ${Object.entries(item.fillRatios)
                    .map(
                      ([opt, ratio]) => `
                    <div class="bubble-cell">
                      <div class="bubble-circle" title="Grad umplere ${Math.round(ratio * 100)}%">
                        <span class="bubble-fill" style="opacity:${ratio};"></span>
                        <span class="bubble-letter" style="color:${ratio > 0.45 ? "#ffffff" : "var(--sg-navy)"};">${opt}</span>
                      </div>
                      <span class="bubble-pct mono">${Math.round(ratio * 100)}%</span>
                    </div>`
                    )
                    .join("")}
                </div>`
              : `
                <div style="padding:20px 10px;text-align:center;color:var(--err-text);background:var(--err-bg);border-radius:8px;">
                  <strong>⚠ Anomalie de foaie întreagă</strong>
                  <p style="font-size:.84rem;margin-top:6px;">${item.reason}</p>
                </div>`;

          const decisionButtons =
            item.question > 0
              ? ["A", "B", "C", "D"]
                  .map(
                    (opt) => `
                  <button type="button" class="btn ${opt === item.detected ? "btn-primary" : "btn-outline"}" data-review-id="${item.id}" data-decision="${opt}">
                    Confirmă ${opt}
                  </button>`
                  )
                  .join("")
              : "";

          return `
            <article class="review-card">
              <div class="omr-preview">
                <div class="omr-preview-header mono">
                  <span>QR: ${item.qrPayload}</span>
                  <span>Pag. ${item.pageNumber}</span>
                </div>
                ${previewHtml}
              </div>
              <div>
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                  <h2 style="font-size:1.1rem;color:var(--sg-navy);">
                    ${item.studentName} <span class="mono" style="font-weight:400;color:var(--text-muted);">(${item.studentId})</span>
                  </h2>
                  <span class="badge ${item.confidence < 0.5 ? "badge-err" : "badge-warn"} mono">
                    Încredere OMR: ${Math.round(item.confidence * 100)}%
                  </span>
                </div>
                <p style="font-size:.9rem;color:var(--text-muted);margin-top:4px;">${item.quizTitle}</p>
                <p style="margin-top:10px;font-size:.92rem;"><strong>Motiv semnalare:</strong> ${item.reason}</p>
                <div class="decision-bar">
                  ${decisionButtons}
                  <button type="button" class="btn btn-danger" data-review-id="${item.id}" data-decision="REJECT">
                    Respinge lucrarea cu motiv
                  </button>
                </div>
              </div>
            </article>`;
        })
        .join("");

      container.querySelectorAll("[data-decision]").forEach((btn) => {
        btn.addEventListener("click", () => {
          SnapGradeAPI.resolveReview(btn.getAttribute("data-review-id"), btn.getAttribute("data-decision"));
          renderReviewQueue();
          updateNavReviewBadge();
        });
      });
    }
  }

  const resolvedSection = document.getElementById("resolved-section");
  const resolvedTbody = document.getElementById("resolved-tbody");
  if (resolvedSection && resolvedTbody) {
    resolvedSection.style.display = resolved.length ? "block" : "none";
    resolvedTbody.innerHTML = resolved
      .map(
        (r) => `
      <tr>
        <td>${r.studentName}</td>
        <td class="mono">${r.question > 0 ? `#${r.question}` : "Foaie întreagă"}</td>
        <td><span class="badge badge-ok mono">${r.resolution}</span></td>
        <td>${r.reason}</td>
      </tr>`
      )
      .join("");
  }
}

/* =========================================================
   3. GRADES & EXPORT CSV PAGE (Lab 5 Blob CSV + Filter)
   ========================================================= */
function initGradesPage() {
  const filterInput = document.getElementById("grades-filter");
  const statusSelect = document.getElementById("grades-status-filter");
  const exportBtn = document.getElementById("export-csv-btn");

  const redraw = () => {
    const state = SnapGradeAPI.getState();
    const stats = SnapGradeAPI.getStats();

    document.getElementById("grades-summary-text").innerHTML =
      `Media sesiunii: <strong class="mono">${stats.avgGrade.toFixed(2)}</strong> · Rată promovare: <strong class="mono">${stats.passRate}%</strong>`;

    const distGrid = document.getElementById("dist-grid");
    distGrid.innerHTML = Object.entries(stats.buckets)
      .map(([label, count]) => {
        const pct = Math.round((count * 100) / Math.max(1, stats.totalSubmissions));
        return `
          <div class="dist-item">
            <div style="display:flex;justify-content:space-between;font-size:.88rem;">
              <strong>Note ${label}</strong>
              <span class="mono">${count} stud.</span>
            </div>
            <div class="dist-bar-track"><div class="dist-bar-fill" style="width:${pct}%;"></div></div>
          </div>`;
      })
      .join("");

    const q = (filterInput?.value || "").trim().toLowerCase();
    const st = statusSelect?.value || "all";
    const filtered = state.submissions.filter((s) => {
      const matchText =
        !q ||
        s.studentName.toLowerCase().includes(q) ||
        s.group.toLowerCase().includes(q) ||
        s.qrPayload.toLowerCase().includes(q);
      const matchStatus = st === "all" || s.status === st;
      return matchText && matchStatus;
    });

    document.getElementById("filter-status-text").textContent =
      `Afișate: ${filtered.length} din ${state.submissions.length} lucrări.`;

    const tbody = document.getElementById("grades-tbody");
    tbody.innerHTML = filtered
      .map((s) => {
        const badge =
          s.status === "evaluat"
            ? '<span class="badge badge-ok">Evaluat</span>'
            : s.status === "necesita_verificare"
              ? '<span class="badge badge-warn">Necesită verificare</span>'
              : `<span class="badge badge-err" title="${s.rejectionReason || ""}">Respins</span>`;
        const gradeCell =
          typeof s.grade === "number"
            ? `<strong style="font-size:1rem;">${s.grade.toFixed(2)}</strong>`
            : '<span style="color:var(--err-text);">N/A</span>';

        return `
          <tr>
            <td><strong>${s.studentName}</strong><br><small class="mono" style="color:var(--text-muted);">${s.studentId}</small></td>
            <td>${s.group}</td>
            <td class="mono" style="font-size:.82rem;">${s.qrPayload}</td>
            <td class="mono">${s.variant}</td>
            <td class="mono">${Math.round(s.avgConfidence * 100)}%</td>
            <td>${badge}</td>
            <td class="mono">${gradeCell}</td>
          </tr>`;
      })
      .join("");
  };

  filterInput?.addEventListener("input", redraw);
  statusSelect?.addEventListener("change", redraw);

  // Export CSV client-side folosind Blob (exact pattern Lab 5)
  exportBtn?.addEventListener("click", () => {
    const { submissions } = SnapGradeAPI.getState();
    if (!submissions.length) return alert("Nu există note de exportat.");

    const header = ["ID Lucrare", "Cod QR", "Student", "Grupa", "Varianta", "Status", "Incredere", "Nota (1-10)"];
    const rows = submissions.map((s) => [
      s.id,
      s.qrPayload,
      s.studentName,
      s.group,
      s.variant,
      s.status,
      `${Math.round(s.avgConfidence * 100)}%`,
      typeof s.grade === "number" ? s.grade.toFixed(2) : "RESPINS",
    ]);

    const csvContent = [header, ...rows]
      .map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","))
      .join("\n");

    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "snapgrade_catalog_note.csv";
    a.click();
    URL.revokeObjectURL(url);
  });

  redraw();
}

/* =========================================================
   4. STUDENT PORTAL PAGE
   ========================================================= */
function initStudentPortalPage() {
  renderStudentPortal();

  const form = document.getElementById("contestation-form");
  const alertBox = document.getElementById("contestation-alert");
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    try {
      const entry = SnapGradeAPI.addContestation({
        submissionId: document.getElementById("cont-submission-id").value,
        studentName: document.getElementById("cont-student-name").value,
        studentEmail: document.getElementById("cont-student-email").value,
        question: document.getElementById("cont-question").value,
        message: document.getElementById("cont-message").value,
      });
      showAlert(alertBox, `Contestația ${entry.id} a fost înregistrată!`, true);
      document.getElementById("cont-message").value = "";
      renderStudentPortal();
    } catch (err) {
      showAlert(alertBox, err.message, false);
    }
  });
}

function renderStudentPortal() {
  const state = SnapGradeAPI.getState();
  const sub = state.submissions.find((s) => s.answers && s.answers.length) || state.submissions[0];
  const quiz = state.quizzes.find((q) => q.id === sub?.quizId) || state.quizzes[0];

  if (sub && quiz) {
    document.getElementById("student-quiz-title").textContent = sub.quizTitle;
    document.getElementById("student-meta").innerHTML =
      `Student: <strong>${sub.studentName}</strong> · QR: <span class="mono">${sub.qrPayload}</span>`;
    document.getElementById("student-grade-value").textContent =
      typeof sub.grade === "number" ? `${sub.grade.toFixed(2)} / 10` : "N/A";
    document.getElementById("cont-submission-id").value = sub.id;

    const tbody = document.getElementById("student-answers-tbody");
    tbody.innerHTML = sub.answers
      .map((a) => {
        const expected = quiz.answerKey[a.question - 1] || "-";
        const chosen = a.confirmed || a.detected;
        const ok = chosen === expected;
        return `
          <tr>
            <td class="mono">Q${a.question}</td>
            <td class="mono"><strong>${chosen}</strong></td>
            <td class="mono">${expected}</td>
            <td class="mono">${Math.round(a.confidence * 100)}%</td>
            <td><span class="badge ${ok ? "badge-ok" : "badge-err"}">${ok ? "Corect" : "Greșit"}</span></td>
          </tr>`;
      })
      .join("");
  }

  const list = document.getElementById("contestations-list");
  if (list) {
    list.innerHTML = state.contestations
      .map(
        (c) => `
      <div style="padding:12px;border:1px solid var(--border-color);border-radius:8px;margin-bottom:10px;background:var(--bg-subtle);">
        <div style="display:flex;justify-content:space-between;font-size:.84rem;">
          <strong>${c.id} · Întrebarea #${c.question}</strong>
          <span class="badge badge-warn">${c.status}</span>
        </div>
        <p style="font-size:.88rem;margin-top:6px;">${c.message}</p>
        <small style="color:var(--text-muted);">${c.studentName} (${c.studentEmail}) · ${c.createdAt}</small>
      </div>`
      )
      .join("");
  }
}
