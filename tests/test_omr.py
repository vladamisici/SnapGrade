import random

import numpy as np
import pytest

from omr import reader
from omr.sheet_pdf import SheetSpec, parse_qr_payload, qr_payload, render_sheets
from omr.simulate import Degrade, fake_scan

Q, O = 40, 5


@pytest.fixture(scope="module")
def sheets():
    specs = [SheetSpec(f"TEST{i:04d}", "Examen Tehnologii Web", "TW 2026", "Ștefan Țăran", "A", Q, O)
             for i in range(2)]
    return render_sheets(specs)


@pytest.fixture(scope="module")
def answers():
    rng = random.Random(7)
    return [[rng.randrange(O) for _ in range(Q)] for _ in range(2)]


def read_all(scan: bytes):
    out = []
    for page in reader.pdf_pages(scan, dpi=150):
        reg = reader.register(page)
        out.append((reg, reader.score(reg.image, Q, O)))
    return out


def test_qr_payload_roundtrip():
    assert parse_qr_payload(qr_payload("ABC123")) == "ABC123"
    assert parse_qr_payload("https://example.com") is None
    assert parse_qr_payload(None) is None


@pytest.mark.parametrize("name,degrade,ink", [
    ("clean", Degrade(), 35),
    ("rotated, noisy, shadowed", Degrade(angle_deg=3.5, noise_sigma=8, shadow=0.35, blur=0.8), 35),
    ("upside down", Degrade(angle_deg=180), 35),
    ("faint pencil", Degrade(angle_deg=-1.5, noise_sigma=5), 140),
    ("one marker covered", Degrade(cover_markers=(2,)), 35),
])
def test_reads_every_answer(sheets, answers, name, degrade, ink):
    scan = fake_scan(sheets, Q, O, answers, dpi=150, ink=ink, degrade_with=degrade, seed=1)
    for i, (reg, reading) in enumerate(read_all(scan)):
        assert reg.code == f"TEST{i:04d}"
        got = [q.answer for q in reading.questions]
        assert got == answers[i], name
        assert not any(q.needs_review for q in reading.questions), name


def test_double_mark_and_blank_are_flagged(sheets):
    marks = [[0] * Q, [1] * Q]
    marks[0][3] = [1, 2]     # two bubbles
    marks[0][5] = None       # left empty
    scan = fake_scan(sheets, Q, O, marks, dpi=150)
    (_, reading), _ = read_all(scan)
    q3, q5 = reading.questions[3], reading.questions[5]
    assert q3.status == "multiple" and q3.answer is None and q3.needs_review
    assert q5.status == "blank" and q5.answer is None and not q5.needs_review


def test_half_erased_mark_goes_to_review(sheets):
    marks = [[0] * Q, [0] * Q]
    scan = fake_scan(sheets, Q, O, marks, dpi=150)
    # Paint a faint second mark (an erasure) over option C of question 10 on page 0.
    pages = list(reader.pdf_pages(scan, dpi=150))
    from omr.simulate import fill_answers, images_to_pdf
    pages[0] = fill_answers(pages[0], Q, O, [None] * 9 + [2], dpi=150, ink=185)
    (_, reading), _ = read_all(images_to_pdf(pages, 150))
    assert reading.questions[9].answer == 0
    assert reading.questions[9].needs_review


def test_two_markers_are_enough_three_missing_is_rejected(sheets, answers):
    scan = fake_scan(sheets, Q, O, answers, dpi=150, degrade_with=Degrade(cover_markers=(0, 2)))
    (reg, reading), _ = read_all(scan)
    assert reg.markers_found == 2 and [q.answer for q in reading.questions] == answers[0]
    scan = fake_scan(sheets, Q, O, answers, dpi=150, degrade_with=Degrade(cover_markers=(0, 1, 2)))
    with pytest.raises(reader.RejectedPage, match="repere lipsă"):
        reader.register(next(reader.pdf_pages(scan, dpi=150)))


def test_circled_bubble_goes_to_review_not_blank(sheets):
    import cv2
    from omr import layout as LL
    from omr.simulate import images_to_pdf
    pages = list(reader.pdf_pages(fake_scan(sheets, Q, O, [[0] * Q] * 2, dpi=150), dpi=150))
    b = LL.bubble_layout(Q, O)[Q - 1][3]  # last question: circle option D instead of filling A
    px = lambda v: int(round(v * 150 / 25.4))
    # Erase the filled A first, then draw a ring around D.
    a = LL.bubble_layout(Q, O)[Q - 1][0]
    cv2.circle(pages[0], (px(a.x), px(a.y)), px(LL.BUBBLE_RADIUS_MM * 0.97), 255, -1)
    cv2.circle(pages[0], (px(a.x), px(a.y)), px(LL.BUBBLE_RADIUS_MM), 0, 1)
    cv2.ellipse(pages[0], (px(b.x), px(b.y)), (px(3.2), px(2.9)), 0, 0, 340, 30, 2)
    (_, reading), _ = read_all(images_to_pdf(pages, 150))
    q = reading.questions[Q - 1]
    assert q.status == "unclear" and q.needs_review


def test_blank_sheet_is_rejected(sheets):
    scan = fake_scan(sheets, Q, O, [[None] * Q] * 2, dpi=150)
    reg = reader.register(next(reader.pdf_pages(scan, dpi=150)))
    with pytest.raises(reader.RejectedPage, match="foaie goală"):
        reader.score(reg.image, Q, O)


def test_threshold_adapts_to_each_sheet():
    pen = np.full((10, 4), 0.04, dtype=np.float32)
    pen[:, 1] = 0.8
    pencil = np.full((10, 4), 0.04, dtype=np.float32)
    pencil[:, 1] = 0.4
    assert reader.sheet_threshold(pencil) < reader.sheet_threshold(pen) or reader.sheet_threshold(pen) == reader.THRESHOLD_MIN
    for fills in (pen, pencil):
        assert [q.answer for q in reader.decide(fills).questions] == [1] * 10
