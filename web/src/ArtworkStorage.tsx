import { useEffect, useState } from "react";
import { downloadDeckArtworkArchive, request } from "./api";

type UnusedCandidate = {
  id: string; oracle: string; face: number; status: "ready" | "failed";
  display_name?: string; kept: number; expires_at: number | null;
};
type Storage = { retention_days: number; unused: UnusedCandidate[] };

export function ArtworkStorage({ path, revision, disabled, label, onRemoved, onPreview }: {
  path: string; revision: string; disabled: boolean;
  label: (candidate: UnusedCandidate) => string;
  onRemoved: () => Promise<void>;
  onPreview: (candidate: UnusedCandidate) => void;
}) {
  const endpoint = path + "/storage";
  const [expanded, setExpanded] = useState(false);
  const [storage, setStorage] = useState<Storage>();
  const [chosen, setChosen] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    if (!expanded) return;
    const controller = new AbortController();
    setStorage(undefined);
    setChosen([]);
    setConfirm(false);
    setProblem("");
    void request<Storage>(endpoint, { cache: "no-store", signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) setStorage(result);
    }).catch((error) => {
      if (!controller.signal.aborted) setProblem(error instanceof Error ? error.message : "Could not read artwork storage.");
    });
    return () => controller.abort();
  }, [endpoint, expanded, revision]);

  async function perform(action: () => Promise<void>) {
    if (busy || disabled) return;
    setBusy(true);
    setProblem("");
    setStatus("");
    try { await action(); }
    catch (error) { setProblem(error instanceof Error ? error.message : "Could not change artwork storage."); }
    finally { setBusy(false); }
  }

  async function refresh() {
    const next = await request<Storage>(endpoint, { cache: "no-store" });
    setStorage(next);
    setChosen([]);
    setConfirm(false);
  }

  async function keep(row: UnusedCandidate) {
    await request(endpoint + "/candidates/" + row.id, { method: "PUT", body: JSON.stringify({
      deck_revision: revision, keep: !row.kept,
    }) });
    await refresh();
  }

  async function remove() {
    const result = await request<{ removed: number }>(endpoint + "/remove-unused", { method: "POST",
      body: JSON.stringify({ deck_revision: revision, candidates: chosen }) });
    await refresh();
    await onRemoved();
    setStatus(result.removed + (result.removed === 1 ? " unused candidate removed." : " unused candidates removed."));
  }

  return <details className="artwork-storage" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Manage artwork storage</summary>
    {expanded && <>
      <p>Unused, unapproved candidates become eligible for cleanup after {storage?.retention_days ?? 90} days.
        Keep a candidate to protect it. Artwork in any saved revision, approved candidates, and active batch work are retained.</p>
      <button type="button" className="secondary-button" disabled={busy || disabled}
        onClick={() => void perform(() => downloadDeckArtworkArchive(endpoint + "/archive"))}>Download this deck’s artwork folder</button>
      <small>The archive groups images and their manifest by owner and deck.</small>
      {problem && <p role="alert">{problem}</p>}
      {status && <p role="status">{status}</p>}
      {!storage && !problem && <p role="status">Checking unused artwork…</p>}
      {storage && (storage.unused.length ? <>
        <ul className="artwork-storage-list">
          {storage.unused.map((row) => <li key={row.id}>
            <label><input type="checkbox" checked={chosen.includes(row.id)} disabled={Boolean(row.kept) || busy || disabled}
              onChange={(event) => {
                const checked = event.currentTarget.checked;
                setChosen((items) => checked ? [...items, row.id] : items.filter((id) => id !== row.id));
                setConfirm(false);
              }} />{row.display_name ?? label(row)}
              <small>{row.kept ? "Kept" : row.expires_at ? "Cleanup from " + new Date(row.expires_at * 1000).toLocaleDateString() : ""}</small>
            </label>
            {row.status === "ready" && <button type="button" className="link-button" disabled={busy || disabled}
              onClick={() => onPreview(row)}>Preview</button>}
            <button type="button" className="link-button" disabled={busy || disabled}
              onClick={() => void perform(() => keep(row))}>{row.kept ? "Resume cleanup" : "Keep"}</button>
          </li>)}
        </ul>
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={busy || disabled || !chosen.length}
            onClick={() => { if (confirm) void perform(remove); else setConfirm(true); }}>
            {confirm ? "Permanently remove selected candidates" : "Remove selected unused artwork"}
          </button>
          {confirm && <button type="button" className="link-button" onClick={() => setConfirm(false)}>Cancel</button>}
        </div>
      </> : <p>No unused artwork candidates.</p>)}
    </>}
  </details>;
}
