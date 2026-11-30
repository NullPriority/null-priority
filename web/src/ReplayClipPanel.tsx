import { useEffect, useState, type FormEvent } from "react";
import { api, type ClipAudience, type ReplayChapter, type ReplayChapterIndex, type ReplayClipFrame, type ReplayClipPreview } from "./api";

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

export function ReplayClipPanel({ gameId, spectator, publicTable, initial, suppliedIndex }: {
  gameId: string; spectator: boolean; publicTable: boolean;
  initial?: ReplayChapter; suppliedIndex?: ReplayChapterIndex;
}) {
  const [first, setFirst] = useState(initial?.first_command ?? 0);
  const [last, setLast] = useState(initial?.last_command ?? 0);
  const [selectedChapter, setSelectedChapter] = useState(initial?.id ?? "");
  const [chapterIndex, setChapterIndex] = useState(suppliedIndex);
  const [chapterProblem, setChapterProblem] = useState("");
  const [panelOpen, setPanelOpen] = useState(Boolean(initial));
  const chapter = chapterIndex?.chapters.find((item) => item.id === selectedChapter);
  useEffect(() => {
    if (!panelOpen || chapterIndex) return;
    const controller = new AbortController();
    setChapterProblem("");
    void api.replayChapters(gameId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setChapterIndex(result);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setChapterProblem(error instanceof Error ? error.message : "Couldn’t load replay chapters.");
      }
    });
    return () => controller.abort();
  }, [gameId, panelOpen, chapterIndex]);

  function chooseChapter(chapterId: string) {
    setSelectedChapter(chapterId);
    const found = chapterIndex?.chapters.find((item) => item.id === chapterId);
    if (found) {
      setFirst(found.first_command);
      setLast(found.last_command);
    }
  }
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

  return <details className="table-settings" open={initial ? true : undefined}
    onToggle={(event) => setPanelOpen(event.currentTarget.open)}>
    <summary>Replay clip preview</summary>
    {chapterIndex && chapterIndex.chapters.length > 0 && <section aria-label="Replay chapters" className="stack-form">
      <label>Replay chapter
        <select value={selectedChapter} onChange={(event) => chooseChapter(event.target.value)}>
          <option value="">Custom command range</option>
          {chapterIndex.chapters.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      {chapter && <a href={"/?view=replay#/replay/" + gameId + "/" + chapter.id}>Open chapter link</a>}
    </section>}
    {chapterProblem && <p>{chapterProblem}</p>}
    <form className="stack-form" onSubmit={make}>
      <label>First recorded command<input type="number" min={0} max={1500} value={first}
        onChange={(event) => { setSelectedChapter(""); setFirst(Number(event.target.value)); }} /></label>
      <label>Last recorded command<input type="number" min={first} max={Math.min(1500, first + 11)} value={last}
        onChange={(event) => { setSelectedChapter(""); setLast(Number(event.target.value)); }} /></label>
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

export function ReplayChapterPage({ gameId, chapterId }: { gameId: string; chapterId: string }) {
  const [index, setIndex] = useState<ReplayChapterIndex>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void api.replayChapters(gameId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setIndex(result);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setProblem(error instanceof Error ? error.message : "Couldn’t open this replay chapter.");
      }
    });
    return () => controller.abort();
  }, [gameId]);
  const chapter = index?.chapters.find((item) => item.id === chapterId);
  return <section className="panel" aria-labelledby="replay-chapter-title">
    <h2 id="replay-chapter-title">{chapter?.label ?? "Replay chapter"}</h2>
    {problem && <p role="alert">{problem}</p>}
    {!problem && !index && <p role="status">Loading replay chapter…</p>}
    {index && !chapter && <p>This chapter is unavailable.</p>}
    {index && chapter && <ReplayClipPanel gameId={gameId} spectator={index.spectator}
      publicTable={index.public_table} initial={chapter} suppliedIndex={index} />}
    {chapter && <p><a href={"#/replay-playlists?" + new URLSearchParams({ chapter: "#/replay/" + gameId + "/" + chapter.id })}>
      Add to replay playlist
    </a></p>}
    <a href="#/profile">Return to game history</a>
  </section>;
}
