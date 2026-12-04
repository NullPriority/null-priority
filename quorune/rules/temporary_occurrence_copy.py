"""Optional temporary copying of the original other controlled entrant."""

from collections.abc import Mapping

from ..defined_token_faces import single_face_copy_values
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..token_copy_recipes import (
    NAMED_LEGENDARY_COPY_VERSION, TokenCopyExceptionSpec, TokenCopyRecipeSpec, apply_copy_exception,
)
from ..token_copy_references import copy_reference_snapshot
from .temporary_copy_subject import _copy_object_from_reference, copy_subject_object_reference
from .temporary_self_copy import TEMPORARY_SELF_COPY_OPERATION


TEMPORARY_OCCURRENCE_COPY_OPERATION = "offer_temporary_occurrence_copy"
TEMPORARY_OCCURRENCE_COPY_CAPABILITY = "continuous.resolution.temporary_occurrence_creature_copy"
TEMPORARY_OCCURRENCE_COPY_MECHANIC = "temporary-occurrence-creature-copy"
TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION = "temporary_occurrence_copy_commit_version"
NAMED_LEGENDARY_OCCURRENCE_COPY_CAPABILITY = "continuous.resolution.named_legendary_dragon_occurrence_copy"
NAMED_LEGENDARY_OCCURRENCE_COPY_VARIANT = "controlled_dragon_arrival_named_legendary_copy"
NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE = "controlled-dragon-arrival-named-legendary-copy-v1"
TEMPORARY_OCCURRENCE_COPY_RULES = ("113.7a", "400.7", "514.2", "603.2", "608.2d", "608.2h", "707.2", "702.26b")
_EVENT_MODEL = TokenCopyRecipeSpec("event_object")
_EVENT_CONDITION = {
    "all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
    ]
}
_DEPENDENCIES = (
    TEMPORARY_OCCURRENCE_COPY_CAPABILITY, "effect.choice.optional_fixed",
    "trigger.event.normalized_zone_change",
)


def temporary_occurrence_copy_effect(*, exception=None):
    basic = {
        "op": TEMPORARY_OCCURRENCE_COPY_OPERATION, "schema_version": 1,
        "player": "$controller", "receiver": "$source.zone_object", "copy_spec": _EVENT_MODEL.to_dict(),
    }
    if exception is None:
        return basic
    if exception.schema_version != NAMED_LEGENDARY_COPY_VERSION:
        raise ValueError("The Dragon occurrence uses the exact named legendary copy exception")
    return {**basic, "schema_version": 2, "copy_exception": exception.to_dict()}


def temporary_occurrence_copy_condition_matches(condition):
    return thaw_value(condition) == _EVENT_CONDITION


def represents_temporary_occurrence_copy(effects):
    return any(effect.get("op") == TEMPORARY_OCCURRENCE_COPY_OPERATION for effect in effects)


def temporary_occurrence_copy_event(effect):
    return "permanent.enter" if effect.get("schema_version") == 2 else "creature.enter"


def _compiled_copy_exception(effect):
    if not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int:
        raise ValueError("Temporary occurrence copy requires a versioned compiler instruction")
    exception = TokenCopyExceptionSpec.from_dict(effect.get("copy_exception")) if effect["schema_version"] == 2 else None
    if thaw_value(effect) != temporary_occurrence_copy_effect(exception=exception):
        raise ValueError("Temporary occurrence copy changed its original controller, receiver or model")
    return exception


def temporary_occurrence_copy_node_capabilities(*, effects, target_schema, mechanic_ids):
    if len(effects) != 1 or target_schema is not None:
        return ()
    try:
        exception = _compiled_copy_exception(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return (*_DEPENDENCIES, NAMED_LEGENDARY_OCCURRENCE_COPY_CAPABILITY) if exception is not None else _DEPENDENCIES


def temporary_occurrence_copy_runtime_dependencies(program):
    if not represents_temporary_occurrence_copy(program.effects):
        return ()
    required = temporary_occurrence_copy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required or program.active_zone != "battlefield" or program.event != temporary_occurrence_copy_event(program.effects[0]):
        raise ValueError("Temporary occurrence copying requires its original battlefield entry")
    if NAMED_LEGENDARY_OCCURRENCE_COPY_CAPABILITY in required:
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from .qualified_entry_effects import controlled_subtype_entry_condition

        if (thaw_value(program.event_condition) != controlled_subtype_entry_condition("dragon")
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.handlers
                or program.cost_schema is not None or program.trigger_limit is not None):
            raise ValueError("Named legendary occurrence copying requires the original controlled Dragon entry")
    elif not temporary_occurrence_copy_condition_matches(program.event_condition):
        raise ValueError("Temporary occurrence copying requires its original other controlled creature entry")
    return required


def bind_temporary_occurrence_copy(host, item, raw_effect, effect):
    exception = _compiled_copy_exception(raw_effect)
    kinds = {"triggered_ability", "triggered_ability_copy"} if exception is not None else {"triggered_ability"}
    if item.kind not in kinds or effect.get("player") != item.controller:
        raise ValueError("Temporary occurrence copy lost its original trigger and controller")
    receiver_ref = effect["receiver"]
    if receiver_ref is None:
        return None
    receiver = host.state.cards.get(item.source_object_id)
    if (receiver is None or receiver.ref != receiver_ref or receiver.zone != "battlefield"
            or receiver.phased_out or receiver.logical_object_id != item.context.get("source_logical_object_id")):
        return None
    model = copy_reference_snapshot(host, item, _EVENT_MODEL, use_phased_lki=True)
    if not isinstance(model.get("snapshot"), Mapping) or not isinstance(model["snapshot"].get("characteristics"), Mapping):
        raise ValueError("Temporary occurrence copy has no retained copiable values")
    values = single_face_copy_values(model["snapshot"]["characteristics"])
    if exception is not None:
        values = apply_copy_exception(values, exception)
    return {"op": TEMPORARY_OCCURRENCE_COPY_OPERATION, "schema_version": 1, "player": item.controller,
            "receiver": copy_subject_object_reference(receiver), "model_ref": model["ref"], "values": values}


def validate_bound_temporary_occurrence_copy(effect, actor):
    if (not isinstance(effect, Mapping)
            or set(effect) != {"op", "schema_version", "player", "receiver", "model_ref", "values"}
            or effect["op"] != TEMPORARY_OCCURRENCE_COPY_OPERATION or type(effect["schema_version"]) is not int
            or effect["schema_version"] != 1 or effect["player"] != actor
            or type(effect["model_ref"]) is not str or not effect["model_ref"]
            or not isinstance(effect["receiver"], Mapping) or not isinstance(effect["values"], Mapping)):
        raise ValueError("Temporary occurrence copy requires its sealed controller, receiver and copiable values")


def temporary_occurrence_copy_commit_effect(effect):
    return FrozenMap({"op": TEMPORARY_SELF_COPY_OPERATION, TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION: 1,
                      "receiver": effect["receiver"], "model_ref": effect["model_ref"], "values": effect["values"]})


def prepare_temporary_occurrence_copy_commit(host, effect):
    fields = {"op", TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION, "receiver", "model_ref", "values"}
    if (not fields <= set(effect) <= fields | {"reason", "_runtime_source"}
            or effect["op"] != TEMPORARY_SELF_COPY_OPERATION
            or type(effect[TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION]) is not int
            or effect[TEMPORARY_OCCURRENCE_COPY_COMMIT_VERSION] != 1
            or type(effect["model_ref"]) is not str or not effect["model_ref"]
            or not isinstance(effect["values"], Mapping)):
        raise GameRuleError("Temporary occurrence copy commit has an invalid retained frame")
    receiver = _copy_object_from_reference(host, effect["receiver"])
    return effect["model_ref"], (receiver,) if receiver is not None else (), thaw_value(effect["values"])
