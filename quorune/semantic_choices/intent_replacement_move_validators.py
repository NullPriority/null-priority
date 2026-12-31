from __future__ import annotations

from typing import Any, Mapping

from ..entry_counter_model import EffectEntryCounter, EntryCounterError
from ..library_order_model import LibraryArrivalOrder
from ..replacement.immutable import FrozenMap
from ..zone_trigger_events import ZoneTransitionKind
from .intent_replacement_identity import (
    _LIFE_CHANGE_FIELDS,
    _REASON_FIELD,
    _SIMULTANEOUS_MOVE_FIELDS,
    _SIMULTANEOUS_MOVE_TRANSITION_FIELDS,
    _ZONE_MOVE_EFFECT_ENTRY_FIELDS,
    _ZONE_MOVE_FIELDS,
    semantic_intent_identity,
)
from .model import SemanticChoiceError


def _string_sequence(value: Any, *, field_name: str) -> list[str]:
    if (
        not isinstance(value, (list, tuple))
        or any(type(item) is not str or not item for item in value)
        or len(value) != len(set(value))
    ):
        raise SemanticChoiceError(f"{field_name} must be unique strings")
    return list(value)


def _validate_enchantment_entry_identity(value):
    if not isinstance(value, Mapping):
        raise SemanticChoiceError("Enchantment return identity must be an object")
    source = value.get("entry_source_ref")
    fields = {key: child for key, child in value.items() if key != "entry_source_ref"}
    if "transformed_entry" in fields:
        raise SemanticChoiceError("Transformed entry cannot carry an enchantment-setting intent")
    result = _validate_zone_move_intent_identity(fields)
    if (type(source) is not str or not source or source.startswith("$")
            or result["expected_zones"] != ["graveyard"] or result["destination"] != "battlefield"
            or type(result.get("expected_zone_change_counter")) is not int or not result["optional_if_missing"]
            or result["new_controller"] is None or result.get("effect_entry_counters") != []):
        raise SemanticChoiceError("Enchantment return lost its original source or graveyard incarnation")
    return {**result, "entry_source_ref": source}


def _validate_zone_move_intent_identity(value):
    if not isinstance(value, Mapping):
        raise SemanticChoiceError("Zone-move intent identity must be an object")
    manifest_entry = value.get('manifest_entry', False)
    cloak_entry = value.get('cloak_entry', False)
    if (type(manifest_entry) is not bool or type(cloak_entry) is not bool
            or manifest_entry and cloak_entry or 'cloak_entry' in value and not cloak_entry):
        raise SemanticChoiceError('A face-down zone intent requires one valid entry method')
    transformed_entry = value.get("transformed_entry", False)
    if "transformed_entry" in value and transformed_entry is not True:
        raise SemanticChoiceError("Transformed entry must use its canonical intent marker")
    actual = set(value) - {'manifest_entry', 'cloak_entry', 'transformed_entry', 'suspend_source'}
    if (
        actual != _ZONE_MOVE_FIELDS
        and actual != _ZONE_MOVE_EFFECT_ENTRY_FIELDS
    ):
        expected = (
            _ZONE_MOVE_EFFECT_ENTRY_FIELDS
            if actual.intersection(
                {"expected_zone_change_counter", "effect_entry_counters"}
            )
            else _ZONE_MOVE_FIELDS
        )
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details = [
            *(f"missing {name}" for name in missing),
            *(f"unknown {name}" for name in unknown),
        ]
        raise SemanticChoiceError(
            "Zone-move intent identity fields: " + "; ".join(details)
        )
    actor = value["actor"]
    object_ref = value["object_ref"]
    destination = value["destination"]
    reason = value[_REASON_FIELD]
    new_controller = value["new_controller"]
    tapped_policy = value["tapped_policy"]
    if any(
        type(item) is not str or not item
        for item in (actor, object_ref, destination, reason)
    ):
        raise SemanticChoiceError("Zone-move intent identity is malformed")
    if new_controller is not None and (
        type(new_controller) is not str or not new_controller
    ):
        raise SemanticChoiceError("Zone-move controller identity is malformed")
    if tapped_policy not in {"preserve", "land_entry", "tapped", "untapped"}:
        raise SemanticChoiceError("Zone-move tapped policy is malformed")
    for field_name in (
        "owned_only",
        "controlled_only",
        "semantic_events",
        "optional_if_missing",
    ):
        if type(value[field_name]) is not bool:
            raise SemanticChoiceError(
                f"Zone-move {field_name} must be a boolean"
            )
    result = {
        "actor": actor,
        "object_ref": object_ref,
        "expected_zones": _string_sequence(
            value["expected_zones"], field_name="expected_zones"
        ),
        "destination": destination,
        _REASON_FIELD: reason,
        "required_types": _string_sequence(
            value["required_types"], field_name="required_types"
        ),
        "owned_only": value["owned_only"],
        "controlled_only": value["controlled_only"],
        "new_controller": new_controller,
        "tapped_policy": tapped_policy,
        "semantic_events": value["semantic_events"],
        "optional_if_missing": value["optional_if_missing"],
    }
    if "suspend_source" in value:
        source = value["suspend_source"]
        if (type(source) is not str or not source or source.startswith("$") or not result["owned_only"]
                or result["expected_zones"] != ["hand"] or destination != "exile"
                or type(value.get("expected_zone_change_counter")) is not int or new_controller is not None
                or result["controlled_only"] or result["required_types"] or result["optional_if_missing"]
                or not result["semantic_events"] or tapped_policy != "preserve"):
            raise SemanticChoiceError("Invalid hand suspension identity")
        result["suspend_source"] = source
    if manifest_entry or cloak_entry:
        from ..manifest import face_down_entry_source_zone

        zones = value["expected_zones"]
        if (len(zones) != 1 or not face_down_entry_source_zone(zones[0], cloaked=cloak_entry)
                or zones[0] == "hand" and value["owned_only"] is not True
                or destination != 'battlefield' or new_controller != actor
                or type(value.get('expected_zone_change_counter')) is not int):
            raise SemanticChoiceError('Face-down intent source and controller binding is malformed')
        result['cloak_entry' if cloak_entry else 'manifest_entry'] = True
    if transformed_entry:
        if (manifest_entry or cloak_entry or value["expected_zones"] != ["graveyard"] or destination != "battlefield"
                or new_controller is None or tapped_policy != "tapped"
                or type(value.get("expected_zone_change_counter")) is not int or value["expected_zone_change_counter"] < 1
                or value.get("effect_entry_counters")):
            raise SemanticChoiceError("Transformed return has an invalid original graveyard identity")
        result["transformed_entry"] = True
    if actual == _ZONE_MOVE_EFFECT_ENTRY_FIELDS:
        incarnation = value["expected_zone_change_counter"]
        if incarnation is not None and (
            type(incarnation) is not int or incarnation < 0
        ):
            raise SemanticChoiceError(
                "Zone-move zone-change counter is malformed"
            )
        raw_counters = value["effect_entry_counters"]
        if not isinstance(raw_counters, (list, tuple)):
            raise SemanticChoiceError(
                "Zone-move effect entry counters must be an array"
            )
        try:
            counters = tuple(
                EffectEntryCounter.from_dict(counter)
                for counter in raw_counters
            )
        except (EntryCounterError, TypeError) as exc:
            raise SemanticChoiceError(
                "Zone-move effect entry counters are malformed"
            ) from exc
        if counters and incarnation is None:
            raise SemanticChoiceError(
                "Effect-generated entry counters require pinned object identity"
            )
        if counters and value["destination"] != "battlefield":
            raise SemanticChoiceError(
                "Effect-generated entry counters require a battlefield move"
            )
        result.update(
            {
                "expected_zone_change_counter": incarnation,
                "effect_entry_counters": [
                    counter.to_dict() for counter in counters
                ],
            }
        )
    return result


def _validate_simultaneous_move_intent_identity(
    value: Mapping[str, Any],
    *, kind: str = "move_objects_simultaneously",
) -> dict[str, Any]:
    if kind == 'graveyard_library_cost_batch':
        from ..semantic_runtime.graveyard_library_cost_intent import GraveyardLibraryCostBatchIntent
        try:return GraveyardLibraryCostBatchIntent.from_identity(value).identity()
        except (TypeError, ValueError, KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
    from ..discard_effect_origin import DiscardEffectOrigin

    from ..public_zone_moves import PublicBattlefieldController

    from ..semantic_runtime.zone_move_intent import (
        GroupedLibraryLandReturnIntent, MultiownerFrontFaceGraveyardReturnIntent, OpposingHandCreatureExileIntent,
    )

    optional = {"library_order", "discard_effect_origin", "entry_life_payment_refs", "multiowner_graveyard_creature_return",
                "linked_landfall_settlement", "grouped_library_land_return", "opposing_hand_creature_exile",
                "sacrifice_return_receipt"}
    if not isinstance(value, Mapping) or set(value) - optional not in {
        frozenset(_SIMULTANEOUS_MOVE_FIELDS),
        frozenset(_SIMULTANEOUS_MOVE_TRANSITION_FIELDS),
    }:
        raise SemanticChoiceError(
            "Simultaneous-move intent identity fields are malformed"
        )
    try:
        multiowner = "multiowner_graveyard_creature_return" in value
        multiowner_version = value.get("multiowner_graveyard_creature_return")
        if multiowner and (type(multiowner_version) is not int or multiowner_version not in {1, 2}):
            raise ValueError("Malformed multiowner creature return")
        grouped_return = "grouped_library_land_return" in value
        hand_exile = "opposing_hand_creature_exile" in value
        group = value.get("grouped_library_land_return")
        if grouped_return and (not isinstance(group, Mapping) or set(group) != {"schema_version", "graveyard_owner"}
                or type(group["schema_version"]) is not int or group["schema_version"] != 1):
            raise ValueError("Malformed grouped library land return")
        returning = "sacrifice_return_receipt" in value
        if sum((returning, multiowner, grouped_return, hand_exile, "linked_landfall_settlement" in value)) > 1:
            raise ValueError("A move cannot carry multiple specialized movement authorities")
        from ..semantic_runtime.linked_landfall_settlement_intent import linked_landfall_intent_fields
        if returning:
            from ..semantic_runtime.zone_move_intent import SacrificeReturnMove
            owner, extra = SacrificeReturnMove, {"receipt": FrozenMap(value["sacrifice_return_receipt"])}
        elif grouped_return:
            owner, extra = GroupedLibraryLandReturnIntent, {"graveyard_owner": group["graveyard_owner"]}
        elif hand_exile:
            owner, extra = OpposingHandCreatureExileIntent, {"receipt": FrozenMap(value["opposing_hand_creature_exile"])}
        elif multiowner:
            owner, extra = MultiownerFrontFaceGraveyardReturnIntent, {}
        else:
            owner, extra = linked_landfall_intent_fields(value)
        intent = owner(
            **extra,
            actor=value["actor"],
            object_refs=tuple(value["object_refs"]),
            expected_zones=tuple(value["expected_zones"]),
            destination=value["destination"],
            reason=value[_REASON_FIELD],
            owned_only=value["owned_only"],
            controlled_only=value["controlled_only"],
            transition_kind=ZoneTransitionKind(
                value.get("transition_kind", ZoneTransitionKind.ORDINARY.value)
            ),
            library_order=LibraryArrivalOrder.from_dict(value["library_order"]) if "library_order" in value else None,
            discard_effect_origin=DiscardEffectOrigin.from_dict(value["discard_effect_origin"]) if "discard_effect_origin" in value else None,
            battlefield_controller=(PublicBattlefieldController.OWNER if multiowner_version == 1
                or returning and value["destination"] == "battlefield"
                else PublicBattlefieldController.ACTOR
                if multiowner or grouped_return or "entry_life_payment_refs" in value else None),
            battlefield_tapped=grouped_return,
            entry_life_payment_refs=tuple(value.get("entry_life_payment_refs", ())),
        )
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(
            "Simultaneous-move intent identity is malformed"
        ) from exc
    canonical = semantic_intent_identity(intent)[1]
    if "entry_life_payment_refs" in value and canonical.get("entry_life_payment_refs") != value["entry_life_payment_refs"]:
        raise SemanticChoiceError("Simultaneous-move entry-payment identity is not canonical")
    return canonical


def _validate_life_change_intent_identity(
    value: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != _LIFE_CHANGE_FIELDS:
        raise SemanticChoiceError(
            "Life-change intent identity fields are malformed"
        )
    actor = value["actor"]
    player = value["player"]
    amount = value["amount"]
    reason = value[_REASON_FIELD]
    source = value["source_ref"]
    if (
        any(
            type(item) is not str or not item
            for item in (actor, player, reason)
        )
        or type(amount) is not int
        or (source is not None and (type(source) is not str or not source))
    ):
        raise SemanticChoiceError("Life-change intent identity is malformed")
    return {
        "actor": actor,
        "player": player,
        "amount": amount,
        _REASON_FIELD: reason,
        "source_ref": source,
    }
