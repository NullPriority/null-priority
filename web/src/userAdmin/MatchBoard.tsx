import { useEffect, useRef, useState } from "react";
import { ApiError, request } from "../api";
import { cardImageUrl } from "../cardSurface/cardSurfaceArtwork";
import { readableLabel } from "../formatLabel";
import type { JsonValue } from "../generated/protocol";
import { asJsonList, asJsonRecord, isJsonRecord } from "../jsonRecord";
import type { Match } from "./MatchOverview";
import { admin } from "./types";

type Row = Record<string, JsonValue>;
type Response = {
  game: Match;
  snapshot_id?: string;
  unchanged?: boolean;
  packet?: { principal: string; mode: string; decision?: unknown; state: Row; view_revision: number };
};
type Snapshot = { game: Match; state: Row; version: number; id?: string };

function number(value: JsonValue | undefined) {
  return typeof value === "number" ? value : undefined;
}

function text(value: JsonValue | undefined) {
  return typeof value === "string" ? value : "";
}

function tile(value: JsonValue, index: number) {
  const card = asJsonRecord(value);
  const hidden = card.fd || !text(card.n) || card.n === "?";
  const name = hidden ? "Face-down card" : text(card.n);
  const image = !hidden && /^[a-f0-9-]{8,36}$/i.test(text(card.cid))
    ? cardImageUrl({ n: name, cid: card.cid }, "small", number(card.face) ?? 0) : undefined;
  const stats = !hidden && card.p != null && card.q != null ? String(card.p) + "/" + String(card.q) : "";
  const tapped = Boolean(card.tap);
  return <li className="match-card" key={index} data-tapped={tapped} title={name}>
    <span className="match-art">
      {image && <img key={image} src={image} alt="" loading="lazy" decoding="async" fetchPriority="low"
        onError={event => { event.currentTarget.hidden = true; }} />}
      {stats && <b>{stats}</b>}
    </span>
    <span>{name}</span>
    {tapped && <strong>Tapped</strong>}
  </li>;
}

function Table({ snapshot }: { snapshot: Snapshot }) {
  const { game, state } = snapshot;
  const turn = asJsonRecord(state.turn);
  const active = text(turn.active) || game.active_player;
  const sequence = number(turn.seq) ?? game.turn_sequence;
  const stack = asJsonList(state.stack);
  const step = [text(turn.phase) || game.phase, text(turn.step) || game.step]
    .filter(Boolean).map(value => readableLabel(value)).join(" · ");
  return <div className="match-felt">
    <div className="match-turn">
      {sequence != null && <strong>Turn {sequence}</strong>}
      {step && <span>{step}</span>}
      <span>Stack {number(state.stack_n) ?? stack.length}</span>
    </div>
    {stack.length > 0 && <ol className="match-stack">
      {stack.map((entry, index) => <li key={index}>{text(asJsonRecord(entry).label) || "Stack item"}</li>)}
    </ol>}
    <div className="match-boards">
      {Object.entries(asJsonRecord(state.players)).map(([seat, value]) => {
        const player = asJsonRecord(value);
        const cards = asJsonList(player.bf);
        const count = number(player.bf_n) ?? cards.length;
        const name = game.participants?.find(person => person.seat === seat)?.name;
        return <article key={seat} data-active={seat === active} className="match-seat-board">
          <header>
            <span>Seat {seat}</span><h4><bdi>{name}</bdi></h4>
            <strong>{number(player.life) ?? "—"} life</strong>
          </header>
          <div className="match-zones">
            {seat === active && <b>Active</b>}
            {seat === turn.priority && <b>Priority</b>}
            {(player.in === 0 || player.in === false) && <b>Eliminated</b>}
            <span>Hand {number(player.hand_n) ?? "—"}</span>
            <span>Library {number(player.lib_n) ?? "—"}</span>
            <span>Graveyard {number(player.gy_n) ?? asJsonList(player.gy).length}</span>
            <span>Battlefield {count}</span>
            {number(player.ex_n) != null && <span>Exile {number(player.ex_n)}</span>}
            {number(player.cmd_n) != null && <span>Command {number(player.cmd_n)}</span>}
            {!!player.poison && <span>Poison {number(player.poison)}</span>}
          </div>
          {cards.length ? <ul className="match-cards">{cards.slice(0, 12).map(tile)}</ul>
            : <p className="admin-muted">Empty battlefield</p>}
          {cards.length > 12 && <details>
            <summary>More permanents ({cards.length - 12})</summary>
            <ul className="match-cards">{cards.slice(12).map(tile)}</ul>
          </details>}
          {count > cards.length && <small>{cards.length} of {count} permanents available</small>}
        </article>;
      })}
    </div>
  </div>;
}

type BoardProps = { game: Match; onDenied: () => void; onObserved: (game: Match) => void };

function Preview({ game, onDenied, onObserved }: BoardProps) {
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [checked, setChecked] = useState<Date>();
  const [watch, setWatch] = useState(false);
  const [pending, setPending] = useState(true);
  const [failed, setFailed] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const previous = useRef<Snapshot | undefined>(undefined);
  const { game_id: id, state_revision: revision } = game;

  useEffect(() => {
    const controller = new AbortController();
    const prior = previous.current;
    const suffix = prior?.id ? "?since=" + encodeURIComponent(prior.id) : "";
    const path = admin + "/matches/" + encodeURIComponent(id) + "/spectate" + suffix;
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    let current = true;
    setPending(true);
    setFailed(false);
    void request<Response>(path, { signal: controller.signal, cache: "no-store" }).then(result => {
      if (!current) return;
      const { game: next, packet } = result;
      if (controller.signal.aborted || next.game_id !== id || next.can_spectate !== true
        || !["active", "paused"].includes(next.status)
        || (next.state_revision ?? -1) < (prior?.game.state_revision ?? revision ?? -1)) throw new Error();
      if (result.unchanged) {
        if (!prior?.id || prior.id !== result.snapshot_id || packet || next.status !== prior.game.status
          || next.state_revision !== prior.game.state_revision) throw new Error();
      } else {
        if (!packet || packet.principal !== "spectator" || packet.mode !== "full" || packet.decision != null
          || !isJsonRecord(packet.state?.players) || !Number.isFinite(packet.view_revision)
          || packet.view_revision !== next.state_revision || packet.view_revision < (prior?.version ?? 0)) throw new Error();
        previous.current = { game: next, state: packet.state, version: packet.view_revision, id: result.snapshot_id };
        setSnapshot(previous.current);
      }
      onObserved(next);
      setChecked(new Date());
    }).catch(error => {
      if (!current) return;
      previous.current = undefined;
      setSnapshot(undefined);
      setChecked(undefined);
      setWatch(false);
      setFailed(true);
      if (error instanceof ApiError && [401, 403].includes(error.status)) onDenied();
    }).finally(() => {
      window.clearTimeout(timeout);
      if (current) setPending(false);
    });
    return () => {
      current = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [id, revision, refresh, onDenied, onObserved]);

  useEffect(() => {
    if (!watch || pending || failed) return;
    const timer = window.setTimeout(() => setRefresh(value => value + 1), 5000);
    return () => window.clearTimeout(timer);
  }, [watch, pending, failed, checked]);

  return <>
    <div className="admin-actions match-board-actions">
      <button type="button" className="secondary-button" disabled={pending}
        onClick={() => setRefresh(value => value + 1)}>Refresh snapshot</button>
      {snapshot && <button type="button" className="secondary-button" aria-pressed={watch}
        onClick={() => setWatch(value => !value)}>{watch ? "Stop watching" : "Watch live"}</button>}
      <span className="admin-muted" role="status">{pending ? "Refreshing…" : checked
        ? (watch ? "Live · " : "Checked ") + checked.toLocaleTimeString() : ""}</span>
    </div>
    {failed && <p role="alert">Board unavailable. Refresh to check again.</p>}
    {snapshot && <Table snapshot={snapshot} />}
  </>;
}

export function MatchBoard({ game, onDenied, onObserved }: BoardProps) {
  const [open, setOpen] = useState(true);
  const [visible, setVisible] = useState(() => !document.hidden);
  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  return <section className="admin-detail-section match-preview" aria-label="Live match board">
    <header>
      <h3>Public board</h3>
      <button type="button" className="secondary-button" aria-expanded={open}
        onClick={() => setOpen(value => !value)}>{open ? "Hide board" : "Show board"}</button>
    </header>
    {open && visible && <Preview game={game} onDenied={onDenied} onObserved={onObserved} />}
  </section>;
}
