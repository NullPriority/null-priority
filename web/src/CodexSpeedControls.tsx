import { useState } from "react";
import type { CodexSeatSpeed } from "./api";
import "./codex-speed.css";

export function CodexSpeedControls({ seats, disabled, onChange }: {
  seats: CodexSeatSpeed[];
  disabled: boolean;
  onChange: (seat: string, ultrafast: boolean) => Promise<void>;
}) {
  const [changing, setChanging] = useState("");
  const [problem, setProblem] = useState("");

  async function toggle({ seat, ultrafast }: CodexSeatSpeed) {
    if (disabled || changing) return;
    setChanging(seat);
    setProblem("");
    try {
      await onChange(seat, !ultrafast);
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Couldn’t change Codex speed.");
    } finally {
      setChanging("");
    }
  }

  return <section className="codex-speed-controls" aria-label="Codex speed">
    <strong>Codex speed</strong>
    <small>Speed changes apply to the next Codex request.</small>
    {seats.map((seat) => <div key={seat.seat} className="codex-speed-row">
      <span>Seat {seat.seat}</span>
      {seat.ultrafast_available ? <button type="button" className="secondary-button"
        aria-pressed={seat.ultrafast} aria-label={"Ultrafast for Codex seat " + seat.seat}
        disabled={disabled || Boolean(changing)} onClick={() => void toggle(seat)}>
        {changing === seat.seat ? "Updating…" : seat.ultrafast ? "Ultrafast on" : "Ultrafast off"}
      </button> : <small>Standard speed</small>}
    </div>)}
    {problem && <p role="alert">{problem}</p>}
  </section>;
}
