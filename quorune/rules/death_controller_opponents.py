from __future__ import annotations

"""Closed fixed draw-then-gain result for opponents of a dying creature's controller."""

from collections.abc import Mapping

from ..counter_names import normalized_counter_name
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..permanent_event_state_model import PERMANENT_EVENT_STATE_PREFIX, STATE_QUALIFIED_ZONE_CAPABILITY
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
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
_PLAYER_SET = {"kind": DEATH_OPPONENTS_KIND, "schema_version": 1}
_CREATURE = {"field": "types", "op": "contains_any", "value": ["creature"]}


ATTACKING_DEATH_BRANCH_FIELD = "attacking_death_branch"
ATTACKING_DEATH_BRANCH_CAPABILITY = "resolution.event_player.attacking_death_branch"
ATTACKING_DEATH_BRANCH_TEMPLATE = "fixed-attacking-death-draw-otherwise-source-damage-v1"
_STATE_VERSION = PERMANENT_EVENT_STATE_PREFIX + "version"
_WAS_ATTACKING = PERMANENT_EVENT_STATE_PREFIX + "attacking"


def attacking_death_condition():
    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": _STATE_VERSION, "op": "eq", "value": 1},
    ]}


def attacking_death_branch_effect(draw, damage):
    if any(type(amount) is not int or not 1 <= amount <= 5 for amount in (draw, damage)):
        raise ValueError("Attacking death branches require bounded positive fixed draw and damage")
    return {
        "op": "draw", "player": "$controller", "count": draw, "private": True,
        ATTACKING_DEATH_BRANCH_FIELD: {
            "schema_version": 1,
            "otherwise": {"op": "damage_each_opponent", "source": "$source", "amount": damage},
        },
    }


def uses_attacking_death_branch(value):
    return contains_nested_key(value, ATTACKING_DEATH_BRANCH_FIELD)


def _attacking_death_branch_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    try:
        branch = effect[ATTACKING_DEATH_BRANCH_FIELD]
        damage = branch["otherwise"]
        expected = attacking_death_branch_effect(effect["count"], damage["amount"])
        if (type(branch["schema_version"]) is not int or effect["private"] is not True
                or FrozenMap(effect) != FrozenMap(expected)):
            return ()
    except (KeyError, TypeError, ValueError):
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
    subject = context.get("card_object_identity")
    departing_controller = context.get("previous_controller")
    copied_from = context.get("copied_from_stack")
    value = context.get(_WAS_ATTACKING)
    version = context.get(_STATE_VERSION)
    if ((context.get("event"), context.get("from"), context.get("to"))
            != ("creature.dies", "battlefield", "graveyard")
            or not isinstance(context.get("types"), (list, tuple)) or "creature" not in context["types"]
            or type(context.get("card")) is not str or not context["card"] or context["card"] == snapshot.ref
            or type(subject) is not str or not subject.rpartition("@")[0] or subject == snapshot.logical_object_id
            or snapshot.zone != "battlefield" or snapshot.object_id != item.source_object_id
            or not snapshot.logical_object_id or snapshot.logical_object_id.rpartition("@")[0] != snapshot.object_id
            or context.get("source_logical_object_id", snapshot.logical_object_id) != snapshot.logical_object_id
            or type(departing_controller) is not str or not departing_controller
            or (item.kind == "triggered_ability" and departing_controller != item.controller)
            or (item.kind == "triggered_ability_copy" and (type(copied_from) is not str or not copied_from))
            or type(version) is not int or version != 1 or type(value) is not bool):
        raise ValueError("Attacking death branch lost the sealed other-creature battlefield departure")
    return value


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
    """Require one fixed named counter on a creature in the existing death event."""
    raw = thaw_value(freeze_value(condition))
    if not isinstance(raw, Mapping) or set(raw) != {"all"}:
        return False
    terms = raw["all"]
    if not isinstance(terms, list) or len(terms) != 2 or terms[0] != _CREATURE:
        return False
    counter = terms[1]
    if (not isinstance(counter, Mapping) or set(counter) != {"field", "op", "value"}
            or (counter["field"], counter["op"]) != ("counter_names", "contains_any")):
        return False
    names = counter["value"]
    if not isinstance(names, list) or len(names) != 1 or type(names[0]) is not str:
        return False
    name = names[0]
    return bool(name.strip()) and name == normalized_counter_name(name)


def death_opponent_effects(draw, life):
    if any(type(amount) is not int or amount <= 0 for amount in (draw, life)):
        raise ValueError("Death-controller opponents require positive fixed draw and life amounts")
    return (
        {"op": "draw_each_player", "players": dict(_PLAYER_SET), "count": draw, "private": True},
        {"op": "life", "players": dict(_PLAYER_SET), "delta": life},
    )


def uses_death_opponent_results(effects):
    return contains_aftermath_kind(effects, DEATH_OPPONENTS_KIND) or uses_attacking_death_branch(effects)


def death_opponent_node_capabilities(effects, target_schema):
    if uses_attacking_death_branch(effects):
        return _attacking_death_branch_node_capabilities(effects, target_schema)
    if target_schema is not None or len(effects) != 2:
        return ()
    try:
        expected = death_opponent_effects(effects[0].get("count"), effects[1].get("delta"))
    except (AttributeError, ValueError):
        return ()
    raw = tuple(thaw_value(freeze_value(effect)) for effect in effects)
    if raw != expected or any(type(effect["players"]["schema_version"]) is not int for effect in raw):
        return ()
    if raw[0]["private"] is not True:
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
    operation = effect.get("op")
    if operation == "draw_each_player":
        expected = death_opponent_effects(effect.get("count"), 1)[0]
        if effect.get("private") is not True:
            raise ValueError("Death-controller opponents draw in private")
    elif operation == "life":
        expected = death_opponent_effects(1, effect.get("delta"))[1]
    else:
        raise ValueError("Death-controller opponents require an ordered draw and life result")
    if thaw_value(freeze_value(effect)) != expected or type(recipient.get("schema_version")) is not int:
        raise ValueError("Death-controller opponents have a closed result shape")
    context = item.context
    anchor = context.get("previous_controller")
    counters = context.get("counter_names")
    if ((context.get("event"), context.get("from"), context.get("to"))
            != ("creature.dies", "battlefield", "graveyard")
            or type(anchor) is not str or anchor not in host.state.players
            or not isinstance(counters, (list, tuple)) or not counters):
        raise ValueError("Death-controller opponents lost the original battlefield controller or counter facts")
    players = [seat for seat in host.apnap_order() if seat != anchor]
    result = {**effect, "players": players}
    if operation == "life":
        from .public_life_gain_scopes import PUBLIC_LIFE_GAIN_FIELD, SELECTED_PUBLIC_LIFE_GAIN_VERSION

        result[PUBLIC_LIFE_GAIN_FIELD] = SELECTED_PUBLIC_LIFE_GAIN_VERSION
    return result
