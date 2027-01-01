import { useLayoutEffect, useState } from "react";
import { useLocalTable, type TableLauncherProps } from "./useLocalTable";
import type { LocalAiLevel, MatchRules } from "./api/types/rooms";
import { defaultDifficulty, LocalAiDifficulty } from "./LocalAiDifficulty";
import { DeckChoice } from "./deckLibrary/DeckChoice";
import { defaultMatchRules, MatchRulesPicker } from "./RoomGameSetup";
import mark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import decks from "./localAiDecks.json";
import styles from "./localAi.module.css";

const modes = {
  duel: { label: "1v1 duel", start: "Start duel", size: 2 },
  pod: { label: "You + 3 AI", start: "Start four-player game", size: 4 },
  watch: { label: "Watch 4 AI", start: "Watch game", size: 4 },
} as const;
type Mode = keyof typeof modes;
export default function LocalAiDemo(props: TableLauncherProps) {
  const { guest, onRoom, onExit, initialDifficulty = defaultDifficulty, drafts } = props;
  const Shell = drafts ? "section" : "main";
  const memory = drafts ?? props.launcherDrafts;
  const previous = memory?.current.demo?.initial === initialDifficulty ? memory.current.demo : undefined;
  const { phase, count, busy, problem, prepared, seconds, cancel, launch } = useLocalTable(props);
  const [mode, setMode] = useState<Mode>(previous?.mode ?? "duel");
  const [difficulty, setDifficulty] = useState<LocalAiLevel>(previous?.difficulty ?? initialDifficulty);
  const [life, setLife] = useState(previous?.life ?? 20);
  const [name, setName] = useState("");
  const [order, setOrder] = useState(previous?.order ?? [0, 1, 2, 3]);
  const [rules, setRules] = useState<MatchRules>(previous?.rules ?? defaultMatchRules(props.nativeMatches));
  useLayoutEffect(() => {
    if (memory) memory.current.demo = { initial: initialDifficulty, mode, difficulty, life, order, rules };
  }, [memory, initialDifficulty, mode, difficulty, life, order, rules]);
  const watch = mode === "watch";
  const { size, start } = modes[mode];
  const lineup = order.slice(0, size).map(index => decks[index]);
  const primary = lineup[0];
  const setup = { lineup, life, name, watch, difficulty, rules };

  function choose(index: number) {
    // Keep the proposed matchup varied. The opponent menus still allow mirrors.
    setOrder(([mine, ...others]) => [index, ...others.map(value => value === index ? mine : value)]);
  }

  const home = <button type="button" disabled={busy} className="quiet-button" onClick={onExit}>Back to home</button>;
  return <Shell className={styles.demo} data-meridian-lobby="" data-embedded={drafts && true}>
    {!drafts && <header>
      <img src={mark} alt="" />
      <span>Null Priority</span>
      {home}
    </header>}
    <div className={styles.intro}>
      {drafts ? home : <div>
        <h1>Commander with Local AI</h1>
        <p>Play locally without a model or API key.</p>
      </div>}
      <div role="group" aria-label="Game mode" className={styles.modes}>
        {(Object.keys(modes) as Mode[]).map(key => <button key={key} type="button" disabled={busy || !!prepared}
          aria-pressed={mode === key} onClick={() => setMode(key)}>{modes[key].label}</button>)}
      </div>
    </div>
    <div className={styles.layout}>
      <section aria-labelledby="local-ai-commander">
        <h2 id="local-ai-commander">{watch ? "Choose a commander for seat A" : "Choose your commander"}</h2>
        <div className={styles.gallery}>
          {decks.map((deck, index) => <DeckChoice key={deck.cid} busy={busy || !!prepared}
            deck={{ id: deck.cid, name: deck.name, commanders: [deck.commander],
              commander_art: [{ name: deck.commander, cid: deck.cid }] }}
            selected={index === order[0]} choose={() => choose(index)}
            heading={deck.commander} strategy={deck.style} />)}
        </div>
        <details className={styles.list}>
          <summary>View {primary.name} · 100 cards</summary>
          <p>Commander · {primary.commander}</p>
          <p>{primary.plan}</p>
          <pre>{primary.list}</pre>
        </details>
      </section>
      <aside className={styles.table} data-pod={size === 4 || undefined}>
        <h2>{watch ? "Observer table" : size === 2 ? "Duel" : "Free-for-all"}
          {size === 4 && <small>40 life each</small>}
        </h2>
        <fieldset disabled={busy || !!prepared}>
          {rules === "reference" && <LocalAiDifficulty value={difficulty} onChange={setDifficulty}
            scope={watch ? "All four seats" : size === 4 ? "All three opponents" : "Your opponent"} />}
          <div className={styles.seat}>
            <b>A</b>
            <div><small>{watch ? "Local AI" : drafts ? "You" : guest?.display_name ?? "You"}</small><strong>{primary.commander}</strong></div>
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
            <input required placeholder="Your name" autoComplete="nickname" maxLength={40} value={name} onChange={event => setName(event.target.value)} />
          </label>}
          <MatchRulesPicker value={rules} change={setRules} nativeMatches={props.nativeMatches}
            nativePriority={props.nativePriority} disabled={busy || !!prepared} />
        </fieldset>
        <div className={styles.launch}>
          {problem && <p role="alert" className="error-banner">{problem}</p>}
          {phase && <p role="status">{phase === "opening" ? "Opening private table…"
            : phase === "checking" ? `Checking decks · ${count} of ${size} ready`
            : phase === "starting" ? "Starting game…" : "Closing table…"} <span aria-hidden="true"> · {seconds}s</span></p>}
          {prepared && guest ? <button type="button" onClick={() => onRoom(prepared.room, prepared.invite_code, guest, prepared.rules)}>
            Open prepared table
          </button> : <>
            <button type="button" data-testid="local-ai-start" disabled={busy || (!guest && !name.trim())}
              onClick={() => void launch(setup)}>{start}</button>
            {phase === "checking" || phase === "opening"
              ? <button type="button" className="quiet-button" onClick={cancel}>Cancel setup</button>
              : <button type="button" className="quiet-button" disabled={busy || (!guest && !name.trim())}
                onClick={() => void launch(setup, true)}>Open custom table</button>}
          </>}
        </div>
        <p>At a custom table, choose <strong>Add Local AI</strong> to use a saved deck, paste a list or import a public link.</p>
        <p>{watch ? "You’ll see the public board and game log." : "Use Priority stops to choose when to respond."} Pause or resume from the Game menu.</p>
      </aside>
    </div>
  </Shell>;
}
