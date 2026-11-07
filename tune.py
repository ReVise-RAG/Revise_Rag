"""Tune MIN_SCORE and TOP_K on the dev split only, so test questions never influence them.

MIN_SCORE is picked offline (no API calls): the threshold at which the baseline most often stops at the
category that actually holds the answer. TOP_K is then picked by the baseline's dev accuracy at that
threshold (one generation call per dev question per value). Both are tuned for the baseline, not for
ReVise, so the method under test gets no tuning advantage.

Run: python -u tune.py   then copy the printed values into config.py.
"""
import numpy as np
import pandas as pd

from baseline import baseline_answer
from config import CATEGORIES
from grading import auto_label
from retrieval import retrieve
from run_experiments import load_questions

MIN_SCORE_GRID = [round(float(t), 2) for t in np.arange(0.40, 0.91, 0.01)]
TOP_K_GRID = [2, 3, 5, 10, 20]


def tune_min_score(dev):
    best = [{c: retrieve(q["question"], c, 1)["score"] for c in CATEGORIES} for q in dev]
    hits = {}
    for t in MIN_SCORE_GRID:
        # same rule as baseline.py: the first category whose best passage clears t, otherwise the last one
        stops = [next((c for c in CATEGORIES if s[c] >= t), CATEGORIES[-1]) for s in best]
        hits[t] = sum(stop == q["correct_category"] for stop, q in zip(stops, dev))
    # ties go to the lowest threshold, which keeps the earlier categories in use
    return min(t for t in MIN_SCORE_GRID if hits[t] == max(hits.values())), hits


def tune_top_k(dev, min_score):
    correct = {}
    for k in TOP_K_GRID:
        correct[k] = sum(auto_label(q, baseline_answer(q["question"], min_score, k)) for q in dev)
        print(f"  TOP_K={k:>2}: {correct[k]}/{len(dev)} dev answers correct", flush=True)
    # ties go to the smaller k: fewer tokens for the same accuracy
    return min(k for k in TOP_K_GRID if correct[k] == max(correct.values())), correct


if __name__ == "__main__":
    # ordinary questions only: conflict cases are built to send routing to a misleading document first
    dev = [q for q in load_questions() if q["split"] == "dev" and q["subset"] == "ordinary"]
    min_score, hits = tune_min_score(dev)
    print(f"MIN_SCORE={min_score}: baseline stops at the answer's category for {hits[min_score]}/{len(dev)} "
          f"dev questions ({hits[0.5]}/{len(dev)} at the old 0.5)", flush=True)
    print(f"Tuning TOP_K at MIN_SCORE={min_score} ({len(TOP_K_GRID) * len(dev)} generation calls):", flush=True)
    top_k, correct = tune_top_k(dev, min_score)

    rows = [{"parameter": "MIN_SCORE", "value": t, "dev_hits": h, "dev_n": len(dev),
             "measure": "baseline stops at the answer's category"} for t, h in hits.items()]
    rows += [{"parameter": "TOP_K", "value": k, "dev_hits": c, "dev_n": len(dev),
              "measure": f"baseline answer correct at MIN_SCORE={min_score}"} for k, c in correct.items()]
    pd.DataFrame(rows).to_csv("tuning_dev.csv", index=False)
    print(f"Set in config.py: MIN_SCORE = {min_score}, TOP_K = {top_k}  (full curves in tuning_dev.csv)")
