import { familyNames } from "./interactionAuditData";
import { issueTypes, statuses, type Status, type useReview } from "./interactionReview";
import styles from "./interactionAudit.module.css";

export function InteractionFeedback({ review, categories, select, copy, close, restore }: {
  review: ReturnType<typeof useReview>; categories: string[];
  select: (id:string) => void; copy: () => void; close: () => void;
  restore: (reference:string, category:string) => void;
}) {
  const { current, update, records } = review;
  const all = Object.values(records);
  const contexts = all.filter(item => item.scenario === current.scenario);
  const scoped = all.filter(item => item.category === current.category);
  return <div className={styles.feedback}>
    <button onClick={close}>← Scenario list</button>
    <label>Category<select aria-label="Category" value={current.category} onChange={e => select(e.target.value)}>
      {categories.map(id => <option key={id} value={id}>{id} · {familyNames.get(id) ?? "Other"}</option>)}
    </select></label>
    <label>Review status<select aria-label="Review status" value={current.status} onChange={e => update({status:e.target.value as Status})}>
      {statuses.map(status => <option key={status}>{status}</option>)}
    </select></label>
    <label>Issue type<select aria-label="Issue type" value={current.issueType} onChange={e => update({issueType:e.target.value})}>
      {issueTypes.map(type => <option key={type}>{type}</option>)}
    </select></label>
    <label>Issue notes<textarea rows={5} value={current.note} placeholder="What happened? What did you expect?"
      onChange={e => update({note:e.target.value})} /></label>
    <span>{review.persistent ? "Saved in this browser. Links omit feedback." : "Tab only. Export before leaving."}</span>
    <button onClick={copy}>Copy issue</button>
    {contexts.length > 0 && <label>Saved contexts<select aria-label="Saved contexts" value={contexts.findIndex(item =>
      item.reference === current.reference && item.category === current.category)} onChange={e => {
        const item = contexts[Number(e.target.value)];
        if (item) restore(item.reference, item.category);
      }}>
      <option value={-1} disabled>Open saved feedback…</option>
      {contexts.map((entry, i) => {
        const query = new URLSearchParams(entry.reference.slice(1));
        query.delete("id");
        return <option key={i} value={i}>{entry.category} · {entry.status} · {query.toString() || "Default"}</option>;
      })}
    </select></label>}
    <hr/>
    <strong>Collect feedback</strong>
    <button disabled={!scoped.length} onClick={() => review.download(current.category)}>Export {current.category} ({scoped.length})</button>
    <button disabled={!all.length} onClick={() => review.download()}>Export all ({all.length})</button>
    {review.connect && <><button onClick={review.syncing ? review.stop : review.connect}>
      {review.syncing ? "Stop file sync" : "Choose folder to sync"}</button>
      <span>Creates a new JSON file with all categories, updated until this page closes or you stop sync.</span></>}
    <span role="status">{review.fileStatus}</span>
  </div>;
}
