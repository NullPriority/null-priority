from __future__ import annotations

"""A self-copy that retains the original targeted upkeep trigger."""

from collections.abc import Mapping

from ..replacement.face_status_copy import upkeep_refacing_condition
from ..replacement.immutable import thaw_value


PERSISTENT_SELF_COPY_TRIGGER_FIELD = "persistent_self_copy_trigger_version"
PERSISTENT_SELF_COPY_TRIGGER_CAPABILITY = "continuous.resolution.self_copy_retains_trigger"
PERSISTENT_SELF_COPY_TRIGGER_TEMPLATE = "self-copy-retains-upkeep-trigger-v1"
NAMED_DINOSAUR_SELF_COPY_TEMPLATE = "self-copy-retains-named-dinosaur-attack-trigger-v2"
NAMED_DINOSAUR_SELF_COPY_CAPABILITY = "continuous.resolution.named_self_copy_retains_attack_trigger"
NAMED_DINOSAUR_SELF_COPY_VERSION = 2
PERSISTENT_SELF_COPY_TRIGGER_LEAF = (
    PERSISTENT_SELF_COPY_TRIGGER_CAPABILITY, "target.revalidate_resolution",
)
PERSISTENT_SELF_COPY_TRIGGER_DEPENDENCIES = (
    *PERSISTENT_SELF_COPY_TRIGGER_LEAF, "effect.choice.optional_fixed", "trigger.placement.apnap",
)


def self_copy_upkeep_target():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "count": 1, "another": True}


def self_copy_upkeep_instruction():
    return {"op": "copy_until_end_of_turn", PERSISTENT_SELF_COPY_TRIGGER_FIELD: 1,
            "source": "$source.zone_object", "target": "$target.0"}


def self_copy_upkeep_effect():
    return {"op": "offer_optional_effect", "player": "$controller",
            "effects": [self_copy_upkeep_instruction()]}


def named_dinosaur_self_copy_condition():
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def named_dinosaur_self_copy_target():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    return DirectPermanentTargetSpec(
        subtypes_any=("dinosaur",), controller_relation="you", source_exclusion=True,
    ).to_target_schema()


def named_dinosaur_self_copy_effect(name):
    child = {
        **self_copy_upkeep_instruction(), PERSISTENT_SELF_COPY_TRIGGER_FIELD: NAMED_DINOSAUR_SELF_COPY_VERSION,
        "name": name,
    }
    return {**self_copy_upkeep_effect(), "effects": [child]}


def named_dinosaur_self_copy_dependencies():
    return (
        *PERSISTENT_SELF_COPY_TRIGGER_DEPENDENCIES, NAMED_DINOSAUR_SELF_COPY_CAPABILITY,
        "trigger.event.normalized_public_action",
    )


def is_persistent_self_copy_trigger(effect):
    return isinstance(effect, Mapping) and PERSISTENT_SELF_COPY_TRIGGER_FIELD in effect


def validate_self_copy_upkeep_instruction(effect, *, resolved=False):
    expected = self_copy_upkeep_instruction()
    if not is_persistent_self_copy_trigger(effect) or type(effect[PERSISTENT_SELF_COPY_TRIGGER_FIELD]) is not int:
        raise ValueError("Self-copy with a retained trigger requires its exact version")
    version = effect[PERSISTENT_SELF_COPY_TRIGGER_FIELD]
    if version == NAMED_DINOSAUR_SELF_COPY_VERSION:
        name = effect.get("name")
        if type(name) is not str or not name or name.strip() != name or not name.isprintable():
            raise ValueError("Named self-copy requires a nonempty printed exception name")
        expected = named_dinosaur_self_copy_effect(name)["effects"][0]
    elif version != 1:
        raise ValueError("Self-copy with a retained trigger requires its exact version")
    if not resolved:
        if dict(effect) != expected:
            raise ValueError("Self-copy requires its original source and announced target")
    elif (
        set(effect) - {"_runtime_source", "reason"} != set(expected) or effect["op"] != expected["op"]
        or type(effect["target"]) is not str or not effect["target"]
        or (effect["source"] is not None and (type(effect["source"]) is not str or not effect["source"]))
    ):
        raise ValueError("Self-copy requires its resolved source and announced target")


def persistent_self_copy_trigger_dependencies(program):
    effects = thaw_value(program.effects)
    if len(effects) != 1 or len(effects[0].get("effects", ())) != 1:
        raise ValueError("Self-copy requires one optional instruction")
    child, = effects[0]["effects"]
    validate_self_copy_upkeep_instruction(child)
    named = child[PERSISTENT_SELF_COPY_TRIGGER_FIELD] == NAMED_DINOSAUR_SELF_COPY_VERSION
    condition = named_dinosaur_self_copy_condition() if named else upkeep_refacing_condition()
    target = named_dinosaur_self_copy_target() if named else self_copy_upkeep_target()
    expected = named_dinosaur_self_copy_effect(child["name"]) if named else self_copy_upkeep_effect()
    if (
        program.event != ("creature.attacks" if named else "step.begin") or program.active_zone != "battlefield"
        or getattr(program, "cost_schema", None) is not None
        or thaw_value(program.event_condition) != condition or thaw_value(program.target_schema) != target
        or effects != [expected] or "intervening_condition" in program.coverage
    ):
        raise ValueError("Self-copy requires its exact original trigger and optional result")
    return named_dinosaur_self_copy_dependencies() if named else PERSISTENT_SELF_COPY_TRIGGER_DEPENDENCIES


def is_closed_persistent_self_copy_trigger(program):
    try:
        required = persistent_self_copy_trigger_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return set(required).issubset(program.capability_dependencies)
