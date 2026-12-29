import { useEffect, useRef, useState } from "react";
import { api, beginGuestSession, errorMessage, type Guest, type Room } from "./api";
import type { LocalAiLevel } from "./api/types/rooms";
import { defaultDifficulty, LocalAiDifficulty } from "./LocalAiDifficulty";
import { cardImageUrl } from "./cardSurface/cardSurfaceArtwork";
import mark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import decks from "./localAiDecks.json";
import styles from "./localAi.module.css";

const modes = {
  duel: { label: "1v1 duel", start: "Start duel", size: 2 },
  pod: { label: "You + 3 AI", start: "Start four-player game", size: 4 },
  watch: { label: "Watch 4 AI", start: "Watch game", size: 4 },
} as const;
type Mode = keyof typeof modes;
type Deck = typeof decks[number];
type Table = { room: Room; invite_code: string };
type Props = {
  initialDifficulty?: LocalAiLevel;
  guest: Guest | null;
  onGuest?: (player: Guest) => void;
  onRoom: (room: Room, code: string, player: Guest) => void;
  onExit: () => void;
};

// Each PUT goes through the same checks as assigning a seat in the room.
// Handing away the host's seat changes the host into a spectator, so do it last.
async function submitDecks(roomId: string, lineup: Deck[], watch: boolean, difficulty: LocalAiLevel,
  cancelled: () => boolean, checked: () => void) {
  async function submit(deck: Deck, i: number) {
    const seat = "ABCD"[i];
    try {
      if (i === 0 && !watch) {
        await api.deck(roomId, deck.name, deck.commander, deck.list, undefined, undefined, {}, undefined, false, "session");
      } else {
        await api.addLocalAiSeat(roomId, seat, {
          name: deck.name, commander: deck.commander, decklist: deck.list, difficulty,
          ...(i === 0 ? { replace_own_seat: true } : {}),
        });
      }
      if (!cancelled()) checked();
    } catch (cause) {
      throw new Error(`${deck.commander} · ${errorMessage(cause, "Deck check failed.")}`);
    }
  }
  const submissions = await Promise.allSettled(lineup.map((deck, i) => watch && i === 0 ? undefined : submit(deck, i)));
  for (const result of submissions) if (result.status === "rejected") throw result.reason;
  if (watch && !cancelled()) await submit(lineup[0], 0);
}

function Portrait({ deck, index }: { deck: Deck; index: number }) {
  const [missing, setMissing] = useState(false);
  const illustration = ["fox", "hart", "drake", "goblin", "moth", "sprout"][index % 6];
  return <span className={styles.portrait} aria-hidden="true">
    <img className={styles.fallback} src={`/assets/figures/${illustration}.webp`} alt="" />
    {!missing && <img src={cardImageUrl({ n: deck.commander, cid: deck.cid }, "art_crop", 0, { preview: true })}
      onError={() => setMissing(true)} alt="" />}
  </span>;
}

export default function LocalAiDemo({ guest, onGuest, onRoom, onExit, initialDifficulty = defaultDifficulty }: Props) {
  const [mode, setMode] = useState<Mode>("duel");
  const [difficulty, setDifficulty] = useState<LocalAiLevel>(initialDifficulty);
  const [life, setLife] = useState(20);
  const [name, setName] = useState("Player");
  const [order, setOrder] = useState([0, 1, 2, 3]);
  const [phase, setPhase] = useState<"opening" | "checking" | "starting" | "cancelling">();
  const [count, setCount] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [problem, setProblem] = useState("");
  const [prepared, setPrepared] = useState<Table>();
  const alive = useRef(true);
  const pending = useRef(false);
  const cancelled = useRef(false);
  const watch = mode === "watch";
  const busy = Boolean(phase);
  const { size, start } = modes[mode];
  const lineup = order.slice(0, size).map(index => decks[index]);
  const primary = lineup[0];
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  useEffect(() => {
    if (!busy) return;
    const begin = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - begin) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  function choose(index: number) {
    // Keep the proposed matchup varied. The opponent menus still allow mirrors.
    setOrder(([mine, ...others]) => [index, ...others.map(value => value === index ? mine : value)]);
  }

  async function launch(custom: boolean) {
    if (pending.current || prepared || (!guest && !name.trim())) return;
    pending.current = true;
    cancelled.current = false;
    const stopped = () => !alive.current || cancelled.current;
    setProblem("");
    setCount(0);
    setSeconds(0);
    setPhase("opening");
    let temporary: string | undefined;
    let heartbeat: number | undefined;
    try {
      let player = guest;
      if (!player) {
        beginGuestSession();
        player = (await api.guest(name.trim())).guest;
        if (!alive.current) return;
        onGuest?.(player);
      }
      if (stopped()) return;
      const table = await api.createRoom(size, "invite");
      const id = table.room.room_id;
      temporary = id;
      if (stopped()) return;
      if (custom) {
        temporary = undefined;
        onRoom(table.room, table.invite_code, player);
        return;
      }
      setPhase("checking");
      heartbeat = window.setInterval(() => {
        if (!stopped()) void api.room(id).catch(() => {});
      }, 15000);
      await submitDecks(id, lineup, watch, difficulty, stopped, () => setCount(n => n + 1));
      if (stopped()) return;
      const { room } = await api.room(id);
      if (stopped()) return;
      if (!lineup.every((_, i) => room.seats.some(row => row.seat === "ABCD"[i] && row.deck && row.ready
        && (i === 0 && !watch ? row.mine : row.local_ai && row.local_ai_difficulty === difficulty)))) {
        // Leave reviewed-card and replacement choices to the usual room controls.
        temporary = undefined;
        setPrepared({ ...table, room });
        throw new Error("A seat or deck needs review. Open the prepared table to check it.");
      }
      // Once Start is sent it may have succeeded even if the connection drops.
      // Keep the table for recovery through the normal room polling path.
      temporary = undefined;
      setPhase("starting");
      try {
        const { game_id } = await api.start(id, { first_player: "random", starting_life: size === 2 ? life : 40 });
        if (alive.current) onRoom({ ...room, game_id }, table.invite_code, player);
      } catch (cause) {
        if (alive.current) setPrepared({ ...table, room });
        throw cause;
      }
    } catch (cause) {
      if (!stopped()) setProblem(errorMessage(cause, "Couldn’t prepare the table. Please try again."));
    } finally {
      window.clearInterval(heartbeat);
      if (temporary) await api.leaveRoom(temporary).catch(() => {});
      pending.current = false;
      if (alive.current) setPhase(undefined);
    }
  }

  return <main className={styles.demo} data-meridian-lobby="">
    <header>
      <img src={mark} alt="" />
      <span>Null Priority</span>
      <button type="button" disabled={busy} className="quiet-button" onClick={onExit}>Back to home</button>
    </header>
    <div className={styles.intro}>
      <div>
        <h1>Commander with Local AI</h1>
        <p>Play locally without a model or API key.</p>
      </div>
      <div role="group" aria-label="Game mode" className={styles.modes}>
        {(Object.keys(modes) as Mode[]).map(key => <button key={key} type="button" disabled={busy || !!prepared}
          aria-pressed={mode === key} onClick={() => setMode(key)}>{modes[key].label}</button>)}
      </div>
    </div>
    <div className={styles.layout}>
      <section aria-labelledby="local-ai-commander">
        <h2 id="local-ai-commander">{watch ? "Choose a commander for seat A" : "Choose your commander"}</h2>
        <div className={styles.gallery}>
          {decks.map((deck, index) => <button key={deck.cid} className={styles.tile} type="button"
            disabled={busy || !!prepared} aria-pressed={index === order[0]} onClick={() => choose(index)}>
            <Portrait deck={deck} index={index} />
            <span className={styles.caption}>
              <small>{deck.style}</small>
              <strong>{deck.commander}</strong>
              <span>{deck.plan}</span>
            </span>
          </button>)}
        </div>
        <details className={styles.list}>
          <summary>View {primary.name} · 100 cards</summary>
          <p>Commander · {primary.commander}</p>
          <pre>{primary.list}</pre>
        </details>
      </section>
      <aside className={styles.table} data-pod={size === 4 || undefined}>
        <h2>{watch ? "Observer table" : size === 2 ? "Duel" : "Free-for-all"}
          {size === 4 && <small>40 life each</small>}
        </h2>
        <fieldset disabled={busy || !!prepared}>
          <LocalAiDifficulty value={difficulty} onChange={setDifficulty}
            scope={watch ? "All four seats" : size === 4 ? "All three opponents" : "Your opponent"} />
          <div className={styles.seat}>
            <b>A</b>
            <div><small>{watch ? "Local AI" : guest?.display_name ?? "You"}</small><strong>{primary.commander}</strong></div>
          </div>
          {lineup.slice(1).map((deck, i) => {
            const seat = "BCD"[i];
            return <div key={seat} className={styles.seat}>
              <b>{seat}</b>
              <label><span className={styles.aiRole}>Local AI</span>
                <select value={deck.cid} aria-label={`Seat ${seat} commander`} onChange={event => {
                  const index = event.target.selectedIndex;
                  setOrder(old => old.map((value, j) => j === i + 1 ? index : value));
                }}>
                  {decks.map(option => <option key={option.cid} value={option.cid}>{option.commander}</option>)}
                </select>
              </label>
            </div>;
          })}
          {size === 2 && <label>Starting life
            <select value={life} onChange={event => setLife(Number(event.target.value))}>
              <option value={20}>20 life · Fast duel</option>
              <option value={40}>40 life · Longer duel</option>
            </select>
          </label>}
          {!guest && <label>Guest name
            <input autoComplete="nickname" maxLength={40} value={name} onChange={event => setName(event.target.value)} />
          </label>}
        </fieldset>
        <div className={styles.launch}>
          {problem && <p role="alert" className="error-banner">{problem}</p>}
          {phase && <p role="status">{phase === "opening" ? "Opening private table…"
            : phase === "checking" ? `Checking decks · ${count} of ${size} ready`
            : phase === "starting" ? "Starting game…" : "Closing table…"} <span aria-hidden="true"> · {seconds}s</span></p>}
          {prepared && guest ? <button type="button" onClick={() => onRoom(prepared.room, prepared.invite_code, guest)}>
            Open prepared table
          </button> : <>
            <button type="button" data-testid="local-ai-start" disabled={busy || (!guest && !name.trim())}
              onClick={() => void launch(false)}>{start}</button>
            {phase === "checking" || phase === "opening"
              ? <button type="button" className="quiet-button" onClick={() => {
                cancelled.current = true;
                setPhase("cancelling");
              }}>Cancel setup</button>
              : <button type="button" className="quiet-button" disabled={busy || (!guest && !name.trim())}
                onClick={() => void launch(true)}>Open custom table</button>}
          </>}
        </div>
        <p>At a custom table, choose <strong>Add Local AI</strong> to use a saved deck, paste a list or import a public link.</p>
        <p>{watch ? "You’ll see the public board and game log." : "Use Priority stops to choose when to respond."} Pause or resume from the Game menu.</p>
      </aside>
    </div>
  </main>;
}
