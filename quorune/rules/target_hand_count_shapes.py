from __future__ import annotations

"""One selected public player is the owner of the queried hand cardinality."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import (
    ScalarAmountOrigin, ScalarEffectAmountSpec, scalar_amount_specs, direct_player_amount_target_is_closed,
    TARGET_HAND_EXCESS_VERSION,
    TARGET_HAND_COUNT_CAPABILITY,TARGET_HAND_COUNT_MECHANIC,SCALAR_AMOUNT_MECHANIC,SCALAR_AMOUNT_CAPABILITY,
)
from .rdup_5_common import controller_upkeep_condition


UPKEEP_TARGET_HAND_LIFE_VARIANT = "upkeep_target_opposing_hand_life"
UPKEEP_TARGET_HAND_LIFE_TEMPLATE = "fixed-counter-upkeep-target-hand-life-v1"
HAND_EXCESS_DRAW_TEMPLATE = "draw-opposing-hand-excess-v1"


def hand_excess_draw_effect():
    count = ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_HAND_EXCESS, schema_version=TARGET_HAND_EXCESS_VERSION)
    return {"op": "draw", "player": "$controller", "count": count.to_dict(), "private": True}


def _hand_draw_origin(effects, schema):
    if len(effects) != 1 or not direct_player_amount_target_is_closed(schema):
        return None
    effect = effects[0]
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", "count", "private"}
            or effect["op"] != "draw" or effect["player"] != "$controller" or effect["private"] is not True
            or not isinstance(effect["count"], Mapping)
            or effect["count"].get("origin") not in (
                ScalarAmountOrigin.TARGET_HAND_COUNT, ScalarAmountOrigin.TARGET_HAND_EXCESS)):
        return None
    # Mapping equality alone treats True as 1 and integral floats as integers.
    try:
        count = ScalarEffectAmountSpec.from_dict(effect["count"])
    except (TypeError, ValueError):
        return None
    if count.origin is ScalarAmountOrigin.TARGET_HAND_EXCESS and schema.get("player_relation") == "opponent":
        return count.origin
    if count == ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_HAND_COUNT, schema_version=4):
        return count.origin
    return None


def upkeep_target_hand_life_condition():
    return controller_upkeep_condition()


def upkeep_target_hand_life_schema():
    return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}


def upkeep_target_hand_life_effect():
    return {"op": "life", "player": "$controller",
            "delta": ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_HAND_COUNT, schema_version=4).to_dict()}


def target_hand_count_dependencies(effects, target_schema, mechanics, *, program=None):
    specs=scalar_amount_specs(effects)
    amounts = tuple(spec for spec in specs if spec.origin in (
        ScalarAmountOrigin.TARGET_HAND_COUNT, ScalarAmountOrigin.TARGET_HAND_EXCESS,
    ))
    excess = any(spec.origin is ScalarAmountOrigin.TARGET_HAND_EXCESS for spec in amounts)
    if program is not None and (excess or HAND_EXCESS_DRAW_TEMPLATE in str(
            program.provenance.get("template_id") or "").split("+")):
        if (not excess or (program.event, program.active_zone) != ("resolve", "stack")
                or program.cost_schema is not None or program.handlers or program.event_condition):
            raise ValueError("Opposing hand excess requires a resolving spell")
    if not amounts:
        if TARGET_HAND_COUNT_MECHANIC in mechanics:
            raise ValueError('Target hand count marker has no represented amount')
        return ()
    if (not {TARGET_HAND_COUNT_MECHANIC,SCALAR_AMOUNT_MECHANIC}<=set(mechanics)
            or not direct_player_amount_target_is_closed(target_schema)
            or len(amounts)!=len(specs)):
        raise ValueError('Target hand count requires one direct player target and its complete amount owner')
    dependencies = (TARGET_HAND_COUNT_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "target.revalidate_resolution")
    if excess:
        if _hand_draw_origin(effects, target_schema) is not ScalarAmountOrigin.TARGET_HAND_EXCESS:
            raise ValueError("Hand excess requires one opponent and a private controller draw")
        return (*dependencies, "zone.draw.library_to_hand")
    return dependencies


def target_hand_count_draw_node_capabilities(*, effects, target_schema, cost_schema=None):
    if cost_schema is not None or _hand_draw_origin(effects, target_schema) is None:
        return ()
    return (TARGET_HAND_COUNT_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "target.revalidate_resolution", "zone.draw.library_to_hand")


def target_hand_count_runtime_dependencies(program):
    schema = program.target_schema
    if (
        not program.effects and TARGET_HAND_COUNT_MECHANIC in program.coverage
        and isinstance(schema, Mapping) and isinstance(schema.get("modes"), Mapping)
    ):
        from .modal_node_capabilities import modal_schema_runtime_dependencies

        required = modal_schema_runtime_dependencies(schema)
        if TARGET_HAND_COUNT_CAPABILITY not in required:
            raise ValueError("Modal hand count requires a closed branch amount and its direct target")
        return (TARGET_HAND_COUNT_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "target.revalidate_resolution")
    template = UPKEEP_TARGET_HAND_LIFE_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1)
    expected = FrozenMap(upkeep_target_hand_life_effect())
    effect = FrozenMap(program.effects[0]) if len(program.effects) == 1 else None
    marked = template in str(program.provenance.get("template_id") or "").split("+")
    if marked or program.event == "step.begin" and effect == expected:
        if (
            (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.cost_schema is not None or program.handlers
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.event_condition is None
            or FrozenMap(program.event_condition) != FrozenMap(upkeep_target_hand_life_condition())
            or not direct_player_amount_target_is_closed(program.target_schema)
            or FrozenMap(program.target_schema) != FrozenMap(upkeep_target_hand_life_schema())
            or effect != expected
        ):
            raise ValueError("Upkeep hand-count life requires the original opposing target and controller")
        return (*target_hand_count_dependencies(program.effects, program.target_schema, program.coverage),
                "life.change.effect", "trigger.effect.fixed_event", "trigger.placement.apnap")
    return target_hand_count_dependencies(program.effects, schema, program.coverage, program=program)
