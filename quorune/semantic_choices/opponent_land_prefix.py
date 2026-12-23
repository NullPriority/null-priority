from __future__ import annotations

"""Reveal all original opponents' prefixes, then order and move actual arrivals."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..graveyard_arrival_order_model import GraveyardArrivalOrders
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.opponent_land_prefix import DEPENDENCIES, OPERATION, PREFIXES, bind_opponent_land_prefix
from ..semantic_runtime.intents import RevealLibraryCardsIntent
from ..semantic_runtime.opponent_land_prefix_intent import OpponentLandPrefixMoveIntent, prefix_identities
from .intent_replacement import serialized_replacement_selections
from .model import (
    AutoContinue, OrderingChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _order_request(effect, group, objects, stack_ref):
    return requested_preparation(
        prompt="Order the cards entering your graveyard from bottom to top.",
        choice=OrderingChoice("cards", group.refs, visibility="actor_private",
                       schema_extras=FrozenMap({"order": "bottom_to_top"})),
        public_context=FrozenMap({"operation": OPERATION, "stack": stack_ref, "objects": objects}),
        continuation_effect=FrozenMap(effect),
    )


def _check_orders(effect):
    orders = GraveyardArrivalOrders.from_dict(effect["orders"])
    owner_ids = {owner: {row.ref: (row.object_id, row.logical_object_id) for row in rows}
                 for owner, rows in prefix_identities(effect[PREFIXES])}
    if (orders.current_group is None or orders.current_group.owner != effect["player"]
            or any(group.owner not in owner_ids or any(owner_ids[group.owner].get(ref) !=
                (identity.object_id, identity.logical_object_id) for ref, identity in group.members)
                for group in orders.groups)):
        raise ValueError("The graveyard owner order no longer covers its actual revealed arrivals")
    return orders


def prepare_opponent_prefix_order(host, continuation, intent, required, *, index, count):
    group = required.orders.current_group
    if (index != 0 or count != 1 or group is None or intent.graveyard_orders is not None
            or continuation.semantic_frame.controller != intent.actor or not continuation.effect.get("prefix_published")):
        raise SemanticChoiceError("The graveyard order must follow all of the original public reveals")
    saved = {**continuation.effect, "player": group.owner, "orders": required.orders.to_dict(),
             "replacement_selections": serialized_replacement_selections(intent.replacement_selections)}
    _check_orders(saved)
    rows = []
    for ref, identity in group.members:
        card = host.state.cards.get(identity.object_id)
        if card is None or card.ref != ref or card.zone != "library" or card.logical_object_id != identity.logical_object_id:
            raise SemanticChoiceError("The authorized graveyard order changed its revealed library card")
        rows.append({"id": ref, "name": card.printed_name})
    return group.owner, _order_request(saved, group, rows, continuation.stack_ref)


def _intent(effect, *, stack_ref, reason, orders=None):
    return OpponentLandPrefixMoveIntent.from_identity({
        "actor": effect["controller"], "source_stack_ref": stack_ref, "reason": reason,
        "prefixes": effect[PREFIXES], "orders": orders.to_dict() if orders is not None else None,
    }, replacement_selections=tuple(thaw_value(effect.get("replacement_selections", ()))))


def validate_opponent_prefix_move(host, intent, cards):
    item = next((row for row in host.state.stack if row.ref == intent.source_stack_ref), None)
    if item is None or item.controller != intent.actor:
        raise ValueError("The opponent library batch lost its original resolving controller")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is not None and len(program.effects) == 1 and program.effects[0].get("schema_version") == 2:
        check = {"op": OPERATION, "schema_version": 2, "controller": intent.actor,
                 "target_player": item.context.get("target"), "land_count": program.effects[0]["land_count"],
                 PREFIXES: intent.prefixes, "prefix_published": True}
    else:
        check = {"op": OPERATION, "schema_version": 1,
                 "controller": intent.actor, PREFIXES: intent.prefixes, "prefix_published": True}
    bind_opponent_land_prefix(host, item, check)
    owners = {row.object_id: owner for owner, rows in prefix_identities(intent.prefixes) for row in rows}
    if (len(cards) != len(owners) or any(card.owner != owners.get(card.object_id)
            or not set(host.seats) <= set(card.revealed_to) for card in cards)):
        raise ValueError("Opponent library cards must be the original publicly revealed objects")


@dataclass(frozen=True, slots=True)
class OpponentLandPrefixChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.library.opponents.land_prefix.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "404.3", "603.2", "608.2c", "701.20a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("controller", "target_player", "land_count", PREFIXES, "prefix_published", "player", "orders", "replacement_selections")
    private_data: tuple[str, ...] = (PREFIXES,)
    projected_fields: tuple[str, ...] = ("stack", "operation", "objects", "legal_actions")
    mutation_path: tuple[str, ...] = ("RevealLibraryCardsIntent", "MoveObjectsSimultaneouslyIntent")
    replay_fixture: str = "opponents-land-prefix-graveyard"
    test_modules: tuple[str, ...] = ("tests.test_reveal_until_library_selection",)

    def prepare(self, effect, context):
        if effect.get("controller") != context.stack_controller:
            raise SemanticChoiceError("Opponent reveals require the original resolving controller")
        if "orders" in effect:
            try:
                orders = _check_orders(effect)
                group = orders.current_group
                if group.owner != context.actor:
                    raise ValueError("The next graveyard order belongs to another owner")
                objects = []
                for ref, identity in group.members:
                    obj = context.query.object(ref, zones=("library",))
                    if obj is None or obj.owner != group.owner or obj.logical_object_id != identity.logical_object_id:
                        raise ValueError("The next graveyard order changed its exact revealed object")
                    objects.append({"id": ref, "name": obj.printed_name})
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return _order_request(effect, group, objects, context.stack_ref)
        if context.actor != context.stack_controller:
            raise SemanticChoiceError("Only the resolving controller can start the opponent reveal")
        if effect.get("prefix_published") is True:
            move = _intent(effect, stack_ref=context.stack_ref, reason=context.stack_label)
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=move,
                reason="Put all revealed cards into their owners' graveyards.",
            )
        groups = prefix_identities(effect[PREFIXES])
        reveals = tuple(RevealLibraryCardsIntent(
            owner, owner, owner, tuple(row.ref for row in rows), context.stack_label, public=True,
            announce_public_prefix=True, retain_public_top_visibility=True,
        ) for owner, rows in groups if rows)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=reveals,
            reason="Reveal the complete original opponent prefixes.",
            prepend_effects=(FrozenMap({**effect, "prefix_published": True}),) if reveals else (),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        try:
            orders = _check_orders(effect)
            owner = orders.current_group.owner
            if (owner not in query.active_seats or not isinstance(response, Mapping)
                    or set(response) - {"action", "action_id", "choice_schema", "cards"}
                    or "cards" not in response):
                raise ValueError("Submit only the complete issued graveyard permutation")
            updated = orders.submit(owner, response["cards"])
            if updated.current_group is not None:
                return SemanticChoiceCompletion(repeat_effect=FrozenMap({
                    **effect, "player": updated.current_group.owner, "orders": updated.to_dict(),
                }))
            return intent_completion(
                intent=_intent(
                    effect, stack_ref=continuation.stack_ref,
                    reason=continuation.note or "Put the revealed library cards into their owners' graveyards.", orders=updated,
                ),
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
