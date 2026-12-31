"""Resolve a private search, then equip the actual entrant without targeting."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..library_order_model import fixed_shuffle_effect
from ..replacement.immutable import FrozenMap
from ..rules.equipment_search_attachment import DEPENDENCIES, OPERATION, search_effect
from .artifact_search_exchange import _locked_move
from .created_token_counters import _attach_effect
from .model import (
    ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError, automatic_preparation,
    intent_completion, requested_preparation,
)
from .paid_vehicle_equipment_search import _remaining_search_objects


_ATTACH_FIELDS = {"op", "schema_version", "phase", "equipment", "object_id", "incarnation"}


def _equipment_cards(query, actor):
    if not query.library_search_allowed(actor):
        return {}
    return {ref: row for ref, row in _remaining_search_objects(query, actor).items()
            if "equipment" in row.subtypes}


def _recipients(effect, query, actor):
    rows = {}
    for ref in query.choice_candidate_refs():
        card = query.object(ref, zones=("battlefield",))
        if card is None or card.controller != actor or card.phased_out or ref in rows:
            raise SemanticChoiceError("Equipment requires a current legal controlled creature")
        rows[ref] = card.logical_object_id
    return FrozenMap(rows)


def _validate(effect, actor, query, *, completing):
    if (actor not in query.active_seats or effect.get("op") != OPERATION
            or type(effect.get("schema_version")) is not int or effect["schema_version"] != 1):
        raise SemanticChoiceError("Invalid Equipment search or actor")
    if effect.get("phase") == "search":
        fields = set(search_effect())
    elif effect.get("phase") == "attach" and all(
        type(effect.get(key)) is str and effect[key] for key in ("equipment", "object_id", "incarnation")
    ):
        fields = _ATTACH_FIELDS
    else:
        raise SemanticChoiceError("Invalid Equipment search phase")
    if set(effect) != fields | ({"candidates"} if completing else set()):
        raise SemanticChoiceError("Invalid Equipment search continuation")


@dataclass(frozen=True, slots=True)
class EquipmentSearchAttachmentHandler:
    operation: str = OPERATION
    handler_id: str = "choice.library.equipment-search-attachment.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 301.5", "CR 608.2c", "CR 701.3", "CR 701.23", "CR 701.24", "CR 702.16", "CR 702.18",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "schema_version", "phase", "candidates", "equipment", "object_id", "incarnation",
    )
    private_data: tuple[str, ...] = ("eligible library refs", "selected search object")
    projected_fields: tuple[str, ...] = ("operation", "prompt", "search_cards", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent", "attach", "fixed_shuffle_effect")
    replay_fixture: str = "equipment-search-attachment"
    test_modules: tuple[str, ...] = ("tests.test_fixed_attachment_actions",)

    def prepare(self, effect, context):
        actor, query = context.actor, context.query
        if actor != context.stack_controller:
            raise SemanticChoiceError("Only the resolving controller may search for Equipment")
        _validate(effect, actor, query, completing=False)
        if effect["phase"] == "attach":
            offered = _recipients(effect, query, actor)
            if len(offered) < 2:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="At most one legal creature can receive the found Equipment.",
                    prepend_effects=(_attach_effect(effect["equipment"], next(iter(offered))),) if offered else (),
                )
            return requested_preparation(
                prompt="Choose a creature you control to equip.",
                choice=ObjectChoice("objects", tuple(offered), ("battlefield",), controller_relation="actor"),
                public_context=FrozenMap({"operation": self.operation}),
                continuation_effect=FrozenMap({**effect, "candidates": offered}),
            )
        cards = _equipment_cards(query, actor)
        if not cards:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect), reason="No eligible Equipment is available.",
                prepend_effects=(FrozenMap(fixed_shuffle_effect(actor)),),
            )
        refs = tuple(sorted(cards))
        return requested_preparation(
            prompt="Choose an Equipment card or fail to find.",
            choice=ObjectChoice(
                "card", refs, ("library",), minimum=0, optional=True,
                visibility="actor_private", owner_relation="actor",
                schema_extras=FrozenMap({"rules_may_fail_to_find": True}),
            ),
            public_context=FrozenMap({
                "operation": self.operation, "stack": context.stack_ref,
                "search_cards": [{"id": ref, "name": cards[ref].printed_name} for ref in refs],
            }),
            continuation_effect=FrozenMap({**effect, "candidates": {ref: cards[ref].logical_object_id for ref in refs}}),
        )

    def complete(self, continuation, response, query):
        effect, actor = continuation.effect, continuation.semantic_frame.controller
        _validate(effect, actor, query, completing=True)
        offered = effect["candidates"]
        if not isinstance(offered, Mapping) or not offered:
            raise SemanticChoiceError("Equipment choice requires the original candidates")
        fields = set(response) - {"action", "action_id", "choice_schema"}
        if effect["phase"] == "attach":
            chosen = response.get("objects")
            if (fields != {"objects"} or len(offered) < 2 or offered != _recipients(effect, query, actor)
                    or not isinstance(chosen, (tuple, list)) or len(chosen) != 1
                    or type(chosen[0]) is not str or chosen[0] not in offered):
                raise SemanticChoiceError("Choose one offered creature that can still be equipped")
            return SemanticChoiceCompletion(prepend_effects=(_attach_effect(effect["equipment"], chosen[0]),))
        if fields - {"card"}:
            raise SemanticChoiceError("The search accepts a single card reference or no selection")
        shuffle = FrozenMap(fixed_shuffle_effect(actor))
        selected = response.get("card")
        if selected is None:
            return SemanticChoiceCompletion(prepend_effects=(shuffle,))
        cards = _equipment_cards(query, actor)
        if (type(selected) is not str or selected not in cards
                or offered.get(selected) != cards[selected].logical_object_id):
            raise SemanticChoiceError("Choose an eligible original Equipment card")
        row = cards[selected]
        move = _locked_move(row, actor, "battlefield", "Equipment search")
        # Only the immediate successor of the chosen incarnation can be attached.
        # A replacement preventing entry still leaves the shuffle in the sequence.
        attach = FrozenMap({
            "op": OPERATION, "schema_version": 1, "phase": "attach",
            "equipment": row.ref, "object_id": row.object_id,
            "incarnation": f"{row.object_id}@{move.expected_zone_change_counter + 1}",
        })
        return intent_completion(move, prepend_effects=(attach, shuffle))
