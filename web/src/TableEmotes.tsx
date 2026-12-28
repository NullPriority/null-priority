import { type RefObject, useImperativeHandle, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import "./tabletop/figure-studio.css";
const FigureStudio = lazy(() => import("./tabletop/scene/FigureStudio"));
import { ApiError, errorMessage, request } from "./api";
import { useVisibleRoomPoll } from "./RoomSocial";
import { SeatLabel, tableSeat } from "./SeatLabel";
import "./table-emotes.css";
import { MeridianChat } from "./tabletop/MeridianChat";
import type { SeatEmote, Figure } from "./tabletop/motion/seatAvatarMotion";

import { useKeeperAccess } from "./tabletop/deckAppearance";
import { availableFigures, defaultFigure, gestures as presets, isFigure, roster } from "./tabletop/motion/figureCatalog";
const pollInterval = 2_000;
const defaultCooldown = 3_000;

type Preset = keyof typeof presets;
type Emote = { id: string; seat: string; preset: Preset; expires_in_ms: number };
type EmoteFeed = { available: boolean; can_send: boolean; emotes: Emote[]; figures?: Record<string, Figure> };
type LiveFeed = Omit<EmoteFeed, "emotes"> & {
  emotes: Array<Emote & { expiresAt: number }>;
};
type TableEmoteProps = {
  gameId: string;
  viewerId: string;
  active: boolean;
  seat?: string;
  seats: readonly string[];
  meridian?: boolean;
  onSeatEmotes?: (cues: readonly SeatEmote[]) => void;
  onFigures?: (figures: Record<string, Figure>) => void;
  deckFigure?: Figure;
  compact?: boolean;
  avatarMenu?: RefObject<((anchor: HTMLElement) => void) | null>;
  onPreviewLayout?: (compact: boolean | null) => void;
};

function storedMutes(key: string): Set<string> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (Array.isArray(value)) return new Set(value.flatMap((entry) => tableSeat(entry) ?? []));
  } catch {
    // Keep mute controls usable when browser storage is unavailable.
  }
  return new Set();
}

function retryAfter(error: ApiError): number {
  const detail = error.detail;
  return detail && typeof detail === "object" && "retry_after_ms" in detail
    && typeof detail.retry_after_ms === "number" ? detail.retry_after_ms : defaultCooldown;
}

export function TableEmotes(props: TableEmoteProps) {
  if (!props.active || !props.gameId || !props.viewerId) return null;
  const key = props.gameId + ":" + props.viewerId;
  const emotes = <ActiveTableEmotes key={key + ":emotes"} {...props} />;
  if (props.meridian) return <MeridianChat key={key} gameId={props.gameId} canChat={Boolean(props.seat)} emotes={emotes} />;
  return <>
    {emotes}
    {props.seat && <TableTalk key={key + ":talk"} gameId={props.gameId} />}
  </>;
}

type TableNote = { id: string; from_seat: string; to_seat: string; message: string };
type TableTalkFeed = { targets: string[]; messages: TableNote[] };

function TableTalk({ gameId }: { gameId: string }) {
  const url = `/api/v1/games/${gameId}/table-talk`;
  const [open, setOpen] = useState(false);
  const [feed, setFeed] = useState<TableTalkFeed | null>(null);
  const [target, setTarget] = useState("");
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState("");
  const recipient = feed?.targets.includes(target) ? target : feed?.targets[0] ?? "";
  const refresh = useVisibleRoomPoll(open, pollInterval, async (signal) => {
    try {
      const next = await request<TableTalkFeed>(url, { cache: "no-store", signal });
      if (!signal.aborted) setFeed(next);
    } catch (error) {
      if (!signal.aborted) {
        setFeed(null);
        setStatus(errorMessage(error, "Table talk is unavailable."));
      }
    }
  });

  async function send() {
    if (!recipient || !message.trim() || sending) return;
    setSending(true);
    setStatus("");
    try {
      await request<{ message: TableNote }>(url, {
        method: "POST", body: JSON.stringify({ target: recipient, message: message.trim() }),
      });
      setMessage("");
      setStatus(`Message queued for Seat ${recipient}.`);
      refresh();
    } catch (error) {
      setStatus(errorMessage(error, "The message could not be sent."));
    } finally {
      setSending(false);
    }
  }

  return <div className="table-emotes">
    <details className="table-talk-menu" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="link-button">Table talk</summary>
      <div className="table-emote-popover table-talk-popover">
        {feed ? <>
          {feed.messages.length > 0 && <ol aria-label="Table messages">
            {feed.messages.map((note) => <li key={note.id}>
              <div><SeatLabel seat={note.from_seat} /> to <SeatLabel seat={note.to_seat} /></div>
              <p>{note.message}</p>
            </li>)}
          </ol>}
          {feed.targets.length > 0 ? <form onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <label>Codex seat<select value={recipient} onChange={(event) => setTarget(event.target.value)}>
              {feed.targets.map((seat) => <option key={seat} value={seat}>Seat {seat}</option>)}
            </select></label>
            <label>Message<textarea rows={3} value={message} maxLength={280}
              onChange={(event) => setMessage(event.target.value)} /></label>
            <small>Visible to seated players.</small>
            <button type="submit" disabled={sending || !message.trim()}>Send message</button>
          </form> : <p>No Codex seats are available.</p>}
        </> : !status && <p>Loading table talk…</p>}
        {status && <p role="status">{status}</p>}
      </div>
    </details>
  </div>;
}

function ActiveTableEmotes({ gameId, viewerId, seat, seats, meridian, onSeatEmotes, onFigures, deckFigure,
  compact, onPreviewLayout, avatarMenu }: TableEmoteProps) {
  const figures = availableFigures(useKeeperAccess(viewerId));
  const url = "/api/v1/games/" + gameId + "/emotes";
  const muteKey = "quorune:muted-table-emotes:" + viewerId + ":" + gameId;
  const [muted, setMuted] = useState(() => storedMutes(muteKey));
  const [feed, setFeed] = useState<LiveFeed | null>(null);
  const [sending, setSending] = useState(false);
  const [cooldownEnds, setCooldownEnds] = useState(0);
  const [problem, setProblem] = useState(false);
  const [studio, setStudio] = useState(false);
  const pendingSend = useRef<AbortController | null>(null);
  const seenEmotes = useRef(new Set<string>());
  const observedEmotes = useRef(false);
  useEffect(() => {
    if (!onSeatEmotes) return;
    const clearBaseline = () => {
      observedEmotes.current = false;
      if(document.hidden) onSeatEmotes([]);
    };
    const departing = (event: PageTransitionEvent) => {
      if (!event.persisted) document.removeEventListener("visibilitychange", clearBaseline);
    };
    window.addEventListener("pagehide", departing);
    document.addEventListener("visibilitychange", clearBaseline);
    return () => {
      window.removeEventListener("pagehide", departing);
      document.removeEventListener("visibilitychange", clearBaseline);
    };
  }, [onSeatEmotes]);

  useEffect(() => {
    if (!onSeatEmotes || !feed?.available || document.visibilityState === "hidden") return;
    const known = seenEmotes.current;
    const latest = new Map<string, SeatEmote>();
    for (const emote of feed.emotes) {
      const player = tableSeat(emote.seat);
      if (observedEmotes.current && player && !known.has(emote.id) && !muted.has(player) && emote.expiresAt > performance.now()) {
        latest.set(player, { id: emote.id, seat: player, preset: emote.preset, captionUntil: performance.now() + 1800 });
      }
      known.add(emote.id);
    }
    seenEmotes.current = new Set([...known].slice(-64));
    observedEmotes.current = true;
    if (latest.size) onSeatEmotes([...latest.values()]);
  }, [feed, muted, onSeatEmotes]);
  const refresh = useVisibleRoomPoll(true, pollInterval, async (signal) => {
    try {
      const result = await request<EmoteFeed>(url, { cache: "no-store", signal });
      if (signal.aborted) return;
      const now = performance.now();
      setFeed({ ...result, emotes: result.emotes.map((emote) => ({
        ...emote, expiresAt: now + emote.expires_in_ms,
      })) });
    } catch (error) {
      if (!signal.aborted) setFeed(null);
      throw error;
    }
  });

  useEffect(() => () => pendingSend.current?.abort(), []);

  useEffect(() => {
    if (!cooldownEnds) return;
    const timer = window.setTimeout(() => setCooldownEnds(0), Math.max(0, cooldownEnds - performance.now()));
    return () => window.clearTimeout(timer);
  }, [cooldownEnds]);

  useEffect(() => {
    if (!feed?.emotes.length) return;
    const firstExpiry = Math.min(...feed.emotes.map((emote) => emote.expiresAt));
    const timer = window.setTimeout(() => {
      setFeed((current) => current && ({
        ...current, emotes: current.emotes.filter((emote) => emote.expiresAt > performance.now()),
      }));
    }, Math.max(1, Math.ceil(firstExpiry - performance.now())));
    return () => window.clearTimeout(timer);
  }, [feed]);

  useEffect(() => {
    const update = (event: StorageEvent) => {
      if (event.key === muteKey || event.key === null) setMuted(storedMutes(muteKey));
    };
    window.addEventListener("storage", update);
    return () => window.removeEventListener("storage", update);
  }, [muteKey]);

  const figureKey = feed?.available ? JSON.stringify(feed.figures ?? {}) : undefined;
  useEffect(() => { if (figureKey) onFigures?.(JSON.parse(figureKey)); }, [figureKey, onFigures]);
  const previewOpen = Boolean(studio && seat && feed?.available && feed.can_send);
  useLayoutEffect(() => {
    if (!previewOpen || !onPreviewLayout) return;
    onPreviewLayout(Boolean(compact));
    return () => onPreviewLayout(null);
  }, [previewOpen, compact, onPreviewLayout]);
  const quick = useRef<HTMLDivElement>(null);
  useImperativeHandle(avatarMenu, () => (anchor: HTMLElement) => {
    const panel = quick.current;
    if (!panel) return;
    const box = anchor.getBoundingClientRect();
    panel.showPopover();
    const left = Math.min(box.right + 10, window.innerWidth - panel.offsetWidth - 8);
    const top = Math.min(box.top, window.innerHeight - panel.offsetHeight - 8);
    panel.style.left = Math.max(8, left) + "px";
    panel.style.top = Math.max(8, top) + "px";
    panel.querySelector("button")?.focus({ preventScroll: true });
  }, []);
  if (!feed?.available) return null;
  const canSend = Boolean(seat && feed.can_send);
  const choice=seat ? feed.figures?.[seat] : undefined;
  const selected = isFigure(choice) ? choice : deckFigure;
  const figure = seat ? selected && figures.includes(selected) ? selected : defaultFigure(seat) : undefined;
  async function selectFigure(value: string) {
    if (sending || pendingSend.current || !canSend || !seat || !isFigure(value) || !figures.includes(value)) return false;
    const controller = new AbortController();
    pendingSend.current = controller;
    setSending(true);
    setProblem(false);
    try {
      const result = await request<{figure:Figure}>(url, {method:"POST", body:JSON.stringify({figure:value}),signal:controller.signal});
      if (controller.signal.aborted || result.figure!==value) return false;
      setFeed(previous => previous && ({...previous,figures:{...previous.figures,[seat]:result.figure}}));
      refresh();
      return true;
    } catch {
      if(!controller.signal.aborted)setProblem(true);
      return false;
    } finally {
      pendingSend.current=null;
      if(!controller.signal.aborted)setSending(false);
    }
  }
  const otherSeats = [...new Set(seats)].filter((playerSeat) => playerSeat !== seat && tableSeat(playerSeat));
  const newest = feed.emotes.filter((emote) => !muted.has(emote.seat)).at(-1);

  function toggleMute(playerSeat: string) {
    const next = new Set(muted);
    if (!next.delete(playerSeat)) next.add(playerSeat);
    setMuted(next);
    try {
      localStorage.setItem(muteKey, JSON.stringify([...next]));
    } catch {
      // The current view still uses the updated mute.
    }
  }

  async function send(preset: Preset) {
    if (!canSend || pendingSend.current || cooldownEnds > performance.now()) return;
    const controller = new AbortController();
    pendingSend.current = controller;
    setSending(true);
    setProblem(false);
    try {
      const receipt = await request<{ cooldown_ms: number }>(url, {
        method: "POST", body: JSON.stringify({ preset }), signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setCooldownEnds(performance.now() + receipt.cooldown_ms);
        refresh();
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 429) {
        setCooldownEnds(performance.now() + retryAfter(error));
      } else {
        setProblem(true);
      }
    } finally {
      pendingSend.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }

  const choices = (Object.entries(presets) as [Preset, string][]).slice(0, meridian ? undefined : 4);
  return <div className={meridian ? "table-emotes table-emotes-inline" : "table-emotes"}>
    {meridian && canSend && avatarMenu && createPortal(
      <div ref={quick} className="avatar-emotes" popover="auto" role="dialog" aria-label="Table emotes">
        <strong>Table emotes</strong>
        <div className="table-emote-presets">
          {choices.map(([preset, label]) => <button key={preset} type="button" className="quiet-button"
            disabled={sending || Boolean(cooldownEnds)}
            onClick={() => { quick.current?.hidePopover(); void send(preset); }}>{label}</button>)}
        </div>
        {Boolean(cooldownEnds) && <small role="status">Emotes cooling down</small>}
        {problem && <small role="status">Emote unavailable.</small>}
      </div>, document.body)}
    {meridian && canSend && <label className="meridian-choose-figure">Your figure
      <select aria-label="Your figure" value={figure} disabled={sending} onChange={event=>void selectFigure(event.target.value)}>
        {figures.map(id=><option value={id} key={id}>{roster[id].name}</option>)}
      </select><button type="button" className="link-button" onClick={()=>setStudio(true)}>Preview</button></label>}
    {previewOpen && figure && createPortal(<Suspense fallback={null}><FigureStudio current={figure} figures={figures}
      choose={selectFigure} close={()=>setStudio(false)}/></Suspense>,
      document.querySelector(".game-shell") ?? document.body)}
    <details className="table-emote-menu">
      <summary className="link-button">Table emotes</summary>
      <div className="table-emote-popover">
        {canSend ? <fieldset disabled={sending || Boolean(cooldownEnds)}>
          <legend>Send an emote</legend>
          <div className="table-emote-presets">
            {choices.map(([preset, label]) =>
              <button key={preset} type="button" className="quiet-button" onClick={() => void send(preset)}>{label}</button>)}
          </div>
        </fieldset> : <p className="table-emote-readonly">Watching only</p>}
        {problem && <p role="status" className="table-emote-readonly">Emote unavailable.</p>}
        {otherSeats.length > 0 && <fieldset>
          <legend>Mute emotes in your view</legend>
          <div className="table-emote-presets">
            {otherSeats.map((playerSeat) => <button key={playerSeat} type="button" className="quiet-button"
              aria-pressed={muted.has(playerSeat)} onClick={() => toggleMute(playerSeat)}>
              Mute <SeatLabel seat={playerSeat} />
            </button>)}
          </div>
        </fieldset>}
      </div>
    </details>
    <div className="table-emote-latest" role="status" aria-live="polite" data-testid="table-emote-latest">
      {newest && <span key={newest.id}><SeatLabel seat={newest.seat} /> · {presets[newest.preset]}</span>}
    </div>
  </div>;
}
