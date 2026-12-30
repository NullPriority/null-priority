import { useEffect, useState } from "react";
import { ApiError, request } from "../../api";
import { admin, send } from "../types";
import { worlds, worldIds } from "../../tabletop/scene/worlds";
import styles from "./animationLab.module.css";

type Note = {scene_id: string; text: string; map: string; view: string; revision: number; updated_at: string};
type Draft = Pick<Note, "text" | "revision">;
const endpoint = admin + "/animations/notes";

function exportNotes(notes: Note[]) {
  const link = document.createElement("a");
  const blob = new Blob([JSON.stringify({notes}, null, 2)], {type: "application/json"});
  link.href = URL.createObjectURL(blob);
  link.download = "animation-notes.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export default function Notes({ id, title, map, view, refreshAccess, onSavedIds }: {
  id: string; title: string; map: string; view: string; refreshAccess: () => void;
  onSavedIds: (ids: ReadonlySet<string>) => void;
}) {
  const [notes, setNotes] = useState<Record<string, Note>>({});
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [load, setLoad] = useState(0);
  const [status, setStatus] = useState<"loading" | "ready" | "failed">("loading");
  const [saving, setSaving] = useState("");
  const [failed, setFailed] = useState("");
  const [conflict, setConflict] = useState("");
  const row = notes[id];
  const revision = row?.revision ?? 0;
  const draft = drafts[id];
  const stale = draft && draft.revision !== revision;
  const exported = Object.values(notes).filter(n => n.text.trim());
  const savedMap = worldIds.find(key => key === row?.map);
  const savedView = row?.view === "spectator" ? "Spectator" : row?.view.replace(/^pilot:/, "Seat ");
  useEffect(() => {
    onSavedIds(new Set(Object.values(notes).filter(n => n.text.trim()).map(n => n.scene_id)));
  }, [notes, onSavedIds]);

  useEffect(() => {
    const controller = new AbortController();
    setStatus("loading");
    void request<{notes: Note[]}>(endpoint, { signal: controller.signal, cache: "no-store" }).then(result => {
      if (controller.signal.aborted) return;
      setNotes(Object.fromEntries(result.notes.map(n => [n.scene_id, n])));
      setStatus("ready");
      setConflict("");
    }).catch(error => {
      if (controller.signal.aborted) return;
      setStatus("failed");
      if (error instanceof ApiError && [401, 403].includes(error.status)) refreshAccess();
    });
    return () => controller.abort();
  }, [load, refreshAccess]);

  useEffect(() => {
    if (!Object.keys(drafts).length) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [drafts]);

  function change(text: string, base = draft?.revision ?? revision) {
    setFailed("");
    setDrafts(current => {
      const next = { ...current };
      if (text === (row?.text ?? "")) delete next[id];
      else next[id] = {text, revision: base};
      return next;
    });
  }
  async function save() {
    if (!draft || saving || stale || conflict === id) return;
    setSaving(id);
    setFailed("");
    try {
      const saved = await send<Note>(endpoint, "PUT", {scene_id: id, ...draft, map, view});
      setNotes(old => ({ ...old, [id]: saved }));
      setDrafts(old => {
        const next = { ...old };
        delete next[id];
        return next;
      });
    } catch (error) {
      if (error instanceof ApiError && [401, 403].includes(error.status)) refreshAccess();
      else if (error instanceof ApiError && error.status === 409) {
        setConflict(id);
        setLoad(n => n + 1);
      } else setFailed(id);
    } finally { setSaving(""); }
  }

  return <div className={styles.notes}>
    <div className={styles.noteHeading}>
      <label htmlFor="animation-note">Shared notes · {title}</label>
      <button disabled={!exported.length || status !== "ready"} onClick={() => exportNotes(exported)}>
        Export saved notes ({exported.length})
      </button>
    </div>
    <textarea id="animation-note" maxLength={4000} rows={3} value={draft?.text ?? row?.text ?? ""}
      placeholder="What should change in the motion or sound?"
      disabled={status !== "ready" || saving === id} onChange={e => change(e.target.value)} />
    {status === "failed" && <p role="alert">Notes unavailable. <button onClick={() => setLoad(n => n + 1)}>Retry</button></p>}
    {failed === id && <p role="alert">Save failed. Your draft is still here.</p>}
    {status === "ready" && stale && <div role="alert">Another admin updated this note. The latest version reads
      <blockquote>{row?.text || "(cleared)"}</blockquote>
      <button onClick={() => change(row?.text ?? "")}>Use saved version</button>{" "}
      <button onClick={() => change(draft.text, revision)}>Keep my draft</button>
    </div>}
    <div className={styles.noteHeading}>
      <button className={styles.primary} onClick={save}
        disabled={!draft || !!saving || !!stale || conflict === id || status !== "ready"}>
        {saving === id ? "Saving…" : "Save note"}
      </button>
      <small role="status">{status === "loading" ? "Loading notes…" : draft ? "Unsaved draft" : row ?
        "Saved · " + (savedMap ? worlds[savedMap].name : row.map) + " · " + savedView + " · " + new Date(row.updated_at).toLocaleString() : "No saved note"}
        {Object.keys(drafts).length > Number(!!draft) && " · Other scenes have unsaved drafts"}
      </small>
    </div>
  </div>;
}
