import json
import re

from llm import JUDGE_MODEL, JUDGE_PROVIDER, generate


def normalize(s):
    return " ".join(re.sub(r"[^a-z0-9%]+", " ", str(s or "").lower()).split())


def _contains(answer_norm, phrase):
    phrase = normalize(phrase)
    return bool(phrase) and re.search(rf"(?<!\S){re.escape(phrase)}(?!\S)", answer_norm) is not None


def key_facts_match(answer, key_facts):
    """Every key fact must appear as whole words; "a|b" lists accepted alternatives for one fact."""
    a = normalize(answer)
    return all(any(_contains(a, alt) for alt in fact.split("|")) for fact in key_facts)


def exact_label(q, out):
    if q["match_type"] == "abstain":
        return int(out["abstained"])
    return int(not out["abstained"] and normalize(out["answer"]) == normalize(q["reference_answer"]))


def auto_label(q, out):
    if q["match_type"] == "abstain":
        return int(out["abstained"])    # abstaining is correct only when the sources cannot answer
    if out["abstained"]:
        return 0
    return int(key_facts_match(out["answer"], q["key_facts"]))


JUDGE_PROMPT = """You are grading a question-answering system against a reference answer and its source evidence.

Question: {question}
Reference answer: {reference}
Evidence passage: {evidence}
System answer: {answer}

Mark CORRECT if the system answer states the same facts as the reference answer (paraphrasing is fine) and contradicts neither the reference nor the evidence.
Mark INCORRECT if it is wrong, leaves out a key part of the reference, says it does not know, or hedges between different answers.

Respond with ONLY this JSON:
{{"label": "CORRECT|INCORRECT", "rationale": "one sentence"}}"""


def judge_label(q, answer):
    """Secondary evaluator. Returns (1, 0 or None if unparseable, rationale)."""
    prompt = JUDGE_PROMPT.format(question=q["question"], reference=q["reference_answer"],
                                 evidence=q["evidence_passage"], answer=answer)
    for _ in range(2):  # one retry if the judge's JSON is malformed
        raw = str(generate(prompt, model=JUDGE_MODEL, provider=JUDGE_PROVIDER) or "")
        try:
            data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        except ValueError:
            continue
        label = str(data.get("label", "")).upper().strip()
        if label in ("CORRECT", "INCORRECT"):
            return int(label == "CORRECT"), str(data.get("rationale", ""))
    return None, "judge output could not be parsed"
