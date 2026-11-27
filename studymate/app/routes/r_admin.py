import json
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from .. import db, storage, config, gemini
from ..deps import admin
R = APIRouter(prefix="/admin")

@R.get("/overview")
def overview(a=Depends(admin)):
    c = lambda sql, args=(): db.q(sql, args, one=True)["c"]
    since = db.now()[:10]
    return dict(users=c("SELECT COUNT(*) AS c FROM users"), documents=c("SELECT COUNT(*) AS c FROM documents WHERE deleted=0"), papers=c("SELECT COUNT(*) AS c FROM exam_papers WHERE deleted=0"), evaluations=c("SELECT COUNT(*) AS c FROM evaluations"),
                storage_mb=round(storage.total_bytes() / 1e6, 2), ai_calls_today=c("SELECT COUNT(*) AS c FROM usage WHERE created>=?", (since,)),
                ai_by_kind=db.q("SELECT kind,COUNT(*) AS n FROM usage GROUP BY kind ORDER BY n DESC"), failed_docs=c("SELECT COUNT(*) AS c FROM documents WHERE status='error'"),
                ai_configured=gemini.available(), model=config.GEMINI_MODEL(), daily_default=(db.q("SELECT value FROM settings WHERE key='daily_ai_calls'", one=True) or {"value": config.DAILY_AI_CALLS})["value"])
@R.get("/users")
def users(a=Depends(admin)):
    return db.q("SELECT u.id,u.email,u.name,u.role,u.disabled,u.daily_limit,u.created,(SELECT COUNT(*) FROM documents d WHERE d.user_id=u.id AND d.deleted=0) AS documents,(SELECT COUNT(*) FROM usage x WHERE x.user_id=u.id) AS ai_calls FROM users u ORDER BY u.id")
class UserPatch(BaseModel): role: Optional[str] = None; disabled: Optional[bool] = None; daily_limit: Optional[int] = None
@R.patch("/users/{uid}")
def user_patch(uid: int, p: UserPatch, a=Depends(admin)):
    if uid == a["id"] and (p.disabled or p.role == "student"): raise HTTPException(400, "You cannot lock yourself out")
    if p.role is not None:
        if p.role not in ("student", "admin"): raise HTTPException(400, "bad role")
        db.ex("UPDATE users SET role=? WHERE id=?", (p.role, uid))
    if p.disabled is not None:
        db.ex("UPDATE users SET disabled=? WHERE id=?", (int(p.disabled), uid))
        if p.disabled: db.ex("DELETE FROM sessions WHERE user_id=?", (uid,))
    if p.daily_limit is not None: db.ex("UPDATE users SET daily_limit=? WHERE id=?", (p.daily_limit or None, uid))
    return {"ok": True}
class Setting(BaseModel): daily_ai_calls: int
@R.put("/settings")
def settings(s: Setting, a=Depends(admin)):
    if not 1 <= s.daily_ai_calls <= 100000: raise HTTPException(400, "out of range")
    if db.IS_PG: db.ex("INSERT INTO settings(key,value) VALUES('daily_ai_calls',?) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", (str(s.daily_ai_calls),))
    else: db.ex("INSERT OR REPLACE INTO settings(key,value) VALUES('daily_ai_calls',?)", (str(s.daily_ai_calls),))
    return {"ok": True}
@R.get("/errors")
def errors(a=Depends(admin)): return db.q("SELECT * FROM errors ORDER BY id DESC LIMIT 100")
@R.get("/papers")
def papers(a=Depends(admin)):  # metadata only — admins do not read students' answers
    return db.q("SELECT p.id,p.title,p.exam_type,p.academic_year,p.status,p.created,u.email,c.name AS course,(SELECT COUNT(*) FROM exam_questions q WHERE q.paper_id=p.id) AS questions FROM exam_papers p JOIN users u ON u.id=p.user_id JOIN courses c ON c.id=p.course_id WHERE p.deleted=0 ORDER BY p.id DESC LIMIT 200")
@R.get("/courses")
def courses(a=Depends(admin)):
    return db.q("SELECT c.id,c.name,c.code,c.university,c.department,u.email,(SELECT COUNT(*) FROM topics t WHERE t.course_id=c.id) AS topics FROM courses c JOIN users u ON u.id=c.user_id ORDER BY c.id DESC LIMIT 200")
@R.get("/rubrics")
def rubrics(a=Depends(admin)):
    rows = db.q("SELECT * FROM rubrics ORDER BY system DESC,id")
    for r in rows: r["criteria"] = json.loads(r["criteria"])
    return rows
class SysRub(BaseModel): name: str; qtype: str; criteria: list
@R.post("/rubrics")
def sys_rubric(r: SysRub, a=Depends(admin)):
    fr = sum(float(c.get("frac", 0)) for c in r.criteria)
    if abs(fr - 1) > 0.01: raise HTTPException(400, f"Criteria fractions must add up to 1.0 (now {fr:g})")
    return {"id": db.ex("INSERT INTO rubrics(user_id,name,qtype,max_marks,criteria,system) VALUES(NULL,?,?,1,?,1)", (r.name[:120], r.qtype, json.dumps([dict(name=str(c["name"])[:80], frac=float(c["frac"])) for c in r.criteria])))}
@R.delete("/rubrics/{rid}")
def sys_rubric_del(rid: int, a=Depends(admin)): db.ex("DELETE FROM rubrics WHERE id=? AND system=1", (rid,)); return {"ok": True}
