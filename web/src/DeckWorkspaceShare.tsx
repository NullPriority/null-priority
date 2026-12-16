import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { savedDeckPath } from "./lobbyRoutes";

function revisionAddress(fragment: string) {
  const url = new URL(window.location.pathname, window.location.origin);
  url.hash = fragment;
  return url.href;
}

export function DeckWorkspaceShare({ deckId, archived, publicDeck, revision, visible }: {
  deckId: string; archived: boolean; publicDeck: boolean; revision?: number; visible: boolean;
}) {
  const [active, setActive] = useState<boolean>();
  const [retry, setRetry] = useState(0);
  const [path, setPath] = useState("");
  const [copyFallback, setCopyFallback] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const pending = useRef(false);
  const address = path ? new URL(path, window.location.origin).href : "";

  useEffect(() => {
    if (!visible || archived || active !== undefined) return;
    const controller = new AbortController();
    setError("");
    void api.deckShare(deckId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setActive(result.active);
    }).catch((caught) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : "Could not read sharing status.");
    });
    return () => controller.abort();
  }, [deckId, archived, visible, active, retry]);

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
    <h3>Share saved revision</h3>
    <div className="deck-workspace-tools">
      {revision !== undefined && <small>Saved revision {revision} · {publicDeck ? "Public" : "Private"}</small>}
      <button type="button" className="secondary-button"
        onClick={() => void copy(revisionAddress(savedDeckPath(deckId)), "Saved deck URL copied.")}>{!publicDeck ? "Copy owner URL" : "Copy deck URL"}</button>
    </div>
    {!archived && <div className="deck-share-settings">
      <p>Anyone with a read-only link can view this saved list and its selected artwork.
        {active && " Rotating the link disables the previous one."}</p>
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
    {error && <p role="alert">{error}
      {active === undefined && <button type="button" className="link-button" onClick={() => setRetry(n => n + 1)}>Retry</button>}
    </p>}
    {status && <p role="status">{status}</p>}
  </section>;
}
