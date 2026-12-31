import { OpeningSurface } from "./gameSession/TableOpening";

export function TableLoading({ connection, notice, onExit, tabletop }: {
  tabletop?: boolean;
  connection: string;
  notice: string;
  onExit: () => void;
}) {
  if (connection === "STOPPED") return <main className="loading-screen">
    <div className="error-banner" role="alert">{notice || "This match is unavailable."}</div>
    <button type="button" onClick={onExit}>Return to lobby</button>
  </main>;
  if (connection === "REWIND_WAITING" || connection === "DELAYED_WAITING") return <main className="loading-screen">
    <div className="spinner" /><p role="status">{connection === "REWIND_WAITING"
      ? "Verifying the saved match and restoring the rewind point." : "Waiting for the delayed spectator view."}</p>
    <button type="button" onClick={onExit}>Return to lobby</button>
  </main>;
  if (tabletop) return <OpeningSurface progress={notice || "Connecting to the table…"} onExit={onExit} />;
  return <main className="loading-screen"><div className="spinner" /><p role="status">Opening your table…</p>{notice && <div className="error-banner">{notice}</div>}</main>;
}
