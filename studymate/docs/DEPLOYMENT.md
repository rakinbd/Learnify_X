# Deployment

1. **Neon**: create a project, copy the *pooled* connection string.
2. **Vercel**: import the repo (or `vercel deploy`). `vercel.json` routes everything to `api/index.py`, which serves both API and UI.
3. Environment variables (Production): `DATABASE_URL`, `GEMINI_API_KEY`, `ADMIN_EMAILS`, optionally `GEMINI_MODEL`, `GEMINI_FAST_MODEL`, `GEMINI_EMBED_MODEL`, `MAX_UPLOAD_MB`, `DAILY_AI_CALLS`.
4. Check `GET /api/v1/health` → `{"ok":true,"db":"postgres"}`.
5. Register with an email listed in `ADMIN_EMAILS` to get the admin dashboard.

Serverless notes: uploads are sent in chunks (small request bodies), long jobs (notes) run as client-driven steps, files live in the `blobs` table. Function max duration is 300 s (plan dependent).
