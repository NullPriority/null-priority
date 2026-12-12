import type { LegalAction } from "../../generated/protocol";
import { ManaText } from "../../ManaText";
import { actionTitle, activationCostLabel } from "../../tablePresentation";

export function ActionChoiceButtons({ options, choose, cancel, manualMana }: {
  options: readonly LegalAction[];
  choose: (action: LegalAction, opener: HTMLButtonElement) => void;
  cancel?: () => void;
  manualMana: boolean;
}) {
  return <>
    <div className="action-picker-options">
      {options.map(action => <button type="button" key={action.id} onClick={event => choose(action, event.currentTarget)}>
        <ManaText text={action.action === "cast" && !manualMana ? "Auto-mana · " + actionTitle(action) : actionTitle(action)} />
        {action.action === "activate" && <small>{activationCostLabel(action)}</small>}
      </button>)}
    </div>
    {cancel && <button type="button" className="secondary-button" onClick={cancel}>Cancel</button>}
  </>;
}
