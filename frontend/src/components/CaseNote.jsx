// What judges should know about an example: its reference answer, and whether it involves a conflict.
export default function CaseNote({ example }) {
  if (!example) return null;
  const claim = example.kind === "synthetic" ? example.conflict_note.split(" states: ")[1] : "";

  return (
    <aside className={`case case-${example.kind}`}>
      {example.kind === "synthetic" && (
        <div className="case-flag">
          <span className="badge badge-synthetic">Constructed test case</span>
          <p>
            For this question only, a synthetic document was added to the knowledge base to contradict the official
            source. It is not a real university or government document.
          </p>
          {claim && <p className="claim">The constructed document says: “{claim}”</p>}
        </div>
      )}
      {example.kind === "real_conflict" && (
        <div className="case-flag">
          <span className="badge badge-real">Real conflict in the sources</span>
          <p>{example.conflict_note.replace(/^Real conflict within web_pages: /, "")}</p>
        </div>
      )}
      {example.kind === "unanswerable" ? (
        <p className="reference">
          <b>Expected behaviour:</b> the sources do not contain this answer, so the correct response is to say so.
        </p>
      ) : (
        <p className="reference">
          <b>Reference answer:</b> {example.reference_answer}{" "}
          {example.source_url && (
            <a href={example.source_url} target="_blank" rel="noreferrer">Official source ↗</a>
          )}
        </p>
      )}
    </aside>
  );
}
