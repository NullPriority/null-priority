import { useState } from "react";
import { request } from "./api";

export function SpectatorDelaySettings({ roomId, seconds, disabled, onSaved }: {
  roomId: string; seconds?: number; disabled: boolean; onSaved: (value?: number) => void;
}) {
  const [draft, setDraft] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const value = draft ?? String(seconds ?? 0);
  const saved = Number(value);

  async function save() {
    setProblem("");
    setMessage("");
    setBusy(true);
    try {
      const result = await request<{ spectator_delay_seconds: number | null }>(
        `/api/v1/rooms/${encodeURIComponent(roomId)}/spectator-delay`, {
          method: "PUT", body: JSON.stringify({ delay_seconds: saved === 0 ? null : saved }),
        },
      );
      onSaved(result.spectator_delay_seconds ?? undefined);
      setDraft(undefined);
      setMessage("Spectator delay saved.");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t save the spectator delay.");
    } finally {
      setBusy(false);
    }
  }

  return <details className="panel room-rule-zero">
    <summary>Public spectator delay{seconds ? ` · ${seconds} seconds` : ""}</summary>
    <form onSubmit={(event) => { event.preventDefault(); if (!busy && !disabled) void save(); }}>
      <label>Delay in seconds
        <input type="number" min={0} max={60} step={1} required value={value} disabled={busy || disabled}
          onChange={(event) => setDraft(event.target.value)} />
      </label>
      <p>Use 0 for a realtime public view.</p>
      <button type="submit" className="secondary-button" disabled={busy || disabled}>Save spectator delay</button>
    </form>
    {message && <p role="status">{message}</p>}
    {problem && <p role="alert">{problem}</p>}
  </details>;
}
