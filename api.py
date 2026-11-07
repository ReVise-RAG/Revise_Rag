"""Demo server: the baseline and ReVise-RAG side by side, for human judges, who can record verdicts.

Build the front end once:  cd frontend && npm install && npm run build
Then run:                  python -m uvicorn api:app --port 8000      and open http://localhost:8000
Judges' verdicts are appended to judge_ratings.csv.
"""
import csv
import datetime as dt
import importlib
import json
import os
import threading
import time
import uuid
from collections import OrderedDict

try:
    FastAPI = importlib.import_module("fastapi").FastAPI
    HTTPException = importlib.import_module("fastapi").HTTPException
    FileResponse = importlib.import_module("fastapi.responses").FileResponse
    StaticFiles = importlib.import_module("fastapi.staticfiles").StaticFiles
    BaseModel = importlib.import_module("pydantic").BaseModel
except ImportError:  # pragma: no cover - optional dependency
    FastAPI = None

from baseline import baseline_answer
from llm import MODEL, PROVIDER, usage
from retrieval import use_synthetic
from revise_loop import revise_rag_answer

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(HERE, "frontend", "dist")
RATINGS = os.path.join(HERE, "judge_ratings.csv")
MODES = ("full", "contra_only", "sim_only")
LABELS = ("correct", "partial", "wrong")
PREFERENCES = ("baseline", "revise", "tie", "neither")
EVERYDAY = ["Q10", "Q37", "Q07", "Q70", "Q52", "Q161", "Q167", "Q180"]   # example questions shown to judges
UNANSWERABLE = ["Q09", "Q187"]
QUESTIONS = {q["q_id"]: q for q in map(json.loads, open(os.path.join(HERE, "questions.jsonl"), encoding="utf-8"))}
RATING_FIELDS = ["time", "judge", "question", "example_id", "example_kind", "reference_answer", "revise_mode",
                 "blind", "shown_first", "baseline_answer", "revise_answer", "baseline_rating", "revise_rating",
                 "preference", "comment", "baseline_category", "revise_category", "revise_revisions",
                 "revise_fallbacks", "baseline_latency_s", "revise_latency_s"]
# one question at a time: keeps each system's token count exact and the synthetic-document switch per request
_lock = threading.Lock()
_ratings_lock = threading.Lock()
# recent answers by id, so a saved verdict records exactly what the judge was shown
_runs = OrderedDict()
MAX_RUNS = 500


def _example(qid, kind):
    q = QUESTIONS[qid]
    return {"id": qid, "kind": kind, "question": q["question"], "reference_answer": q["reference_answer"],
            "source_url": q["source_url"], "needs_revision": q["needs_revision"],
            "conflict_note": q.get("conflict_note", "")}


def _run(system, question, mode, case):
    q = QUESTIONS.get(case) if case else None
    # constructed conflict documents are visible only when judges pick the synthetic example they belong to
    visible = q["conflicting_doc_ids"] if q and q["synthetic"] else ()
    with _lock:
        use_synthetic(visible)
        tokens, calls, start = usage["tokens"], usage["calls"], time.time()
        try:
            out = baseline_answer(question) if system == "baseline" else revise_rag_answer(question, mode=mode)
        finally:
            use_synthetic(())
        latency = round(time.time() - start, 2)
        tokens, calls = usage["tokens"] - tokens, usage["calls"] - calls
        result = {
            "run_id": uuid.uuid4().hex, "system": system, "question": question, "case": case,
            "mode": mode if system == "revise" else None,
            "answer": out["answer"], "initial_answer": out["initial_answer"], "abstained": bool(out["abstained"]),
            "initial_category": out["initial_category"], "final_category": out["final_category"],
            "revisions": out["revisions"], "fallbacks": out["fallbacks"], "retrieval_calls": out["retrieval_calls"],
            "generation_calls": calls, "tokens": tokens, "latency_s": latency, "trace": out["trace"],
            "sources": [{k: s.get(k) for k in ("doc_id", "url", "title", "text", "synthetic")} for s in out["sources"]],
        }
        _runs[result["run_id"]] = result
        while len(_runs) > MAX_RUNS:
            _runs.popitem(last=False)
    return result


if FastAPI is not None:
    app = FastAPI()

    class Rating(BaseModel):
        judge: str = ""
        baseline_run: str
        revise_run: str
        blind: bool = False
        shown_first: str = "baseline"
        baseline_rating: str
        revise_rating: str
        preference: str
        comment: str = ""

    @app.get("/api/examples")
    def examples():
        conflicts = [q for q in QUESTIONS.values() if q["subset"] == "conflict"]
        return {
            "model": MODEL, "provider": PROVIDER,
            "groups": [
                {"key": "everyday", "label": "Everyday questions",
                 "items": [_example(i, "everyday") for i in EVERYDAY]},
                {"key": "real_conflict", "label": "Real conflicts in the sources",
                 "items": [_example(q["q_id"], "real_conflict") for q in conflicts if not q["synthetic"]]},
                {"key": "synthetic", "label": "Constructed conflict tests",
                 "items": [_example(q["q_id"], "synthetic") for q in conflicts if q["synthetic"]]},
                {"key": "unanswerable", "label": "Not answerable from the sources",
                 "items": [_example(i, "unanswerable") for i in UNANSWERABLE]},
            ],
        }

    @app.get("/api/answer")
    def answer(system: str, q: str, mode: str = "full", case: str = ""):
        if system not in ("baseline", "revise") or mode not in MODES or not q.strip():
            raise HTTPException(status_code=400, detail="system must be baseline or revise, with a question")
        try:
            return _run(system, q.strip(), mode, case)
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e))

    @app.post("/api/ratings")
    def save_rating(r: Rating):
        base, rev = _runs.get(r.baseline_run), _runs.get(r.revise_run)
        if not base or not rev or base["system"] != "baseline" or rev["system"] != "revise" \
                or base["question"] != rev["question"]:
            raise HTTPException(status_code=404, detail="This comparison is no longer on the server. "
                                                        "Please run it again before rating it.")
        if r.baseline_rating not in LABELS or r.revise_rating not in LABELS or r.preference not in PREFERENCES \
                or r.shown_first not in ("baseline", "revise"):
            raise HTTPException(status_code=400, detail="Rate both answers and choose a preference.")
        example = QUESTIONS.get(base["case"]) if base["case"] else None
        row = {
            "time": dt.datetime.now().isoformat(timespec="seconds"), "judge": r.judge.strip(),
            "question": base["question"], "example_id": base["case"] or "",
            "example_kind": ("synthetic" if example["synthetic"] else example["subset"]) if example else "free",
            "reference_answer": example["reference_answer"] if example else "",
            "revise_mode": rev["mode"], "blind": r.blind, "shown_first": r.shown_first,
            "baseline_answer": base["answer"], "revise_answer": rev["answer"],
            "baseline_rating": r.baseline_rating, "revise_rating": r.revise_rating,
            "preference": r.preference, "comment": r.comment.strip(),
            "baseline_category": base["final_category"], "revise_category": rev["final_category"],
            "revise_revisions": rev["revisions"], "revise_fallbacks": rev["fallbacks"],
            "baseline_latency_s": base["latency_s"], "revise_latency_s": rev["latency_s"],
        }
        with _ratings_lock:
            new = not os.path.exists(RATINGS)
            with open(RATINGS, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=RATING_FIELDS)
                if new:
                    writer.writeheader()
                writer.writerow(row)
            with open(RATINGS, encoding="utf-8") as f:
                count = sum(1 for _ in csv.reader(f)) - 1
        return {"saved": True, "count": count}

    @app.get("/ask")
    def ask(q: str):
        """The original endpoint, still used by the classic page."""
        return {"baseline": _run("baseline", q, "full", ""), "revise": _run("revise", q, "full", "")}

    @app.get("/classic")
    def classic():
        return FileResponse(os.path.join(HERE, "index.html"))

    if os.path.isdir(DIST):
        app.mount("/", StaticFiles(directory=DIST, html=True), name="ui")
    else:
        @app.get("/")
        def not_built():
            return {"message": "Front end not built yet. Run: cd frontend && npm install && npm run build"}
else:
    app = None
