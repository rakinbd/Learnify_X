import os, sys, tempfile, json, io, zipfile
_tmp = tempfile.mkdtemp()
if not os.environ.get("DATABASE_URL"): os.environ["SQLITE_PATH"] = os.path.join(_tmp, "t.db")
os.environ.pop("GEMINI_API_KEY", None); os.environ["ADMIN_EMAILS"] = "boss@x.co"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import gemini, db
from tests.make_sample import make, make_paper, make_scanned_png
c = TestClient(app)
A = "/api/v1"

def reg(email, pw="password1"):
    t = c.post(f"{A}/register", json={"email": email, "password": pw}).json()["token"]; return {"Authorization": "Bearer " + t}
@pytest.fixture(scope="module")
def H(): return reg("stu@x.co")
@pytest.fixture(scope="module")
def H2(): return reg("other@x.co")
@pytest.fixture(scope="module")
def doc(H):
    pdf = os.path.join(tempfile.mkdtemp(), "s.pdf"); make(pdf); data = open(pdf, "rb").read()
    # chunked upload (the path the browser uses so serverless request limits never bite)
    uid = c.post(f"{A}/uploads", data={"filename": "micro.pdf"}, headers=H).json()["id"]
    half = len(data) // 2
    assert c.put(f"{A}/uploads/{uid}/chunk/0", content=data[:half], headers=H).status_code == 200
    assert c.put(f"{A}/uploads/{uid}/chunk/1", content=data[half:], headers=H).status_code == 200
    did = c.post(f"{A}/documents", data={"upload_id": uid, "fig_option": "all"}, headers=H).json()["id"]
    return did

def test_auth_and_isolation(H, H2, doc):
    assert c.get(f"{A}/me").status_code == 401
    assert c.post(f"{A}/register", json={"email": "stu@x.co", "password": "password1"}).status_code == 409
    assert c.post(f"{A}/login", json={"email": "stu@x.co", "password": "wrongwrong"}).status_code == 401
    assert c.get(f"{A}/me", headers=H).json()["role"] == "student"
    assert c.get(f"{A}/documents/{doc}", headers=H2).status_code == 404
    assert c.get(f"{A}/documents/{doc}/page/1.png", headers=H2).status_code == 404
    assert c.get(f"{A}/admin/overview", headers=H).status_code == 403
    adm = reg("boss@x.co"); assert c.get(f"{A}/admin/overview", headers=adm).json()["users"] >= 2
    assert c.get(f"{A}/admin/users", headers=adm).status_code == 200

def test_document_pipeline(H, H2, doc):
    d = c.get(f"{A}/documents/{doc}", headers=H).json()
    assert d["status"] == "ready" and len(d["units"]) >= 2
    kinds = {f["kind"] for f in d["figures"]}; assert {"diagram", "table", "image"} <= kinds
    assert any("Figure 1" in f["caption"] for f in d["figures"])
    f = d["figures"][0]; r = c.get(f"{A}/figures/{f['id']}/image", headers=H); assert r.content[:4] == b"\x89PNG"
    assert c.get(f"{A}/documents/{doc}/page/1.png", headers=H).status_code == 200
    original = c.get(f"{A}/documents/{doc}/pdf", headers=H)
    assert original.status_code == 200 and original.headers["content-type"] == "application/pdf"
    downloaded = c.get(f"{A}/documents/{doc}/download", headers=H)
    assert downloaded.status_code == 200 and downloaded.content == original.content
    assert downloaded.headers["content-disposition"].startswith("attachment;")
    assert c.get(f"{A}/documents/{doc}/download", headers=H2).status_code == 404
    assert c.post(f"{A}/documents", files={"file": ("x.pdf", b"not a pdf")}, headers=H).status_code == 400
    mid = c.post(f"{A}/documents/{doc}/figures", json={"page": 1, "x0": 70, "y0": 240, "x1": 540, "y1": 335}, headers=H).json()["id"]
    assert c.patch(f"{A}/figures/{mid}", json={"selected": False}, headers=H).status_code == 200
    r_no_ai = c.post(f"{A}/documents/{doc}/notes", json={"mode": "medium"}, headers=H)
    assert r_no_ai.status_code == 400 and "GEMINI_API_KEY" in r_no_ai.json()["detail"]
    assert c.post(f"{A}/documents/{doc}/notes", json={"mode": "medium", "language": "bangla"}, headers=H).status_code == 400
    r = c.post(f"{A}/documents/{doc}/questions", json={"types": ["fillblank", "truefalse", "short"], "count": 5}, headers=H).json(); assert r["created"] >= 3 and r["source"] == "offline"
    q = c.get(f"{A}/documents/{doc}/questions", headers=H).json()[0]
    assert c.post(f"{A}/quiz-attempts", json={"question_id": q["id"], "correct": True}, headers=H).status_code == 200
    bank = c.get(f"{A}/question-bank", params={"page": 1, "page_size": 1}, headers=H).json()
    assert bank["total"] >= 3 and len(bank["questions"]) == 1 and bank["pages"] >= 3
    assert bank["questions"][0]["doc_id"] == doc and bank["stats"]["accuracy"] == 100
    search = c.get(f"{A}/question-bank", params={"q": bank["questions"][0]["question"][:16]}, headers=H).json()
    assert search["total"] >= 1
    typed = c.get(f"{A}/question-bank", params={"qtype": bank["questions"][0]["qtype"]}, headers=H).json()
    assert typed["total"] >= 1 and all(x["qtype"] == bank["questions"][0]["qtype"] for x in typed["questions"])
    assert c.get(f"{A}/question-bank", headers=H2).json()["total"] == 0
    assert c.get(f"{A}/documents", params={"q": "assembler"}, headers=H).json()[0]["id"] == doc   # library search reaches inside documents
    assert c.get(f"{A}/documents", params={"q": "zzzqqq"}, headers=H).json() == []

def test_docx_original_download(H):
    docx = io.BytesIO()
    xml = b'''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
      <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Chapter One</w:t></w:r></w:p>
      <w:p><w:r><w:t>This paragraph contains enough study material to create a section in this DOCX document.</w:t></w:r></w:p>
    </w:body></w:document>'''
    with zipfile.ZipFile(docx, "w") as archive: archive.writestr("word/document.xml", xml)
    did = c.post(f"{A}/documents", files={"file": ("study-notes.docx", docx.getvalue())}, headers=H).json()["id"]
    original = c.get(f"{A}/documents/{did}/pdf", headers=H)
    downloaded = c.get(f"{A}/documents/{did}/download", headers=H)
    assert original.status_code == downloaded.status_code == 200
    assert original.content == downloaded.content == docx.getvalue()
    assert "wordprocessingml.document" in downloaded.headers["content-type"]
    assert downloaded.headers["content-disposition"].startswith("attachment;")

def test_rag_chat_flashcards_mindmap_planner(H, doc):
    cv = c.post(f"{A}/conversations", json={"doc_ids": [doc]}, headers=H).json()["id"]
    r = c.post(f"{A}/conversations/{cv}/messages", json={"message": "What is an assembler?"}, headers=H).json()
    assert r["citations"] and r["citations"][0]["page"] == 2 and "assembler" in r["citations"][0]["text"].lower()
    r = c.post(f"{A}/conversations/{cv}/messages", json={"message": "quantum chromodynamics gluon"}, headers=H).json()
    assert r["verified"] is False and "could not find" in r["answer"]
    assert len(c.get(f"{A}/conversations/{cv}", headers=H).json()["messages"]) == 4
    assert c.post(f"{A}/documents/{doc}/flashcards", json={"count": 10}, headers=H).json()["created"] >= 2
    card = c.get(f"{A}/flashcards", headers=H).json()[0]
    a = c.post(f"{A}/flashcards/{card['id']}/review", json={"known": True}, headers=H).json(); assert a["interval"] == 1 and a["reps"] == 1
    b = c.post(f"{A}/flashcards/{card['id']}/review", json={"known": True}, headers=H).json(); assert b["interval"] == 3
    z = c.post(f"{A}/flashcards/{card['id']}/review", json={"known": False}, headers=H).json(); assert z["reps"] == 0 and z["interval"] == 0 and z["lapses"] == 1
    assert c.post(f"{A}/flashcards", json={"front": "q", "back": "a"}, headers=H).status_code == 200
    mm = c.post(f"{A}/documents/{doc}/mindmap", headers=H).json(); assert mm["source"] == "structure" and mm["tree"]["root"]["children"]
    import datetime as dt
    ex = (dt.date.today() + dt.timedelta(days=10)).isoformat()
    p = c.post(f"{A}/plans", json={"exam_date": ex, "hours_per_day": 2, "doc_ids": [doc]}, headers=H).json(); assert p["tasks"] > 0
    plan = c.get(f"{A}/plans/{p['id']}", headers=H).json(); assert plan["days_left"] == 10 and all(t["minutes"] > 0 for t in plan["tasks"])
    assert plan["mode"] == "exam_focus" and plan["topic_id"] is None
    assert max(t["day"] for t in plan["tasks"]) < ex
    assert c.patch(f"{A}/tasks/{plan['tasks'][0]['id']}", json={"done": True}, headers=H).status_code == 200
    assert c.post(f"{A}/plans", json={"exam_date": "2020-01-01", "doc_ids": [doc]}, headers=H).status_code == 400
    assert c.post(f"{A}/sessions", json={"minutes": 25, "doc_id": doc}, headers=H).status_code == 200
    an = c.get(f"{A}/analytics", headers=H).json()
    assert an["study_hours"] > 0 and an["completed_tasks"] == 1 and an["quiz_attempts"] == 1 and an["flashcards"]["reviews"] == 3
    assert c.get(f"{A}/dashboard", headers=H).json()["counts"]["documents"] >= 1

def test_mindmap_sources_and_edit(H, H2, doc, course, monkeypatch, request):
    from app import deps
    uid = db.q("SELECT id FROM users WHERE email='stu@x.co'", one=True)["id"]
    request.addfinalizer(lambda: deps._hits[uid].clear())
    monkeypatch.setattr(deps.config, "RATE_PER_MIN", 1000)
    topic = db.q("SELECT id FROM topics WHERE course_id=? AND name=?", (course, "Chapter 1 Database Design"), one=True)
    from_topic = c.post(f"{A}/mindmaps/generate", json={"source": "topic", "topic_id": topic["id"]}, headers=H)
    assert from_topic.status_code == 200
    topic_map = from_topic.json(); assert topic_map["source"] == "syllabus" and topic_map["tree"]["root"]["children"]

    note_id = db.ex("INSERT INTO notes(doc_id,mode,language,simple,status,source,content) VALUES(?,?,?,?,?,?,?)",
                    (doc, "short", "english", 0, "ready", "ai", json.dumps([{"title": "OSI layers", "md": "## Encapsulation\n- Protocol data units"}])))
    from_note = c.post(f"{A}/mindmaps/generate", json={"source": "note", "note_id": note_id}, headers=H).json()
    assert from_note["source"] == "notes" and from_note["tree"]["root"]["children"][0]["label"] == "OSI layers"

    suggestion = c.post(f"{A}/mindmaps/generate", json={"source": "suggestion", "title": "Network concepts", "prompt": "- Routing\n- Switching"}, headers=H).json()
    assert suggestion["source"] == "outline" and len(suggestion["tree"]["root"]["children"]) == 2
    assert c.patch(f"{A}/mindmaps/{suggestion['id']}", json={"title": "Edited network concepts", "tree": suggestion["tree"]}, headers=H).status_code == 200
    assert c.patch(f"{A}/mindmaps/{suggestion['id']}", json={"title": "Not yours"}, headers=H2).status_code == 404
    for mindmap in (topic_map, from_note, suggestion): db.ex("DELETE FROM mindmaps WHERE id=?", (mindmap["id"],))
    db.ex("DELETE FROM notes WHERE id=?", (note_id,))

def test_tutor_image_ocr(H, monkeypatch):
    from app import ocr
    png = b"\x89PNG\r\n\x1a\n" + b"smoke"
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_png", lambda data, mime, user_id, handwriting=False: ("Explain normalization", 0.91, 0, "test"))
    r = c.post(f"{A}/tutor/ocr", files={"image": ("question.png", png, "image/png")}, headers=H)
    assert r.status_code == 200 and r.json() == {"text": "Explain normalization", "confidence": 0.91, "unclear": 0, "engine": "test"}
    assert c.post(f"{A}/tutor/ocr", files={"image": ("bad.png", b"not an image", "image/png")}, headers=H).status_code == 400
    monkeypatch.setattr(ocr, "available", lambda: False)
    assert c.post(f"{A}/tutor/ocr", files={"image": ("question.png", png, "image/png")}, headers=H).status_code == 400

def test_study_plan_topic_scope_and_modes(H, H2, doc):
    import datetime as dt
    course = c.post(f"{A}/courses", json={"name": "Planner course"}, headers=H).json()["id"]
    focused = c.post(f"{A}/courses/{course}/topics", json={"name": "Focused topic"}, headers=H).json()["id"]
    other = c.post(f"{A}/courses/{course}/topics", json={"name": "Other topic"}, headers=H).json()["id"]
    assert c.patch(f"{A}/documents/{doc}", json={"course_id": course}, headers=H).status_code == 200
    exam_date = (dt.date.today() + dt.timedelta(days=12)).isoformat()

    r = c.post(f"{A}/plans", json={"title": "Focused plan", "exam_date": exam_date, "course_id": course, "topic_id": focused, "mode": "balanced"}, headers=H)
    assert r.status_code == 200
    plan = c.get(f"{A}/plans/{r.json()['id']}", headers=H).json()
    assert plan["topic_id"] == focused and plan["mode"] == "balanced"
    assert plan["tasks"] and all(t["topic_id"] == focused for t in plan["tasks"])

    standard = c.post(f"{A}/plans", json={"exam_date": exam_date, "course_id": course}, headers=H).json()
    sprint = c.post(f"{A}/plans", json={"exam_date": exam_date, "course_id": course, "mode": "revision_sprint"}, headers=H).json()
    standard_tasks = c.get(f"{A}/plans/{standard['id']}", headers=H).json()["tasks"]
    sprint_tasks = c.get(f"{A}/plans/{sprint['id']}", headers=H).json()["tasks"]
    assert sum(t["kind"] == "revision" for t in sprint_tasks) > sum(t["kind"] == "revision" for t in standard_tasks)

    another_course = c.post(f"{A}/courses", json={"name": "Different course"}, headers=H).json()["id"]
    different_topic = c.post(f"{A}/courses/{another_course}/topics", json={"name": "Different topic"}, headers=H).json()["id"]
    assert c.post(f"{A}/plans", json={"exam_date": exam_date, "course_id": course, "topic_id": different_topic}, headers=H).status_code == 400
    assert c.post(f"{A}/plans", json={"exam_date": exam_date, "course_id": course, "topic_id": other, "mode": "unknown"}, headers=H).status_code == 400
    foreign_course = c.post(f"{A}/courses", json={"name": "Private course"}, headers=H2).json()["id"]
    foreign_topic = c.post(f"{A}/courses/{foreign_course}/topics", json={"name": "Private topic"}, headers=H2).json()["id"]
    assert c.post(f"{A}/plans", json={"exam_date": exam_date, "course_id": course, "topic_id": foreign_topic}, headers=H).status_code == 404

def test_flashcards_topic_generation_and_ownership(H, H2, doc):
    course = c.post(f"{A}/courses", json={"name": "Flashcard course"}, headers=H).json()["id"]
    topic = c.post(f"{A}/courses/{course}/topics", json={"name": "Assembler"}, headers=H).json()["id"]
    assert c.patch(f"{A}/documents/{doc}", json={"course_id": course}, headers=H).status_code == 200
    generated = c.post(f"{A}/documents/{doc}/flashcards", json={"count": 2, "topic_id": topic}, headers=H)
    assert generated.status_code == 200 and generated.json()["created"] >= 1
    assert any(card["topic_id"] == topic for card in c.get(f"{A}/flashcards", params={"doc_id": doc}, headers=H).json())

    other_course = c.post(f"{A}/courses", json={"name": "Other course"}, headers=H).json()["id"]
    other_topic = c.post(f"{A}/courses/{other_course}/topics", json={"name": "Other topic"}, headers=H).json()["id"]
    assert c.post(f"{A}/documents/{doc}/flashcards", json={"count": 1, "topic_id": other_topic}, headers=H).status_code == 400
    assert c.post(f"{A}/flashcards", json={"front": "Question", "back": "Answer", "topic_id": other_topic, "doc_id": doc}, headers=H).status_code == 400

    foreign_course = c.post(f"{A}/courses", json={"name": "Foreign course"}, headers=H2).json()["id"]
    foreign_topic = c.post(f"{A}/courses/{foreign_course}/topics", json={"name": "Private topic"}, headers=H2).json()["id"]
    assert c.post(f"{A}/flashcards", json={"front": "Question", "back": "Answer", "topic_id": foreign_topic}, headers=H).status_code == 404

def test_multidoc(H, doc):
    pdf = os.path.join(tempfile.mkdtemp(), "b.pdf"); make(pdf)
    d2 = c.post(f"{A}/documents", files={"file": ("b.pdf", open(pdf, "rb"), "application/pdf")}, headers=H).json()["id"]
    r = c.post(f"{A}/multi/compare", json={"doc_ids": [doc, d2]}, headers=H).json()
    assert r["similar_sections"] and r["similar_sections"][0]["score"] > 0.5 and r["ai"] is None
    assert c.post(f"{A}/multi/compare", json={"doc_ids": [doc]}, headers=H).status_code == 400

PAPERS = {
 ("CT", "2022"): ["1. Define normalization. [3]", "2. Explain the 3NF with an example. [5]", "3. Draw the ER diagram of a library. [5]"],
 ("Midterm", "2023"): ["1. Define normalization. [3]", "2. What is a transaction? Explain ACID. [5]", "3. Calculate the area of a circle of radius 5 cm. [2]"],
 ("Final", "2024"): ["1. Describe database normalisation with its types. [4]", "2. Explain the 3NF with an example. [5]", "3. Explain ACID properties of a transaction. [5]", "4. Calculate the area of a circle of radius 9 cm. [2]"],
}
SYL = "Chapter 1 Database Design\n  Normalization : normalization, normal form, 3NF, normalisation\n  ER Diagram : ER diagram, entity, relationship\nChapter 2 Transactions\n  Transaction Management : transaction, ACID, commit"
@pytest.fixture(scope="module")
def course(H):
    cid = c.post(f"{A}/courses", json={"name": "Database Systems", "university": "JUST", "department": "CSE", "code": "CSE 3101", "semester": "3-1"}, headers=H).json()["id"]
    assert c.post(f"{A}/courses/{cid}/syllabus", json={"text": SYL}, headers=H).json()["created"] == 5
    return cid

def test_exam_pattern_intelligence(H, H2, course):
    ids = []
    for (et, yr), lines in PAPERS.items():
        r = c.post(f"{A}/exam/papers", files=[("files", (f"{et}{yr}.pdf", make_paper(lines), "application/pdf"))], data={"course_id": course, "exam_type": et, "academic_year": yr}, headers=H).json()
        assert r["results"][0]["questions"] == len(lines), r; ids.append(r["results"][0]["id"])
    assert c.get(f"{A}/exam/papers/{ids[0]}", headers=H2).status_code == 404
    # nothing is trusted until reviewed: dashboard counts only ready papers
    p = c.get(f"{A}/exam/papers/{ids[0]}", headers=H).json(); assert p["status"] == "ready" and p["ocr_used"] == 0
    assert c.get(f"{A}/exam/courses/{course}/dashboard", headers=H).json()["total_papers"] == 3
    dash = c.get(f"{A}/exam/courses/{course}/dashboard", headers=H).json()
    fr = {r["topic"]: r for r in dash["frequency"]}
    assert fr["Normalization"]["appearances"] == 5 and fr["Normalization"]["papers"] == 3 and fr["Normalization"]["pct"] == 100.0
    assert fr["Transaction Management"]["appearances"] == 2 and fr["ER Diagram"]["appearances"] == 1
    assert dash["unclassified"] == 2 and fr["Unclassified"]["appearances"] == 2      # the two area-of-circle questions are NOT forced into a topic
    assert dash["total_questions"] == 10
    pr = {r["topic"]: r for r in dash["priority"]["rows"]}
    assert pr["Normalization"]["level"] == "High" and pr["ER Diagram"]["level"] != "High" and "Appeared 5" in pr["Normalization"]["reason"] and "guarantee" in dash["priority"]["disclaimer"]
    assert dash["priority"]["rows"][0]["topic"] == "Normalization"
    md = dash["marks"]; nm = next(x for x in md["by_topic"] if x["key"] == "Normalization"); assert nm["marks"] == 20 and nm["avg"] == 4.0
    assert {x["key"] for x in md["by_exam_type"]} == {"CT", "Midterm", "Final"}
    t = c.get(f"{A}/exam/courses/{course}/trends", headers=H).json(); assert t["years"] == ["2022", "2023", "2024"]
    # filters
    f = c.get(f"{A}/exam/courses/{course}/frequency", params={"exam_type": "Final"}, headers=H).json(); assert f["total_papers"] == 1
    # similar questions: exact repeat + numeric pattern + reworded; never two different topics merged by shared words
    s = c.post(f"{A}/exam/courses/{course}/similar", headers=H).json(); kinds = {g["kind"] for g in s["groups"]}
    assert "exact" in kinds and "numeric_pattern" in kinds
    ex = next(g for g in s["groups"] if g["kind"] == "exact" and "normalization" in g["members"][0]["text"].lower()); assert len(ex["members"]) == 2
    assert not any("circle" in m["text"] and "transaction" in m["text"].lower() for g in s["groups"] for m in g["members"])
    # manual correction + review
    q = c.get(f"{A}/exam/papers/{ids[1]}", headers=H).json()["questions"][2]
    tid = next(x["id"] for x in c.get(f"{A}/courses/{course}/topics", headers=H).json() if x["name"] == "ER Diagram")
    assert c.patch(f"{A}/exam/questions/{q['id']}", json={"topic_id": tid}, headers=H).status_code == 200
    assert c.patch(f"{A}/exam/questions/{q['id']}", json={"topic_id": 99999}, headers=H).status_code == 400        # cannot invent a topic
    w = c.put(f"{A}/exam/courses/{course}/weights", json={"frequency": 0.1, "marks": 0.7, "recency": 0.1, "papers": 0.05, "syllabus": 0.05}, headers=H); assert w.status_code == 200
    assert c.get(f"{A}/exam/courses/{course}/priority", headers=H).json()["weights"]["marks"] == 0.7
    rep = c.get(f"{A}/exam/courses/{course}/report.pdf", headers=H); assert rep.content[:4] == b"%PDF" and len(rep.content) > 1500
    pr = c.post(f"{A}/exam/courses/{course}/practice", json={"top": 2}, headers=H).json(); assert pr["items"][0]["past_questions"] and "guarantee" in pr["disclaimer"]
    # scanned/image paper goes through OCR and must be reviewed before it counts
    from app import ocr
    if ocr.tesseract_ok():
        r = c.post(f"{A}/exam/papers", files=[("files", ("scan.png", make_scanned_png(["1. Define normalization. [3]", "2. Explain ACID properties. [5]"]), "image/png"))], data={"course_id": course, "exam_type": "Quiz", "academic_year": "2021"}, headers=H).json()
        pid = r["results"][0]["id"]; sp = c.get(f"{A}/exam/papers/{pid}", headers=H).json()
        assert sp["status"] == "needs_review" and sp["ocr_used"] == 1
        assert c.get(f"{A}/exam/courses/{course}/dashboard", headers=H).json()["total_papers"] == 3
        assert c.post(f"{A}/exam/papers/{pid}/approve", headers=H).status_code == 200
        assert c.get(f"{A}/exam/courses/{course}/dashboard", headers=H).json()["total_papers"] == 4
    assert c.post(f"{A}/exam/papers", files=[("files", ("x.txt", b"hello", "text/plain"))], data={"course_id": course}, headers=H).json()["results"][0]["error"]

def test_answer_evaluation_offline(H, doc, course):
    tid = next(x["id"] for x in c.get(f"{A}/courses/{course}/topics", headers=H).json() if x["name"] == "Normalization")
    r = c.post(f"{A}/answers/submit", data={"question_text": "What is an assembler?", "max_marks": 3, "answer_text": "It is a tool.", "topic_id": tid}, headers=H).json(); sid = r["id"]
    ev = c.post(f"{A}/answers/{sid}/evaluate", headers=H).json()
    assert ev["mode"] == "keyword" and ev["confidence"] == "low" and "NOT a rubric" in ev["label"] and ev["result"]["criteria"] == []
    assert c.post(f"{A}/answers/submit", data={"question_text": "x", "max_marks": 3}, headers=H).status_code == 400
    assert c.post(f"{A}/answers/submit", data={"question_text": "Define it", "max_marks": 0, "answer_text": "abc def"}, headers=H).status_code == 400
    assert len(c.get(f"{A}/rubrics", headers=H).json()) >= 5
    bad = c.post(f"{A}/rubrics", json={"name": "r", "qtype": "broad", "max_marks": 5, "criteria": [{"name": "a", "max": 2}]}, headers=H); assert bad.status_code == 400
    from app import ocr
    if ocr.tesseract_ok():
        r = c.post(f"{A}/answers/submit", data={"question_text": "Define normalization", "max_marks": 3}, files={"file": ("a.png", make_scanned_png(["Normalization removes redundancy from tables."]), "image/png")}, headers=H).json()
        assert r["needs_review"] and r["ocr_confidence"] <= 0.35      # handwriting path never claims Tesseract confidence
        assert c.post(f"{A}/answers/{r['id']}/evaluate", headers=H).status_code == 409
        assert c.patch(f"{A}/answers/{r['id']}", json={"answer_text": "Normalization removes redundancy from tables."}, headers=H).status_code == 200
        assert c.post(f"{A}/answers/{r['id']}/evaluate", headers=H).status_code == 200

def test_ai_paths_with_mocked_gemini(H, doc, course, monkeypatch):
    """Gemini is mocked: this checks OUR validation/clamping/verification code, not Gemini's quality."""
    os.environ["GEMINI_API_KEY"] = "test"; calls = []
    def fake(system, user, **kw):
        calls.append(kw.get("kind"))
        k = kw.get("kind")
        if k == "evaluate": return json.dumps({"criteria": [{"name": "Conceptual Understanding", "marks": 9, "reason": "good"}, {"name": "Key Points", "marks": 0.5, "reason": "thin"}], "missing_points": [{"point": "Mention BCNF", "why": "asked", "kind": "concept"}],
                                               "mistakes": [{"sentence": "3NF removes all anomalies", "type": "conceptual", "correction": "Not all"}], "writing": {"score_out_of_5": 4}, "confidence": "high", "summary": "ok", "improved_answer": "better"})
        if k == "chat": return json.dumps({"answer": "An assembler translates assembly [S1]. Also [S9].", "used": [1, 9], "verified": True})
        if k == "notes": return "## 1. Topic\n\n**Definition:** Clear concept.\n\n**Explanation:** Simple explanation. [Source: Page 1]"
        if k == "questions": return json.dumps({"questions": [{"type": "mcq", "question": "Q?", "options": ["a", "b", "c", "d"], "answer": "a", "explanation": "e", "difficulty": "easy", "page": 1, "topic": "t"}, {"type": "bogus", "question": "x"}]})
        if k == "exam-classify": return json.dumps({"items": [{"id": i, "topic_id": 424242, "confidence": 0.99, "qtype": "short", "difficulty": "easy"} for i in range(1, 400)]})
        return "{}"
    monkeypatch.setattr(gemini, "generate", fake)
    def no_embed(*a, **k): raise RuntimeError("embeddings unavailable in test")
    monkeypatch.setattr(gemini, "embed", no_embed)
    try:
        r = c.post(f"{A}/answers/submit", data={"question_text": "Explain 3NF", "max_marks": 5, "answer_text": "3NF removes all anomalies by splitting tables."}, headers=H).json()
        ev = c.post(f"{A}/answers/{r['id']}/evaluate", headers=H).json()
        crit = {x["name"]: x for x in ev["result"]["criteria"]}
        assert crit["Conceptual Understanding"]["marks"] == crit["Conceptual Understanding"]["max"] == 1.5       # model said 9: clamped to rubric max
        assert ev["total"] == round(sum(x["marks"] for x in ev["result"]["criteria"]), 2) and ev["total"] <= 5      # total computed by us, never trusted from the model
        assert abs(sum(x["max"] for x in ev["result"]["criteria"]) - 5) < 0.01 and ev["mode"] == "ai" and "not official" in ev["label"]
        pf = c.get(f"{A}/evaluations/performance", headers=H).json(); assert [g["point"] for g in pf["gaps"]] == ["mention bcnf"]
        n = c.post(f"{A}/documents/{doc}/notes", json={"mode": "short"}, headers=H).json()
        for _ in range(5):
            s = c.post(f"{A}/notes/{n['id']}/step", headers=H).json()
            if s["status"] != "processing": break
        assert s["status"] == "ready"
        gen_note = c.get(f"{A}/documents/{doc}/notes", headers=H).json()[0]
        assert gen_note["source"] == "ai" and "[Source: Page" in gen_note["content"][0]["md"]
        assert c.get(f"{A}/notes/{n['id']}/script", headers=H).json()["parts"]
        assert c.put(f"{A}/notes/{n['id']}/audio-progress", json={"position": 2, "seconds": 5}, headers=H).status_code == 200
        assert c.get(f"{A}/notes/{n['id']}/audio-progress", headers=H).json()["position"] == 2
        cv = c.post(f"{A}/conversations", json={"doc_ids": [doc]}, headers=H).json()["id"]
        m = c.post(f"{A}/conversations/{cv}/messages", json={"message": "What is an assembler?"}, headers=H).json()
        assert all(1 <= x["n"] <= 6 for x in m["citations"]) and m["verified"]            # fabricated citation [S9] is dropped
        q = c.post(f"{A}/documents/{doc}/questions", json={"types": ["mcq"], "count": 3}, headers=H).json(); assert q["source"] == "ai" and q["created"] == 1   # invalid type discarded
        pid = c.post(f"{A}/exam/papers", files=[("files", ("p.pdf", make_paper(["1. Define normalization. [3]"]), "application/pdf"))], data={"course_id": course, "exam_type": "Quiz", "academic_year": "2020"}, headers=H).json()["results"][0]["id"]
        qs = c.get(f"{A}/exam/papers/{pid}", headers=H).json()["questions"]
        assert qs[0]["topic_id"] is not None and qs[0]["classif_source"] == "keyword"      # AI invented topic id 424242 -> rejected, keyword result kept
    finally: os.environ.pop("GEMINI_API_KEY", None)

def test_admin_controls(H):
    adm = reg("boss2@x.co"); 
    assert c.post(f"{A}/login", json={"email": "boss@x.co", "password": "password1"}).status_code == 200
    ah = {"Authorization": "Bearer " + c.post(f"{A}/login", json={"email": "boss@x.co", "password": "password1"}).json()["token"]}
    u = next(x for x in c.get(f"{A}/admin/users", headers=ah).json() if x["email"] == "other@x.co")
    assert c.patch(f"{A}/admin/users/{u['id']}", json={"disabled": True}, headers=ah).status_code == 200
    assert c.post(f"{A}/login", json={"email": "other@x.co", "password": "password1"}).status_code == 401
    assert c.put(f"{A}/admin/settings", json={"daily_ai_calls": 50}, headers=ah).status_code == 200
    assert c.get(f"{A}/admin/rubrics", headers=ah).status_code == 200 and c.get(f"{A}/admin/errors", headers=ah).status_code == 200
