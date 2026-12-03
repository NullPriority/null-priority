from __future__ import annotations

"""Capability closure for source-pinned permanent transformation."""

from typing import Any, Iterable, Mapping, Sequence

from ..source_transform_result_model import (
    OPTIONAL_SOURCE_TRANSFORM_VERSION as OPTIONAL_SOURCE_TRANSFORM_VERSION,
    POST_SURVEIL_TRANSFORM_VERSION as POST_SURVEIL_TRANSFORM_VERSION,
    TRIGGERED_SOURCE_TRANSFORM_MECHANIC,
    optional_source_transform_child as optional_source_transform_child,
    post_surveil_transform_effect as post_surveil_transform_effect,
    uses_post_surveil_transform, validate_post_surveil_transform,
)
from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_MECHANIC_ID
from .copied_flip_faces import COUNTER_END_STEP_FLIP_MECHANIC, FLIP_SOURCE_CAPABILITY, FLIP_SOURCE_OPERATION


PERMANENT_TRANSFORM_CAPABILITY_ID = "permanent.transform.face_change"
POST_SURVEIL_TRANSFORM_CAPABILITY = "permanent.transform.post_surveil_graveyard_count"
POST_SURVEIL_TRANSFORM_TEMPLATE = "post-surveil-graveyard-count-optional-transform-v1"


def _upkeep_controller_condition():
    return {"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"}]}


def post_surveil_transform_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    from .surveil_capability_shapes import fixed_surveil_node_capabilities

    if target_schema is not None or cost_schema is not None or len(effects) != 2:
        return ()
    prefix, effect = effects
    if not uses_post_surveil_transform(effect) or effect.get("player") != "$controller":
        return ()
    try:
        validate_post_surveil_transform(effect)
    except (KeyError, TypeError, ValueError):
        return ()
    if not set(effect["mechanic_ids"]) <= set(mechanic_ids):
        return ()
    prefix_caps = fixed_surveil_node_capabilities(effects=(prefix,), target_schema=None, mechanic_ids=mechanic_ids)
    if not prefix_caps:
        return ()
    return (*prefix_caps, POST_SURVEIL_TRANSFORM_CAPABILITY, PERMANENT_TRANSFORM_CAPABILITY_ID,
            "effect.choice.optional_fixed", "resolution.effect.public_condition", "trigger.placement.apnap")


def source_transform_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not {SPELL_HISTORY_TRANSFORM_MECHANIC_ID, "fixed-activated-source-transform",
             TRIGGERED_SOURCE_TRANSFORM_MECHANIC}.intersection(mechanics)
        or target_schema is not None
        or len(effects) != 1
    ):
        return ()
    effect = effects[0]
    if set(effect) != {
        "op",
        "card",
        "expected_transform_count",
    } or effect != {
        "op": "transform",
        "card": "$source.zone_object",
        "expected_transform_count": "$source.transform_count",
    }:
        return ()
    return (PERMANENT_TRANSFORM_CAPABILITY_ID,)


def _optional_counter_flip_effect():
    return {
        "op": "offer_optional_effect", "player": "$controller",
        "effects": [{"op": FLIP_SOURCE_OPERATION, "card": "$source.zone_object"}],
    }


def counter_end_step_flip_template(binding, body):
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec

    condition = binding.public_state_condition
    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or binding.variant not in {"the end step", "each end step"}
            or not isinstance(condition, FixedPublicStateConditionSpec)
            or condition.kind is not FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST
            or body.casefold().rstrip(".") != "you may flip it"):
        return None
    return (
        "optional-counter-end-step-source-flip-v1", (_optional_counter_flip_effect(),), None,
        (COUNTER_END_STEP_FLIP_MECHANIC, "fixed-optional-effect-choice"),
    )


def counter_end_step_flip_node_capabilities(*, effects, target_schema, mechanics):
    from ..replacement.immutable import FrozenMap

    if COUNTER_END_STEP_FLIP_MECHANIC not in mechanics:
        return None
    if (target_schema is not None or len(effects) != 1
            or not isinstance(effects[0], Mapping)
            or FrozenMap(effects[0]) != FrozenMap(_optional_counter_flip_effect())):
        return ()
    return (FLIP_SOURCE_CAPABILITY, "effect.choice.optional_fixed")


def _counter_end_step_flip_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
        FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
    )
    from ..replacement.immutable import FrozenMap

    owned = counter_end_step_flip_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
    )
    try:
        schedule, leaf = program.event_condition["all"]
        spec = FixedPublicStateConditionSpec.from_dict(leaf["condition"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Optional source flip requires its original end-step counter condition") from exc
    if (not owned or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.cost_schema is not None or program.handlers
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                    "intervening_condition"} <= set(program.coverage)
            or spec.kind is not FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST
            or FrozenMap(schedule) != FrozenMap({"all": [{"field": "step", "op": "eq", "value": "end_step"}]})
            or set(leaf) != {"field", "op", "value", "condition"}
            or leaf["field"] != FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD
            or leaf["op"] != "truthy" or leaf["value"] is not True):
        raise ValueError("Optional source flip requires its original end-step counter condition")
    return (*owned, "trigger.condition.fixed_public_state")


def is_closed_counter_end_step_flip_program(program):
    if COUNTER_END_STEP_FLIP_MECHANIC not in program.coverage:
        return False
    try:
        return set(_counter_end_step_flip_runtime_dependencies(program)) <= set(program.capability_dependencies)
    except ValueError:
        return False


def triggered_source_transform_runtime_dependencies(program) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects
    from ..replacement.immutable import FrozenMap

    if (POST_SURVEIL_TRANSFORM_CAPABILITY in program.capability_dependencies
            or any(uses_post_surveil_transform(effect)
                   for effect in nested_effects((program.effects, program.handlers, program.cost_schema, program.target_schema)))):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_COVERAGE

        dependencies = post_surveil_transform_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
            cost_schema=program.cost_schema,
        )
        if (not dependencies or (program.event, program.active_zone) != ("step.begin", "battlefield")
                or not program.ability_id.startswith("trigger:") or program.handlers or program.trigger_limit is not None
                or program.destination is not None or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, SPELL_HISTORY_TRANSFORM_COVERAGE}
                <= set(program.coverage) or FrozenMap(program.event_condition or {}) != FrozenMap(_upkeep_controller_condition())):
            raise ValueError("Post-surveil transformation requires its original controller-upkeep source")
        return dependencies
    if COUNTER_END_STEP_FLIP_MECHANIC in program.coverage or any(
        isinstance(child, Mapping) and child.get("op") == FLIP_SOURCE_OPERATION
        for effect in program.effects if effect.get("op") == "offer_optional_effect"
        for child in effect.get("effects", ())
    ):
        return _counter_end_step_flip_runtime_dependencies(program)
    if TRIGGERED_SOURCE_TRANSFORM_MECHANIC not in program.coverage:
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_COVERAGE
    from .fixed_effect_clause_shapes import fixed_optional_effect_node_capabilities,fixed_optional_mana_payment_node_capabilities

    if program.active_zone != "battlefield" or not {
        "fixed-typed-event-effect-trigger",
        CURRENT_ABILITY_FRAGMENT_COVERAGE,
        SPELL_HISTORY_TRANSFORM_COVERAGE,
    }.issubset(program.coverage):
        raise ValueError("Triggered source transformation requires its source and transform-count snapshots")
    effects = program.effects
    optional = len(effects) == 1 and effects[0].get("op") in {"offer_optional_effect","offer_optional_mana_payment"}
    required = source_transform_node_capabilities(
        effects=effects[0].get("effects", ()) if optional else effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Triggered source transformation requires one closed source instruction")
    if optional:
        resolve=(fixed_optional_mana_payment_node_capabilities if effects[0]['op']=='offer_optional_mana_payment'
            else fixed_optional_effect_node_capabilities)
        wrapper = resolve(
            effects=effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if not wrapper:
            raise ValueError("Optional source transformation requires its closed choice")
        return wrapper
    return required


__all__ = [
    "PERMANENT_TRANSFORM_CAPABILITY_ID",
    "TRIGGERED_SOURCE_TRANSFORM_MECHANIC",
    "triggered_source_transform_runtime_dependencies",
    "source_transform_node_capabilities",
]
