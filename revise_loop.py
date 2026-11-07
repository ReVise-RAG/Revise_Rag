from config import CATEGORIES, EXPAND_K
from retrieval import retrieve, route
from common import make_answer, is_idk, doc_ids
from verifier import verify


def revise_rag_answer(question, mode="full"):
    """mode: "full" (all rules), "contra_only" (explicit contradiction only), "sim_only" (similarity score only).

    A standalone system: it routes with the same hierarchical rule as the baseline and writes its own first
    answer, then checks that answer against the other categories in hierarchy order; RETAIN or ABSTAIN ends
    the check. If it still has no answer, it retries the routed category with EXPAND_K passages before
    saying "I don't know"."""
    trace = []
    generation_calls = revisions = fallbacks = 0
    flagged = False

    tried = route(question)
    retrieval_calls = len(tried)
    start_idx = cur_idx = len(tried) - 1
    cur = tried[-1]
    initial_answer = candidate = make_answer(question, cur["passages"])
    generation_calls += 1
    trace.append({"step": "propose", "category": CATEGORIES[start_idx], "doc_ids": doc_ids(cur), "answer": candidate})

    for check_idx in [i for i in range(len(CATEGORIES)) if i != start_idx]:
        cat = CATEGORIES[check_idx]
        if check_idx < len(tried):
            nxt = tried[check_idx]   # already retrieved while routing
        else:
            nxt = retrieve(question, cat)
            retrieval_calls += 1

        if is_idk(candidate):
            decision = {"decision": "REVISE", "evidence_ids": doc_ids(nxt), "confidence": "n/a",
                        "rationale": "No supported candidate yet; trying this category."}
        elif mode == "sim_only":
            better = nxt["score"] > cur["score"]
            decision = {"decision": "REVISE" if better else "RETAIN", "evidence_ids": doc_ids(nxt),
                        "confidence": "n/a",
                        "rationale": f"Similarity {nxt['score']:.2f} vs {cur['score']:.2f}; no contradiction check."}
        else:
            decision = verify(question, candidate, nxt["passages"], cat, mode)
            generation_calls += 1
        trace.append({"step": "verify", "against": cat, **decision})
        d = decision["decision"]

        if d == "RETAIN":
            break
        if d == "ABSTAIN":
            flagged = True
            break
        if d == "REVISE":
            new_answer = make_answer(question, nxt["passages"])
            generation_calls += 1
            if not is_idk(new_answer):
                # replacing "I don't know" is a fallback, not a correction of a substantive answer
                step = "fallback" if is_idk(candidate) else "revise"
                if step == "revise":
                    revisions += 1
                else:
                    fallbacks += 1
                candidate, cur, cur_idx = new_answer, nxt, check_idx
                trace.append({"step": step, "category": cat, "doc_ids": doc_ids(nxt), "answer": candidate})
        # CONTINUE, or a REVISE that moved on: look at the next category

    if is_idk(candidate):   # an ABSTAIN always has a substantive candidate, so this is only "no answer found"
        deeper = retrieve(question, CATEGORIES[start_idx], EXPAND_K)
        retrieval_calls += 1
        new_answer = make_answer(question, deeper["passages"])
        generation_calls += 1
        trace.append({"step": "expand", "category": CATEGORIES[start_idx], "doc_ids": doc_ids(deeper),
                      "answer": new_answer})
        if not is_idk(new_answer):
            fallbacks += 1   # it replaces "I don't know", so it is a fallback, not a revision
            candidate, cur, cur_idx = new_answer, deeper, start_idx

    trace.append({"step": "abstain" if flagged else "commit", "category": CATEGORIES[cur_idx]})
    final_answer = candidate
    if flagged:
        final_answer = f"Sources disagree and I cannot tell which is current. Best candidate: {candidate}"
    return {
        "answer": final_answer,
        "initial_answer": initial_answer,
        "abstained": flagged or is_idk(candidate),
        "revisions": revisions,
        "fallbacks": fallbacks,
        "initial_category": CATEGORIES[start_idx],
        "final_category": CATEGORIES[cur_idx],
        "retrieval_calls": retrieval_calls,
        "generation_calls": generation_calls,
        "doc_ids": doc_ids(cur),
        "trace": trace,
        "sources": cur["passages"],
    }
