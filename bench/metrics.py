"""Scoring the reader against ground truth.

Every question ends in exactly one of four outcomes:

  correct  decided automatically and right
  review   sent to the teacher (costs a click, never a wrong grade)
  silent   decided automatically and WRONG: the grade is wrong and nobody is told
  lost     the whole page was rejected (the teacher sees the reason and rescans)

"silent" is the number that matters: it is the error a grader must not make. "review" is the
price paid to keep it low. A double mark must go to review; answering it is a silent error.
"""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from omr import reader

from .synthetic import Truth

OUTCOMES = ("correct", "review", "silent", "lost")


@dataclass
class Tally:
    counts: Counter = field(default_factory=Counter)

    def add(self, outcome: str) -> None:
        self.counts[outcome] += 1

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def rate(self, outcome: str) -> float:
        return self.counts[outcome] / self.total if self.total else 0.0

    @property
    def auto_accuracy(self) -> float:
        """Of the answers decided without a human, the share that were right."""
        auto = self.counts["correct"] + self.counts["silent"]
        return self.counts["correct"] / auto if auto else 1.0


def judge(truth: Truth, q: reader.QuestionReading) -> str:
    if q.needs_review:
        return "review"
    if truth.kind == "double":
        return "silent"
    expected = truth.options[0] if truth.options else None
    return "correct" if q.answer == expected else "silent"


@dataclass
class Report:
    name: str
    pages: int = 0
    rejected: Counter = field(default_factory=Counter)  # reason -> pages
    wrong_code: int = 0
    seconds: float = 0.0
    overall: Tally = field(default_factory=Tally)
    by_kind: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    silent_examples: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        t = self.overall
        return {
            "scenario": self.name,
            "pages": self.pages,
            "questions": t.total,
            "rejected_pages": sum(self.rejected.values()),
            "rejected_reasons": dict(self.rejected),
            "wrong_qr_code": self.wrong_code,
            "ms_per_page": round(1000 * self.seconds / max(self.pages, 1), 1),
            **{f"{o}_rate": round(t.rate(o), 5) for o in OUTCOMES},
            "auto_accuracy": round(t.auto_accuracy, 5),
            "by_kind": {k: {**{o: v.counts[o] for o in OUTCOMES}, "total": v.total}
                        for k, v in sorted(self.by_kind.items())},
            "silent_examples": self.silent_examples[:20],
        }


def evaluate(name: str, scan_pdf: bytes, codes: list[str], truths: list[list[Truth]],
             num_questions: int, num_options: int, review_threshold: float = 0.5,
             scan_dpi: int = reader.SCAN_DPI) -> Report:
    """Run the production reader over a scanned PDF, page by page, as the worker would."""
    rep = Report(name)
    start = time.perf_counter()
    for i, gray in enumerate(reader.pdf_pages(scan_pdf, dpi=scan_dpi)):
        rep.pages += 1
        page_truth = truths[i]
        try:
            reg = reader.register(gray)
            if reg.code is None:
                raise reader.RejectedPage("codul QR nu a putut fi citit")
            if reg.code != codes[i]:
                rep.wrong_code += 1  # would be graded against another student's sheet
                raise reader.RejectedPage("cod QR greșit")
            reading = reader.score(reg.image, num_questions, num_options, review_threshold)
        except reader.RejectedPage as exc:
            rep.rejected[str(exc).split(":")[0]] += 1
            for t in page_truth:
                rep.overall.add("lost")
                rep.by_kind[t.kind].add("lost")
            continue
        for t, q in zip(page_truth, reading.questions):
            outcome = judge(t, q)
            rep.overall.add(outcome)
            rep.by_kind[t.kind].add(outcome)
            if outcome == "silent":
                rep.silent_examples.append({"page": i, "question": q.question + 1, "kind": t.kind,
                                            "truth": list(t.options), "read": q.answer, "status": q.status,
                                            "confidence": q.confidence, "fills": q.fills})
    rep.seconds = time.perf_counter() - start
    return rep
