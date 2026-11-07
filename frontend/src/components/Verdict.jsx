import { isIdk, sameAnswer } from "../format.js";

// One line summing up how the two answers compare, without naming the systems in blind mode.
export default function Verdict({ results, names, hidden }) {
  const b = results.baseline;
  const r = results.revise;
  if (b.status !== "done" || r.status !== "done") return null;

  const baseIdk = isIdk(b.data.answer);
  const revIdk = isIdk(r.data.answer);
  let tone = "neutral";
  let text;
  if (baseIdk && revIdk) text = "Neither system found an answer in the sources.";
  else if (baseIdk) [tone, text] = ["pass", `Only ${names.revise} found an answer.`];
  else if (revIdk) [tone, text] = ["muted", `Only ${names.baseline} found an answer.`];
  else if (sameAnswer(b.data.answer, r.data.answer)) text = "Both systems gave the same answer.";
  else if (!hidden && r.data.revisions > 0)
    [tone, text] = ["revise", `${names.revise} changed its first answer after checking the other sources.`];
  else text = "The two answers differ. Compare them with the reference answer and the evidence.";

  return (
    <div className={`verdict tone-${tone}`} role="status">
      {text}
    </div>
  );
}
