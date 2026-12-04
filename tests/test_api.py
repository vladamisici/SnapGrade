import csv
import io

from omr.simulate import fake_scan

Q, O = 10, 4
KEY_A = ["A", "B", "C", "D", "A", "B", "C", "D", "A", "B"]
KEY_B = ["D", "C", "B", "A", "D", "C", "B", "A", "D", "C"]


def auth(client, email, role="student", name=None):
    r = client.post("/api/auth/register", json={"email": email, "name": name or email.split("@")[0],
                                                "password": "parola-buna-1", "role": role})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def setup_quiz(client):
    prof = auth(client, "prof@uvt.ro", "teacher", "Prof. Popescu")
    course = client.post("/api/courses", json={"name": "Tehnologii Web", "code": "TW"}, headers=prof).json()
    csv_text = "email,name\nana@e-uvt.ro,Ana Ionescu\nbogdan@e-uvt.ro,Bogdan Pop\ncristi@e-uvt.ro,Cristi Șerban\n"
    r = client.post(f"/api/courses/{course['id']}/students/import", headers=prof,
                    files={"file": ("studenti.csv", csv_text, "text/csv")})
    assert r.json() == {"added": 3, "already_members": 0, "errors": []}
    quiz = client.post("/api/quizzes", headers=prof, json={
        "course_id": course["id"], "title": "Test 1", "num_questions": Q, "num_options": O,
        "variants": [{"label": "A", "answer_key": KEY_A}, {"label": "B", "answer_key": KEY_B}],
    })
    assert quiz.status_code == 201, quiz.text
    return prof, course, quiz.json()


def letters_to_idx(key):
    return ["ABCDEF".index(k) for k in key]


def test_full_flow(client):
    prof, course, quiz = setup_quiz(client)
    qid = quiz["id"]

    sheets = client.post(f"/api/quizzes/{qid}/sheets", headers=prof, json={"mode": "round_robin"}).json()
    assert [s["student_name"] for s in sheets] == ["Ana Ionescu", "Bogdan Pop", "Cristi Șerban"]
    assert [s["variant"] for s in sheets] == ["A", "B", "A"]

    pdf = client.get(f"/api/quizzes/{qid}/sheets.pdf", headers=prof)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Ana: all right. Bogdan: 3 wrong, Q7 double-marked. Cristi: blank sheet (rejected).
    ana = letters_to_idx(KEY_A)
    bogdan = letters_to_idx(KEY_B)
    bogdan[0], bogdan[1], bogdan[2] = (bogdan[0] + 1) % O, (bogdan[1] + 1) % O, (bogdan[2] + 1) % O
    bogdan[6] = [0, 1]
    cristi = [None] * Q
    scan = fake_scan(pdf.content, Q, O, [ana, bogdan, cristi], dpi=150)

    up = client.post(f"/api/quizzes/{qid}/scans", headers=prof, files={"file": ("scan.pdf", scan, "application/pdf")})
    assert up.status_code == 202, up.text
    batch = client.get(f"/api/scans/{up.json()['id']}", headers=prof).json()
    assert batch["status"] == "done" and batch["page_count"] == 3
    assert [p["status"] for p in batch["pages"]] == ["graded", "needs_review", "rejected"]
    assert "foaie goală" in batch["pages"][2]["reject_reason"]

    results = {r["student_name"]: r for r in client.get(f"/api/quizzes/{qid}/results", headers=prof).json()}
    assert results["Ana Ionescu"]["score"] == 10 and results["Ana Ionescu"]["grade"] == 10.0
    assert results["Bogdan Pop"]["score"] == 6 and results["Bogdan Pop"]["status"] == "needs_review"

    queue = client.get(f"/api/quizzes/{qid}/review", headers=prof).json()
    assert [(i["student_name"], i["question"], i["status"]) for i in queue] == [("Bogdan Pop", 6, "multiple")]
    crop = client.get(queue[0]["crop_url"], headers=prof)
    assert crop.status_code == 200 and crop.headers["content-type"] == "image/png"

    # The teacher decides the double mark counts as the correct answer (B for variant B, Q7).
    bid = results["Bogdan Pop"]["id"]
    r = client.post(f"/api/results/{bid}/review", headers=prof, json={"question": 6, "answer": "B"})
    assert r.json()["status"] == "graded" and r.json()["score"] == 7
    assert client.get(f"/api/quizzes/{qid}/review", headers=prof).json() == []

    # Rescanning the same page is refused, not double-counted.
    again = client.post(f"/api/quizzes/{qid}/scans", headers=prof,
                        files={"file": ("scan.pdf", scan, "application/pdf")}).json()
    pages = client.get(f"/api/scans/{again['id']}", headers=prof).json()["pages"]
    assert all(p["status"] == "rejected" for p in pages)
    assert "deja scanată" in pages[0]["reject_reason"]

    # Student portal and appeal.
    student = auth(client, "bogdan@e-uvt.ro")  # claims the imported account
    mine = client.get("/api/me/results", headers=student).json()
    assert [m["id"] for m in mine] == [bid]
    detail = client.get(f"/api/results/{bid}", headers=student).json()
    assert detail["answers"][0]["correct"] is False
    assert client.get(f"/api/results/{results['Ana Ionescu']['id']}", headers=student).status_code == 403
    appeal = client.post(f"/api/results/{bid}/appeals", headers=student,
                         json={"question": 0, "message": "Am bifat D, nu A."}).json()
    open_appeals = client.get(f"/api/quizzes/{qid}/appeals", headers=prof).json()
    assert [a["id"] for a in open_appeals] == [appeal["id"]]
    resolved = client.post(f"/api/appeals/{appeal['id']}/resolve", headers=prof,
                           json={"accept": True, "response": "Corect, se vede pe lucrare.", "answer": "D"}).json()
    assert resolved["status"] == "accepted"
    assert client.get(f"/api/results/{bid}", headers=student).json()["score"] == 8

    # Wrong key fixed afterwards: every result on that variant is recomputed.
    variant_a = next(v for v in quiz["variants"] if v["label"] == "A")
    fixed = list(KEY_A)
    fixed[9] = "C"
    assert client.put(f"/api/variants/{variant_a['id']}/key", headers=prof, json={"answer_key": fixed}).status_code == 200
    ana_after = client.get(f"/api/results/{results['Ana Ionescu']['id']}", headers=prof).json()
    assert ana_after["score"] == 9

    stats = client.get(f"/api/quizzes/{qid}/stats", headers=prof).json()
    assert stats["count"] == 2 and stats["needs_review"] == 0
    assert [r["name"] for r in stats["ranking"]] == ["Ana Ionescu", "Bogdan Pop"]

    export = client.get(f"/api/quizzes/{qid}/export.csv", headers=prof)
    rows = list(csv.reader(io.StringIO(export.content.decode("utf-8-sig"))))
    assert rows[0][:6] == ["email", "nume", "varianta", "punctaj", "punctaj_maxim", "nota"]
    assert {r[1] for r in rows[1:]} == {"Ana Ionescu", "Bogdan Pop"}

    rejected = client.get(f"/api/quizzes/{qid}/rejected", headers=prof).json()
    assert len(rejected) == 4
    assert client.get(f"/api/pages/{rejected[0]['id']}/image.png", headers=prof).status_code == 200


def test_permissions(client):
    prof, course, quiz = setup_quiz(client)
    student = auth(client, "ana@e-uvt.ro")
    assert client.get(f"/api/quizzes/{quiz['id']}", headers=student).status_code == 403
    assert client.post("/api/courses", json={"name": "X"}, headers=student).status_code == 403
    client.cookies.clear()  # the test client keeps the login cookie; drop it to be anonymous
    assert client.get("/api/auth/me").status_code == 401
    tutor = auth(client, "tutor@uvt.ro", "tutor")
    assert client.post(f"/api/courses/{course['id']}/members", headers=prof,
                       json={"email": "tutor@uvt.ro", "role": "tutor"}).status_code == 201
    assert client.get(f"/api/quizzes/{quiz['id']}/results", headers=tutor).status_code == 200
    assert client.delete(f"/api/quizzes/{quiz['id']}", headers=tutor).status_code == 403


def test_validation(client):
    prof, course, quiz = setup_quiz(client)
    bad = client.post("/api/quizzes", headers=prof, json={
        "course_id": course["id"], "title": "Rău", "num_questions": 3, "num_options": 4,
        "variants": [{"label": "A", "answer_key": ["A", "B"]}]})
    assert bad.status_code == 422
    not_pdf = client.post(f"/api/quizzes/{quiz['id']}/scans", headers=prof,
                          files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert not_pdf.status_code == 415
    dup = client.post("/api/auth/register", json={"email": "prof@uvt.ro", "name": "x", "password": "parola-buna-1"})
    assert dup.status_code == 409
    login = client.post("/api/auth/login", json={"email": "prof@uvt.ro", "password": "gresita123"})
    assert login.status_code == 401


def test_dashboard_and_frontend(client):
    prof, course, quiz = setup_quiz(client)
    client.post(f"/api/quizzes/{quiz['id']}/sheets", headers=prof, json={"mode": "round_robin"})
    d = client.get("/api/dashboard", headers=prof).json()
    assert d["kpi"]["quizzes"] == 1 and d["kpi"]["results"] == 0
    assert d["quizzes"][0]["students"] == 3 and d["quizzes"][0]["sheets"] == 3
    assert d["courses"][0]["students"] == 3
    student = auth(client, "ana@e-uvt.ro")
    assert client.get("/api/dashboard", headers=student).json()["quizzes"] == []
    root = client.get("/", follow_redirects=False)
    assert root.status_code in (302, 307) and root.headers["location"].endswith("login.html")
    page = client.get("/app/HTML/dashboard.html")
    assert page.status_code == 200 and "api.js" in page.text


def test_result_layout_lines_up_with_answers(client):
    prof, course, quiz = setup_quiz(client)
    sheets = client.post(f"/api/quizzes/{quiz['id']}/sheets", headers=prof, json={"mode": "round_robin"}).json()
    pdf = client.get(f"/api/quizzes/{quiz['id']}/sheets.pdf", headers=prof).content
    scan = fake_scan(pdf, Q, O, [letters_to_idx(KEY_A), letters_to_idx(KEY_B), letters_to_idx(KEY_A)], dpi=150)
    client.post(f"/api/quizzes/{quiz['id']}/scans", headers=prof, files={"file": ("s.pdf", scan, "application/pdf")})
    rid = client.get(f"/api/quizzes/{quiz['id']}/results", headers=prof).json()[0]["id"]
    geo = client.get(f"/api/results/{rid}/layout", headers=prof).json()
    assert geo["page_w_mm"] == 210 and len(geo["bubbles"]) == Q and len(geo["bubbles"][0]) == O
    assert geo["can_edit"] is True and geo["has_image"] is True
    detail = client.get(f"/api/results/{rid}", headers=prof).json()
    assert all("reviewed_by" in a for a in detail["answers"])
    assert client.get("/app/HTML/lucrare.html").status_code == 200


def test_missing_course_says_so(client):
    prof, course, quiz = setup_quiz(client)
    r = client.post("/api/courses/999/students/import", headers=prof,
                    files={"file": ("s.csv", "email,name\nx@e-uvt.ro,X\n", "text/csv")})
    assert r.status_code == 404 and "nu mai există" in r.json()["detail"]
