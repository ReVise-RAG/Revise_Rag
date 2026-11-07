from config import CATEGORIES, MIN_SCORE, TOP_K
from retrieval import route
from common import make_answer, is_idk, doc_ids


def baseline_answer(question, min_score=MIN_SCORE, k=TOP_K):
    """Standard hierarchical RAG: take the first category with relevant evidence, answer, commit.
    min_score and k are overridden only by tune.py; experiments use the config.py values."""
    tried = route(question, min_score, k)
    r, cat, retrieval_calls = tried[-1], CATEGORIES[len(tried) - 1], len(tried)
    answer = make_answer(question, r["passages"])
    return {
        "answer": answer,
        "initial_answer": answer,
        "abstained": is_idk(answer),
        "revisions": 0,
        "fallbacks": 0,
        "initial_category": cat,
        "final_category": cat,
        "retrieval_calls": retrieval_calls,
        "generation_calls": 1,
        "doc_ids": doc_ids(r),
        "trace": [
            {"step": "propose", "category": cat, "doc_ids": doc_ids(r), "answer": answer},
            {"step": "commit", "category": cat},
        ],
        "sources": r["passages"],
    }
