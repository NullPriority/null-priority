"""The closed second-cast copy and linked original spell suspension."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..event_spell_copy_model import (
    EVENT_SPELL_COPY_CAPABILITY, EVENT_SPELL_COPY_CONTEXT, EVENT_SPELL_COPY_MECHANIC,
    event_spell_copy_effect,
)
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
import _quorune_rules_native as _native_codecs



CAPABILITY = "stack.copy.second_cast_suspend_original"
MECHANIC = "second-cast-copy-and-suspend"
TEMPLATE = "second-cast-copy-and-suspend-v1"
FIELD = "cast_spell_suspend_version"
EXILE_MARKER = "cast_suspended_exile"
TIME_COUNTERS = 4
SELF_SUSPEND_CAPABILITY = "stack.exile.resolving_spell_suspend"
SELF_SUSPEND_MECHANIC = "draw-then-self-suspend"
SELF_SUSPEND_TEMPLATE = "draw-then-self-suspend-v1"
DESTROY_SELF_SUSPEND_TEMPLATE = "destroy-opponent-creature-then-self-suspend-v1"
SELF_SUSPEND_VERSION = 2
SELF_SUSPEND_COUNTERS = 3
_SELF_SUSPEND_MOVEMENT_DEPENDENCIES = (
    "zone.change.destination_replacement",
    "casting.lifecycle.fixed_zone_cast", "counter.placement.quantity_replacement",
)
SELF_SUSPEND_DEPENDENCIES = (
    SELF_SUSPEND_CAPABILITY, "zone.draw.library_to_hand", *_SELF_SUSPEND_MOVEMENT_DEPENDENCIES,
)
REQUIRED = (
    CAPABILITY, EVENT_SPELL_COPY_CAPABILITY, "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.change.destination_replacement",
    "token.creation.defined_transforming", "casting.permission.one_shot_exile_without_mana",
    "casting.lifecycle.fixed_zone_cast", "counter.placement.quantity_replacement",
)


def second_controller_cast_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "caster_spell_number", "op": "eq", "value": 2},
    ]}


def cast_copy_then_suspend_effects():
    return (
        event_spell_copy_effect(retain_targets_only=True),
        {"op": "exile", FIELD: 1, "stack": "$context.stack",
         "copy_source": "$context." + EVENT_SPELL_COPY_CONTEXT},
    )


def draw_then_self_suspend_effects():
    return (
        {"op": "draw", "player": "$controller", "count": 2},
        {"op": "exile", FIELD: SELF_SUSPEND_VERSION, "card": "$card"},
    )


def destroy_then_self_suspend_shape():
    from ..compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_MECHANIC, CLOSED_EFFECT_PROGRAM_MECHANIC
    from ..compiler.destruction_templates import targeted_destruction_effect_template
    from ..compiler.life_templates import fixed_life_effect_template
    from ..target_controller_reference import TARGET_CONTROLLER_INFORMATION_MECHANIC, target_controller_reference

    destroy = targeted_destruction_effect_template("Destroy target creature an opponent controls.")
    _, (loss,), _, life_mechanics = fixed_life_effect_template("You lose 3 life.").compiled()
    effects = (
        *destroy.effects,
        {**loss, "player": target_controller_reference()},
        {"op": "exile", FIELD: SELF_SUSPEND_VERSION, "card": "$card"},
    )
    mechanics = (
        SELF_SUSPEND_MECHANIC, BOUND_EFFECT_PROGRAM_MECHANIC, CLOSED_EFFECT_PROGRAM_MECHANIC,
        *destroy.mechanics, *life_mechanics, TARGET_CONTROLLER_INFORMATION_MECHANIC,
    )
    return effects, destroy.target_schema, mechanics


def _destroy_then_self_suspend_capabilities(effects, target_schema, mechanics):
    from .bound_effect_program_shapes import bound_effect_program_node_capabilities

    if (len(effects) != 3 or not all(isinstance(effect, Mapping) for effect in effects)
            or type(effects[1].get("amount")) is not int
            or type(effects[2].get(FIELD)) is not int):
        return ()
    expected_effects, expected_schema, expected_mechanics = destroy_then_self_suspend_shape()
    if (thaw_value(target_schema) != thaw_value(expected_schema)
            or thaw_value(tuple(effects)) != thaw_value(expected_effects)
            or not set(expected_mechanics) <= set(mechanics)):
        return ()
    prefix = bound_effect_program_node_capabilities(
        effects=effects[:2], target_schema=target_schema, mechanic_ids=mechanics,
    )
    return (SELF_SUSPEND_CAPABILITY, *_SELF_SUSPEND_MOVEMENT_DEPENDENCIES, *prefix) if prefix else ()


PROTECTED_SELF_SUSPEND = "player-attack-restriction-then-self-suspend"
PROTECTED_SELF_SUSPEND_CAPABILITY = "spell.prevent_attacks_until_next_turn_and_exile_with_time_counters"
HAND_MANA_SUSPEND = "opponent-hand-retained-red-self-suspend"


def hand_mana_suspend_shape():
    from ..compiler.life_templates import _player_target_schema

    return (draw_then_self_suspend_effects()[1:], _player_target_schema("opponent"),
            (SELF_SUSPEND_MECHANIC, HAND_MANA_SUSPEND))



def cast_spell_suspend_node_capabilities(*, effects, target_schema, mechanics):
    if PROTECTED_SELF_SUSPEND in mechanics:
        from ..next_turn_attack_restriction_model import UNTIL_PROTECTED_TURN_CAPABILITY

        if (target_schema is not None or HAND_MANA_SUSPEND in mechanics or len(effects) != 1
                or type(effects[0].get(FIELD)) is not int
                or thaw_value(tuple(effects)) != list(draw_then_self_suspend_effects()[1:])):
            return ()
        return (SELF_SUSPEND_CAPABILITY, *_SELF_SUSPEND_MOVEMENT_DEPENDENCIES,
                UNTIL_PROTECTED_TURN_CAPABILITY, PROTECTED_SELF_SUSPEND_CAPABILITY)
    if SELF_SUSPEND_MECHANIC in mechanics or any(
            effect.get(FIELD) == SELF_SUSPEND_VERSION for effect in nested_effects(effects)):
        if HAND_MANA_SUSPEND in mechanics:
            expected, schema, required = hand_mana_suspend_shape()
            if (not set(required) <= set(mechanics) or thaw_value(target_schema) != schema
                    or thaw_value(tuple(effects)) != list(expected)
                    or type(target_schema.get("count")) is not int
                    or type(effects[0].get(FIELD)) is not int):
                return ()
            return (SELF_SUSPEND_CAPABILITY, *_SELF_SUSPEND_MOVEMENT_DEPENDENCIES,
                    "target.public.player_or_damageable_permanent", "target.revalidate_resolution",
                    "mana.production.opponent_hand_self_suspend")
        if target_schema is not None:
            return _destroy_then_self_suspend_capabilities(effects, target_schema, mechanics)
        if (SELF_SUSPEND_MECHANIC not in mechanics or len(effects) != 2
                or type(effects[0].get("count")) is not int or type(effects[1].get(FIELD)) is not int
                or thaw_value(tuple(effects)) != list(draw_then_self_suspend_effects())):
            return ()
        return SELF_SUSPEND_DEPENDENCIES
    if MECHANIC not in mechanics and not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    if (not {MECHANIC, EVENT_SPELL_COPY_MECHANIC} <= set(mechanics) or target_schema is not None
            or len(effects) != 2 or type(effects[1].get(FIELD)) is not int
            or thaw_value(tuple(effects)) != list(cast_copy_then_suspend_effects())):
        return ()
    return REQUIRED


def cast_spell_suspend_runtime_dependencies(program):
    required = cast_spell_suspend_node_capabilities(
        effects=(*program.effects, *program.handlers), target_schema=program.target_schema,
        mechanics=program.coverage,
    )
    if required is None:
        return None
    condition = thaw_value(program.event_condition)
    if required and SELF_SUSPEND_CAPABILITY in required:
        if ((program.event, program.active_zone) != ("resolve", "stack") or not program.ability_id.startswith("spell:")
                or condition is not None or program.cost_schema is not None or program.handlers):
            raise ValueError("Self-suspension requires one original spell resolution")
        return required
    if (not required or program.event != "spell.cast" or program.active_zone != "battlefield"
            or condition != second_controller_cast_condition() or type(condition["all"][1]["value"]) is not int
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Cast-copy suspension requires its exact second-cast triggered result")
    return required


def is_closed_cast_spell_suspend_program(program):
    try:
        required = cast_spell_suspend_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class CastSuspendedExile:
    logical_object_id: str
    grants_suspend: bool
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.logical_object_id) is not str or not self.logical_object_id
                or type(self.grants_suspend) is not bool
                or type(self.schema_version) is not int or self.schema_version != 1):
            raise ValueError("Cast suspension requires one exact exile incarnation")

    def to_dict(self):
        return {"schema_version": self.schema_version, "logical_object_id": self.logical_object_id,
                "grants_suspend": self.grants_suspend}

    @classmethod
    def from_dict(cls, value):
        fields = _native_codecs.decode_cast_suspended_exile(value)
        if fields is None:
            raise ValueError('Cast suspension grant fields are closed')
        return cls(**fields)


def current_cast_suspended_exile(card):
    if card is None or card.zone != "exile" or card.object_kind != "card":
        return None
    try:
        marker = CastSuspendedExile.from_dict(card.annotations.get(EXILE_MARKER))
    except (TypeError, ValueError):
        return None
    return marker if marker.logical_object_id == card.logical_object_id else None
