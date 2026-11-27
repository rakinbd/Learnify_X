"""Document AI (notes, questions, flashcards, mind maps) on Gemini, with honest offline fallbacks."""
import re, random
from pydantic import BaseModel, Field
from typing import List, Optional
from . import gemini, nlp

def available(): return gemini.available()

GROUND = (
    "You are StudyMate AI, an academic study assistant for university students.\n"
    "STRICT RULES:\n"
    "1. Every factual statement must come from the SOURCE TEXT. Never invent facts or present invented content as source content.\n"
    "2. The source has page markers like [[p.5]]. Cite pages as (p.5) after the relevant points.\n"
    "3. Keep technical definitions close to the source wording.\n"
    "4. Anything you add that is NOT in the source (extra explanation, analogy, example) must be inside a blockquote that starts with: > **AI explanation (not in source):**\n"
    "5. Use Markdown. Use LaTeX with $...$ or $$...$$ for formulas. Use Markdown tables for comparisons.\n"
    "6. Keep the heading hierarchy of the source."
)
NOTES_SYSTEM = (
    "You are StudyMate AI, an experienced university professor and educational content architect.\n"
    "Your job is to transform the provided SOURCE TEXT into complete, concise, student-friendly academic study notes.\n\n"
    "STRICT RULES:\n"
    "1. COMPLETE TOPIC COVERAGE: Cover every important topic, subtopic, definition, classification, explanation, formula, comparison, and example from the SOURCE TEXT. Follow the document's logical order. Never skip topics or invent facts absent from the source.\n"
    "2. SIMPLE & BRIEF EXPLANATIONS: Rewrite and explain concepts in clear, simple, student-friendly language without losing technical accuracy. Keep explanations concise—avoid long, dense walls of text.\n"
    "3. ACADEMIC STRUCTURE (adapt naturally to the content):\n"
    "   - Use `#` / `##` / `###` headings cleanly (no repeated headings, no duplicate explanations).\n"
    "   - Use **Definition:**, **Explanation:**, **Examples:**, **Exam Tip:** where appropriate.\n"
    "   - Use numbered lists for classifications, types, and step-by-step processes.\n"
    "   - Use bullet points for features, advantages, disadvantages, and key points.\n"
    "   - Use Markdown tables for comparisons between two or more concepts.\n"
    "   - Use LaTeX (`$...$` inline, `$$...$$` display) for mathematical formulas and explain each variable clearly.\n"
    "4. SOURCE CITATIONS: The source text contains page markers like `[[p.3]]`. Attach accurate page references to relevant sections or claims in the exact format `[Source: Page 3]` or `[Source: Pages 3-5]`. Never output raw `[[p.3]]` markers.\n"
    "5. NO EXTRACTION ARTIFACTS: Never write 'Points from the source', 'Definitions found', 'Offline mode', or dump raw unedited PDF lines."
)
MODES = {
    "quick": "MODE — CONCISE REVISION NOTES: Summarize the core concepts, must-know definitions, and key formulas concisely for fast revision.",
    "short": "MODE — SHORT REVISION NOTES: Brief, clear explanations of every topic with bold key terms and examples, about 25% of source length.",
    "medium": "MODE — BALANCED STUDY NOTES: Well-structured academic notes covering all topics with Definition, Explanation, subtopics, examples, comparison tables, and formulas.",
    "detailed": "MODE — DETAILED STUDY NOTES: Comprehensive university-level notes covering every concept, subtopic, classification, formula (with variable explanations & worked examples), comparison table, and source example.",
    "chapter": "MODE — TOPIC-WISE / CHAPTER NOTES: Organize cleanly by topic and subtopic with a brief overview, structured explanations, examples, and a short Key Takeaways summary.",
    "exam": "MODE — EXAM-FOCUSED NOTES: Highlight high-yield definitions, formulas, comparison tables, common exam traps, **Exam Tip:** callouts, and likely exam questions with concise model answers.",
}
LANG = {
    "english": "LANGUAGE — SIMPLE ENGLISH: Write in clear, easy-to-understand English while preserving all important technical terminology.",
    "bangla": "LANGUAGE — BANGLA: Write clear explanations in Bangla (বাংলা) while keeping necessary English technical terms in brackets on first use, e.g., নেটওয়ার্ক ইফেক্ট (Network Effect). Keep Markdown headings and `[Source: Page X]` labels clean.",
    "bilingual": "LANGUAGE — BILINGUAL: Keep English technical terms and headings, and provide clear Bangla (বাংলা) explanations (or English term/definition followed immediately by its Bangla explanation) consistently throughout.",
}
QTYPES = ["mcq", "short", "broad", "long", "truefalse", "fillblank", "analytical", "scenario", "numerical"]

def _chunk_text(text, max_chars=18000):
    """Split large unit text into manageable chunks at paragraph/page boundaries without losing page markers."""
    if len(text) <= max_chars:
        return [text]
    chunks, cur, cur_page = [], [], None
    cur_len = 0
    for para in text.split("\n\n"):
        pages = re.findall(r"\[\[p\.(\d+)\]\]", para)
        if pages:
            cur_page = pages[-1]
        if cur and cur_len + len(para) > max_chars:
            chunks.append("\n\n".join(cur))
            cur = [f"[[p.{cur_page}]]"] if cur_page else []
            cur_len = len(cur[0]) if cur else 0
        cur.append(para)
        cur_len += len(para) + 2
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks

def _qc_notes(md, page_start=None, page_end=None):
    """Quality-control pass: remove raw extraction artifacts, deduplicate headings, and ensure source citations."""
    if not md or not md.strip():
        raise RuntimeError("Gemini returned empty notes.")
    md = re.sub(r"\[\[p\.(\d+)\]\]", r"[Source: Page \1]", md)
    for bad in (r"(?im)^\s*\*\*Points from the source\*\*.*$", r"(?im)^\s*>\s*\*\*Offline mode:.*$"):
        md = re.sub(bad, "", md)
    # Collapse duplicate consecutive identical headings
    lines, cleaned, prev_h = md.splitlines(), [], None
    for ln in lines:
        s = ln.strip()
        if s.startswith("#") and s == prev_h:
            continue
        if s.startswith("#"):
            prev_h = s
        elif s:
            prev_h = None
        cleaned.append(ln)
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned)).strip()
    if "[Source:" not in out and page_start:
        cite = f"[Source: Page {page_start}]" if not page_end or page_end == page_start else f"[Source: Pages {page_start}-{page_end}]"
        out += f"\n\n{cite}"
    return out

def notes_for_unit(title, text, mode, language, simple, user_id=None, page_start=None, page_end=None):
    if not available():
        raise gemini.AIUnavailable("GEMINI_API_KEY is not configured on the server. Set GEMINI_API_KEY to generate AI Smart Notes.")
    sys = NOTES_SYSTEM + "\n\n" + MODES[mode] + "\n" + LANG[language]
    if simple:
        sys += "\nSIMPLE LANGUAGE BOOST: Use extra-simple words and short, crystal-clear sentences suitable for a first-year student."
    chunks = _chunk_text(text, max_chars=18000)
    parts, covered_headings = [], []
    for idx, chunk in enumerate(chunks, 1):
        continuity = ""
        if covered_headings:
            continuity = (
                f"\n\nCONTINUITY NOTE (Chunk {idx}/{len(chunks)}): The following headings were already covered in earlier chunks — "
                f"do NOT repeat them or duplicate their explanations; continue seamlessly with new topics:\n- "
                + "\n- ".join(covered_headings[-15:])
            )
        prompt = f"SECTION TITLE: {title}{continuity}\n\nSOURCE TEXT:\n{chunk}"
        res = gemini.generate(sys, prompt, user_id=user_id, kind="notes", max_tokens=6000)
        covered_headings += [h.strip() for h in res.splitlines() if re.match(r"^#{1,3}\s+\S", h.strip())]
        parts.append(res.strip())
    combined = "\n\n".join(parts)
    if not page_start:
        pages = [int(p) for p in re.findall(r"\[\[p\.(\d+)\]\]", text)]
        if pages:
            page_start, page_end = min(pages), max(pages)
    return _qc_notes(combined, page_start, page_end)

DEF_RE = re.compile(r"([A-Z][A-Za-z0-9\- ]{2,50}?)\s+(?:is defined as|is called|refers to|is a|is an|are|is the)\s+(.{20,220}?[.;])")
def definitions(text):
    clean = re.sub(r"\[\[p\.\d+\]\]", " ", text)
    return [(m.group(1).strip(), m.group(2).strip()) for m in DEF_RE.finditer(clean)]
def formulas(text):
    return [l.strip() for l in text.splitlines() if re.search(r"[A-Za-z]\s*=\s*\S", l) and len(l) < 100]

def _format_blocks(text):
    """Convert raw PDF unit text into clean Markdown paragraphs, headings, and structured lists."""
    clean = re.sub(r"\[\[p\.\d+\]\]", "", text)
    blocks, buf = [], []

    def flush_buf():
        if not buf: return
        para = re.sub(r"\s+", " ", " ".join(buf)).strip()
        buf.clear()
        if not para: return
        # Split overly long prose blocks into readable 3-sentence paragraphs
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
        if len(sents) > 4:
            for i in range(0, len(sents), 3):
                chunk = " ".join(sents[i:i+3]).strip()
                if chunk: blocks.append(("p", chunk))
        else:
            blocks.append(("p", para))

    for raw in clean.splitlines():
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if not line:
            flush_buf()
            continue
        if line.startswith("### ") or line.startswith("#### "):
            flush_buf()
            blocks.append(("h", "### " + line.lstrip("# ").strip()))
            continue
        m_num = re.match(r"^(\d+[.)])\s+(.+)$", line)
        m_bul = re.match(r"^(?:[•▪◦●\-*]|\bo\b)\s+(.+)$", line)
        if m_num:
            flush_buf()
            body = m_num.group(2).strip()
            m_lbl = re.match(r"^([^:]{2,45}):\s*(.+)$", body)
            if m_lbl:
                body = f"**{m_lbl.group(1).strip()}:** {m_lbl.group(2).strip()}"
            blocks.append(("li", f"{m_num.group(1)} {body}"))
            continue
        if m_bul:
            flush_buf()
            body = m_bul.group(1).strip()
            m_lbl = re.match(r"^([^:]{2,45}):\s*(.+)$", body)
            if m_lbl:
                body = f"**{m_lbl.group(1).strip()}:** {m_lbl.group(2).strip()}"
            blocks.append(("li", f"- {body}"))
            continue
        m_lead = re.match(r"^(Examples?|Note|Key Points?|It includes|Scope|Types|Characteristics|Advantages|Disadvantages)\s*:\s*(.*)$", line, re.I)
        if m_lead:
            flush_buf()
            lbl, rest = m_lead.group(1).strip(), m_lead.group(2).strip()
            blocks.append(("p", f"**{lbl}:** {rest}" if rest else f"**{lbl}:**"))
            continue
        buf.append(line)
    flush_buf()
    return blocks

def offline_notes(title, text, mode):
    blocks = _format_blocks(text)
    if not blocks:
        return ""
    if mode == "quick":
        paras = [b for k, b in blocks if k == "p"][:2]
        if not paras: paras = [b for _, b in blocks[:3]]
        return "\n\n".join(paras)

    ratio = {"short": 0.35, "medium": 0.65, "detailed": 1.0, "chapter": 1.0, "exam": 0.85}.get(mode, 0.7)
    limit = max(3, int(len(blocks) * ratio)) if ratio < 1.0 else len(blocks)
    picked = blocks[:limit]

    out = []
    for i, (kind, content) in enumerate(picked):
        if kind == "li" and i > 0 and picked[i - 1][0] == "li":
            out.append(content)
        else:
            if out: out.append("")
            out.append(content)

    defs = definitions(text)[:5]
    forms = formulas(text)[:5]
    if defs and mode in ("detailed", "chapter", "exam"):
        out += ["", "### Key Definitions"] + [f"- **{a}:** {b}" for a, b in defs]
    if forms and mode in ("medium", "detailed", "chapter", "exam"):
        out += ["", "### Important Formulas"] + [f"- `{f}`" for f in forms]
    return "\n".join(out).strip()

# ---------------- questions ----------------
class GenQ(BaseModel):
    type: str; question: str; options: List[str] = []; answer: str = ""; explanation: str = ""
    difficulty: str = "medium"; page: Optional[int] = None; topic: str = ""
class GenQs(BaseModel): questions: List[GenQ]

def gen_questions(context, qtypes, count, difficulty, with_answers, with_expl, user_id=None):
    sys = (GROUND + "\nYou create university examination questions strictly from the SOURCE TEXT.\n"
           'Return JSON: {"questions":[{"type": one of ' + str(qtypes) + ', "question":str, "options":[4 strings, only for mcq], "answer":str, "explanation":str, "difficulty":"easy|medium|hard", "page":int|null, "topic":str}]}. '
           "truefalse answer is 'True' or 'False'. fillblank has ___ in the question. mcq answer is the full text of the correct option. "
           "numerical questions must be solvable from data/formulas in the source; show working in explanation. No duplicates, nothing outside the source.")
    r = gemini.generate_model(sys, f"Create exactly {count} questions. Difficulty: {difficulty}. Types: {', '.join(qtypes)}.\n\nSOURCE TEXT:\n{context[:60000]}", GenQs, user_id=user_id, kind="questions", max_tokens=8192)
    out = []
    for it in r.questions[:count]:
        if it.type not in QTYPES: continue
        out.append(dict(qtype=it.type, question=it.question, options=it.options, answer=it.answer if with_answers else "",
                        explanation=it.explanation if with_expl else "", difficulty=it.difficulty, page=it.page, topic=it.topic))
    return out

def offline_questions(units, qtypes, count, difficulty, with_answers, with_expl):
    random.seed(7); pool = []
    for u in units:
        pages = re.findall(r"\[\[p\.(\d+)\]\]", u["text"])
        for s in nlp.sentences(u["text"]): pool.append((u["title"], s, int(pages[0]) if pages else u["page_start"]))
    random.shuffle(pool)
    want = [t for t in qtypes if t in ("fillblank", "truefalse", "short")] or ["fillblank"]
    out, i, seen = [], 0, set()
    for title, s, pg in pool:
        if len(out) >= count: break
        t = want[i % len(want)]; i += 1
        words = re.findall(r"[A-Za-z][A-Za-z\-]{5,}", s)
        if t == "fillblank" and words:
            w = max(words, key=len); out.append(dict(qtype=t, question=s.replace(w, "_____", 1), options=[], answer=w if with_answers else "", explanation=f"From the source, p.{pg}." if with_expl else "", difficulty=difficulty, page=pg, topic=title))
        elif t == "truefalse":
            out.append(dict(qtype=t, question=s, options=[], answer="True" if with_answers else "", explanation=f"Statement taken from the source, p.{pg}." if with_expl else "", difficulty=difficulty, page=pg, topic=title))
        elif t == "short" and title not in seen:
            seen.add(title); out.append(dict(qtype=t, question=f"Explain briefly: {title}", options=[], answer=s if with_answers else "", explanation="", difficulty=difficulty, page=pg, topic=title))
    return out

# ---------------- flashcards ----------------
class Card(BaseModel): kind: str = "qa"; front: str; back: str; page: Optional[int] = None
class Cards(BaseModel): cards: List[Card]
def gen_flashcards(context, count, user_id=None):
    sys = GROUND + '\nCreate flashcards strictly from the SOURCE TEXT. Return JSON {"cards":[{"kind":"qa|definition|formula","front":str,"back":str,"page":int|null}]}. Formula cards use LaTeX in $...$.'
    return gemini.generate_model(sys, f"Create {count} flashcards.\n\nSOURCE TEXT:\n{context[:50000]}", Cards, user_id=user_id, kind="flashcards").cards[:count]
def offline_flashcards(units, count):
    out = []
    for u in units:
        pages = re.findall(r"\[\[p\.(\d+)\]\]", u["text"]); pg = int(pages[0]) if pages else u["page_start"]
        for a, b in definitions(u["text"]): out.append(Card(kind="definition", front=f"Define: {a}", back=b, page=pg))
        for f in formulas(u["text"]): out.append(Card(kind="formula", front=f"Formula noted in “{u['title'][:50]}”", back=f, page=pg))
    return out[:count]

# ---------------- mind map ----------------
class Node(BaseModel):
    label: str; summary: str = ""; children: List["Node"] = []
Node.model_rebuild()
class MapOut(BaseModel): root: Node; relations: List[dict] = []
def gen_mindmap(title, context, user_id=None):
    sys = GROUND + '\nBuild a concept mind map strictly from the SOURCE TEXT. Return JSON {"root":{"label":str,"summary":str,"children":[...]},"relations":[{"from":label,"to":label,"label":str}]}. Depth<=3, at most 8 children per node, labels under 6 words.'
    return gemini.generate_model(sys, f"DOCUMENT: {title}\n\nSOURCE TEXT:\n{context[:50000]}", MapOut, user_id=user_id, kind="mindmap")
