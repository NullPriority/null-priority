import type { Dispatch, ReactNode, RefObject, SetStateAction } from "react";
import type { GameLifecycle, LoopResult } from "../api.ts";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import type { ChoiceValues } from "../choices.ts";
import { AdaptiveDecisionSurface, type DecisionPresentation } from "../AdaptiveDecisionSurface.tsx";
import { ExileCastChoice } from "../ExileCastChoice.tsx";
import { BattlefieldAttackControls } from "../BattlefieldAttacks.tsx";
import { asList, FloatingCardPreview } from "../CardSurface.tsx";
import { actionTitle, actionTone, decisionHeading, openingActionLabel, visibleActionLabel, type ActionWindow } from "../tablePresentation.ts";
import { PriorityActionMenu } from "../PriorityActionMenu.tsx";
import { DetectedLoopPrompt } from "../DetectedLoopPrompt.tsx";
import { PublicActionDraft } from "../PublicActionDraft.tsx";
import { SpectatorDecisionStatus } from "../SpectatorView.tsx";
import { ManaText } from "../ManaText.tsx";
import { ActionChoiceButtons } from "../table/session/ActionChoiceButtons.tsx";
import {
  classifyNativePromptFamily,
  nativeApnapRedactedCount,
  nativeAttackTaxSummary,
  nativeDecisionDetail,
  nativeDecisionHeading,
  nativeDecisionManaCostLabel,
  nativePromptFamilyBadge,
} from "../table/session/nativeQuoteDomains.ts";
import { CastFaceChoice, type castFaceChoices } from "../tabletop/CastFaceChoice.tsx";
import { worldIds, worlds, worldSetting } from "../tabletop/scene/worlds.ts";
import { HandChoiceControls, MeridianOpeningHandActions, MeridianPriorityActions } from "../tabletop/PriorityButtonCluster.tsx";
import { BoardChoiceControls } from "../tabletop/BoardChoice.tsx";
import { EnteringAttackControls } from "../tabletop/EnteringAttackers.tsx";
import { ConfirmMeridianBlockers } from "../tabletop/MeridianCombat.tsx";
import type {
  SessionBattlefieldAttacks,
  SessionBoardChoice,
  SessionChooseAction,
  SessionChoicePreview,
  SessionDecisionSeat,
  SessionDetectedLoop,
  SessionDeviceOptions,
  SessionEnteringAttackers,
  SessionHandChoice,
  SessionLiveLesson,
  SessionLoopPlayback,
  SessionMeridianCombat,
  SessionPriorityAutomation,
  SessionPublicStep,
  SessionPublicSteps,
  SessionSpellTravel,
} from "./types.ts";

export function SessionDecisionTray({
  tabletop,
  gameId,
  view,
  lifecycle,
  decisionSurfaceKey,
  contextualSurface,
  showTargetList,
  setTargetList,
  faceChoices,
  actionChoices,
  setActionChoices,
  loopPending,
  detectedLoop,
  detectedLoopSeat,
  liveDecision,
  confirmAbility,
  compactPayment,
  showPublicDraft,
  battlefieldAttacks,
  meridianCombat,
  boardChoice,
  handChoice,
  contextualAction,
  separateLibraryLook,
  showStagedForm,
  confirmConcession,
  choosingLoyaltyAbility,
  selectedAction,
  dockSuspended,
  decisionSeat,
  loopPlayback,
  loopResult,
  setDismissedLoopResult,
  detectedLoopHold,
  meridianContextual,
  showContextual,
  renderContextualChoice,
  renderStagedChoice,
  isSpectator,
  waitingSeats,
  liveTable,
  visibleCards,
  pinInspector,
  fixedDamage,
  manualMana,
  chooseAction,
  choiceValues,
  publicSteps,
  currentStep,
  stagedChoiceRef,
  setPublicStage,
  stageChoices,
  dismissChoice,
  closeDraft,
  submitDraft,
  spellTravel,
  draftSource,
  draftTargets,
  startManualPayment,
  labelFor,
  choiceErrors,
  actionDisabled,
  decisionAnswered,
  commitBlocked,
  entering,
  canStageCombat,
  guidedTurn,
  detached,
  setInspectedCard,
  choiceMinimized,
  setMinimizedChoice,
  legalActions,
  actionWindow,
  priorityAutomation,
  foldTools,
  lesson,
  awaitingProjection,
  submitting,
  currentChoiceDetail,
  deviceOptions,
  hand,
  displayActions,
  handManuallyCollapsed,
  setHandManuallyCollapsed,
  manaActions,
  setManualMana,
  exileCastChoice,
  act,
  choiceCard,
  choicePreview,
}: {
  tabletop: boolean;
  gameId: string;
  view: ProjectedView;
  lifecycle: GameLifecycle | null;
  decisionSurfaceKey: string;
  contextualSurface: string | undefined;
  showTargetList: boolean;
  setTargetList: (open: boolean) => void;
  faceChoices: ReturnType<typeof castFaceChoices>;
  actionChoices: LegalAction[];
  setActionChoices: Dispatch<SetStateAction<LegalAction[]>>;
  loopPending: boolean;
  detectedLoop: SessionDetectedLoop;
  detectedLoopSeat: string;
  liveDecision: boolean;
  confirmAbility: boolean;
  compactPayment: boolean;
  showPublicDraft: boolean;
  battlefieldAttacks: SessionBattlefieldAttacks;
  meridianCombat: SessionMeridianCombat | SessionEnteringAttackers;
  boardChoice: SessionBoardChoice;
  handChoice: SessionHandChoice;
  contextualAction: LegalAction | undefined;
  separateLibraryLook: boolean;
  showStagedForm: boolean;
  confirmConcession: boolean;
  choosingLoyaltyAbility: boolean;
  selectedAction: LegalAction | null;
  dockSuspended: boolean;
  decisionSeat: SessionDecisionSeat;
  loopPlayback: SessionLoopPlayback;
  loopResult: LoopResult | null | undefined;
  setDismissedLoopResult: Dispatch<SetStateAction<string | null>>;
  detectedLoopHold: boolean;
  meridianContextual: LegalAction | undefined;
  showContextual: boolean;
  renderContextualChoice: (action: LegalAction, presentation: DecisionPresentation, hidden?: boolean) => ReactNode;
  renderStagedChoice: (presentation?: DecisionPresentation) => ReactNode;
  isSpectator: boolean;
  waitingSeats: string[];
  liveTable: boolean;
  visibleCards: Map<string, JsonValue>;
  pinInspector: (value: JsonValue | null) => void;
  fixedDamage: boolean;
  manualMana: boolean;
  chooseAction: SessionChooseAction;
  choiceValues: ChoiceValues;
  publicSteps: SessionPublicSteps;
  currentStep: SessionPublicStep | undefined;
  stagedChoiceRef: RefObject<HTMLFormElement | null>;
  setPublicStage: Dispatch<SetStateAction<string>>;
  stageChoices: (values: ChoiceValues) => void;
  dismissChoice: () => void;
  closeDraft: () => void;
  submitDraft: () => boolean;
  spellTravel: SessionSpellTravel;
  draftSource: string;
  draftTargets: string[];
  startManualPayment: () => void;
  labelFor: (ref: string) => string;
  choiceErrors: string[];
  actionDisabled: boolean;
  decisionAnswered: boolean;
  commitBlocked: boolean;
  entering: SessionEnteringAttackers;
  canStageCombat: boolean;
  guidedTurn: boolean;
  detached: ReadonlySet<string>;
  setInspectedCard: Dispatch<SetStateAction<JsonValue | null>>;
  choiceMinimized: boolean;
  setMinimizedChoice: Dispatch<SetStateAction<string | null>>;
  legalActions: LegalAction[];
  actionWindow: ActionWindow;
  priorityAutomation: SessionPriorityAutomation;
  foldTools: boolean;
  lesson: SessionLiveLesson;
  awaitingProjection: boolean;
  submitting: boolean;
  currentChoiceDetail: string;
  deviceOptions: SessionDeviceOptions;
  hand: JsonValue[];
  displayActions: LegalAction[];
  handManuallyCollapsed: boolean;
  setHandManuallyCollapsed: Dispatch<SetStateAction<boolean>>;
  manaActions: LegalAction[];
  setManualMana: (autoMana: boolean) => void;
  exileCastChoice: boolean;
  act: (action: LegalAction, choices: ChoiceValues, automatic?: boolean) => boolean;
  choiceCard: JsonValue | undefined;
  choicePreview: SessionChoicePreview | undefined;
}) {
  const resolvedDecisionHeading = (decision: NonNullable<ProjectedView["decision"]>) => {
    const generic = decisionHeading(decision);
    return generic === "Make a choice" ? nativeDecisionHeading(decision) || generic : generic;
  };
  const decisionOp = typeof view.decision?.ctx.operation === "string" ? view.decision.ctx.operation : "";
  const promptFamily = classifyNativePromptFamily(view.decision);
  const promptBadge = nativePromptFamilyBadge(promptFamily);
  const apnapRedacted = promptFamily === "choose_cards_apnap" ? nativeApnapRedactedCount(view.decision) : 0;
  const attackTax = promptFamily === "attack_tax" ? nativeAttackTaxSummary(view.decision) : undefined;
  const decisionManaCost = (promptFamily === "offer_optional_mana_payment" || promptFamily === "madness_cast_choice")
    ? nativeDecisionManaCostLabel(view.decision)
    : "";
  const decisionCopyDetail = currentChoiceDetail || nativeDecisionDetail(view.decision);
  return (
    <AdaptiveDecisionSurface
      decisionKey={tabletop ? JSON.stringify([gameId, view.principal, view.timeline, decisionSurfaceKey, contextualSurface]) : decisionSurfaceKey}
      meridian={tabletop} onReturnToField={showTargetList ? () => setTargetList(false) : undefined}
      mode={faceChoices ? "table" : tabletop && (showTargetList || actionChoices.length > 0) ? "choice"
        : loopPending && ((tabletop && detectedLoop.loop?.stage === "offer" && detectedLoop.loop.proposer === detectedLoopSeat)
          || (detectedLoop.loop?.stage === "consent" && detectedLoop.loop.proposer !== detectedLoopSeat
            && detectedLoop.loop.responses[detectedLoopSeat] === undefined))
        ? "choice" : liveDecision
        ? confirmAbility || compactPayment || showPublicDraft || battlefieldAttacks || meridianCombat?.confirm || boardChoice || handChoice ? "table" : (contextualAction && (tabletop || !separateLibraryLook)) || showStagedForm && !confirmConcession ? "choice" : "inactive"
        : "inactive"}
      label={tabletop && (view.decision?.kind === "semantic.search" || view.decision?.kind === "search.fetch") ? "Search library"
        : tabletop && (decisionOp === "scry" || decisionOp === "surveil" || decisionOp === "explore")
          ? asList(contextualAction?.form?.fields[0]?.options).length === 1 ? "Choose a destination" : "Place and order cards"
        : tabletop && actionChoices.length ? (choosingLoyaltyAbility ? "Choose an ability" : "Choose an action")
        : loopPending ? "Loop proposal" : tabletop && selectedAction?.action === "activate" ? "Activate ability" : selectedAction ? actionTitle(selectedAction) : view.decision ? resolvedDecisionHeading(view.decision) : "Game decision"}
      suspended={dockSuspended}>
      {(presentation) => <section
        id="decision-tray"
        className="decision-panel"
        tabIndex={-1}
        data-seat={view.decision ? decisionSeat : undefined}
        data-testid="decision-panel"
        data-decision-id={view.decision?.id ?? ""}
        data-decision-kind={view.decision?.kind ?? ""}
        data-prompt-family={promptFamily}
        aria-live="polite"
      >
        {!loopPlayback && loopResult && <div className="decision-copy" role="status">
          <p>{loopResult.reason ?? `Completed ${loopResult.completed} of ${loopResult.selected} selected repeats.`}</p>
          <button type="button" className="link-button"
            onClick={() => setDismissedLoopResult(loopResult.id)}>Dismiss loop result</button>
        </div>}
        {!loopPlayback && !loopPending && detectedLoopHold && <div className="detected-loop" data-testid="detected-loop">
          <div className="decision-copy"><h2>Priority held after the loop</h2></div>
          {detectedLoop.error && <p role="alert">{detectedLoop.error}</p>}
          <button type="button" className="secondary-button" disabled={detectedLoop.sending}
            onClick={() => { void detectedLoop.respond({ release_hold: true }); }}>Release loop hold</button>
        </div>}
        {meridianContextual && renderContextualChoice(meridianContextual, presentation, !showContextual)}
        {loopPlayback ? (
          <p>Showing the completed loop on the battlefield.</p>
        ) : lifecycle?.status === "paused" ? (
          <div className="waiting-decision" data-testid="paused-decision"><span className="status-dot muted" /><div><strong>Match paused</strong><p>No player action or priority pass is pending while this boundary is reviewed.</p></div></div>
        ) : isSpectator ? (
          <SpectatorDecisionStatus pendingPrincipals={waitingSeats} />
        ) : loopPending ? (
          detectedLoop.blocking && detectedLoop.loop ? <DetectedLoopPrompt key={detectedLoop.loop.id}
            meridian={tabletop}
            loop={detectedLoop.loop} seat={detectedLoopSeat} disabled={detectedLoop.sending || !liveTable}
            view={view} cards={visibleCards} onInspect={(card) => {
              if (presentation.expanded) presentation.toggle();
              pinInspector(card);
            }}
            error={detectedLoop.error} onResponse={(response) => { void detectedLoop.respond(response); }} />
            : <p role="status">{detectedLoop.loop?.stage === "executing"
              ? "Executing the agreed repeats…" : "Checking the loop proposal…"}</p>
        ) : fixedDamage ? null : faceChoices ? (
          <CastFaceChoice offers={faceChoices} view={view} manual={manualMana} choose={chooseAction}
            cancel={() => setActionChoices([])} />
        ) : tabletop && actionChoices.length > 0 ? (
          <ActionChoiceButtons cards={visibleCards} definitions={view.definitions} options={actionChoices} choose={chooseAction} cancel={() => setActionChoices([])}
            manualMana={manualMana} principal={view.principal} />
        ) : selectedAction && showPublicDraft ? (
          <PublicActionDraft action={selectedAction} values={choiceValues} steps={publicSteps} activeStep={currentStep?.id ?? ""} view={view}
            formRef={tabletop ? stagedChoiceRef : undefined}
            onStage={setPublicStage} onValues={stageChoices} onCancel={tabletop ? dismissChoice : closeDraft} onSubmit={() => {
              if (submitDraft() && selectedAction.action === "cast") spellTravel.remember(draftSource, draftTargets);
            }}
            onPayManually={selectedAction.action === "cast" ? startManualPayment : undefined}
            labelFor={labelFor} errors={choiceErrors} disabled={actionDisabled} commitBlocked={commitBlocked}
            dockTargetList={tabletop ? { open: showTargetList, change: setTargetList } : undefined} />
        ) : handChoice ? (
          <HandChoiceControls choice={handChoice} disabled={actionDisabled || decisionAnswered} />
        ) : boardChoice ? (
          <BoardChoiceControls key={view.decision?.id} choice={boardChoice} labelFor={labelFor} />
        ) : entering ? (
          <EnteringAttackControls group={entering.entering} label={labelFor} ready={entering.ready}
            confirm={entering.confirm} />
        ) : meridianCombat?.confirm ? (
          <ConfirmMeridianBlockers confirm={meridianCombat.confirm} disabled={!canStageCombat || guidedTurn && !Object.keys(meridianCombat.blocks ?? {}).length} error={meridianCombat.error}
            blocks={meridianCombat.blocks} labelFor={labelFor} />
        ) : battlefieldAttacks ? (
          <BattlefieldAttackControls guided={guidedTurn} attack={battlefieldAttacks} view={view} labelFor={labelFor}
            detached={detached} onInspect={setInspectedCard} direct={tabletop} />
        ) : showStagedForm && !confirmConcession ? renderStagedChoice(presentation) : !tabletop && contextualAction ? (
          renderContextualChoice(contextualAction, presentation)
        ) : meridianContextual && showContextual ? null
        : tabletop && !choiceMinimized && (!view.decision || view.decision.kind === "priority") ? (
          <MeridianPriorityActions actions={legalActions} window={actionWindow} disabled={actionDisabled}
            prompt={priorityAutomation.priorityPrompt} labelFor={labelFor}
            turnPass={priorityAutomation.turnPassControl} stopMenu={foldTools ? undefined : priorityAutomation}
            guidedAction={guidedTurn ? lesson.passLabel ?? "" : undefined}
            canAdvance={!guidedTurn && priorityAutomation.canAdvancePhase} advance={priorityAutomation.advanceToPhase} choose={chooseAction} />
        ) : view.decision ? (
          <>
            <div className="decision-copy">
              {promptBadge && <span className="decision-family-badge" data-meta-kind="prompt">{promptBadge}</span>}
              <h2>{awaitingProjection ? "Updating the table…" : submitting ? "Sending move…" : resolvedDecisionHeading(view.decision)}</h2>
              {decisionCopyDetail && <p>{decisionCopyDetail}</p>}
              {(decisionManaCost || (attackTax?.taxAmount ?? 0) > 0 || apnapRedacted > 0) && (
                <p className="decision-family-meta">
                  {decisionManaCost && <span>Cost <ManaText text={decisionManaCost} /></span>}
                  {attackTax?.taxAmount !== undefined && attackTax.taxAmount > 0 && (
                    <span>Tax <ManaText text={`{${attackTax.taxAmount}}`} /></span>
                  )}
                  {apnapRedacted > 0 && (
                    <span>{apnapRedacted} hidden {apnapRedacted === 1 ? "card" : "cards"}</span>
                  )}
                </p>
              )}
            </div>
            {choiceMinimized ? <button type="button" onClick={() => setMinimizedChoice(null)}>Show choice</button>
              : tabletop && ["mulligan", "mulligan.declare"].includes(view.decision.kind) ?
                <>
                  {deviceOptions.scene && !deviceOptions.sharedMap && <label data-opening-world>
                    <span>My board</span>
                    <select value={deviceOptions.environment} onChange={event => deviceOptions.update("environment", worldSetting(event.currentTarget.value))}>
                      <option value="random">Match the table</option>
                      {worldIds.map(id => <option key={id} value={id}>{worlds[id].name}</option>)}
                      <option value="quiet">Quiet felt</option>
                    </select>
                  </label>}
                  <MeridianOpeningHandActions decision={view.decision} key={view.decision.id} handSize={hand.length} actions={displayActions}
                    revealHand={hand.length && handManuallyCollapsed ? () => setHandManuallyCollapsed(false) : undefined}
                    disabled={actionDisabled || lesson.inspect} choose={chooseAction} />
                </>
              : view.decision.kind === "priority" ? <PriorityActionMenu actions={displayActions} window={actionWindow}
                disabled={actionDisabled} manualMana={manualMana} showMana={manaActions.length > 0}
                onToggleMana={() => setManualMana(manualMana)} onChoose={chooseAction}
                onFirstMain={priorityAutomation.canAdvanceAtPriority ? priorityAutomation.advanceToFirstMain : undefined} />
              : <div className="action-tools">
              {!tabletop && manaActions.length > 0 && (
                <button
                  type="button"
                  className={`mana-toggle${manualMana ? " active" : ""}`}
                  aria-pressed={manualMana}
                  data-testid="manual-mana-toggle"
                  onClick={() => setManualMana(manualMana)}
                >
                  {manualMana ? "Manual mana on" : "Manual mana"}
                </button>
              )}
              {exileCastChoice
                ? <ExileCastChoice view={view} disabled={actionDisabled} onInspect={setInspectedCard}
                  onAnswer={(action, choices) => { if (choices) act(action, choices); else chooseAction(action); }} />
                : <div className="action-row">
                {displayActions.map((action) => (
                  <button className={`action-button ${action.action === "pass" ? "primary" : actionTone(action)}`} key={action.id}
                    data-testid={`action-${action.id}`} disabled={actionDisabled}
                    data-resolve-pass={action.action === "pass" && actionWindow.stackDepth > 0 ? "true" : undefined}
                    title={visibleActionLabel(action, actionWindow)}
                    onClick={(event) => chooseAction(action, event.currentTarget)}>{view.decision?.kind === "mulligan.declare" ? openingActionLabel(action, view.decision) : visibleActionLabel(action, actionWindow)}</button>
                ))}
              </div>}
            </div>}
          </>
        ) : <div className="waiting-decision"><span className="status-dot muted" /><div><strong>Waiting for the table</strong><p>Waiting for another player’s decision.</p></div></div>}
        {!loopPlayback && choiceCard && choicePreview?.anchor?.isConnected &&
          <FloatingCardPreview anchor={choicePreview.anchor} value={choiceCard} view={view} />}
      </section>}
    </AdaptiveDecisionSurface>
  );
}
