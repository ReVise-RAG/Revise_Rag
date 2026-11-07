import json
import os
import re
import time

try:
    from dotenv import load_dotenv  # pyright: ignore[reportMissingImports]
except ImportError:  # pragma: no cover - optional dependency
    def load_dotenv():
        return False

try:
    from openai import APIConnectionError, OpenAI  # pyright: ignore[reportMissingImports]
except ImportError:  # pragma: no cover - optional dependency
    OpenAI = None
    APIConnectionError = ()

load_dotenv()

api_key = os.getenv("API_KEY")
client = None
if api_key and OpenAI is None:
    raise RuntimeError("API_KEY is set, but the openai package is not installed.")
if api_key:
    client = OpenAI(api_key=api_key, base_url=os.getenv("BASE_URL"))
MODEL = os.getenv("MODEL_NAME", "offline-model")
PROVIDER = os.getenv("PROVIDER") or None   # pin one OpenRouter provider so repeated runs are comparable
JUDGE_MODEL = os.getenv("JUDGE_MODEL") or MODEL
JUDGE_PROVIDER = os.getenv("JUDGE_PROVIDER") or (PROVIDER if JUDGE_MODEL == MODEL else None)

usage = {"tokens": 0, "calls": 0, "wait_s": 0.0}   # running totals of answered API calls, read by run_experiments.py
RETRY_WAITS = (5, 20, 60)   # seconds to wait before each retry after a rate limit or upstream outage


class EmptyResponse(RuntimeError):
    pass


def _transient(exc):
    """Rate limits, upstream outages and dropped connections are worth retrying; bad requests are not."""
    status = getattr(exc, "status_code", None)
    return isinstance(exc, (EmptyResponse, APIConnectionError)) or status in (408, 409, 429) or (status or 0) >= 500


def _normalize(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _strip_markdown_code(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _heuristic_decision(prompt):
    """Return a JSON decision string when an external model is unavailable."""
    lower = prompt.lower()
    if "candidate answer" not in lower or "new evidence" not in lower:
        return "Hello!"

    candidate_match = re.search(r"Candidate answer:\s*(.+?)\n\s*New evidence", prompt, re.S)
    evidence_match = re.search(r"New evidence \(category: .*?\):\s*(.+?)\n\s*(?:Choose exactly one decision:|Answer REVISE only if)", prompt, re.S)
    candidate = candidate_match.group(1).strip() if candidate_match else ""
    evidence = evidence_match.group(1).strip() if evidence_match else ""

    cand_tokens = set(re.findall(r"[a-z0-9]+", _normalize(candidate)))
    ev_tokens = set(re.findall(r"[a-z0-9]+", _normalize(evidence)))
    overlap = len(cand_tokens & ev_tokens)
    shared_ratio = overlap / max(1, len(cand_tokens | ev_tokens))
    negation = {"not", "no", "never", "none", "cannot", "can't", "isn't", "isnt", "wasn't", "wasnt", "without", "never"}
    candidate_neg = bool(cand_tokens & negation)
    evidence_neg = bool(ev_tokens & negation)
    has_numeric_mismatch = bool(re.findall(r"\d+", candidate)) and bool(re.findall(r"\d+", evidence)) and re.findall(r"\d+", candidate) != re.findall(r"\d+", evidence)

    if not evidence:
        decision = "CONTINUE"
    elif candidate_neg != evidence_neg or has_numeric_mismatch:
        decision = "REVISE"
    elif overlap >= 2 or shared_ratio >= 0.18:
        decision = "RETAIN"
    else:
        decision = "REVISE"

    payload = {
        "decision": decision,
        "evidence_ids": [],
        "rationale": "Offline fallback verdict based on lexical overlap and contradiction cues.",
        "confidence": "low",
    }
    return json.dumps(payload)


def generate(prompt, context="", model=None, provider=None):
    full = f"{prompt}\n\nEvidence:\n{context}" if context else prompt
    if model is None:
        model, provider = MODEL, PROVIDER
    if client is not None:
        extra = {"provider": {"order": [provider], "allow_fallbacks": False}} if provider else None
        for attempt in range(len(RETRY_WAITS) + 1):
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": full}],
                    temperature=0,
                    timeout=60,
                    extra_body=extra,
                )
                if not resp.choices:
                    err = getattr(resp, "error", None) or "empty response, no error details given"
                    raise EmptyResponse(f"OpenRouter returned no choices: {err}")
                usage["calls"] += 1
                if resp.usage:
                    usage["tokens"] += resp.usage.total_tokens
                return resp.choices[0].message.content
            except Exception as exc:
                if attempt == len(RETRY_WAITS) or not _transient(exc):
                    raise RuntimeError(f"LLM API request failed for model {model}: {exc}") from exc
                usage["wait_s"] += RETRY_WAITS[attempt]
                time.sleep(RETRY_WAITS[attempt])

    lower = full.lower()
    if "candidate answer" in lower and "new evidence" in lower:
        return _heuristic_decision(prompt)
    if "say hello" in lower or "hello in one short sentence" in lower:
        return "Hello!"
    if context:
        text = context.strip()
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        return sentences[0] if sentences else "I don't know."
    return "I don't know."
