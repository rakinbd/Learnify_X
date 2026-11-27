import json, re
from typing import List, Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Response
from pydantic import BaseModel
from .. import db, storage, pdfproc, ocr, gemini, exam, config, nlp
from ..deps import user, own_course, log_error
from .r_docs import read_file, assemble
R = APIRouter(prefix="/exam")

def own_paper(pid, uid):
    p = db.q("SELECT * FROM exam_papers WHERE id=? AND user_id=? AND deleted=0", (pid, uid), one=True)
    if not p: raise HTTPException(404, "Paper not found")
    return p

IMG = {"image/png", "image/jpeg", "image/webp"}
def sniff(data):
    if data.startswith(b"%PDF"): return "application/pdf"
    if data.startswith(b"\x89PNG"): return "image/png"
    if data[:3] == b"\xff\xd8\xff": return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP": return "image/webp"
    return None

def extract(paper, data, mime, uid):
    """File -> text per page (digital text first, OCR only where needed) -> question segmentation. Old questions are replaced."""
    if mime == "application/pdf": pages = pdfproc.pdf_text_pages(data, uid)
    else:
        t, conf, _, eng = ocr.ocr_png(data, mime, uid); pages = [(1, t, conf, eng)]
    ocr_used = any(p[3] not in ("pdf-text",) for p in pages)
    seg_pages = [(p[0], p[1]) for p in pages]
    items = exam.segment(seg_pages)
    if len(items) < 2 and gemini.available():
        try: items = exam.segment_ai(seg_pages, uid)
        except Exception as e: log_error("segment_ai", e)
    conf_by_page = {p[0]: p[2] for p in pages}
    db.ex("DELETE FROM exam_questions WHERE paper_id=?", (paper["id"],))
    for it in items:
        db.ex("INSERT INTO exam_questions(paper_id,user_id,number,parent_number,page,text,marks,ocr_conf) VALUES(?,?,?,?,?,?,?,?)",
              (paper["id"], uid, str(it["number"])[:20], it.get("parent_number"), it.get("page") or 1, it["text"][:3000], it.get("marks"), conf_by_page.get(it.get("page") or 1, 1.0)))
    exam.classify_paper(paper["id"], uid)
    # extraction needs review before it is trusted: papers with OCR or no questions are flagged
    status = "needs_review" if (ocr_used or not items) else "ready"
    err = "No questions detected — add them manually in the review screen." if not items else ("OCR was used: please review the extracted text." if ocr_used else None)
    db.ex("UPDATE exam_papers SET status=?,pages=?,ocr_used=?,error=? WHERE id=?", (status, len(pages), int(ocr_used), err, paper["id"]))
    return len(items)

@R.post("/papers")
async def upload_paper(files: Optional[List[UploadFile]] = File(None), upload_ids: str = Form(""), course_id: int = Form(...), exam_type: str = Form("Final"), academic_year: str = Form(""),
                       semester: str = Form(""), exam_date: str = Form(""), u=Depends(user)):
    own_course(course_id, u["id"])
    if exam_type not in exam.EXAM_TYPES: raise HTTPException(400, "bad exam_type")
    out = []; srcs = []
    for f in (files or [])[:20]: srcs.append(await read_file(f, None, u["id"]))
    for i in [x for x in upload_ids.split(",") if x.strip().isdigit()][:20]: srcs.append(assemble(int(i), u["id"]))
    if not srcs: raise HTTPException(400, "No files")
    for name, data in srcs:
        mime = sniff(data)
        if mime is None: out.append(dict(filename=name, error="Only PDF, PNG, JPG or WEBP files are accepted")); continue
        pid = db.ex("INSERT INTO exam_papers(user_id,course_id,title,exam_type,academic_year,semester,exam_date,filename,mime,status) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (u["id"], course_id, name.rsplit(".", 1)[0][:160], exam_type, academic_year[:20], semester[:30], exam_date[:20], name[:200], mime, "processing"))
        storage.put(f"paper/{pid}/original", data)
        try: n = extract(db.q("SELECT * FROM exam_papers WHERE id=?", (pid,), one=True), data, mime, u["id"]); out.append(dict(id=pid, filename=name, questions=n))
        except Exception as e:
            log_error("paper", e); db.ex("UPDATE exam_papers SET status='error',error=? WHERE id=?", (str(e)[:400], pid)); out.append(dict(id=pid, filename=name, error=str(e)[:300]))
    return {"results": out}

@R.get("/papers")
def papers(course_id: Optional[int] = None, u=Depends(user)):
    sql = "SELECT p.*,(SELECT COUNT(*) FROM exam_questions q WHERE q.paper_id=p.id) AS questions,(SELECT COUNT(*) FROM exam_questions q WHERE q.paper_id=p.id AND q.reviewed=1) AS reviewed FROM exam_papers p WHERE p.user_id=? AND p.deleted=0"; a = [u["id"]]
    if course_id: sql += " AND p.course_id=?"; a.append(course_id)
    return db.q(sql + " ORDER BY p.academic_year DESC, p.id DESC", a)
@R.get("/papers/{pid}")
def paper(pid: int, u=Depends(user)):
    p = own_paper(pid, u["id"]); p["questions"] = db.q("SELECT q.*,t.name AS topic FROM exam_questions q LEFT JOIN topics t ON t.id=q.topic_id WHERE q.paper_id=? ORDER BY q.id", (pid,)); return p
@R.get("/papers/{pid}/file")
def paper_file(pid: int, u=Depends(user)):
    p = own_paper(pid, u["id"]); return Response(storage.get(f"paper/{pid}/original"), media_type=p["mime"])
@R.get("/papers/{pid}/page/{page}.png")
def paper_page(pid: int, page: int, u=Depends(user)):
    p = own_paper(pid, u["id"]); data = storage.get(f"paper/{pid}/original")
    if p["mime"] != "application/pdf": return Response(data, media_type=p["mime"])
    if not 1 <= page <= (p["pages"] or 0): raise HTTPException(404)
    return Response(pdfproc.render_page(data, page), media_type="image/png")
@R.delete("/papers/{pid}")
def paper_del(pid: int, u=Depends(user)): own_paper(pid, u["id"]); db.ex("UPDATE exam_papers SET deleted=1 WHERE id=?", (pid,)); return {"ok": True}
class PaperPatch(BaseModel): exam_type: Optional[str] = None; academic_year: Optional[str] = None; semester: Optional[str] = None; exam_date: Optional[str] = None; title: Optional[str] = None
@R.patch("/papers/{pid}")
def paper_patch(pid: int, p: PaperPatch, u=Depends(user)):
    own_paper(pid, u["id"])
    for k, v in p.model_dump(exclude_none=True).items():
        if k == "exam_type" and v not in exam.EXAM_TYPES: raise HTTPException(400, "bad exam_type")
        db.ex(f"UPDATE exam_papers SET {k}=? WHERE id=?", (v, pid))
    return {"ok": True}
@R.post("/papers/{pid}/extract")
def reextract(pid: int, u=Depends(user)):
    p = own_paper(pid, u["id"])
    try: return {"questions": extract(p, storage.get(f"paper/{pid}/original"), p["mime"], u["id"])}
    except Exception as e: log_error("reextract", e); raise HTTPException(502, str(e)[:300])
@R.post("/papers/{pid}/approve")
def approve(pid: int, u=Depends(user)):
    """The student confirms the extracted questions. Only approved papers enter the analysis."""
    own_paper(pid, u["id"]); db.ex("UPDATE exam_questions SET reviewed=1 WHERE paper_id=?", (pid,)); db.ex("UPDATE exam_papers SET status='ready',error=NULL WHERE id=?", (pid,)); return {"ok": True}

class QPatch(BaseModel): text: Optional[str] = None; marks: Optional[float] = None; qtype: Optional[str] = None; difficulty: Optional[str] = None; topic_id: Optional[int] = None; number: Optional[str] = None; clear_topic: bool = False
@R.patch("/questions/{qid}")
def q_patch(qid: int, p: QPatch, u=Depends(user)):
    q = db.q("SELECT q.id,pp.course_id FROM exam_questions q JOIN exam_papers pp ON pp.id=q.paper_id WHERE q.id=? AND q.user_id=?", (qid, u["id"]), one=True)
    if not q: raise HTTPException(404)
    d = p.model_dump(exclude_none=True); d.pop("clear_topic", None)
    if "qtype" in d and d["qtype"] not in exam.QTYPES: raise HTTPException(400, "bad qtype")
    if "topic_id" in d and not db.q("SELECT 1 FROM topics WHERE id=? AND course_id=?", (d["topic_id"], q["course_id"]), one=True): raise HTTPException(400, "Topic is not in this course's syllabus")
    for k, v in d.items(): db.ex(f"UPDATE exam_questions SET {k}=? WHERE id=?", (v, qid))
    if "topic_id" in d: db.ex("UPDATE exam_questions SET confidence=1,classif_source='manual' WHERE id=?", (qid,))
    if p.clear_topic: db.ex("UPDATE exam_questions SET topic_id=NULL,confidence=0,classif_source='manual' WHERE id=?", (qid,))
    db.ex("UPDATE exam_questions SET reviewed=1 WHERE id=?", (qid,)); return {"ok": True}
class QNew(BaseModel): text: str; marks: Optional[float] = None; number: str = ""; page: int = 1
@R.post("/papers/{pid}/questions")
def q_add(pid: int, q: QNew, u=Depends(user)):
    own_paper(pid, u["id"])
    if len(q.text.strip()) < 5: raise HTTPException(400, "Question text too short")
    qid = db.ex("INSERT INTO exam_questions(paper_id,user_id,number,page,text,marks,reviewed) VALUES(?,?,?,?,?,?,1)", (pid, u["id"], q.number[:20], q.page, q.text[:3000], q.marks)); exam.classify_paper(pid, u["id"]); return {"id": qid}
@R.delete("/questions/{qid}")
def q_del(qid: int, u=Depends(user)): db.ex("DELETE FROM exam_questions WHERE id=? AND user_id=?", (qid, u["id"])); return {"ok": True}
@R.post("/papers/{pid}/reclassify")
def reclass(pid: int, u=Depends(user)):
    own_paper(pid, u["id"]); db.ex("UPDATE exam_questions SET reviewed=0 WHERE paper_id=? AND classif_source<>'manual'", (pid,)); exam.classify_paper(pid, u["id"]); return {"ok": True}

# ---------------- analysis ----------------
def F(exam_type="", year="", semester="", topic_id=0, reviewed_only=False): return dict(exam_type=exam_type, year=year, semester=semester, topic_id=topic_id, reviewed_only=reviewed_only)
@R.get("/courses/{cid}/dashboard")
def dashboard(cid: int, exam_type: str = "", year: str = "", semester: str = "", topic_id: int = 0, u=Depends(user)):
    c = own_course(cid, u["id"]); f = F(exam_type, year, semester, topic_id)
    fr = exam.frequency(cid, f); rows = exam._rows(cid, f); classified = [r for r in rows if r["topic_id"]]
    types = {}; 
    for r in rows: types[r["qtype"] or "?"] = types.get(r["qtype"] or "?", 0) + 1
    papers = db.q("SELECT DISTINCT exam_type,academic_year,semester FROM exam_papers WHERE course_id=? AND deleted=0 AND status='ready'", (cid,))
    confs = [r["confidence"] or 0 for r in classified]
    return dict(course=c, total_papers=fr["total_papers"], total_questions=fr["total_questions"], recognized_topics=len([x for x in fr["rows"] if x["topic_id"]]),
                unclassified=len(rows) - len(classified), frequency=fr["rows"], question_types=types, avg_confidence=round(sum(confs) / len(confs), 2) if confs else None,
                low_confidence=sum(1 for x in confs if x < 0.5), priority=exam.priority(cid, f), marks=exam.marks_distribution(cid, f), trends=exam.trends(cid, f),
                filters=dict(exam_types=sorted({p["exam_type"] for p in papers if p["exam_type"]}), years=sorted({p["academic_year"] for p in papers if p["academic_year"]}), semesters=sorted({p["semester"] for p in papers if p["semester"]})),
                pending_review=db.q("SELECT COUNT(*) AS c FROM exam_papers WHERE course_id=? AND deleted=0 AND status='needs_review'", (cid,), one=True)["c"])
@R.get("/courses/{cid}/frequency")
def freq(cid: int, exam_type: str = "", year: str = "", semester: str = "", u=Depends(user)): own_course(cid, u["id"]); return exam.frequency(cid, F(exam_type, year, semester))
@R.get("/courses/{cid}/marks")
def marks(cid: int, exam_type: str = "", year: str = "", semester: str = "", u=Depends(user)): own_course(cid, u["id"]); return exam.marks_distribution(cid, F(exam_type, year, semester))
@R.get("/courses/{cid}/trends")
def trend(cid: int, exam_type: str = "", year: str = "", u=Depends(user)): own_course(cid, u["id"]); return exam.trends(cid, F(exam_type, year))
@R.post("/courses/{cid}/similar")
def similar(cid: int, u=Depends(user)):
    own_course(cid, u["id"])
    try: return exam.similarity(cid, u["id"])
    except Exception as e: log_error("similarity", e); raise HTTPException(502, str(e)[:300])
@R.get("/courses/{cid}/similar")
def similar_get(cid: int, u=Depends(user)):
    own_course(cid, u["id"]); gs = db.q("SELECT * FROM similarity_groups WHERE course_id=? ORDER BY id", (cid,)); out = []
    for g in gs:
        g["members"] = db.q("SELECT m.score,q.id AS question_id,q.text,q.page,q.paper_id,p.title AS paper,p.academic_year AS year,p.exam_type FROM group_members m JOIN exam_questions q ON q.id=m.question_id JOIN exam_papers p ON p.id=q.paper_id WHERE m.group_id=?", (g["id"],)); out.append(g)
    return {"groups": out, "method": gs[0]["method"] if gs else None}
@R.get("/courses/{cid}/priority")
def prio(cid: int, u=Depends(user)): own_course(cid, u["id"]); return exam.priority(cid)
class W(BaseModel): frequency: float = 0.30; marks: float = 0.25; recency: float = 0.20; papers: float = 0.15; syllabus: float = 0.10; high: float = 60; medium: float = 35
@R.put("/courses/{cid}/weights")
def weights(cid: int, w: W, u=Depends(user)):
    own_course(cid, u["id"])
    try: return exam.set_weights(cid, w.model_dump())
    except ValueError as e: raise HTTPException(400, str(e))
@R.get("/courses/{cid}/weights")
def weights_get(cid: int, u=Depends(user)): own_course(cid, u["id"]); return exam.get_weights(cid)

@R.get("/courses/{cid}/report.pdf")
def report(cid: int, kind: str = "full", exam_type: str = "", year: str = "", u=Depends(user)):
    c = own_course(cid, u["id"]); f = F(exam_type, year); fr = exam.frequency(cid, f); pr = exam.priority(cid, f); md = exam.marks_distribution(cid, f); tr = exam.trends(cid, f)
    sim = db.q("SELECT g.id,g.kind,g.concept FROM similarity_groups g WHERE g.course_id=?", (cid,)); secs = []
    if kind in ("full", "frequency"): secs.append(("Topic frequency", ["Topic", "Appearances", "Papers", "% papers", "Marks"], [[r["topic"], r["appearances"], r["papers"], r["pct"], f'{r["marks"]:g}'] for r in fr["rows"]], f'Source: {fr["total_papers"]} papers, {fr["total_questions"]} questions you uploaded and reviewed.'))
    if kind in ("full", "priority"): secs.append(("Important topics (evidence-based)", ["Topic", "Priority", "Score", "Why"], [[r["topic"], r["level"], r["score"], r["reason"]] for r in pr["rows"]], pr["disclaimer"] + " " + pr.get("warning", "")))
    if kind in ("full", "marks"): secs.append(("Marks by topic", ["Topic", "Marks", "Avg", "Questions"], [[r["key"], f'{r["marks"]:g}', r["avg"], r["questions"]] for r in md["by_topic"]], "Questions without marks are excluded."))
    if kind in ("full", "trends"): secs.append(("Trends by year", ["Topic"] + tr["years"] + ["Direction"], [[t["topic"]] + t["series"] + [t["direction"]] for t in tr["topics"]], tr["note"]))
    if kind in ("full", "repeated"):
        rows = []
        for g in sim:
            for m in db.q("SELECT q.text,q.page,p.title,p.academic_year FROM group_members gm JOIN exam_questions q ON q.id=gm.question_id JOIN exam_papers p ON p.id=q.paper_id WHERE gm.group_id=?", (g["id"],)): rows.append([g["kind"], g["concept"], m["text"][:140], f'{m["title"]} ({m["academic_year"]}) p.{m["page"]}'])
        secs.append(("Repeated and similar questions", ["Type", "Concept", "Question", "Source"], rows, "Run similarity detection first to fill this section."))
    pdf = exam.report_pdf(f"Exam Analysis — {c['name']}", f"{c['university']} {c['department']} {c['code']}", secs)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="exam-analysis-{cid}.pdf"'})

class PracticeReq(BaseModel): top: int = 5
@R.post("/courses/{cid}/practice")
def practice(cid: int, p: PracticeReq, u=Depends(user)):
    """Integration: turn the evidence-based priority list into practice. Past questions are shown as past questions — never as predictions."""
    own_course(cid, u["id"]); pr = exam.priority(cid); out = []
    for r in pr["rows"][:p.top]:
        past = db.q("SELECT q.id,q.text,q.marks,p.academic_year,p.exam_type,p.title,q.page FROM exam_questions q JOIN exam_papers p ON p.id=q.paper_id WHERE q.topic_id=? AND p.deleted=0 AND p.user_id=? ORDER BY p.academic_year DESC LIMIT 4", (r["topic_id"], u["id"]))
        out.append(dict(topic=r["topic"], topic_id=r["topic_id"], level=r["level"], reason=r["reason"], past_questions=past))
    return dict(items=out, disclaimer=pr["disclaimer"])
