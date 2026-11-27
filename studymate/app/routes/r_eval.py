import json, re
from typing import List, Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from pydantic import BaseModel
from .. import db, storage, pdfproc, ocr, gemini, evalx, exam
from ..deps import user, own_course, log_error
from .r_docs import read_file, assemble
from .r_exam import sniff
R = APIRouter()

@R.get("/rubrics")
def rubrics(u=Depends(user)):
    rows = db.q("SELECT * FROM rubrics WHERE system=1 OR user_id=? ORDER BY system DESC,id", (u["id"],))
    for r in rows: r["criteria"] = json.loads(r["criteria"])
    return rows
class RubIn(BaseModel): name: str; qtype: str = "broad"; max_marks: float; criteria: List[dict]
@R.post("/rubrics")
def rubric_add(r: RubIn, u=Depends(user)):
    tot = round(sum(float(c.get("max", 0)) for c in r.criteria), 2)
    if not r.criteria or abs(tot - r.max_marks) > 0.01 or any(not str(c.get("name", "")).strip() for c in r.criteria): raise HTTPException(400, f"Criteria need names and must add up to {r.max_marks:g} marks (now {tot:g})")
    return {"id": db.ex("INSERT INTO rubrics(user_id,name,qtype,max_marks,criteria,system) VALUES(?,?,?,?,?,0)", (u["id"], r.name[:120], r.qtype, r.max_marks, json.dumps([dict(name=str(c["name"])[:80], max=float(c["max"])) for c in r.criteria])))}
@R.delete("/rubrics/{rid}")
def rubric_del(rid: int, u=Depends(user)): db.ex("DELETE FROM rubrics WHERE id=? AND user_id=? AND system=0", (rid, u["id"])); return {"ok": True}

def build_sub(u, d, text, source, file_key=None, ocr_conf=None, unclear=0):
    qtext = (d.get("question_text") or "").strip(); eqid = d.get("exam_question_id"); bqid = d.get("bank_question_id"); topic = d.get("topic_id"); course = d.get("course_id")
    if eqid:
        q = db.q("SELECT q.*,p.course_id FROM exam_questions q JOIN exam_papers p ON p.id=q.paper_id WHERE q.id=? AND q.user_id=?", (eqid, u["id"]), one=True)
        if not q: raise HTTPException(404, "Past question not found")
        qtext = qtext or q["text"]; topic = topic or q["topic_id"]; course = course or q["course_id"]; d["max_marks"] = d.get("max_marks") or q["marks"]
    if bqid:
        q = db.q("SELECT q.* FROM questions q JOIN documents dd ON dd.id=q.doc_id WHERE q.id=? AND dd.user_id=?", (bqid, u["id"]), one=True)
        if not q: raise HTTPException(404, "Question not found")
        qtext = qtext or q["question"]
    if len(qtext) < 5: raise HTTPException(400, "Question text is required")
    if not d.get("max_marks") or float(d["max_marks"]) <= 0: raise HTTPException(400, "Maximum marks required")
    own_course(course, u["id"]) if course else None
    return db.ex("INSERT INTO answer_submissions(user_id,course_id,topic_id,exam_question_id,bank_question_id,question_text,max_marks,rubric_id,expected_length,exam_type,language,answer_text,source,file_key,ocr_conf,ocr_unclear,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (u["id"], course, topic, eqid, bqid, qtext[:3000], float(d["max_marks"]), d.get("rubric_id"), (d.get("expected_length") or "")[:60], (d.get("exam_type") or "")[:20], d.get("language") or "english", text, source, file_key, ocr_conf, unclear, "needs_review" if source != "text" else "submitted"))

@R.post("/answers/submit")
async def submit(question_text: str = Form(""), max_marks: float = Form(0), answer_text: str = Form(""), course_id: Optional[int] = Form(None), topic_id: Optional[int] = Form(None),
                 exam_question_id: Optional[int] = Form(None), bank_question_id: Optional[int] = Form(None), rubric_id: Optional[int] = Form(None), expected_length: str = Form(""),
                 exam_type: str = Form(""), language: str = Form("english"), file: Optional[UploadFile] = File(None), upload_id: Optional[int] = Form(None), u=Depends(user)):
    if language not in ("english", "bangla", "bilingual"): raise HTTPException(400, "bad language")
    d = dict(question_text=question_text, max_marks=max_marks, course_id=course_id, topic_id=topic_id, exam_question_id=exam_question_id, bank_question_id=bank_question_id, rubric_id=rubric_id, expected_length=expected_length, exam_type=exam_type, language=language)
    if (file is not None and file.filename) or upload_id:
        name, data = await read_file(file if (file is not None and file.filename) else None, upload_id, u["id"]); mime = sniff(data)
        if mime is None: raise HTTPException(400, "Answer file must be PDF, PNG, JPG or WEBP")
        if not ocr.available(): raise HTTPException(400, "Handwritten/scanned answers need OCR: set GEMINI_API_KEY (or install Tesseract for printed text).")
        try:
            if mime == "application/pdf": pages = pdfproc.pdf_text_pages(data, u["id"], max_ocr=8); text = "\n\n".join(p[1] for p in pages); conf = min([p[2] for p in pages if p[1]] or [0.0])
            else: text, conf, _, _ = ocr.ocr_png(data, mime, u["id"], handwriting=True)
        except Exception as e: log_error("answer-ocr", e); raise HTTPException(502, f"OCR failed: {e}")
        unclear = len(re.findall(r"\[\[unclear", text))
        sid = build_sub(u, d, text, "pdf" if mime == "application/pdf" else "image", None, conf, unclear)
        key = f"answer/{sid}/original"; storage.put(key, data); db.ex("UPDATE answer_submissions SET file_key=? WHERE id=?", (key, sid))
        return {"id": sid, "needs_review": True, "ocr_confidence": conf, "unclear": unclear, "text": text, "warning": "Check the extracted text carefully. Low-confidence or unclear parts are marked [[unclear: ...]]." if conf < 0.8 or unclear else ""}
    if len(answer_text.strip()) < 3: raise HTTPException(400, "Write your answer or upload a file")
    return {"id": build_sub(u, d, answer_text.strip(), "text"), "needs_review": False}

@R.get("/answers")
def answers(u=Depends(user)):
    return db.q("SELECT s.id,s.question_text,s.max_marks,s.source,s.status,s.created,s.topic_id,t.name AS topic,e.total,e.id AS evaluation_id,e.confidence,e.mode FROM answer_submissions s LEFT JOIN topics t ON t.id=s.topic_id LEFT JOIN evaluations e ON e.id=(SELECT MAX(id) FROM evaluations WHERE submission_id=s.id) WHERE s.user_id=? ORDER BY s.id DESC LIMIT 200", (u["id"],))
@R.get("/answers/{sid}")
def answer(sid: int, u=Depends(user)):
    s = db.q("SELECT * FROM answer_submissions WHERE id=? AND user_id=?", (sid, u["id"]), one=True)
    if not s: raise HTTPException(404)
    s["evaluations"] = [dict(e, result=json.loads(e["result"])) for e in db.q("SELECT * FROM evaluations WHERE submission_id=? ORDER BY id DESC", (sid,))]; return s
@R.get("/answers/{sid}/file")
def answer_file(sid: int, u=Depends(user)):
    from fastapi.responses import Response
    s = db.q("SELECT file_key,source FROM answer_submissions WHERE id=? AND user_id=?", (sid, u["id"]), one=True)
    if not s or not s["file_key"]: raise HTTPException(404)
    data = storage.get(s["file_key"]); return Response(data, media_type=sniff(data) or "application/octet-stream")
class AnsEdit(BaseModel): answer_text: str
@R.patch("/answers/{sid}")
def answer_edit(sid: int, p: AnsEdit, u=Depends(user)):
    if not db.q("SELECT 1 FROM answer_submissions WHERE id=? AND user_id=?", (sid, u["id"]), one=True): raise HTTPException(404)
    # a corrected transcript is human-verified, so OCR doubt no longer blocks evaluation
    db.ex("UPDATE answer_submissions SET answer_text=?,status='submitted',ocr_conf=1,ocr_unclear=0 WHERE id=?", (p.answer_text, sid)); return {"ok": True}

@R.post("/answers/{sid}/evaluate")
def evaluate(sid: int, u=Depends(user)):
    s = db.q("SELECT * FROM answer_submissions WHERE id=? AND user_id=?", (sid, u["id"]), one=True)
    if not s: raise HTTPException(404)
    if s["status"] == "needs_review": raise HTTPException(409, "Review and confirm the OCR text first (Save corrected text).")
    qt = "numerical" if re.search(r"\b(calculate|compute|find the value)\b", s["question_text"], re.I) else None
    qrow = db.q("SELECT qtype FROM exam_questions WHERE id=?", (s["exam_question_id"],), one=True) if s["exam_question_id"] else None
    rub = evalx.pick_rubric(u["id"], (qrow or {}).get("qtype") or qt or "broad", s["max_marks"], s["rubric_id"])
    refs = evalx.retrieve_refs(u["id"], s["course_id"], s["question_text"])
    try: res, total, conf, mode = evalx.evaluate(s, refs, rub, u["id"])
    except ValueError as e: raise HTTPException(422, str(e))
    except Exception as e: log_error("evaluate", e); raise HTTPException(502, f"Evaluation failed: {str(e)[:300]}")
    eid = db.ex("INSERT INTO evaluations(submission_id,user_id,topic_id,total,max_marks,confidence,mode,result,model_answer) VALUES(?,?,?,?,?,?,?,?,?)", (sid, u["id"], s["topic_id"], total, s["max_marks"], conf, mode, json.dumps(res), res.get("improved_answer", "")))
    db.ex("UPDATE answer_submissions SET status='evaluated' WHERE id=?", (sid,))
    if mode == "ai": evalx.record_gaps(u["id"], s["topic_id"], [m["point"] for m in res.get("missing_points", [])][:10])   # keyword-mode terms are too noisy to count as knowledge gaps
    return {"id": eid, "total": total, "max": s["max_marks"], "confidence": conf, "mode": mode, "result": res, "label": "AI-estimated marks, not official examiner marks." if mode == "ai" else res["labelled"],
            "recommendations": evalx.recommendations(u["id"], s["topic_id"])}

@R.get("/evaluations/history")
def history(u=Depends(user)):
    rows = db.q("SELECT e.id,e.submission_id,e.total,e.max_marks,e.confidence,e.mode,e.created,t.name AS topic,s.question_text FROM evaluations e JOIN answer_submissions s ON s.id=e.submission_id LEFT JOIN topics t ON t.id=e.topic_id WHERE e.user_id=? ORDER BY e.id", (u["id"],))
    return rows
@R.get("/evaluations/performance")
def performance(u=Depends(user)):
    return dict(topics=evalx.topic_performance(u["id"]), gaps=db.q("SELECT g.id,g.point,g.times,g.last_seen,t.name AS topic FROM gaps g LEFT JOIN topics t ON t.id=g.topic_id WHERE g.user_id=? AND g.resolved=0 ORDER BY g.times DESC LIMIT 30", (u["id"],)),
                history=[dict(id=r["id"], pct=round(100 * r["total"] / r["max_marks"], 1) if r["max_marks"] else 0, created=r["created"], mode=r["mode"]) for r in db.q("SELECT id,total,max_marks,created,mode FROM evaluations WHERE user_id=? ORDER BY id", (u["id"],))])
@R.get("/evaluations/{eid}")
def evaluation(eid: int, u=Depends(user)):
    e = db.q("SELECT * FROM evaluations WHERE id=? AND user_id=?", (eid, u["id"]), one=True)
    if not e: raise HTTPException(404)
    e["result"] = json.loads(e["result"]); e["recommendations"] = evalx.recommendations(u["id"], e["topic_id"]); return e
class MA(BaseModel): marks: float = 5; language: str = "english"
@R.post("/evaluations/{eid}/model-answer")
def ma(eid: int, p: MA, u=Depends(user)):
    e = db.q("SELECT e.*,s.question_text,s.course_id FROM evaluations e JOIN answer_submissions s ON s.id=e.submission_id WHERE e.id=? AND e.user_id=?", (eid, u["id"]), one=True)
    if not e: raise HTTPException(404)
    if p.marks not in (2, 3, 5, 10) or p.language not in ("english", "bangla", "bilingual"): raise HTTPException(400, "marks must be 2, 3, 5 or 10")
    if not gemini.available(): raise HTTPException(400, "Model answers need GEMINI_API_KEY.")
    try: return evalx.model_answer(e["question_text"], p.marks, p.language, evalx.retrieve_refs(u["id"], e["course_id"], e["question_text"]), u["id"])
    except Exception as ex_: log_error("model-answer", ex_); raise HTTPException(502, str(ex_)[:300])
@R.get("/recommendations/topic/{tid}")
def rec(tid: int, u=Depends(user)): return evalx.recommendations(u["id"], tid)
