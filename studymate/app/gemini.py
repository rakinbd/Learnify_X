"""Gemini REST client (httpx). No SDK needed, so it runs on serverless hosts. All model names come from config."""
import base64, json, re, time
import httpx
from pydantic import BaseModel, ValidationError
from . import config, db
API = "https://generativelanguage.googleapis.com/v1beta"

class AIUnavailable(RuntimeError): pass

def available(): return bool(config.GEMINI_API_KEY())

def _post(path, body, timeout=120):
    key = config.GEMINI_API_KEY()
    if not key: raise AIUnavailable("GEMINI_API_KEY is not set on the server")
    last = None
    for attempt in range(3):
        try:
            r = httpx.post(f"{API}/{path}", json=body, headers={"x-goog-api-key": key}, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504): last = f"{r.status_code} {r.text[:200]}"; time.sleep(1.5 * (attempt + 1)); continue
            if r.status_code >= 400: raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
            return r.json()
        except httpx.TimeoutException: last = "timeout"
    raise RuntimeError(f"Gemini failed after retries: {last}")

def _track(user_id, kind):
    try: db.ex("INSERT INTO usage(user_id,kind,units) VALUES(?,?,1)", (user_id, kind))
    except Exception: pass

def check_quota(user_id):
    if not user_id: return
    u = db.q("SELECT daily_limit FROM users WHERE id=?", (user_id,), one=True) or {}
    s = db.q("SELECT value FROM settings WHERE key='daily_ai_calls'", one=True)
    limit = u.get("daily_limit") or (int(s["value"]) if s else config.DAILY_AI_CALLS)
    n = db.q("SELECT COUNT(*) AS c FROM usage WHERE user_id=? AND created>=?", (user_id, db.now()[:10]), one=True)["c"]
    if n >= limit: raise RuntimeError(f"Daily AI limit reached ({limit} calls). It resets tomorrow; an admin can raise it.")

def generate(system: str, user: str, *, json_out=False, model=None, images=None, max_tokens=8192, user_id=None, kind="generate", temperature=0.2):
    check_quota(user_id)
    parts = [{"text": user}]
    for mime, data in (images or []): parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}})
    cfg = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_out: cfg["responseMimeType"] = "application/json"
    body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}
    if system: body["systemInstruction"] = {"parts": [{"text": system}]}
    d = _post(f"models/{model or config.GEMINI_MODEL()}:generateContent", body)
    _track(user_id, kind)
    try: return "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError): raise RuntimeError("Gemini returned no text (possibly blocked): " + json.dumps(d)[:200])

def _extract_json(raw):
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    for o, c in (("{", "}"), ("[", "]")):
        a, b = raw.find(o), raw.rfind(c)
        if a != -1 and b > a:
            try: return json.loads(raw[a:b + 1])
            except json.JSONDecodeError: pass
    return json.loads(raw)

def generate_model(system, user, schema: type[BaseModel], **kw):
    """Structured output validated with Pydantic. One automatic repair attempt."""
    raw = generate(system, user, json_out=True, **kw)
    try: return schema.model_validate(_extract_json(raw))
    except (ValidationError, json.JSONDecodeError, ValueError) as e:
        raw2 = generate(system, user + f"\n\nYour previous reply was invalid ({str(e)[:300]}). Return ONLY valid JSON matching the schema.", json_out=True, **kw)
        return schema.model_validate(_extract_json(raw2))

def embed(texts, user_id=None):
    out = []
    for i in range(0, len(texts), 50):
        batch = texts[i:i + 50]
        m = config.GEMINI_EMBED_MODEL()
        d = _post(f"models/{m}:batchEmbedContents", {"requests": [{"model": f"models/{m}", "content": {"parts": [{"text": t[:6000]}]}} for t in batch]})
        out += [e["values"] for e in d["embeddings"]]
    _track(user_id, "embed")
    return out

OCR_SYS = ("You are an OCR engine for university exam papers and handwritten answers. Transcribe the image EXACTLY, line by line, "
           "keeping question numbers and marks like [5]. Never guess: wrap any word or line you cannot read with confidence in [[unclear: best guess]]. "
           "If the page is mostly unreadable, output only: [[unreadable]]. Output plain text only.")
def ocr_image(data: bytes, mime: str, user_id=None):
    t = generate(OCR_SYS, "Transcribe this page.", images=[(mime, data)], model=config.GEMINI_FAST_MODEL(), user_id=user_id, kind="ocr", temperature=0)
    unclear = len(re.findall(r"\[\[unclear", t)); words = max(1, len(t.split()))
    conf = 0.0 if "[[unreadable]]" in t else max(0.0, 1 - 4 * unclear / words)
    return t, round(conf, 2), unclear
