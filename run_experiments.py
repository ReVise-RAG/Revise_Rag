import argparse
import json
import random
import time

import pandas as pd

from baseline import baseline_answer
from grading import auto_label, exact_label, judge_label
from llm import JUDGE_MODEL, MODEL, PROVIDER, usage
from retrieval import use_synthetic
from revise_loop import revise_rag_answer

# two separate systems: each config answers the question on its own, with its own retrieval and model calls
CONFIGS = {
    "baseline":           lambda q: baseline_answer(q),
    "revise_sim_only":    lambda q: revise_rag_answer(q, mode="sim_only"),
    "revise_contra_only": lambda q: revise_rag_answer(q, mode="contra_only"),
    "revise_full":        lambda q: revise_rag_answer(q, mode="full"),
}

REQUIRED = ["q_id", "question", "reference_answer", "key_facts", "match_type", "source_url",
            "evidence_passage", "subset", "correct_doc_id", "correct_category", "conflict_type",
            "needs_revision", "synthetic", "split"]

EMPTY_OUT = {"answer": "", "initial_answer": "", "abstained": False, "revisions": 0, "fallbacks": 0,
             "initial_category": "", "final_category": "", "retrieval_calls": 0,
             "generation_calls": 0, "doc_ids": []}


def load_questions(path="questions.jsonl"):
    questions = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    problems = []
    for q in questions:
        qid = q.get("q_id", "?")
        missing = [k for k in REQUIRED if k not in q]
        if missing:
            problems.append(f"{qid}: missing {missing}")
            continue
        if q["subset"] not in ("ordinary", "conflict", "insufficient"):
            problems.append(f"{qid}: unknown subset {q['subset']!r}")
        if q["match_type"] not in ("key_fact", "paraphrase", "abstain"):
            problems.append(f"{qid}: unknown match_type {q['match_type']!r}")
        if (q["subset"] == "insufficient") != (q["match_type"] == "abstain"):
            problems.append(f"{qid}: insufficient questions, and only those, use match_type 'abstain'")
        if q["match_type"] != "abstain" and not (q["key_facts"] and q["evidence_passage"] and q["source_url"]):
            problems.append(f"{qid}: answerable questions need key_facts, evidence_passage and source_url")
        if q["subset"] == "conflict" and not q["conflict_type"]:
            problems.append(f"{qid}: conflict questions need a conflict_type")
        if not isinstance(q["synthetic"], bool) or not isinstance(q["needs_revision"], bool):
            problems.append(f"{qid}: synthetic and needs_revision must be true or false")
        if q["split"] not in ("dev", "test"):
            problems.append(f"{qid}: split must be 'dev' (tuning only) or 'test'")
        if q["synthetic"] and not q.get("conflicting_doc_ids"):
            problems.append(f"{qid}: synthetic cases must list their constructed documents in conflicting_doc_ids")
    if problems:
        raise SystemExit("questions.jsonl failed validation:\n  " + "\n  ".join(problems))
    return questions


def main(limit, configs, out_path, use_judge, split, ids):
    questions = load_questions()
    if ids:
        unknown = set(ids) - {q["q_id"] for q in questions}
        if unknown:
            raise SystemExit(f"Unknown question ids: {sorted(unknown)}")
        questions = [q for q in questions if q["q_id"] in ids]
    elif split != "all":
        questions = [q for q in questions if q["split"] == split]   # dev questions are for tune.py only
    if limit:
        random.Random(0).shuffle(questions)
        questions = questions[:limit]
    print(f"model={MODEL} provider={PROVIDER or 'auto'} judge={JUDGE_MODEL if use_judge else 'off'} "
          f"questions={len(questions)} ({'chosen ids' if ids else split + ' split'})", flush=True)

    rows = []
    for i, q in enumerate(questions, 1):
        # a synthetic case sees only its own constructed documents; every other question sees none
        use_synthetic(q["conflicting_doc_ids"] if q["synthetic"] else ())
        for name in configs:
            tokens_before, calls_before, waits_before = usage["tokens"], usage["calls"], usage["wait_s"]
            start = time.time()
            try:
                out = CONFIGS[name](q["question"])
                err = ""
            except Exception as e:
                out, err = dict(EMPTY_OUT), str(e)
            # measured before judging, so the judge's cost is not charged to the system;
            # time spent waiting out provider rate limits is the provider's delay, not the system's
            latency = round(time.time() - start - (usage["wait_s"] - waits_before), 2)
            tokens = usage["tokens"] - tokens_before
            # counted at the API, so verifier retries are included and empty categories (no call) are not
            generation_calls = usage["calls"] - calls_before

            judge, judge_why = None, ""
            if use_judge and q["match_type"] != "abstain" and not err:
                try:
                    judge, judge_why = judge_label(q, out["answer"])
                except Exception as e:
                    judge_why = f"judge failed: {e}"

            rows.append({
                "q_id": q["q_id"],
                "config": name,
                "model": MODEL,
                "provider": PROVIDER or "auto",
                "initial_answer": out["initial_answer"],
                "final_answer": out["answer"],
                "abstained": int(out["abstained"]),
                "exact_match": exact_label(q, out),
                "auto_correct": auto_label(q, out),
                "judge_correct": judge,
                "judge_rationale": judge_why,
                "judge_model": JUDGE_MODEL if use_judge else "",
                "revisions": out["revisions"],
                "fallbacks": out["fallbacks"],
                "initial_category": out["initial_category"],
                "final_category": out["final_category"],
                "retrieval_calls": out["retrieval_calls"],
                "generation_calls": generation_calls,
                "tokens": tokens,
                "doc_ids": ";".join(out["doc_ids"]),
                "latency_s": latency,
                "error": err,
            })
            pd.DataFrame(rows).to_csv(out_path, index=False)   # saved after every row, so a crash loses nothing
            r = rows[-1]
            print(f"  [{i}/{len(questions)}] {name}: {latency}s auto={r['auto_correct']} judge={judge}"
                  f"{' ERROR: ' + err if err else ''}", flush=True)
        print(f"{i}/{len(questions)} questions done", flush=True)
    print(f"Wrote {len(rows)} rows to {out_path}. Next: python make_tables.py")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=0, help="run a random sample of N questions")
    p.add_argument("--configs", nargs="+", default=list(CONFIGS), choices=list(CONFIGS))
    p.add_argument("--out", default="run_log.csv")
    p.add_argument("--no-judge", action="store_true", help="skip the secondary LLM judge")
    p.add_argument("--split", default="test", choices=["test", "dev", "all"])
    p.add_argument("--ids", nargs="+", help="run only these question ids, e.g. --ids Q10 Q11 (ignores --split)")
    args = p.parse_args()
    main(args.limit, args.configs, args.out, not args.no_judge, args.split, args.ids)
