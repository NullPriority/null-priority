import { useId, useRef, useState, type ReactNode } from "react";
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

export function CommanderBracketGuide({ selected, children, warning }: {
  selected?: number | null; children?: ReactNode; warning?: boolean;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const [view, setView] = useState<number>();
  const [compare, setCompare] = useState(false);
  const active = view ?? (selected || 2);
  return <>
    <button ref={trigger} type="button" className="bracket-help" data-warning={warning || undefined}
      popoverTarget={id} aria-label={children ? "Explain this deck’s bracket" : "Compare Commander brackets"}
      onClick={() => { setView(undefined); setCompare(false); }}>
      <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
        <circle cx="10" cy="10" r="8" /><path strokeLinecap="round" d={warning ? "M10 6v5m0 3v.1" : "M10 6v.1m0 3V14"} />
      </svg>
    </button>
    <div popover="auto" id={id} className="bracket-popover" role="region" aria-label="Bracket guidance"
      onToggle={event => {
        const panel = event.currentTarget;
        if (!panel.matches(":popover-open") || !trigger.current) return;
        const box = trigger.current.getBoundingClientRect();
        panel.style.setProperty("--bracket-left", box.right - panel.offsetWidth + "px");
        const top = Math.max(12, Math.min(box.bottom + 6, innerHeight - panel.offsetHeight - 12));
        panel.style.setProperty("--bracket-top", top + "px");
      }}>
      <div className="bracket-popover-title">
        {children ? <div className="bracket-switch" role="group" aria-label="Bracket help">
          <button type="button" aria-pressed={!compare} onClick={() => setCompare(false)}>This deck</button>
          <button type="button" aria-pressed={compare} onClick={() => setCompare(true)}>Brackets 1–5</button>
        </div> : <strong>Commander brackets</strong>}
        <button type="button" popoverTarget={id} popoverTargetAction="hide" aria-label="Close bracket guide">×</button>
      </div>
      {children && <div hidden={compare}>{children}</div>}
      {(!children || compare) && <div className="bracket-guide">
        <div role="group" aria-label="Preview bracket definitions">
          {definitions.map((_, i) => <button key={i} type="button" aria-label={i + 1 + " · " + bracketNames[i + 1]}
            aria-pressed={active === i + 1} onPointerEnter={event => { if (event.pointerType === "mouse") setView(i + 1); }}
            onFocus={() => setView(i + 1)} onClick={() => setView(i + 1)}>
            <span>{i + 1}</span> {bracketNames[i + 1]}
          </button>)}
        </div>
        <div aria-live="polite">
          <strong>{definitions[active - 1].short}</strong>
          <p>{definitions[active - 1].more}</p>
          <a href={bracketSource} target="_blank" rel="noreferrer">Wizards guidance ↗</a>
        </div>
      </div>}
    </div>
  </>;
}
