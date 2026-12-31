import { Component, lazy, Suspense, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { arrivalStyles, entries, useArrivalAppearance } from "./arrivalAppearance";
import { prefersReducedMotion, reducedMotionQuery } from "../reducedMotion";
import { useMeridianDeviceOptions } from "./renderingOptions";
import { milestones, progress, ranks, readLook, saveLook, useKeeperAccess, type DeckLook } from "./deckAppearance";
import { allowed, families, slots, styleFor, themes } from "./motion/effectLibrary";
import { availableFigures, defaultFigure, roster } from "./motion/figureCatalog";
import { worldIds, worlds, worldSetting } from "./scene/worlds";
import { evolves, sleeveName, sleeveStyles, stockSleeve } from "./sleeveArt";
import { SleeveLight } from "./SleeveLight";
import styles from "./deckAppearance.module.css";

const Figure = lazy(() => import("./scene/FigureStage").then(({ FigureStage }) => ({ default: FigureStage })));
const Entry = lazy(() => import("./scene/DeckStage"));
const panels = ["Sleeves", "Character", "Entry effects", "Spells & table"] as const;
type Panel = typeof panels[number];
type Props = { guest: string; deck?: string; embedded?: boolean; defaultSummary?: string; name: string; onSaved?: () => void };

class Preview extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? <small>3D preview unavailable</small> : this.props.children;
  }
}

const tint = (color: string) => ({ "--tone": color }) as CSSProperties;

export function DeckAppearance(props: Props) {
  const [open, setOpen] = useState(false);
  if (props.embedded) return <Studio {...props} />;
  return <>
    {props.defaultSummary ? <button type="button" className="secondary-button" aria-haspopup="dialog"
      aria-label={props.name} aria-description={props.defaultSummary} onClick={() => setOpen(true)}>
      {props.name}<span>{props.defaultSummary}</span>
    </button> : <button className={styles.trigger} type="button" onClick={() => setOpen(true)} aria-haspopup="dialog">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
        <path d="M5 6 2 7l4 14 8-2M7 3h12v15H7z"/><path fill="currentColor" d="M13 6 14 9 17 10 14 11 13 14 12 11 9 10 12 9Z"/>
      </svg>
      Deck style
    </button>}
    {open && <Studio {...props} close={() => setOpen(false)} />}
  </>;
}

function Studio({ guest, deck, name, close, onSaved, embedded }: Props & { close?: () => void }) {
  const title = useId();
  const [saved, setSaved] = useState(false);
  const canUseKeeper = useKeeperAccess(guest);
  const figures = availableFigures(canUseKeeper);
  const inherited = deck ? readLook(guest, undefined, canUseKeeper) : {};
  const dialog = useRef<HTMLDialogElement>(null);
  const [panel, select] = useState<Panel>("Sleeves");
  const [look, set] = useState<DeckLook>(() => readLook(guest, deck, canUseKeeper));
  const [sampleRank, show] = useState<number>();
  const [start, play] = useState<number>();
  const [problem, report] = useState(false);
  const device = useMeridianDeviceOptions(guest);
  const defaults = useArrivalAppearance();
  const [systemReduced, reduced] = useState(() => prefersReducedMotion(window));
  const reduce = systemReduced || !device.motion;
  const figure = look.figure ?? inherited.figure ?? defaultFigure("A");
  const entry = look.entry ?? inherited.entry ?? defaults.style;
  const tableSleeve = device.sleeve.active?.sleeve;
  const sleeve = look.sleeve ?? inherited.sleeve ?? tableSleeve?.style ?? "Meridian";
  const track = evolves(sleeve) ? sleeve : "Eclipse";
  const earned = progress(guest, track);
  const sample = sampleRank ?? earned.rank;
  const face = sleeve === "Custom" ? tableSleeve! : stockSleeve(sleeve, sample);
  const effects = look.effects ?? inherited.effects ?? device.effects;
  const palette = panel === "Character" ? roster[figure].accent : panel === "Entry effects" ? entries[entry].tint
    : panel === "Spells & table" && look.environment && Object.hasOwn(worlds, look.environment)
      ? worlds[look.environment as keyof typeof worlds].fire : sleeve === "Nightbloom" ? "#e180ff" : "#73dece";
  const heading = panel === "Character" ? roster[figure].name : panel === "Entry effects" ? entries[entry].name : sleeveName(sleeve);
  const sub = panel === "Character" ? roster[figure].line : panel === "Entry effects" ? entries[entry].line
    : evolves(sleeve) ? ranks[sleeve][sample] + (sample !== earned.rank ? " · Preview" : "") : "Null Priority";
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    const media = reducedMotionQuery(window);
    const change = () => { reduced(media.matches); play(undefined); };
    media.addEventListener("change", change);
    return () => { media.removeEventListener("change", change); node?.close(); };
  }, []);

  function dismiss() {
    dialog.current?.close();
    close?.();
  }

  function equip() {
    if (saveLook(guest, deck, look, canUseKeeper)) { report(false); setSaved(true); onSaved?.(); dismiss(); }
    else report(true);
  }
  const item = <K extends keyof DeckLook,>(key: K, value: DeckLook[K]) => {
    setSaved(false);
    set(old => ({ ...old, [key]: value }));
    play(undefined);
  };
  const body = <>
    <header>
      <div><small>{deck ? "Deck style" : "Your defaults"}</small><h2 id={title}>{name}</h2></div>
      {close && <button type="button" aria-label="Close deck style" onClick={dismiss}>×</button>}
    </header>
    <div className={styles.content}>
      <section className={styles.display} style={tint(palette)} aria-label="Preview">
        <div className={styles.stage}>
          <div className={styles.orbit} />
          <Preview>
            <Suspense fallback={<small>Preparing preview…</small>}>
              {panel === "Character" && <Figure model={figure} motion={!reduce} yaw={-.12} zoom={1.14} />}
              {panel === "Entry effects" && <Entry entry={entry} start={start} />}
            </Suspense>
          </Preview>
          {panel !== "Character" && <span className={styles.print} data-still={reduce || undefined} data-entry={panel === "Entry effects" || undefined}
            key={sleeve + sample + panel + (start ?? "")}>
            <img src={face.image} alt={sleeveName(sleeve) + " card back"} />
            {panel === "Sleeves" && !reduce && evolves(sleeve) && <SleeveLight sleeve={face} />}
          </span>}
        </div>
        <div className={styles.legend} aria-live="polite">
          <h3>{heading}</h3>
          <span>{sub}</span>
          {panel === "Entry effects" && (reduce ? <small>Still preview · Reduced motion</small>
            : <button type="button" onClick={() => play(performance.now())}>Replay entry</button>)}
        </div>
      </section>
      <div className={styles.options}>
        <nav aria-label="Customize deck">
          {panels.map(id => <button type="button" key={id} aria-pressed={panel === id} onClick={() => { select(id); play(undefined); }}>{id}</button>)}
        </nav>
        <div className={styles.choices} key={panel}>
          {panel === "Sleeves" && <>
            <div className={styles.sleeves}>
              {sleeveStyles.map(id => <button type="button" key={id} aria-label={sleeveName(id)} aria-pressed={id === look.sleeve}
                onClick={() => { item("sleeve", id); show(undefined); }}>
                <img alt="" src={stockSleeve(id, evolves(id) ? progress(guest, id).rank : 0).image} />
                {sleeveName(id)}
                {evolves(id) && <small>{progress(guest, id).points}/10</small>}
              </button>)}
            </div>
            <div className={styles.progress}>
              <div><strong>{track}</strong><span>{ranks[track][earned.rank]} · {earned.points === 10 ? "Complete" : earned.points + " / 10 points"}</span></div>
              <progress aria-label={track + " progress"} max={10} value={earned.points} />
              <p>First turn +1 · Win +1 more. Unlock new art for your next game. Select a stage to preview it.</p>
              <div className={styles.ranks}>
                {milestones.map((at, i) => <button key={at} type="button" aria-pressed={sleeve === track && sample === i}
                  onClick={() => { item("sleeve",track); show(i); }}>
                  <img alt="" src={stockSleeve(track, i).image}/>
                  <span>{ranks[track][i]}<small>{at === 0 ? "Start" : at + (at === 1 ? " point" : " points")}</small></span>
                </button>)}
              </div>
              {sleeve === track ? <p>{sample !== earned.rank ? "Preview only · " : ""}Equipped stage · {ranks[track][earned.rank]}
                {earned.games > 0 && " · " + earned.games + (earned.games === 1 ? " game" : " games") +
                  " · " + earned.wins + (earned.wins === 1 ? " win" : " wins")}</p>
                : <p>Choose Eclipse or Nightbloom to level up a sleeve.</p>}
            </div>
            <button type="button" aria-pressed={!look.sleeve} onClick={() => { item("sleeve",undefined); show(undefined); }}>{deck ? "Use profile sleeve" : "Use my table sleeve"}</button>
          </>}
          {panel === "Character" && <>
            <p>A figure you share at the table takes precedence.</p>
            <div className={styles.grid}>
              {figures.map(id => <button type="button" key={id} style={tint(roster[id].accent)} aria-pressed={id === look.figure}
                onClick={() => item("figure", id)}>{roster[id].name}</button>)}
              <button type="button" aria-pressed={!look.figure} onClick={() => item("figure", undefined)}>{deck ? "Use profile character" : "Use seat figure"}</button>
            </div>
          </>}
          {panel === "Entry effects" && <>
            <p>Match a permanent’s entry to its card colors, or choose one signature effect for every color.</p>
            <div className={styles.grid}>
              {arrivalStyles.map(id => <button type="button" key={id} style={tint(entries[id].tint)}
                aria-pressed={look.entry === id} onClick={() => item("entry", id)}>{entries[id].name}</button>)}
              <button type="button" aria-pressed={!look.entry} onClick={() => item("entry",undefined)}>{deck ? "Use profile entry effect" : "Table default"}</button>
            </div>
          </>}
          {panel === "Spells & table" && <>
            <label>Table environment
              <select value={look.environment ?? ""} onChange={event => item("environment",event.target.value ? worldSetting(event.target.value) : undefined)}>
                <option value="">{deck ? "Use profile environment" : "Table default"}</option><option value="random">Match the table</option>
                {worldIds.map(id => <option value={id} key={id}>{worlds[id].name}</option>)}
                <option value="quiet">Quiet felt</option>
              </select>
            </label>
            <div className={styles.grid}>
              {slots.map(slot => <label key={slot}>{families[slot]}
                <select value={styleFor(slot, effects)} onChange={event => {
                  const skin = allowed[slot].find(key => event.target.value === key);
                  if (skin) item("effects", { ...effects, [slot]: skin });
                }}>
                  {allowed[slot].map(id => <option key={id} value={id}>{themes[id].label}</option>)}
                </select>
              </label>)}
            </div>
            <button type="button" aria-pressed={!look.effects} onClick={() => item("effects",undefined)}>{deck ? "Use profile spell effects" : "Use my table spell effects"}</button>
          </>}
        </div>
      </div>
    </div>
    <footer>
      <div>{problem ? <span role="alert">Couldn’t save. Check browser storage.</span>
        : saved ? <span role="status">{deck ? "Deck style saved." : "Default deck style saved."}</span>
        : deck ? "Unset choices follow your profile on this device." : "Applies on this device wherever a deck has no override."}</div>
      <button type="button" onClick={() => { setSaved(false); set({}); show(undefined); play(undefined); }}>Reset all</button>
      <button type="button" className={styles.apply} onClick={equip}>Save style</button>
    </footer>
  </>;
  return embedded
    ? <section className={styles.modal + " " + styles.embedded} aria-labelledby={title}>{body}</section>
    : <dialog className={deck ? styles.modal : styles.modal + " profile-deck-defaults"} ref={dialog} aria-labelledby={title}
        onCancel={event => { event.preventDefault(); dismiss(); }}>{body}</dialog>;
}
