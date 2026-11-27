"""Vercel entrypoint: exposes the FastAPI app (which also serves /static)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.main import app  # noqa: E402,F401
