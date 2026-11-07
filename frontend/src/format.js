const CATEGORY = { concepts: "concept pages", qa_pairs: "Q&A pages", web_pages: "web pages" };

export const categoryLabel = (c) => CATEGORY[c] ?? c;

// same rule as common.is_idk on the server
export function isIdk(answer) {
  const a = String(answer ?? "").toLowerCase().replace(/’/g, "'").trim();
  return !a || a.includes("i don't know") || a.includes("i do not know");
}

export function sameAnswer(a, b) {
  const norm = (s) => String(s ?? "").toLowerCase().replace(/[^a-z0-9%]+/g, " ").trim();
  return norm(a) === norm(b);
}

export function clip(text, n) {
  const s = String(text ?? "");
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

export function shortTitle(title) {
  return String(title ?? "")
    .replace(/\s*\/\s*Document\s*\/\s*Policy Central\s*$/i, "")
    .replace(/\s*\|\s*Study Australia\s*$/i, "")
    .trim();
}

const DECISION = {
  RETAIN: { verb: "kept the answer", tone: "pass" },
  REVISE: { verb: "the evidence disagrees", tone: "revise" },
  CONTINUE: { verb: "inconclusive, kept looking", tone: "muted" },
  ABSTAIN: { verb: "sources conflict", tone: "abstain" },
};

// turns one step of a system's trace into a readable line
export function describeStep(t) {
  const cat = categoryLabel(t.category);
  switch (t.step) {
    case "propose":
      return { title: `First answer from ${cat}`, note: clip(t.answer, 180), tone: isIdk(t.answer) ? "muted" : "neutral" };
    case "verify": {
      const against = categoryLabel(t.against);
      if (String(t.rationale).startsWith("No supported candidate")) {
        return { title: `No answer yet, so it looked in ${against}`, note: "", tone: "muted" };
      }
      const d = DECISION[t.decision] ?? { verb: t.decision, tone: "muted" };
      return { title: `Checked against ${against}: ${d.verb}`, note: clip(t.rationale, 220), tone: d.tone };
    }
    case "revise":
      return { title: `Revised the answer using ${cat}`, note: clip(t.answer, 180), tone: "revise" };
    case "fallback":
      return { title: `Found an answer in ${cat}`, note: clip(t.answer, 180), tone: "pass" };
    case "expand":
      return {
        title: `Searched ${cat} more deeply (${t.doc_ids.length} passages)`,
        note: isIdk(t.answer) ? "Still no answer." : clip(t.answer, 180),
        tone: isIdk(t.answer) ? "muted" : "pass",
      };
    case "commit":
      return { title: `Final answer from ${cat}`, note: "", tone: "pass" };
    case "abstain":
      return { title: "Flagged: the sources disagree", note: "Neither source was clearly more authoritative or current.", tone: "abstain" };
    default:
      return { title: t.step, note: "", tone: "muted" };
  }
}
