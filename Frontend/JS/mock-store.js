/**
 * SnapGrade Frontend Store (localStorage — pattern Lab 6)
 *
 * NOTA PENTRU INTEGRAREA CU BACKEND-UL (colegul de echipa):
 * Toate operatiunile sunt centralizate aici. Cand backend-ul FastAPI este gata,
 * inlocuiti metodele din SnapGradeAPI cu apeluri fetch() catre:
 *   - GET  /api/quizzes
 *   - POST /api/quizzes
 *   - POST /api/upload-pdf
 *   - GET  /api/review-queue
 *   - POST /api/review/{review_id}/resolve
 *   - GET  /api/submissions
 *   - GET  /api/export-csv
 *   - POST /api/contestations
 */

const STORAGE_KEY = "snapgrade_frontend_v3";

function computeGrade1To10(answers, answerKey) {
  if (!answerKey || !answerKey.length) return 1.0;
  let correct = 0;
  answerKey.forEach((expected, idx) => {
    const a = answers[idx];
    if (a && (a.confirmed || a.detected) === expected) correct += 1;
  });
  return Number((1 + 9 * (correct / answerKey.length)).toFixed(2));
}

function createInitialState() {
  const key = ["A", "C", "B", "D", "A", "B", "C", "D", "A", "C"];

  const makeAnswers = (choices, lowQ = null, lowFlag = null) =>
    choices.map((ch, idx) => {
      const isLow = lowQ === idx + 1;
      return {
        question: idx + 1,
        detected: ch,
        confirmed: null,
        confidence: isLow ? 0.56 : 0.96,
        flag: isLow ? lowFlag : null,
      };
    });

  const s1 = makeAnswers(["A", "C", "B", "D", "A", "B", "C", "D", "A", "C"]);
  const s2 = makeAnswers(["A", "C", "A", "D", "A", "B", "C", "A", "A", "C"], 3, "incredere_mica");
  const s3 = makeAnswers(["A", "B", "B", "D", "B", "B", "C", "D", "D", "C"], 5, "bula_dubla");
  const s4 = makeAnswers(["A", "C", "B", "A", "A", "B", "C", "D", "A", "B"]);

  return {
    quizzes: [
      {
        id: "TW-2026-T1",
        title: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        course: "Tehnologii Web (ID, Anul III)",
        date: "2026-11-07",
        answerKey: key,
      },
      {
        id: "BD-2026-T2",
        title: "Baze de Date — SQL & Normalizare",
        course: "Baze de Date (Anul II)",
        date: "2026-11-14",
        answerKey: ["B", "A", "D", "C", "B", "A", "C", "D"],
      },
    ],
    submissions: [
      {
        id: "SUB-INIT-01",
        quizId: "TW-2026-T1",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        studentId: "ST-2026-101",
        studentName: "Popescu Andrei",
        group: "ID Anul 3",
        variant: "A",
        qrPayload: "TW-2026-T1|A|ST-2026-101",
        pageNumber: 1,
        status: "evaluat",
        rejectionReason: null,
        avgConfidence: 0.96,
        grade: computeGrade1To10(s1, key),
        answers: s1,
      },
      {
        id: "SUB-INIT-02",
        quizId: "TW-2026-T1",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        studentId: "ST-2026-102",
        studentName: "Marinescu Alexandru",
        group: "ID Anul 3",
        variant: "A",
        qrPayload: "TW-2026-T1|A|ST-2026-102",
        pageNumber: 2,
        status: "necesita_verificare",
        rejectionReason: null,
        avgConfidence: 0.92,
        grade: computeGrade1To10(s2, key),
        answers: s2,
      },
      {
        id: "SUB-INIT-03",
        quizId: "TW-2026-T1",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        studentId: "ST-2026-103",
        studentName: "Radu Cristian",
        group: "Grupa 301",
        variant: "B",
        qrPayload: "TW-2026-T1|B|ST-2026-103",
        pageNumber: 3,
        status: "necesita_verificare",
        rejectionReason: null,
        avgConfidence: 0.91,
        grade: computeGrade1To10(s3, key),
        answers: s3,
      },
      {
        id: "SUB-INIT-04",
        quizId: "TW-2026-T1",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        studentId: "ST-2026-104",
        studentName: "Ionescu Maria",
        group: "Grupa 301",
        variant: "A",
        qrPayload: "TW-2026-T1|A|ST-2026-104",
        pageNumber: 4,
        status: "evaluat",
        rejectionReason: null,
        avgConfidence: 0.95,
        grade: computeGrade1To10(s4, key),
        answers: s4,
      },
      {
        id: "SUB-INIT-05",
        quizId: "TW-2026-T1",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        studentId: "ST-2026-105",
        studentName: "Stoica Mihai",
        group: "Grupa 302",
        variant: "B",
        qrPayload: "TW-2026-T1|B|ST-2026-105",
        pageNumber: 5,
        status: "respins",
        rejectionReason: "Foaie goală / fără bule completate detectate",
        avgConfidence: 0.24,
        grade: null,
        answers: [],
      },
    ],
    reviewQueue: [
      {
        id: "REV-INIT-01",
        submissionId: "SUB-INIT-02",
        studentName: "Marinescu Alexandru",
        studentId: "ST-2026-102",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        qrPayload: "TW-2026-T1|A|ST-2026-102",
        pageNumber: 2,
        question: 3,
        expected: "B",
        detected: "A",
        confidence: 0.58,
        reason: "Scor de încredere sub 85% — marcaj parțial șters pe opțiunea A, umplere ușoară pe B",
        fillRatios: { A: 0.56, B: 0.44, C: 0.05, D: 0.03 },
        resolved: false,
        resolution: null,
      },
      {
        id: "REV-INIT-02",
        submissionId: "SUB-INIT-03",
        studentName: "Radu Cristian",
        studentId: "ST-2026-103",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        qrPayload: "TW-2026-T1|B|ST-2026-103",
        pageNumber: 3,
        question: 5,
        expected: "A",
        detected: "B",
        confidence: 0.51,
        reason: "Bule duble detectate — opțiunile A și B au intensitate apropiată",
        fillRatios: { A: 0.54, B: 0.58, C: 0.04, D: 0.03 },
        resolved: false,
        resolution: null,
      },
      {
        id: "REV-INIT-03",
        submissionId: "SUB-INIT-05",
        studentName: "Stoica Mihai",
        studentId: "ST-2026-105",
        quizTitle: "Tehnologii Web — Test parțial HTML5, CSS3 & HTTP",
        qrPayload: "TW-2026-T1|B|ST-2026-105",
        pageNumber: 5,
        question: 0,
        expected: null,
        detected: null,
        confidence: 0.24,
        reason: "Foaie goală / fără bule completate detectate (lucrare respinsă cu motiv)",
        fillRatios: { A: 0.01, B: 0.02, C: 0.01, D: 0.01 },
        resolved: false,
        resolution: null,
      },
    ],
    recentJobs: [
      {
        jobId: "JOB-INIT01",
        filename: "sesiune_tw_noiembrie.pdf",
        sheetsProcessed: 5,
        flaggedForReview: 3,
        timestamp: "07.11.2026 10:15",
      },
    ],
    contestations: [
      {
        id: "CONT-001",
        submissionId: "SUB-INIT-04",
        studentName: "Ionescu Maria",
        studentEmail: "student.demo@snapgrade.app",
        question: 4,
        message: "Am tăiat opțiunea A și am încercuit clar opțiunea D cu pix negru. Vă rog reverificarea bulei.",
        status: "În analiză",
        createdAt: "07.11.2026 14:20",
      },
    ],
  };
}

const SnapGradeAPI = {
  getState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) return JSON.parse(raw);
    } catch {
      // fallback to initial state
    }
    const init = createInitialState();
    this.saveState(init);
    return init;
  },

  saveState(state) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  },

  resetDemo() {
    const init = createInitialState();
    this.saveState(init);
    return init;
  },

  getStats() {
    const state = this.getState();
    const graded = state.submissions.map((s) => s.grade).filter((g) => typeof g === "number");
    const avgGrade = graded.length ? Number((graded.reduce((a, b) => a + b, 0) / graded.length).toFixed(2)) : 0;
    const passRate = graded.length
      ? Number(((100 * graded.filter((g) => g >= 5).length) / graded.length).toFixed(1))
      : 0;
    const pendingReviews = state.reviewQueue.filter((r) => !r.resolved).length;
    const rejectedCount = state.submissions.filter((s) => s.status === "respins").length;

    const buckets = { "1-4": 0, "5-6": 0, "7-8": 0, "9-10": 0 };
    graded.forEach((g) => {
      if (g < 5) buckets["1-4"] += 1;
      else if (g < 7) buckets["5-6"] += 1;
      else if (g < 9) buckets["7-8"] += 1;
      else buckets["9-10"] += 1;
    });

    return {
      totalQuizzes: state.quizzes.length,
      totalSubmissions: state.submissions.length,
      pendingReviews,
      rejectedCount,
      avgGrade,
      passRate,
      buckets,
    };
  },

  addQuiz(title, course, rawKey) {
    const key = rawKey
      .toUpperCase()
      .split(/[\s,;]+/)
      .filter((x) => ["A", "B", "C", "D"].includes(x));
    if (key.length < 3) {
      throw new Error("Baremul trebuie să conțină cel puțin 3 răspunsuri valide (A, B, C sau D).");
    }
    const state = this.getState();
    const quiz = {
      id: `SG-${String(Date.now()).slice(-4)}`,
      title: title.trim(),
      course: course.trim(),
      date: new Date().toISOString().slice(0, 10),
      answerKey: key,
    };
    state.quizzes.unshift(quiz);
    this.saveState(state);
    return quiz;
  },

  simulatePdfUpload(quizId, filename) {
    const state = this.getState();
    const quiz = state.quizzes.find((q) => q.id === quizId) || state.quizzes[0];
    const now = new Date().toLocaleString("ro-RO", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
    const batchTag = String(Date.now()).slice(-3);

    const newSubs = [
      {
        id: `SUB-${batchTag}-01`,
        quizId: quiz.id,
        quizTitle: quiz.title,
        studentId: "ST-2026-201",
        studentName: "Stan Elena",
        group: "Grupa 302",
        variant: "A",
        qrPayload: `${quiz.id}|A|ST-2026-201`,
        pageNumber: 1,
        status: "evaluat",
        rejectionReason: null,
        avgConfidence: 0.95,
        grade: 9.1,
        answers: quiz.answerKey.map((k, i) => ({ question: i + 1, detected: k, confirmed: null, confidence: 0.95 })),
      },
      {
        id: `SUB-${batchTag}-02`,
        quizId: quiz.id,
        quizTitle: quiz.title,
        studentId: "ST-2026-202",
        studentName: "Munteanu Radu",
        group: "Grupa 303",
        variant: "B",
        qrPayload: `${quiz.id}|B|ST-2026-202`,
        pageNumber: 2,
        status: "necesita_verificare",
        rejectionReason: null,
        avgConfidence: 0.87,
        grade: 7.3,
        answers: quiz.answerKey.map((k, i) => ({
          question: i + 1,
          detected: i === 1 ? "D" : k,
          confirmed: null,
          confidence: i === 1 ? 0.54 : 0.93,
        })),
      },
    ];

    const newReview = {
      id: `REV-${batchTag}-Q2`,
      submissionId: `SUB-${batchTag}-02`,
      studentName: "Munteanu Radu",
      studentId: "ST-2026-202",
      quizTitle: quiz.title,
      qrPayload: `${quiz.id}|B|ST-2026-202`,
      pageNumber: 2,
      question: 2,
      expected: quiz.answerKey[1] || "C",
      detected: "D",
      confidence: 0.54,
      reason: `Marcaj slab detectat din ${filename} — scor de încredere 54%`,
      fillRatios: { A: 0.04, B: 0.06, C: 0.43, D: 0.49 },
      resolved: false,
      resolution: null,
    };

    const job = {
      jobId: `JOB-${batchTag}`,
      filename,
      sheetsProcessed: newSubs.length,
      flaggedForReview: 1,
      timestamp: now,
    };

    state.submissions = [...newSubs, ...state.submissions];
    state.reviewQueue.unshift(newReview);
    state.recentJobs.unshift(job);
    this.saveState(state);
    return job;
  },

  resolveReview(reviewId, decision) {
    const state = this.getState();
    const item = state.reviewQueue.find((r) => r.id === reviewId);
    if (!item) return;

    item.resolved = true;
    item.resolution = decision;

    const sub = state.submissions.find((s) => s.id === item.submissionId);
    if (sub) {
      if (decision === "REJECT" || item.question === 0) {
        sub.status = "respins";
        sub.grade = null;
        sub.rejectionReason = item.reason;
      } else {
        const ans = sub.answers.find((a) => a.question === item.question);
        if (ans) {
          ans.confirmed = decision;
          ans.confidence = 1.0;
        }
        const quiz = state.quizzes.find((q) => q.id === sub.quizId);
        if (quiz) sub.grade = computeGrade1To10(sub.answers, quiz.answerKey);
        const stillPending = state.reviewQueue.some((r) => !r.resolved && r.submissionId === sub.id);
        if (!stillPending) {
          sub.status = "evaluat";
          sub.avgConfidence = 0.97;
        }
      }
    }

    this.saveState(state);
  },

  addContestation(payload) {
    if (!payload.message || payload.message.trim().length < 10) {
      throw new Error("Descrierea contestației trebuie să aibă cel puțin 10 caractere.");
    }
    const state = this.getState();
    const entry = {
      id: `CONT-${String(state.contestations.length + 1).padStart(3, "0")}`,
      submissionId: payload.submissionId,
      studentName: payload.studentName.trim(),
      studentEmail: payload.studentEmail.trim(),
      question: Number(payload.question),
      message: payload.message.trim(),
      status: "În analiză",
      createdAt: new Date().toLocaleString("ro-RO", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      }),
    };
    state.contestations.unshift(entry);
    this.saveState(state);
    return entry;
  },
};
