import { ManaText } from "./ManaText";
import type { LegalAction } from "./generated/protocol";
import { visibleActionLabel, type ActionWindow } from "./tablePresentation";
import "./priority-action-menu.css";

const groups = [
  { label: "Play lands", includes: ({ action }: LegalAction) => action === "play_land" },
  { label: "Cast spells", includes: ({ action }: LegalAction) => action === "cast" },
  { label: "Activate abilities", includes: ({ action, mana_ability }: LegalAction) => action === "activate" && mana_ability !== true },
  { label: "Mana abilities", includes: ({ action, mana_ability }: LegalAction) => action === "activate" && mana_ability === true },
  { label: "Other actions", includes: ({ action }: LegalAction) => !["pass", "play_land", "cast", "activate"].includes(action) },
];

export function PriorityActionMenu({ actions, window, disabled, manualMana, showMana, onToggleMana, onChoose, onFirstMain }: {
  actions: LegalAction[];
  window: ActionWindow;
  disabled: boolean;
  manualMana: boolean;
  showMana: boolean;
  onToggleMana: () => void;
  onFirstMain?: () => void;
  onChoose: (action: LegalAction, opener: HTMLButtonElement) => void;
}) {
  const passes = actions.filter(({ action }) => action === "pass");
  function button(action: LegalAction) {
    const pass = action.action === "pass";
    const label = visibleActionLabel(action, window);
    return <button type="button" key={action.id}
      className={`action-button ${pass ? "primary priority-advance" : "priority-action-option"}`}
      data-testid={`action-${action.id}`} disabled={disabled}
      data-resolve-pass={pass && window.stackDepth > 0 ? "true" : undefined}
      title={label} onClick={(event) => onChoose(action, event.currentTarget)}><ManaText text={label} /></button>;
  }
  return <div className="priority-action-menu">
    {(passes.length > 0 || showMana) && <div className="priority-action-toolbar" role="group" aria-label="Priority controls">
      {passes.map(button)}
      {passes.length > 0 && onFirstMain && <button type="button" className="action-button secondary-button"
        disabled={disabled} onClick={onFirstMain} title="Pass priority until your first main phase">First main</button>}
      {showMana && <button type="button" className={`mana-toggle${manualMana ? " active" : ""}`}
        aria-pressed={manualMana} data-testid="manual-mana-toggle" onClick={onToggleMana}>
        {manualMana ? "Manual mana on" : "Manual mana"}
      </button>}
    </div>}
    {groups.map(({ label, includes }) => {
      const options = actions.filter(includes);
      return options.length > 0 && <section key={label} aria-label={label} className="priority-action-section">
        <h3>{label}</h3>
        <div className="priority-action-grid">{options.map(button)}</div>
      </section>;
    })}
  </div>;
}
