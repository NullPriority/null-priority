import { useEffect, useRef, useState } from "react";
import { api, type Room } from "../api";
import { selectedPrint } from "./selectedPrints";
import { modelId, pairings, starterInput, starters, type Starter } from "./starters";
import styles from "./tutorial.module.css";

export type FirstMatchProps = {
  onRoom: (room: Room, code: string) => void;
  onExit: () => void;
  onHome: () => void;
  permission?: boolean;
};

export default function FirstMatch({ onExit, onHome, permission, onRoom }: FirstMatchProps) {
  const [mine, pick] = useState(starters[0]);
  const [rival, chooseRival] = useState(starters[3]);
  const [size, setSize] = useState<2 | 4>(2);
  const [unavailable, markUnavailable] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [checked, setChecked] = useState<string[]>([]);
  const [elapsed, setElapsed] = useState(0);
  const alive = useRef(true);
  const request = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  const decks = pairings(mine, rival, size);
  function select(deck: Starter) {
    if (deck === rival) chooseRival(mine);
    pick(deck);
  }
  async function prepare() {
    if (!permission || request.current) return;
    request.current = true;
    setBusy(true);
    setProblem("");
    setChecked([]);
    setElapsed(0);
    const begin = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - begin) / 1000)), 1000);
    let refresh: number | undefined;
    let temporary: string | undefined;
    try {
      const created = await api.createRoom(size, "invite");
      const id = created.room.room_id;
      temporary = id;
      if (!alive.current) return;
      const settings = await api.codexSeats(id);
      if (!alive.current) return;
      if (!settings.enabled || !settings.connected) throw Error("Connect Codex in the lobby to play this match.");
      if (!settings.models.some(model => model.id === modelId && model.reasoning_efforts.includes("low"))) {
        throw Error("GPT-6.3 Astra with low reasoning is unavailable. You can still practice in the guided lesson.");
      }
      // Keep this host present during cold deck checks. Every seat is
      // independently validated by the server before the Start game step.
      refresh = window.setInterval(() => {
        if (alive.current) void api.room(id).catch(() => {});
      }, 15000);
      const submissions = await Promise.allSettled(decks.map(async (deck, i) => {
        const seat = "ABCD"[i];
        if (!i) await api.deck(id, deck.name, deck.commander, deck.list);
        else await api.addCodexSeat(id, seat, starterInput(deck));
        if (alive.current) setChecked(old => [...old, seat]);
      }));
      const rejected = submissions.find(result => result.status === "rejected");
      if (rejected?.status === "rejected") throw rejected.reason;
      if (!alive.current) return;
      const { room } = await api.room(id);
      if (!alive.current) return;
      if (!decks.every((_, i) => room.seats.some(row => row.seat === "ABCD"[i]
        && row.deck && (i === 0 ? row.mine : row.codex)))) {
        throw Error("One of the seats could not be prepared. Please try again.");
      }
      temporary = undefined;
      try{ localStorage.setItem("np:starter:"+room.room_id,"1"); }catch{ /* fallback art remains available */ }
      onRoom(room, created.invite_code);
    } catch (e) {
      if (alive.current) setProblem(e instanceof Error ? e.message : "Couldn’t prepare the table. Please try again.");
    } finally {
      window.clearInterval(refresh);
      window.clearInterval(timer);
      // Only our own unpublished practice lobby can reach this cleanup.
      if (temporary) await api.leaveRoom(temporary).catch(() => {});
      request.current = false;
      if (alive.current) setBusy(false);
    }
  }

  return <main className={styles.match} data-meridian-lobby="">
    <div className={styles.nav}>
      <button type="button" className="secondary-button" onClick={onExit}>← Tutorials</button>
      <button type="button" className="secondary-button" onClick={onHome}>Home</button>
    </div>
    <h1>Your first match</h1>
    <p>Choose your commander. Each deck has 100 cards and stays separate from your saved decks.</p>
    <div className={styles.setup}>
      <div className={styles.starters} role="group" aria-label="Your starter deck">
        {starters.map(deck => <button key={deck.name} type="button" disabled={busy}
          aria-pressed={deck === mine} onClick={() => select(deck)} className={styles.deck}>
          {!unavailable.includes(deck.cid) && <img
            src={"/api/v1/cards/" + deck.cid + "/image?size=normal&face=0&preview=true&fallback=true&printing=" + (selectedPrint(deck.cid)?.printing.scryfall_id ?? "")}
            alt="" onError={() => markUnavailable(old => [...old, deck.cid])} />}
          <span><small>{deck.style}{deck === mine ? " · Your deck" : ""}</small>
            <strong>{deck.commander}</strong><span>{deck.plan}</span></span>
        </button>)}
      </div>
      <section className={styles.pod} aria-label="Private match">
        <h2>Private table</h2>
        <div className={styles.mode} role="group" aria-label="Table size">{([2, 4] as const).map(n =>
          <button type="button" disabled={busy} key={n} onClick={() => setSize(n)} aria-pressed={size === n}>
            {n === 2 ? "Duel" : "Four players"}</button>)}</div>
        {size === 2 && <label>Opponent
          <select disabled={busy} value={rival.name}
            onChange={e => chooseRival(starters.find(d => d.name === e.target.value) ?? rival)}>
            {starters.filter(d => d !== mine).map(d => <option key={d.name} value={d.name}>{d.commander}</option>)}
          </select>
        </label>}
        <ol>{decks.map((deck, i) => <li key={deck.name}>
          <b>{"ABCD"[i]}</b><span>{deck.commander.split(",")[0]}</span><small>{busy
            ? (checked.includes("ABCD"[i]) ? "Ready" : "Checking") : i === 0 ? "You" : "Codex"}</small>
        </li>)}</ol>
        <p>GPT-6.3 Astra · Low reasoning</p>
        <p>Codex uses the connected account’s allowance. Review the seats in the lobby, then choose <strong>Start game</strong> to begin.</p>
        {problem && <p role="alert">{problem}</p>}
        {permission === false ? <>
          <p role="status">This account needs permission to host Codex players. Guided lessons are available to everyone.</p>
          <button onClick={onExit} type="button">Back to tutorials</button>
        </> : <button disabled={busy || !permission} type="button" onClick={() => void prepare()}>
          {busy ? "Preparing table…" : permission ? "Set up private match" : "Checking permissions…"}
        </button>}
        {busy && <p role="status">{checked.length} of {size} decks ready · {elapsed}s</p>}
      </section>
    </div>
  </main>;
}
