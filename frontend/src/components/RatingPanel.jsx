import { useState } from "react";
import { postRating } from "../api.js";

const LABELS = [
  ["correct", "Correct"],
  ["partial", "Partly correct"],
  ["wrong", "Wrong"],
];
const NAME_KEY = "revise-rag-judge";

function storedName() {
  try {
    return localStorage.getItem(NAME_KEY) ?? "";
  } catch {
    return "";
  }
}

// A judge's verdict on one comparison. In blind mode the systems keep their A/B names here,
// and saving the verdict reveals them.
export default function RatingPanel({ results, order, names, hidden, onSaved }) {
  const [judge, setJudge] = useState(storedName);
  const [ratings, setRatings] = useState({});
  const [preference, setPreference] = useState("");
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState({ state: "idle" });
  const saved = status.state === "saved";
  const ready = order.every((s) => ratings[s]) && preference && status.state !== "saving";

  const choices = [
    [order[0], `${names[order[0]]} is better`],
    ["tie", "About the same"],
    [order[1], `${names[order[1]]} is better`],
    ["neither", "Both are poor"],
  ];

  async function submit(e) {
    e.preventDefault();
    try {
      localStorage.setItem(NAME_KEY, judge);
    } catch {
      // storage can be unavailable (private window); the name is still sent with this verdict
    }
    setStatus({ state: "saving" });
    try {
      const res = await postRating({
        judge,
        baseline_run: results.baseline.data.run_id,
        revise_run: results.revise.data.run_id,
        blind: hidden,
        shown_first: order[0],
        baseline_rating: ratings.baseline,
        revise_rating: ratings.revise,
        preference,
        comment,
      });
      setStatus({ state: "saved", count: res.count });
      onSaved();
    } catch (err) {
      setStatus({ state: "error", message: err.message });
    }
  }

  return (
    <form className="rating" onSubmit={submit}>
      <div className="rating-head">
        <h3>Your verdict</h3>
        <p>
          {hidden
            ? "Rate both answers before revealing which system is which. Saving your verdict reveals them."
            : "Rate both answers. Your verdict is saved for the evaluation."}
        </p>
      </div>

      <fieldset className="rating-row" disabled={saved}>
        <legend className="sr-only">Correctness of each answer</legend>
        {order.map((system) => (
          <div key={system} className="rating-item">
            <span className="rating-label">{names[system]}</span>
            <div className="segmented" role="radiogroup" aria-label={`Is ${names[system]}'s answer correct?`}>
              {LABELS.map(([value, text]) => (
                <label key={value} className={ratings[system] === value ? `on on-${value}` : ""}>
                  <input
                    type="radio"
                    name={`rating-${system}`}
                    value={value}
                    checked={ratings[system] === value}
                    onChange={() => setRatings((r) => ({ ...r, [system]: value }))}
                  />
                  {text}
                </label>
              ))}
            </div>
          </div>
        ))}
      </fieldset>

      <fieldset className="rating-pref" disabled={saved}>
        <legend>Which answer would you rather get?</legend>
        <div className="segmented wide" role="radiogroup">
          {choices.map(([value, text]) => (
            <label key={value} className={preference === value ? "on" : ""}>
              <input
                type="radio"
                name="preference"
                value={value}
                checked={preference === value}
                onChange={() => setPreference(value)}
              />
              {text}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="rating-extra" disabled={saved}>
        <label>
          <span>Your name or initials</span>
          <input value={judge} onChange={(e) => setJudge(e.target.value)} placeholder="e.g. Judge 3" maxLength={60} />
        </label>
        <label className="grow">
          <span>Comment (optional)</span>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            rows={2}
            maxLength={2000}
            placeholder="Anything that made one answer better or worse"
          />
        </label>
      </fieldset>

      <div className="rating-foot">
        <button type="submit" disabled={!ready || saved}>
          {status.state === "saving" ? "Saving…" : saved ? "Saved" : hidden ? "Save verdict and reveal" : "Save verdict"}
        </button>
        {saved && <span className="saved">Thank you. {status.count} verdicts recorded so far.</span>}
        {status.state === "error" && <span className="error inline">{status.message}</span>}
      </div>
    </form>
  );
}
