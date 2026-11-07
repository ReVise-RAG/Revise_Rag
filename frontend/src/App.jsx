import { useEffect, useRef, useState } from "react";
import { getAnswer, getExamples } from "./api.js";
import CaseNote from "./components/CaseNote.jsx";
import Examples from "./components/Examples.jsx";
import RatingPanel from "./components/RatingPanel.jsx";
import SystemPanel from "./components/SystemPanel.jsx";
import Verdict from "./components/Verdict.jsx";

const SYSTEMS = {
  baseline: {
    name: "Hierarchical RAG",
    tag: "Baseline",
    blurb: "Searches the source categories in order and answers from the first one with relevant evidence.",
  },
  revise: {
    name: "ReVise-RAG",
    tag: "Revision-capable",
    blurb: "Answers the same way, then checks its answer against the other source categories and revises it when credible evidence disagrees.",
  },
};
const MODES = [
  { value: "full", label: "Full verifier" },
  { value: "contra_only", label: "Contradiction check only" },
  { value: "sim_only", label: "Similarity only" },
];
const IDLE = { status: "idle" };

export default function App() {
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState("");
  const [question, setQuestion] = useState("");
  const [active, setActive] = useState(null); // the example being compared, if any
  const [asked, setAsked] = useState("");
  const [mode, setMode] = useState("full");
  const [blind, setBlind] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [order, setOrder] = useState(["baseline", "revise"]);
  const [results, setResults] = useState({ baseline: IDLE, revise: IDLE });
  const runId = useRef(0);
  const opened = useRef(false);

  const busy = Object.values(results).some((r) => r.status === "loading");
  const bothDone = results.baseline.status === "done" && results.revise.status === "done";
  const hidden = blind && !revealed;

  useEffect(() => {
    getExamples().then(setCatalog).catch((e) => setCatalogError(e.message));
  }, []);

  // ?example=Q192 or ?q=... opens straight into a comparison, and &blind=1 starts in blind mode,
  // so judges can be sent a link to one case
  useEffect(() => {
    if (!catalog || opened.current) return;
    opened.current = true;
    const params = new URLSearchParams(window.location.search);
    const startBlind = params.get("blind") === "1";
    if (startBlind) setBlind(true);
    const example = catalog.groups.flatMap((g) => g.items).find((e) => e.id === params.get("example"));
    if (example) pick(example, startBlind);
    else if (params.get("q")) compare(params.get("q"), null, startBlind);
  }, [catalog]); // eslint-disable-line react-hooks/exhaustive-deps

  async function compare(text, example, blindRun = blind) {
    const q = text.trim();
    if (!q) return;
    const id = ++runId.current;
    setAsked(q);
    setActive(example);
    setRevealed(false);
    setOrder(blindRun && Math.random() < 0.5 ? ["revise", "baseline"] : ["baseline", "revise"]);
    setResults({ baseline: { status: "loading" }, revise: { status: "loading" } });
    // the baseline first, so its (faster) answer shows while ReVise-RAG is still checking
    for (const system of ["baseline", "revise"]) {
      if (runId.current !== id) return;
      try {
        const data = await getAnswer({ system, question: q, mode, caseId: example?.id });
        if (runId.current === id) setResults((r) => ({ ...r, [system]: { status: "done", data } }));
      } catch (e) {
        if (runId.current === id) setResults((r) => ({ ...r, [system]: { status: "error", error: e.message } }));
      }
    }
  }

  function pick(example, blindRun = blind) {
    setQuestion(example.question);
    compare(example.question, example, blindRun);
  }

  function onSubmit(e) {
    e.preventDefault();
    // an edited question is a new question: the example's constructed document is not used for it
    compare(question, active && question.trim() === active.question ? active : null);
  }

  function toggleBlind(on) {
    setBlind(on);
    setRevealed(false);
    if (!on) setOrder(["baseline", "revise"]);
  }

  const names = hidden
    ? Object.fromEntries(order.map((s, i) => [s, `System ${"AB"[i]}`]))
    : { baseline: SYSTEMS.baseline.name, revise: SYSTEMS.revise.name };

  return (
    <div className="wrap">
      <header className="top">
        <div className="brand">
          <span className="mark">ReVise-RAG</span>
          <span className="tagline">side-by-side with a standard hierarchical RAG</span>
        </div>
        {catalog && (
          <span className="pill" title={`${catalog.model} via ${catalog.provider ?? "OpenRouter"}`}>
            Same model and documents for both · {catalog.model.split("/").pop()}
          </span>
        )}
      </header>

      <p className="intro">
        Ask about Macquarie University policies or studying in Australia, or pick an example below. Both systems
        search the same documents with the same language model. ReVise-RAG also checks its answer against the other
        source categories and revises it when credible evidence disagrees.
      </p>

      <form className="ask" onSubmit={onSubmit}>
        <label htmlFor="question" className="sr-only">Question</label>
        <input
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. How many hours can a Student visa holder work per fortnight?"
          autoComplete="off"
        />
        <button type="submit" disabled={busy || !question.trim()}>
          {busy ? "Comparing…" : "Compare"}
        </button>
      </form>

      <div className="controls">
        <label className="select">
          <span>ReVise-RAG verifier</span>
          <select value={mode} onChange={(e) => setMode(e.target.value)} disabled={busy}>
            {MODES.map((m) => (
              <option key={m.value} value={m.value}>{m.label}</option>
            ))}
          </select>
        </label>
        <label className="toggle">
          <input type="checkbox" checked={blind} onChange={(e) => toggleBlind(e.target.checked)} disabled={busy} />
          <span className="switch" aria-hidden="true" />
          <span>Blind comparison: hide which system is which until you reveal it</span>
        </label>
      </div>

      {catalogError && (
        <p className="error">Could not load the examples ({catalogError}). Is the Python server running?</p>
      )}
      {catalog && <Examples catalog={catalog} activeId={active?.id} onPick={pick} disabled={busy} />}

      {asked && (
        <section className="result" aria-live="polite">
          <h2 className="asked">{asked}</h2>
          <CaseNote example={active} />
          <Verdict results={results} names={names} hidden={hidden} />
          {hidden && bothDone && (
            <button className="reveal" onClick={() => setRevealed(true)}>Reveal which system is which</button>
          )}
          <div className="lanes">
            {order.map((system) => (
              <SystemPanel
                key={system}
                system={system}
                info={SYSTEMS[system]}
                state={results[system]}
                label={hidden ? names[system] : null}
                mode={system === "revise" && mode !== "full" ? MODES.find((m) => m.value === mode).label : null}
              />
            ))}
          </div>
          {bothDone && (
            <RatingPanel
              key={`${results.baseline.data.run_id}-${results.revise.data.run_id}`}
              results={results}
              order={order}
              names={names}
              hidden={hidden}
              onSaved={() => setRevealed(true)}
            />
          )}
        </section>
      )}

      <footer className="foot">
        Both systems share one retriever (embeddings plus keyword search, re-ranked) and one language model; only
        ReVise-RAG's checking and revision step differs. Constructed test documents are added only for the
        constructed conflict examples, and are always labelled. <a href="/classic">Classic page</a>
      </footer>
    </div>
  );
}
