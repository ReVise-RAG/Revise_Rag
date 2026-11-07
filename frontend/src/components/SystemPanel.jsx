import { categoryLabel, isIdk } from "../format.js";
import Sources from "./Sources.jsx";
import Trace from "./Trace.jsx";

// One system's answer. With `label` set (blind mode), anything that would identify the system is hidden.
export default function SystemPanel({ system, info, state, label, mode }) {
  const blind = Boolean(label);
  return (
    <article className={`lane ${blind ? "lane-blind" : `lane-${system}`}`}>
      <header className="lane-head">
        <span className="lane-tag">{blind ? "Anonymous" : info.tag}</span>
        <h3>{blind ? label : info.name}</h3>
        {!blind && <p className="lane-blurb">{info.blurb}</p>}
        {!blind && mode && <p className="lane-mode">Verifier: {mode}</p>}
      </header>
      <Body state={state} blind={blind} />
    </article>
  );
}

function Body({ state, blind }) {
  if (state.status === "idle") return null;
  if (state.status === "loading") {
    return (
      <div className="skeleton" role="status" aria-label="Working on an answer">
        <span />
        <span />
        <span />
      </div>
    );
  }
  if (state.status === "error") return <p className="error">Something went wrong: {state.error}</p>;

  const d = state.data;
  const abstained = isIdk(d.answer);
  const revised = d.revisions > 0;
  const deeper = d.trace.some((t) => t.step === "expand" && !isIdk(t.answer));
  return (
    <>
      {revised && !blind && (
        <div className="first-answer">
          <span>First answer, before revision</span>
          <p>{d.initial_answer}</p>
        </div>
      )}
      <p className={`answer ${abstained ? "answer-idk" : ""}`}>{d.answer}</p>
      <div className="badges">
        {abstained ? (
          <span className="badge badge-muted">Said it doesn't know</span>
        ) : (
          <span className="badge">Answered from {categoryLabel(d.final_category)}</span>
        )}
        {!blind && revised && <span className="badge badge-revise">Revised after checking other sources</span>}
        {!blind && !revised && d.fallbacks > 0 && (
          <span className="badge badge-pass">{deeper ? "Found by searching deeper" : "Found in another category"}</span>
        )}
        {d.sources.some((s) => s.synthetic) && (
          <span className="badge badge-synthetic">Used a constructed test document</span>
        )}
      </div>
      {!blind && (
        <dl className="metrics">
          <div>
            <dt>Time</dt>
            <dd>{d.latency_s.toFixed(1)} s</dd>
          </div>
          <div>
            <dt>Tokens</dt>
            <dd>{d.tokens.toLocaleString()}</dd>
          </div>
          <div>
            <dt>Model calls</dt>
            <dd>{d.generation_calls}</dd>
          </div>
          <div>
            <dt>Searches</dt>
            <dd>{d.retrieval_calls}</dd>
          </div>
        </dl>
      )}
      <Sources sources={d.sources} />
      {!blind && <Trace trace={d.trace} />}
    </>
  );
}
