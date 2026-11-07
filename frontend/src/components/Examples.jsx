import { useEffect, useState } from "react";

const NOTES = {
  real_conflict: "These questions touch real disagreements between the scraped sources, such as an outdated page.",
  synthetic:
    "Each of these comes with a constructed document that contradicts the official source, added only for that question, to test whether a system notices.",
  unanswerable: "The sources do not contain these answers. The right response is to say so.",
};

export default function Examples({ catalog, activeId, onPick, disabled }) {
  const [tab, setTab] = useState(catalog.groups[0].key);
  const group = catalog.groups.find((g) => g.key === tab) ?? catalog.groups[0];

  // follow the example being compared (for instance one opened from a link) to its tab
  useEffect(() => {
    const home = catalog.groups.find((g) => g.items.some((e) => e.id === activeId));
    if (home) setTab(home.key);
  }, [activeId, catalog]);

  return (
    <section className="examples" aria-label="Example questions">
      <div className="tabs" role="tablist">
        {catalog.groups.map((g) => (
          <button
            key={g.key}
            role="tab"
            aria-selected={g.key === group.key}
            className={`tab ${g.key === group.key ? "active" : ""}`}
            onClick={() => setTab(g.key)}
          >
            {g.label}
            <span className="count">{g.items.length}</span>
          </button>
        ))}
      </div>
      {NOTES[group.key] && <p className="tab-note">{NOTES[group.key]}</p>}
      <div className="chips" role="tabpanel">
        {group.items.map((e) => (
          <button
            key={e.id}
            className={`chip ${e.id === activeId ? "active" : ""}`}
            disabled={disabled}
            onClick={() => onPick(e)}
            title={e.question}
          >
            <span className="chip-id">{e.id}</span>
            <span className="chip-text">{e.question}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
