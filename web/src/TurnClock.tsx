import { useEffect, useMemo, useState } from "react";
import { request } from "./api";
import { QuantityField } from "./QuantityField";

export type TurnClockSnapshot = {
  turn_sequence: number;
  active_player: string | null;
  duration_seconds: number;
  remaining_ms: number;
  status: "waiting" | "running" | "paused" | "elapsed";
  manual_paused: boolean;
  game_paused: boolean;
};

type Operation = "configure" | "disable" | "pause" | "resume" | "extend";

function timeLabel(remaining: number) {
  const seconds = Math.ceil(remaining / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function TurnClockReadout({ clock }: { clock: TurnClockSnapshot }) {
  const sampledAt = useMemo(() => performance.now(), [clock]);
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (clock.status !== "running") return;
    const timer = window.setInterval(() => {
      const current = performance.now();
      setNow(current);
      if (current - sampledAt >= clock.remaining_ms) window.clearInterval(timer);
    }, 200);
    return () => window.clearInterval(timer);
  }, [clock.status, clock.remaining_ms, sampledAt]);

  const elapsed = clock.status === "running" ? Math.max(0, now - sampledAt) : 0;
  const remaining = Math.max(0, clock.remaining_ms - elapsed);
  return <span className="game-status" data-testid="turn-clock" aria-label="Turn clock readout">
    {clock.active_player && <span>Seat {clock.active_player} · </span>}
    {clock.status === "waiting" ? "Clock starts next turn"
      : remaining === 0 ? <span role="status">Time elapsed</span>
      : <>{timeLabel(remaining)}{clock.status === "paused" ? " · Clock paused" : ""}</>}
  </span>;
}

export function TurnClockControls({ gameId, turnSequence, clock, meridian }: {
  gameId: string; turnSequence: number; clock?: TurnClockSnapshot; meridian?: boolean;
}) {
  const [duration, setDuration] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const seconds = duration ?? String(clock?.duration_seconds ?? 90);

  async function change(operation: Operation, durationSeconds?: number) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      await request(`/api/v1/games/${encodeURIComponent(gameId)}/turn-clock`, {
        method: "POST",
        body: JSON.stringify({ operation, expected_turn_sequence: turnSequence, duration_seconds: durationSeconds }),
      });
      if (operation === "configure" || operation === "disable") setDuration(undefined);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t change the turn clock.");
    } finally {
      setBusy(false);
    }
  }

  return <details>
    <summary>Turn clock</summary>
    <form onSubmit={(event) => { event.preventDefault(); void change("configure", Number(seconds)); }}>
      <QuantityField label="Turn length (seconds)" accessibleName="Turn length (seconds)" meridian={meridian}
        min={1} max={3600} value={seconds} inputProps={{ required: true, disabled: busy }}
        onValue={setDuration} />
      <button type="submit" className="secondary-button" disabled={busy}>
        {clock ? "Set turn length" : "Enable turn clock"}
      </button>
    </form>
    {clock && <div className="community-table-actions">
      {clock.status !== "waiting" && <>
        <button type="button" className="secondary-button" disabled={busy}
          onClick={() => void change(clock.manual_paused ? "resume" : "pause")}>
          {clock.manual_paused ? "Resume clock" : "Pause clock"}
        </button>
        <button type="button" className="secondary-button" disabled={busy} onClick={() => void change("extend")}>
          Extend 30 seconds
        </button>
      </>}
      <button type="button" className="quiet-button" disabled={busy} onClick={() => void change("disable")}>
        Turn clock off
      </button>
    </div>}
    {problem && <p role="alert">{problem}</p>}
  </details>;
}
