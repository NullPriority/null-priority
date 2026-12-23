"""Commit a choice-owned public zone movement through the existing rules owner."""

from dataclasses import dataclass

from ..errors import GameRuleError
from ..public_zone_moves import (
    OWNER_BOTTOM_CAPABILITY, OWNER_BOTTOM_OPERATION, owner_bottom_effect,
    PublicZoneMoveError, resolve_public_zone_move_set,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .model import (
    AutoContinue, OrderingChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, requested_preparation


def commit_public_zone_move_intent(host, intent):
    try:
        return resolve_public_zone_move_set(
            host,
            actor=intent.actor,
            followup=intent.followup,
            spec=intent.spec,
            reason=intent.reason,
            source_ref=intent.source_ref,
            triggered_movement_cause=intent.triggered_movement_cause,
            aura_target_refs=thaw_value(intent.aura_target_refs) if intent.aura_target_refs is not None else None,
            replacement_selections=tuple(
                thaw_value(value)
                for value in intent.replacement_selections
            ),
        )
    except PublicZoneMoveError as exc:
        raise GameRuleError(str(exc)) from exc


def commit_single_zone_move(host, card, intent, *, types, tapped, selections, prepared):
    move = host.move_card
    cause = intent.triggered_movement_cause
    options = {}
    if cause is not None:
        from ..semantic_runtime.triggered_token_movement import denies_triggered_token_move
        from ..zone_transitions import ZoneTransitionOwner

        if denies_triggered_token_move(host, card, intent.destination, intent.transition_kind, cause, types=types):
            return ""
        move = ZoneTransitionOwner(host).move_card
        options["triggered_movement_cause"] = cause
    if intent.destination == "battlefield" and card.zone != "battlefield":
        options["putting_player"] = intent.actor
    if intent.destination == "exile" and card.zone != "exile":
        from ..zone_transitions import ZoneTransitionOwner

        move = ZoneTransitionOwner(host).move_card
        options["exiling_controller"] = intent.actor
    move(
        card.object_id,
        intent.destination,
        controller=intent.new_controller,
        tapped=tapped,
        reason=intent.reason,
        semantic_events=intent.semantic_events,
        replacement_selections=selections,
        prepared_replacement=prepared,
        transition_kind=intent.transition_kind,
        **options,
    )
    return card.ref


def _bottom_stage(query, stack_ref, controller, effect):
    from _quorune_rules_native import owner_bottom_batch

    parent = query.stack_object(stack_ref)
    if parent is None or parent.controller != controller or parent.targets:
        raise SemanticChoiceError("Expected the original untargeted spell")
    cards = tuple(row for row in query.objects(zones=("battlefield",)) if "creature" in row.types)
    rows = [(row.owner, row.ref, row.token) for row in cards]
    pins = [(row.ref, row.logical_object_id, row.owner, row.token) for row in cards]
    answers = effect.get("orders", ())
    try:
        pending, order = owner_bottom_batch(tuple(query.apnap_order), rows, answers)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    state = FrozenMap({**owner_bottom_effect(), "stack": stack_ref, "pins": pins,
                       "seats": tuple(query.apnap_order), "orders": answers,
                       "player": pending[0][0] if pending else controller})
    if (type(effect.get("schema_version")) is not int
            or FrozenMap(effect) not in (FrozenMap(owner_bottom_effect()), state)):
        raise SemanticChoiceError("The original battlefield group or ordering seat changed")
    return parent, cards, pending, order, state


def _bottom_intents(parent, cards, order):
    from ..library_order_model import BattlefieldBottomOrder
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent

    if not cards:
        return ()
    return (MoveObjectsSimultaneouslyIntent(
        actor=parent.controller, object_refs=tuple(row.ref for row in cards),
        expected_zones=("battlefield",), destination="library", reason=parent.label,
        library_order=BattlefieldBottomOrder(parent.controller, "bottom", tuple(order)),
    ),)


@dataclass(frozen=True, slots=True)
class OwnerBottomChoiceHandler:
    operation: str = OWNER_BOTTOM_OPERATION
    handler_id: str = "choice.zone.owner-bottom-batch.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.3", "400.7", "401.4", "608.2c")
    capability_dependencies: tuple[str, ...] = (
        OWNER_BOTTOM_CAPABILITY, "zone.change.destination_replacement", "zone.move.fixed_public_set",
    )
    continuation_fields: tuple[str, ...] = ("op", "schema_version", "stack", "pins", "seats", "orders", "player")
    private_data: tuple[str, ...] = ("owners' library orders",)
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("MoveObjectsSimultaneouslyIntent", "ZoneTransitionOwner.move_cards_simultaneously")
    replay_fixture: str = "battlefield-owner-bottom"
    test_modules: tuple[str, ...] = ("tests.test_owner_bottom_batch",)

    def prepare(self, effect, context):
        parent, cards, pending, order, state = _bottom_stage(
            context.query, context.stack_ref, context.stack_controller, effect,
        )
        if not pending:
            return automatic_preparation(
                continuation_effect=state,
                intents=_bottom_intents(parent, cards, order),
                reason="No private permutation needed",
            )
        seat, refs = pending[0]
        if seat != context.actor:
            if dict(effect) != owner_bottom_effect():
                raise SemanticChoiceError("Only the current owner may choose")
            return automatic_preparation(
                continuation_effect=state,
                reason="Ask the first affected library owner",
                prepend_effects=(state,),
            )
        return requested_preparation(
            prompt="Order your cards from the bottom of your library upward.",
            choice=OrderingChoice("cards", tuple(refs), visibility="actor_private",
                                  schema_extras=FrozenMap({"order": "bottom_to_top"})),
            public_context=FrozenMap({"stack": parent.ref, "operation": self.operation,
                "objects": [{"id": row.ref, "name": row.printed_name if row.known_to_actor else "Face-down card"}
                            for row in cards if row.ref in refs]}),
            continuation_effect=state,
        )

    def complete(self, continuation, response, query):
        from _quorune_rules_native import owner_bottom_batch

        effect = continuation.effect
        parent, cards, pending, _, state = _bottom_stage(
            query, continuation.stack_ref, continuation.semantic_frame.controller, effect,
        )
        if (not pending or state != effect or set(response) - {"action", "action_id", "choice_schema"} != {"cards"}
                or response.get("action", "choose") != "choose" or response.get("action_id", "choose") != "choose"
                or not isinstance(response["cards"], (tuple, list))):
            raise SemanticChoiceError("Expected the current owner's exact ordering response")
        answers = (*state["orders"], tuple(response["cards"]))
        try:
            remaining, order = owner_bottom_batch(
                tuple(query.apnap_order), [(row.owner, row.ref, row.token) for row in cards], answers,
            )
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if remaining:
            return SemanticChoiceCompletion(repeat_effect=FrozenMap({
                **state, "orders": answers, "player": remaining[0][0],
            }))
        return SemanticChoiceCompletion(intents=_bottom_intents(parent, cards, order))
