import type { FormEvent, RefObject } from "react";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import type { ChoiceValues } from "../choices.ts";
import type { DecisionPresentation } from "../AdaptiveDecisionSurface.tsx";
import type { TargetDraft } from "../tabletop/usePendingTargets";
import { ContextualDecision } from "../ContextualDecision.tsx";
import { SessionStagedChoice } from "../table/session/SessionStagedChoice.tsx";
import {
  classifyNativePromptFamily,
  faceDownPlaceholder,
  isBattleProtectorDecision,
  isUnauthorizedFaceDownCard,
  nativeDecisionDetail,
  nativeDecisionHeading,
  sanitizeFaceDownCard,
} from "../table/session/nativeQuoteDomains.ts";
import { actionTitle, decisionHeading } from "../tablePresentation.ts";
import type { SessionBlockDraft, SessionChapter, SessionDecisionSeat } from "./types.ts";

function sanitizeInspectHandler(
  principal: string,
  inspectChoice: (card: JsonValue, anchor?: HTMLElement) => void,
): (card: JsonValue, anchor?: HTMLElement) => void {
  return (card, anchor) => {
    inspectChoice(sanitizeFaceDownCard(card, principal) ?? card, anchor);
  };
}

export function renderSessionContextualChoice({
  action,
  presentation,
  hidden = false,
  contextualSurface,
  contextualScope,
  targetDraft,
  chapter,
  currentView,
  autoPass,
  actionDisabled,
  tabletop,
  dockSuspended,
  submitting,
  labelFor,
  inspectChoice,
  clearChoicePreview,
  setBlockDraft,
  act,
}: {
  action: LegalAction;
  presentation: DecisionPresentation;
  hidden?: boolean;
  contextualSurface: string | undefined;
  contextualScope: readonly unknown[];
  targetDraft?: TargetDraft;
  chapter: SessionChapter;
  currentView: ProjectedView;
  autoPass: boolean;
  actionDisabled: boolean;
  tabletop: boolean;
  dockSuspended: boolean;
  submitting: boolean;
  labelFor: (ref: string) => string;
  inspectChoice: (card: JsonValue, anchor?: HTMLElement) => void;
  clearChoicePreview: () => void;
  setBlockDraft: (draft: SessionBlockDraft) => void;
  act: (action: LegalAction, choices: ChoiceValues, automatic?: boolean) => boolean;
}) {
  return <ContextualDecision key={contextualSurface ?? JSON.stringify(contextualScope)}
    tutorialSearch={chapter.active && chapter.topic === "types" && currentView.decision?.kind === "semantic.search"
      ? chapter.step?.source === "Invasion of Zendikar" ? 1 : 2 : undefined}
    action={action} view={currentView} hidden={hidden} targetDraft={targetDraft}
    autoPass={autoPass} disabled={actionDisabled || hidden || tabletop && dockSuspended}
    submitting={submitting} labelFor={labelFor} presentation={presentation}
    onInspect={sanitizeInspectHandler(currentView.principal, inspectChoice)} onEndInspection={clearChoicePreview}
    onBlockDraft={(decision, blocks) => setBlockDraft({ decision, blocks })}
    onSubmit={(submitted, choices, automatic) => { void act(submitted, choices, automatic); }} />;
}

export function renderSessionStagedChoice({
  presentation,
  selectedAction,
  showStagedForm,
  visibleCards,
  minimizeInsteadOfCancel,
  currentView,
  compactPayment,
  stagedChoiceRef,
  choiceDialogRef,
  decisionSeat,
  labelFor,
  currentChoiceDetail,
  choiceValues,
  choiceErrors,
  manualMana,
  submitting,
  connection,
  commitBlocked,
  inspectChoice,
  clearChoicePreview,
  pinInspector,
  dismissChoice,
  stageChoices,
  startManualPayment,
  submitChoice,
}: {
  presentation?: DecisionPresentation;
  selectedAction: LegalAction | null;
  showStagedForm: boolean;
  visibleCards: Map<string, JsonValue>;
  minimizeInsteadOfCancel: boolean;
  currentView: ProjectedView;
  compactPayment: boolean;
  stagedChoiceRef: RefObject<HTMLFormElement | null>;
  choiceDialogRef: RefObject<HTMLFormElement | null>;
  decisionSeat: SessionDecisionSeat;
  labelFor: (ref: string) => string;
  currentChoiceDetail: string;
  choiceValues: ChoiceValues;
  choiceErrors: string[];
  manualMana: boolean;
  submitting: boolean;
  connection: string;
  commitBlocked: boolean;
  inspectChoice: (card: JsonValue, anchor?: HTMLElement) => void;
  clearChoicePreview: () => void;
  pinInspector: (value: JsonValue | null) => void;
  dismissChoice: () => void;
  stageChoices: (values: ChoiceValues) => void;
  startManualPayment: () => void;
  submitChoice: (event: FormEvent, quotedChoices?: ChoiceValues) => void;
}) {
  if (!selectedAction || !showStagedForm) return null;
  const rawSourceCard = visibleCards.get(String(selectedAction.card ?? selectedAction.source ?? ""));
  const sourceCard = sanitizeFaceDownCard(rawSourceCard, currentView.principal);
  const decisionTitle = currentView.decision
    ? (() => {
        const generic = decisionHeading(currentView.decision);
        return generic === "Make a choice"
          ? nativeDecisionHeading(currentView.decision) || generic
          : generic;
      })()
    : "";
  const useDecisionHeading = Boolean(currentView.decision && (
    minimizeInsteadOfCancel
    || isBattleProtectorDecision(currentView.decision)
    || Boolean(classifyNativePromptFamily(currentView.decision))
    || Boolean(nativeDecisionHeading(currentView.decision))
  ));
  const heading = useDecisionHeading && decisionTitle
    ? decisionTitle
    : isUnauthorizedFaceDownCard(rawSourceCard, currentView.principal)
      ? faceDownPlaceholder(rawSourceCard)
      : actionTitle(selectedAction);
  const detail = currentChoiceDetail || nativeDecisionDetail(currentView.decision);
  return <SessionStagedChoice compactPayment={compactPayment} presentation={presentation} formRef={presentation ? stagedChoiceRef : choiceDialogRef}
    seat={decisionSeat} sourceCard={sourceCard} visibleCards={visibleCards} heading={heading} labelFor={labelFor}
    detail={detail}
    action={selectedAction} view={currentView} values={choiceValues} errors={choiceErrors}
    minimizedOnDismiss={minimizeInsteadOfCancel} manualMana={manualMana} submitting={submitting}
    submitDisabled={Boolean(submitting || connection !== "LIVE" || commitBlocked)}
    onInspect={sanitizeInspectHandler(currentView.principal, inspectChoice)} clearInspection={clearChoicePreview}
    onPin={value => pinInspector(sanitizeFaceDownCard(value ?? undefined, currentView.principal) ?? value)}
    onDismiss={dismissChoice}
    onChange={stageChoices} onManualPayment={startManualPayment} onSubmit={submitChoice} />;
}
