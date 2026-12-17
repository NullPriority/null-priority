import { ServiceNotices } from "./ServiceNotices";
import { useEffect, useState } from "react";
import { api, type SystemStatus } from "./api";
import { BuildIdentity } from "./GameMenu";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";

export function SetupScreen({ initial, onReady, meridian = false }: { initial: SystemStatus; onReady: () => void; meridian?: boolean }) {
  const [status, setStatus] = useState(initial);
  const [disconnected, setDisconnected] = useState(false);

  useEffect(() => {
    let stopped = false;
    const poll = async () => {
      try {
        const next = await api.system();
        if (stopped) return;
        setDisconnected(false);
        setStatus(next);
        if (next.card_data.ready) onReady();
      } catch {
        if (!stopped) setDisconnected(true);
      }
    };
    const timer = window.setInterval(poll, 1000);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [onReady]);

  const data = status.card_data;
  const stage: Record<string, string> = {
    starting: "Starting the card library",
    checking: "Checking for new card data",
    downloading: "Downloading card data",
    building: "Preparing the local card database",
    error: "Card library needs attention",
  };
  return (
    <main className="setup-shell" data-testid="setup-screen" data-meridian-lobby={meridian || undefined}>
      <section className="setup-card" aria-live="polite">
        {meridian ? <div className="lobby-brand"><img className="meridian-lobby-mark" src={nullMark} alt="" />Null Priority</div>
          : <div className="brand-mark" aria-hidden="true">Q</div>}
        <div>
          <h1>{stage[data.phase] ?? "Preparing the card library"}</h1>
          {data.phase === "error" && <p>{data.automatic_updates
            ? "Ask the host to check the server’s network connection and retry setup."
            : "Ask the host to restore the local card database and restart Null Priority."}</p>}
        </div>
        {meridian && <div className="np-setup-status">
          {disconnected ? <p>Reconnecting to the server…</p> : data.phase !== "error" &&
            <progress aria-label={stage[data.phase] ?? "Preparing the card library"} />}
          {data.phase === "error" && <button type="button" className="secondary-button"
            onClick={() => window.location.reload()}>Check again</button>}
        </div>}
        <dl className="setup-facts">
          <div><dt>Server</dt><dd>{disconnected ? "Reconnecting" : <><span className="status-dot" /> Running</>}</dd></div>
          <div><dt>Card data</dt><dd>{data.phase === "error" ? "Needs attention" : "Setting up"}</dd></div>
        </dl>
        <details><summary>Setup details</summary>
          <p>{data.detail}</p>{data.last_error && data.last_error !== data.detail && <p>{data.last_error}</p>}
          <BuildIdentity system={status} />
        </details>
        <ServiceNotices />
      </section>
    </main>
  );
}
