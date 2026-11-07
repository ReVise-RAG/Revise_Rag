import { shortTitle } from "../format.js";

export default function Sources({ sources }) {
  if (!sources?.length) return null;
  return (
    <details className="sources">
      <summary>Evidence passages ({sources.length})</summary>
      <ol>
        {sources.map((s, i) => (
          <li key={i} className={s.synthetic ? "synthetic" : ""}>
            <div className="source-head">
              <code>{s.doc_id}</code>
              {s.synthetic ? (
                <span className="badge badge-synthetic">Constructed test document, not a real source</span>
              ) : (
                /^https?:\/\//.test(s.url ?? "") && (
                  <a href={s.url} target="_blank" rel="noreferrer">
                    {shortTitle(s.title) || "Open source"} ↗
                  </a>
                )
              )}
            </div>
            <p>{s.text}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}
