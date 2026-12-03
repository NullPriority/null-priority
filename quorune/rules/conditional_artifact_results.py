"""Ordered counter and current-type results on the same announced target."""
from collections.abc import Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query
from ..replacement.immutable import FrozenMap, immutable_fingerprint


BRANCH_VERSION = 40
BRANCH_OPERATION = "apply_if_public_condition"
BRANCH_CAPABILITY = "resolution.effect.public_condition"
ANIMATION_CAPABILITY = "continuous.resolution.indefinite_target_artifact_animation"
CONDITION_MECHANIC = "fixed-resolution-public-condition"
TARGET_MECHANICS = ("cr-115-targets", "cr-122-counters", CONDITION_MECHANIC)
UNTAP_MECHANICS = (*TARGET_MECHANICS, "tap-and-untap")
COMBAT_MECHANICS = (*TARGET_MECHANICS, "cr-611-continuous-effects")
UNTAP_CAPABILITIES = ("target.revalidate_resolution", "permanent.untap.effect",
                      "counter.producer.fixed_effect", BRANCH_CAPABILITY)
COMBAT_CAPABILITIES = ("trigger.placement.apnap", "target.revalidate_resolution",
                       "counter.producer.fixed_effect", BRANCH_CAPABILITY, ANIMATION_CAPABILITY)
_UNTAP = "untap_then_counter"
_SUBTYPE_UNTAP = "untap_then_subtype_counter"
_UNTAP_VARIANTS = frozenset({_UNTAP, _SUBTYPE_UNTAP})
_ENTRY_ENVELOPE = ("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change")
_ANIMATE = "counter_then_animate"
_UNTAP_BODY = "untap target artifact or creature. if it's an artifact creature, put a +1/+1 counter on it."
_COMBAT_BODY = ("put three +1/+1 counters on target artifact you control. "
                "if it's not a creature, it becomes a 0/0 robot artifact creature.")
_COMBAT_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "beginning_combat"},
]})
_PREDICATES = {
    _UNTAP: ObjectQuerySpec(zones=("battlefield",), types_all=("artifact", "creature")),
    _ANIMATE: ObjectQuerySpec(zones=("battlefield",), excluded_types=("creature",)),
}


def _target_schema(variant):
    schema = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
    if variant == _UNTAP:
        return {**schema, "types_any": ["artifact", "creature"]}
    if variant == _SUBTYPE_UNTAP:
        return {**schema, "types_any": ["creature"], "controller_relation": "you", "source_exclusion": True}
    return {**schema, "types_any": ["artifact"], "controller_relation": "you"}


def _counter(card, amount, source="$source"):
    return {"op": "place_counters", "card": card, "counter": "+1/+1", "amount": amount, "source": source}


def _branch_predicate(variant, subtype):
    if variant == _SUBTYPE_UNTAP:
        canonical = canonical_creature_subtype(subtype)
        if canonical is None or canonical != subtype:
            raise ValueError("The target result requires one canonical creature subtype")
        return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_any=(subtype,))
    return _PREDICATES[variant]


def _guarded_instruction(variant, card, player, *, source="$source", subtype=None):
    from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION, INDEFINITE_TARGET_ARTIFACT_ANIMATION_VERSION

    child = _counter(card, 1, source) if variant in _UNTAP_VARIANTS else {
        "op": CHARACTERISTIC_OPERATION, "schema_version": INDEFINITE_TARGET_ARTIFACT_ANIMATION_VERSION,
        "card": card, "characteristics": {},
    }
    condition = {"kind": variant, "predicate": _branch_predicate(variant, subtype).to_dict()}
    if variant == _SUBTYPE_UNTAP:
        condition["subtype"] = subtype
    return {"op": BRANCH_OPERATION, "schema_version": BRANCH_VERSION, "player": player,
            "condition": condition, "condition_target": card, "effects": [child]}


def _effects(variant, *, subtype=None):
    card = "$target.0"
    prefix = {"op": "untap", "card": card} if variant in _UNTAP_VARIANTS else _counter(card, 3)
    return prefix, _guarded_instruction(variant, card, "$controller", subtype=subtype)


def entry_untap_subtype_result(subtype):
    return _effects(_SUBTYPE_UNTAP, subtype=subtype), _target_schema(_SUBTYPE_UNTAP)


def _normalize(text):
    return " ".join(text.casefold().replace("’", "'").split())


def untap_artifact_creature_result(text):
    if _normalize(text) == _UNTAP_BODY:
        return _effects(_UNTAP), _target_schema(_UNTAP)


def combat_artifact_animation_result(text):
    if _normalize(text) == _COMBAT_BODY:
        return _effects(_ANIMATE), _target_schema(_ANIMATE)


def uses_artifact_target_branch(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == BRANCH_OPERATION
            and effect.get("schema_version") == BRANCH_VERSION)


def artifact_resolution_target_is_unavailable(host, item, effect):
    if not uses_artifact_target_branch(effect):
        return False
    from ..selection.target_query import target_identity_matches_snapshot

    target = host._semantic_value(effect["condition_target"], item)
    snapshot = item.context.get("target_snapshots", {}).get(target, {})
    return (not isinstance(target, str) or snapshot.get("object_id") is None
            or snapshot.get("zone_change_counter") is None
            or not target_identity_matches_snapshot(host, target, snapshot))


def ordered_untap_artifact_capabilities(effects, target_schema):
    if (immutable_fingerprint(target_schema) == immutable_fingerprint(_target_schema(_UNTAP))
            and immutable_fingerprint(effects) == immutable_fingerprint(_effects(_UNTAP))):
        return UNTAP_CAPABILITIES
    return ()


def uses_subtype_counter_branch(effect):
    if not uses_artifact_target_branch(effect):
        return False
    condition = effect.get("condition")
    return isinstance(condition, Mapping) and condition.get("kind") == _SUBTYPE_UNTAP


def subtype_counter_entry_capabilities(effects, target_schema, mechanics, cost_schema):
    if (
        cost_schema is not None or len(effects) != 2 or not uses_subtype_counter_branch(effects[1])
        or not set((*UNTAP_MECHANICS, *_ENTRY_ENVELOPE)).issubset(mechanics)
    ):
        return ()
    subtype = effects[1]["condition"].get("subtype")
    canonical = canonical_creature_subtype(subtype)
    if canonical is None or canonical != subtype:
        return ()
    expected, schema = entry_untap_subtype_result(subtype)
    if (immutable_fingerprint(target_schema) != immutable_fingerprint(schema)
            or immutable_fingerprint(effects) != immutable_fingerprint(expected)):
        return ()
    from .special_node_shapes import special_trigger_envelope_capabilities

    return special_trigger_envelope_capabilities(UNTAP_CAPABILITIES, mechanics)


def conditional_target_branch_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if any(uses_subtype_counter_branch(effect) for effect in nested_effects(program.effects)):
        required = subtype_counter_entry_capabilities(
            program.effects, program.target_schema, program.coverage, program.cost_schema,
        )
        if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                or program.handlers or program.event_condition is not None or not required):
            raise ValueError("The subtype counter result requires its original targeted self-entry ability")
        return required
    return combat_artifact_animation_dependencies(program)


def combat_artifact_animation_dependencies(program):
    marked = tuple(effect for effect in program.effects if uses_artifact_target_branch(effect))
    if not marked and (program.active_zone != "command" or ANIMATION_CAPABILITY not in program.capability_dependencies):
        return ()
    if len(marked) == 1 and marked[0].get("condition", {}).get("kind") == _UNTAP:
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "command")
            or program.handlers or program.cost_schema is not None
            or FrozenMap(program.event_condition or {}) != _COMBAT_CONDITION
            or FrozenMap(program.target_schema or {}) != FrozenMap(_target_schema(_ANIMATE))
            or immutable_fingerprint(program.effects) != immutable_fingerprint(_effects(_ANIMATE))):
        raise ValueError("Artifact animation requires its original targeted combat emblem ability")
    return COMBAT_CAPABILITIES


def resolve_artifact_target_branch(effect, *, actor, stack_controller, query):
    if not uses_artifact_target_branch(effect) or type(effect["schema_version"]) is not int or actor != stack_controller:
        raise ValueError("The artifact result requires its resolving controller")
    condition = effect.get("condition")
    variant = condition.get("kind") if isinstance(condition, Mapping) else None
    target = effect.get("condition_target")
    children = effect.get("effects")
    if (variant not in (*_PREDICATES, _SUBTYPE_UNTAP) or target is not None and
            (type(target) is not str or not target or target.startswith("$"))
            or not isinstance(children, (list, tuple)) or len(children) != 1 or not isinstance(children[0], Mapping)):
        raise ValueError("The artifact result requires its original target and one exact instruction")
    subtype = condition.get("subtype")
    source = children[0].get("source") if variant in _UNTAP_VARIANTS else None
    if (source is not None and (type(source) is not str or not source or source.startswith("$"))
            or immutable_fingerprint(effect) != immutable_fingerprint(
                _guarded_instruction(variant, target, actor, source=source, subtype=subtype))):
        raise ValueError("The artifact result lost its fixed type test or effect")
    row = query.object(target, zones=("battlefield",)) if target is not None else None
    if row is None or row.phased_out or not object_matches_query(row, _branch_predicate(variant, subtype)):
        return ()
    return (FrozenMap(children[0]),)
