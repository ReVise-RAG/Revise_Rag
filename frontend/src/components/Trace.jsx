import { describeStep } from "../format.js";

export default function Trace({ trace }) {
  return (
    <div className="trace">
      <h3>How it reached this answer</h3>
      <ol>
        {trace.map((t, i) => {
          const s = describeStep(t);
          return (
            <li key={i} className={`step tone-${s.tone}`} style={{ animationDelay: `${i * 90}ms` }}>
              <span className="dot" aria-hidden="true" />
              <div>
                <b>{s.title}</b>
                {s.note && <span className="note">{s.note}</span>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
