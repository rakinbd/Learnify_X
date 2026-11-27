"""File storage. Files live in the `blobs` table so the app works on serverless hosts (no local disk).
For large scale, swap these three functions for S3/Supabase Storage; nothing else needs to change."""
from . import db
def put(key: str, data: bytes, mime: str = ""):
    if db.IS_PG: db.ex("INSERT INTO blobs(key,data,size) VALUES(?,?,?) ON CONFLICT (key) DO UPDATE SET data=EXCLUDED.data,size=EXCLUDED.size", (key, data, len(data)))
    else: db.ex("INSERT OR REPLACE INTO blobs(key,data,size) VALUES(?,?,?)", (key, data, len(data)))
def get(key: str):
    r = db.q("SELECT data FROM blobs WHERE key=?", (key,), one=True); return r["data"] if r else None
def delete_prefix(prefix: str): db.ex("DELETE FROM blobs WHERE key LIKE ?", (prefix + "%",))
def total_bytes(): return (db.q("SELECT COALESCE(SUM(size),0) AS s FROM blobs", one=True) or {"s": 0})["s"]
