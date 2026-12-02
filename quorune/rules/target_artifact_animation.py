"""Retaining animation and base settings on one revalidated artifact."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import (
    ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION
from ..selection.target_query import target_identity_matches_snapshot
from .effect_shape_walkers import nested_effects


FIELD = "target_artifact_animation"
CAPABILITY = "continuous.resolution.target_artifact_animation"
MECHANIC = "fixed-target-artifact-animation"
TEMPORARY_TEMPLATE = "temporary-target-artifact-animation-with-vehicle-exception-v1"
INDEFINITE_TEMPLATE = "optional-indefinite-target-artifact-animation-and-counters-v1"
TEMPORARY_STAGES = ("temporary_flying", "temporary_nonvehicle_base")
INDEFINITE_STAGE = "indefinite_zero"
_TARGET = "$target.0"
_TARGET_SCHEMA = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
    "types_any": ["artifact"], "types_none": ["creature"], "controller_relation": "you",
})
_COMBAT = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "beginning_combat"},
]})
_COMMON = (
    CAPABILITY, "target.revalidate_resolution", "target.permanent.characteristic_predicate",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
)


def _instruction(stage, target=_TARGET):
    return {"op": CHARACTERISTIC_OPERATION, "card": target, FIELD: stage}


def _temporary_effects():
    return tuple(_instruction(stage) for stage in TEMPORARY_STAGES)


def _indefinite_effects():
    counter = {"op": "place_counters", "card": _TARGET, "counter": "+1/+1", "amount": 4, "source": "$source"}
    return ({
        "op": "choose_option", "player": "$controller", "target": _TARGET,
        "prompt": "Animate the target artifact?",
        "options": [{"id": "apply", "label": "Animate artifact"}, {"id": "decline", "label": "Leave unchanged"}],
        "then_by_choice": {"apply": [_instruction(INDEFINITE_STAGE), counter], "decline": []},
    },)


def compiled_artifact_animation(*, indefinite=False):
    mechanics = (MECHANIC, "cr-611-continuous-effects", "cr-115-targets")
    if indefinite:
        return INDEFINITE_TEMPLATE, _indefinite_effects(), thaw_value(_TARGET_SCHEMA), (*mechanics, "cr-122-counters")
    return TEMPORARY_TEMPLATE, _temporary_effects(), thaw_value(_TARGET_SCHEMA), (*mechanics, "flying")


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int or FrozenMap(target_schema) != _TARGET_SCHEMA):
        return ()
    shape = tuple(FrozenMap(effect) for effect in effects)
    if shape == tuple(FrozenMap(effect) for effect in _temporary_effects()):
        return (*_COMMON, "combat.block.flying")
    if shape == tuple(FrozenMap(effect) for effect in _indefinite_effects()):
        return (*_COMMON, "counter.producer.fixed_effect", "effect.choice.optional_fixed",
                "trigger.placement.apnap", "trigger.effect.fixed_event")
    return ()


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(FIELD in effect for effect in nested_effects(program.effects))):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    shape = tuple(FrozenMap(effect) for effect in program.effects)
    if shape == tuple(FrozenMap(effect) for effect in _temporary_effects()):
        valid = (program.event, program.active_zone) == ("activate", "battlefield") and program.event_condition is None
    else:
        valid = ((program.event, program.active_zone) == ("step.begin", "battlefield")
                 and FrozenMap(program.event_condition or {}) == _COMBAT and not program.handlers
                 and program.cost_schema is None)
    if not required or not valid:
        raise ValueError("Artifact animation needs the original legal target and complete ordered ability")
    return required


def _original_artifact_result(host, effect, actor):
    try:
        source = ResolutionEffectSource.from_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    target, stage = effect.get("card"), effect.get(FIELD)
    instruction = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
    permitted = () if program is None else TEMPORARY_STAGES if program.event == "activate" else (INDEFINITE_STAGE,)
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or target not in item.targets or stage not in permitted or instruction != _instruction(stage, target)
            or not program_dependencies(program) or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("Artifact animation is limited to its own resolving ability and original target")
    snapshot = item.context.get("target_snapshots", {}).get(target)
    if not isinstance(snapshot, Mapping) or not target_identity_matches_snapshot(host, target, snapshot):
        return source, None
    card = host._resolve_object(actor, target, zones={"battlefield"})
    return source, card


def _animation_components(stage):
    creature = ResolutionContinuousComponent(Layer.TYPE, "4", (
        ContinuousOperation("add_types", ("Artifact", "Creature"), field="card_types"),
    ))
    if stage == TEMPORARY_STAGES[0]:
        flying = ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Flying"),))
        return creature, flying
    base = 0 if stage == INDEFINITE_STAGE else 1
    stats = ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7b", (
        ContinuousOperation("set_power_toughness", (base, base)),
    ))
    return (creature, stats) if stage == INDEFINITE_STAGE else (stats,)


def apply_target_artifact_animation(host, effect, *, actor, reason):
    source, card = _original_artifact_result(host, effect, actor)
    if card is None or card.phased_out:
        return []
    stage = effect[FIELD]
    types, subtypes, _ = host._effective_type_parts(card)
    if stage == TEMPORARY_STAGES[1]:
        if "vehicle" in subtypes:
            return []
    elif card.controller != actor or "artifact" not in types or "creature" in types:
        return []
    duration = (ContinuousEffectDuration.ZONE_OBJECT if stage == INDEFINITE_STAGE
                else ContinuousEffectDuration.UNTIL_END_OF_TURN)
    create_resolution_continuous_effect_components(
        host, source=source, targets=(card,), components=_animation_components(stage), duration=duration,
    )
    host._log(actor, "permanent.characteristics", f"Changed the artifact characteristics of {card.ref}.",
              {"object": card.ref, "reason": reason}, importance=1, changed_objects=[card.object_id])
    return [card.ref]
