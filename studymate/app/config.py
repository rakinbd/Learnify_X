"""Centralised configuration. Every model name and limit comes from environment variables."""
import os
_ENV = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
if os.path.isfile(_ENV):
    with open(_ENV, encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith("#") or "=" not in _line:
                continue
            _k, _v = _line.split("=", 1)
            _k, _v = _k.strip(), _v.strip().strip('"').strip("'")
            if _k and _v:
                os.environ.setdefault(_k, _v)
def env(k, d=""): return os.environ.get(k, d)
DATABASE_URL = env("DATABASE_URL")                      # Neon/Postgres; empty -> local SQLite
SQLITE_PATH = env("SQLITE_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "studymate.db"))
GEMINI_API_KEY = lambda: env("GEMINI_API_KEY")
GEMINI_MODEL = lambda: env("GEMINI_MODEL", "gemini-2.5-flash")            # notes, questions, chat, evaluation
GEMINI_FAST_MODEL = lambda: env("GEMINI_FAST_MODEL", env("GEMINI_MODEL", "gemini-2.5-flash"))  # classification, OCR
GEMINI_EMBED_MODEL = lambda: env("GEMINI_EMBED_MODEL", "gemini-embedding-001")
ADMIN_EMAILS = lambda: {e.strip().lower() for e in env("ADMIN_EMAILS").split(",") if e.strip()}
MAX_UPLOAD_MB = int(env("MAX_UPLOAD_MB", "40"))
DAILY_AI_CALLS = int(env("DAILY_AI_CALLS", "300"))      # per-user default, admin can override in settings
RATE_PER_MIN = int(env("RATE_PER_MIN", "120"))
CORS_ORIGINS = [o for o in env("CORS_ORIGINS", "*").split(",") if o]
