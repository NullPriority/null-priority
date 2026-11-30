import { useState, type FormEvent } from "react";
import { api, type ClipAudience, type ReplayClipFrame, type ReplayClipPreview } from "./api";

function FrameList({ title, frames }: { title: string; frames: ReplayClipFrame[] }) {
  return <details><summary>{title}</summary><ol>
    {frames.map((frame) => <li key={frame.command}>
      <p>After command {frame.command}{frame.turn.phase ? " · " + frame.turn.phase : ""}</p>
      {Object.entries(frame.players).map(([seat, player]) => <div key={seat}>
        <strong>Seat {seat}</strong> · {player.life} life · {player.hand_n} cards in hand
        {player.hand && <p>Visible hand · {player.hand.map((card) => card.n ?? "Face down").join(", ") || "Empty"}</p>}
        {player.bf?.length ? <p>Battlefield · {player.bf.map((card) => card.n ?? "Face down").join(", ")}</p> : null}
      </div>)}
      {frame.stack.length > 0 && <p>Stack · {frame.stack.map((item) => item.label ?? "Unknown").join(", ")}</p>}
    </li>)}
  </ol></details>;
}

export function ReplayClipPanel({ gameId, spectator, publicTable }: {
  gameId: string; spectator: boolean; publicTable: boolean;
}) {
  const [first, setFirst] = useState(0);
  const [last, setLast] = useState(0);
  const [duration, setDuration] = useState(60);
  const [audience, setAudience] = useState<ClipAudience>("self");
  const [consent, setConsent] = useState(false);
  const [clipId, setClipId] = useState("");
  const [clip, setClip] = useState<ReplayClipPreview | null>(null);
  const [dry, setDry] = useState<ReplayClipFrame[] | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    setDry(null);
    try {
      await operation();
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Couldn’t open the replay preview.");
    } finally {
      setBusy(false);
    }
  }

  function make(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const result = await api.makeReplayClip(gameId, {
        first_command: first, last_command: last, expires_minutes: duration, audience, consent,
      });
      setClip(result);
      setClipId(result.clip_id);
    });
  }

  return <details className="table-settings"><summary>Replay clip preview</summary>
    <form className="stack-form" onSubmit={make}>
      <label>First recorded command<input type="number" min={0} max={1500} value={first}
        onChange={(event) => setFirst(Number(event.target.value))} /></label>
      <label>Last recorded command<input type="number" min={first} max={Math.min(1500, first + 11)} value={last}
        onChange={(event) => setLast(Number(event.target.value))} /></label>
      <label>Expires in minutes<input type="number" min={1} max={1440} value={duration}
        onChange={(event) => setDuration(Number(event.target.value))} /></label>
      <label>Audience<select value={audience} onChange={(event) => setAudience(event.target.value as ClipAudience)}>
        <option value="self">Only me</option>
        {!spectator && <option value="table">Seated pilots</option>}
        {!spectator && publicTable && <option value="public_preview">Public spectator preview</option>}
      </select></label>
      <label><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
        I consent to preparing this dry preview</label>
      <button type="submit" disabled={busy || !consent}>Prepare preview</button>
    </form>
    <form className="stack-form" onSubmit={(event) => {
      event.preventDefault();
      void run(async () => setClip(await api.replayClip(clipId.trim())));
    }}>
      <label>Clip reference<input value={clipId} onChange={(event) => setClipId(event.target.value)} /></label>
      <button type="submit" className="quiet-button" disabled={busy || !clipId.trim()}>Open preview</button>
    </form>
    {problem && <p role="alert">{problem}</p>}
    {clip && <>
      <p>Expires {new Date(clip.expires_at).toLocaleString()} · {clip.consents_given} of {clip.consents_required} approvals</p>
      {clip.requester_preview && <FrameList title="Your authorized view" frames={clip.requester_preview} />}
      <FrameList title="Selected audience’s view" frames={clip.share_preview} />
      {clip.can_consent && <div>
        <button type="button" disabled={busy} onClick={() => void run(async () => setClip(await api.consentReplayClip(clip.clip_id, true)))}>
          Approve preview</button>
        <button type="button" className="quiet-button" disabled={busy} onClick={() => void run(async () => setClip(await api.consentReplayClip(clip.clip_id, false)))}>
          Withdraw approval</button>
      </div>}
      {clip.author && <button type="button" disabled={busy || clip.consents_given !== clip.consents_required}
        onClick={() => void run(async () => setDry((await api.dryReplayDelivery(clip.clip_id)).frames))}>Run dry delivery</button>}
      {dry && <FrameList title="Dry delivery output" frames={dry} />}
    </>}
  </details>;
}
