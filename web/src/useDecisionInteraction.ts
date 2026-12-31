import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { api } from "./api";
import { initialChoices, prepareChoicesForSubmission, record, restoreCastChoices, validateChoices, type ChoiceValues } from "./choices";
import type { CommandEnvelope, LegalAction } from "./generated/protocol";
import type { MoveFeedback } from "./GameMenu";
import type { ProjectedView } from "./protocol";
import { actionTitle } from "./tablePresentation";
import type { ObservedTableAction } from "./useTableLoop";

export const expiredActionNotice = "That action expired. Review the current table and try again.";

type Draft = {
  decisionId: string;
  actor: string | null;
  viewRevision: number;
  scope: string;
  action: LegalAction;
  values: ChoiceValues;
  errors: string[];
};

type ParkedCast = { draft: Draft; boundary: string; sourceIncarnation?: string };

type Submission = { scope: string } & (
  | { kind: "submitting" }
  | { kind: "awaiting"; revision: number }
  | { kind: "uncertain"; envelope: CommandEnvelope; label: string; action: string }
);

export function useDecisionInteraction({
  command = api.command, view, gameId, timeline, enabled, onNotice, onAccepted, actionObserver, chapter, preserveEquivalentDraft, chooseAbilityPayer, castSources,
}: {
  command?: typeof api.command;
  view: ProjectedView | null;
  gameId: string;
  timeline?: string;
  enabled: boolean;
  chapter?: Pick<import("./tutorials/board/useChapter").Chapter,"check"|"accepted">;
  preserveEquivalentDraft?: boolean;
  chooseAbilityPayer?: boolean;
  castSources?: ReadonlyMap<string, { incarnation: string }>;
  onNotice: (message: string) => void;
  onAccepted?: (action: string) => void;
  actionObserver?: RefObject<((result: ObservedTableAction) => void) | null>;
}) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [parked, setParked] = useState<ParkedCast | null>(null);
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [lastMove, setLastMove] = useState<MoveFeedback | null>(null);
  const commitment = useRef<Submission | null>(null);
  const answered = useRef<{ scope: string; decision: string; revision: number } | null>(null);
  const current = useRef(view);
  const scope = JSON.stringify([gameId, view?.principal, timeline]);
  const currentScope = useRef(scope);
  current.current = view;
  currentScope.current = scope;
  const currentSubmission = submission?.scope === scope ? submission : null;
  const decision = view?.decision;
  const visibleSince = useRef<{ id: string; time: number; timeline?: string; rendering?: number } | undefined>(undefined);
  useLayoutEffect(() => {
    const now = performance.now();
    const arrival = view?.receivedAt;
    if (!decision?.id) visibleSince.current = undefined;
    else if (visibleSince.current?.id !== decision.id || visibleSince.current.timeline !== timeline) {
      visibleSince.current = { id: decision.id, time: now, timeline,
        rendering: arrival === undefined ? undefined : Math.min(9_999_999, Math.round(now - arrival)) };
    }
  }, [gameId, timeline, decision?.id, view?.receivedAt]);
  const turn = record(view?.state.turn);
  const boundary = `${turn.seq}/${turn.phase}/${turn.step}`;
  const ownsDecision = view?.principal === "pilot:" + decision?.actor && Boolean(decision?.cap);
  const offer = preserveEquivalentDraft && draft?.scope === scope && ownsDecision && decision?.id === draft.decisionId
    ? decision.legal_actions.find(action => action.id === draft.action.id) : undefined;
  const stale = draft !== null && (draft.scope !== scope || draft.decisionId !== decision?.id || draft.actor !== decision?.actor || (preserveEquivalentDraft
    ? !offer || JSON.stringify(draft.action) !== JSON.stringify(offer)
    : draft.viewRevision !== view?.viewRevision));
  const active = stale ? null : draft && offer && view && draft.viewRevision !== view.viewRevision
    ? { ...draft, action: offer, viewRevision: view.viewRevision } : draft;

  function sourceIncarnation(action: LegalAction) {
    return typeof action.card === "string" ? castSources?.get(action.card)?.incarnation : undefined;
  }

  const parkedAction = parked?.draft.action;
  const parkedOffer = parked?.draft.scope === scope && parked.boundary === boundary && parkedAction
    && (!preserveEquivalentDraft || ownsDecision) ? decision?.legal_actions.find(action =>
      action.id === parkedAction.id && action.action === "cast"
      && action.card === parkedAction.card && action.from === parkedAction.from) : undefined;
  const parkedVisible = !castSources || (parked?.sourceIncarnation === undefined
    ? Boolean(parkedOffer) : Boolean(parkedAction && parked.sourceIncarnation === sourceIncarnation(parkedAction)));
  const currentParked = parked?.draft.scope === scope && parked.boundary === boundary && parkedVisible ? parked : null;

  useEffect(() => {
    if (!parked || currentParked) return;
    setParked(null);
    if (parked.draft.scope !== scope) return;
    onNotice(parked.boundary !== boundary
      ? "The phase changed while paying mana. Start the cast again when it is offered."
      : "The parked cast is no longer available.");
  }, [parked, currentParked, boundary, scope, onNotice]);

  function updateSubmission(next: Submission | null) {
    commitment.current = next;
    setSubmission(next);
  }

  useEffect(() => {
    if (stale) {
      setDraft(null);
      if (draft?.scope === scope && !commitment.current) {
        onNotice("The table changed. Start the action again with the current choices.");
      }
    }
  }, [stale, draft?.scope, scope, onNotice]);

  useEffect(() => {
    if (currentSubmission?.kind === "awaiting" && view && view.viewRevision >= currentSubmission.revision) {
      updateSubmission(null);
    }
  }, [currentSubmission, view]);

  useEffect(() => {
    answered.current = null;
    updateSubmission(null);
    setDraft(null);
    setParked(null);
    setLastMove(null);
  }, [scope]);

  function openDraft(action: LegalAction) {
    if (!enabled || !view?.decision || commitment.current?.scope === scope) return;
    const values = action.form ? initialChoices(action.form) : {};
    // A sole legal sacrifice is still an explicit table choice. Preserve
    // server defaults, ordered costs and non-activation form behavior.
    if (chooseAbilityPayer && action.action === "activate" && Array.isArray(values.cost_cards)
      && action.form?.fields.some(field => field.name === "cost_cards" && field.control === "refs"
        && !field.ordered && field.default === undefined)) values.cost_cards = [];
    setDraft({
      action,
      decisionId: view.decision.id, actor: view.decision.actor,
      viewRevision: view.viewRevision,
      scope,
      values,
      errors: [],
    });
  }

  function closeDraft() {
    setDraft(null);
  }

  function stageChoices(values: ChoiceValues) {
    setDraft((existing) => existing ? { ...existing, values, errors: [] } : null);
  }

  function parkDraft() {
    if (!active || currentParked || active.action.action !== "cast" || commitment.current?.scope === scope) return false;
    setParked({ draft: active, boundary, sourceIncarnation: sourceIncarnation(active.action) });
    closeDraft();
    return true;
  }

  function resumeDraft() {
    if (!currentParked || !parkedOffer || !decision || !view || !enabled || active || commitment.current?.scope === scope) return;
    const form = parkedOffer.form;
    const values = form ? restoreCastChoices(form, currentParked.draft.values) : {};
    setDraft({
      action: parkedOffer, decisionId: decision.id, actor: decision.actor, viewRevision: view.viewRevision,
      scope,
      values, errors: form ? validateChoices(form, values) : [],
    });
    if (JSON.stringify(currentParked.draft.values) !== JSON.stringify(values)) {
      onNotice("Review the choices available after adding mana.");
    }
    setParked(null);
  }

  async function send(
    envelope: CommandEnvelope, label: string, action: string, observed?: Omit<ObservedTableAction, "accepted" | "revision">,
    automatic?: boolean,
  ) {
    const started = performance.now();
    const pending: Submission = { kind: "submitting", scope };
    const isCurrent = () => currentScope.current === scope && commitment.current === pending;
    updateSubmission(pending);
    try {
      const visible = visibleSince.current;
      const timing = automatic === undefined || visible?.id !== envelope.decision_id ? undefined
        : `${automatic ? "a" : "m"}:${Math.min(9_999_999, Math.round(started - visible.time))}`
          + (visible.rendering === undefined ? "" : `:${visible.rendering}`);
      const { receipt } = await command(gameId, envelope, timing);
      if (!isCurrent()) return;
      if (observed) actionObserver?.current?.({ ...observed, accepted: receipt.ok, revision: receipt.state_revision });
      setLastMove({
        interactionId: envelope.command_id,
        revision: receipt.state_revision,
        action: envelope.action_id.split(":", 1)[0],
        receipt: receipt.code,
        roundTripMs: Math.round(performance.now() - started),
      });
      if (!receipt.ok) {
        updateSubmission(null);
        const expired = ["stale_decision", "stale_view", "stale_action", "unauthorized_capability"].includes(receipt.code);
        if (expired) closeDraft();
        onNotice(expired ? expiredActionNotice : receipt.summary);
        return;
      }
      // A receipt can arrive while the old offers are still on screen. An
      // accepted action has already answered that priority window, even
      // when the receipt carries no state change to wait for.
      onAccepted?.(action);
      if (observed) chapter?.accepted(observed.action);
      answered.current = { scope, decision: envelope.decision_id, revision: envelope.expected_view_revision };
      closeDraft();
      onNotice("");
      updateSubmission(receipt.state_changed && (current.current?.viewRevision ?? -1) < receipt.state_revision
        ? { kind: "awaiting", scope, revision: receipt.state_revision } : null);
    } catch {
      if (!isCurrent()) return;
      if (observed) actionObserver?.current?.({ ...observed, accepted: false, revision: envelope.expected_view_revision });
      updateSubmission({ kind: "uncertain", scope, envelope, label, action });
    }
  }

  function act(action: LegalAction, choices: ChoiceValues = {}, automatic = false): boolean {
    if (!enabled || !view?.decision || commitment.current?.scope === scope) return false;
    const interactive = action.action === "cast" || action.action === "activate" || action.action === "attack";
    if (interactive && (current.current !== view || currentScope.current !== scope || !ownsDecision)) return false;
    if ((automatic || interactive) && answered.current?.scope === scope && answered.current.decision === view.decision.id
      && answered.current.revision === view.viewRevision) return false;
    const currentAction = view.decision.legal_actions.find((row) => row.id === action.id);
    if (!currentAction || (chapter && !chapter.check(currentAction,choices,automatic))) return false;
    const errors = currentAction.form ? validateChoices(currentAction.form, choices) : [];
    if (errors.length > 0) {
      onNotice(errors.join(" "));
      return false;
    }
    void send({
      protocol_version: "3.0",
      game_id: gameId,
      command_id: `web-${crypto.randomUUID()}`,
      decision_id: view.decision.id,
      action_id: action.id,
      capability: view.decision.cap,
      expected_view_revision: view.viewRevision,
      choices,
    }, actionTitle(action), currentAction.action, actionObserver?.current || chapter ? {
      before: view, action: currentAction, choices: structuredClone(choices),
    } : undefined, automatic);
    return true;
  }

  function submitDraft() {
    if (!active) return false;
    const { action, values } = active;
    const { errors, choices } = prepareChoicesForSubmission(action.form, values);
    if (!choices) {
      setDraft({ ...active, errors });
      return false;
    }
    return act(action, choices);
  }

  function retry() {
    const uncertain = commitment.current;
    if (enabled && uncertain?.kind === "uncertain" && uncertain.scope === scope) {
      void send(uncertain.envelope, uncertain.label, uncertain.action);
    }
  }

  return {
    draft: active, openDraft, closeDraft, stageChoices, submitDraft, act, retry, lastMove,
    decisionAnswered: answered.current?.scope === scope && answered.current.decision === decision?.id
      && answered.current.revision === view?.viewRevision,
    pendingRetry: currentSubmission?.kind === "uncertain" ? currentSubmission : null,
    submitting: currentSubmission?.kind === "submitting" || currentSubmission?.kind === "awaiting",
    awaitingProjection: currentSubmission?.kind === "awaiting",
    parkedAction: currentParked ? parkedOffer ?? currentParked.draft.action : null,
    parkedOfferUnavailable: Boolean(currentParked && enabled && ownsDecision && !parkedOffer),
    parkDraft, resumeDraft, canResumeDraft: Boolean(currentParked && parkedOffer) && enabled && !active && !currentSubmission,
    dismissParkedDraft: () => setParked(null),
  };
}
