from __future__ import annotations

"""Authenticated, staged Assist casting through the ordinary mana owner."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ...artifact_hand_mana_model import ARTIFACT_HAND_MANA_REVEAL_FIELD, ARTIFACT_HAND_MANA_STEP, ArtifactHandManaStep
from ...cost_payments import ExactManaReplacementReplay, available_payment_mana_steps, mana_step_replacement_event_id
from ...errors import GameRuleError
from ...mana_mode_effects import mana_result_event_belongs_to_payment, mana_sacrifice_payment_event_id
from ...replacement.immutable import FrozenMap, thaw_value
from ...replacement.ordering import ReplacementChoiceRequired, replacement_choice_payload
from ...semantic_runtime.mana_spending import current_mana_spending_policy
from ...util import pay_mana_from_pool
from ..action_proposals import thaw_json
from ..hand_artifact_mana import artifact_hand_mana_payment_steps
from .assist_costs import ASSIST_HELPER_FIELD
from .assist_frame import (
    ASSIST_CASTER_PAYMENT_FIELD, ASSIST_DECISION_KIND, ASSIST_FRAME_FIELD,
    ASSIST_PREVIEW_FIELD, AssistCastFrame, AssistManaStep, PendingAssistReplacement, assist_mana_bundle,
)


class AssistCastStart(Exception):
    def __init__(self, frame):
        super().__init__("Assist needs its authenticated mana windows")
        self.frame = frame


class _AssistPreviewReady(Exception):
    def __init__(self, view):
        super().__init__("Assist payment preview complete")
        self.view = view


@dataclass(frozen=True, slots=True)
class _AssistView:
    announcement: dict
    requirements: dict
    modes: tuple
    helper_pool: dict
    helper_policy: object
    caster_pool: dict
    caster_policy: object

    def remaining(self, bundle):
        price = dict(self.requirements)
        price["GENERIC"] -= sum(bundle.values())
        if price["GENERIC"] < 0:
            raise GameRuleError("Assist cannot pay more than the generic price")
        return price


def prepare_assist_cast(host, proposal, card, selected_option, response):
    from ...mana_payment_continuations import priority_payment_frame
    from .resolving_assist import current_resolving_assist
    from ..mana_pool_payment import MANA_POOL_PAYMENT_FIELD

    helper = selected_option.get(ASSIST_HELPER_FIELD)
    raw = response.get(ASSIST_FRAME_FIELD)
    if helper is None:
        if raw is not None:
            raise GameRuleError("The saved Assist option changed")
        return None
    scope = current_resolving_assist(host, proposal.seat, card)
    during_resolution = thaw_json(proposal.details).get("during_resolution")
    choice = scope.choice if scope is not None and during_resolution else None
    if during_resolution and choice is None:
        raise GameRuleError("Assist requires an original resolving cast continuation")
    if raw is None:
        sealed = {key: value for key, value in response.items() if key not in {"proposal_fingerprint", "expiry_revision"}}
        if (any(key in sealed for key in ("mana", "payment", "snow_payment", "reserve", MANA_POOL_PAYMENT_FIELD))
                or artifact_hand_mana_payment_steps(sealed)):
            raise GameRuleError("Assist announces the helper before either mana window")
        raise AssistCastStart(AssistCastFrame(
            caster=proposal.seat, helper=helper, source_ref=proposal.card_ref,
            fingerprint=proposal.fingerprint, priority_frame=priority_payment_frame(host), cast_response=sealed,
            schema_version=2 if choice is not None else 1, resolving_choice=choice,
        ))
    frame = AssistCastFrame.from_dict(raw)
    if (
        frame.caster != proposal.seat or frame.helper != helper or frame.source_ref != proposal.card_ref
        or frame.fingerprint != proposal.fingerprint or thaw_value(frame.priority_frame) != priority_payment_frame(host)
        or frame.resolving_choice != choice
        or frame.helper not in host.active_seats
    ):
        raise GameRuleError("The locked Assist cast changed before payment")
    return frame


def _available_steps(host, seat, spend_context, excluded):
    return tuple(
        (AssistManaStep.from_dict({"seat": seat, **activation, "replacements": {}}), label, schema)
        for activation, label, schema in available_payment_mana_steps(host, seat, spend_context, excluded)
    )


def _same_assist_mana_mode(candidate, step):
    if step.artifact_hand_reveal is None:
        return candidate.activation() == step.activation()
    return (candidate.artifact_hand_reveal is not None and candidate.seat == step.seat
            and candidate.source == step.source
            and candidate.artifact_hand_reveal.ability_id == step.artifact_hand_reveal.ability_id)


def _apply_step(host, frame, step, index, spend_context, excluded):
    reserved = excluded if step.seat == frame.caster else set()
    if not any(_same_assist_mana_mode(candidate, step)
               for candidate, _name, _schema in _available_steps(host, step.seat, spend_context, reserved)):
        raise GameRuleError("The selected Assist mana mode is no longer available")
    payment_id = frame.step_payment_id(index)
    sacrifice_id = mana_sacrifice_payment_event_id(payment_id, step.source)
    if any(event_id != sacrifice_id and not mana_result_event_belongs_to_payment(event_id, payment_id)
           for event_id in step.replacements):
        raise GameRuleError("Assist replacement history names a different mana activation")
    replay = ExactManaReplacementReplay(thaw_value(step.replacements), payment_id, extra_event_ids={sacrifice_id})
    from ...mana_activation import requested_mana_step

    activation = step.activation()
    with requested_mana_step(host, step.seat, payment_id, activation):
        host._activate_mana_plan(
            step.seat, [activation], spend_context=spend_context,
            payment_id=payment_id, replacement_selections_by_event=replay,
        )
    replay.validate()


def apply_assist_cast_mana(host, frame, proposal, card, response, *, spend_context, excluded, spliced_cards):
    for index, step in enumerate(frame.plans):
        _apply_step(host, frame, step, index, spend_context, excluded)
    if frame.pending is not None:
        _apply_step(host, frame, frame.pending.step, len(frame.plans), spend_context, excluded)
    if response.get(ASSIST_PREVIEW_FIELD) is not True:
        return
    actor_excluded = excluded if frame.actor == frame.caster else set()
    announcement = {
        "caster": frame.caster, "helper": frame.helper, "spell": host.display_name(card.object_id),
        "targets": list(proposal.targets), "stage": frame.stage,
        "mana_activations": [{"seat": step.seat, **{
            key: value for key, value in step.activation().items() if key != ARTIFACT_HAND_MANA_STEP
        }} for step in frame.plans],
    }
    if spliced_cards:
        announcement["spliced_cards"] = list(spliced_cards)
    raise _AssistPreviewReady(_AssistView(
        announcement=announcement,
        requirements=dict(thaw_json(proposal.requirements)),
        modes=_available_steps(host, frame.actor, spend_context, actor_excluded) if frame.stage.endswith("_mana") else (),
        helper_pool=host._spendable_mana_pool(frame.helper, spend_context),
        helper_policy=current_mana_spending_policy(host, frame.helper, spend_context),
        caster_pool=host._spendable_mana_pool(frame.caster, spend_context),
        caster_policy=current_mana_spending_policy(host, frame.caster, spend_context),
    ))


def commit_assist_cast_payment(host, frame, response, requirements, spend_context):
    if frame.stage != "caster_payment" or frame.pending is not None:
        raise GameRuleError("Assist has unfinished mana or contribution choices")
    helper_payment = thaw_value(frame.contribution)
    caster_payment = thaw_value(assist_mana_bundle(response.get(ASSIST_CASTER_PAYMENT_FIELD)))
    generic = sum(helper_payment.values())
    if generic > requirements["GENERIC"]:
        raise GameRuleError("Assist cannot pay more than the generic price")
    helper_paid = host._pay_for_cost(
        frame.helper, {"GENERIC": generic}, {"pay": "manual", "payment": helper_payment},
        spend_context=spend_context,
    )
    caster_paid = host._pay_for_cost(
        frame.caster, {**requirements, "GENERIC": requirements["GENERIC"] - generic},
        {"pay": "manual", "payment": caster_payment}, spend_context=spend_context,
    )
    from .spell_mana_payments import capture_spell_mana_payment

    payment_triggers = capture_spell_mana_payment(host, player=frame.helper, paid=helper_paid.allocation)
    payment_triggers.extend(capture_spell_mana_payment(host, player=frame.caster, paid=caster_paid.allocation))
    helper_spent, caster_spent = helper_paid.spent, caster_paid.spent
    spent = {color: helper_spent.get(color, 0) + caster_spent.get(color, 0) for color in "WUBRGC"}
    activations = [{"seat": step.seat, **step.activation()} for step in frame.plans]
    return spent, activations, payment_triggers, (helper_paid.allocation, caster_paid.allocation)


def _preview(host, frame):
    try:
        with host.transaction():
            if frame.resolving_choice is None:
                response = {**thaw_value(frame.cast_response), ASSIST_FRAME_FIELD: frame.to_dict(),
                            ASSIST_PREVIEW_FIELD: True}
                host._cast(frame.caster, response)
            else:
                from .resolving_assist import preview_resolving_assist

                preview_resolving_assist(host, frame)
            raise GameRuleError("Assist preview unexpectedly committed")
    except _AssistPreviewReady as preview:
        return preview.view


def _preview_payment(pool, price, policy, raw=None):
    payment = thaw_value(assist_mana_bundle(raw)) if raw is not None else None
    try:
        _, spent = pay_mana_from_pool(pool, price, payment=payment, spending_policy=policy)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return FrozenMap({color: amount for color, amount in spent.items() if amount})


def _helper_limit(view):
    maximum = min(view.requirements["GENERIC"], sum(view.helper_pool.values()))
    low, high = 0, maximum
    while low < high:
        amount = (low + high + 1) // 2
        try:
            _preview_payment(view.helper_pool, {"GENERIC": amount}, view.helper_policy)
        except GameRuleError:
            high = amount - 1
        else:
            low = amount
    return low


def _assist_public(view):
    return {**view.announcement, "requirements": view.requirements}


def issue_assist_choice(host, frame, view=None):
    view = _preview(host, frame) if view is None else view
    public = _assist_public(view)
    payload = {**public, "assist_public": public}
    if frame.stage.endswith("_mana"):
        actions = [
            {"id": f"assist:mana:{index}", "action": "choose", "label": f"Activate {name} for mana",
             "assist_step": step.to_dict(), **({"choice_schema": schema} if schema is not None else {})}
            for index, (step, name, schema) in enumerate(view.modes)
        ]
        actions.append({"id": "assist:finish-mana", "action": "choose", "label": "Finish mana abilities",
                        "assist_finish_mana": True})
    elif frame.stage == "helper_payment":
        maximum = _helper_limit(view)
        actions = [{"id": "assist:contribute", "action": "choose", "label": "Choose generic mana to contribute",
                    "choice_schema": {"assist_amount": {"type": "integer", "minimum": 0, "maximum": maximum}}}]
        payload["maximum_contribution"] = maximum
    else:
        price = view.remaining(frame.contribution)
        try:
            _preview_payment(view.caster_pool, price, view.caster_policy)
        except GameRuleError:
            # The voluntary payment was insufficient. The original priority state
            # still holds every spell, source and resource.
            if frame.resolving_choice is None:
                host._grant_priority(frame.caster)
            else:
                from .resolving_assist import retry_resolving_assist

                retry_resolving_assist(host, frame)
            return
        payload["remaining_requirements"] = price
        payload["helper_contribution"] = sum(frame.contribution.values())
        actions = [{"id": "assist:pay", "action": "choose", "label": "Pay the remaining price",
                    "assist_pay": True}]
    host.permissions.issue(
        kind=ASSIST_DECISION_KIND, role="pilot", actors=[frame.actor], allowed_actions=["choose"],
        payload_by_actor={frame.actor: {**payload, "legal_actions": actions}}, continuation=frame.to_dict(),
    )


def _origin_event_id(required, frame, step):
    return mana_step_replacement_event_id(required, step.seat, step.source, frame.step_payment_id(len(frame.plans)))


def _try_assist_step(host, frame, step):
    proposed = replace(frame, pending=PendingAssistReplacement(step, "proposed"))
    try:
        view = _preview(host, proposed)
    except ReplacementChoiceRequired as required:
        event_id = _origin_event_id(required, frame, step)
        pending = replace(proposed, pending=PendingAssistReplacement(step, event_id))
        chooser = required.pending.choice.chooser
        public = _assist_public(_preview(host, frame))
        context = replacement_choice_payload(required.pending, required.effects)
        host.permissions.issue(
            kind=ASSIST_DECISION_KIND, role="pilot", actors=[chooser], allowed_actions=["choose"],
            payload_by_actor={chooser: {**context, "assist_public": public}},
            continuation=pending.to_dict(),
        )
        return
    issue_assist_choice(host, replace(frame, plans=(*frame.plans, step)), view)


def _complete_assist_replacement(host, decision, frame, response):
    from ...replacement_decisions import _replacement_selection

    try:
        _preview(host, frame)
    except ReplacementChoiceRequired as required:
        event_id = _origin_event_id(required, frame, frame.pending.step)
        if event_id != frame.pending.event_id or decision.actors != [required.pending.choice.chooser]:
            raise GameRuleError("Assist replacement authority changed")
        selection = _replacement_selection(response, required.pending, error_type=GameRuleError)
    else:
        raise GameRuleError("The saved Assist replacement is no longer available")
    journal = thaw_value(frame.pending.step.replacements)
    journal.setdefault(event_id, []).append(selection)
    _try_assist_step(host, replace(frame, pending=None), replace(frame.pending.step, replacements=journal))


def _validate_choice_fields(response, *fields):
    if set(response).difference(fields, {"action", "label", "choice_schema"}):
        raise GameRuleError("Assist command fields do not match the current window")


def complete_assist_choice(host, decision):
    from ...mana_payment_continuations import resume_mana_choice_capable_priority_action

    frame = AssistCastFrame.from_dict(decision.continuation)
    if len(decision.actors) != 1 or set(decision.responses) != set(decision.actors):
        raise GameRuleError("Assist requires one authenticated decision")
    response = decision.responses[decision.actors[0]]
    if frame.pending is not None:
        _validate_choice_fields(response, "replacement", "replacement_event", "prevention_allocation", "replacement_objects")
        _complete_assist_replacement(host, decision, frame, response)
        return
    if decision.actors != [frame.actor]:
        raise GameRuleError("This Assist window belongs to another player")
    if frame.stage.endswith("_mana"):
        if response.get("assist_finish_mana") is True:
            _validate_choice_fields(response, "assist_finish_mana")
            issue_assist_choice(host, replace(frame, stage="caster_mana" if frame.stage == "helper_mana" else "helper_payment"))
            return
        _validate_choice_fields(response, "assist_step", ARTIFACT_HAND_MANA_REVEAL_FIELD)
        step = AssistManaStep.from_dict(response.get("assist_step"))
        if ARTIFACT_HAND_MANA_REVEAL_FIELD in response:
            if step.artifact_hand_reveal is None or step.artifact_hand_reveal.cards:
                raise GameRuleError("Use one selection for the Assist artifact mana ability")
            try:
                selected = ArtifactHandManaStep(
                    step.artifact_hand_reveal.ability_id, response[ARTIFACT_HAND_MANA_REVEAL_FIELD],
                )
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            step = replace(step, artifact_hand_reveal=selected, bundle={"C": selected.colorless})
        if step.seat != frame.actor or step.replacements:
            raise GameRuleError("Assist mana commands cannot supply another payer or replacement history")
        _try_assist_step(host, frame, step)
        return
    view = _preview(host, frame)
    if frame.stage == "helper_payment":
        _validate_choice_fields(response, "assist_amount", "payment")
        amount = response.get("assist_amount")
        if type(amount) is not int or not 0 <= amount <= _helper_limit(view):
            raise GameRuleError("Assist contribution exceeds the payable generic price")
        bundle = _preview_payment(view.helper_pool, {"GENERIC": amount}, view.helper_policy, response.get("payment"))
        issue_assist_choice(host, replace(frame, stage="caster_payment", contribution=bundle))
        return
    _validate_choice_fields(response, "assist_pay", "payment")
    if response.get("assist_pay") is not True:
        raise GameRuleError("The caster must confirm the remaining Assist payment")
    bundle = _preview_payment(view.caster_pool, view.remaining(frame.contribution), view.caster_policy, response.get("payment"))
    if frame.resolving_choice is not None:
        from .resolving_assist import finish_resolving_assist

        finish_resolving_assist(host, frame, bundle)
        return
    resume_mana_choice_capable_priority_action(
        host, seat=frame.caster, action="cast", response={**thaw_value(frame.cast_response),
            ASSIST_FRAME_FIELD: frame.to_dict(), ASSIST_CASTER_PAYMENT_FIELD: thaw_value(bundle)},
    )
