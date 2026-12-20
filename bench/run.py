"""OMR benchmark.

Synthetic suite (ground truth known exactly):
    python -m bench.run                      # all scenarios
    python -m bench.run --only phone pencil  # scenarios whose name contains a word
    python -m bench.run --sheets 50          # more sheets per scenario

Real scans (the benchmark that counts): print sheets from the app, fill them by hand, scan
them into one PDF, and write the truth as CSV, one row per page in scan order:
    code,q1,q2,...          letters; empty = blank; "AC" = two marks (must go to review)
    python -m bench.run --real scan.pdf truth.csv --questions 40 --options 5

Results are printed and written as JSON to bench/results/ (not committed).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from omr.layout import OPTION_LETTERS

from .metrics import OUTCOMES, Report, evaluate
from .synthetic import Scenario, Truth, build

# Per question. Pencil is chosen per sheet (pencil_sheets), as a student keeps one instrument.
REALISTIC = {"full": 0.85, "partial": 0.04, "blank": 0.06, "erased": 0.02, "double": 0.01, "scribble": 0.02}

SCENARIOS = [
    Scenario("scanner-clean", "scanner 200 dpi, mix realist, 15% foi cu creion", mix=REALISTIC,
             pencil_sheets=0.15, noise=2, seed=1),
    Scenario("scanner-300dpi-jpeg", "scanner 300 dpi salvat JPEG 60", dpi=300, jpeg=60, mix=REALISTIC, noise=3, seed=2),
    Scenario("scanner-100dpi", "scanner la rezolutie mica (100 dpi), JPEG 75", dpi=100, jpeg=75, mix=REALISTIC, noise=3, seed=3),
    Scenario("scanner-skew", "foi bagate stramb: rotatie pana la 6 grade", angle=6, mix=REALISTIC, noise=4, seed=4),
    Scenario("photocopy", "xerox: hartie gri, cerneala decolorata", paper=205, contrast=0.6, mix=REALISTIC, noise=6, seed=5),
    Scenario("dust-fold", "praf pe geamul scanerului + foaie indoita", specks=400, fold=True, mix=REALISTIC, noise=3, seed=6),
    Scenario("thumb-on-marker", "un reper acoperit cu degetul", cover_markers=1, mix=REALISTIC, noise=3, seed=7),
    Scenario("phone", "poza cu telefonul: perspectiva, umbra, JPEG 70", dpi=150, perspective=0.04, shadow=0.35,
             vignette=0.3, blur=0.8, jpeg=70, noise=5, mix=REALISTIC, seed=8),
    Scenario("phone-bad", "telefon in conditii proaste: umbra puternica, miscare", dpi=130, perspective=0.07,
             shadow=0.6, vignette=0.5, motion_blur=5, jpeg=55, noise=8, mix=REALISTIC, seed=9),
    Scenario("pencil-faint", "creion slab pe toata foaia", mix={"pencil": 0.92, "blank": 0.08},
             pencil_ink=(140, 185), noise=4, seed=10),
    Scenario("mixed-instruments", "pix si creion amestecate pe aceeasi foaie (caz rar, dificil)",
             mix={"full": 0.6, "pencil": 0.34, "blank": 0.06}, noise=3, seed=16),
    Scenario("partial-fills", "bule umplute pe jumatate", mix={"partial": 0.9, "blank": 0.1}, noise=3, seed=11),
    Scenario("sloppy-marks", "bifa, X, punct, incercuit in loc de umplut", mix={"check": 0.25, "cross": 0.25,
             "dot": 0.25, "ring": 0.25}, noise=3, seed=12),
    Scenario("erasures", "raspuns sters cu guma si altul umplut", mix={"erased": 0.6, "full": 0.4}, noise=3, seed=13),
    Scenario("doubles-blanks", "multe bule duble si intrebari goale", mix={"double": 0.3, "blank": 0.3, "full": 0.4},
             noise=3, seed=14),
    Scenario("max-sheet", "75 intrebari x 6 optiuni (foaia plina)", questions=75, options=6, mix=REALISTIC,
             noise=3, seed=15),
]
# Every scenario with the realistic mix also has some sheets filled in pencil.
SCENARIOS = [replace(s, pencil_sheets=0.15) if s.mix is REALISTIC else s for s in SCENARIOS]


def print_table(reports: list[Report]) -> None:
    head = f"{'scenariu':22} {'pag':>4} {'resp':>4} {'corect':>7} {'review':>7} {'GRESIT':>7} {'pierdut':>7} {'acur.auto':>9} {'ms/pag':>7}"
    print(head)
    print("-" * len(head))
    for r in reports:
        d = r.to_dict()
        print(f"{r.name:22} {d['pages']:>4} {d['rejected_pages']:>4} "
              f"{100 * d['correct_rate']:>6.2f}% {100 * d['review_rate']:>6.2f}% {100 * d['silent_rate']:>6.2f}% "
              f"{100 * d['lost_rate']:>6.2f}% {100 * d['auto_accuracy']:>8.3f}% {d['ms_per_page']:>7.0f}")


def print_kinds(reports: list[Report]) -> None:
    totals: dict[str, dict[str, int]] = {}
    for r in reports:
        for kind, t in r.by_kind.items():
            row = totals.setdefault(kind, {o: 0 for o in OUTCOMES})
            for o in OUTCOMES:
                row[o] += t.counts[o]
    print(f"\n{'tip de marcaj':14} {'total':>7} {'corect':>7} {'review':>7} {'GRESIT':>7} {'pierdut':>7}")
    for kind, row in sorted(totals.items(), key=lambda kv: -kv[1]["silent"]):
        n = sum(row.values())
        print(f"{kind:14} {n:>7} " + " ".join(f"{100 * row[o] / n:>6.2f}%" for o in OUTCOMES))


def read_truth_csv(path: Path, num_questions: int, num_options: int) -> tuple[list[str], list[list[Truth]]]:
    codes, truths = [], []
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if not row or row[0].strip().lower() == "code":
                continue
            codes.append(row[0].strip())
            cells = [c.strip().upper() for c in row[1:1 + num_questions]]
            cells += [""] * (num_questions - len(cells))
            page = []
            for c in cells:
                opts = tuple(sorted(OPTION_LETTERS.index(ch) for ch in c if ch in OPTION_LETTERS[:num_options]))
                kind = "blank" if not opts else ("full" if len(opts) == 1 else "double")
                page.append(Truth(kind, opts))
            truths.append(page)
    return codes, truths


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only", nargs="*", default=[])
    p.add_argument("--sheets", type=int, default=None)
    p.add_argument("--review-threshold", type=float, default=0.5)
    p.add_argument("--sweep", nargs="+", type=float, metavar="T",
                   help="compare review thresholds on the same scans, e.g. --sweep 0.2 0.3 0.4 0.5")
    p.add_argument("--real", nargs=2, metavar=("SCAN_PDF", "TRUTH_CSV"))
    p.add_argument("--questions", type=int)
    p.add_argument("--options", type=int, default=5)
    p.add_argument("--save-pdfs", action="store_true", help="keep the synthetic scans in bench/results/")
    args = p.parse_args()

    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    reports: list[Report] = []

    if args.sweep:
        built = []
        for sc in SCENARIOS:
            if args.only and not any(w in sc.name for w in args.only):
                continue
            if args.sheets:
                sc = replace(sc, sheets=args.sheets)
            print(f"  {sc.name} ...", file=sys.stderr, flush=True)
            built.append((sc, *build(sc)))
        print(f"\n{'prag':>5} {'intrebari':>9} {'corect':>7} {'review':>7} {'GRESIT':>7} {'pierdut':>7}  review/foaie de 40")
        for t in args.sweep:
            total = {o: 0 for o in OUTCOMES}
            for sc, pdf, codes, truths in built:
                rep = evaluate(sc.name, pdf, codes, truths, sc.questions, sc.options, t)
                for o in OUTCOMES:
                    total[o] += rep.overall.counts[o]
            n = sum(total.values())
            print(f"{t:>5.2f} {n:>9} " + " ".join(f"{100 * total[o] / n:>6.2f}%" for o in OUTCOMES)
                  + f"  {40 * total['review'] / n:>6.2f}")
        return 0

    if args.real:
        if not args.questions:
            p.error("--real needs --questions")
        scan = Path(args.real[0]).read_bytes()
        codes, truths = read_truth_csv(Path(args.real[1]), args.questions, args.options)
        reports.append(evaluate("real", scan, codes, truths, args.questions, args.options, args.review_threshold))
    else:
        for sc in SCENARIOS:
            if args.only and not any(w in sc.name for w in args.only):
                continue
            if args.sheets:
                sc = replace(sc, sheets=args.sheets)
            print(f"  {sc.name}: {sc.description} ...", file=sys.stderr, flush=True)
            pdf, codes, truths = build(sc)
            if args.save_pdfs:
                (out_dir / f"{sc.name}.pdf").write_bytes(pdf)
            reports.append(evaluate(sc.name, pdf, codes, truths, sc.questions, sc.options, args.review_threshold))

    print()
    print_table(reports)
    print_kinds(reports)
    worst = [e for r in reports for e in r.silent_examples]
    if worst:
        print(f"\nprimele erori silentioase (din {sum(r.overall.counts['silent'] for r in reports)}):")
        for r in reports:
            for e in r.silent_examples[:3]:
                print(f"  {r.name}: pag {e['page']} Q{e['question']} {e['kind']} adevar={e['truth']} "
                      f"citit={e['read']} ({e['status']}, incredere {e['confidence']}) umpleri={e['fills']}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"bench-{stamp}.json"
    path.write_text(json.dumps({"review_threshold": args.review_threshold,
                                "reports": [r.to_dict() for r in reports]}, indent=2, ensure_ascii=False))
    print(f"\nrezultate: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
