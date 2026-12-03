"""Intervening-if over one opposing player's committed off-turn spell cast."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap, thaw_value


FIELD = "committed_cast_is_off_turn"
CAPABILITY = "trigger.condition.opponent_off_turn_cast"
MECHANIC = "opponent-off-turn-cast-fixed-token"
TEMPLATE = "opponent-off-turn-cast-fixed-token-v1"
MECHANICS = (MECHANIC, "cr-603-handling-triggered-abilities", "cr-111-tokens")
DEPS = (CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.placement.apnap", "trigger.effect.fixed_event")
_CAST_CLOCK_VERSIONS = frozenset({3, 4, 5, 6, 7, 8})


def off_turn_cast_condition():
    return {"all": [
        {"field": "player", "op": "ne", "value": "$source.controller"},
        {"field": FIELD, "op": "truthy", "value": True},
    ]}


def off_turn_cast_token_dependencies(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if (set(effect) != {"op", "controller", "name", "quantity", "characteristics"}
            or effect["op"] != "create_token" or effect["controller"] != "$controller"
            or type(effect["quantity"]) is not int or effect["quantity"] != 1):
        return ()
    values = effect["characteristics"]
    if (not isinstance(values, Mapping) or set(values) != {
            "type_line", "literal_token_name_version", "colors", "power", "toughness",
        } or type(values["type_line"]) is not str or not values["type_line"].startswith("Token Creature")
            or type(values["literal_token_name_version"]) is not int):
        return ()
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    tokens = fixed_token_creation_node_capabilities(effects=tuple(thaw_value(effects)), target_schema=None,
                                                    mechanic_ids=("cr-111-tokens",))
    return (*DEPS, *tokens) if tokens else ()


def off_turn_cast_program_dependencies(program, subscriptions=None):
    from .spell_cast_events import _uses_cast_condition_field

    condition = program.event_condition
    if CAPABILITY not in program.capability_dependencies and not _uses_cast_condition_field(condition, FIELD):
        return ()
    required = off_turn_cast_token_dependencies(program.effects, program.target_schema)
    if (not required or subscriptions is not None or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(condition or {}) != FrozenMap(off_turn_cast_condition()) or condition["all"][1]["value"] is not True
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.destination is not None or program.requires_arbiter
            or not {MECHANIC, "intervening_condition", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)):
        raise ValueError("Off-turn cast requires the original opposing cast condition and one vanilla token")
    return required


def committed_off_turn_cast_holds(state, context):
    from .spell_cast_events import SpellCastEvent

    if type(context.get("schema_version")) is not int or context["schema_version"] not in _CAST_CLOCK_VERSIONS:
        return False
    try:
        cast = SpellCastEvent.from_context(context)
    except (TypeError, ValueError, KeyError):
        return False
    return (cast.controller in state.players and cast.active_player in state.players
            and cast.active_player == state.active_player and cast.controller != cast.active_player)


def recheck_off_turn_cast(state, program, context):
    if context.get("event") != "spell.cast" or not off_turn_cast_program_dependencies(program):
        return False
    version = context.get("schema_version")
    caster = context.get("controller")
    captured = context.get("active_player")
    active = state.active_player
    return (type(version) is int and version in _CAST_CLOCK_VERSIONS and type(caster) is str
            and caster == context.get("player") and type(captured) is str and type(active) is str
            and all(seat in state.players for seat in (caster, captured, active))
            and context.get("to") == "stack"
            and all(type(context.get(key)) is str and context[key] for key in ("object_id", "logical_object_id", "card", "stack"))
            and caster != captured and caster != active)
