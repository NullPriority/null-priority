import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { savedDeckPath } from "./lobbyRoutes";

function revisionAddress(fragment: string) {
  const url = new URL(window.location.pathname, window.location.origin);
  url.hash = fragment;
  return url.href;
}

export function DeckWorkspaceShare({ deckId, archived, publicDeck, revision }: {
  deckId: string; archived: boolean; publicDeck: boolean; revision?: number;
}) {
  const [opened, setOpened] = useState(false);
  const [counts, setCounts] = useState<{ followers: number; viewers: number }>();
  const [active, setActive] = useState<boolean>();
  const [path, setPath] = useState("");
  const [copyFallback, setCopyFallback] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const pending = useRef(false);
  const address = path ? new URL(path, window.location.origin).href : "";

  useEffect(() => {
    if (!opened || archived || active !== undefined) return;
    const controller = new AbortController();
    void api.deckShare(deckId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setActive(result.active);
    }).catch((caught) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : "Could not read sharing status.");
    });
    return () => controller.abort();
  }, [deckId, archived, opened, active]);

  useEffect(() => {
    if (!publicDeck || archived) return;
    const controller = new AbortController();
    void api.publicDeck(deckId, controller.signal).then((detail) => {
      if (!controller.signal.aborted && detail.deck && detail.is_owner && typeof detail.viewer_count === "number") {
        setCounts({ followers: detail.follower_count, viewers: detail.viewer_count });
      }
    }).catch(() => {});
    return () => controller.abort();
  }, [deckId, publicDeck, archived]);

  async function copy(value: string, success: string) {
    setCopyFallback("");
    setStatus("");
    try {
      await navigator.clipboard.writeText(value);
      setStatus(success);
    } catch {
      setCopyFallback(value);
    }
  }

  async function update(enabled: boolean) {
    if (pending.current) return;
    pending.current = true;
    setWorking(true);
    setStatus("");
    setError("");
    try {
      const result = await api.updateDeckShare(deckId, enabled);
      setActive(result.active);
      setPath(result.path ?? "");
      setStatus(result.active ? "Read-only link created." : "Link revoked.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not change deck sharing.");
    } finally {
      pending.current = false;
      setWorking(false);
    }
  }

  return <section className="deck-workspace-sharing" aria-label="Saved deck URL">
    <div className="deck-workspace-tools">
      {revision !== undefined && <small>Saved revision {revision} · {publicDeck ? "Public" : "Private"}</small>}
      <button type="button" className="secondary-button"
        onClick={() => void copy(revisionAddress(savedDeckPath(deckId)), "Saved deck URL copied.")}>{revision !== undefined && !publicDeck ? "Copy owner URL" : "Copy deck URL"}</button>
      {!archived && <button type="button" className="link-button" aria-expanded={opened}
        onClick={() => setOpened(!opened)}>Share saved revision</button>}
    </div>
    {publicDeck && !archived && counts && <p>{counts.followers} {counts.followers === 1 ? "follower" : "followers"}
      {" · "}{counts.viewers} unique {counts.viewers === 1 ? "viewer" : "viewers"}</p>}
    {opened && !archived && <div className="deck-share-settings">
      <p>Anyone with a read-only link can view this saved card list while the revision is active.</p>
      <div className="deck-workspace-tools">
        <button type="button" className="secondary-button" disabled={working || active === undefined}
          onClick={() => void update(true)}>{active ? "Rotate share link" : "Create share link"}</button>
        {active && <button type="button" className="secondary-button" disabled={working}
          onClick={() => void update(false)}>Revoke link</button>}
      </div>
      {address && <div className="deck-share-address">
        <label>Read-only URL<input value={address} readOnly onFocus={(event) => event.currentTarget.select()} /></label>
        <div className="deck-workspace-tools">
          <button type="button" className="secondary-button" onClick={() => void copy(address, "Read-only URL copied.")}>Copy share URL</button>
          <a href={path} target="_blank" rel="noreferrer">Open read-only deck</a>
        </div>
      </div>}
    </div>}
    {copyFallback && <label className="deck-share-address">Copy this URL manually
      <input value={copyFallback} readOnly onFocus={(event) => event.currentTarget.select()} />
    </label>}
    {error && <p role="alert">{error}</p>}
    {status && <p role="status">{status}</p>}
  </section>;
}
