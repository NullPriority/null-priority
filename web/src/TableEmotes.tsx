import { useEffect, useRef, useState } from "react";
import { ApiError, request } from "./api";
import { useVisibleRoomPoll } from "./RoomSocial";
import { SeatLabel, tableSeat } from "./SeatLabel";
import "./table-emotes.css";

const presets = {
  hello: "Hello",
  nice_play: "Nice play",
  thanks: "Thanks",
  good_game: "Good game",
} as const;
const pollInterval = 2_000;
const defaultCooldown = 3_000;

type Preset = keyof typeof presets;
type Emote = { id: string; seat: string; preset: Preset; expires_in_ms: number };
type EmoteFeed = { available: boolean; can_send: boolean; emotes: Emote[] };
type LiveFeed = Omit<EmoteFeed, "emotes"> & {
  emotes: Array<Emote & { expiresAt: number }>;
};
type TableEmoteProps = {
  gameId: string;
  viewerId: string;
  active: boolean;
  seat?: string;
  seats: readonly string[];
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
  return <ActiveTableEmotes key={props.gameId + ":" + props.viewerId} {...props} />;
}

function ActiveTableEmotes({ gameId, viewerId, seat, seats }: TableEmoteProps) {
  const url = "/api/v1/games/" + gameId + "/emotes";
  const muteKey = "quorune:muted-table-emotes:" + viewerId + ":" + gameId;
  const [muted, setMuted] = useState(() => storedMutes(muteKey));
  const [feed, setFeed] = useState<LiveFeed | null>(null);
  const [sending, setSending] = useState(false);
  const [cooldownEnds, setCooldownEnds] = useState(0);
  const [problem, setProblem] = useState(false);
  const pendingSend = useRef<AbortController | null>(null);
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

  if (!feed?.available) return null;
  const canSend = Boolean(seat && feed.can_send);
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

  return <div className="table-emotes">
    <details className="table-emote-menu">
      <summary className="link-button">Table emotes</summary>
      <div className="table-emote-popover">
        {canSend ? <fieldset disabled={sending || Boolean(cooldownEnds)}>
          <legend>Send an emote</legend>
          <div className="table-emote-presets">
            {(Object.entries(presets) as [Preset, string][]).map(([preset, label]) =>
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
