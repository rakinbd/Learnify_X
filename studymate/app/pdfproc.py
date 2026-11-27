"""PDF analysis: text, heading hierarchy (units), figures/tables/diagrams with bounding boxes."""
import os, re, io, zipfile, collections, warnings
import xml.etree.ElementTree as ET
warnings.filterwarnings("ignore")
import pymupdf as fitz
from . import db, storage, ocr

CAP_RE = re.compile(r"^\s*(figure|fig\.?|table|chart|diagram|graph|illustration)\s*[\dIVX]+[.:)\-\s]", re.I)
HEAD_NUM_RE = re.compile(r"^(chapter\s+\d+|\d+(\.\d+){0,3}[.)]?\s+\S)", re.I)

def _lines(page):
    d = page.get_text("dict")
    for b in d["blocks"]:
        if b["type"] != 0: continue
        for ln in b["lines"]:
            spans = [s for s in ln["spans"] if s["text"].strip()]
            if not spans: continue
            text = "".join(s["text"] for s in ln["spans"]).strip()
            size = max(s["size"] for s in spans)
            bold = all((s["flags"] & 16) or "bold" in s["font"].lower() for s in spans)
            yield dict(text=text, size=round(size, 1), bold=bold, bbox=ln["bbox"], block=b["number"])

def _body_size(doc):
    cnt = collections.Counter()
    for pg in doc:
        for l in _lines(pg): cnt[l["size"]] += len(l["text"])
    return cnt.most_common(1)[0][0] if cnt else 11.0

def _caption_near(page, bbox, textblocks):
    x0, y0, x1, y1 = bbox
    best = None
    for (bx0, by0, bx1, by1, t) in textblocks:
        t = t.strip().replace("\n", " ")
        if not CAP_RE.match(t): continue
        below = 0 <= by0 - y1 <= 70
        above = 0 <= y0 - by1 <= 45
        overlap = min(x1, bx1) - max(x0, bx0) > 0
        if (below or above) and overlap:
            dist = abs(by0 - y1) if below else abs(y0 - by1)
            if best is None or dist < best[0]: best = (dist, t[:300])
    return best[1] if best else ""

def _inside(a, b, tol=2):
    return a[0] >= b[0]-tol and a[1] >= b[1]-tol and a[2] <= b[2]+tol and a[3] <= b[3]+tol

def _page_ocr_lines(pg, body, user_id):
    """Scanned page -> OCR lines (so notes/RAG still work). Returns [] if no OCR engine."""
    try:
        png = pg.get_pixmap(dpi=170).tobytes("png")
        text, conf, _, _ = ocr.ocr_png(png, user_id=user_id)
    except Exception:
        return []
    return [dict(text=t.strip(), size=body, bold=False, bbox=(0, i * 12, 0, i * 12 + 10), block=0) for i, t in enumerate(text.splitlines()) if t.strip()]

def _chunks(doc_id, unit_id, text, page_start):
    page, buf, cnt = page_start, "", 0
    def flush():
        nonlocal buf
        if len(buf.strip()) > 40: db.ex("INSERT INTO chunks(doc_id,unit_id,page,text) VALUES(?,?,?,?)", (doc_id, unit_id, page, buf.strip()))
        buf = ""
    for line in text.splitlines():
        m = re.fullmatch(r"\[\[p\.(\d+)\]\]", line.strip())
        if m:
            flush(); page = int(m.group(1)); continue
        if len(buf) + len(line) > 900: flush()
        buf += line + "\n"
    flush()

def analyse(doc_id, pdf_bytes, fig_option="important", user_id=None):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    n = doc.page_count
    body = _body_size(doc)
    # ---------- headings & units ----------
    heads, events = [], []
    sizes = collections.Counter()
    all_lines = []
    ocr_budget = 40
    for pno, pg in enumerate(doc, 1):
        ls = list(_lines(pg))
        if sum(len(l["text"]) for l in ls) < 30 and pg.get_images() and ocr_budget > 0 and ocr.available():
            ocr_budget -= 1; ls = _page_ocr_lines(pg, body, user_id)
        for l in ls:
            l["page"] = pno; all_lines.append(l)
    for l in all_lines:
        t = l["text"]
        is_head = (len(t) < 110 and not t.endswith((".", ",", ";")) and len(t) > 2 and
                   ((l["size"] >= body * 1.18) or (l["bold"] and HEAD_NUM_RE.match(t)) or
                    (l["size"] > body * 1.05 and HEAD_NUM_RE.match(t))))
        l["head"] = is_head
        if is_head: sizes[l["size"]] += 1
    ranks = sorted(sizes, reverse=True)
    def level(l):
        if l["size"] in ranks[:1]: return 1
        if l["size"] in ranks[:2]: return 2
        return 3
    units, cur = [], None
    def new_unit(title, lvl, page, y):
        return dict(title=title, level=lvl, page_start=page, page_end=page, y=y, parts=[], last_page=None)
    prev_head = None
    for l in all_lines:
        if l["head"]:
            lvl = level(l)
            if prev_head and prev_head["page"] == l["page"] and prev_head["size"] == l["size"] and l["bbox"][1]-prev_head["bbox"][3] < 8 and cur and not cur["parts"]:
                cur["title"] += " " + l["text"]; prev_head = l; continue
            prev_head = l
            if lvl <= 2 or cur is None:
                cur = new_unit(l["text"], lvl, l["page"], l["bbox"][1]); units.append(cur)
            else:  # level-3 heading stays inside the unit as a sub-heading
                if cur["last_page"] != l["page"]:
                    cur["parts"].append(f"[[p.{l['page']}]]"); cur["last_page"] = l["page"]
                cur["parts"].append(f"\n### {l['text']}\n")
            continue
        prev_head = None
        if cur is None:
            cur = new_unit("Introduction", 1, l["page"], 0.0); units.append(cur)
        if cur["last_page"] != l["page"]:
            cur["parts"].append(f"[[p.{l['page']}]]"); cur["last_page"] = l["page"]
        cur["parts"].append(l["text"]); cur["page_end"] = l["page"]
    if not units:
        units = [new_unit("Document", 1, 1, 0.0)]
    # Too many tiny units (e.g. slide decks): merge units with < 400 chars into previous
    merged = []
    for u in units:
        txt = " ".join(u["parts"])
        if merged and len(txt) < 400 and len(merged[-1]["title"]) > 0 and u["level"] >= merged[-1]["level"]:
            m = merged[-1]; m["parts"].append(f"\n#### {u['title']}\n"); m["parts"] += u["parts"]; m["page_end"] = max(m["page_end"], u["page_end"])
        else: merged.append(u)
    units = merged
    unit_rows = []
    for i, u in enumerate(units):
        text = "\n".join(u["parts"]).strip()
        uid = db.ex("INSERT INTO units(doc_id,idx,title,level,page_start,page_end,y,text) VALUES(?,?,?,?,?,?,?,?)",
                    (doc_id, i, u["title"][:200], u["level"], u["page_start"], u["page_end"], u["y"], text))
        unit_rows.append((u["page_start"], u["y"], uid))
        _chunks(doc_id, uid, text, u["page_start"])
    def unit_for(page, y):
        cand = None
        for (p, uy, uid) in unit_rows:
            if (p, uy) <= (page, y): cand = uid
        return cand or unit_rows[0][2]
    # ---------- figures ----------
    xref_pages = collections.Counter()
    for pg in doc:
        for im in pg.get_images(full=True): xref_pages[im[0]] += 1
    figs = []
    for pno, pg in enumerate(doc, 1):
        rect = pg.rect; parea = rect.width * rect.height
        tblocks = [(b[0], b[1], b[2], b[3], b[4]) for b in pg.get_text("blocks") if b[6] == 0]
        found = []
        try:
            for t in pg.find_tables().tables:
                if t.row_count >= 2 and t.col_count >= 2:
                    found.append(("table", tuple(t.bbox)))
        except Exception: pass
        for info in pg.get_image_info(xrefs=True):
            bb = tuple(info["bbox"]); w = bb[2]-bb[0]; h = bb[3]-bb[1]
            area = w*h
            if area / parea < 0.012 or w < 40 or h < 40: continue
            if area / parea > 0.85 and len(pg.get_text().strip()) > 200: continue  # page background / scan
            if xref_pages.get(info.get("xref"), 0) >= 3 and area / parea < 0.1: continue  # logos
            found.append(("image", bb))
        try:
            for r in pg.cluster_drawings():
                bb = (r.x0, r.y0, r.x1, r.y1); w = r.width; h = r.height
                if w < 80 or h < 60 or (w*h)/parea < 0.02 or (w*h)/parea > 0.9: continue
                if any(_inside(bb, f[1], 4) or _inside(f[1], bb, 4) for f in found): continue
                found.append(("diagram", bb))
        except Exception: pass
        for kind, bb in found:
            bb = (max(bb[0]-3, 0), max(bb[1]-3, 0), min(bb[2]+3, rect.x1), min(bb[3]+3, rect.y1))
            cap = _caption_near(pg, bb, tblocks)
            ratio = ((bb[2]-bb[0])*(bb[3]-bb[1])) / parea
            score = (2 if cap else 0) + (1 if 0.05 <= ratio <= 0.75 else 0) + (1 if kind in ("table", "diagram") else 0)
            figs.append(dict(page=pno, kind=kind, bbox=bb, caption=cap, score=score, ratio=ratio))
    for f in figs:
        kind, score = f["kind"], f["score"]
        if fig_option == "all": sel = 1
        elif fig_option == "important": sel = 1 if score >= 3 or (f["caption"] and score >= 2) else 0
        elif fig_option == "diagrams": sel = 1 if kind in ("diagram",) or (kind == "image" and score >= 2) else 0
        elif fig_option == "tables": sel = 1 if kind == "table" or re.match(r"(?i)\s*(chart|graph|table)", f["caption"] or "") else 0
        else: sel = 0  # manual
        pg = doc[f["page"]-1]
        fid = db.ex("INSERT INTO figures(doc_id,unit_id,page,kind,x0,y0,x1,y1,width,height,caption,score,selected,path) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (doc_id, unit_for(f["page"], f["bbox"][1]), f["page"], kind, *f["bbox"], 0, 0, f["caption"], score, sel, ""))
        pix = pg.get_pixmap(clip=fitz.Rect(*f["bbox"]), dpi=200)  # crop keeps original aspect ratio
        key = f"doc/{doc_id}/fig_{fid}.png"; storage.put(key, pix.tobytes("png"))
        db.ex("UPDATE figures SET width=?,height=?,path=? WHERE id=?", (pix.width, pix.height, key, fid))
    title = (doc.metadata or {}).get("title") or units[0]["title"]
    doc.close()
    return n, title

def render_page(pdf_bytes, page, zoom=1.6):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    png = doc[page-1].get_pixmap(matrix=fitz.Matrix(zoom, zoom)).tobytes("png"); doc.close(); return png

def crop_manual(pdf_bytes, page, bbox):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pix = doc[page-1].get_pixmap(clip=fitz.Rect(*bbox), dpi=200); png = pix.tobytes("png"); doc.close(); return png, pix.width, pix.height

def pdf_text_pages(pdf_bytes, user_id=None, max_ocr=30):
    """Per-page text for exam papers. Digital text first; OCR only for pages without text. -> [(page, text, conf, engine)]"""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf"); out = []; budget = max_ocr
    for i, pg in enumerate(doc, 1):
        t = pg.get_text("text").strip()
        if len(t) >= 40 or (t and not pg.get_images()): out.append((i, t, 1.0, "pdf-text")); continue   # short digital page is still digital
        if budget <= 0: out.append((i, "", 0.0, "skipped")); continue
        budget -= 1
        text, conf, _, eng = ocr.ocr_png(pg.get_pixmap(dpi=200).tobytes("png"), user_id=user_id)
        out.append((i, text, conf, eng))
    doc.close(); return out

def analyse_docx(doc_id, docx_bytes, filename="document.docx"):
    """Extract structured headings, paragraphs, and tables from a DOCX file into units and chunks."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid DOCX file (missing word/document.xml)")
        root = ET.fromstring(zf.read("word/document.xml"))
    body = root.find(f"{W}body")
    if body is None:
        raise ValueError("Empty DOCX document")

    units, cur = [], None
    page, char_budget = 1, 0
    def new_unit(title, lvl, pg):
        return dict(title=title, level=lvl, page_start=pg, page_end=pg, parts=[f"[[p.{pg}]]"], last_page=pg)

    for el in body:
        tag = el.tag.replace(W, "")
        if tag == "p":
            if el.find(f".//{W}br[@{W}type='page']") is not None:
                page += 1; char_budget = 0
            pstyle = el.find(f"{W}pPr/{W}pStyle")
            style = (pstyle.attrib.get(f"{W}val", "") if pstyle is not None else "").lower()
            text = "".join(t.text or "" for t in el.findall(f".//{W}t")).strip()
            if not text:
                continue
            char_budget += len(text)
            if char_budget > 2500:
                page += 1; char_budget = len(text)
            lvl = 1 if ("title" in style or "heading1" in style or style == "h1") else (2 if ("heading2" in style or style == "h2") else (3 if ("heading" in style or style == "h3") else 0))
            if lvl in (1, 2) and len(text) < 120:
                cur = new_unit(text, lvl, page); units.append(cur); continue
            if cur is None:
                cur = new_unit(os.path.splitext(filename)[0] or "Document", 1, page); units.append(cur)
            if cur["last_page"] != page:
                cur["parts"].append(f"[[p.{page}]]"); cur["last_page"] = page
            cur["parts"].append(f"\n### {text}\n" if lvl == 3 else text)
            cur["page_end"] = page
        elif tag == "tbl":
            rows = []
            for tr in el.findall(f"{W}tr"):
                cells = [re.sub(r"\s+", " ", "".join(t.text or "" for t in tc.findall(f".//{W}t")).strip()) for tc in tr.findall(f"{W}tc")]
                if any(cells): rows.append("| " + " | ".join(cells) + " |")
            if rows:
                if len(rows) > 1:
                    cols = rows[0].count("|") - 1
                    rows.insert(1, "| " + " | ".join(["---"] * max(1, cols)) + " |")
                if cur is None:
                    cur = new_unit(os.path.splitext(filename)[0] or "Document", 1, page); units.append(cur)
                cur["parts"].append("\n" + "\n".join(rows) + "\n")
                cur["page_end"] = page

    if not units:
        units = [new_unit(os.path.splitext(filename)[0] or "Document", 1, 1)]
    for i, u in enumerate(units):
        text = "\n".join(u["parts"]).strip()
        uid = db.ex("INSERT INTO units(doc_id,idx,title,level,page_start,page_end,y,text) VALUES(?,?,?,?,?,?,?,?)",
                    (doc_id, i, u["title"][:200], u["level"], u["page_start"], u["page_end"], 0.0, text))
        _chunks(doc_id, uid, text, u["page_start"])
    return page, units[0]["title"]
