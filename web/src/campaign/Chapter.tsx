import { lazy, Suspense, useEffect, useRef, useState, type RefObject } from "react";
import type { LobbyNavigationGuard } from "../lobbyRoutes";
import { Icon } from "./CampaignIcons";
import { Dialog } from "./Collection";
import { Encounter, Scout } from "./Encounter";
import { Frontier } from "./Frontier";
import { Market } from "./Market";
import { PreviewPack } from "./PreviewPack";
import { Rewards, Result } from "./Rewards";
import type { CampaignSave, Choice, Controls, Section } from "./types";
import "./frontier.css";

const Preparation = lazy(() => import("./Preparation"));
const sections: [Section, string][] = [
  ["map", "Frontier"], ["deck", "Deck"], ["market", "Shop"], ["rewards", "Rewards"], ["scout", "Boss"],
];

type Props = Controls & {
  save: CampaignSave; onGame: (id: string) => void; dirty: boolean; setDirty: (value: boolean) => void;
  allowLeave: () => boolean; navigationGuard?: RefObject<LobbyNavigationGuard | null>;
};

function LockedEncounter({ save, state, busy, apply, onGame, catalog }: Props) {
  const [restart, setRestart] = useState(false);
  const interrupted = save.status === "interrupted";
  if (interrupted && !state.active) {
    return <section className="em-panel em-stack">
      <span className="em-kicker">Save compatibility</span>
      <h2>Review the updated card catalog</h2>
      <p>{save.issue}</p>
      <p>The game will check your saved cards and loadouts against the installed catalog.
        Your commander and progress stay in place. If a card is unavailable, your original save is preserved.</p>
      <div className="em-actions"><button type="button" className="em-primary" disabled={busy}
        onClick={() => void apply({ op: "resume", restart: true })}>Recheck saved cards</button></div>
    </section>;
  }
  const title = state.active?.title ?? "Expedition";
  const resume = () => save.game_id && save.status === "playing" ? onGame(save.game_id) : void apply({ op: "resume" });
  return <section className="em-panel em-lock em-stack">
    <span className="em-kicker"><Icon name="shield" /> {interrupted ? "Duel interrupted" : "Encounter in progress"}</span>
    <h2>{title}</h2>
    {state.active && <p>{catalog.enemies[state.active.enemy].plan}</p>}
    <p>Your loadout and the opposing deck are locked. Returning to the map does not concede the duel.</p>
    {save.issue && <p role="alert">{save.issue}</p>}
    <div className="em-inline">
      <button type="button" className="em-primary" disabled={busy} onClick={resume}>Resume duel <Icon name="arrow" /></button>
      <button type="button" className="em-quiet" disabled={busy} onClick={() => void apply({ op: "sync" })}>Check result</button>
      {interrupted && <button type="button" className="em-quiet" disabled={busy} onClick={() => setRestart(true)}>
        Restart interrupted duel</button>}
    </div>
    {restart && <Dialog title="Replay this encounter?" busy={busy} onClose={() => setRestart(false)}>
      <p>Restart from the beginning with the same locked decks and seed. Unsaved moves in the interrupted duel will be lost.
        Your expedition and its rewards stay unresolved.</p>
      <div className="em-actions">
        <button className="em-quiet" type="button" disabled={busy} onClick={() => setRestart(false)}>Cancel</button>
        <button className="em-primary" type="button" disabled={busy} onClick={() => {
          setRestart(false);
          void apply({ op: "resume", restart: true });
        }}>Restart this duel</button>
      </div>
    </Dialog>}
  </section>;
}

export function Chapter(props: Props) {
  const { state, catalog, apply, busy, save, dirty, setDirty, allowLeave, navigationGuard } = props;
  const unviewed = state.packs.filter(pack => !pack.presented).length;
  const rewards = unviewed + Number(Boolean(state.pending));
  const [section, setSection] = useState<Section>(() => rewards && !state.active ? "rewards" : "map");
  const [choice, setChoice] = useState<Choice>();
  const [place, setPlace] = useState<{ step: number; id: string }>();
  const [acquired, setAcquired] = useState<string[]>([]);
  const [dismissed, setDismissed] = useState<string>();
  const heading = useRef<HTMLHeadingElement>(null);
  const controls: Controls = { state, catalog, apply, busy };
  const locked = Boolean(state.active) || ["playing", "committed", "interrupted"].includes(save.status);
  useEffect(() => {
    if (!dirty) return;
    function beforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", beforeUnload);
    if (navigationGuard) navigationGuard.current = leave => { if (allowLeave()) leave(); };
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
      if (navigationGuard) navigationGuard.current = null;
    };
  }, [dirty, navigationGuard, allowLeave]);
  useEffect(() => {
    if (locked) {
      setChoice(undefined);
      setSection("map");
    }
  }, [locked]);
  useEffect(() => { setChoice(undefined); }, [save.revision]);
  const go = (next: Section) => {
    if (busy || section === next || !allowLeave()) return;
    setDirty(false);
    setSection(next);
    setChoice(undefined);
    heading.current?.focus();
  };
  const edit = (cards: string[]) => {
    setAcquired(cards);
    setSection("deck");
    heading.current?.focus();
  };
  const commander = catalog.cards[catalog.starters[state.starter].deck.commander];
  return <div className="em-chapter" data-section={locked ? "locked" : section}>
    <div className="em-row em-chapter-title">
      <div className="em-stack">
        <span className="em-kicker">Chapter I</span>
        <h1 ref={heading} tabIndex={-1}>{catalog.chapter}</h1>
      </div>
      <div className="em-inline">
        <span className="em-hint">{commander.name} · {state.selected} loadout</span>
        {!locked && (section !== "rewards" || state.packs.length === 0) &&
          <PreviewPack catalog={catalog} starter={state.starter} />}
      </div>
    </div>
    {locked ? <LockedEncounter {...props} /> : <>
      <nav className="em-nav" aria-label="Campaign">
        {sections.map(([id, label]) => <button type="button" key={id} disabled={busy} onClick={() => go(id)}
          aria-current={section === id ? "page" : undefined}><Icon name={id} size={18} />
          <span>{label}</span>{id === "rewards" && rewards > 0 && <b>{rewards}</b>}</button>)}
      </nav>
      {save.issue && <p role="alert">{save.issue}</p>}
      {section === "map" && <>
        {state.last_result && dismissed !== state.last_result.id &&
          <Result catalog={catalog} result={state.last_result} onDismiss={() => setDismissed(state.last_result?.id)} />}
        <Frontier {...controls} onEncounter={setChoice} go={go}
          location={place?.step === state.step ? place.id : undefined}
          setLocation={id => setPlace({ step: state.step, id })} />
      </>}
      {section === "scout" && <Scout {...controls} onEncounter={setChoice} go={go} />}
      {section === "deck" && <Suspense fallback={<p role="status">Opening your deck…</p>}>
        <Preparation {...controls} key={save.revision} onDirty={setDirty} recent={acquired} />
      </Suspense>}
      {section === "market" && <Market {...controls} onEdit={edit} />}
      {section === "rewards" && <Rewards {...controls} onEdit={edit} onMap={() => go("map")} />}
      {choice && <Encounter {...controls} choice={choice} onClose={() => setChoice(undefined)} />}
    </>}
  </div>;
}
