"""AI Answer Evaluation: rubrics, evaluation (Gemini, schema-validated) with a clearly-labelled keyword fallback, gaps, recommendations."""
import json, re, collections
from typing import List, Optional
from pydantic import BaseModel, Field
from . import db, gemini, nlp

SYSTEM_RUBRICS = [  # (name, qtype key, criteria as fractions of max marks)
    ("Short answer / definition", "short", [("Conceptual Understanding", .4), ("Key Points", .4), ("Clarity", .2)]),
    ("Broad answer (5 marks style)", "broad", [("Conceptual Understanding", .3), ("Key Points", .3), ("Explanation", .2), ("Example / Application", .1), ("Presentation", .1)]),
    ("Long / essay answer", "long", [("Conceptual Understanding", .2), ("Key Points", .25), ("Explanation", .2), ("Example / Application", .1), ("Logical Organization", .1), ("Formula / Diagram", .1), ("Presentation", .05)]),
    ("Numerical / problem solving", "numerical", [("Correct Formula", .3), ("Steps and Method", .3), ("Calculation Accuracy", .3), ("Final Answer and Units", .1)]),
    ("Analytical answer", "analytical", [("Conceptual Understanding", .25), ("Reasoning and Justification", .35), ("Key Points", .25), ("Presentation", .15)]),
]

def seed_rubrics():
    if db.q("SELECT 1 FROM rubrics WHERE system=1 LIMIT 1", one=True): return
    for name, qt, crit in SYSTEM_RUBRICS:
        db.ex("INSERT INTO rubrics(user_id,name,qtype,max_marks,criteria,system) VALUES(NULL,?,?,?,?,1)", (name, qt, 1.0, json.dumps([dict(name=n, frac=f) for n, f in crit])))

def scale_rubric(r, max_marks):
    crit = json.loads(r["criteria"]); out = []
    for c in crit:
        mx = c["max"] if "max" in c else c["frac"] * max_marks
        if "max" in c and r["max_marks"] and abs(r["max_marks"] - max_marks) > 1e-6: mx = c["max"] * max_marks / r["max_marks"]
        out.append(dict(name=c["name"], max=round(mx, 2)))
    diff = round(max_marks - sum(c["max"] for c in out), 2)
    if out and abs(diff) > 0: out[0]["max"] = round(out[0]["max"] + diff, 2)
    return out

def pick_rubric(user_id, qtype, max_marks, rubric_id=None):
    if rubric_id:
        r = db.q("SELECT * FROM rubrics WHERE id=? AND (user_id=? OR system=1)", (rubric_id, user_id), one=True)
        if r: return r
    key = "numerical" if qtype in ("numerical", "problem_solving") else "analytical" if qtype == "analytical" else "short" if (max_marks <= 3 or qtype in ("short", "definition")) else "long" if max_marks >= 8 else "broad"
    return db.q("SELECT * FROM rubrics WHERE system=1 AND qtype=? LIMIT 1", (key,), one=True)

class CritScore(BaseModel): name: str; marks: float; reason: str = ""
class Missing(BaseModel): point: str; why: str = ""; kind: str = "concept"
class Mistake(BaseModel): sentence: str; type: str = "conceptual"; correction: str = ""
class Writing(BaseModel): grammar: str = ""; clarity: str = ""; structure: str = ""; vocabulary: str = ""; conciseness: str = ""; score_out_of_5: float = 3
class EvalOut(BaseModel):
    criteria: List[CritScore]; missing_points: List[Missing] = []; mistakes: List[Mistake] = []; writing: Writing = Writing()
    confidence: str = "medium"; summary: str = ""; improved_answer: str = ""; structure_suggestion: str = ""; examples: List[str] = []
    needs_diagram: bool = False; recommended_topics: List[str] = []

def retrieve_refs(user_id, course_id, question, k=5):
    sql = "SELECT c.text,c.page,c.doc_id,d.title FROM chunks c JOIN documents d ON d.id=c.doc_id WHERE d.user_id=? AND d.deleted=0"; args = [user_id]
    if course_id: sql += " AND d.course_id=?"; args.append(course_id)
    rows = db.q(sql + " LIMIT 4000", args)
    if not rows: return []
    sc = nlp.BM25([r["text"] for r in rows]).score(question)
    top = sorted(zip(sc, rows), key=lambda x: -x[0])[:k]
    return [dict(r, score=round(s, 2)) for s, r in top if s > 0]

def keyword_eval(question, answer, max_marks, refs, rubric_text):
    """No AI: coverage of important terms from the user's own course material. Labelled as a rough estimate only."""
    ref_text = rubric_text + " " + " ".join(r["text"] for r in refs)
    qt = set(nlp.stems(question))
    bm = nlp.BM25([r["text"] for r in refs]) if refs else None
    freq = collections.Counter(t for t in nlp.stems(ref_text) if t not in qt)
    key = [t for t, c in freq.most_common(40) if len(t) > 3][:15]
    ans = set(nlp.stems(answer)); hit = [t for t in key if t in ans]; miss = [t for t in key if t not in ans]
    cov = len(hit) / len(key) if key else 0
    return dict(coverage=round(cov, 2), missing_terms=miss[:10], matched_terms=hit, estimate=round(cov * max_marks * 0.8, 1), key_terms=len(key))

def evaluate(sub, refs, rubric, user_id):
    maxm = float(sub["max_marks"]); crit = scale_rubric(rubric, maxm)
    if sub["ocr_conf"] is not None and sub["ocr_conf"] < 0.4: raise ValueError("The handwriting/OCR confidence is too low. Please correct the extracted text first — an unreadable answer is not evaluated.")
    if "[[unreadable]]" in (sub["answer_text"] or "") or len((sub["answer_text"] or "").strip()) < 3: raise ValueError("Answer text is empty or unreadable.")
    if not gemini.available():
        k = keyword_eval(sub["question_text"], sub["answer_text"], maxm, refs, "")
        res = dict(mode="keyword", labelled="Rough keyword-coverage estimate from your own course material. NOT a rubric-based evaluation.",
                   criteria=[], keyword=k, missing_points=[dict(point=f"Term not found in your answer: {t}", why="It appears repeatedly in your course material for this topic.", kind="term") for t in k["missing_terms"]],
                   mistakes=[], writing={}, confidence="low", summary="Set GEMINI_API_KEY for criterion-wise marking, mistake detection and a model answer.", improved_answer="", structure_suggestion="", examples=[])
        return res, k["estimate"], "low", "keyword"
    ref_txt = "\n".join(f'[R{i+1}] ({r["title"]}, p.{r["page"]}) {r["text"][:900]}' for i, r in enumerate(refs)) or "(no course material available; use general academic knowledge and say so in the summary)"
    sys = ("You are a fair university examiner. Evaluate the student's answer using ONLY the rubric criteria given. Prefer the REFERENCE MATERIAL over general knowledge. "
           "Give partial marks; never exceed a criterion's max; keep conceptual correctness separate from language quality (only the Presentation/Clarity criteria may reflect language). "
           "Quote the problematic sentence exactly in mistakes[].sentence and give a corrected explanation. If you are unsure, lower confidence. "
           'Return JSON: {"criteria":[{"name","marks","reason"}],"missing_points":[{"point","why","kind":"concept|definition|explanation|step|formula|example|comparison|diagram"}],'
           '"mistakes":[{"sentence","type":"conceptual|factual|formula|calculation|irrelevant|contradiction|terminology|reasoning","correction"}],'
           '"writing":{"grammar","clarity","structure","vocabulary","conciseness","score_out_of_5"},"confidence":"low|medium|high","summary","improved_answer","structure_suggestion","examples":[],"needs_diagram":bool,"recommended_topics":[]}. '
           f"Write feedback in {sub['language']}. The improved_answer should suit a {maxm:g}-mark answer.")
    user = (f"QUESTION ({maxm:g} marks, exam type: {sub['exam_type'] or 'n/a'}, expected length: {sub['expected_length'] or 'n/a'}):\n{sub['question_text']}\n\n"
            f"RUBRIC:\n" + "\n".join(f"- {c['name']} (max {c['max']})" for c in crit) + f"\n\nREFERENCE MATERIAL:\n{ref_txt}\n\nSTUDENT ANSWER:\n{sub['answer_text'][:8000]}")
    out = gemini.generate_model(sys, user, EvalOut, user_id=user_id, kind="evaluate", max_tokens=8192)
    byname = {c.name.strip().lower(): c for c in out.criteria}; final = []
    for c in crit:
        got = byname.get(c["name"].lower()); m = max(0.0, min(float(got.marks), c["max"])) if got else 0.0
        final.append(dict(name=c["name"], marks=round(m, 2), max=c["max"], reason=got.reason if got else "Not assessed by the model."))
    total = round(sum(c["marks"] for c in final), 2)
    conf = out.confidence if out.confidence in ("low", "medium", "high") else "medium"
    if not refs and conf == "high": conf = "medium"
    res = dict(mode="ai", labelled="AI-estimated marks — not official examiner marks.", criteria=final, missing_points=[m.model_dump() for m in out.missing_points],
               mistakes=[m.model_dump() for m in out.mistakes], writing=out.writing.model_dump(), confidence=conf, summary=out.summary, improved_answer=out.improved_answer,
               structure_suggestion=out.structure_suggestion, examples=out.examples, needs_diagram=out.needs_diagram, recommended_topics=out.recommended_topics,
               references=[dict(title=r["title"], page=r["page"], doc_id=r["doc_id"]) for r in refs])
    return res, total, conf, "ai"

def record_gaps(user_id, topic_id, points):
    for p in points:
        key = re.sub(r"\s+", " ", p.strip().lower())[:200]
        if not key: continue
        row = db.q("SELECT id FROM gaps WHERE user_id=? AND point=? AND COALESCE(topic_id,0)=COALESCE(?,0)", (user_id, key, topic_id), one=True)
        if row: db.ex("UPDATE gaps SET times=times+1,last_seen=CURRENT_TIMESTAMP,resolved=0 WHERE id=?", (row["id"],))
        else: db.ex("INSERT INTO gaps(user_id,topic_id,point) VALUES(?,?,?)", (user_id, topic_id, key))

class ModelAns(BaseModel): answer: str; structure: str = ""; key_points: List[str] = []; examples: List[str] = []
def model_answer(question, marks, language, refs, user_id):
    ref_txt = "\n".join(f'[R{i+1}] (p.{r["page"]}) {r["text"][:800]}' for i, r in enumerate(refs))
    sys = (f"Write a model exam answer worth {marks:g} marks in {language}. Use the reference material when available and do not invent facts. Length should fit the marks: 2-mark = 2-3 lines, 3-mark = short paragraph, 5-mark = ~150-200 words with an example, 10-mark = structured essay with headings. "
           'Return JSON {"answer","structure","key_points":[],"examples":[]}.')
    return gemini.generate_model(sys, f"QUESTION:\n{question}\n\nREFERENCE MATERIAL:\n{ref_txt or '(none)'}", ModelAns, user_id=user_id, kind="model-answer").model_dump()

def topic_performance(user_id):
    rows = db.q("SELECT e.topic_id,e.total,e.max_marks,e.created,t.name FROM evaluations e LEFT JOIN topics t ON t.id=e.topic_id WHERE e.user_id=? ORDER BY e.id", (user_id,))
    by = {}
    for r in rows:
        k = r["topic_id"]; b = by.setdefault(k, dict(topic_id=k, topic=r["name"] or "No topic", pct=[], n=0)); b["pct"].append(100 * r["total"] / r["max_marks"] if r["max_marks"] else 0); b["n"] += 1
    out = []
    for b in by.values():
        p = b["pct"]; out.append(dict(topic_id=b["topic_id"], topic=b["topic"], attempts=b["n"], avg_pct=round(sum(p) / len(p), 1), latest_pct=round(p[-1], 1), trend=round(p[-1] - p[0], 1) if len(p) > 1 else None))
    return sorted(out, key=lambda x: x["avg_pct"])

def recommendations(user_id, topic_id):
    """Link a weak topic to notes, flashcards, past exam questions and practice. Everything comes from the user's own data."""
    topic = db.q("SELECT * FROM topics WHERE id=?", (topic_id,), one=True) if topic_id else None
    if not topic: return dict(topic=None, notes=[], flashcards=0, past_questions=[], gaps=[])
    query = topic["name"] + " " + (topic["keywords"] or "")
    units = db.q("SELECT u.id,u.doc_id,u.title,u.page_start,u.text,d.title AS doc FROM units u JOIN documents d ON d.id=u.doc_id WHERE d.user_id=? AND d.deleted=0 LIMIT 3000", (user_id,))
    notes = []
    if units:
        sc = nlp.BM25([u["title"] + " " + u["text"][:1500] for u in units]).score(query)
        notes = [dict(doc_id=u["doc_id"], unit_id=u["id"], doc=u["doc"], title=u["title"], page=u["page_start"]) for s, u in sorted(zip(sc, units), key=lambda x: -x[0])[:3] if s > 0]
    cards = db.q("SELECT COUNT(*) AS c FROM flashcards WHERE user_id=? AND topic_id=?", (user_id, topic_id), one=True)["c"]
    past = db.q("SELECT eq.id,eq.text,eq.marks,p.academic_year,p.exam_type FROM exam_questions eq JOIN exam_papers p ON p.id=eq.paper_id WHERE eq.topic_id=? AND p.user_id=? AND p.deleted=0 ORDER BY p.academic_year DESC LIMIT 5", (topic_id, user_id))
    gaps = db.q("SELECT point,times FROM gaps WHERE user_id=? AND topic_id=? AND resolved=0 ORDER BY times DESC LIMIT 8", (user_id, topic_id))
    return dict(topic=dict(id=topic["id"], name=topic["name"]), notes=notes, flashcards=cards, past_questions=past, gaps=gaps)
