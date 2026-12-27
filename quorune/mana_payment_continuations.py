from __future__ import annotations

import copy
from contextvars import ContextVar
from dataclasses import dataclass
from contextlib import AbstractContextManager, nullcontext
from typing import Any, Mapping, Protocol

from .damage_transaction import damage_proposal_continuation_fields
from .errors import GameRuleError
from .shortcut_priority import observed_repeat_owns_rollback
from .rules.mana_life_result import mana_life_replacement_event
from .mana_undo import clear_mana_undo_stack
from .additional_cost_vocabulary import BLIGHT_CAST_PAYMENT_FIELD
from .rules.controller_top_exile_activation import PAID_TOP_EXILE_COST_REF
from .rules.activation_zone_change_costs import (
    activation_zone_change_cost_reference,
)
from .rules.casting.ordered_zone_cost_frame import ORDERED_ZONE_COST_FRAME_FIELD, OrderedZoneCostChoiceRequired
from .rules.casting.whole_zone_cost_frame import WHOLE_ZONE_COST_FRAME_FIELD, WholeZoneCostChoiceRequired
from .rules.morph_actions import commit_turn_face_up
from .suspend import commit_suspend
from .rules.staged_cast_lifecycles import commit_staged_cast_lifecycle
from .replacement.ordering import (
    ReplacementChoiceRequired,
    replacement_choice_payload,
)
from .replacement.model import ReplacementEffectError


_PILOT_ROLE = "pilot"
_CAST_ARM = "_announced_hybrid_payment"


@dataclass
class _CastPayment:
    host: Any
    expected: str | None
    announced: str | None = None


_cast_payment: ContextVar[_CastPayment | None] = ContextVar("cast_payment", default=None)


def bind_cast_payment_option(host, option):
    """Pin the selected compiled arm before a mana ability can interrupt casting."""
    from .util import stable_json

    payment = _cast_payment.get()
    if payment is None or payment.host is not host:
        return
    if option.get("kind") != "hybrid":
        if payment.expected is not None:
            raise GameRuleError("Announced hybrid payment disappeared")
        return
    arm = stable_json([option["id"], option["requirements"], option.get("snow", 0),
                       option.get("life", 0)])
    if payment.expected is not None and arm != payment.expected:
        raise GameRuleError("Announced hybrid payment changed")
    payment.announced = arm



class ManaPaymentContinuationHost(Protocol):
    state: Any
    permissions: Any

    def transaction(self) -> AbstractContextManager[None]: ...

    def _assert_invariants(self) -> None: ...

    def _cast(self, seat: str, response: Mapping[str, Any]) -> None: ...

    def _activate(self, seat: str, response: Mapping[str, Any]) -> None: ...


_PAYMENT_ACTIONS = frozenset({
        "cast",
        "activate",
        "turn_face_up",
        "suspend",
        "stage_cast_lifecycle", "companion_to_hand",
        "unlock_room",
        "combat_block_payment",
    })


def reconcile_mana_offer(host) -> bool:
    """A suspended proposal already rolled back. Drop it if its payer left."""
    decision = host.state.pending_decision
    if decision is None or decision.kind != "replacement.order":
        return False
    saved = decision.continuation
    if (saved.get("replacement_resume_kind") not in ("mana_payment", "priority_action_cost", "face_up_copy")
            or saved.get("priority_action") not in _PAYMENT_ACTIONS
            or saved.get("priority_seat") not in host.state.eliminated_players):
        return False
    host.permissions.invalidate_current()
    return True


def priority_payment_frame(host):
    return {
        "active_player": host.state.active_player,
        "phase": host.state.phase,
        "step": host.state.step,
        "turn_sequence": host.state.turn_sequence,
        "priority_player": host.state.priority_player,
        "priority_epoch": host.state.priority_epoch,
        "stack_refs": [item.ref for item in host.state.stack],
    }


def issue_mana_payment_replacement_choice(
    host: ManaPaymentContinuationHost,
    *,
    seat: str,
    action: str,
    response: Mapping[str, Any],
    required: ReplacementChoiceRequired,
) -> None:
    """Suspend a rolled-back cast/activation cost at a CR 616 choice."""

    if action not in _PAYMENT_ACTIONS:
        raise ReplacementEffectError(
            "Only represented priority actions have resumable mana payments"
        )
    if action=='activate':
        from .rules.activation.random_discard_costs import freeze_random_discard_cost_response
        response=freeze_random_discard_cost_response(host,seat,response)
        if isinstance(required, WholeZoneCostChoiceRequired):
            from .rules.activation.whole_hand_mana_costs import validate_activation_frame

            validate_activation_frame(required.frame, response)
            response = {**response, WHOLE_ZONE_COST_FRAME_FIELD: required.frame.to_dict()}
        from .rules.activation.mill_library_cost import freeze_mill_library_cost_response
        from .rules.activation.counter_costs import freeze_source_counter_placement_response

        from .rules.controller_top_exile_activation import freeze_library_top_exile_cost

        response = freeze_mill_library_cost_response(host, seat, response, required)
        response = freeze_library_top_exile_cost(host, seat, response, required)
        response = freeze_source_counter_placement_response(host, seat, response)
    if action=='cast':
        from .rules.random_discard_additional_cost import freeze_random_spell_cost_response
        from .rules.casting.blight_costs import BlightCastPaymentChoiceRequired

        response=freeze_random_spell_cost_response(host,seat,response)
        if isinstance(required, BlightCastPaymentChoiceRequired):
            response = {**response, BLIGHT_CAST_PAYMENT_FIELD: required.payment.to_dict()}
        if isinstance(required, OrderedZoneCostChoiceRequired):
            response = {**response, ORDERED_ZONE_COST_FRAME_FIELD: required.frame.to_dict()}
        if isinstance(required, WholeZoneCostChoiceRequired):
            response = {**response, WHOLE_ZONE_COST_FRAME_FIELD: required.frame.to_dict()}
    from .semantic_runtime.zone_life_followup import zone_life_is_pending

    pending = required.pending
    from .semantic_runtime.graveyard_exile import direct_token_is_pending

    zone_result = zone_life_is_pending(required.batch) or direct_token_is_pending(required.batch)
    if pending.choice.chooser != seat and not zone_result:
        raise ReplacementEffectError(
            "Priority-action cost replacement must be chosen by the affected player"
        )
    event_kinds = tuple(event.kind for event in required.batch.events)
    from .replacement.face_status_copy import FACE_UP_COPY_EVENT

    if event_kinds == (FACE_UP_COPY_EVENT,) and action == "turn_face_up":
        resume_kind = "face_up_copy"
    elif damage_proposal_continuation_fields(required) or (
        event_kinds and all(kind == "damage" for kind in event_kinds)
    ):
        resume_kind = "mana_payment"
    elif zone_result and action in {"cast", "activate"}:
        resume_kind = "priority_action_cost"
    elif mana_life_replacement_event(required.batch, response, seat) is not None:
        resume_kind = "priority_action_cost"
    elif action == "activate" and event_kinds == ("mill.amount",):
        from .rules.activation.mill_library_cost import mill_cost_amount_event_matches

        if not mill_cost_amount_event_matches(required.batch.events[0], response, seat):
            raise ReplacementEffectError("Mill cost amount replacement lost its printed cost")
        resume_kind = "priority_action_cost"
    elif action == "combat_block_payment" and (
        zone_result or (event_kinds and all(kind in {"counter.place", "zone.change"} for kind in event_kinds))
    ):
        from .rules.opponent_block_control import BLOCK_PAYMENT_EVENTS, seal_block_payment_events

        try:
            receipts = seal_block_payment_events(required.batch, response, seat)
        except ValueError as exc:
            raise ReplacementEffectError(str(exc)) from exc
        response = {**response, BLOCK_PAYMENT_EVENTS: receipts}
        resume_kind = "priority_action_cost"
    elif event_kinds == ("counter.place",) and action in {
        "cast",
        "activate",
        "turn_face_up",
        "suspend",
        "stage_cast_lifecycle", "companion_to_hand",
    }:
        resume_kind = "priority_action_cost"
    elif event_kinds == ("zone.change",) and action in {
        "cast",
        "turn_face_up",
        "suspend",
        "stage_cast_lifecycle", "companion_to_hand",
    }:
        resume_kind = "priority_action_cost"
    elif action in {"cast", "activate"} and isinstance(required, WholeZoneCostChoiceRequired) and event_kinds and all(
        kind == "zone.change" for kind in event_kinds
    ):
        resume_kind = "priority_action_cost"
    elif event_kinds and all(kind == 'zone.change' for kind in event_kinds) and action == "activate":
        event_index = getattr(pending, "event_index", None)
        if type(event_index) is not int or not 0 <= event_index < len(required.batch.events):
            raise ReplacementEffectError("Activation zone-change cost replacement is unsupported")
        event = required.batch.events[event_index]
        if activation_zone_change_cost_reference(
            response, origin=event.payload.get('origin'),
            destination=event.payload.get('destination'), object_ref=event.payload.get('object_ref'),
        ) is None:
            raise ReplacementEffectError(
                "Activation zone-change cost replacement is unsupported"
            )
        resume_kind = "priority_action_cost"
    else:
        raise ReplacementEffectError(
            "Priority-action cost replacement event is unsupported"
        )
    context = replacement_choice_payload(pending, required.effects)
    host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[pending.choice.chooser],
        allowed_actions=["choose"],
        payload_by_actor={pending.choice.chooser: context},
        continuation={
            "replacement_resume_kind": resume_kind,
            **damage_proposal_continuation_fields(required),
            "priority_seat": seat,
            "priority_action": action,
            "priority_response": copy.deepcopy(dict(response)),
            "priority_frame": priority_payment_frame(host),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                replacement.to_dict() for replacement in required.effects
            ],
        },
    )


def execute_mana_choice_capable_priority_action(
    host: ManaPaymentContinuationHost,
    *,
    seat: str,
    action: str,
    response: Mapping[str, Any],
    payment_id: str,
    trusted_resume: bool = False,
    splice_sources: tuple[Mapping[str, Any], ...] = (),
) -> bool:
    """Run one payment atomically or replace it with a strict continuation."""

    if action not in {
        "cast",
        "activate",
        "turn_face_up",
        "suspend",
        "stage_cast_lifecycle", "companion_to_hand",
        "unlock_room",
        "combat_block_payment",
    }:
        raise ValueError(
            "Only represented priority actions may suspend mana payment"
        )
    from .rules.casting.assist_frame import ASSIST_INTERNAL_FIELDS
    from .rules.casting.assist_payment import AssistCastStart, issue_assist_choice
    from .rules.splice import SPLICE_INTERNAL_SELECTION, SPLICE_SELECTION
    from .rules.sacrifice_battlefield_return import (
        PAID_ORDER_FIELD, PaidSacrificeOrderRequired, issue_paid_order, resume_ordered_activation,
    )

    internal_fields = {
        PAID_ORDER_FIELD,
        *ASSIST_INTERNAL_FIELDS,
        _CAST_ARM,
        "_mana_payment_id",
        "_mana_replacement_selections",
        "_counted_cost_replacement_sequence",
        ORDERED_ZONE_COST_FRAME_FIELD,
        WHOLE_ZONE_COST_FRAME_FIELD,
        "_random_discard_cost_refs",
        "_mill_library_cost_refs",
        PAID_TOP_EXILE_COST_REF,
        "_waterbend_payment",
        BLIGHT_CAST_PAYMENT_FIELD,
        SPLICE_SELECTION,
        SPLICE_INTERNAL_SELECTION,
    }
    if not trusted_resume and internal_fields.intersection(response):
        raise GameRuleError(
            "Internal payment-continuation fields cannot be submitted"
        )
    if PAID_ORDER_FIELD in response and action != "activate":
        raise GameRuleError("Physical sacrifice orders require an activation")
    payload = copy.deepcopy(dict(response))
    if splice_sources:
        if action != "cast":
            raise ValueError("Only a cast can carry a private Splice announcement")
        payload[SPLICE_INTERNAL_SELECTION] = [dict(source) for source in splice_sources]
    payload.setdefault("_mana_payment_id", str(payment_id))
    if _CAST_ARM in payload and (action != "cast" or type(payload[_CAST_ARM]) is not str):
        raise GameRuleError("Invalid announced hybrid payment")
    payment = _CastPayment(host, payload.pop(_CAST_ARM, None))
    repeat_owns_rollback = action in {"activate", "cast"} and observed_repeat_owns_rollback(host)
    try:
        # A replacement choice is discovered while resolving a mana ability.
        # The nested boundary restores every tap, mana, life, and cost change
        # while leaving the already-authorized priority decision closed.
        # A witnessed repeat restores its own earlier boundary on interruption.
        # Resumed payments and splice choices can enter without a priority
        # dispatcher. Reuse its snapshot when present and unwind on rejection.
        from .semantic_runtime.action_permissions import hold_library_tops

        with (
            nullcontext() if repeat_owns_rollback else host.transaction(),
            nullcontext() if action == "combat_block_payment" else hold_library_tops(host.state),
        ):
            if action == "cast":
                clear_mana_undo_stack(host.state.players[seat].stats)
                token = _cast_payment.set(payment)
                try:
                    host._cast(seat, payload)
                    if payment.expected is not None and payment.announced is None:
                        raise GameRuleError("Missing announced hybrid payment")
                finally:
                    _cast_payment.reset(token)
            elif action == "activate":
                if PAID_ORDER_FIELD in payload:
                    resume_ordered_activation(host, seat, payload)
                else:
                    host._activate(seat, payload)
            elif action == "turn_face_up":
                commit_turn_face_up(
                    host,
                    seat=seat,
                    response=payload,
                )
            elif action == "suspend":
                commit_suspend(
                    host,
                    seat=seat,
                    response=payload,
                )
            elif action == 'companion_to_hand':
                from .rules.activated_companion_action import commit_companion_action
                commit_companion_action(host,seat=seat,response=payload)
            elif action == "combat_block_payment":
                from .rules.opponent_block_control import commit_accepted_block_payment

                commit_accepted_block_payment(host, seat, payload)
            elif action == "unlock_room":
                from .rules.room_unlock import commit_room_unlock
                commit_room_unlock(host, seat=seat, response=payload)
            else:
                commit_staged_cast_lifecycle(
                    host,
                    seat=seat,
                    response=payload,
                )
            if repeat_owns_rollback:
                host._assert_invariants()
    except PaidSacrificeOrderRequired as required:
        if action != "activate" or repeat_owns_rollback:
            raise GameRuleError("The original activation must authorize its physical order") from required
        issue_paid_order(host, seat, payload, required)
        return False
    except AssistCastStart as required:
        if repeat_owns_rollback:
            raise GameRuleError("The observed action requires a new assist choice") from required
        issue_assist_choice(host, required.frame)
        return False
    except ReplacementChoiceRequired as required:
        if repeat_owns_rollback:
            raise GameRuleError("The observed action requires a new replacement choice") from required
        arm = payment.announced or payment.expected
        if arm is not None:
            payload[_CAST_ARM] = arm
        issue_mana_payment_replacement_choice(
            host,
            seat=seat,
            action=action,
            response=payload,
            required=required,
        )
        return False
    return True


def resume_mana_choice_capable_priority_action(
    host: ManaPaymentContinuationHost,
    *,
    seat: str,
    action: str,
    response: Mapping[str, Any],
) -> None:
    """Revalidate and resume the exact rolled-back cast or activation."""

    payment_id = response.get("_mana_payment_id")
    if type(payment_id) is not str or not payment_id or payment_id.strip() != payment_id:
        raise GameRuleError(
            "Mana-payment continuation lost its stable identity"
        )
    from .cost_payments import require_active_mana_payer

    require_active_mana_payer(host, seat)
    # Team dispatch pins the acting pilot as holder before suspension.
    # A partner cannot take over the recorded payment on resume. Blocker
    # payments are authorized by the combat decision outside priority.
    if action != "combat_block_payment" and host.state.priority_player != seat:
        raise GameRuleError("Priority payment actor changed")
    resumed_response = dict(response)
    # The original offer's revision necessarily expires while the replacement
    # choice is issued. The pinned frame protects the intervening state; the
    # proposal builder below revalidates the exact action from current facts.
    resumed_response.pop("proposal_fingerprint", None)
    resumed_response.pop("expiry_revision", None)
    execute_mana_choice_capable_priority_action(
        host,
        seat=seat,
        action=action,
        response=resumed_response,
        payment_id=payment_id,
        trusted_resume=True,
    )


__all__ = [
    "execute_mana_choice_capable_priority_action",
    "issue_mana_payment_replacement_choice",
    "resume_mana_choice_capable_priority_action",
]
