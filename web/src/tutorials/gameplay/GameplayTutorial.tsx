import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { cardImageUrl } from "../../CardSurface";
import { ManaText } from "../../ManaText";
import MeridianFrame from "../../tabletop/MeridianFrame";
import { Fan } from "../../tabletop/Fan";
import { ConfirmMeridianBlockers } from "../../tabletop/MeridianCombat";
import { MeridianOpeningHandActions, MeridianPriorityActions, PriorityButtonCluster } from "../../tabletop/PriorityButtonCluster";
import type { SceneCard, SceneSeat } from "../../tabletop/scene/boardLayout";
import { cards, players, type Card, type Seat } from "./positions";
import { chapters, feedback, lessons, selectAttacker, team, type Attacker, type Step } from "./course";
import styles from "./gameplay.module.css";

interface Props {
  onExit: () => void;
  onComplete: () => void;
  onPractice: () => void;
}

const names = new Map(Object.entries(cards).map(([key, card]) => [key, card.name]));
function image(key: Card) {
  const { name, cid } = cards[key];
  return cardImageUrl({ n: name, cid }, "normal", 0, { preview: true });
}
function seatRows(step: Step): SceneSeat[] {
  const board = step.board;
  return (["A", "B", "C", "D"] as Seat[]).flatMap(id => {
    const side = board[id];
    if (!side) return [];
    const { name: playerName, accent, commander, land } = players[id];
    const name = id === "B" && !board.C ? "Your opponent" : playerName;
    const command = !side.creatures?.includes(commander) && !board.stack?.includes(commander);
    const grave = side.grave ?? [];
    const lands = side.lands ?? 0;
    const creatures = side.creatures ?? [];
    const support = side.support ?? [];
    const hand = id === "A" ? board.hand.length : side.hiddenCount ?? (step.chapter < 2 ? 7 : 3);
    function face(key: Card): SceneCard {
      return {
        id: key, name: cards[key].name, art: image(key), stats: side?.stats?.[key] ?? cards[key].stats,
        playable: step.targets?.includes(key) ?? (key === step.move),
        tapped: side?.tapped?.includes(key), damage: creatures[0] === key ? side?.damage : undefined,
      };
    }
    return [{
      id, name, accent, life: side.life ?? 40, hand, active: id === (board.active ?? "A"),
      priority: !step.mode && step.chapter > 0 && !["finish", "next"].includes(step.move) && id === "A",
      damage: side.commanderDamage ? [{ seat: "A", ref: "gore", name: cards.gore.name, amount: side.commanderDamage }] : [],
      zones: {
        cmd: command ? { count: 1, representative: face(commander), taxes: [side.tax ?? 0] } : { count: 0 },
        ex: { count: 0 }, gy: { count: grave.length, representative: grave[0] && face(grave[0]) },
        lib: { count: 100 - hand - lands - creatures.length - support.length - grave.length - Number(command)
          - (board.stack ?? []).filter(key => id === (key === "bolt" ? "B" : key === "blood" ? "C" : "A")).length },
      },
      lanes: {
        creatures: creatures.map(face), support: support.map(face), planeswalkers: [],
        lands: Array.from({ length: lands }, (_, i) => ({ ...face(land), id: i ? land + i : land, tapped: i < (side.spent ?? 0) })),
      },
    }];
  });
}

function Decisions({ step, choose, onPractice, onComplete }: Pick<Props, "onPractice" | "onComplete"> & {
  step: Step; choose: (move: string) => void;
}) {
  const { board, move, mode, selected } = step;
  if (move === "finish") return <PriorityButtonCluster primary={<button onClick={onPractice}>Set up a practice match</button>}
    secondary={<button onClick={onComplete}>Finish and return home</button>} />;
  if (move === "next") return <button className={styles.next} onClick={() => choose("next")}>Continue →</button>;
  if (step.chapter === 0) return <MeridianOpeningHandActions disabled={move !== "keep"}
    actions={[{ id: "keep", action: "keep" }, { id: "mulligan", action: "mulligan" }]} choose={action => choose(action.id)} />;
  if (mode === "block") return <ConfirmMeridianBlockers disabled={false} confirm={() => choose("confirm")}
    blocks={move === "confirm" ? { baloth: "piker" } : {}} labelFor={id => names.get(id) ?? id} />;
  if (mode === "attack") {
    const count = selected?.length ?? 0;
    return <PriorityButtonCluster layout="attack" primary={<button disabled={move !== "confirm"} onClick={() => choose("confirm")}>
      Confirm {count} {count === 1 ? "attacker" : "attackers"}</button>}
      secondary={<><button onClick={() => choose("all")}>Attack All</button><button onClick={() => choose("none")}>No Attacks</button></>} />;
  }
  if (mode) return null;
  return <MeridianPriorityActions window={{ ownSeat: "A", activeSeat: board.active ?? "A",
    phase: "precombat_main", stackDepth: board.stack?.length ?? 0 }} actions={[{ id: "pass", action: "pass" }]}
    turnPass={undefined} disabled={false} canAdvance={!board.stack?.length} choose={() => choose("pass")} advance={choose} />;
}

function Lesson({ step, index, restart, go, select, onComplete, onPractice }: Omit<Props, "onExit"> & {
  step: Step; index: number; restart: () => void; go: (i: number) => void; select: (key: string) => boolean;
}) {
  const { board, move, mode, targets, selected } = step;
  const seats = useMemo(() => seatRows(step), [step]);
  const [hint, setHint] = useState(false);
  const [note, setNote] = useState("");
  const [hover, setHover] = useState<Card>();
  const table = useRef<HTMLElement>(null);
  const inspectHand = useCallback((entry: { key: Card } | null) => setHover(entry?.key), []);
  const header = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    setHint(false);
    setNote("");
    setHover(undefined);
    header.current?.focus({ preventScroll: true });
    if (header.current?.parentElement) header.current.parentElement.scrollTop = 0;
  }, [index]);
  const combat = mode === "attack" || mode === "block";
  function choose(key: string) {
    if (select(key) || (key === move && move !== "finish")) go(index + 1);
    else { setHint(false); setNote(feedback(step, key)); }
  }
  const fan = board.hand.map((key, i) => ({
    key, id: key + "-" + board.hand.slice(i).filter(card => card === key).length, name: cards[key].name, origin: "Hand", manaCost: cards[key].cost,
    playable: !combat && Boolean((targets?.includes(key) ?? key === move) && !(move === "forest" && board.A.lands)),
  }));
  const subject = hover ?? (step.hint ? undefined : move in cards ? move as Card : board.stack?.[0])
    ?? (step.chapter <= 1 ? "elf" : step.chapter === 2 ? "bear" : step.chapter === 4 ? "gore" : undefined);
  const spotlight = subject && step.chapter <= 4 && step.chapter !== 3;
  const onTable = move in cards || targets?.length;
  function locate() {
    const target = table.current?.querySelector<HTMLButtonElement>(
      'button[data-playable],button[data-spell-target],button[data-combat-choice="available"]');
    if (!target) setNote("Switch between opposing seats using the letters above the battlefield to find the highlighted card.");
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: "nearest" });
  }
  const focus = subject && cards[subject];
  return <div className={styles.play}>
    <section ref={table} className={styles.table} onErrorCapture={event => {
      if (event.target instanceof HTMLImageElement) event.target.hidden = true;
    }} aria-label="Practice table">
      <MeridianFrame seats={seats} ownSeat="A" preview sceneEnabled={false} motionEnabled={false} perspective={false}
        hand={fan.length > 0 && <Fan entries={fan} showSummary={false} physicalCount={fan.length} highlightPlayable
          onInspect={inspectHand} onActivate={entry => {
            if (move === "forest" && board.A.lands) setNote("That’s another Forest in your hand. Tap the one you already played in the Lands row.");
            else choose(entry.key);
          }}
          renderFace={({ key }) => <span className={styles.face} data-sample={key}>
            <strong>{cards[key].name}</strong><span>{cards[key].type} {cards[key].stats}</span>
            <img src={image(key)} draggable={false} alt="" />
          </span>} />}
        inspect={(id, _anchor, entered) => setHover(entered && id in cards ? id as Card : undefined)}
        activate={(row, member) => {
          if (row.zone && row.zone !== "cmd") {
            setNote(row.zone === "lib" ? "Your library is the deck you draw from. Its order is hidden." :
              row.zone === "gy" ? "The graveyard holds spent spells and cards that died." : "Exile is a separate zone for cards removed from play.");
          } else if (member || row.card) choose((member ?? row.card)!.id);
        }}
        selectingOnBoard={Boolean(mode)} targetSeat={choose} spellTargets={mode === "target" || mode === "read" ? targets : undefined}
        combatSelection={combat ? { refs: targets ?? [], selected: selected ?? [], select: choose } : undefined} />
      {spotlight && focus && <div className={styles.spotlight} aria-hidden="true">
        <div className={styles.print} data-sample={subject}>
          <img key={subject} src={image(subject)} alt="" />
        </div>
        <div><small>{hover ? "Inspecting" : "Card guide"}</small>
          <h2>{focus.name}</h2>
          <b>{focus.type} {focus.stats} <ManaText text={focus.cost} /></b>
          <p>{focus.lesson}</p>
        </div>
      </div>}
    </section>
    <aside className={styles.coach} aria-label="Lesson" data-move={step.hint && !hint ? undefined : move} data-step={index + 1}>
      <div className={styles.copy}>
        <div className={styles.phase}>{board.phase}{board.mana && <b>Pool <ManaText text="{G}" /></b>}</div>
        <h1 tabIndex={-1} ref={header}>{step.title}</h1>
        <p><ManaText text={step.why} /></p>
        {(step.chapter === 0 && move !== "forest" || step.chapter === 1) &&
          <ol className={styles.payment} aria-label="Your first spell">
            {["Play Forest", "Tap for", "Cast Elves"].map((label, i) => {
              const count = board.stack?.length || board.A.creatures?.length ? 3 : board.mana ? 2 : board.A.lands ? 1 : 0;
              return <li key={label} data-done={i < count || undefined}
                aria-current={step.chapter === 1 && count === i ? "step" : undefined}>
                <span>{i < count ? "✓" : i + 1}</span>
                <b>{label}{i === 1 && <> <ManaText text="{G}" /></>}</b>
              </li>;
            })}
          </ol>}
        {Boolean(board.stack?.length) && <ol className={styles.stack} aria-label="Stack, top first">
          {board.stack?.map((key, i) => <li key={key}><b>{i ? "Then" : "Top"}</b>{cards[key].name}{key === "bolt" || key === "growth" ? " → Bear" : key === "answer" ? " → Bond" : ""}</li>)}
        </ol>}
        {step.assignments && <ol className={styles.stack} aria-label="Attack assignments">
          {Object.entries(step.assignments).map(([key, seat]) => <li key={key}>{names.get(key)} → {board.C ? players[seat].name : "Your opponent"}</li>)}
        </ol>}
        <p className={styles.task}><ManaText text={step.task} /></p>
        {board.D && <small className={styles.compactOnly}>Switch opponents with the seat letters above the board.</small>}
        <div role="status">{note && <p className={styles.note}><ManaText text={note} /></p>}
          {hint && <p className={styles.note}>{step.hint}</p>}
        </div>
        {focus && !note && <div className={spotlight ? styles.inspect + " " + styles.compactOnly : styles.inspect}><b>{focus.name} <ManaText text={focus.cost} /></b>
          <span>{focus.type} {focus.stats}</span>{focus.lesson}</div>}
      </div>
      <div className={styles.buttons}>
        {step.hint && <button className={styles.find} aria-expanded={hint} onClick={() => { setHint(!hint); setNote(""); }}>{hint ? "Hide hint" : "Hint"}</button>}
        {Boolean(onTable) && <button className={styles.find} onClick={locate}>Find a highlighted control</button>}
        <Decisions step={step} choose={choose} onPractice={onPractice} onComplete={onComplete} />
        <div className={styles.nav}>
          <button disabled={!index} onClick={() => go(index - 1)}>← Back</button>
          <button onClick={restart}>Restart chapter</button>
        </div>
      </div>
    </aside>
  </div>;
}

export function GameplayTutorial({ onExit, onComplete, onPractice }: Props) {
  const [index, setIndex] = useState(0);
  const [order, setOrder] = useState<Attacker[]>(team);
  const steps = useMemo(() => lessons(order), [order]);
  const step = steps[index];
  function select(key: string) {
    const next = selectAttacker(step, key, order);
    if (!next) return false;
    setOrder(next);
    return true;
  }
  const [reset, setReset] = useState(0);
  function jump(chapter: number) {
    setOrder(team);
    setIndex(steps.findIndex(other => other.chapter === chapter));
    setReset(x => x + 1);
  }
  return <main className={styles.root} aria-label="Learn to play">
    <header className={styles.top}>
      <div><b>Learn to play</b><span>{step.chapter < 5 ? "1 vs 1" : "Free-for-all"} · Guided practice</span></div>
      <nav aria-label="Practice chapters">{chapters.map((chapter, i) => <button key={chapter}
        aria-current={step.chapter === i ? "step" : undefined} onClick={() => jump(i)}>
        <span>{i + 1}</span>{chapter}</button>)}</nav>
      <span>{index + 1} / {steps.length}</span>
      <button onClick={onExit}>Exit tutorial</button>
    </header>
    <progress aria-label="Course progress" value={index + 1} max={steps.length} />
    <Lesson key={reset} restart={() => jump(step.chapter)} select={select} step={step} index={index} go={setIndex} onPractice={onPractice} onComplete={onComplete} />
  </main>;
}
