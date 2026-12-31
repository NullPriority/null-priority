"""Closed beginning-of-combat choice for moving a controlled attachment set."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


OPERATION = "choose_controlled_attachment_set"
COMMIT_FIELD = "controlled_attachment_set_commit"
CAPABILITY = "attachment.action.controlled_set_to_target"
MECHANIC = "controlled-attachment-set"
VERSION = 1
SELF_VERSION = 2
SELF_TARGET = "$source.zone_object"
SELF_ENTRY_TEMPLATE = "controlled-attachment-set-to-self-entry-v1"
_TARGET = FrozenMap({"zones": ["player", "battlefield"], "categories": ["player", "permanent"], "count": 1})
_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "beginning_combat"},
]})
_FIELDS = frozenset({"op", "schema_version", "target"})
_PRINTED_BODY = "you may attach any number of auras and equipment you control to target permanent or player."
_SELF_ENTRY_BODY = "you may attach any number of auras and equipment you control to it."
_TARGETED_CAPABILITIES = (
    CAPABILITY, "target.revalidate_resolution", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "attachment.action.fixed_source", "attachment.aura.typed_restriction",
)
_SELF_CAPABILITIES = (
    CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
    "attachment.action.fixed_source", "attachment.aura.typed_restriction",
)


def attachment_set_choice(target="$target.0", *, version=VERSION):
    return {"op": OPERATION, "schema_version": version, "target": target}


def decode_attachment_set_choice_with_version(effect, *, resolved=False):
    if (set(effect) != _FIELDS or effect["op"] != OPERATION
            or type(effect["schema_version"]) is not int
            or effect["schema_version"] not in (VERSION, SELF_VERSION)):
        raise ValueError("The attachment choice requires its original instruction")
    version = effect["schema_version"]
    ref = effect["target"]
    if resolved:
        if ref is not None and (not isinstance(ref, str) or not ref or ref.startswith("$")):
            raise ValueError("The attachment choice requires one retained public target")
    else:
        expected = SELF_TARGET if version == SELF_VERSION else "$target.0"
        if ref != expected:
            raise ValueError("The attachment choice must use the original target reference")
    return ref, version


def decode_attachment_set_choice(effect, *, resolved=False):
    return decode_attachment_set_choice_with_version(effect, resolved=resolved)[0]


def controlled_attachment_set_trigger_result(binding, body):
    if (binding.event.value != "step.begin" or binding.active_zone != "battlefield"
            or FrozenMap(binding.event_condition or {}) != _CONDITION
            or " ".join(body.split()).casefold() != _PRINTED_BODY):
        return None
    return ("controlled-attachment-set-to-target-v1", (attachment_set_choice(),), thaw_value(_TARGET), (MECHANIC,))


def controlled_attachment_set_entry_result(body, *, event_phrase="enters"):
    if event_phrase != "enters" or " ".join(body.split()).casefold() != _SELF_ENTRY_BODY:
        return None
    return (SELF_ENTRY_TEMPLATE, (attachment_set_choice(SELF_TARGET, version=SELF_VERSION),),
            None, (MECHANIC,), None)


def controlled_attachment_set_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if MECHANIC not in mechanic_ids or len(effects) != 1 or cost_schema is not None:
        return ()
    try:
        _ref, version = decode_attachment_set_choice_with_version(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    if version == SELF_VERSION:
        return _SELF_CAPABILITIES if target_schema is None else ()
    if target_schema is None or FrozenMap(target_schema) != _TARGET:
        return ()
    return _TARGETED_CAPABILITIES


def controlled_attachment_set_runtime_dependencies(program):
    effects = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                    if isinstance(effect, Mapping) and effect.get("op") == OPERATION)
    if not effects and CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage:
        return ()
    required = controlled_attachment_set_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or tuple(program.effects) != effects
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("The optional attachment set requires its original controlled attachment-set trigger")
    version = effects[0]["schema_version"]
    if version == SELF_VERSION:
        if (program.event, program.active_zone) != ("permanent.enter.self", "battlefield") or program.event_condition:
            raise ValueError("The self-entry attachment set requires its original enters-the-battlefield trigger")
        return required
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != _CONDITION):
        raise ValueError("The optional attachment set requires its original targeted beginning-of-combat trigger")
    return required
