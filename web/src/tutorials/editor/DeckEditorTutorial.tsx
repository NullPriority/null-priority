import { useLayoutEffect, useRef, useState } from "react";
import type { EditableDeckEntry } from "../../api";
import { DeckEditor } from "../../DeckEditor";
import { DeckWorkspaceOverview } from "../../DeckWorkspaceOverview";
import { ManaText } from "../../ManaText";
import { captain, catalog, deckName, details, krenkoDeck, roles } from "./krenko";
import { checkExercise, examples, handAdvice, starter, steps, type Step } from "./lesson";
import { PracticeReview } from "./PracticeReview";
import "../../deck-workspace.css";
import "../../meridian-lobby.css";
import "./tutorial.css";

const lessons: Record<Step, [string, string, string]> = {
  Commander: ["Pick your leader", "Build a red Goblin army. Which legendary creature can turn three Goblins into six without attacking?",
    "Krenko counts himself. With two friends, his tap ability creates three more Goblins. Give him haste or wait a turn to tap him."],
  Search: ["Take command", "In Find a card, type Krenko. Set Add to section to Commander, then add Krenko, Mob Boss.",
    "One commander, 99 slots left. Krenko’s red identity allows red and colorless cards with no other colors in their identity."],
  Roles: ["Give each card a job", "Select each new card. Use quick tags for mana (Ramp), cards (Draw) and answers (Interaction). Type Threat in Tags for your attackers.",
    "Each card has a job. Try Group by tags to see the piles. Some cards fill two roles, but each still takes one slot."],
  "Game plan": ["Plan the other 99", "Choose a way to win that puts Goblins in play before Krenko arrives and rewards attacking early.",
    "Aggro applies pressure early. Dragon Fodder makes two Goblins, then a team boost like Trumpet Blast turns numbers into damage."],
  Repair: ["Catch the extra copy", "We filled the rest of your list. It totals 100, but Lightning Bolt appears twice. Fix its Quantity, then filter for Mountain and restore the missing land.",
    "One Bolt, 36 Mountains. Tokens are made during play and maybeboard ideas stay outside the starting 100."],
  "Opening hand": ["Rehearse turn one", "Read the curve. Most spells here cost one or two mana, so you can develop before Krenko. Open Opening hand and sample seven cards.", ""],
  Review: ["Ready for review", "Keep, cut or test? When a review suggests a swap, check its cost, the job it replaces and how it plays if Krenko is removed.",
    "Your list is complete. Checks and Codex are optional. Copy the deck before finishing if you want to keep it."],
};

const leaders = [
  ["Krenko, Tin Street Kingpin", "Attacks to grow and makes Goblins equal to his power.", "This Krenko needs to attack. Look for the one who counts every Goblin."],
  [captain, "Tap to make one 1/1 red Goblin for each Goblin you control.", ""],
  ["Goblin Chieftain", "Gives your other Goblins +1/+1 and haste.", "Chieftain helps an army attack right away. He isn’t legendary, so put him in the mainboard."],
];
const plans = [
  ["Control", "Trade answers and protect a late finisher.", "Control can win a long game. Here we want to attack while opponents are still setting up."],
  ["Combo", "Find a specific set of cards that wins together.", "A combo needs its pieces. Our early attackers should work even if we never draw a particular card."],
  ["Aggro", "Deploy cheap threats and attack as a team.", ""],
  ["Midrange", "Trade early, then win with stronger individual threats.", "Midrange favors powerful individual plays. Our payoff grows with the number of creatures."],
];

function Blueprint() {
  const rows = krenkoDeck();
  return <div className="rally-blueprint">
    <h3>One way to fill 99 slots</h3>
    <div>{roles.map(role => {
      const count = rows.filter(row => row.tags.includes(role)).reduce((sum, row) => sum + row.quantity, 0);
      return <div key={role}><strong>{count}</strong>{role}</div>;
    })}</div>
    <p>Threats pressure opponents. Finishers turn that pressure into a win. Start with these piles or import a list through Text and import, then adjust after testing.</p>
  </div>;
}

type Navigation = { onExit: () => void; onComplete: () => void };

export function DeckEditorTutorial({ onExit, onComplete }: Navigation) {
  const [history, setHistory] = useState<EditableDeckEntry[][]>([[]]);
  const [revision, setRevision] = useState(0);
  const index = history.length - 1;
  function back() { setHistory(history.slice(0, -1)); }
  return <main className="rally" data-meridian-lobby="">
    <div className="rally-shell">
      <header>
        <button type="button" className="secondary-button" onClick={onExit}>← Tutorials</button>
        <h1>{deckName}</h1>
        <span>Deck editor · {index + 1} / {steps.length}</span>
      </header>
      <ol aria-label="Deck building progress" className="rally-path">
        {steps.map((name, i) => <li key={name} aria-current={index === i ? "step" : undefined} data-done={i < index}>
          <span>{name}</span></li>)}
      </ol>
      <Lesson key={index + "/" + revision} index={index} previous={history[index]}
        reset={() => setRevision(revision + 1)} back={back}
        next={entries => index === steps.length - 1 ? onComplete() : setHistory([...history, entries])} />
    </div>
  </main>;
}

function Lesson({ index, previous, next, back, reset }: {
  index: number; previous: EditableDeckEntry[]; next: (rows: EditableDeckEntry[]) => void; back: () => void; reset: () => void;
}) {
  const step = steps[index];
  const [title, instruction, success] = lessons[step];
  const [entries, setEntries] = useState(() => starter(step, previous));
  const [choice, setChoice] = useState<number>();
  const [hand, setHand] = useState<EditableDeckEntry[]>();
  const heading = useRef<HTMLHeadingElement>(null);
  const quiz = step === "Commander" ? leaders : step === "Game plan" ? plans : undefined;
  const editor = step === "Search" || step === "Roles" || step === "Repair";
  const issue = editor ? checkExercise(step, entries) : quiz ? (choice === undefined ? "" : quiz[choice][2] || null)
    : step === "Opening hand" && !hand ? "" : null;
  const passed = issue === null;
  useLayoutEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  return <div className="rally-lesson" data-step={step}>
    <div className="rally-guide">
      <div className="rally-instructions">
        <div className="rally-portrait"><img src="/assets/figures/goblin.webp" alt="" />
          <span>Practice deck · Unsaved</span></div>
        <h2 ref={heading} tabIndex={-1}>{title}</h2>
        <p>{instruction}</p>
        {step === "Roles" && <ul>{examples.map(([name, clue]) =>
          <li key={name}><strong>{name}</strong> · {clue}</li>)}</ul>}
        {step === "Search" && <small>Practice search includes only the cards in this lesson. The full editor searches the catalog.</small>}
        {step === "Repair" && <small>Use the deck filter below the search bar. Select the matching row to edit it.</small>}
      </div>
      <div className="rally-response">
        <div role="status" className="rally-tip" data-passed={passed}>
          {hand ? handAdvice(hand) : passed ? success : issue}
        </div>
        <div className="rally-actions">
          {index > 0 && <button type="button" className="secondary-button" onClick={back}>Back</button>}
          {editor && <button type="button" className="secondary-button" onClick={reset}>Reset step</button>}
          <button type="button" disabled={!passed} onClick={() => next(entries)}>
            {step === "Review" ? "Finish" : step === "Game plan" ? "Fill the deck" : "Continue"} →</button>
        </div>
      </div>
    </div>
    <div className="rally-work">
      {quiz && <>
        <h3>{step === "Commander" ? "Choose your commander" : "Choose a strategy"}</h3>
        <div className="rally-choices">{quiz.map(([name, summary], i) =>
          <button type="button" key={name} className="secondary-button" aria-pressed={i === choice}
            onClick={() => setChoice(i)}>
            <span>{String(i + 1).padStart(2, "0")}</span>
            <strong>{name}</strong>
            {step === "Commander" && <ManaText text={details[name].mana_cost} />}
            <small>{summary}</small>
          </button>)}</div>
        {step === "Game plan" ? <Blueprint /> : <p className="rally-note">A commander sets your colors and starts in the command zone. Pick one whose abilities help the cards you want to play.</p>}
      </>}
      {editor && <DeckEditor browseControls entries={entries} cardRefs={{}} cardDetails={details}
        practiceCatalog={catalog} onChange={setEntries} />}
      {step === "Opening hand" && <DeckWorkspaceOverview entries={entries} details={details} onSample={setHand} />}
      {step === "Review" && <PracticeReview entries={entries} />}
    </div>
  </div>;
}
