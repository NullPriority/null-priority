"""One mandatory affected-hand choice for the original committed caster."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects
from .event_subscriptions import FixedEventSubscriptionSet
from ..echo import ECHO_CONTROL_CONDITION_FIELD
from .spell_cast_events import SpellCastEvent, _uses_cast_condition_field


CAPABILITY = "choice.affected_player.original_caster_fixed_discard"
FIELD = "original_caster_fixed_discard_version"
PLAYERS = "original_caster"
_REQUIRED_MECHANICS = {"fixed-affected-player-discard", "cr-402-hand"}
_FIELDS = {"op", "actor", "players", "zone", "predicate", "count", "then", "hidden", "prompt", FIELD}


def uses_original_caster_discard(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def original_caster_discard_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities

    if target_schema is not None or len(effects) != 1 or not _REQUIRED_MECHANICS <= set(mechanic_ids):
        return ()
    effect = effects[0]
    if (set(effect) != _FIELDS or type(effect.get(FIELD)) is not int or effect[FIELD] != 1
            or effect["players"] != PLAYERS or type(effect["count"]) is not int
            or effect["count"] not in {1, 2, 3}):
        return ()
    leaf = {key: value for key, value in effect.items() if key != FIELD}
    leaf["players"] = ["$controller"]
    required = fixed_affected_player_discard_node_capabilities(
        effects=(leaf,), target_schema=None, mechanic_ids=mechanic_ids, allow_controller=True,
    )
    return (CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.placement.apnap", *required) if required else ()


def original_caster_discard_cast_scope(event, active_zone, condition):
    return (
        (event, active_zone) == ("spell.cast", "battlefield")
        and FixedEventSubscriptionSet.from_condition(condition) is None
        and not _uses_cast_condition_field(condition, ECHO_CONTROL_CONDITION_FIELD)
    )


def original_caster_discard_program_dependencies(program):
    if not any(uses_original_caster_discard(e) for e in nested_effects((program.effects, program.handlers))):
        return ()
    required = original_caster_discard_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or not original_caster_discard_cast_scope(
                program.event, program.active_zone, program.event_condition,
            ) or program.handlers or program.cost_schema is not None
            or "intervening_condition" in program.coverage or program.trigger_limit is not None):
        raise ValueError("Original caster discard requires one closed normalized cast and mandatory hand result")
    return required


def bound_original_caster_discard_player(host, item, effect):
    if (item is None or item.kind != "triggered_ability" or item.targets
            or item.controller not in host.active_seats or item.context.get("event") != "spell.cast"
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Original caster discard requires its untargeted resolving cast occurrence")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not original_caster_discard_program_dependencies(program)
            or CAPABILITY not in program.capability_dependencies):
        raise ValueError("Original caster discard requires its admitted current program")
    if FrozenMap(effect) != FrozenMap({**program.effects[0], "actor": item.controller}):
        raise ValueError("Original caster discard choice differs from its compiled private result")
    context = item.context
    cast = SpellCastEvent.from_context(context.get("event_context"))
    if (cast.schema_version < 3 or cast.controller not in host.state.players
            or cast.controller != context.get("player") or cast.controller != context.get("controller")
            or cast.stack_ref != context.get("stack") or cast.object_id != context.get("object_id")
            or cast.card_ref != context.get("card") or cast.logical_object_id != context.get("logical_object_id")):
        raise ValueError("Original caster discard lost its complete committed caster or spell identity")
    return cast.controller
