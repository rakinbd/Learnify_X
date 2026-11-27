import json, re, os, mimetypes
from typing import List, Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Response, Query
from pydantic import BaseModel
from urllib.parse import quote
from .. import db, storage, pdfproc, ai, config, gemini
from ..deps import user, own_doc, own_course, log_error, hash_pw, new_token
import secrets
R = APIRouter()

# ---------- auth ----------
class Cred(BaseModel): email: str; password: str; name: str = ""
@R.post("/register")
def register(c: Cred):
    email = c.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) or len(c.password) < 8: raise HTTPException(400, "Valid email and a password of 8+ characters required")
    if db.q("SELECT 1 FROM users WHERE email=?", (email,), one=True): raise HTTPException(409, "Email already registered")
    salt = secrets.token_hex(8); role = "admin" if email in config.ADMIN_EMAILS() else "student"
    uid = db.ex("INSERT INTO users(email,name,pw_hash,salt,role) VALUES(?,?,?,?,?)", (email, c.name or email.split("@")[0], hash_pw(c.password, salt), salt, role))
    return {"token": new_token(uid)}
@R.post("/login")
def login(c: Cred):
    u = db.q("SELECT * FROM users WHERE email=?", (c.email.strip().lower(),), one=True)
    if not u or u["disabled"] or hash_pw(c.password, u["salt"]) != u["pw_hash"]: raise HTTPException(401, "Wrong email or password")
    if u["email"] in config.ADMIN_EMAILS() and u["role"] != "admin": db.ex("UPDATE users SET role='admin' WHERE id=?", (u["id"],))
    return {"token": new_token(u["id"])}
@R.post("/logout")
def logout(u=Depends(user)): db.ex("DELETE FROM sessions WHERE user_id=?", (u["id"],)); return {"ok": True}
@R.get("/me")
def me(u=Depends(user)): return {"name": u["name"], "email": u["email"], "role": u["role"], "ai": gemini.available(), "model": config.GEMINI_MODEL() if gemini.available() else None}

# ---------- chunked upload (works under serverless request-size limits) ----------
@R.post("/uploads")
def up_init(filename: str = Form(...), u=Depends(user)): return {"id": db.ex("INSERT INTO uploads(user_id,filename) VALUES(?,?)", (u["id"], filename[:200]))}
from fastapi import Request
@R.put("/uploads/{uid}/chunk/{n}")
async def up_chunk2(uid: int, n: int, request: Request, u=Depends(user)):
    if not db.q("SELECT 1 FROM uploads WHERE id=? AND user_id=?", (uid, u["id"]), one=True): raise HTTPException(404, "No such upload")
    data = await request.body()
    if len(data) > 3_500_000: raise HTTPException(413, "Chunk too large")
    storage.put(f"upload/{uid}/{n:05d}", data); db.ex("UPDATE uploads SET chunks=MAX(chunks, ?) WHERE id=?" if not db.IS_PG else "UPDATE uploads SET chunks=GREATEST(chunks, ?) WHERE id=?", (n + 1, uid)); return {"ok": True}

def assemble(upload_id, uid):
    up = db.q("SELECT * FROM uploads WHERE id=? AND user_id=?", (upload_id, uid), one=True)
    if not up: raise HTTPException(404, "No such upload")
    parts = [storage.get(f"upload/{upload_id}/{i:05d}") for i in range(up["chunks"])]
    if any(p is None for p in parts) or not parts: raise HTTPException(400, "Upload incomplete")
    storage.delete_prefix(f"upload/{upload_id}/"); data = b"".join(parts)
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024: raise HTTPException(413, f"File larger than {config.MAX_UPLOAD_MB} MB")
    return up["filename"], data

async def read_file(file, upload_id, uid):
    if upload_id: return assemble(upload_id, uid)
    if file is None: raise HTTPException(400, "No file")
    data = await file.read()
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024: raise HTTPException(413, f"File larger than {config.MAX_UPLOAD_MB} MB")
    return file.filename or "file", data

# ---------- courses & syllabus ----------
class CourseIn(BaseModel): name: str; university: str = ""; department: str = ""; code: str = ""; semester: str = ""
@R.get("/courses")
def courses(u=Depends(user)): return db.q("SELECT * FROM courses WHERE user_id=? ORDER BY id DESC", (u["id"],))
@R.post("/courses")
def course_add(c: CourseIn, u=Depends(user)):
    if not c.name.strip(): raise HTTPException(400, "Course name required")
    return {"id": db.ex("INSERT INTO courses(user_id,university,department,name,code,semester) VALUES(?,?,?,?,?,?)", (u["id"], c.university[:120], c.department[:120], c.name[:160], c.code[:40], c.semester[:40]))}
@R.delete("/courses/{cid}")
def course_del(cid: int, u=Depends(user)):
    own_course(cid, u["id"]); db.ex("UPDATE documents SET course_id=NULL WHERE course_id=?", (cid,)); db.ex("DELETE FROM courses WHERE id=?", (cid,)); return {"ok": True}
class TopicIn(BaseModel): name: str; kind: str = "topic"; parent_id: Optional[int] = None; keywords: str = ""; weight: float = 1
@R.get("/courses/{cid}/topics")
def topics(cid: int, u=Depends(user)): own_course(cid, u["id"]); return db.q("SELECT * FROM topics WHERE course_id=? ORDER BY id", (cid,))
@R.post("/courses/{cid}/topics")
def topic_add(cid: int, t: TopicIn, u=Depends(user)):
    own_course(cid, u["id"])
    if t.kind not in ("chapter", "topic", "subtopic") or not t.name.strip(): raise HTTPException(400, "bad topic")
    return {"id": db.ex("INSERT INTO topics(course_id,parent_id,name,kind,keywords,weight) VALUES(?,?,?,?,?,?)", (cid, t.parent_id, t.name[:160], t.kind, t.keywords[:400], t.weight))}
class SyllabusIn(BaseModel): text: str
@R.post("/courses/{cid}/syllabus")
def syllabus_import(cid: int, s: SyllabusIn, u=Depends(user)):
    """Paste an outline: lines starting 'Chapter ...' (or no indent) are chapters, indented/dashed lines are topics (further indent = subtopics). Optional ' : kw1, kw2' keywords."""
    own_course(cid, u["id"]); stack = []; n = 0
    for raw in s.text.splitlines():
        if not raw.strip(): continue
        ind = len(raw) - len(raw.lstrip(" \t-*")); name = raw.strip(" \t-*•"); kw = ""
        if ":" in name: name, kw = [x.strip() for x in name.split(":", 1)]
        level = 0 if (ind == 0 or re.match(r"(?i)chapter|unit|module", name)) else (1 if ind <= 4 else 2)
        while len(stack) > level: stack.pop()
        kind = ["chapter", "topic", "subtopic"][min(level, 2)]
        tid = db.ex("INSERT INTO topics(course_id,parent_id,name,kind,keywords,weight) VALUES(?,?,?,?,?,1)", (cid, stack[-1] if stack else None, name[:160], kind, kw[:400])); stack.append(tid); n += 1
    return {"created": n}
@R.post("/courses/{cid}/syllabus-from-document/{doc_id}")
def syllabus_from_doc(cid: int, doc_id: int, u=Depends(user)):
    own_course(cid, u["id"]); d = db.q("SELECT id FROM documents WHERE id=? AND user_id=?", (doc_id, u["id"]), one=True)
    if not d: raise HTTPException(404)
    n = 0
    for un in db.q("SELECT title,level FROM units WHERE doc_id=? ORDER BY idx", (doc_id,)):
        db.ex("INSERT INTO topics(course_id,name,kind,keywords,weight) VALUES(?,?,?,?,1)", (cid, un["title"][:160], "chapter" if un["level"] == 1 else "topic", "")); n += 1
    return {"created": n}
@R.delete("/topics/{tid}")
def topic_del(tid: int, u=Depends(user)):
    db.ex("DELETE FROM topics WHERE id=? AND course_id IN (SELECT id FROM courses WHERE user_id=?)", (tid, u["id"])); return {"ok": True}
class TopicPatch(BaseModel): name: Optional[str] = None; keywords: Optional[str] = None; weight: Optional[float] = None
@R.patch("/topics/{tid}")
def topic_patch(tid: int, p: TopicPatch, u=Depends(user)):
    t = db.q("SELECT t.id FROM topics t JOIN courses c ON c.id=t.course_id WHERE t.id=? AND c.user_id=?", (tid, u["id"]), one=True)
    if not t: raise HTTPException(404)
    for k in ("name", "keywords", "weight"):
        if getattr(p, k) is not None: db.ex(f"UPDATE topics SET {k}=? WHERE id=?", (getattr(p, k), tid))
    return {"ok": True}

# ---------- documents ----------
@R.post("/documents")
async def upload(file: Optional[UploadFile] = File(None), upload_id: Optional[int] = Form(None), fig_option: str = Form("important"),
                 course_id: Optional[int] = Form(None), category: str = Form(""), u=Depends(user)):
    if fig_option not in ("important", "all", "diagrams", "tables", "manual"): raise HTTPException(400, "bad fig_option")
    own_course(course_id, u["id"])
    name, data = await read_file(file, upload_id, u["id"])
    ext = os.path.splitext(name)[1].lower()
    is_pdf = data.startswith(b"%PDF")
    is_docx = ext == ".docx" or (data.startswith(b"PK\x03\x04") and ext != ".pdf")
    if not is_pdf and not is_docx: raise HTTPException(400, "Only PDF and DOCX files are accepted")
    did = db.ex("INSERT INTO documents(user_id,course_id,category,title,filename,pages,status,fig_option) VALUES(?,?,?,?,?,?,?,?)",
                (u["id"], course_id, category[:60], os.path.splitext(name)[0][:200], name[:200], 0, "processing", fig_option))
    storage.put(f"doc/{did}/original{'.docx' if is_docx else '.pdf'}", data)
    try:
        n, title = pdfproc.analyse_docx(did, data, name) if is_docx else pdfproc.analyse(did, data, fig_option, u["id"])
        db.ex("UPDATE documents SET status='ready', pages=?, title=? WHERE id=?", (n, title[:200], did))
    except Exception as e:
        log_error("analyse", e); db.ex("UPDATE documents SET status='error', error=? WHERE id=?", (str(e)[:500], did))
    return {"id": did}

@R.get("/documents")
def list_docs(q: str = "", course_id: Optional[int] = None, category: str = "", recent: bool = False, u=Depends(user)):
    sql = "SELECT id,title,filename,pages,status,error,course_id,category,last_opened,created FROM documents WHERE user_id=? AND deleted=0"; a = [u["id"]]
    if course_id: sql += " AND course_id=?"; a.append(course_id)
    if category: sql += " AND category=?"; a.append(category)
    if q:
        sql += " AND (LOWER(title) LIKE ? OR id IN (SELECT doc_id FROM units WHERE LOWER(title) LIKE ? OR LOWER(text) LIKE ?))"; like = f"%{q.lower()}%"; a += [like, like, like]
    sql += " AND last_opened IS NOT NULL ORDER BY last_opened DESC LIMIT 8" if recent else " ORDER BY id DESC"
    return db.q(sql, a)

@R.get("/documents/{doc_id}")
def get_doc(d=Depends(own_doc)):
    db.ex("UPDATE documents SET last_opened=CURRENT_TIMESTAMP WHERE id=?", (d["id"],))
    units = db.q("SELECT id,idx,title,level,page_start,page_end,length(text) AS chars FROM units WHERE doc_id=? ORDER BY idx", (d["id"],))
    figs = db.q("SELECT id,unit_id,page,kind,x0,y0,x1,y1,width,height,caption,score,selected FROM figures WHERE doc_id=? ORDER BY page,y0", (d["id"],))
    return {**d, "units": units, "figures": figs}

class DocPatch(BaseModel): title: Optional[str] = None; course_id: Optional[int] = None; category: Optional[str] = None
@R.patch("/documents/{doc_id}")
def doc_patch(p: DocPatch, d=Depends(own_doc), u=Depends(user)):
    if p.title is not None: db.ex("UPDATE documents SET title=? WHERE id=?", (p.title[:200], d["id"]))
    if p.category is not None: db.ex("UPDATE documents SET category=? WHERE id=?", (p.category[:60], d["id"]))
    if p.course_id is not None: own_course(p.course_id, u["id"]); db.ex("UPDATE documents SET course_id=? WHERE id=?", (p.course_id, d["id"]))
    return {"ok": True}
@R.delete("/documents/{doc_id}")
def del_doc(d=Depends(own_doc)): db.ex("UPDATE documents SET deleted=1 WHERE id=?", (d["id"],)); return {"ok": True}

@R.get("/documents/{doc_id}/page/{page}.png")
def page_img(page: int, d=Depends(own_doc)):
    if not 1 <= page <= (d["pages"] or 0): raise HTTPException(404, "No such page")
    key = f"doc/{d['id']}/page_{page}.png"; png = storage.get(key)
    if png is None: png = pdfproc.render_page(storage.get(f"doc/{d['id']}/original.pdf"), page); storage.put(key, png)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
@R.get("/documents/{doc_id}/pdf")
def pdf_file(d=Depends(own_doc)):
    ext = ".docx" if (d["filename"] or "").lower().endswith(".docx") else ".pdf"
    data = storage.get(f"doc/{d['id']}/original{ext}")
    if data is None: raise HTTPException(404, "Original file not found")
    media_type = mimetypes.guess_type(d["filename"] or "")[0] or "application/octet-stream"
    return Response(data, media_type=media_type, headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(d['filename'] or 'document', safe='')}"})

@R.get("/documents/{doc_id}/download")
def download_doc(d=Depends(own_doc)):
    ext = ".docx" if (d["filename"] or "").lower().endswith(".docx") else ".pdf"
    data = storage.get(f"doc/{d['id']}/original{ext}")
    if data is None: raise HTTPException(404, "Original file not found")
    media_type = mimetypes.guess_type(d["filename"] or "")[0] or "application/octet-stream"
    return Response(data, media_type=media_type, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(d['filename'] or 'document', safe='')}"})

# ---------- figures ----------
@R.get("/figures/{fid}/image")
def fig_img(fid: int, u=Depends(user)):
    f = db.q("SELECT f.path FROM figures f JOIN documents d ON d.id=f.doc_id WHERE f.id=? AND d.user_id=?", (fid, u["id"]), one=True)
    data = storage.get(f["path"]) if f else None
    if not data: raise HTTPException(404)
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
class FigPatch(BaseModel): selected: Optional[bool] = None; caption: Optional[str] = None
@R.patch("/figures/{fid}")
def fig_patch(fid: int, p: FigPatch, u=Depends(user)):
    if not db.q("SELECT f.id FROM figures f JOIN documents d ON d.id=f.doc_id WHERE f.id=? AND d.user_id=?", (fid, u["id"]), one=True): raise HTTPException(404)
    if p.selected is not None: db.ex("UPDATE figures SET selected=? WHERE id=?", (int(p.selected), fid))
    if p.caption is not None: db.ex("UPDATE figures SET caption=? WHERE id=?", (p.caption[:300], fid))
    return {"ok": True}
class ManualFig(BaseModel): page: int; x0: float; y0: float; x1: float; y1: float; caption: str = ""
@R.post("/documents/{doc_id}/figures")
def manual_fig(p: ManualFig, d=Depends(own_doc)):
    if not 1 <= p.page <= d["pages"] or p.x1 - p.x0 < 10 or p.y1 - p.y0 < 10: raise HTTPException(400, "bad box")
    unit = db.q("SELECT id FROM units WHERE doc_id=? AND (page_start<? OR (page_start=? AND y<=?)) ORDER BY page_start DESC, y DESC LIMIT 1", (d["id"], p.page, p.page, p.y0), one=True) or db.q("SELECT id FROM units WHERE doc_id=? ORDER BY idx LIMIT 1", (d["id"],), one=True)
    fid = db.ex("INSERT INTO figures(doc_id,unit_id,page,kind,x0,y0,x1,y1,width,height,caption,score,selected,path) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (d["id"], unit["id"], p.page, "manual", p.x0, p.y0, p.x1, p.y1, 0, 0, p.caption[:300], 0, 1, ""))
    png, w, h = pdfproc.crop_manual(storage.get(f"doc/{d['id']}/original.pdf"), p.page, (p.x0, p.y0, p.x1, p.y1)); key = f"doc/{d['id']}/fig_{fid}.png"; storage.put(key, png)
    db.ex("UPDATE figures SET width=?,height=?,path=? WHERE id=?", (w, h, key, fid)); return {"id": fid}

# ---------- notes (client-driven steps: safe on serverless, shows real progress) ----------
class NotesReq(BaseModel): mode: str = "medium"; language: str = "english"; simple: bool = False; unit_ids: Optional[List[int]] = None
@R.post("/documents/{doc_id}/notes")
def make_notes(req: NotesReq, d=Depends(own_doc)):
    if req.mode not in ai.MODES or req.language not in ai.LANG: raise HTTPException(400, "bad mode/language")
    if d["status"] != "ready": raise HTTPException(409, "Document is not ready")
    if not ai.available(): raise HTTPException(400, "GEMINI_API_KEY is not configured on the server. Please set a valid GEMINI_API_KEY to generate AI Smart Notes.")
    units = db.q("SELECT id FROM units WHERE doc_id=? ORDER BY idx", (d["id"],)); ids = [x["id"] for x in units if not req.unit_ids or x["id"] in req.unit_ids]
    plan = [0] if req.mode == "quick" else ids
    nid = db.ex("INSERT INTO notes(doc_id,mode,language,simple,status,source,content,plan,done,total) VALUES(?,?,?,?,?,?,?,?,?,?)", (d["id"], req.mode, req.language, int(req.simple), "processing", "ai", "[]", json.dumps(plan), 0, len(plan)))
    return {"id": nid, "total": len(plan)}
@R.post("/notes/{nid}/step")
def notes_step(nid: int, u=Depends(user)):
    n = db.q("SELECT n.* FROM notes n JOIN documents d ON d.id=n.doc_id WHERE n.id=? AND d.user_id=?", (nid, u["id"]), one=True)
    if not n: raise HTTPException(404)
    if n["status"] != "processing": return {"status": n["status"], "done": n["done"], "total": n["total"]}
    plan, content = json.loads(n["plan"]), json.loads(n["content"])
    try:
        if not ai.available():
            raise gemini.AIUnavailable("GEMINI_API_KEY is not configured on the server. Please set a valid GEMINI_API_KEY.")
        todo = plan[n["done"]: n["done"] + 1]
        for uid_ in todo:
            if n["mode"] == "quick":
                us = db.q("SELECT * FROM units WHERE doc_id=? ORDER BY idx", (n["doc_id"],)); whole = "\n\n".join(f"## {x['title']}\n{x['text']}" for x in us)
                md = ai.notes_for_unit("Whole document", whole, "quick", n["language"], bool(n["simple"]), u["id"], page_start=us[0]["page_start"], page_end=us[-1]["page_end"])
                content.append(dict(unit_id=None, title="Quick Summary", page_start=us[0]["page_start"], page_end=us[-1]["page_end"], md=md))
            else:
                x = db.q("SELECT * FROM units WHERE id=?", (uid_,), one=True)
                if len(x["text"].strip()) < 40: continue
                md = ai.notes_for_unit(x["title"], x["text"], n["mode"], n["language"], bool(n["simple"]), u["id"], page_start=x["page_start"], page_end=x["page_end"])
                content.append(dict(unit_id=x["id"], title=x["title"], page_start=x["page_start"], page_end=x["page_end"], md=md))
        done = n["done"] + len(todo); status = "ready" if done >= n["total"] else "processing"
        db.ex("UPDATE notes SET content=?,done=?,status=? WHERE id=?", (json.dumps(content), done, status, nid))
        return {"status": status, "done": done, "total": n["total"]}
    except Exception as e:
        log_error("notes", e); db.ex("UPDATE notes SET status='error', error=? WHERE id=?", (str(e)[:400], nid)); return {"status": "error", "error": str(e)[:300], "done": n["done"], "total": n["total"]}
@R.get("/documents/{doc_id}/notes")
def list_notes(d=Depends(own_doc)):
    rows = db.q("SELECT id,doc_id,mode,language,simple,status,error,source,content,done,total,created FROM notes WHERE doc_id=? ORDER BY id DESC", (d["id"],))
    for r in rows: r["content"] = json.loads(r["content"]) if r["content"] else []
    return rows
@R.delete("/notes/{nid}")
def del_notes(nid: int, u=Depends(user)):
    db.ex("DELETE FROM notes WHERE id=? AND doc_id IN (SELECT id FROM documents WHERE user_id=?)", (nid, u["id"])); return {"ok": True}
@R.get("/notes/{nid}/script")
def audio_script(nid: int, u=Depends(user)):
    n = db.q("SELECT n.content,n.language FROM notes n JOIN documents d ON d.id=n.doc_id WHERE n.id=? AND d.user_id=?", (nid, u["id"]), one=True)
    if not n: raise HTTPException(404)
    parts = []
    for b in json.loads(n["content"] or "[]"):
        t = re.sub(r"\$\$?[^$]+\$\$?", " formula ", b["md"]); t = re.sub(r"[#*>`|_-]{1,}", " ", t); t = re.sub(r"\(p\.\d+\)", "", t)
        parts.append(b["title"] + ". " + re.sub(r"\s+", " ", t).strip())
    return {"language": n["language"], "parts": parts}
class AudioPos(BaseModel): position: int = 0; seconds: float = 0
@R.put("/notes/{nid}/audio-progress")
def audio_save(nid: int, p: AudioPos, u=Depends(user)):
    r = db.q("SELECT id FROM audio_progress WHERE user_id=? AND note_id=?", (u["id"], nid), one=True)
    if r: db.ex("UPDATE audio_progress SET position=?,seconds=?,updated=CURRENT_TIMESTAMP WHERE id=?", (p.position, p.seconds, r["id"]))
    else: db.ex("INSERT INTO audio_progress(user_id,note_id,position,seconds) VALUES(?,?,?,?)", (u["id"], nid, p.position, p.seconds))
    return {"ok": True}
@R.get("/notes/{nid}/audio-progress")
def audio_get(nid: int, u=Depends(user)): return db.q("SELECT position,seconds FROM audio_progress WHERE user_id=? AND note_id=?", (u["id"], nid), one=True) or {"position": 0, "seconds": 0}

# ---------- question bank ----------
class QReq(BaseModel): types: List[str] = ["mcq"]; count: int = 10; difficulty: str = "medium"; unit_ids: Optional[List[int]] = None; answers: bool = True; explanations: bool = True
@R.post("/documents/{doc_id}/questions")
def make_questions(req: QReq, d=Depends(own_doc), u=Depends(user)):
    types = [t for t in req.types if t in ai.QTYPES]
    if not types or not 1 <= req.count <= 50 or req.difficulty not in ("easy", "medium", "hard", "mixed"): raise HTTPException(400, "bad request")
    units = db.q("SELECT * FROM units WHERE doc_id=? ORDER BY idx", (d["id"],))
    if req.unit_ids: units = [x for x in units if x["id"] in req.unit_ids]
    if not units: raise HTTPException(400, "No chapters selected")
    try:
        if ai.available(): items = ai.gen_questions("\n\n".join(f"## {x['title']}\n{x['text']}" for x in units), types, req.count, req.difficulty, req.answers, req.explanations, u["id"]); src = "ai"
        else: items = ai.offline_questions(units, types, req.count, req.difficulty, req.answers, req.explanations); src = "offline"
    except Exception as e: log_error("questions", e); raise HTTPException(502, f"Question generation failed: {e}")
    for it in items: db.ex("INSERT INTO questions(doc_id,qtype,difficulty,question,options,answer,explanation,page,topic,source) VALUES(?,?,?,?,?,?,?,?,?,?)", (d["id"], it["qtype"], it["difficulty"], it["question"], json.dumps(it["options"]), it["answer"], it["explanation"], it["page"], it["topic"], src))
    return {"created": len(items), "source": src}
@R.get("/documents/{doc_id}/questions")
def list_questions(d=Depends(own_doc)):
    rows = db.q("SELECT * FROM questions WHERE doc_id=? ORDER BY id DESC", (d["id"],))
    for r in rows: r["options"] = json.loads(r["options"] or "[]")
    return rows
@R.get("/saved/questions")
def saved_questions(u=Depends(user)):
    rows = db.q("SELECT q.*,d.title AS doc FROM questions q JOIN documents d ON d.id=q.doc_id WHERE d.user_id=? AND d.deleted=0 ORDER BY q.id DESC LIMIT 300", (u["id"],))
    for r in rows: r["options"] = json.loads(r["options"] or "[]")
    return rows

@R.get("/question-bank")
def question_bank(q: str = "", topic: str = "", qtype: str = "", difficulty: str = "", course_id: Optional[int] = None,
                  page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50), u=Depends(user)):
    joins = " FROM questions q JOIN documents d ON d.id=q.doc_id"
    base = ["d.user_id=?", "d.deleted=0"]
    args = [u["id"]]
    if q.strip():
        like = f"%{q.strip().lower()}%"
        base.append("(LOWER(q.question) LIKE ? OR LOWER(COALESCE(q.answer,'')) LIKE ? OR LOWER(COALESCE(q.topic,'')) LIKE ? OR LOWER(COALESCE(d.title,'')) LIKE ?)")
        args.extend([like, like, like, like])
    if topic:
        base.append("COALESCE(NULLIF(TRIM(q.topic),''),'Other')=?")
        args.append(topic)
    if course_id is not None:
        base.append("d.course_id=?")
        args.append(course_id)
    if difficulty:
        base.append("q.difficulty=?")
        args.append(difficulty)
    base_where = " AND ".join(base)
    type_rows = db.q("SELECT q.qtype,COUNT(*) AS count" + joins + " WHERE " + base_where + " GROUP BY q.qtype", args)
    matching = db.q("SELECT COUNT(*) AS count" + joins + " WHERE " + base_where, args, one=True)["count"]
    if qtype:
        base.append("q.qtype=?")
        args.append(qtype)
    where = " AND ".join(base)
    total = db.q("SELECT COUNT(*) AS count" + joins + " WHERE " + where, args, one=True)["count"]
    rows = db.q("SELECT q.*,d.title AS doc,d.course_id AS course_id" + joins + " WHERE " + where +
                " ORDER BY q.id DESC LIMIT ? OFFSET ?", args + [page_size, (page - 1) * page_size])
    for row in rows:
        row["options"] = json.loads(row["options"] or "[]")
    topic_rows = db.q("SELECT COALESCE(NULLIF(TRIM(q.topic),''),'Other') AS topic,COUNT(*) AS count" + joins +
                      " WHERE d.user_id=? AND d.deleted=0 GROUP BY COALESCE(NULLIF(TRIM(q.topic),''),'Other') ORDER BY count DESC,topic",
                      (u["id"],))
    stats = db.q("SELECT COUNT(*) AS questions,COUNT(DISTINCT NULLIF(TRIM(q.topic),'')) AS topics" + joins +
                 " WHERE d.user_id=? AND d.deleted=0", (u["id"],), one=True)
    attempts = db.q("SELECT COUNT(*) AS total,COALESCE(SUM(a.correct),0) AS correct FROM quiz_attempts a "
                    "JOIN questions q ON q.id=a.question_id JOIN documents d ON d.id=q.doc_id "
                    "WHERE a.user_id=? AND d.user_id=? AND d.deleted=0", (u["id"], u["id"]), one=True)
    accuracy = round(100 * attempts["correct"] / attempts["total"], 1) if attempts["total"] else None
    return {"questions": rows, "total": total, "matching": matching, "page": page, "page_size": page_size,
            "pages": (total + page_size - 1) // page_size, "topics": topic_rows, "types": type_rows,
            "stats": {**stats, "accuracy": accuracy, "attempts": attempts["total"]}}

@R.delete("/questions/{qid}")
def del_q(qid: int, u=Depends(user)): db.ex("DELETE FROM questions WHERE id=? AND doc_id IN (SELECT id FROM documents WHERE user_id=?)", (qid, u["id"])); return {"ok": True}
class QEdit(BaseModel): question: str; answer: str = ""; explanation: str = ""
@R.put("/questions/{qid}")
def edit_q(qid: int, p: QEdit, u=Depends(user)):
    db.ex("UPDATE questions SET question=?,answer=?,explanation=? WHERE id=? AND doc_id IN (SELECT id FROM documents WHERE user_id=?)", (p.question, p.answer, p.explanation, qid, u["id"])); return {"ok": True}
class Attempt(BaseModel): question_id: int; correct: bool; doc_id: Optional[int] = None
@R.post("/quiz-attempts")
def attempt(a: Attempt, u=Depends(user)):
    q = db.q("SELECT q.doc_id FROM questions q JOIN documents d ON d.id=q.doc_id WHERE q.id=? AND d.user_id=?", (a.question_id, u["id"]), one=True)
    if not q: raise HTTPException(404)
    db.ex("INSERT INTO quiz_attempts(user_id,doc_id,question_id,correct) VALUES(?,?,?,?)", (u["id"], q["doc_id"], a.question_id, int(a.correct))); return {"ok": True}
