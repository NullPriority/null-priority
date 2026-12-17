"""Mill the Aura's original enchanted player from committed graveyard arrivals."""

from collections.abc import Mapping

from ..attachments import current_attached_player_seat
from ..public_history_query_model import PublicHistoryQuerySpec, public_history_query_value
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "zone.mill.enchanted_player_turn_graveyard_arrivals"
FIELD = "enchanted_player_graveyard_mill_version"
CONTEXT = "enchanted_player_graveyard_mill_attachment"
TEMPLATE = "enchanted-player-current-turn-graveyard-arrivals-mill-v1"
_HISTORY = PublicHistoryQuerySpec("card_arrived_graveyard")
_REQUIREMENTS = (CAPABILITY, "zone.mill.fixed", "trigger.placement.apnap", *_HISTORY.capability_dependencies)


def enchantment_end_step_mill_condition():
    return {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}


def enchantment_end_step_mill_effect():
    return {"op": "mill", "player": "$source.enchanted_player", "count": 0, FIELD: 1}


def enchantment_end_step_mill_capabilities(effect, target_schema):
    if (FIELD not in effect or target_schema is not None or type(effect[FIELD]) is not int
            or type(effect.get("count")) is not int or FrozenMap(effect) != FrozenMap(enchantment_end_step_mill_effect())):
        return ()
    return _REQUIREMENTS


def enchantment_end_step_mill_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.target_schema, program.handlers), FIELD)):
        return ()
    if (len(program.effects) != 1 or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(enchantment_end_step_mill_condition())
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or not enchantment_end_step_mill_capabilities(program.effects[0], program.target_schema)):
        raise ValueError("Graveyard-arrival Mill requires its complete non-targeting Aura end-step trigger")
    return _REQUIREMENTS


def capture_enchanted_player_mill_context(state, source, program):
    if CAPABILITY not in program.capability_dependencies:
        return {}
    enchantment_end_step_mill_program_dependencies(program)
    return {CONTEXT: _attachment_receipt(state, source)}


def _attachment_receipt(state, source):
    return {
        "schema_version": 1, "source_id": source.object_id, "source_incarnation": source.logical_object_id,
        "player": current_attached_player_seat(source, state.players, cards=state.cards),
    }


def _decode_receipt(state, context):
    receipt = context.get(CONTEXT)
    if (not isinstance(receipt, Mapping)
            or set(receipt) != {"schema_version", "source_id", "source_incarnation", "player"}
            or type(receipt["schema_version"]) is not int or receipt["schema_version"] != 1
            or any(type(receipt[field]) is not str or not receipt[field] for field in ("source_id", "source_incarnation"))
            or receipt["player"] is not None and (type(receipt["player"]) is not str or receipt["player"] not in state.players)):
        raise ValueError("Graveyard-arrival Mill lost its original attached Aura")
    return receipt


def enchanted_player_mill_departure_context(state, context, departing):
    receipt = _decode_receipt(state, context)
    source = departing.get(receipt["source_id"])
    if source is None or source.logical_object_id != receipt["source_incarnation"] or source.zone != "battlefield":
        return None
    return {**context, CONTEXT: _attachment_receipt(state, source)}


def bind_enchanted_player_graveyard_mill(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not enchantment_end_step_mill_program_dependencies(program) or tuple(program.effects) != (effect,)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.context.get("currently_resolving") is not True
            or (item.context.get("event"), item.context.get("step")) != ("step.begin", "end_step")):
        raise ValueError("Graveyard-arrival Mill requires its originally created end-step trigger")
    state = host.state
    receipt = _decode_receipt(state, item.context)
    if item.source_object_id != receipt["source_id"]:
        raise ValueError("Graveyard-arrival Mill cannot change to another Aura")
    source = state.cards.get(receipt["source_id"])
    if source is not None and source.logical_object_id == receipt["source_incarnation"]:
        player = current_attached_player_seat(source, state.players, cards=state.cards)
    else:
        player = receipt["player"]
    if player is None or not state.players[player].in_game:
        return None
    count = public_history_query_value(state, player, _HISTORY)
    if type(count) is not int or count < 0:
        raise ValueError("Graveyard-arrival Mill requires complete current-turn card movements")
    return {"op": "mill", "player": player, "count": count} if count else None
