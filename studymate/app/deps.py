import hashlib, secrets, time, collections
from typing import Optional
from fastapi import HTTPException, Header, Query, Depends
from . import db, config
_hits = collections.defaultdict(collections.deque)

def hash_pw(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()

def user(authorization: Optional[str] = Header(None), token: Optional[str] = Query(None)):
    t = token or (authorization or "").replace("Bearer ", "")
    row = db.q("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (t,), one=True) if t else None
    if not row or row["disabled"]: raise HTTPException(401, "Not logged in")
    now = time.time(); dq = _hits[row["id"]]
    while dq and now - dq[0] > 60: dq.popleft()
    if len(dq) >= config.RATE_PER_MIN: raise HTTPException(429, "Too many requests. Please slow down.")
    dq.append(now)
    return row

def admin(u=Depends(user)):
    if u["role"] != "admin": raise HTTPException(403, "Admin only")
    return u

def own_doc(doc_id: int, u=Depends(user)):
    d = db.q("SELECT * FROM documents WHERE id=? AND user_id=? AND deleted=0", (doc_id, u["id"]), one=True)
    if not d: raise HTTPException(404, "Document not found")
    return d

def own_course(cid: Optional[int], uid):
    if cid is None: return None
    c = db.q("SELECT * FROM courses WHERE id=? AND user_id=?", (cid, uid), one=True)
    if not c: raise HTTPException(404, "Course not found")
    return c

def new_token(uid):
    t = secrets.token_urlsafe(32); db.ex("INSERT INTO sessions(token,user_id) VALUES(?,?)", (t, uid)); return t

def log_error(where, e):
    try: db.ex("INSERT INTO errors(where_,message) VALUES(?,?)", (where, str(e)[:400]))
    except Exception: pass
