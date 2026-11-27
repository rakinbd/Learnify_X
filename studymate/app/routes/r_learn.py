import json, datetime as dt, re
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends, File, UploadFile
from pydantic import BaseModel, ValidationError
from .. import db, gemini, ai, learn, evalx, exam, config, ocr
from ..deps import user, own_doc, own_course, log_error
R = APIRouter()

def docs_of(uid, ids):
    ids = [int(i) for i in ids]
    rows = db.q(f"SELECT id,title FROM documents WHERE user_id=? AND deleted=0 AND status='ready' AND id IN ({','.join('?'*len(ids))})", [uid] + ids) if ids else []
    if len(rows) != len(set(ids)) or not rows: raise HTTPException(404, "Document not found")
    return rows

# ---------------- RAG chat ----------------
class ConvIn(BaseModel): doc_ids: List[int]; title: str = ""
@R.post("/conversations")
def conv_new(c: ConvIn, u=Depends(user)):
    docs = docs_of(u["id"], c.doc_ids)
    return {"id": db.ex("INSERT INTO conversations(user_id,title,doc_ids) VALUES(?,?,?)", (u["id"], (c.title or "Chat: " + ", ".join(d["title"] for d in docs))[:160], json.dumps(c.doc_ids)))}
@R.get("/conversations")
def convs(u=Depends(user)): return db.q("SELECT * FROM conversations WHERE user_id=? ORDER BY id DESC LIMIT 50", (u["id"],))
@R.get("/conversations/{cid}")
def conv(cid: int, u=Depends(user)):
    c = db.q("SELECT * FROM conversations WHERE id=? AND user_id=?", (cid, u["id"]), one=True)
    if not c: raise HTTPException(404)
    c["messages"] = [dict(m, citations=json.loads(m["citations"] or "[]")) for m in db.q("SELECT * FROM messages WHERE conv_id=? ORDER BY id", (cid,))]; return c
@R.delete("/conversations/{cid}")
def conv_del(cid: int, u=Depends(user)): db.ex("DELETE FROM conversations WHERE id=? AND user_id=?", (cid, u["id"])); return {"ok": True}
class Msg(BaseModel): message: str
@R.post("/conversations/{cid}/messages")
def send(cid: int, m: Msg, u=Depends(user)):
    c = db.q("SELECT * FROM conversations WHERE id=? AND user_id=?", (cid, u["id"]), one=True)
    if not c: raise HTTPException(404)
    if not m.message.strip(): raise HTTPException(400, "Empty message")
    ids = [d["id"] for d in docs_of(u["id"], json.loads(c["doc_ids"]))]
    try: r = learn.chat(u["id"], cid, m.message.strip(), ids)
    except Exception as e: log_error("chat", e); raise HTTPException(502, str(e)[:300])
    db.ex("INSERT INTO messages(conv_id,role,content) VALUES(?,?,?)", (cid, "user", m.message.strip()))
    mid = db.ex("INSERT INTO messages(conv_id,role,content,citations,verified) VALUES(?,?,?,?,?)", (cid, "assistant", r["answer"], json.dumps(r["citations"]), int(r["verified"])))
    return dict(id=mid, **r)

@R.post("/tutor/ocr")
async def tutor_ocr(image: UploadFile = File(...), u=Depends(user)):
    data = await image.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024: raise HTTPException(413, "Image is too large")
    if data.startswith(b"\x89PNG\r\n\x1a\n"): mime = "image/png"
    elif data[:3] == b"\xff\xd8\xff": mime = "image/jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP": mime = "image/webp"
    else: raise HTTPException(400, "Upload a PNG, JPG, or WEBP image")
    if not ocr.available(): raise HTTPException(400, "Image text extraction is unavailable. Configure Gemini or install Tesseract.")
    try: text, confidence, unclear, engine = ocr.ocr_png(data, mime, u["id"], handwriting=True)
    except Exception as e:
        log_error("tutor-ocr", e)
        raise HTTPException(502, f"Image text extraction failed: {str(e)[:250]}")
    return {"text": text, "confidence": confidence, "unclear": unclear, "engine": engine}

# ---------------- flashcards ----------------
@R.get("/flashcards")
def cards(due: bool = False, doc_id: Optional[int] = None, u=Depends(user)):
    sql = "SELECT * FROM flashcards WHERE user_id=?"; a = [u["id"]]
    if due: sql += " AND due<=?"; a.append(learn.today())
    if doc_id: sql += " AND doc_id=?"; a.append(doc_id)
    return db.q(sql + " ORDER BY due,id LIMIT 500", a)
class CardIn(BaseModel): front: str; back: str; kind: str = "qa"; doc_id: Optional[int] = None; topic_id: Optional[int] = None; page: Optional[int] = None
@R.post("/flashcards")
def card_add(c: CardIn, u=Depends(user)):
    if not c.front.strip() or not c.back.strip() or c.kind not in ("qa", "definition", "formula"): raise HTTPException(400, "bad card")
    if c.doc_id is not None: docs_of(u["id"], [c.doc_id])
    if c.topic_id is not None:
        topic = db.q("SELECT t.course_id FROM topics t JOIN courses c ON c.id=t.course_id WHERE t.id=? AND c.user_id=?", (c.topic_id, u["id"]), one=True)
        if not topic: raise HTTPException(404, "Topic not found")
        if c.doc_id is not None:
            doc = db.q("SELECT course_id FROM documents WHERE id=? AND user_id=?", (c.doc_id, u["id"]), one=True)
            if not doc or doc["course_id"] != topic["course_id"]: raise HTTPException(400, "Topic and document must belong to the same course")
    return {"id": db.ex("INSERT INTO flashcards(user_id,doc_id,topic_id,kind,front,back,page,source,due) VALUES(?,?,?,?,?,?,?,?,?)", (u["id"], c.doc_id, c.topic_id, c.kind, c.front[:1000], c.back[:2000], c.page, "manual", learn.today()))}
class GenCards(BaseModel): count: int = 15; topic_id: Optional[int] = None
@R.post("/documents/{doc_id}/flashcards")
def cards_gen(g: GenCards, d=Depends(own_doc), u=Depends(user)):
    units = db.q("SELECT * FROM units WHERE doc_id=? ORDER BY idx", (d["id"],)); n = max(1, min(g.count, 40))
    topic = None
    if g.topic_id is not None:
        topic = db.q("SELECT t.id,t.course_id,t.name,t.keywords FROM topics t JOIN courses c ON c.id=t.course_id WHERE t.id=? AND c.user_id=?", (g.topic_id, u["id"]), one=True)
        if not topic: raise HTTPException(404, "Topic not found")
        if d["course_id"] != topic["course_id"]: raise HTTPException(400, "Topic and document must belong to the same course")
        terms = [topic["name"].lower()] + [x.strip().lower() for x in (topic["keywords"] or "").split(",") if x.strip()]
        matching = [x for x in units if any(term in f"{x['title']}\n{x['text']}".lower() for term in terms)]
        if matching: units = matching
    context = "\n\n".join(f"## {x['title']}\n{x['text']}" for x in units)
    if topic: context = f"Focus on the syllabus topic '{topic['name']}'. Use only relevant facts from the source text.\n\n{context}"
    try: cs = ai.gen_flashcards(context, n, u["id"]) if ai.available() else ai.offline_flashcards(units, n); src = "ai" if ai.available() else "offline"
    except Exception as e: log_error("cards", e); raise HTTPException(502, str(e)[:300])
    for c in cs: db.ex("INSERT INTO flashcards(user_id,doc_id,topic_id,kind,front,back,page,source,due) VALUES(?,?,?,?,?,?,?,?,?)", (u["id"], d["id"], topic["id"] if topic else None, c.kind if c.kind in ("qa", "definition", "formula") else "qa", c.front[:1000], c.back[:2000], c.page, src, learn.today()))
    return {"created": len(cs), "source": src}
class Review(BaseModel): known: bool
@R.post("/flashcards/{cid}/review")
def review(cid: int, r: Review, u=Depends(user)):
    c = db.q("SELECT * FROM flashcards WHERE id=? AND user_id=?", (cid, u["id"]), one=True)
    if not c: raise HTTPException(404)
    n = learn.sm2(c, r.known); db.ex("UPDATE flashcards SET ease=?,interval=?,reps=?,lapses=?,due=? WHERE id=?", (n["ease"], n["interval"], n["reps"], n["lapses"], n["due"], cid))
    db.ex("INSERT INTO reviews(card_id,user_id,known) VALUES(?,?,?)", (cid, u["id"], int(r.known))); return n
@R.delete("/flashcards/{cid}")
def card_del(cid: int, u=Depends(user)): db.ex("DELETE FROM flashcards WHERE id=? AND user_id=?", (cid, u["id"])); return {"ok": True}

# ---------------- planner ----------------
class PlanIn(BaseModel): title: str = "Exam plan"; exam_date: str; hours_per_day: float = 2; course_id: Optional[int] = None; topic_id: Optional[int] = None; mode: str = "exam_focus"; doc_ids: List[int] = []
@R.post("/plans")
def plan_new(p: PlanIn, u=Depends(user)):
    try: d = dt.date.fromisoformat(p.exam_date)
    except ValueError: raise HTTPException(400, "exam_date must be YYYY-MM-DD")
    if d <= dt.date.today() or not 0.5 <= p.hours_per_day <= 14: raise HTTPException(400, "Exam date must be in the future and hours/day between 0.5 and 14")
    if p.mode not in ("exam_focus", "balanced", "revision_sprint"): raise HTTPException(400, "Unknown study mode")
    own_course(p.course_id, u["id"]) if p.course_id is not None else None
    if p.topic_id is not None:
        topic = db.q("SELECT t.id,t.course_id FROM topics t JOIN courses c ON c.id=t.course_id WHERE t.id=? AND c.user_id=?", (p.topic_id, u["id"]), one=True)
        if not topic: raise HTTPException(404, "Topic not found")
        if topic["course_id"] != p.course_id: raise HTTPException(400, "Topic must belong to the selected course")
    if p.doc_ids: docs_of(u["id"], p.doc_ids)
    try: tasks = learn.build_plan(u["id"], p.course_id, p.exam_date, p.hours_per_day, p.doc_ids, p.topic_id, p.mode)
    except ValueError as e: raise HTTPException(400, str(e))
    pid = db.ex("INSERT INTO plans(user_id,title,exam_date,course_id,topic_id,mode,hours_per_day) VALUES(?,?,?,?,?,?,?)", (u["id"], p.title[:120], p.exam_date, p.course_id, p.topic_id, p.mode, p.hours_per_day))
    for t in tasks: db.ex("INSERT INTO plan_tasks(plan_id,user_id,day,title,doc_id,topic_id,minutes,kind,reason) VALUES(?,?,?,?,?,?,?,?,?)", (pid, u["id"], t["day"], t["title"], t["doc_id"], t["topic_id"], t["minutes"], t["kind"], t["reason"]))
    return {"id": pid, "tasks": len(tasks)}
@R.get("/plans")
def plans(u=Depends(user)):
    rows = db.q("SELECT p.*,(SELECT COUNT(*) FROM plan_tasks t WHERE t.plan_id=p.id) AS total,(SELECT COUNT(*) FROM plan_tasks t WHERE t.plan_id=p.id AND t.done=1) AS done FROM plans p WHERE p.user_id=? ORDER BY p.exam_date", (u["id"],))
    for r in rows: r["days_left"] = (dt.date.fromisoformat(r["exam_date"]) - dt.date.today()).days
    return rows
@R.get("/plans/{pid}")
def plan(pid: int, u=Depends(user)):
    p = db.q("SELECT * FROM plans WHERE id=? AND user_id=?", (pid, u["id"]), one=True)
    if not p: raise HTTPException(404)
    p["days_left"] = (dt.date.fromisoformat(p["exam_date"]) - dt.date.today()).days
    p["tasks"] = db.q("SELECT * FROM plan_tasks WHERE plan_id=? ORDER BY day,id", (pid,)); return p
@R.delete("/plans/{pid}")
def plan_del(pid: int, u=Depends(user)): db.ex("DELETE FROM plans WHERE id=? AND user_id=?", (pid, u["id"])); return {"ok": True}
class Done(BaseModel): done: bool
@R.patch("/tasks/{tid}")
def task_done(tid: int, d: Done, u=Depends(user)):
    t = db.q("SELECT * FROM plan_tasks WHERE id=? AND user_id=?", (tid, u["id"]), one=True)
    if not t: raise HTTPException(404)
    db.ex("UPDATE plan_tasks SET done=? WHERE id=?", (int(d.done), tid)); return {"ok": True}
class Sess(BaseModel): minutes: float; doc_id: Optional[int] = None; topic_id: Optional[int] = None; kind: str = "study"
@R.post("/sessions")
def sess(s: Sess, u=Depends(user)):
    if not 0.1 <= s.minutes <= 600: raise HTTPException(400, "minutes out of range")
    db.ex("INSERT INTO study_sessions(user_id,doc_id,topic_id,minutes,kind) VALUES(?,?,?,?,?)", (u["id"], s.doc_id, s.topic_id, s.minutes, s.kind)); return {"ok": True}

# ---------------- mind maps ----------------
@R.post("/documents/{doc_id}/mindmap")
def mindmap(d=Depends(own_doc), u=Depends(user)):
    units = db.q("SELECT * FROM units WHERE doc_id=? ORDER BY idx", (d["id"],))
    if ai.available():
        try: tree = ai.gen_mindmap(d["title"], "\n\n".join(f"## {x['title']} (p.{x['page_start']})\n{x['text'][:3000]}" for x in units), u["id"]).model_dump(); src = "ai"
        except Exception as e: log_error("mindmap", e); raise HTTPException(502, str(e)[:300])
    else:
        tree = dict(root=dict(label=d["title"], summary="", children=[dict(label=x["title"], summary=f"p.{x['page_start']}", children=[]) for x in units]), relations=[]); src = "structure"
    return {"id": db.ex("INSERT INTO mindmaps(doc_id,user_id,title,tree,source) VALUES(?,?,?,?,?)", (d["id"], u["id"], d["title"], json.dumps(tree), src)), "tree": tree, "source": src}
@R.get("/mindmaps")
def all_mindmaps(u=Depends(user)): return [dict(m, tree=json.loads(m["tree"])) for m in db.q("SELECT * FROM mindmaps WHERE user_id=? ORDER BY id DESC", (u["id"],))]
@R.get("/documents/{doc_id}/mindmaps")
def mindmaps(d=Depends(own_doc)): return [dict(m, tree=json.loads(m["tree"])) for m in db.q("SELECT * FROM mindmaps WHERE doc_id=? ORDER BY id DESC", (d["id"],))]
class MindMapGenerate(BaseModel):
    source: str
    doc_id: Optional[int] = None
    topic_id: Optional[int] = None
    note_id: Optional[int] = None
    title: str = ""
    prompt: str = ""

def _outline_tree(title, text):
    groups = []
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line: continue
        if line.startswith("#"):
            label = line.lstrip("#").strip()
            if label:
                current = {"label": label[:80], "summary": "", "children": []}; groups.append(current)
        elif line.startswith(("-", "*", "•")):
            label = line.lstrip("-*• ").strip()
            if label:
                node = {"label": label[:80], "summary": "", "children": []}
                if current is None: groups.append(node)
                else: current["children"].append(node)
        elif current:
            summary = re.sub(r"[*_`]+", "", line).strip()
            if summary: current["summary"] = (current["summary"] + " " + summary).strip()[:240]
        elif current is None and not groups:
            groups.extend({"label": part.strip()[:80], "summary": "", "children": []}
                          for part in re.split(r"[\n.;]+", line) if part.strip())
    if not groups:
        groups = [{"label": title[:80], "summary": "", "children": []}]
    return {"root": {"label": title[:160], "summary": "Organized from the provided outline.", "children": groups[:12]}, "relations": []}

def _save_mindmap(uid, title, tree, source, doc_id=None):
    mid = db.ex("INSERT INTO mindmaps(doc_id,user_id,title,tree,source) VALUES(?,?,?,?,?)",
                (doc_id, uid, title[:160], json.dumps(tree), source))
    return {"id": mid, "doc_id": doc_id, "title": title[:160], "tree": tree, "source": source}

@R.post("/mindmaps/generate")
def mindmap_generate(req: MindMapGenerate, u=Depends(user)):
    if req.source == "topic":
        if req.topic_id is None: raise HTTPException(400, "Choose a syllabus topic")
        root = db.q("SELECT t.*,c.user_id FROM topics t JOIN courses c ON c.id=t.course_id WHERE t.id=? AND c.user_id=?", (req.topic_id, u["id"]), one=True)
        if not root: raise HTTPException(404, "Topic not found")
        rows = db.q("SELECT id,parent_id,name,keywords FROM topics WHERE course_id=? ORDER BY id", (root["course_id"],))
        children = {}
        for row in rows: children.setdefault(row["parent_id"], []).append(row)
        def branch(row, depth=0):
            return {"label": row["name"], "summary": row["keywords"] or "", "children": [branch(child, depth + 1) for child in children.get(row["id"], [])[:8]] if depth < 3 else []}
        tree = {"root": branch(root), "relations": []}
        return _save_mindmap(u["id"], req.title.strip() or root["name"], tree, "syllabus")
    if req.source == "note":
        if req.note_id is None: raise HTTPException(400, "Choose a saved note")
        note = db.q("SELECT n.*,d.title AS doc_title,d.id AS owner_doc_id FROM notes n JOIN documents d ON d.id=n.doc_id WHERE n.id=? AND d.user_id=? AND d.deleted=0", (req.note_id, u["id"]), one=True)
        if not note: raise HTTPException(404, "Note not found")
        if note["status"] != "ready": raise HTTPException(409, "Note is not ready")
        blocks = json.loads(note["content"] or "[]")
        text = "\n\n".join(f"## {block.get('title', 'Study notes')}\n{block.get('md', '')}" for block in blocks)
        title = req.title.strip() or f"{note['doc_title']} · {note['mode']} notes"
        source = "notes"
        if ai.available():
            try: tree = ai.gen_mindmap(title, text, u["id"]).model_dump(); source = "ai"
            except Exception as e: log_error("mindmap-note", e); raise HTTPException(502, str(e)[:300])
        else: tree = _outline_tree(title, text)
        return _save_mindmap(u["id"], title, tree, source, note["owner_doc_id"])
    if req.source == "suggestion":
        title, prompt = req.title.strip(), req.prompt.strip()
        if not title or len(title) > 160: raise HTTPException(400, "Enter a mind map title (up to 160 characters)")
        if len(prompt) < 8 or len(prompt) > 10000: raise HTTPException(400, "Add an outline or description between 8 and 10000 characters")
        source = "outline"
        if ai.available():
            try: tree = ai.gen_mindmap(title, prompt, u["id"]).model_dump(); source = "ai"
            except Exception as e: log_error("mindmap-suggestion", e); raise HTTPException(502, str(e)[:300])
        else: tree = _outline_tree(title, prompt)
        return _save_mindmap(u["id"], title, tree, source)
    raise HTTPException(400, "Choose a supported source: topic, note, or suggestion")

@R.delete("/mindmaps/{mid}")
def mm_del(mid: int, u=Depends(user)): db.ex("DELETE FROM mindmaps WHERE id=? AND user_id=?", (mid, u["id"])); return {"ok": True}
class MindMapPatch(BaseModel):
    title: Optional[str] = None
    tree: Optional[dict] = None
@R.patch("/mindmaps/{mid}")
def mindmap_patch(mid: int, req: MindMapPatch, u=Depends(user)):
    if req.title is None and req.tree is None: raise HTTPException(400, "No mind map changes provided")
    if not db.q("SELECT id FROM mindmaps WHERE id=? AND user_id=?", (mid, u["id"]), one=True): raise HTTPException(404, "Mind map not found")
    title = None
    if req.title is not None:
        title = req.title.strip()
        if not title or len(title) > 160: raise HTTPException(400, "Mind map title must be between 1 and 160 characters")
    tree = None
    if req.tree is not None:
        try: tree = ai.MapOut.model_validate(req.tree).model_dump()
        except ValidationError as e: raise HTTPException(400, "Invalid mind map tree") from e
    if title is not None: db.ex("UPDATE mindmaps SET title=? WHERE id=?", (title, mid))
    if tree is not None: db.ex("UPDATE mindmaps SET tree=? WHERE id=?", (json.dumps(tree), mid))
    return {"ok": True}

# ---------------- multi-document ----------------
class Multi(BaseModel): doc_ids: List[int]
@R.post("/multi/compare")
def multi(m: Multi, u=Depends(user)):
    if not 2 <= len(m.doc_ids) <= 5: raise HTTPException(400, "Choose 2 to 5 documents")
    docs_of(u["id"], m.doc_ids)
    try: return learn.compare_docs(u["id"], m.doc_ids)
    except ValueError as e: raise HTTPException(400, str(e))
@R.post("/multi/notes")
def multi_notes(m: Multi, u=Depends(user)):
    docs = docs_of(u["id"], m.doc_ids); out = []
    for d in docs:
        for x in db.q("SELECT title,page_start,text FROM units WHERE doc_id=? ORDER BY idx", (d["id"],)):
            out.append(dict(doc_id=d["id"], doc=d["title"], title=x["title"], page=x["page_start"], md=ai.offline_notes(x["title"], x["text"], "short") if not ai.available() else ai.notes_for_unit(x["title"], x["text"], "short", "english", False, u["id"])))
    return {"blocks": out}
class MultiQ(BaseModel): doc_ids: List[int]; count: int = 10; difficulty: str = "medium"; types: List[str] = ["analytical", "short"]
@R.post("/multi/questions")
def multi_q(m: MultiQ, u=Depends(user)):
    if not ai.available(): raise HTTPException(400, "Cross-document questions need GEMINI_API_KEY.")
    docs = docs_of(u["id"], m.doc_ids)
    ctx = "\n\n".join(f"### [{d['title']}]\n" + "\n".join(f"## {x['title']}\n{x['text'][:4000]}" for x in db.q("SELECT title,text FROM units WHERE doc_id=? ORDER BY idx LIMIT 12", (d["id"],))) for d in docs)
    items = ai.gen_questions("Create questions that compare or connect the documents below; name the source document in each explanation.\n\n" + ctx, [t for t in m.types if t in ai.QTYPES] or ["analytical"], max(1, min(m.count, 30)), m.difficulty, True, True, u["id"])
    for it in items: db.ex("INSERT INTO questions(doc_id,qtype,difficulty,question,options,answer,explanation,page,topic,source) VALUES(?,?,?,?,?,?,?,?,?,?)", (docs[0]["id"], it["qtype"], it["difficulty"], it["question"], json.dumps(it["options"]), it["answer"], it["explanation"], it["page"], "cross-document", "ai"))
    return {"created": len(items), "note": f"Saved in the Question Bank of '{docs[0]['title']}'."}

# ---------------- dashboard & analytics ----------------
@R.get("/analytics")
def analytics(u=Depends(user)): return learn.analytics(u["id"])
@R.get("/dashboard")
def dashboard(u=Depends(user)):
    uid = u["id"]; a = learn.analytics(uid)
    return dict(name=u["name"], recent_docs=db.q("SELECT id,title,pages,last_opened FROM documents WHERE user_id=? AND deleted=0 AND last_opened IS NOT NULL ORDER BY last_opened DESC LIMIT 5", (uid,)),
                counts=dict(documents=db.q("SELECT COUNT(*) AS c FROM documents WHERE user_id=? AND deleted=0", (uid,), one=True)["c"], papers=db.q("SELECT COUNT(*) AS c FROM exam_papers WHERE user_id=? AND deleted=0", (uid,), one=True)["c"], evaluations=db.q("SELECT COUNT(*) AS c FROM evaluations WHERE user_id=?", (uid,), one=True)["c"]),
                upcoming_tasks=db.q("SELECT id,title,day,minutes,kind FROM plan_tasks WHERE user_id=? AND done=0 AND day>=? ORDER BY day,id LIMIT 6", (uid, learn.today())),
                due_cards=a["flashcards"]["due"], study_hours_30d=a["study_hours_30d"], consistency_days_30=a["consistency_days_30"], weak_topics=a["weak_topics"][:5],
                recent_exam=db.q("SELECT p.id,p.title,p.exam_type,p.academic_year,p.status,p.course_id FROM exam_papers p WHERE p.user_id=? AND p.deleted=0 ORDER BY p.id DESC LIMIT 3", (uid,)),
                recent_evals=db.q("SELECT e.id,e.total,e.max_marks,e.mode,e.created,s.question_text FROM evaluations e JOIN answer_submissions s ON s.id=e.submission_id WHERE e.user_id=? ORDER BY e.id DESC LIMIT 4", (uid,)))
