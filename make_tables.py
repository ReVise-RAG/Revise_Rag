import json
import os

import pandas as pd

REVIEW_PATH = "human_review.csv"
AUDIT_SHARE = 0.25   # share of the remaining rule-graded rows sent to human review to audit both graders
KEY = ["q_id", "config", "final_answer"]

log = pd.read_csv("run_log.csv")
if "auto_correct" not in log.columns:
    raise SystemExit("run_log.csv is in the old format. Rerun: python -u run_experiments.py")
qs = pd.DataFrame([json.loads(line) for line in open("questions.jsonl", encoding="utf-8") if line.strip()])
q_cols = ["q_id", "question", "reference_answer", "source_url", "evidence_passage", "subset", "correct_doc_id",
          "correct_category", "conflict_type", "needs_revision", "synthetic", "match_type"]
df = log.merge(qs[q_cols], on="q_id")
df["final_answer"] = df["final_answer"].fillna("").astype(str)


# ---------- Human review sheet ----------
def review_reason(r):
    if r.match_type == "paraphrase":
        return "paraphrase answer"
    if pd.notna(r.judge_correct) and r.judge_correct != r.auto_correct:
        return "auto and judge disagree"
    return ""


df["review_reason"] = df.apply(review_reason, axis=1)
rest = df[(df.review_reason == "") & (df.match_type != "abstain")]
df.loc[rest.sample(frac=AUDIT_SHARE, random_state=0).index, "review_reason"] = "random audit sample"

labels = pd.DataFrame(columns=KEY + ["human_label", "human_note"])
if os.path.exists(REVIEW_PATH):
    old = pd.read_csv(REVIEW_PATH, dtype=str, keep_default_na=False)
    labels = old[KEY + ["human_label", "human_note"]].drop_duplicates(KEY, keep="last")
    stale = labels[labels.human_label != ""].merge(df[KEY], on=KEY, how="left", indicator=True)
    n_stale = int((stale["_merge"] == "left_only").sum())
    if n_stale:
        print(f"Note: {n_stale} human labels no longer match a logged answer (the answer changed) and were dropped.")
df = df.merge(labels, on=KEY, how="left")
df["human_label"] = pd.to_numeric(df["human_label"], errors="coerce").where(lambda s: s.isin([0, 1]))
df["human_note"] = df["human_note"].fillna("")
df.loc[(df.review_reason == "") & df.human_label.notna(), "review_reason"] = "previously reviewed"

sheet_cols = ["q_id", "config", "review_reason", "question", "reference_answer", "evidence_passage",
              "final_answer", "auto_correct", "judge_correct", "judge_rationale", "human_label", "human_note"]
sheet = df[df.review_reason != ""][sheet_cols].sort_values(["q_id", "config"])
sheet.to_csv(REVIEW_PATH, index=False)

# final correctness label: human assessment where it exists, otherwise normalized rule-based matching
df["correct"] = df.human_label.fillna(df.auto_correct).astype(int)
df["label_source"] = df.human_label.notna().map({True: "human", False: "auto"})


# ---------- Table 1: main comparison ----------
t1_df = df[df.config.isin(["baseline", "revise_full"])]
t1 = t1_df.groupby(["config", "subset"]).agg(
    N=("q_id", "count"),
    Accuracy=("correct", lambda x: round(x.mean() * 100, 1)),
    Abstention=("abstained", lambda x: round(x.mean() * 100, 1)),
).reset_index()

# error correction: of the questions the baseline got wrong, the % that ReVise got right
base = df[df.config == "baseline"].set_index("q_id")["correct"]
rev = df[df.config == "revise_full"].set_index("q_id")
base_wrong = rev[base.reindex(rev.index) == 0]
ec = base_wrong.groupby("subset")["correct"].mean().mul(100).round(1)
t1["Error correction"] = t1.apply(
    lambda r: ec.get(r["subset"]) if r["config"] == "revise_full" else None, axis=1)
t1.to_csv("table1.csv", index=False)


# ---------- Table 2: revision decision quality ----------
# revisions counts only replacements of a substantive answer; "I don't know" fallbacks are excluded
def revision_quality(d):
    revised = d[d.revisions > 0]
    necessary = int((revised.needs_revision == True).sum())
    unnecessary = int((revised.needs_revision == False).sum())
    missed = int(((d.needs_revision == True) & (d.revisions == 0)).sum())
    no_revision_needed = int((d.needs_revision == False).sum())
    return pd.Series({
        "Necessary revisions": necessary,
        "Unnecessary revisions": unnecessary,
        "Missed conflicts": missed,
        "Revision precision (%)": round(necessary / (necessary + unnecessary) * 100, 1)
            if (necessary + unnecessary) else None,
        "False-revision rate (%)": round(unnecessary / no_revision_needed * 100, 1)
            if no_revision_needed else None,
    })


configs = ["revise_sim_only", "revise_contra_only", "revise_full"]
t2 = pd.DataFrame({c: revision_quality(df[df.config == c]) for c in configs if (df.config == c).any()}).T
t2.to_csv("table2.csv")

# ---------- Table 3: case-level behaviour (pick 5 rows by hand, include at least one failure) ----------
t3 = df[(df.config == "revise_full") & (df.subset == "conflict")][
    ["q_id", "initial_category", "correct_category", "revisions", "final_category", "correct"]].copy()
t3["revision_triggered"] = t3.revisions > 0
t3.to_csv("table3_all.csv", index=False)

# ---------- Table 4: cost (rows that hit an API error are excluded) ----------
ok = df[df.error.fillna("") == ""]
t4 = ok.groupby("config").agg(
    Retrieval_calls=("retrieval_calls", "mean"),
    Generation_calls=("generation_calls", "mean"),
    Tokens=("tokens", "mean"),
    Latency_mean_s=("latency_s", "mean"),
    Latency_median_s=("latency_s", "median"),
).round(2)
t4["Errored rows"] = df.groupby("config").error.apply(lambda e: int((e.fillna("") != "").sum()))
t4.to_csv("table4_cost.csv")

# ---------- Table 5: automatic graders vs human review ----------
reviewed = df[df.human_label.notna()]
t5_rows = []
for name, col in [("Rule-based (normalized key facts)", "auto_correct"), ("LLM judge", "judge_correct")]:
    d = reviewed[reviewed[col].notna()]
    t5_rows.append({
        "Evaluator": name,
        "Reviewed rows": len(d),
        "Agreement with human (%)": round((d[col] == d.human_label).mean() * 100, 1) if len(d) else None,
        "Marked correct, human says wrong": int(((d[col] == 1) & (d.human_label == 0)).sum()),
        "Marked wrong, human says correct": int(((d[col] == 0) & (d.human_label == 1)).sum()),
    })
t5 = pd.DataFrame(t5_rows)
t5.to_csv("table5_evaluator_agreement.csv", index=False)

# ---------- Table 6: human judges' verdicts from the comparison app (live answers, not the logged runs) ----------
t6 = None
if os.path.exists("judge_ratings.csv"):
    jr = pd.read_csv("judge_ratings.csv")
    t6_rows = []
    for condition, d in [("Blind", jr[jr.blind == True]), ("Not blind", jr[jr.blind == False]), ("All", jr)]:
        if not len(d):
            continue
        share = lambda mask: round(mask.mean() * 100, 1)
        t6_rows.append({
            "Condition": condition,
            "Verdicts": len(d),
            "Baseline correct (%)": share(d.baseline_rating == "correct"),
            "Baseline partly (%)": share(d.baseline_rating == "partial"),
            "ReVise correct (%)": share(d.revise_rating == "correct"),
            "ReVise partly (%)": share(d.revise_rating == "partial"),
            "Prefer ReVise (%)": share(d.preference == "revise"),
            "Prefer baseline (%)": share(d.preference == "baseline"),
            "About the same (%)": share(d.preference == "tie"),
            "Both poor (%)": share(d.preference == "neither"),
        })
    t6 = pd.DataFrame(t6_rows)
    t6.to_csv("table6_judges.csv", index=False)

# ---------- Per-example record ----------
df[["q_id", "config", "question", "reference_answer", "source_url", "evidence_passage", "correct_doc_id",
    "correct_category", "conflict_type", "needs_revision", "synthetic", "initial_answer", "final_answer",
    "final_category", "revisions", "fallbacks", "exact_match", "auto_correct", "judge_correct", "human_label",
    "correct", "label_source"]].to_csv("results_by_example.csv", index=False)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", None)
print(t1, "\n")
print(t2, "\n")
print(t3.head(5), "\n")
print(t4, "\n")
print(t5, "\n")
if t6 is not None:
    print(t6, "\n")
unlabeled = int(sheet.human_label.isna().sum())
print(f"{REVIEW_PATH}: {len(sheet)} rows for review, {unlabeled} still need a human_label (1 = correct, 0 = wrong).")
if unlabeled:
    print("Final accuracy uses the rule-based label for those rows until you fill them in and rerun this script.")
