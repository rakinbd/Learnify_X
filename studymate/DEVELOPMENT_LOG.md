# Development log
- Extended the existing FastAPI app (user decision) and switched AI to Gemini.
- Backend: dual SQLite/PostgreSQL layer, blobs storage, chunked uploads, quotas, rate limit, RBAC, soft delete.
- Modules: notes, figures, question bank, RAG, SM-2 flashcards, planner, mind maps, multi-doc, audio, analytics.
- Exam Pattern Intelligence: extraction/OCR with review gate, syllabus classification, frequency, marks, trends, similarity, configurable priority, PDF report.
- Answer Evaluation: rubrics, clamped criterion marks, keyword fallback labelled as such, gaps, recommendations.
- Frontend: sidebar app shell, dark mode, all module pages, admin.
- Fixes: null-safe button toggles after navigation; markdown renderer works if CDN libs fail.
- Tests: 8 passing (SQLite + PG16); headless Chrome smoke test.
