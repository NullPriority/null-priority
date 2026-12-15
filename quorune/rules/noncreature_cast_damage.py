"""Damage from the triggering caster's live noncreature spell count."""

from collections.abc import Mapping

from ..native_rules import native
from ..public_history_query_model import PublicHistoryQuerySpec, public_history_query_value
from ..replacement.immutable import FrozenMap


HISTORY = PublicHistoryQuerySpec("spell_cast", excluded_types=("creature",))
CONDITION = {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}}
KIND = "event_caster_noncreature_count"


def effect():
    return {"op": "damage", "source": "$source", "target": "$context.player",
            "amount": {"kind": KIND, "schema_version": 1}}


def uses_count(value):
    return isinstance(value, Mapping) and value.get("kind") == KIND


def valid_effect(value):
    return (FrozenMap(value) == FrozenMap(effect())
            and type(value["amount"]["schema_version"]) is int)


def validate_scope(program):
    if (len(program.effects) != 1 or not valid_effect(program.effects[0])
            or not native.native_closed_turn_result(
                program, ("trigger:", "spell.cast", "battlefield"), ((effect(),), None, CONDITION),
                (), "fixed-typed-effect-spell-cast-trigger-v1",
            )):
        raise ValueError("Noncreature spell damage requires the original caster and one current-turn count")


def bind_count(state, item, value):
    seat = item.context.get("player")
    if (not valid_effect(value) or item.context.get("event") != "spell.cast"
            or type(seat) is not str or seat not in state.players or seat != item.context.get("controller")
            or not isinstance(item.context.get("types"), (list, tuple)) or "creature" in item.context["types"]):
        raise ValueError("Noncreature spell damage lost its original cast occurrence")
    if not state.players[seat].in_game:
        return None
    count = public_history_query_value(state, seat, HISTORY)
    if type(count) is not int or count < 1:
        raise ValueError("The triggering noncreature spell is absent from the current turn")
    return {**value, "amount": count}
