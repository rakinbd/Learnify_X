"""One tiny data layer for PostgreSQL (Neon) and SQLite (local dev/tests). SQL is written once with ? placeholders."""
import os, re, sqlite3, threading
from . import config
IS_PG = bool(config.DATABASE_URL)
_local = threading.local()

def _ddl():
    pk = "BIGSERIAL PRIMARY KEY" if IS_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    blob = "BYTEA" if IS_PG else "BLOB"
    real = "DOUBLE PRECISION" if IS_PG else "REAL"
    return f"""
CREATE TABLE IF NOT EXISTS users(id {pk}, email TEXT UNIQUE NOT NULL, name TEXT, pw_hash TEXT, salt TEXT, role TEXT DEFAULT 'student', disabled INTEGER DEFAULT 0, daily_limit INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS usage(id {pk}, user_id BIGINT, kind TEXT, units INTEGER DEFAULT 1, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS errors(id {pk}, where_ TEXT, message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS blobs(key TEXT PRIMARY KEY, data {blob}, size INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS uploads(id {pk}, user_id BIGINT, filename TEXT, kind TEXT, chunks INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS courses(id {pk}, user_id BIGINT NOT NULL, university TEXT DEFAULT '', department TEXT DEFAULT '', name TEXT NOT NULL, code TEXT DEFAULT '', semester TEXT DEFAULT '', created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS topics(id {pk}, course_id BIGINT NOT NULL REFERENCES courses(id) ON DELETE CASCADE, parent_id BIGINT, name TEXT NOT NULL, kind TEXT DEFAULT 'topic', keywords TEXT DEFAULT '', weight {real} DEFAULT 1, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS documents(id {pk}, user_id BIGINT NOT NULL, course_id BIGINT, category TEXT DEFAULT '', title TEXT, filename TEXT, pages INTEGER DEFAULT 0, status TEXT, error TEXT, fig_option TEXT, deleted INTEGER DEFAULT 0, last_opened TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS units(id {pk}, doc_id BIGINT NOT NULL, idx INTEGER, title TEXT, level INTEGER, page_start INTEGER, page_end INTEGER, y {real}, text TEXT);
CREATE TABLE IF NOT EXISTS figures(id {pk}, doc_id BIGINT NOT NULL, unit_id BIGINT, page INTEGER, kind TEXT, x0 {real}, y0 {real}, x1 {real}, y1 {real}, width INTEGER, height INTEGER, caption TEXT, score INTEGER, selected INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS notes(id {pk}, doc_id BIGINT NOT NULL, mode TEXT, language TEXT, simple INTEGER, status TEXT, error TEXT, source TEXT, content TEXT, plan TEXT, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS questions(id {pk}, doc_id BIGINT NOT NULL, qtype TEXT, difficulty TEXT, question TEXT, options TEXT, answer TEXT, explanation TEXT, page INTEGER, topic TEXT, source TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS chunks(id {pk}, doc_id BIGINT NOT NULL, unit_id BIGINT, page INTEGER, text TEXT, emb TEXT, emb_method TEXT);
CREATE TABLE IF NOT EXISTS conversations(id {pk}, user_id BIGINT NOT NULL, title TEXT, doc_ids TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS messages(id {pk}, conv_id BIGINT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE, role TEXT, content TEXT, citations TEXT, verified INTEGER DEFAULT 1, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS flashcards(id {pk}, user_id BIGINT NOT NULL, doc_id BIGINT, topic_id BIGINT, kind TEXT, front TEXT, back TEXT, page INTEGER, source TEXT, ease {real} DEFAULT 2.5, interval INTEGER DEFAULT 0, reps INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0, due TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS reviews(id {pk}, card_id BIGINT NOT NULL, user_id BIGINT NOT NULL, known INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS plans(id {pk}, user_id BIGINT NOT NULL, title TEXT, exam_date TEXT, course_id BIGINT, topic_id BIGINT, mode TEXT NOT NULL DEFAULT 'exam_focus', hours_per_day {real}, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS plan_tasks(id {pk}, plan_id BIGINT NOT NULL REFERENCES plans(id) ON DELETE CASCADE, user_id BIGINT NOT NULL, day TEXT, title TEXT, doc_id BIGINT, topic_id BIGINT, minutes INTEGER, kind TEXT DEFAULT 'study', reason TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS study_sessions(id {pk}, user_id BIGINT NOT NULL, doc_id BIGINT, topic_id BIGINT, minutes {real}, kind TEXT DEFAULT 'study', created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS quiz_attempts(id {pk}, user_id BIGINT NOT NULL, doc_id BIGINT, question_id BIGINT, correct INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audio_progress(id {pk}, user_id BIGINT NOT NULL, note_id BIGINT NOT NULL, position INTEGER DEFAULT 0, seconds {real} DEFAULT 0, updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS mindmaps(id {pk}, doc_id BIGINT, user_id BIGINT NOT NULL, title TEXT, tree TEXT, source TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS exam_papers(id {pk}, user_id BIGINT NOT NULL, course_id BIGINT NOT NULL REFERENCES courses(id) ON DELETE CASCADE, title TEXT, exam_type TEXT, academic_year TEXT, semester TEXT, exam_date TEXT, filename TEXT, mime TEXT, pages INTEGER DEFAULT 0, status TEXT, error TEXT, ocr_used INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS exam_questions(id {pk}, paper_id BIGINT NOT NULL REFERENCES exam_papers(id) ON DELETE CASCADE, user_id BIGINT NOT NULL, number TEXT, parent_number TEXT, page INTEGER, text TEXT, marks {real}, qtype TEXT, difficulty TEXT, topic_id BIGINT, confidence {real} DEFAULT 0, classif_source TEXT, reviewed INTEGER DEFAULT 0, ocr_conf {real}, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS similarity_groups(id {pk}, course_id BIGINT NOT NULL, user_id BIGINT NOT NULL, kind TEXT, concept TEXT, method TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS group_members(group_id BIGINT NOT NULL REFERENCES similarity_groups(id) ON DELETE CASCADE, question_id BIGINT NOT NULL, score {real}, PRIMARY KEY(group_id, question_id));
CREATE TABLE IF NOT EXISTS course_weights(course_id BIGINT PRIMARY KEY, weights TEXT);
CREATE TABLE IF NOT EXISTS rubrics(id {pk}, user_id BIGINT, name TEXT, qtype TEXT, max_marks {real}, criteria TEXT, system INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS answer_submissions(id {pk}, user_id BIGINT NOT NULL, course_id BIGINT, topic_id BIGINT, exam_question_id BIGINT, bank_question_id BIGINT, question_text TEXT, max_marks {real}, rubric_id BIGINT, expected_length TEXT, exam_type TEXT, language TEXT DEFAULT 'english', answer_text TEXT, source TEXT, file_key TEXT, ocr_conf {real}, ocr_unclear INTEGER DEFAULT 0, status TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS evaluations(id {pk}, submission_id BIGINT NOT NULL REFERENCES answer_submissions(id) ON DELETE CASCADE, user_id BIGINT NOT NULL, topic_id BIGINT, total {real}, max_marks {real}, confidence TEXT, mode TEXT, result TEXT, model_answer TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS gaps(id {pk}, user_id BIGINT NOT NULL, topic_id BIGINT, point TEXT, times INTEGER DEFAULT 1, last_seen TEXT DEFAULT CURRENT_TIMESTAMP, resolved INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_docs_user ON documents(user_id);
CREATE INDEX IF NOT EXISTS ix_units_doc ON units(doc_id);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(doc_id);
CREATE INDEX IF NOT EXISTS ix_figs_doc ON figures(doc_id);
CREATE INDEX IF NOT EXISTS ix_eq_paper ON exam_questions(paper_id);
CREATE INDEX IF NOT EXISTS ix_eq_topic ON exam_questions(topic_id);
CREATE INDEX IF NOT EXISTS ix_cards_due ON flashcards(user_id, due);
CREATE INDEX IF NOT EXISTS ix_eval_user ON evaluations(user_id);
CREATE INDEX IF NOT EXISTS ix_usage_user ON usage(user_id, created);
"""

def conn():
    c = getattr(_local, "c", None)
    if c is not None and IS_PG and c.closed: c = None
    if c is None:
        if IS_PG:
            import psycopg
            c = psycopg.connect(config.DATABASE_URL, autocommit=True, prepare_threshold=None, connect_timeout=15)
        else:
            os.makedirs(os.path.dirname(config.SQLITE_PATH), exist_ok=True)
            c = sqlite3.connect(config.SQLITE_PATH, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row; c.execute("PRAGMA foreign_keys=ON")
        _local.c = c
    return c

def _sql(sql): return sql.replace("?", "%s") if IS_PG else sql
_NOID = ("INTO sessions", "INTO settings", "INTO blobs", "INTO group_members", "INTO course_weights")

def _cur(sql, args):
    c = conn()
    try:
        cur = c.cursor() if IS_PG else c
        cur = cur.execute(_sql(sql), tuple(args)) if IS_PG else c.execute(sql, tuple(args))
        return cur
    except Exception as e:
        if IS_PG and getattr(e, "__class__", None) and e.__class__.__name__ in ("OperationalError", "InterfaceError"):
            try: c.close()
            except Exception: pass
            _local.c = None
            return _cur(sql, args)
        raise

def init():
    for stmt in [s.strip() for s in _ddl().split(";") if s.strip()]: _cur(stmt, ())
    if IS_PG:
        _cur("ALTER TABLE plans ADD COLUMN IF NOT EXISTS topic_id BIGINT", ())
        _cur("ALTER TABLE plans ADD COLUMN IF NOT EXISTS mode TEXT NOT NULL DEFAULT 'exam_focus'", ())
    else:
        columns = {row["name"] for row in conn().execute("PRAGMA table_info(plans)").fetchall()}
        if "topic_id" not in columns: _cur("ALTER TABLE plans ADD COLUMN topic_id BIGINT", ())
        if "mode" not in columns: _cur("ALTER TABLE plans ADD COLUMN mode TEXT NOT NULL DEFAULT 'exam_focus'", ())

def q(sql, args=(), one=False):
    cur = _cur(sql, args)
    if IS_PG:
        cols = [d.name for d in cur.description] if cur.description else []
        rows = [dict(zip(cols, r)) for r in cur.fetchall()] if cols else []
    else:
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        for k, v in r.items():
            if isinstance(v, memoryview): r[k] = bytes(v)
            elif hasattr(v, "isoformat"): r[k] = v.isoformat(sep=" ", timespec="seconds")
    return (rows[0] if rows else None) if one else rows

def ex(sql, args=()):
    """Run a write. For INSERT into tables with an id column returns the new id."""
    head = sql.lstrip()[:40]
    if IS_PG and head.upper().startswith("INSERT") and "RETURNING" not in sql.upper() and not any(n in sql for n in _NOID):
        cur = _cur(sql + " RETURNING id", args); return cur.fetchone()[0]
    cur = _cur(sql, args)
    return getattr(cur, "lastrowid", None) if not IS_PG else None

def now(): return q("SELECT CURRENT_TIMESTAMP AS t", one=True)["t"]
