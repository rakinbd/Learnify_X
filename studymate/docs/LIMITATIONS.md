# Known limitations (honest list)
- Gemini calls were verified only with mocked responses in tests; set a real key and confirm the model names in `.env`.
- AI marks are estimates ("AI-estimated, not official"). Priority lists show past evidence, never predicted questions.
- Offline OCR (Tesseract) is English-only and weak on handwriting; Gemini vision is used when a key is set. Low-confidence OCR must be reviewed by the user.
- Without a key: extractive notes, keyword-based evaluation, lexical similarity only.
- Files are stored in PostgreSQL (no object storage); embeddings are JSON (no pgvector); no Redis/Celery (client-driven steps instead).
- Own PBKDF2 session auth (not Supabase Auth); plain HTML/JS UI (not Next.js/shadcn).
- Vercel body/time limits apply; very large PDFs may need to be split.
