import { useId, useState } from "react";
import { bracketNames, bracketSource } from "./commanderBracket";
import "./commander-bracket.css";

const early = "No intentional two-card combos or plans for multiple extra turns. No mass land denial.";
const definitions = [
  { short: "Theme first", more: "Build around a story or unusual idea. Allow about nine turns to set up. No Game Changers. " + early },
  { short: "Build a board", more: "Make gradual progress toward big plays with little early pressure. Allow about eight setup turns. No Game Changers. " + early },
  { short: "Tuned interaction", more: "Expect focused plans and more disruption. Allow about seven setup turns. Up to three Game Changers, none in Permanent Fast Mana. " + early },
  { short: "Explosive plays", more: "Expect strong, consistent wins after about five setup turns. Up to six Game Changers, including up to three in Permanent Fast Mana. Combos and extra turns are fine. No mass land denial." },
  { short: "Win at full speed", more: "Games can end very quickly. No bracket restrictions beyond format legality. Includes competitive EDH, but you don’t need to build for a tournament." },
];

export function CommanderBracketGuide({ selected }: { selected?: number | null }) {
  const id = useId();
  const [view, setView] = useState<number>();
  const active = view ?? (selected || 2);
  return <div className="bracket-guide">
    <div role="group" aria-label="Compare brackets">
      {definitions.map(({short}, i) => <button key={i} type="button" aria-controls={id}
        aria-pressed={active === i + 1} onPointerMove={event => { if (event.pointerType === "mouse" && active !== i + 1) setView(i + 1); }} onFocus={() => setView(i + 1)}
        onClick={() => setView(i + 1)}>
        <strong>{i + 1} · {bracketNames[i + 1]}</strong><small>{short}</small>
      </button>)}
    </div>
    <p id={id} aria-live="polite"><b>{bracketNames[active]}</b> · {definitions[active - 1].more}</p>
    <small>Preview only. Setup turns are a guide. <a href={bracketSource} target="_blank" rel="noreferrer">Wizards · Dec 14, 2026</a></small>
  </div>;
}
