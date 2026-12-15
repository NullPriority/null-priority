from __future__ import annotations

"""Close the optional attacker-triggered characteristic setting through the existing layer owner."""

from collections.abc import Mapping

from ..continuous_effects import ContinuousOperation, Layer
from ..replacement.immutable import FrozenMap
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION, PERMANENT_CHARACTERISTIC_MECHANIC
from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY


FIELD = "attack_target_suppression_version"
CAPABILITY = "continuous.resolution.attack_target_suppression_until_next_turn"
TEMPLATE = "attack-target-ability-loss-and-creature-base-next-turn-v1"
MECHANICS = ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC, "cr-115-targets")
SOURCE_ATTACK_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1,
            "types_any": ["artifact", "creature", "planeswalker"], "controller_relation": "opponent"}


def instruction():
    return {"op": CHARACTERISTIC_OPERATION, FIELD: 1, "card": "$target.0"}


def node_dependencies(effects, targets, mechanics):
    if (len(effects) != 1 or not isinstance(targets, Mapping)
            or type(targets.get("up_to")) is not int or FrozenMap(targets) != FrozenMap(target_schema())
            or type(effects[0].get(FIELD)) is not int or FrozenMap(effects[0]) != FrozenMap(instruction())
            or not set(MECHANICS) <= set(mechanics)):
        return ()
    return (CAPABILITY, NEXT_TURN_EFFECT_CAPABILITY, "target.revalidate_resolution",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_characteristics_until_end_of_turn")


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    marked = tuple(effect for effect in nested_effects((*program.effects, *program.handlers)) if FIELD in effect)
    if not marked:
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or tuple(program.effects) != marked or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or not program.ability_id.startswith("trigger:")
            or not isinstance(program.event_condition, Mapping)
            or FrozenMap(program.event_condition) != SOURCE_ATTACK_CONDITION):
        raise ValueError("Optional ability suppression requires its original self-attack trigger and one target")
    return (*required, "trigger.event.normalized_self_attack", "trigger.placement.apnap")


def apply(host, effect, *, actor, reason):
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, create_resolution_continuous_effect_components, resolution_effect_source,
    )
    from ..errors import GameRuleError
    from ..native_rules import native

    reference = effect.get("card")
    public = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
    if (type(effect.get(FIELD)) is not int or public != {**instruction(), "card": reference}
            or reference is not None and (type(reference) is not str or not reference or reference.startswith("$"))):
        raise GameRuleError("Optional ability suppression requires one closed resolved target")
    if reference is None:
        return []
    item = next((row for row in host.state.stack
                 if row.controller == actor and row.context.get("currently_resolving") is True
                 and row.kind in {"triggered_ability", "triggered_ability_copy"}), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Optional ability suppression has no trusted resolving trigger")
    try:
        required = program_dependencies(program)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not required or not set(required) <= set(program.capability_dependencies) or item.targets != [reference]:
        raise GameRuleError("Optional ability suppression lost its announced target or scope")
    target = host._resolve_object(actor, reference, zones={"battlefield"})
    has_base = native.EntryCharacteristicPlans.attack_suppression_recipient(
        sorted(host._effective_type_parts(target)[0]), target.controller, actor, target.phased_out,
    )
    if has_base is None:
        return []
    components = [ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("remove_all_abilities"),))]
    if has_base:
        components.append(ResolutionContinuousComponent(
            Layer.POWER_TOUGHNESS, "7b", (ContinuousOperation("set_power_toughness", (2, 2)),),
        ))
    source = resolution_effect_source(host, effect, fallback_card=target)
    create_resolution_continuous_effect_components(
        host, source=source, targets=(target,), components=tuple(components), expires_on_next_turn_of=actor,
    )
    return [target.ref]
