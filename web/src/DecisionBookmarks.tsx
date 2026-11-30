import { useEffect, useRef, useState } from "react";
import { request } from "./api";

type DecisionBookmark = {
  id: string;
  seat: string;
  state_revision: number;
  label: string;
  created_at: string;
};

export function DecisionBookmarkAction({ gameId, decisionId, revision }: {
  gameId: string; decisionId: string; revision: number;
}) {
  const [open, setOpen] = useState(false);
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  async function save() {
    if (pending.current || !label.trim()) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setProblem("");
    try {
      await request(`/api/v1/games/${encodeURIComponent(gameId)}/decision-bookmarks`, {
        method: "POST", signal: controller.signal,
        body: JSON.stringify({ decision_id: decisionId, expected_view_revision: revision, label: label.trim() }),
      });
      if (!controller.signal.aborted) {
        setLabel("");
        setOpen(false);
        setSaved(true);
      }
    } catch (error) {
      if (!controller.signal.aborted) setProblem(error instanceof Error ? error.message : "Couldn’t save the bookmark.");
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  if (saved) return <p role="status">Bookmark saved.</p>;
  if (!open) return <button type="button" className="secondary-button" onClick={() => setOpen(true)}>Bookmark decision</button>;
  return <form onSubmit={(event) => { event.preventDefault(); void save(); }}>
    <label>Private label
      <input autoFocus value={label} maxLength={80} required disabled={busy}
        onChange={(event) => setLabel(event.target.value)} />
    </label>
    <div className="community-table-actions">
      <button type="submit" className="secondary-button" disabled={busy || !label.trim()}>
        {busy ? "Saving…" : "Save bookmark"}
      </button>
      <button type="button" className="quiet-button" disabled={busy} onClick={() => {
        setOpen(false);
        setLabel("");
        setProblem("");
      }}>Cancel</button>
    </div>
    {problem && <p role="alert">{problem}</p>}
  </form>;
}

export function DecisionBookmarkHistory() {
  const [bookmarks, setBookmarks] = useState<DecisionBookmark[]>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void request<{ bookmarks: DecisionBookmark[] }>("/api/v1/me/decision-bookmarks", {
      signal: controller.signal, cache: "no-store",
    }).then(({ bookmarks: items }) => {
      if (!controller.signal.aborted) setBookmarks(items);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load decision bookmarks.");
    });
    return () => controller.abort();
  }, []);

  return <section aria-labelledby="decision-bookmarks-heading">
    <h3 id="decision-bookmarks-heading">Recent decision bookmarks</h3>
    {problem && <p role="alert">{problem}</p>}
    {!problem && !bookmarks && <p role="status">Loading decision bookmarks…</p>}
    {bookmarks?.length === 0 && <p>No decisions bookmarked yet.</p>}
    {Boolean(bookmarks?.length) && <ul className="profile-recent-list">
      {bookmarks?.map((bookmark) => <li className="profile-recent-entry" key={bookmark.id}>
        <strong>{bookmark.label}</strong>
        <small>Seat {bookmark.seat} · Revision {bookmark.state_revision} · <time dateTime={bookmark.created_at}>
          {new Date(bookmark.created_at).toLocaleString()}
        </time></small>
      </li>)}
    </ul>}
  </section>;
}
