import { record } from "../../choices";
import { AbilitySummary } from "../../tabletop/AbilitySummary";
import type { JsonValue, LegalAction } from "../../generated/protocol";
import { ManaText } from "../../ManaText";
import { actionTitle, activationCostLabel } from "../../tablePresentation";
import {
  extractNativeCardSurfaceMetadata,
  faceDownPlaceholder,
  isUnauthorizedFaceDownCard,
  sanitizeFaceDownCard,
} from "./nativeQuoteDomains.ts";

export function ActionChoiceButtons({ options, choose, cancel, manualMana, cards, definitions, principal }: {
  cards?: ReadonlyMap<string, JsonValue>;
  definitions?: Readonly<Record<string, Record<string, JsonValue>>>;
  options: readonly LegalAction[];
  choose: (action: LegalAction, opener: HTMLButtonElement) => void;
  cancel?: () => void;
  manualMana: boolean;
  principal?: string;
}) {
  return <>
    <div className="action-picker-options">
      {options.map(action => {
        const rawSource = cards?.get(String(action.source ?? action.card ?? ""));
        const safeSource = sanitizeFaceDownCard(rawSource, principal);
        const hiddenSource = isUnauthorizedFaceDownCard(rawSource, principal);
        const sourceCid = !hiddenSource && safeSource ? record(safeSource).cid : undefined;
        const sourceDef = typeof sourceCid === "string" && sourceCid ? definitions?.[sourceCid] : undefined;
        const meta = extractNativeCardSurfaceMetadata(safeSource, principal, sourceDef);
        const title = hiddenSource ? faceDownPlaceholder(rawSource) : actionTitle(action);
        const showMeta = Boolean(
          meta && (
            meta.isKindred
            || meta.copyLabel
            || meta.saga
            || meta.battle?.seat
            || meta.highlightedKeywords.length > 0
          ),
        );
        return <button type="button" key={action.id} onClick={event => choose(action, event.currentTarget)}>
          {cards && action.action === "activate"
            ? <AbilitySummary action={hiddenSource ? { ...action, label: title } : action} source={safeSource} />
            : <><ManaText text={action.action === "cast" && !manualMana ? "Auto-mana · " + title : title} />
          {action.action === "activate" && <small>{activationCostLabel(action)}</small>}</>}
          {showMeta && meta && <small className="action-meta-badges">
            {meta.isKindred && <span data-meta-kind="kindred">Kindred</span>}
            {meta.copyLabel && <span data-meta-kind="copy">{meta.copyLabel}</span>}
            {meta.saga && <span data-meta-kind="saga">Saga {meta.saga.finalChapter ? `${meta.saga.numeral}/${meta.saga.finalChapter}` : meta.saga.numeral}</span>}
            {meta.battle?.seat && <span data-meta-kind="battle-protector">Protector · Seat {meta.battle.seat}</span>}
            {meta.highlightedKeywords.slice(0, 3).map(keyword => <span key={keyword} data-meta-kind="keyword">{keyword}</span>)}
          </small>}
        </button>;
      })}
    </div>
    {cancel && <button type="button" className="secondary-button" onClick={cancel}>Cancel</button>}
  </>;
}
