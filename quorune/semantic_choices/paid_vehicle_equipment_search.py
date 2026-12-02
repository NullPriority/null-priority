"""Private Equipment or Vehicle search and its post-shuffle comparison."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..library_order_model import fixed_shuffle_effect
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap
from ..rules.paid_vehicle_equipment_search import CAPABILITY, OPERATION
from ..scalar_effect_amount_model import PaidSacrificeManaValueSnapshot
from .artifact_search_exchange import _locked_move
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


_BASE = {"op", "schema_version", "phase", "paid"}
_POST = {"selected", "object_id", "initial_mana_value"}


def _price(effect):
    try:
        return PaidSacrificeManaValueSnapshot.from_dict(effect.get("paid")).mana_value
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError("The private search requires its original paid mana value") from exc


def _remaining_search_objects(query, actor):
    permitted = set(query.library_search_refs(actor))
    return {row.ref: row for row in query.objects(zones=("library",), owner=actor) if row.ref in permitted}


def _scry_result(effect, query, actor):
    row = query.object(effect["selected"], zones=("battlefield", "exile", "graveyard", "hand", "library"))
    if row is not None and row.object_id != effect["object_id"]:
        raise SemanticChoiceError("The conditional Scry lost the selected card")
    try:
        value = public_mana_value({"mana_value": effect["initial_mana_value"] if row is None else row.mana_value})
    except ValueError as exc:
        raise SemanticChoiceError("The selected card must record its nonnegative mana value") from exc
    return (FrozenMap({"op": "scry", "player": actor, "count": 2}),) if value < _price(effect) else ()


@dataclass(frozen=True, slots=True)
class PaidVehicleEquipmentSearchHandler:
    operation: str = OPERATION
    handler_id: str = "choice.library.paid-equipment-vehicle-scry.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 601.2h", "CR 608.2c", "CR 608.2h", "CR 701.23", "CR 701.24")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "phase", "paid", "candidates",
                                           "selected", "object_id", "initial_mana_value")
    private_data: tuple[str, ...] = ("eligible library refs", "selected search object")
    projected_fields: tuple[str, ...] = ("prompt", "search_cards", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent", "fixed_shuffle_effect", "Scry")
    replay_fixture: str = "equipment-vehicle-search-paid-scry"
    test_modules: tuple[str, ...] = ("tests.test_ordinary_saddle",)

    def prepare(self, effect, context):
        actor = context.actor
        if (actor != context.stack_controller or actor not in context.query.active_seats
                or type(effect.get("schema_version")) is not int or effect["schema_version"] != 1
                or effect.get("op") != OPERATION):
            raise SemanticChoiceError("The private search belongs to its original resolving controller")
        _price(effect)
        phase = effect.get("phase")
        if phase == "compare" and set(effect) == _BASE | _POST:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("Compare the found card with the paid permanent",
                    prepend_effects=_scry_result(effect, context.query, actor)),
            )
        if phase != "search" or set(effect) != _BASE:
            raise SemanticChoiceError("The private search has an invalid continuation")
        rows = _remaining_search_objects(context.query, actor) if context.query.library_search_allowed(actor) else {}
        if not rows:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("No eligible Equipment or Vehicle is available",
                    prepend_effects=(FrozenMap(fixed_shuffle_effect(actor)),)),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose an Equipment or Vehicle card, or fail to find.",
                choice=ObjectChoice("card", tuple(sorted(rows)), ("library",), minimum=0, maximum=1,
                                    optional=True, visibility="actor_private", owner_relation="actor",
                                    schema_extras=FrozenMap({"rules_may_fail_to_find": True})),
                public_context=FrozenMap({"stack": context.stack_ref,
                    "search_cards": [{"id": ref, "name": rows[ref].printed_name} for ref in sorted(rows)]}),
            ),
            continuation_effect=FrozenMap({**effect, "candidates": {key: row.logical_object_id for key, row in rows.items()}}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        candidates = effect.get("candidates")
        if (effect.get("phase") != "search" or not isinstance(candidates, Mapping)
                or set(effect) != _BASE | {"candidates"} or not query.library_search_allowed(actor)):
            raise SemanticChoiceError("The Equipment or Vehicle search lost its original private scope")
        _price(effect)
        selected = response.get("card")
        shuffle = FrozenMap(fixed_shuffle_effect(actor))
        if selected is None:
            return SemanticChoiceCompletion(prepend_effects=(shuffle,))
        current = _remaining_search_objects(query, actor)
        if (type(selected) is not str or selected not in candidates or selected not in current
                or current[selected].logical_object_id != candidates[selected]):
            raise SemanticChoiceError("Choose only an eligible original Equipment or Vehicle card")
        row = current[selected]
        effect = {key: value for key, value in effect.items() if key != "candidates"}
        scry = FrozenMap({**effect, "phase": "compare", "selected": selected, "object_id": row.object_id,
                          "initial_mana_value": row.mana_value})
        return SemanticChoiceCompletion(
            intents=(_locked_move(row, actor, "battlefield", "Equipment or Vehicle search", optional_if_missing=True),),
            prepend_effects=(shuffle, scry),
        )
