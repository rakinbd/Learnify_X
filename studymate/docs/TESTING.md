# Testing
`pytest -q tests` — 9 tests: auth/isolation/admin, PDF pipeline (chunked upload), RAG/flashcards/mind map/planner/analytics,
multi-document, exam intelligence (frequency, marks, priority, similarity, report PDF, OCR review), offline evaluation,
mocked Gemini paths, admin controls. Run on SQLite and PostgreSQL 16 (set `DATABASE_URL`).
A headless-Chrome smoke test also walked every UI page (register, upload, notes, questions, chat, flashcards, mind map, exam, evaluation, planner, analytics) with no JS errors.
