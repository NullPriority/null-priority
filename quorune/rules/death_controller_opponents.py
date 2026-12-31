from __future__ import annotations

"""Bind closed controller-relative results to original creature departures."""

from collections.abc import Mapping

from ..counter_names import normalized_counter_name
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..permanent_event_state_model import STATE_QUALIFIED_ZONE_CAPABILITY
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from ..native_rules import native
native_attacking_death_condition = native.native_attacking_death_condition
native_attacking_death_damage = native.native_attacking_death_damage
native_death_counter_condition = native.native_death_counter_condition
native_death_opponent_controller = native.native_death_opponent_controller
native_death_opponent_effects = native.native_death_opponent_effects
native_death_opponent_operation = native.native_death_opponent_operation
native_sealed_death_branch = native.native_sealed_death_branch
from .effect_shape_walkers import contains_aftermath_kind, contains_nested_key


DEATH_OPPONENTS_CAPABILITY = "resolution.event_player.death_controller_opponents"
DEATH_OPPONENTS_KIND = "death_controller_opponents"
_RESULT_OWNERS = (DEATH_OPPONENTS_CAPABILITY, "life.change.effect", "zone.draw.library_to_hand")
_EVENT_OWNERS = (
    "trigger.effect.fixed_event",
    "trigger.event.counter_qualified_zone_change",
    "trigger.event.normalized_zone_change",
    "trigger.event.qualified_zone_change",
    "trigger.placement.apnap",
)


ATTACKING_DEATH_BRANCH_FIELD = "attacking_death_branch"
ATTACKING_DEATH_BRANCH_CAPABILITY = "resolution.event_player.attacking_death_branch"
ATTACKING_DEATH_BRANCH_TEMPLATE = "fixed-attacking-death-draw-otherwise-source-damage-v1"
attacking_death_condition = native_attacking_death_condition
death_opponent_effects = native_death_opponent_effects


def uses_attacking_death_branch(value):
    return contains_nested_key(value, ATTACKING_DEATH_BRANCH_FIELD)


def _attacking_death_branch_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    damage = native_attacking_death_damage(thaw_value(freeze_value(effects[0])))
    if damage is None:
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    damage_owners = fixed_damage_node_capabilities(
        effects=(damage,), target_schema=None, mechanic_ids=("cr-120-damage",),
    )
    return (ATTACKING_DEATH_BRANCH_CAPABILITY, "zone.draw.library_to_hand", *damage_owners) if damage_owners else ()


def _attacking_death_program_dependencies(program):
    required = _attacking_death_branch_node_capabilities(program.effects, program.target_schema)
    condition = program.event_condition
    if (not required or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or "one_or_more_event_batch" in program.coverage
            or FrozenMap(condition or {}) != FrozenMap(attacking_death_condition())
            or type(condition["all"][-1]["value"]) is not int):
        raise ValueError("Attacking death branches require the original untargeted other-creature death")
    return tuple(sorted({
        *required, STATE_QUALIFIED_ZONE_CAPABILITY,
        "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
        "trigger.event.qualified_zone_change", "trigger.placement.apnap",
    }))


def _sealed_attacking_death(item):
    from ..damage_source import DamageSourceSnapshot
    from .stack_damage_sources import SOURCE_DAMAGE_CONTEXT

    context = item.context
    snapshot = DamageSourceSnapshot.from_dict(thaw_value(context.get(SOURCE_DAMAGE_CONTEXT)))
    return native_sealed_death_branch(
        dict(context), item.kind, item.controller, item.source_object_id or "",
        snapshot.ref or "", snapshot.zone or "", snapshot.object_id or "", snapshot.logical_object_id or "",
    )


def _bind_attacking_death_branch(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.targets
            or len(program.effects) != 1 or FrozenMap(effect) != FrozenMap(program.effects[0])
            or not set(_attacking_death_program_dependencies(program)) <= set(program.capability_dependencies)):
        raise ValueError("Attacking death branch requires its original registered trigger")
    if _sealed_attacking_death(item):
        return {key: value for key, value in effect.items() if key != ATTACKING_DEATH_BRANCH_FIELD}
    return dict(effect[ATTACKING_DEATH_BRANCH_FIELD]["otherwise"])


def death_opponents_condition_is_closed(condition):
    counter = native_death_counter_condition(thaw_value(freeze_value(condition)))
    return counter is not None and counter == normalized_counter_name(counter)


def uses_death_opponent_results(effects):
    return contains_aftermath_kind(effects, DEATH_OPPONENTS_KIND) or uses_attacking_death_branch(effects)


def death_opponent_node_capabilities(effects, target_schema):
    if uses_attacking_death_branch(effects):
        return _attacking_death_branch_node_capabilities(effects, target_schema)
    if target_schema is not None or len(effects) != 2:
        return ()
    try:
        operations = tuple(native_death_opponent_operation(thaw_value(freeze_value(effect))) for effect in effects)
    except ValueError:
        return ()
    if operations != ("draw_each_player", "life"):
        return ()
    return _RESULT_OWNERS


def death_opponents_program_dependencies(program):
    if (uses_attacking_death_branch((program.effects, program.handlers, program.target_schema, program.cost_schema))
            or ATTACKING_DEATH_BRANCH_CAPABILITY in program.capability_dependencies):
        return _attacking_death_program_dependencies(program)
    applies = uses_death_opponent_results(
        (program.effects, program.handlers, program.target_schema, program.cost_schema),
    )
    if not applies:
        return ()
    required = death_opponent_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not death_opponents_condition_is_closed(program.event_condition)
            or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Death-controller opponents require a complete untargeted, singular counter-qualified death")
    return tuple(sorted((*required, *_EVENT_OWNERS)))


def bind_death_opponent_result(host, item, effect):
    """Use sealed public departure facts, then project to ordinary ordered draw and life owners."""
    if uses_attacking_death_branch(effect):
        return _bind_attacking_death_branch(host, item, effect)
    recipient = effect.get("players")
    if not isinstance(recipient, Mapping) or recipient.get("kind") != DEATH_OPPONENTS_KIND:
        return effect
    operation = native_death_opponent_operation(thaw_value(freeze_value(effect)))
    anchor = native_death_opponent_controller(dict(item.context))
    if anchor not in host.state.players:
        raise ValueError("Death-controller opponents lost the original battlefield controller or counter facts")
    players = [seat for seat in host.apnap_order() if seat != anchor]
    result = {**effect, "players": players}
    if operation == "life":
        from .public_life_gain_scopes import PUBLIC_LIFE_GAIN_FIELD, SELECTED_PUBLIC_LIFE_GAIN_VERSION

        result[PUBLIC_LIFE_GAIN_FIELD] = SELECTED_PUBLIC_LIFE_GAIN_VERSION
    return result
