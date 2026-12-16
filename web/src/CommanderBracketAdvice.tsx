import { useState } from "react";
import type { DeckBracket } from "./api";
import { type assessBracket, bracketNames } from "./commanderBracket";
import { CommanderBracketGuide } from "./CommanderBracketGuide";

type Report = ReturnType<typeof assessBracket>;
const pace = [
  "", "Theme first, about nine setup turns", "Incremental wins, about eight setup turns",
  "More pressure, about seven setup turns", "Explosive wins, about five setup turns",
  "Fastest wins, including cEDH",
];

export function CommanderBracketAdvice({ report, selected, disabled, onSelect }: {
  report: Report; selected: DeckBracket | null; disabled: boolean; onSelect: (next: DeckBracket) => void;
}) {
  const [style, setStyle] = useState(0);
  const [combo, setCombo] = useState(false);
  const [turns, setTurns] = useState(false);
  const [denial, setDenial] = useState(false);
  if (!report.size) return <CommanderBracketGuide selected={selected} />;
  const { total, fastCount, minimum, review } = report;
  const suggestion = Math.max(minimum, style, combo || turns ? 4 : 1, denial ? 5 : 1) as DeckBracket;
  const mismatch = selected && selected < suggestion;
  const uncertain = review > suggestion;
  const broad = suggestion === 1 && !style;
  const flag = mismatch || (selected && selected < review);
  return <section className="bracket-advice" aria-label="Bracket guidance" data-flag={flag || undefined}>
    <div className="bracket-verdict">
      <strong aria-live="polite">{mismatch ? "Check bracket " + selected + " · " : ""}
        {broad ? "Brackets 1 and 2 share these card limits" :
          (style ? "Suggested bracket " : "At least bracket ") + suggestion + " · " + bracketNames[suggestion]}
      </strong>
      {!broad && selected !== suggestion && <button className="secondary-button" type="button" disabled={disabled}
        onClick={() => onSelect(suggestion)}>Use bracket {suggestion}</button>}
    </div>
    <p>{report.partial ? "Partial list · " : ""}{report.size} cards · {total} Game Changers · {fastCount} permanent fast mana</p>
    {total > 0 && <>
      {selected && selected < minimum && selected <= 2 && minimum > 3 && <p>Brackets 1 and 2 allow no Game Changers.</p>}
      <p>{total > 6 || fastCount > 3 ? "Bracket 4 allows six Game Changers, including up to three permanent fast mana cards."
        : minimum === 4 ? "Bracket 3 allows three Game Changers and none from Permanent Fast Mana."
        : "Brackets 1 and 2 allow no Game Changers."}</p>
      <ul>{report.hits.map(({name, category, quantity}, i) => <li key={i}>
        {quantity > 1 && quantity + " × "}{name} · {category}</li>)}</ul>
    </>}
    {uncertain && <strong>Review possible bracket {review} play with your group.</strong>}
    {report.landDenial.length > 0 && <p>Possible mass land denial · {report.landDenial.join(", ")}. Check which modes you use.</p>}
    {report.combos.map(pair => <p key={pair.join("|")}>Possible two-card combo · {pair.join(" + ")}. Check setup and intent.</p>)}
    {report.extraTurns.length > 0 && <p>Extra turns · {report.extraTurns.join(", ")}. A single extra turn is fine at any bracket.</p>}
    <details>
      <summary>Refine by playstyle and intent</summary>
      <label>Expected pace
        <select value={style} onChange={event => setStyle(Number(event.target.value))}>
          <option value={0}>Unsure · use card limits only</option>
          {pace.slice(1).map((text, index) => <option key={text} value={index + 1}>{text}</option>)}
        </select>
      </label>
      <p>Think about how long opponents typically have before losing. Turn counts are guides.</p>
      <label><input type="checkbox" checked={combo} onChange={event => setCombo(event.target.checked)} />
        I plan to use a two-card combo, even late in the game (4+).</label>
      <label><input type="checkbox" checked={turns} onChange={event => setTurns(event.target.checked)} />
        I plan to take multiple extra turns, even separately (4+).</label>
      <label><input type="checkbox" checked={denial} onChange={event => setDenial(event.target.checked)} />
        I plan to deny lands on a large scale (5).</label>
      <p>Only your chosen bracket is saved. A higher bracket can fit a fast deck even without Game Changers.</p>
    </details>
    <p>Checks commander and mainboard names. Combo, turn and land checks cover examples only.
      Choose any bracket above to override.</p>
    <CommanderBracketGuide selected={selected ?? suggestion} />
  </section>;
}
