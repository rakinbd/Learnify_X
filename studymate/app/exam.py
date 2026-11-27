"""Exam Pattern Intelligence: question segmentation, classification, frequency, marks, similarity, trends, priority, report."""
import re, json, collections, math
from typing import List, Optional
from pydantic import BaseModel
from . import db, gemini, nlp

BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
QTYPES = ["mcq", "short", "broad", "analytical", "numerical", "problem_solving", "definition", "comparison", "diagram"]
EXAM_TYPES = ["CT", "Midterm", "Final", "Quiz", "Assignment", "Other"]

# ---------------------------------------------------------------- segmentation
MAIN = re.compile(r"^\s*(?:Q(?:uestion)?\.?\s*)?(\d{1,2})\s*[\.\):।]\s*(.*)$", re.I)
SUB = re.compile(r"^\s*\(?([a-hA-H]|i{1,3}|iv|v)\)[\s\.]\s*(.*)$")
MARKS = [re.compile(r"\[\s*(\d+(?:\.\d+)?)\s*\]"), re.compile(r"\(\s*(\d+(?:\.\d+)?)\s*(?:marks?|mark)\s*\)", re.I), re.compile(r"(\d+(?:\.\d+)?)\s*marks?\b", re.I), re.compile(r"\(\s*(\d+(?:\.\d+)?)\s*\)\s*$")]

def _marks(text):
    for rx in MARKS:
        m = rx.findall(text)
        if m: return float(m[-1])
    return None
def _strip_marks(t):
    for rx in MARKS: t = rx.sub("", t)
    return re.sub(r"\s+", " ", t).strip()

def segment(pages):
    """pages: [(page_no, text)] -> [{number,parent_number,page,text,marks}]. Deterministic regex segmentation."""
    items, cur = [], None
    def push():
        nonlocal cur
        if cur and len(cur["text"].strip()) >= (1 if cur["parent_number"] else 8): items.append(cur)
        cur = None
    def start_sub(parent, letter, text, pno):
        nonlocal cur
        push(); cur = dict(number=f"{parent}({letter.lower()})", parent_number=parent, page=pno, text=text, marks=None)
    for pno, text in pages:
        for raw in text.translate(BN).splitlines():
            line = raw.strip()
            if not line: continue
            m = MAIN.match(line)
            if m:
                push(); cur = dict(number=m.group(1), parent_number=None, page=pno, text=m.group(2), marks=None)
                s0 = SUB.match(m.group(2))
                if s0:  # "2. (a) Explain ..." on one line
                    cur["text"] = ""; start_sub(m.group(1), s0.group(1), s0.group(2), pno)
                continue
            s = SUB.match(line)
            if s and cur is not None:
                start_sub(cur["parent_number"] or cur["number"], s.group(1), s.group(2), pno); continue
            if cur is not None: cur["text"] += " " + line
    push()
    for it in items:
        it["marks"] = _marks(it["text"]); it["text"] = _strip_marks(it["text"])
    byp = collections.defaultdict(list)
    for it in items:
        if it["parent_number"]: byp[it["parent_number"]].append(it)
    drop = set()
    for p, subs in byp.items():   # MCQ: 3-5 short lettered options under one question -> merge into the question
        if 3 <= len(subs) <= 5 and all(len(s["text"]) < 90 and s["marks"] is None for s in subs):
            parent = next((x for x in items if x["number"] == p and not x["parent_number"]), None)
            if parent:
                parent["text"] += " Options: " + " | ".join(f"({s['number'][-2]}) {s['text']}" for s in subs); drop |= {id(s) for s in subs}
    return [i for i in items if id(i) not in drop]

class AISeg(BaseModel):
    number: str; text: str; marks: Optional[float] = None; page: Optional[int] = None; parent_number: Optional[str] = None
class AISegs(BaseModel): questions: List[AISeg]
def segment_ai(pages, user_id=None):
    txt = "\n".join(f"[[page {p}]]\n{t}" for p, t in pages)[:60000]
    sys = ('Extract every exam question from this question paper text. Keep original numbering, marks, and wording; do NOT invent or fix questions. '
           'Return JSON {"questions":[{"number":"1","parent_number":null,"text":str,"marks":number|null,"page":int}]}. Sub-questions get number like "2(a)" and parent_number "2". MCQ options stay inside the question text.')
    return [q.model_dump() for q in gemini.generate_model(sys, txt, AISegs, user_id=user_id, kind="exam-extract", model=None).questions]

# ---------------------------------------------------------------- heuristics
def heuristic_type(text, marks, is_mcq=False):
    t = text.lower()
    if is_mcq or re.search(r"options:|\(a\).*\(b\)", t): return "mcq"
    if re.search(r"\b(compare|difference between|distinguish|contrast)\b", t): return "comparison"
    if re.search(r"\b(draw|sketch|label|block diagram|circuit diagram|flowchart|er diagram)\b", t): return "diagram"
    if re.search(r"\b(calculate|compute|find the value|determine the|how many|solve for)\b", t) and re.search(r"\d", t): return "numerical"
    if re.search(r"\b(write a program|write an? (assembly )?program|design|solve|algorithm|develop)\b", t): return "problem_solving"
    if re.search(r"^\s*(define|what is|what are|state)\b", t) and (marks or 3) <= 4: return "definition"
    if re.search(r"\b(analy[sz]e|justify|evaluate|critically|why|assess|discuss the impact)\b", t): return "analytical"
    return "short" if (marks or 5) <= 3 else "broad"

def heuristic_difficulty(qtype, marks):
    m = marks or 3
    lvl = 0 if m <= 2 else 1 if m <= 5 else 2
    if qtype in ("numerical", "analytical", "problem_solving") and lvl < 2: lvl += 1
    return ["easy", "medium", "hard"][lvl]

def topic_candidates(course_id):
    return db.q("SELECT id,parent_id,name,kind,keywords,weight FROM topics WHERE course_id=? ORDER BY id", (course_id,))

def _kw_phrases(kw):
    return [k.strip().lower() for k in re.split(r"[,;\n]", kw or "") if k.strip()]

def keyword_topic(text, topics):
    """-> (topic_id|None, confidence). Never invents a topic: below threshold the question stays Unclassified.
    Evidence: the topic's own words, each of its keyword phrases (an exact hit counts strongly), and lexical similarity."""
    if not topics: return None, 0.0
    low = " " + re.sub(r"[^a-z0-9\u0980-\u09ff]+", " ", text.lower()) + " "
    qs = set(nlp.stems(text)); qe = nlp.hash_embed(text); scored = []
    for t in topics:
        if t["kind"] == "chapter" and any(x["parent_id"] == t["id"] for x in topics): continue   # prefer the specific topic under a chapter
        name_t = set(nlp.stems(t["name"]))
        name_ov = len(name_t & qs) / len(name_t) if name_t else 0
        phrases = _kw_phrases(t["keywords"]); hits = 0
        for ph in phrases:
            norm = " " + re.sub(r"[^a-z0-9\u0980-\u09ff]+", " ", ph).strip() + " "
            if norm.strip() and (norm in low or set(nlp.stems(ph)) and set(nlp.stems(ph)) <= qs): hits += 1
        kw = (1 - 0.3 ** hits) if phrases else 0.0   # one exact keyword hit = 0.7, two = 0.91
        cs = max(0.0, nlp.cos(qe, nlp.hash_embed(t["name"] + " " + (t["keywords"] or ""))))
        scored.append((0.45 * name_ov + 0.4 * kw + 0.15 * cs, t["id"]))
    if not scored: return None, 0.0
    scored.sort(reverse=True); best, tid = scored[0]; second = scored[1][0] if len(scored) > 1 else 0.0
    if best < 0.28 or (best - second) < 0.03 and best < 0.5: return None, round(best, 2)
    return tid, round(min(best, 0.95), 2)

class AIClass(BaseModel):
    id: int; topic_id: Optional[int] = None; confidence: float = 0.0; qtype: Optional[str] = None; difficulty: Optional[str] = None
class AIClasses(BaseModel): items: List[AIClass]
def classify_ai(questions, topics, user_id=None):
    allowed = {t["id"] for t in topics}
    tl = "\n".join(f'{t["id"]}: {t["name"]} ({t["kind"]}) keywords: {t["keywords"]}' for t in topics)
    out = {}
    for i in range(0, len(questions), 15):
        batch = questions[i:i + 15]
        sys = ("Classify university exam questions against the course syllabus topics below. Use ONLY listed topic ids; if none fits with reasonable confidence return topic_id null. Never invent topics. "
               f"qtype must be one of {QTYPES}; difficulty easy|medium|hard. confidence 0..1. Return JSON {{\"items\":[{{\"id\":int,\"topic_id\":int|null,\"confidence\":number,\"qtype\":str,\"difficulty\":str}}]}}.\n\nTOPICS:\n{tl}")
        r = gemini.generate_model(sys, "\n".join(f'{q["id"]}: ({q.get("marks")} marks) {q["text"][:400]}' for q in batch), AIClasses, user_id=user_id, kind="exam-classify", model=None)
        for it in r.items:
            tid = it.topic_id if it.topic_id in allowed else None
            out[it.id] = dict(invalid=(it.topic_id is not None and tid is None), topic_id=tid, confidence=max(0, min(1, it.confidence)) if tid else 0.0,
                              qtype=it.qtype if it.qtype in QTYPES else None, difficulty=it.difficulty if it.difficulty in ("easy", "medium", "hard") else None)
    return out

def classify_paper(paper_id, user_id=None):
    p = db.q("SELECT * FROM exam_papers WHERE id=?", (paper_id,), one=True)
    qs = db.q("SELECT * FROM exam_questions WHERE paper_id=? AND reviewed=0", (paper_id,))
    topics = topic_candidates(p["course_id"]); ai_map = {}
    if topics and gemini.available() and qs:
        try: ai_map = classify_ai(qs, topics, user_id)
        except Exception as e: db.ex("INSERT INTO errors(where_,message) VALUES(?,?)", ("classify", str(e)[:300]))
    for q in qs:
        is_mcq = bool(re.search(r"options:", q["text"], re.I))
        a = ai_map.get(q["id"])
        if a and a.get("invalid"): a = None      # the model named a topic that is not in the syllabus: discard, never invent
        if a:
            tid, conf, src = a["topic_id"], a["confidence"], "ai"
            qt = a["qtype"] or heuristic_type(q["text"], q["marks"], is_mcq); df = a["difficulty"] or heuristic_difficulty(qt, q["marks"])
        else:
            tid, conf = keyword_topic(q["text"], topics); src = "keyword"
            qt = heuristic_type(q["text"], q["marks"], is_mcq); df = heuristic_difficulty(qt, q["marks"])
        db.ex("UPDATE exam_questions SET topic_id=?,confidence=?,qtype=?,difficulty=?,classif_source=? WHERE id=?", (tid, conf, qt, df, src, q["id"]))

# ---------------------------------------------------------------- statistics
def _rows(course_id, f):
    sql = ("SELECT eq.id,eq.text,eq.marks,eq.qtype,eq.difficulty,eq.topic_id,eq.confidence,eq.page,eq.number,eq.paper_id,"
           "p.exam_type,p.academic_year,p.semester,p.title AS paper_title FROM exam_questions eq JOIN exam_papers p ON p.id=eq.paper_id "
           "WHERE p.course_id=? AND p.deleted=0 AND p.status='ready'")
    args = [course_id]
    for k, col in (("exam_type", "p.exam_type"), ("year", "p.academic_year"), ("semester", "p.semester")):
        if f.get(k): sql += f" AND {col}=?"; args.append(f[k])
    if f.get("topic_id"): sql += " AND eq.topic_id=?"; args.append(int(f["topic_id"]))
    if f.get("reviewed_only"): sql += " AND eq.reviewed=1"
    return db.q(sql, args)

def _papers(course_id, f):
    sql = "SELECT id,exam_type,academic_year,semester FROM exam_papers WHERE course_id=? AND deleted=0 AND status='ready'"; args = [course_id]
    for k, col in (("exam_type", "exam_type"), ("year", "academic_year"), ("semester", "semester")):
        if f.get(k): sql += f" AND {col}=?"; args.append(f[k])
    return db.q(sql, args)

def frequency(course_id, f):
    rows, papers = _rows(course_id, f), _papers(course_id, f)
    topics = {t["id"]: t for t in topic_candidates(course_id)}
    agg = {}
    for r in rows:
        k = r["topic_id"]; a = agg.setdefault(k, dict(topic_id=k, topic=(topics[k]["name"] if k in topics else "Unclassified"), appearances=0, papers=set(), marks=0.0, by_year=collections.Counter(), by_exam=collections.Counter(), by_sem=collections.Counter(), conf=[]))
        a["appearances"] += 1; a["papers"].add(r["paper_id"]); a["marks"] += r["marks"] or 0
        a["by_year"][r["academic_year"] or "?"] += 1; a["by_exam"][r["exam_type"] or "?"] += 1; a["by_sem"][r["semester"] or "?"] += 1; a["conf"].append(r["confidence"] or 0)
    n = len(papers) or 1; out = []
    for a in agg.values():
        out.append(dict(topic_id=a["topic_id"], topic=a["topic"], appearances=a["appearances"], papers=len(a["papers"]), pct=round(100 * len(a["papers"]) / n, 1),
                        marks=a["marks"], by_year=dict(a["by_year"]), by_exam=dict(a["by_exam"]), by_semester=dict(a["by_sem"]), avg_confidence=round(sum(a["conf"]) / len(a["conf"]), 2)))
    out.sort(key=lambda x: (-x["appearances"], x["topic"]))
    return dict(total_papers=len(papers), total_questions=len(rows), rows=out)

def marks_distribution(course_id, f):
    rows = _rows(course_id, f); topics = {t["id"]: t for t in topic_candidates(course_id)}
    def chapter_of(tid):
        t = topics.get(tid)
        while t and t["kind"] != "chapter" and t["parent_id"] in topics: t = topics[t["parent_id"]]
        return t["name"] if t and t["kind"] == "chapter" else ("Unclassified" if not t else t["name"])
    def bucket(keyf):
        d = collections.defaultdict(lambda: [0.0, 0])
        for r in rows:
            k = keyf(r); d[k][0] += r["marks"] or 0; d[k][1] += 1 if r["marks"] else 0
        return [dict(key=k, marks=v[0], avg=round(v[0] / v[1], 2) if v[1] else 0, questions=v[1]) for k, v in sorted(d.items(), key=lambda kv: -kv[1][0])]
    return dict(by_topic=bucket(lambda r: topics[r["topic_id"]]["name"] if r["topic_id"] in topics else "Unclassified"),
                by_chapter=bucket(lambda r: chapter_of(r["topic_id"])), by_qtype=bucket(lambda r: r["qtype"] or "?"),
                by_exam_type=bucket(lambda r: r["exam_type"] or "?"), by_year=bucket(lambda r: r["academic_year"] or "?"),
                without_marks=sum(1 for r in rows if not r["marks"]))

def _slope(points):
    if len(points) < 3: return None
    xs = list(range(len(points))); mx, my = sum(xs) / len(xs), sum(points) / len(points)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, points)) / den if den else 0

def trends(course_id, f):
    rows = _rows(course_id, f); topics = {t["id"]: t["name"] for t in topic_candidates(course_id)}
    years = sorted({r["academic_year"] or "?" for r in rows})
    per_paper_year = collections.Counter(); seen = set()
    for r in rows:
        if r["paper_id"] not in seen: seen.add(r["paper_id"]); per_paper_year[r["academic_year"] or "?"] += 1
    tt = collections.defaultdict(lambda: collections.Counter())
    for r in rows: tt[topics.get(r["topic_id"], "Unclassified")][r["academic_year"] or "?"] += 1
    topic_rows = []
    for name, c in tt.items():
        series = [c.get(y, 0) for y in years]; s = _slope(series)
        topic_rows.append(dict(topic=name, series=series, direction=("insufficient data (need 3+ years)" if s is None else "increasing" if s > 0.15 else "decreasing" if s < -0.15 else "stable"), slope=None if s is None else round(s, 2)))
    def share(field, cats):
        out = {}
        for c in cats: out[c] = [sum(1 for r in rows if (r["academic_year"] or "?") == y and r[field] == c) for y in years]
        return out
    qts = sorted({r["qtype"] for r in rows if r["qtype"]}); dfs = ["easy", "medium", "hard"]
    return dict(years=years, papers_per_year=[per_paper_year.get(y, 0) for y in years], topics=sorted(topic_rows, key=lambda t: t["topic"]),
                qtypes=share("qtype", qts), difficulty=share("difficulty", dfs),
                marks_by_year=[sum((r["marks"] or 0) for r in rows if (r["academic_year"] or "?") == y) for y in years],
                note="Trends need at least 3 distinct years to be meaningful.")

DEFAULT_W = dict(frequency=0.30, marks=0.25, recency=0.20, papers=0.15, syllabus=0.10, high=60, medium=35)
def get_weights(course_id):
    r = db.q("SELECT weights FROM course_weights WHERE course_id=?", (course_id,), one=True)
    w = dict(DEFAULT_W); 
    if r: w.update(json.loads(r["weights"]))
    return w
def set_weights(course_id, w):
    clean = {k: float(w[k]) for k in DEFAULT_W if k in w and 0 <= float(w[k]) <= 100}
    s = sum(clean.get(k, DEFAULT_W[k]) for k in ("frequency", "marks", "recency", "papers", "syllabus"))
    if s <= 0: raise ValueError("weights must not all be zero")
    val = json.dumps(clean)
    if db.IS_PG: db.ex("INSERT INTO course_weights(course_id,weights) VALUES(?,?) ON CONFLICT (course_id) DO UPDATE SET weights=EXCLUDED.weights", (course_id, val))
    else: db.ex("INSERT OR REPLACE INTO course_weights(course_id,weights) VALUES(?,?)", (course_id, val))
    return get_weights(course_id)

def priority(course_id, f=None):
    f = f or {}; rows = [r for r in _rows(course_id, f) if r["topic_id"]]; papers = _papers(course_id, f)
    topics = {t["id"]: t for t in topic_candidates(course_id)}; W = get_weights(course_id); n = len(papers)
    yrs = sorted({p["academic_year"] for p in papers if p["academic_year"]})
    def rec_w(y): return 1 / (1 + (len(yrs) - 1 - yrs.index(y))) if y in yrs else 0.3
    tot_rec = sum(rec_w(p["academic_year"]) for p in papers) or 1
    stat = {}
    for r in rows:
        s = stat.setdefault(r["topic_id"], dict(app=0, marks=0.0, papers={}, last=None)); s["app"] += 1; s["marks"] += r["marks"] or 0
        s["papers"][r["paper_id"]] = r["academic_year"]
        if r["academic_year"] and (s["last"] is None or r["academic_year"] > s["last"]): s["last"] = r["academic_year"]
    if not stat: return dict(rows=[], weights=W, total_papers=n, warning="No classified questions yet.", disclaimer=DISCLAIMER)
    mx_app = max(s["app"] for s in stat.values()); mx_marks = max(s["marks"] for s in stat.values()) or 1; mx_w = max((t["weight"] or 1) for t in topics.values()) or 1
    out = []
    for tid, s in stat.items():
        fac = dict(frequency=s["app"] / mx_app, marks=s["marks"] / mx_marks, papers=len(s["papers"]) / n if n else 0,
                   recency=sum(rec_w(y) for y in s["papers"].values()) / tot_rec, syllabus=(topics[tid]["weight"] or 1) / mx_w)
        tw = sum(W[k] for k in fac) or 1
        score = round(100 * sum(W[k] * v for k, v in fac.items()) / tw, 1)
        level = "High" if score >= W["high"] else "Medium" if score >= W["medium"] else "Low"
        reason = (f"Appeared {s['app']}× in {len(s['papers'])} of {n} papers; {s['marks']:g} marks in total; last seen {s['last'] or 'unknown'}; syllabus weight {topics[tid]['weight']:g}.")
        out.append(dict(topic_id=tid, topic=topics[tid]["name"], score=score, level=level, appearances=s["app"], papers=len(s["papers"]), marks=s["marks"], reason=reason,
                        factors={k: round(v, 3) for k, v in fac.items()}))
    out.sort(key=lambda r: -r["score"])
    return dict(rows=out, weights=W, total_papers=n, disclaimer=DISCLAIMER, warning=("Only %d paper(s) analysed — priorities are weak evidence." % n) if n < 3 else "")
DISCLAIMER = "Priority reflects past papers only. Historical frequency does not guarantee future exam questions."

# ---------------------------------------------------------------- similarity
def _union(parents, a, b):
    ra, rb = _find(parents, a), _find(parents, b)
    if ra != rb: parents[rb] = ra
def _find(p, x):
    while p.setdefault(x, x) != x: p[x] = p[p[x]]; x = p[x]
    return x

def similarity(course_id, user_id, f=None):
    rows = [r for r in _rows(course_id, f or {}) if len(r["text"]) > 12]
    method = "hashing (lexical)"
    vecs = None
    if gemini.available() and rows:
        try: vecs = gemini.embed([r["text"] for r in rows], user_id); method = "gemini-embeddings"
        except Exception as e: db.ex("INSERT INTO errors(where_,message) VALUES(?,?)", ("embed", str(e)[:300]))
    if vecs is None: vecs = [nlp.hash_embed(r["text"]) for r in rows]
    try:
        import numpy as np
        M = np.array(vecs, dtype="float32"); M /= (np.linalg.norm(M, axis=1, keepdims=True) + 1e-9); S = M @ M.T
        get = lambda i, j: float(S[i, j])
    except ImportError:
        get = lambda i, j: nlp.cos(vecs[i], vecs[j])
    hi, lo = (0.90, 0.72) if method.startswith("gemini") else (0.62, 0.40)
    norm = lambda t: re.sub(r"[^a-z0-9ঀ-৿]+", " ", t.lower()).strip()
    pairs = []; same_paper_ok = False
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if a["paper_id"] == b["paper_id"]: continue
            if norm(a["text"]) == norm(b["text"]): pairs.append((i, j, 1.0, "exact")); continue
            c = get(i, j); jac = nlp.jaccard(a["text"], b["text"])
            if nlp.numeric_template(a["text"]) == nlp.numeric_template(b["text"]) and re.search(r"\d", a["text"]): pairs.append((i, j, max(c, .9), "numeric_pattern")); continue
            if c >= hi and jac >= 0.3: pairs.append((i, j, c, "reworded"))
            elif c >= lo and jac >= 0.12 and (a["topic_id"] and a["topic_id"] == b["topic_id"] or c >= hi): pairs.append((i, j, c, "same_concept" if a["topic_id"] == b["topic_id"] else "semantic"))
            # keywords alone never make questions identical: require both cosine and token overlap
    parents = {}; kinds = collections.defaultdict(set); score = {}
    for i, j, c, k in pairs: _union(parents, i, j); score[(i, j)] = c
    comp = collections.defaultdict(set)
    for i, j, c, k in pairs: comp[_find(parents, i)] |= {i, j}
    order = {"exact": 0, "numeric_pattern": 1, "reworded": 2, "semantic": 3, "same_concept": 4}
    ckind = {}
    for i, j, c, k in pairs:
        r = _find(parents, i); ckind[r] = min(ckind.get(r, k), k, key=lambda x: order[x])
    topics = {t["id"]: t["name"] for t in topic_candidates(course_id)}
    db.ex("DELETE FROM similarity_groups WHERE course_id=?", (course_id,))
    out = []
    for root, idxs in comp.items():
        idxs = sorted(idxs); tcount = collections.Counter(rows[i]["topic_id"] for i in idxs if rows[i]["topic_id"])
        concept = topics.get(tcount.most_common(1)[0][0]) if tcount else " ".join(sorted(set.intersection(*[set(nlp.stems(rows[i]["text"])) for i in idxs]))[:4]) or "shared wording"
        gid = db.ex("INSERT INTO similarity_groups(course_id,user_id,kind,concept,method) VALUES(?,?,?,?,?)", (course_id, user_id, ckind[root], concept, method))
        anchor = idxs[0]; members = []
        for i in idxs:
            sc = 1.0 if i == anchor else round(get(anchor, i), 3)
            db.ex("INSERT INTO group_members(group_id,question_id,score) VALUES(?,?,?)", (gid, rows[i]["id"], sc))
            members.append(dict(question_id=rows[i]["id"], text=rows[i]["text"], paper=rows[i]["paper_title"], year=rows[i]["academic_year"], exam_type=rows[i]["exam_type"], page=rows[i]["page"], paper_id=rows[i]["paper_id"], score=sc))
        out.append(dict(id=gid, kind=ckind[root], concept=concept, members=members))
    out.sort(key=lambda g: (order[g["kind"]], -len(g["members"])))
    return dict(groups=out, method=method, note="Offline hashing similarity is lexical; set GEMINI_API_KEY for semantic embeddings." if method.startswith("hashing") else "")

# ---------------------------------------------------------------- report
def report_pdf(title, course, sections):
    """sections: [(heading, [header...], [[row...]...], note)] -> PDF bytes using PyMuPDF Story (no extra system libs)."""
    import html, pymupdf as fitz
    esc = lambda s: html.escape(str(s))
    body = [f"<h1>{esc(title)}</h1><p>{esc(course)}</p><p><i>{esc(DISCLAIMER)}</i></p>"]
    for h, head, rows, note in sections:
        body.append(f"<h2>{esc(h)}</h2>")
        if rows:
            body.append("<table border='1' cellpadding='3' width='100%'><tr>" + "".join(f"<th>{esc(x)}</th>" for x in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in rows) + "</table>")
        else: body.append("<p>No data.</p>")
        if note: body.append(f"<p><small>{esc(note)}</small></p>")
    story = fitz.Story(html="<html><body style='font-family:sans-serif;font-size:10pt'>" + "".join(body) + "</body></html>")
    import io
    buf = io.BytesIO(); w = fitz.DocumentWriter(buf); mediabox = fitz.paper_rect("a4"); where = mediabox + (36, 36, -36, -36)
    more = 1
    while more:
        dev = w.begin_page(mediabox); more, _ = story.place(where); story.draw(dev); w.end_page()
    w.close(); return buf.getvalue()
