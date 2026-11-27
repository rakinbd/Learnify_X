"""RAG chat, spaced repetition (SM-2), study planner, analytics, multi-document analysis. Everything derives from real stored data."""
import json, math, re, collections, datetime as dt
from typing import List, Optional
from pydantic import BaseModel
from . import db, gemini, nlp, ai

def today(): return dt.date.today().isoformat()
def log_error_safe(where, e):
    try: db.ex("INSERT INTO errors(where_,message) VALUES(?,?)", (where, str(e)[:300]))
    except Exception: pass

# ============================================================ RAG
def ensure_embeddings(doc_ids, user_id=None, cap=300):
    if not gemini.available(): return
    for d in doc_ids:
        rows = db.q("SELECT id,text FROM chunks WHERE doc_id=? AND (emb IS NULL OR emb_method<>'gemini') LIMIT ?", (d, cap))
        if not rows: continue
        vecs = gemini.embed([r["text"] for r in rows], user_id)
        for r, v in zip(rows, vecs): db.ex("UPDATE chunks SET emb=?,emb_method='gemini' WHERE id=?", (json.dumps([round(x, 5) for x in v]), r["id"]))

def retrieve(doc_ids, query, k=6, user_id=None):
    ph = ",".join("?" * len(doc_ids))
    rows = db.q(f"SELECT c.id,c.doc_id,c.page,c.text,c.emb,c.emb_method,d.title FROM chunks c JOIN documents d ON d.id=c.doc_id WHERE c.doc_id IN ({ph})", doc_ids)
    if not rows: return []
    bm = nlp.BM25([r["text"] for r in rows]).score(query); mx = max(bm) or 1
    qv = None
    if gemini.available() and any(r["emb_method"] == "gemini" for r in rows):
        try: qv = gemini.embed([query], user_id)[0]
        except Exception: qv = None
    out = []
    for r, s in zip(rows, bm):
        sc = s / mx
        if qv is not None and r["emb"] and r["emb_method"] == "gemini": sc = 0.5 * sc + 0.5 * max(0, nlp.cos(qv, json.loads(r["emb"])))
        out.append((sc, s, r))
    out.sort(key=lambda x: -x[0])
    return [dict(id=r["id"], doc_id=r["doc_id"], title=r["title"], page=r["page"], text=r["text"], score=round(sc, 3), lexical=s > 0) for sc, s, r in out[:k] if s > 0 or sc > 0.3]

class Answer(BaseModel): answer: str; used: List[int] = []; verified: bool = True
def chat(user_id, conv_id, message, doc_ids):
    hist = db.q("SELECT role,content FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT 6", (conv_id,))[::-1]
    followup = bool(hist) and (len(nlp.tokens(message)) < 2 or re.match(r"(?i)^\s*(and|but|why|how|what about|explain|more|elaborate|it|this|that|those|they|then|so)\b", message))
    q = (next((h["content"] for h in reversed(hist) if h["role"] == "user"), "") + " " + message) if followup else message
    if gemini.available():
        try: ensure_embeddings(doc_ids, user_id)
        except Exception as e: log_error_safe("embeddings", e)       # embeddings are an upgrade; BM25 retrieval still works without them
    passages = retrieve(doc_ids, q, 6, user_id)
    if not passages:
        return dict(answer="I could not find this in the uploaded documents, so I cannot verify an answer from them.", citations=[], verified=False)
    cites = [dict(n=i + 1, doc_id=p["doc_id"], doc=p["title"], page=p["page"], text=p["text"][:400]) for i, p in enumerate(passages)]
    if not gemini.available():
        return dict(answer="**Relevant passages (no AI key set, so no written answer):**\n\n" + "\n\n".join(f"[S{c['n']}] ({c['doc']}, p.{c['page']}) {c['text']}" for c in cites[:3]), citations=cites[:3], verified=True)
    sys = ("You are StudyMate AI, a tutor. Answer ONLY from the numbered SOURCES. Cite like [S2] after each claim. If the sources do not contain the answer, set verified=false and say plainly that it cannot be verified from the uploaded documents; you may then add general knowledge, clearly marked 'Not from your documents:'. "
           'Return JSON {"answer": markdown with [S#] citations, "used":[source numbers], "verified": bool}.')
    src = "\n\n".join(f"[S{c['n']}] ({c['doc']}, p.{c['page']}) {p['text']}" for c, p in zip(cites, passages))
    h = "\n".join(f"{x['role']}: {x['content'][:500]}" for x in hist)
    a = gemini.generate_model(sys, f"CONVERSATION SO FAR:\n{h}\n\nQUESTION: {message}\n\nSOURCES:\n{src}", Answer, user_id=user_id, kind="chat")
    used = [n for n in a.used if 1 <= n <= len(cites)] or [int(x) for x in re.findall(r"\[S(\d+)\]", a.answer) if 1 <= int(x) <= len(cites)]
    return dict(answer=a.answer, citations=[c for c in cites if c["n"] in set(used)], verified=bool(a.verified and used))

# ============================================================ flashcards (SM-2)
def sm2(card, known):
    ease, interval, reps, lapses = card["ease"], card["interval"], card["reps"], card["lapses"]
    if known:
        reps += 1; interval = 1 if reps == 1 else 3 if reps == 2 else max(1, round(interval * ease)); ease = min(3.0, ease + 0.05)
    else:
        reps = 0; lapses += 1; interval = 0; ease = max(1.3, ease - 0.2)   # due again today
    due = (dt.date.today() + dt.timedelta(days=interval)).isoformat()
    return dict(ease=round(ease, 2), interval=interval, reps=reps, lapses=lapses, due=due)

# ============================================================ planner
def build_plan(user_id, course_id, exam_date, hours_per_day, doc_ids, topic_id=None, mode="exam_focus"):
    """Deterministic, explainable schedule. Priority comes from exam analysis, weak topics from evaluations/gaps, due flashcards and chosen documents."""
    from . import exam, evalx
    days = max(1, (dt.date.fromisoformat(exam_date) - dt.date.today()).days)
    items = []   # (weight, title, doc_id, topic_id, reason)
    prio = {}
    if course_id and mode != "balanced":
        try: prio = {r["topic_id"]: r for r in exam.priority(course_id)["rows"]}
        except Exception: pass
    perf = {p["topic_id"]: p for p in evalx.topic_performance(user_id)}
    gap_rows = db.q("SELECT topic_id,SUM(times) AS t FROM gaps WHERE user_id=? AND resolved=0 GROUP BY topic_id", (user_id,)); gaps = {g["topic_id"]: g["t"] for g in gap_rows}
    if course_id:
        topic_sql = "SELECT id,name FROM topics WHERE course_id=? AND kind<>'chapter'"
        topic_args = [course_id]
        if topic_id is not None: topic_sql += " AND id=?"; topic_args.append(topic_id)
        for t in db.q(topic_sql, topic_args):
            w, why = 1.0, ["syllabus topic"]
            if t["id"] in prio:
                w += prio[t["id"]]["score"] / 25; why.append(f"{prio[t['id']]['level']} priority in past papers")
            if mode != "balanced" and t["id"] in perf and perf[t["id"]]["avg_pct"] < 60:
                w += (60 - perf[t["id"]]["avg_pct"]) / 15; why.append(f"your answers on it average {perf[t['id']]['avg_pct']}%")
            if mode != "balanced" and gaps.get(t["id"]):
                w += min(2, gaps[t["id"]] * 0.5); why.append("repeated missing points")
            items.append((w, f"Study: {t['name']}", None, t["id"], "; ".join(why)))
    for d in doc_ids:
        for u in db.q("SELECT u.title,u.id,u.doc_id,u.page_start FROM units u JOIN documents x ON x.id=u.doc_id WHERE u.doc_id=? AND x.user_id=? ORDER BY idx", (d, user_id)):
            items.append((1.0, f"Read notes: {u['title'][:70]} (p.{u['page_start']})", u["doc_id"], None, "from your selected document"))
    if not items: raise ValueError("Nothing to plan: pick a course with topics or at least one document.")
    items.sort(key=lambda x: -x[0]); budget = int(hours_per_day * 60)
    revision_days = max(1, days // (3 if mode == "revision_sprint" else 6)) if days > 3 else 0
    study_days = max(1, days - revision_days); tasks = []
    total_w = sum(i[0] for i in items); pool = study_days * budget
    day = 0; used = 0
    for w, title, doc, topic, why in items:
        mins = max(20, int(pool * w / total_w)); mins = (mins // 5) * 5
        while mins > 0:
            if used >= budget: day += 1; used = 0
            if day >= study_days: day = study_days - 1; used = 0
            chunk = min(mins, budget - used) or budget
            tasks.append(dict(day=(dt.date.today() + dt.timedelta(days=day)).isoformat(), title=title, doc_id=doc, topic_id=topic, minutes=chunk, kind="study", reason=why)); used += chunk; mins -= chunk
    for r in range(revision_days):
        d = (dt.date.today() + dt.timedelta(days=study_days + r)).isoformat()
        weak = [i for i in items[:max(3, len(items) // 3)]]
        for w, title, doc, topic, why in weak[:4]:
            tasks.append(dict(day=d, title="Revise: " + title.split(": ", 1)[-1], doc_id=doc, topic_id=topic, minutes=max(15, budget // 4), kind="revision", reason="revision of highest-weight items"))
        due_cards = db.q("SELECT COUNT(*) AS c FROM flashcards WHERE user_id=? AND due<=?" + (" AND topic_id=?" if topic_id is not None else ""), (user_id, today(), topic_id) if topic_id is not None else (user_id, today()), one=True)["c"]
        if due_cards: tasks.append(dict(day=d, title="Review due flashcards", doc_id=None, topic_id=topic_id, minutes=20, kind="revision", reason="spaced repetition"))
    return tasks

# ============================================================ analytics
def analytics(user_id):
    d30 = (dt.date.today() - dt.timedelta(days=29)).isoformat()
    sess = db.q("SELECT created,minutes FROM study_sessions WHERE user_id=?", (user_id,))
    by_day = collections.Counter()
    for s in sess: by_day[str(s["created"])[:10]] += s["minutes"] or 0
    active30 = sum(1 for d, m in by_day.items() if d >= d30 and m > 0)
    plan = db.q("SELECT kind,done FROM plan_tasks WHERE user_id=?", (user_id,))
    rev = [p for p in plan if p["kind"] == "revision"]
    quiz = db.q("SELECT correct FROM quiz_attempts WHERE user_id=?", (user_id,))
    cards = db.q("SELECT interval,reps FROM flashcards WHERE user_id=?", (user_id,))
    rv = db.q("SELECT known FROM reviews WHERE user_id=?", (user_id,))
    from . import evalx
    return dict(
        study_hours=round(sum(s["minutes"] or 0 for s in sess) / 60, 1), study_hours_30d=round(sum(m for d, m in by_day.items() if d >= d30) / 60, 1),
        daily_minutes={d: round(m) for d, m in sorted(by_day.items())[-30:]}, consistency_days_30=active30,
        completed_tasks=sum(1 for p in plan if p["done"]), total_tasks=len(plan),
        revision_done=sum(1 for p in rev if p["done"]), revision_total=len(rev),
        quiz_attempts=len(quiz), quiz_correct=sum(1 for q in quiz if q["correct"]),
        flashcards=dict(total=len(cards), new=sum(1 for c in cards if c["reps"] == 0), learning=sum(1 for c in cards if 0 < c["reps"] and c["interval"] < 21), mature=sum(1 for c in cards if c["interval"] >= 21),
                        reviews=len(rv), known_pct=round(100 * sum(1 for r in rv if r["known"]) / len(rv), 1) if rv else None,
                        due=db.q("SELECT COUNT(*) AS c FROM flashcards WHERE user_id=? AND due<=?", (user_id, today()), one=True)["c"]),
        topic_performance=evalx.topic_performance(user_id),
        weak_topics=[p for p in evalx.topic_performance(user_id) if p["avg_pct"] < 60][:8])

# ============================================================ multi-document
def compare_docs(user_id, doc_ids):
    docs = {d["id"]: d for d in db.q(f"SELECT id,title FROM documents WHERE user_id=? AND deleted=0 AND id IN ({','.join('?'*len(doc_ids))})", [user_id] + doc_ids)}
    if len(docs) < 2: raise ValueError("Choose at least two of your documents.")
    units = {d: db.q("SELECT id,title,page_start,text FROM units WHERE doc_id=? ORDER BY idx", (d,)) for d in docs}
    terms = {}
    for d, us in units.items():
        c = collections.Counter(t for u in us for t in nlp.stems(u["text"]) if len(t) > 3); terms[d] = c
    shared = set.intersection(*[set(t for t, n in c.most_common(80)) for c in terms.values()])
    uniq = {d: [t for t, n in c.most_common(60) if all(t not in terms[o] for o in docs if o != d)][:12] for d, c in terms.items()}
    sim = []; ids = list(docs)
    emb = {d: [(u, nlp.hash_embed(u["title"] + " " + u["text"][:2500])) for u in units[d]] for d in ids}
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            for ua, va in emb[ids[i]]:
                for ub, vb in emb[ids[j]]:
                    s = nlp.cos(va, vb)
                    if s >= 0.35: sim.append(dict(a=dict(doc_id=ids[i], doc=docs[ids[i]]["title"], unit=ua["title"], page=ua["page_start"]), b=dict(doc_id=ids[j], doc=docs[ids[j]]["title"], unit=ub["title"], page=ub["page_start"]), score=round(s, 2)))
    sim.sort(key=lambda x: -x["score"])
    res = dict(documents=[dict(id=i, title=docs[i]["title"]) for i in ids], shared_terms=sorted(shared)[:25], unique_terms={docs[d]["title"]: v for d, v in uniq.items()}, similar_sections=sim[:15], method="lexical (offline)", ai=None)
    if gemini.available():
        ctx = "\n\n".join(f"### DOC {d} — {docs[d]['title']}\n" + "\n".join(f"[D{d} p.{u['page_start']}] {u['title']}: {' '.join(nlp.sentences(u['text'])[:3])[:500]}" for u in units[d][:25]) for d in ids)
        class CA(BaseModel): similarities: List[str] = []; differences: List[str] = []; contradictions: List[dict] = []; consolidated_topics: List[dict] = []
        sys = ('Compare these documents using ONLY the text given. Return JSON {"similarities":[str],"differences":[str],"contradictions":[{"claim_a":str,"source_a":"D1 p.3","claim_b":str,"source_b":"D2 p.7","explanation":str}],"consolidated_topics":[{"topic":str,"sources":["D1 p.3","D2 p.7"],"summary":str}]}. '
               "Only report a contradiction when two sources clearly disagree; otherwise return an empty list. Cite sources as D<id> p.<page>.")
        try: res["ai"] = gemini.generate_model(sys, ctx, CA, user_id=user_id, kind="multidoc").model_dump(); res["method"] = "gemini"
        except Exception as e: res["ai_error"] = str(e)[:200]
    return res
