from llm import generate

ANSWER_PROMPT = (
    "Answer the question using ONLY the evidence provided. "
    "Be brief and copy dates, amounts and names exactly as they appear. "
    "If the evidence does not contain the answer, reply exactly: I don't know.\n\n"
    "Question: {question}"
)


def format_passages(passages):
    return "\n\n".join(
        f"[{p['doc_id']} | {p['url']} | {p.get('date') or 'no date'}]\n{p['text']}"
        for p in passages
    )


def make_answer(question, passages):
    if not passages:
        return "I don't know."
    return generate(ANSWER_PROMPT.format(question=question), format_passages(passages)).strip()


def is_idk(answer):
    a = answer.lower().replace("\u2019", "'").strip()
    return (not a) or ("i don't know" in a) or ("i do not know" in a)


def doc_ids(retrieved):
    return [p["doc_id"] for p in retrieved["passages"]]
