"""Mill an Aura's current or last known attached player from public arrivals."""

from collections.abc import Mapping

from ..attachments import current_attached_player_seat
from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY, PublicHistoryQuerySpec, public_history_query_value
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
from .trigger_source_information import trigger_attachment_context


CAPABILITY = "zone.mill.enchanted_player_turn_graveyard_arrivals"
TEMPLATE = "enchanted-player-turn-graveyard-arrivals-mill-v1"
FIELD = "enchanted_player_arrivals_mill"
CONTEXT = "enchanted_player_arrivals_binding"
_QUERY = PublicHistoryQuerySpec("card_arrived_graveyard")
MECHANICS = ("fixed-mill", "cr-603-handling-triggered-abilities")


def end_step_condition():
    return {"field": "step", "op": "eq", "value": "end_step"}


def effect():
    return {"op": "mill", "player": "$context.enchanted_player_arrivals_binding", "count": 1,
            FIELD: {"schema_version": 1, "query": _QUERY.to_dict()}}


def payload_dependencies(value):
    if not isinstance(value, Mapping) or FIELD not in value:
        return ()
    try:
        valid = (thaw_value(value) == effect()
                 and type(value["count"]) is int and type(value[FIELD]["schema_version"]) is int
                 and PublicHistoryQuerySpec.from_dict(value[FIELD]["query"]) == _QUERY)
    except (KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("Enchanted-player mill requires its exact current-turn graveyard arrival query")
    return (CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY, "zone.mill.fixed", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "attachment.aura.typed_restriction")


def attached_mill_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in entry for entry in nested_effects((program.effects, program.handlers)))):
        return ()
    required = payload_dependencies(program.effects[0]) if len(program.effects) == 1 else ()
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != end_step_condition() or program.handlers
            or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Enchanted-player mill requires its exact ordinary untargeted end-step trigger")
    return required


def alive_attached_player_binding(host, source):
    player = current_attached_player_seat(source, host.state.players)
    return {"schema_version": 1, "object_id": source.object_id, "logical_object_id": source.logical_object_id,
            "player": player}


def trigger_attachment_player_context(host, source, program, event):
    context = trigger_attachment_context(host.state.cards, source, program)
    if event != "step.begin" or CAPABILITY not in program.capability_dependencies:
        return context
    return {**context, CONTEXT: alive_attached_player_binding(host, source)}


def checked_binding(raw):
    if (not isinstance(raw, Mapping) or set(raw) != {"schema_version", "object_id", "logical_object_id", "player"}
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 1
            or any(type(raw[key]) is not str or not raw[key] for key in ("object_id", "logical_object_id"))
            or (raw["player"] is not None and (type(raw["player"]) is not str or not raw["player"]))):
        raise ValueError("Enchanted-player mill requires an exact public attachment binding")
    return raw


def attached_mill_source_departure_context(host, context, departing):
    old = checked_binding(context[CONTEXT])
    source = departing.get(old["object_id"])
    if source is None or source.zone != "battlefield" or source.logical_object_id != old["logical_object_id"]:
        return None
    return {**context, CONTEXT: alive_attached_player_binding(host, source)}


def bind_attached_player_mill(host, item, raw_effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(attached_mill_program_dependencies(program)) <= set(program.capability_dependencies)
            or raw_effect != program.effects[0] or item.kind != "triggered_ability"
            or item.context.get("event") != "step.begin" or item.context.get("step") != "end_step"):
        raise ValueError("Enchanted-player mill lost its trusted original end-step trigger")
    bound = checked_binding(item.context.get(CONTEXT))
    if bound["object_id"] != item.source_object_id:
        raise ValueError("Enchanted-player mill source identity changed")
    source = host.state.cards.get(bound["object_id"])
    if (source is not None and source.zone == "battlefield" and not source.phased_out
            and source.logical_object_id == bound["logical_object_id"]):
        player = current_attached_player_seat(source, host.state.players)
    else:
        player = bound["player"]
    if player not in host.active_seats:
        return None
    arrivals = public_history_query_value(host.state, player, _QUERY)
    if type(arrivals) is not int or arrivals < 0:
        raise ValueError("Enchanted-player mill requires the owner's typed graveyard arrival history")
    return {"op": "mill", "player": player, "count": arrivals} if arrivals else None
