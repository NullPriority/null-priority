import { type FormEvent, useId, useRef, useState } from "react";
import { api } from "./api";

export function BugReport({ gameId }: { gameId?: string }) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const previousSubmission = useRef<{ id: string; content: string } | null>(null);
  const [reportId, setReportId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");

  function open() {
    if (!reportId || submitted) {
      setReportId(crypto.randomUUID().replaceAll("-", ""));
      previousSubmission.current = null;
      setTitle("");
      setDescription("");
      setSubmitted(false);
    }
    setError("");
    dialog.current?.showModal();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !reportId) return;
    setBusy(true);
    setError("");
    const details = {
      title: title.trim(), description: description.trim(), client_build: __QUORUNE_CLIENT_BUILD__,
      ...(gameId ? { game_id: gameId } : {}),
    };
    const content = JSON.stringify(details);
    const previous = previousSubmission.current;
    const id = previous && previous.content !== content
      ? crypto.randomUUID().replaceAll("-", "")
      : previous?.id ?? reportId;
    previousSubmission.current = { id, content };
    try {
      await api.reportBug({ report_id: id, ...details });
      setSubmitted(true);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not queue your report.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <button type="button" className="secondary-button" onClick={open}>Report a bug</button>
    <dialog ref={dialog} className="choice-dialog table-form-dialog" aria-labelledby={titleId}>
      <header><h2 id={titleId}>Report a bug</h2></header>
      {submitted ? <>
        <p role="status">{gameId ? "Report queued for publication after the match." : "Report queued for publication."}</p>
        <button type="button" onClick={() => dialog.current?.close()}>Done</button>
      </> : <form onSubmit={(event) => void submit(event)}>
        <p>{gameId ? "Your report, match details and up to 16 recent public actions will be posted to GitHub after the match ends. Leave private information out of your description."
          : "Your report will be public on GitHub."}</p>
        <label>Title<input value={title} onChange={(event) => setTitle(event.target.value)}
          minLength={3} maxLength={100} required /></label>
        <label>What happened<textarea value={description} onChange={(event) => setDescription(event.target.value)}
          rows={5} minLength={5} maxLength={3000} required /></label>
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="button" className="secondary-button" disabled={busy} onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit" disabled={busy}>{busy ? "Queuing…" : "Queue report"}</button>
        </footer>
      </form>}
    </dialog>
  </>;
}
