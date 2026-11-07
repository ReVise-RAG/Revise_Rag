import json
import math
import os
import re
from collections import Counter

try:
    import numpy as np
except ImportError:  # pragma: no cover - optional dependency
    np = None

try:
    import faiss  # type: ignore[reportMissingImports]
except ImportError:  # pragma: no cover - optional dependency
    faiss = None

try:
    from sentence_transformers import CrossEncoder, SentenceTransformer  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    CrossEncoder = SentenceTransformer = None

from config import CATEGORIES, MIN_SCORE, TOP_K

CHUNK_WORDS, OVERLAP = 120, 20  # all-MiniLM-L6-v2 truncates long input, so index chunks, not whole pages
DOC_FILE = "documents.jsonl"                  # scraped pages
SYNTHETIC_FILE = "synthetic_documents.jsonl"  # constructed conflict documents, each marked "synthetic": true
# passage order within a category: embedding and keyword (BM25) rankings are fused by reciprocal rank, then a
# cross-encoder re-scores the top candidates. Chosen on the dev split, where it put the answer passage in the
# top 3 for 98% of questions, up from 78% with embeddings alone.
FUSE_DEPTH, RRF_K, RERANK_POOL = 100, 60, 30
embedder = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2") if SentenceTransformer is not None else None
reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2") if CrossEncoder is not None else None


def _tokenize(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _lexical_score(query, text):
    q_tokens = set(_tokenize(query))
    t_tokens = set(_tokenize(text))
    if not q_tokens or not t_tokens:
        return 0.0
    overlap = q_tokens & t_tokens
    return len(overlap) / max(1, len(q_tokens | t_tokens))


class BM25:
    """Okapi BM25 keyword scores over one category's chunks, so exact policy terms (e.g. "Census Date") count."""

    def __init__(self, texts, k1=1.5, b=0.75):
        self.docs = [Counter(_tokenize(t)) for t in texts]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.lens) / max(1, len(self.lens))
        n = len(self.docs)
        df = Counter(w for d in self.docs for w in d)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query):
        terms = set(_tokenize(query))
        out = []
        for d, n in zip(self.docs, self.lens):
            s = 0.0
            for w in terms & d.keys():
                tf = d[w]
                s += self.idf[w] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * n / self.avg))
            out.append(s)
        return out


def chunk(text):
    words = (text or "").split()
    step = CHUNK_WORDS - OVERLAP
    if step <= 0:
        step = CHUNK_WORDS
    return [" ".join(words[i:i + CHUNK_WORDS]) for i in range(0, len(words), step)]


def _load(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


def _chunks(docs, cat):
    return [{"doc_id": d.get("doc_id"), "url": d.get("url"), "title": d.get("title"), "date": d.get("date", ""),
             "text": c, "synthetic": bool(d.get("synthetic"))}
            for d in docs if d.get("category") == cat for c in chunk(d.get("text", ""))]


def _vectors(chunks):
    if not chunks or faiss is None or np is None or embedder is None:
        return None
    return np.array(embedder.encode([c["text"] for c in chunks], normalize_embeddings=True), dtype="float32")


def _index(vecs, chunks):
    if not chunks:
        return (None, [], None)
    bm25 = BM25([c["text"] for c in chunks])
    if vecs is None:
        return (None, chunks, bm25)
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(vecs)
    return (index, chunks, bm25)


def build_indexes(docs, synthetic_docs):
    """Two index sets sharing the scraped pages' embeddings: without and with the synthetic conflict documents."""
    plain, with_synthetic = {}, {}
    for cat in CATEGORIES:
        real, syn = _chunks(docs, cat), _chunks(synthetic_docs, cat)
        real_vecs, syn_vecs = _vectors(real), _vectors(syn)
        plain[cat] = _index(real_vecs, real)
        if syn_vecs is None:
            both = real_vecs
        else:
            both = syn_vecs if real_vecs is None else np.vstack([real_vecs, syn_vecs])
        with_synthetic[cat] = _index(both, real + syn)
    return plain, with_synthetic


INDEXES, SYNTHETIC_INDEXES = build_indexes(_load(DOC_FILE), _load(SYNTHETIC_FILE))
_visible_synthetic = set()


def use_synthetic(doc_ids=()):
    """A synthetic conflict case sees the scraped pages plus only its own constructed documents; every other
    question sees none, so constructed documents cannot leak into ordinary questions or into each other."""
    global _visible_synthetic
    _visible_synthetic = set(doc_ids)


def _visible(c):
    return not c["synthetic"] or c["doc_id"] in _visible_synthetic


def retrieve(query, category, k=TOP_K):
    """Returns {"passages": [...], "score": cosine similarity of the best passage}.
    "score" is always the best embedding similarity, so the routing threshold keeps its meaning; only the order
    of the passages comes from the fused and re-scored ranking."""
    index, chunks, bm25 = (SYNTHETIC_INDEXES if _visible_synthetic else INDEXES).get(category, (None, [], None))
    if not chunks:
        return {"passages": [], "score": 0.0}

    if index is None or embedder is None:   # no embedding model installed: keyword overlap only
        scored = sorted(((_lexical_score(query, c["text"]), c) for c in chunks if _visible(c)),
                        key=lambda item: item[0], reverse=True)
        return {"passages": [c for _, c in scored[:k]], "score": float(scored[0][0]) if scored else 0.0}

    qvec = np.array(embedder.encode([query], normalize_embeddings=True), dtype="float32")
    sims, idxs = index.search(qvec, len(chunks))
    by_embedding = [(float(s), int(i)) for s, i in zip(sims[0], idxs[0]) if i != -1 and _visible(chunks[i])]
    if not by_embedding:
        return {"passages": [], "score": 0.0}
    keyword = bm25.scores(query)
    by_keyword = sorted((i for i, c in enumerate(chunks) if _visible(c)), key=lambda i: keyword[i], reverse=True)
    fused = Counter()
    for order in ([i for _, i in by_embedding], by_keyword):
        for rank, i in enumerate(order[:FUSE_DEPTH]):
            fused[i] += 1 / (RRF_K + rank)
    pool = [i for i, _ in fused.most_common(max(RERANK_POOL, k))]
    if reranker is not None:
        relevance = reranker.predict([(query, chunks[i]["text"]) for i in pool])
        pool = [pool[j] for j in np.argsort(-relevance, kind="stable")]
    return {"passages": [chunks[i] for i in pool[:k]], "score": by_embedding[0][0]}


def route(question, min_score=MIN_SCORE, k=TOP_K):
    """Hierarchical routing used by both systems: go category by category and stop at the first whose best
    passage clears min_score (otherwise the last). Returns every retrieval made, in category order."""
    tried = []
    for cat in CATEGORIES:
        tried.append(retrieve(question, cat, k))
        if tried[-1]["score"] >= min_score:   # fixed fallback rule, identical in every run
            break
    return tried
