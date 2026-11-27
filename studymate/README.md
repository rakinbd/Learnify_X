# StudyMate AI

Academic study platform: PDF → notes, figures, question bank, RAG tutor, flashcards (SM-2), planner,
mind maps, multi-document analysis, audio, analytics — plus **Exam Pattern Intelligence** (past papers → topic
frequency, marks, trends, repeated questions, priorities, PDF report) and **AI Answer Evaluation** (rubric-based,
text or handwritten answers). FastAPI + PostgreSQL (Neon) or SQLite + a plain HTML/JS front end.

## Run locally
```bash
pip install -r requirements-dev.txt
cp .env.example .env        # set GEMINI_API_KEY (optional) and ADMIN_EMAILS
uvicorn app.main:app --reload
# open http://localhost:8000   (API docs: /api/docs)
pytest -q tests
```
No `DATABASE_URL` → SQLite file in `data/`. With `DATABASE_URL` → PostgreSQL (tables are created automatically).

## Deploy (Vercel + Neon) — see docs/DEPLOYMENT.md
## Honest limits — see docs/LIMITATIONS.md
## Build history — see DEVELOPMENT_LOG.md
