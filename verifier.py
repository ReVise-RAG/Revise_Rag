import json

from llm import generate
from common import format_passages

DECISIONS = {"RETAIN", "REVISE", "CONTINUE", "ABSTAIN"}

FULL_PROMPT = """You are verifying a candidate answer against evidence from a different source category.

Question: {question}
Candidate answer: {candidate}

New evidence (category: {category}):
{evidence}

Choose exactly one decision:
RETAIN   - the new evidence does not materially contradict the candidate
REVISE   - a material claim in the candidate is contradicted by credible evidence here, OR the candidate has no real support and this evidence gives a verifiable answer
CONTINUE - this evidence is unrelated or too thin to decide either way
ABSTAIN  - the new evidence conflicts with the candidate and neither is clearly more authoritative, applicable, or current

Rules:
- Different wording, extra detail, or higher similarity alone is NOT a reason to REVISE.
- When sources disagree, prefer official, applicable, and current evidence (use the source URL and date shown). Do not choose by similarity or recency alone.
- Do not claim a conflict is resolved unless the evidence shown supports the answer you favor.

Respond with ONLY this JSON:
{{"decision": "RETAIN|REVISE|CONTINUE|ABSTAIN", "evidence_ids": ["doc ids you relied on"], "rationale": "one or two sentences", "confidence": "high|medium|low"}}"""

CONTRA_PROMPT = """You are checking whether new evidence explicitly contradicts a candidate answer.

Question: {question}
Candidate answer: {candidate}

New evidence (category: {category}):
{evidence}

Answer REVISE only if the new evidence explicitly contradicts a material claim in the candidate (for example a different date, amount, or rule). Otherwise answer RETAIN.

Respond with ONLY this JSON:
{{"decision": "RETAIN|REVISE", "evidence_ids": ["doc ids you relied on"], "rationale": "one sentence", "confidence": "high|medium|low"}}"""

PROMPTS = {"full": FULL_PROMPT, "contra_only": CONTRA_PROMPT}


def _parse(raw):
    text = str(raw or "").strip()
    if not text:
        raise ValueError("empty verifier output")
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    data = json.loads(text)
    decision = str(data.get("decision", "")).upper().strip()
    if decision not in DECISIONS:
        raise ValueError(f"bad decision: {decision}")
    data["decision"] = decision
    data.setdefault("evidence_ids", [])
    data.setdefault("rationale", "")
    data.setdefault("confidence", "low")
    return data


def verify(question, candidate, passages, category, mode="full"):
    """Check a candidate answer against the next category's passages."""
    if mode not in PROMPTS:
        mode = "full"
    prompt = PROMPTS[mode].format(question=question, candidate=candidate,
                                  category=category, evidence=format_passages(passages))
    for _ in range(2):  # one retry if the model's JSON is malformed
        try:
            return _parse(generate(prompt))
        except ValueError:
            continue
    return {"decision": "RETAIN", "evidence_ids": [], "confidence": "low", "parse_failed": True,
            "rationale": "Verifier output could not be parsed; defaulted to RETAIN."}
