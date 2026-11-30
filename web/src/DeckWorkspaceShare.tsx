import { useEffect, useRef, useState } from "react";
import { api } from "./api";

export function DeckWorkspaceShare({ deckId, dirty }: { deckId: string; dirty: boolean }) {
  const [active, setActive] = useState<boolean>();
  const [path, setPath] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const pending = useRef(false);
  const address = path ? new URL(path, window.location.origin).href : "";
  useEffect(() => {
    const controller = new AbortController();
    void api.deckShare(deckId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setActive(result.active);
    }).catch((caught) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : "Could not read sharing status.");
    });
    return () => controller.abort();
  }, [deckId]);

  async function update(enabled: boolean) {
    if (pending.current || (enabled && dirty)) return;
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

  return <details className="deck-workspace-sharing">
    <summary>Share saved revision{active !== undefined && <span>{active ? "Link active" : "Private link off"}</span>}</summary>
    <p>The link grants read-only access to this saved revision. Archiving the revision disables its link.</p>
    {dirty && <p>Save your changes before creating a link for a new revision.</p>}
    <div className="deck-workspace-tools">
      <button type="button" className="secondary-button" disabled={dirty || working || active === undefined}
        onClick={() => void update(true)}>{active ? "Rotate share link" : "Create share link"}</button>
      {active && <button type="button" className="secondary-button" disabled={working}
        onClick={() => void update(false)}>Revoke link</button>}
    </div>
    {address && <div className="deck-share-address">
      <label>Read-only URL<input value={address} readOnly onFocus={(event) => event.currentTarget.select()} /></label>
      <a href={path} target="_blank" rel="noreferrer">Open read-only deck</a>
    </div>}
    {error && <p role="alert">{error}</p>}
    {status && <p role="status">{status}</p>}
  </details>;
}
