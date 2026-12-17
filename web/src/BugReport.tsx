import { useId, useRef, useState, type FormEvent } from "react";
import { api, type GameLifecycle } from "./api";
import { parseLobbyRoute } from "./lobbyRoutes";
import "./bug-report.css";

type ReportProps = { gameId?: string; roomId?: string; lifecycle?: GameLifecycle | null; host?: boolean };
const empty = { title: "", description: "", steps: "", expected: "", frequency: "" };
const newId = () => crypto.randomUUID().replaceAll("-", "");

function screenContext({ gameId, roomId, lifecycle, host }: ReportProps) {
  const route = parseLobbyRoute(window.location.hash);
  const section = gameId ? "game" : roomId ? "room" : window.location.pathname === "/artwork/templates/" ? "gallery" : route.kind;
  // Never include the URL, route arguments, form values, DOM text or raw lifecycle.
  const artwork = document.querySelector<HTMLElement>("[data-artwork-view]")?.dataset.artworkView;
  const view = gameId ? lifecycle?.spectator ? "spectator" : lifecycle?.practice?.lesson ? "tutorial"
    : lifecycle?.practice ? "practice" : "match"
    : roomId ? host ? "host" : "player"
    : route.kind === "administration" ? route.section
    : route.kind === "tutorials" ? route.course
    : route.kind === "deck-artwork" ? ["cards", "runs", "advanced", "upload"].find(key => key === artwork)
    : route.kind === "deck" || route.kind === "new-deck" ? document.querySelector(".visual-deck-editor") ? "visual" : "transfer"
    : route.kind === "profile" && document.querySelector(".profile-deck-defaults[open]") ? "style"
    : route.kind === "profile" && document.querySelector(".table-settings[open]") ? "settings" : undefined;
  return {
    section, view,
    display: document.querySelector("[data-meridian-lobby], .game-shell[data-tabletop]") ? "tabletop" : "classic",
    viewport: window.innerWidth < 600 ? "phone" : window.innerWidth < 1024 ? "tablet" : "desktop",
    observed_at: new Date().toISOString(),
    ...(gameId && lifecycle?.game_id === gameId && {
      revision: lifecycle.state_revision, command_count: lifecycle.commands, turn: lifecycle.turn_sequence,
    }),
  };
}

export function BugReport(props: ReportProps) {
  const { gameId, roomId } = props;
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const previousSubmission = useRef<{ id: string; content: string } | null>(null);
  const [reportId, setReportId] = useState("");
  const [fields, setFields] = useState(empty);
  const [context, setContext] = useState<ReturnType<typeof screenContext>>();
  const [guided, setGuided] = useState(true);
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const description = [fields.description.trim(), ...(guided ? [
    fields.steps.trim() && "Steps to reproduce\n" + fields.steps.trim(),
    fields.expected.trim() && "Expected result\n" + fields.expected.trim(),
    fields.frequency && "Frequency · " + fields.frequency,
  ] : [])].filter(Boolean).join("\n\n");
  const remaining = 3000 - description.length;

  function open() {
    const next = screenContext(props);
    if (!reportId || submitted || next.section !== context?.section || next.view !== context?.view) {
      setReportId(newId());
      previousSubmission.current = null;
      setFields(empty);
      setContext(next);
      setSubmitted(false);
    }
    setError("");
    dialog.current?.showModal();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !reportId || remaining < 0) return;
    if (fields.title.trim().length < 3 || fields.description.trim().length < 5) {
      setError("Add a title and describe what happened.");
      return;
    }
    setBusy(true);
    setError("");
    const details = {
      title: fields.title.trim(), description, client_build: __QUORUNE_CLIENT_BUILD__, context,
      ...(gameId ? { game_id: gameId } : roomId ? { room_id: roomId } : {}),
    };
    const content = JSON.stringify(details);
    const previous = previousSubmission.current;
    const id = previous && previous.content !== content ? newId() : previous?.id ?? reportId;
    previousSubmission.current = { id, content };
    setReportId(id);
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
    <dialog ref={dialog} className="report-dialog" aria-labelledby={titleId}
      onPointerDown={event => event.stopPropagation()} onFocus={event => event.stopPropagation()}
      onKeyDown={event => event.stopPropagation()} onCancel={event => { if (busy) event.preventDefault(); }}>
      <h2 id={titleId}>Report a bug</h2>
      {submitted ? <>
        <p role="status">{gameId ? "Report queued for publication after the match." : "Report queued for publication."}</p>
        <p>Reference <code>{reportId}</code></p>
        <button type="button" onClick={() => dialog.current?.close()}>Done</button>
      </> : <form onSubmit={event => void submit(event)}>
        <div className="report-mode" role="group" aria-label="Report format">
          <button type="button" aria-pressed={guided} onClick={() => setGuided(true)}>Guided</button>
          <button type="button" aria-pressed={!guided} onClick={() => setGuided(false)}>Freeform</button>
        </div>
        <p><strong>Public on GitHub{gameId ? " after this match" : ""}.</strong> Leave out personal information, invites, chat and private cards.</p>
        <label>Title<input value={fields.title} onChange={event => setFields({ ...fields, title: event.target.value })}
          minLength={3} maxLength={100} placeholder="Short summary" required /></label>
        <label>What happened<textarea value={fields.description} onChange={event => setFields({ ...fields, description: event.target.value })}
          rows={guided ? 3 : 6} minLength={5} maxLength={3000} placeholder="Describe what you saw." required /></label>
        {guided && <fieldset>
          <legend>Optional details</legend>
          <label>Steps to reproduce<textarea rows={2} maxLength={1500} value={fields.steps}
            placeholder="What did you try just before this happened?"
            onChange={event => setFields({ ...fields, steps: event.target.value })} /></label>
          <label>Expected result<textarea rows={2} maxLength={1000} value={fields.expected}
            onChange={event => setFields({ ...fields, expected: event.target.value })} /></label>
          <label>How often?<select value={fields.frequency} onChange={event => setFields({ ...fields, frequency: event.target.value })}>
            <option value="">Not sure</option><option>Once</option><option>Sometimes</option><option>Every time</option>
          </select></label>
        </fieldset>}
        {context && <section className="report-disclosure" aria-label="Public information">
          <strong className="report-location">{[context.section, context.view].filter(Boolean).join(" / ")} · {context.viewport}</strong>
          <p>Includes the report reference, time, display mode and build versions.
            {gameId && " Also includes the match phase, seat, turn, revision, command count and up to 16 public action codes."}
            {(gameId || roomId) && " Match and room IDs stay on the server."}</p>
          <details onToggle={event => {
            const panel = dialog.current;
            if (event.currentTarget.open && panel) panel.scrollTop = panel.scrollHeight;
          }}><summary>Preview public report</summary>
            <strong>{fields.title.trim() || "Untitled"}</strong>
            <p className="report-copy">{description || "Your description will appear here."}</p>
            <small>{context.observed_at} · {context.display} · {__QUORUNE_CLIENT_BUILD__}</small>
            {gameId && context.turn !== undefined && <p>Turn {context.turn} · Revision {context.revision} · {context.command_count} commands</p>}
            <p>The server adds its build and receipt time{gameId && " and the public match details above"} when you submit.</p>
          </details>
        </section>}
        {remaining < 0 && <p role="alert">Shorten the report by {-remaining} characters.</p>}
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="button" className="secondary-button" disabled={busy} onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit" disabled={busy || remaining < 0}>{busy ? "Queuing…" : "Queue report"}</button>
        </footer>
      </form>}
    </dialog>
  </>;
}
