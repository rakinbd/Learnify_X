"""Offline text tools: tokenising, BM25, hashing embeddings, similarity. Deterministic, no network."""
import math, re, hashlib, collections
STOP = set("a an the of to in on for and or is are was were be been by with as at from that this it its into than then which what when where how why do does did not no can could should would may might will shall your you we they he she i if else also such these those their there here using use used given find write explain describe define state discuss briefly short note what".split())
TOKEN = re.compile(r"[A-Za-zঀ-৿][A-Za-zঀ-৿0-9\-]+|\d+(?:\.\d+)?")

def tokens(text, keep_numbers=False):
    out = []
    for t in TOKEN.findall(text.lower()):
        if t in STOP: continue
        if t[0].isdigit() and not keep_numbers: continue
        out.append(t)
    return out

def stem(t):
    for s in ("ations", "ation", "ings", "ing", "ies", "es", "ed", "s"):
        if len(t) > len(s) + 3 and t.endswith(s): return t[:-len(s)]
    return t
def stems(text): return [stem(t) for t in tokens(text)]

def hash_embed(text, dim=768):
    v = [0.0] * dim
    toks = stems(text)
    grams = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
    for g, c in collections.Counter(grams).items():
        h = int(hashlib.md5(g.encode()).hexdigest(), 16)
        v[h % dim] += (1 + math.log(c)) * (1 if (h >> 100) & 1 else -1) * (1.3 if "_" in g else 1.0)
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]

def cos(a, b):
    if not a or not b or len(a) != len(b): return 0.0
    return sum(x * y for x, y in zip(a, b)) / ((math.sqrt(sum(x * x for x in a)) or 1) * (math.sqrt(sum(y * y for y in b)) or 1))

def jaccard(a, b):
    a, b = set(stems(a)), set(stems(b))
    return len(a & b) / len(a | b) if a | b else 0.0

def numeric_template(text):
    """Replace numbers with # so 'find the area of a 5 cm circle' ~ 'find the area of a 9 cm circle'."""
    return re.sub(r"\d+(?:\.\d+)?", "#", text.lower())

class BM25:
    def __init__(self, docs, k1=1.4, b=0.75):
        self.docs = [stems(d) for d in docs]; self.k1, self.b = k1, b
        self.avg = (sum(len(d) for d in self.docs) / len(self.docs)) if docs else 1
        df = collections.Counter(t for d in self.docs for t in set(d)); n = len(self.docs)
        self.idf = {t: math.log(1 + (n - c + .5) / (c + .5)) for t, c in df.items()}
        self.tf = [collections.Counter(d) for d in self.docs]
    def score(self, query):
        qs = stems(query); out = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in qs:
                f = self.tf[i].get(t, 0)
                if f: s += self.idf.get(t, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / (self.avg or 1)))
            out.append(s)
        return out

def sentences(text):
    text = re.sub(r"\[\[p\.\d+\]\]", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)) if len(s.strip()) > 30]
