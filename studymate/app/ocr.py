"""OCR: Gemini vision when configured (handles handwriting and Bangla), otherwise Tesseract if installed (printed English only).
Always returns a confidence so the UI can warn instead of silently accepting bad text."""
import io, shutil
from . import gemini

def tesseract_ok():
    try:
        import pytesseract  # noqa
        return shutil.which("tesseract") is not None
    except Exception: return False

def available(): return gemini.available() or tesseract_ok()

def ocr_png(data: bytes, mime="image/png", user_id=None, handwriting=False):
    """-> (text, confidence 0..1, unclear_count, engine)"""
    if gemini.available():
        t, conf, unclear = gemini.ocr_image(data, mime, user_id)
        return t, conf, unclear, "gemini"
    if tesseract_ok():
        import pytesseract
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        d = pytesseract.image_to_data(im, output_type=pytesseract.Output.DICT)
        confs = [int(c) for c, w in zip(d["conf"], d["text"]) if str(c).lstrip("-").isdigit() and int(c) >= 0 and w.strip()]
        text = pytesseract.image_to_string(im)
        conf = (sum(confs) / len(confs) / 100) if confs else 0.0
        if handwriting: conf = min(conf, 0.35)   # Tesseract is not reliable on handwriting; never pretend otherwise
        return text, round(conf, 2), sum(1 for c in confs if c < 60), "tesseract"
    raise gemini.AIUnavailable("No OCR engine: set GEMINI_API_KEY or install Tesseract")
