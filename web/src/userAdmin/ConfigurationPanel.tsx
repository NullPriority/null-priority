import { useEffect, useState } from "react";
import { ApiError, request } from "../api";
import { Feedback, useAdminAction } from "./AdminUI";
import { admin, errorText, send } from "./types";

const path = admin + "/configuration";
const maxMinutes = 10_080;
type Settings = { lobby_idle_minutes: number; game_idle_minutes: number; revision: number };
const denied = (error: unknown) => error instanceof ApiError && [401, 403].includes(error.status);
const valid = (minutes: number) => Number.isInteger(minutes) && minutes >= 1 && minutes <= maxMinutes;

export default function ConfigurationPanel({ refreshAccess }: { refreshAccess: () => void }) {
  const [settings, setSettings] = useState<Settings>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void request<Settings>(path, { signal: controller.signal, cache: "no-store" }).then(value => {
      if (!controller.signal.aborted) setSettings(value);
    }, cause => {
      if (controller.signal.aborted) return;
      if (denied(cause)) refreshAccess();
      setError(errorText(cause));
    });
    return () => controller.abort();
  }, [attempt, refreshAccess]);

  function reload() {
    setSettings(undefined);
    setError("");
    setAttempt(value => value + 1);
  }

  if (error) return <div className="admin-page-state admin-actions">
    <span role="alert">{error}</span><button onClick={reload}>Try again</button>
  </div>;
  if (!settings) return <p className="admin-page-state" role="status">Loading configuration…</p>;
  return <IdleTimeouts settings={settings} onSave={setSettings} reload={reload} onDenied={() => {
    setSettings(undefined);
    setError("Your access to configuration changed.");
    refreshAccess();
  }} />;
}

function IdleTimeouts({ settings, onSave, reload, onDenied }: {
  settings: Settings; onSave: (settings: Settings) => void; reload: () => void; onDenied: () => void;
}) {
  const { busy, notice, setNotice, run } = useAdminAction();
  const [stale, setStale] = useState(false);
  const [lobby, setLobby] = useState(String(settings.lobby_idle_minutes));
  const [game, setGame] = useState(String(settings.game_idle_minutes));
  const changed = Number(lobby) !== settings.lobby_idle_minutes || Number(game) !== settings.game_idle_minutes;
  const shorter = Number(lobby) < settings.lobby_idle_minutes || Number(game) < settings.game_idle_minutes;
  const invalid = !valid(Number(lobby)) || !valid(Number(game));
  const canSave = changed && !invalid && !busy && !stale;

  function save() {
    if (!canSave) return;
    void run(async () => {
      try {
        const saved = await send<Settings>(path, "PUT", {
          lobby_idle_minutes: Number(lobby), game_idle_minutes: Number(game), revision: settings.revision,
        });
        onSave(saved);
        setLobby(String(saved.lobby_idle_minutes));
        setGame(String(saved.game_idle_minutes));
        setNotice({ kind: "success", text: "Idle timeouts saved." });
      } catch (cause) {
        if (denied(cause)) return onDenied();
        if (cause instanceof ApiError && cause.status === 409) {
          setStale(true);
          setNotice({ kind: "error", text: "These settings changed elsewhere. Reload the saved values before editing again." });
        } else throw cause;
      }
    });
  }

  function field(id: string, label: string, hint: string, value: string, change: (value: string) => void) {
    return <div className="admin-idle-row">
      <div><label htmlFor={id}>{label}</label><p id={id + "-hint"}>{hint}</p></div>
      <div className="admin-idle-value">
        <input id={id} type="number" required min={1} max={maxMinutes} step={1} inputMode="numeric"
          aria-describedby={id + "-unit " + id + "-hint idle-range"} aria-invalid={!valid(Number(value))}
          disabled={busy || stale} value={value} onChange={event => { setNotice(undefined); change(event.target.value); }} />
        <span id={id + "-unit"}>minutes</span>
      </div>
    </div>;
  }

  return <section className="admin-panel admin-idle" aria-labelledby="admin-idle-title">
    <div className="admin-panel-heading">
      <h2 id="admin-idle-title">Idle timeouts</h2>
      <span className="admin-count">Site-wide</span>
    </div>
    <form onSubmit={event => { event.preventDefault(); save(); }}>
      {field("lobby-idle", "Disband open lobbies after",
        "Taking a seat or changing the setup restarts the timer. Leaving a tab open doesn’t.", lobby, setLobby)}
      {field("game-idle", "Pause active games after",
        "A move or resume restarts the timer. Paused games keep their saves.", game, setGame)}
      <div className="admin-idle-footer">
        <div>
          <p id="idle-range" role={invalid ? "alert" : undefined}>Enter 1 to 10,080 whole minutes. Both defaults are 60 minutes.</p>
          {!invalid && shorter && !stale && <p role="status">Shorter timeouts can affect idle tables at the next check.</p>}
        </div>
        {stale ? <button type="button" onClick={reload}>Reload saved values</button> :
          <button disabled={!canSave} type="submit">{busy ? "Saving…" : "Save changes"}</button>}
      </div>
      <Feedback notice={notice} />
    </form>
  </section>;
}
