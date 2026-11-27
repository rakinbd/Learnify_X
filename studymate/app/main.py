import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from . import db, config, evalx
from .routes import r_docs, r_exam, r_eval, r_learn, r_admin
from .deps import log_error

app = FastAPI(title="StudyMate AI", version="1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
_ready = False
def _init():
    global _ready
    if not _ready: db.init(); evalx.seed_rubrics(); _ready = True
@app.middleware("http")
async def lazy_init(request: Request, call_next):
    try: _init()
    except Exception as e: return JSONResponse({"detail": f"Database not reachable: {str(e)[:150]}"}, status_code=503)
    return await call_next(request)
@app.exception_handler(Exception)
async def boom(request: Request, e: Exception):
    log_error("unhandled " + request.url.path, e); return JSONResponse({"detail": "Something went wrong on the server. It has been logged."}, status_code=500)

@app.get("/api/v1/health")
def health(): return {"ok": True, "db": "postgres" if db.IS_PG else "sqlite"}
for r in (r_docs.R, r_exam.R, r_eval.R, r_learn.R, r_admin.R): app.include_router(r, prefix="/api/v1")
static = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
if os.path.isdir(static): app.mount("/", StaticFiles(directory=static, html=True), name="static")
