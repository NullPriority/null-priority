import { useLayoutEffect, useRef, useState } from "react";
import type { LocalAiLevel, MatchRules } from "./api/types/rooms";
import { activePick, featured, initialSeat, useStarters, type Pick, type Seat, type Selection } from "./duelDecks";
import { DuelDeckPicker } from "./DuelDeckPicker";
import { DeckArt } from "./deckLibrary/DeckArt";
import { LocalAiDifficulty } from "./LocalAiDifficulty";
import { MatchRulesPicker, TableMapPicker } from "./RoomGameSetup";
import { ServiceNotices } from "./ServiceNotices";
import { useLocalTable, type TableLauncherProps } from "./useLocalTable";
import mark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import styles from "./duel.module.css";

function MatchSeat({ label, pick, active, edit }: {
  label: Seat; pick?: Pick; active: boolean; edit: () => void;
}) {
  return <button type="button" className={styles.seat} aria-pressed={active} onClick={edit}
    aria-label={`Change ${label === "You" ? "your deck" : "bot deck"} · ${pick?.commander || pick?.name || "Choose deck"}`}>
    <span className={styles.avatar}><DeckArt faces={pick?.art} eager /></span>
    <span><small>{label}</small><strong>{pick?.commander || pick?.name || "Choose deck"}</strong></span>
    <span className={styles.change}>Change</span>
  </button>;
}

export default function Duel(props: TableLauncherProps) {
  const { guest, onExit, onRoom, drafts } = props;
  const Shell = drafts ? "section" : "main";
  const memory = drafts ?? props.launcherDrafts;
  const previous = memory?.current.duel;
  const [map, setMap] = useState(previous?.map ?? "tide");
  const { phase, busy, problem, prepared, count, seconds, cancel, launch } = useLocalTable(props, map);
  const catalog = useStarters();
  const [seat, setSeat] = useState<Seat>(previous?.seat ?? "You");
  const [mine, setMine] = useState(() => previous?.mine ?? initialSeat());
  const [theirs, setTheirs] = useState(() => previous?.theirs ?? initialSeat());
  const [name, setName] = useState("");
  const [difficulty, setDifficulty] = useState<LocalAiLevel>(previous?.difficulty ?? props.initialDifficulty ?? 5);
  const [life, setLife] = useState(previous?.life ?? 40);
  const [rules, setRules] = useState<MatchRules>(previous?.rules ?? "reference");
  useLayoutEffect(() => {
    if (memory) memory.current.duel = { seat, mine, theirs, difficulty, life, map, rules };
  }, [memory, seat, mine, theirs, difficulty, life, map, rules]);
  const heading = useRef<HTMLHeadingElement>(null);
  const setup = useRef<HTMLElement>(null);
  function resolvePick(selection: Selection, fallback: number) {
    // A return visit fetches a fresh catalog. Rebind by identity so the
    // picker has one tile per deck and launches the current list.
    const prior = selection.source === "Featured" && selection.featured;
    if (!prior) return activePick(selection, catalog.decks[fallback]);
    const current = catalog.decks.find(deck => deck.cid === prior.key);
    return current && featured(current);
  }
  const human = resolvePick(mine, 0);
  const opponent = resolvePick(theirs, human?.key === catalog.decks[1]?.cid ? 0 : 1);
  const yours = seat === "You";
  const selected = yours ? human : opponent;
  const locked = busy || !!prepared;
  const missing = !human ? "Choose your deck" : !opponent ? "Choose a bot deck"
    : !guest && !name.trim() ? "Enter a guest name" : "";
  function change(next: Selection) {
    if (yours) setMine(next);
    else setTheirs(next);
  }
  function edit(next: Seat) {
    setSeat(next);
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView({ block: "nearest" });
  }
  const state = phase === "checking" ? `Checking decks · ${count} of 2 ready`
    : phase === "starting" ? "Preparing the battlefield…"
    : phase === "opening" ? "Opening a private table…" : "Closing table…";

  const otherModes = !busy && <a href="#/local-ai">Four-player &amp; observer modes <span aria-hidden="true">→</span></a>;
  return <Shell className={styles.duel} data-meridian-lobby="" data-testid="duel" data-embedded={drafts && true}>
    <div className={styles.shell}>
      {!drafts && <header className={styles.brand}>
        <button type="button" disabled={busy} onClick={onExit} aria-label="Back to home">
          <img src={mark} alt="" /> Null Priority
        </button>
        {otherModes}
      </header>}
      <div className={styles.intro}>
        {!drafts && <div>
          <small className={styles.eyebrow}>1v1 Commander</small>
          <h1>Play a bot</h1>
        </div>}
        <p>{drafts ? "Bring your own deck or choose a matchup for a private 1v1 Commander duel."
          : "Try a matchup or bring your own deck. Play at your pace, with a private table and a full game log."}</p>
        {drafts && otherModes}
      </div>
      <div className={styles.layout}>
        <section className={styles.library} aria-labelledby="choose-deck">
          <div className={styles.titleRow}>
            <h2 ref={heading} id="choose-deck" tabIndex={-1}>{yours ? "Your deck" : "Bot deck"}</h2>
            <button type="button" className={styles.editOther} disabled={locked}
              onClick={() => edit(yours ? "Bot" : "You")}>{yours ? "Choose bot deck" : "Choose your deck"} <span aria-hidden="true">→</span></button>
          </div>
          <fieldset disabled={locked}>
            <DuelDeckPicker key={seat} owner={guest?.guest_id} value={yours ? mine : theirs}
              change={change} selected={selected} catalog={catalog} />
          </fieldset>
        </section>
        <aside ref={setup} className={styles.setup} aria-labelledby="duel-setup">
          <h2 id="duel-setup">Matchup</h2>
          <fieldset disabled={locked}>
            <div className={styles.seats}>
              <MatchSeat label="You" pick={human} active={yours} edit={() => edit("You")} />
              <span aria-hidden="true" className={styles.vs}>vs</span>
              <MatchSeat label="Bot" pick={opponent} active={!yours} edit={() => edit("Bot")} />
            </div>
            {rules === "reference" && <LocalAiDifficulty value={difficulty} onChange={setDifficulty} scope="Your opponent" />}
            <div className={styles.fields}>
              <label>Starting life
                <select value={life} onChange={event => setLife(Number(event.target.value))}>
                  <option value={40}>40 life</option><option value={20}>20 life</option>
                </select>
              </label>
              {guest ? !drafts && <div className={styles.account}><span>Playing as</span><b>{guest.display_name}</b></div>
                : <label>Guest name
                  <input required placeholder="Your name" autoComplete="nickname" maxLength={40} value={name} onChange={event => setName(event.target.value)} />
                </label>}
            </div>
            <MatchRulesPicker value={rules} change={setRules} nativeMatches={props.nativeMatches}
              nativePriority={props.nativePriority} disabled={locked} />
            {props.meridian && <TableMapPicker value={map} busy={locked} choose={setMap} />}
          </fieldset>
          <div className={styles.launch}>
            {!locked && human && opponent && <button className={styles.details} type="button"
              aria-label="Review matchup and settings" onClick={() => setup.current?.scrollIntoView({ block: "start" })}>
              <span>{(human.commander || human.name).split(",")[0]}</span>
              <i>vs</i><span>{(opponent.commander || opponent.name).split(",")[0]}</span>
              <b>Settings</b>
            </button>}
            {problem && <p role="alert">{problem}</p>}
            {phase && <div className={styles.pending}>
              <span role="status">{state}</span>
              <span aria-hidden="true">{seconds}s</span>
              <progress aria-label="Duel setup" max={4} value={phase === "checking" ? count + 1 : phase === "starting" ? 3 : undefined} />
            </div>}
            {prepared && guest ? <button type="button" onClick={() => onRoom(prepared.room, prepared.invite_code, guest, prepared.rules)}>
              Open prepared table
            </button> : busy ? (phase === "opening" || phase === "checking") &&
              <button type="button" className="quiet-button" onClick={cancel}>Cancel setup</button>
              : <button type="button" data-testid="local-ai-start" disabled={!!missing}
                onClick={() => human && opponent && void launch({
                  lineup: [human.deck, opponent.deck], life, name, difficulty, map: props.meridian ? map : undefined, watch: false, rules,
                })}>{missing || "Start duel"} {!missing && <span aria-hidden="true">→</span>}</button>}
          </div>
        </aside>
      </div>
      {!drafts && <ServiceNotices entry={!guest} />}
    </div>
  </Shell>;
}
