"""Bind the active player's exact second draw or cast to a fixed controller result."""

from enum import Enum

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD, fixed_ordinary_token_name
from ..replacement.immutable import thaw_value
from ..util import stable_json


CAPABILITY = "trigger.event.active_player_second_draw_or_cast"
MECHANIC = "active-player-second-draw-or-cast"
TEMPLATE_PREFIX = "active-player-second-"


class ActiveTurnSecondAction(str, Enum):
    DRAW = "card.second_draw"
    CAST = "spell.cast"

    @property
    def condition(self):
        actor, ordinal = {
            self.DRAW: ("player", "draw_ordinal"),
            self.CAST: ("controller", "caster_spell_number"),
        }[self]
        return {"all": [
            {"field": actor, "op": "eq", "value": "$active_player"},
            {"field": ordinal, "op": "eq", "value": 2},
        ]}

    @property
    def dependencies(self):
        occurrence, result = {
            self.DRAW: ("trigger.event.normalized_card_draw", "zone.draw.library_to_hand"),
            self.CAST: ("trigger.event.normalized_spell_cast", "token.creation.fixed_definition"),
        }[self]
        return CAPABILITY, occurrence, result, "trigger.effect.fixed_event", "trigger.placement.apnap"

    @property
    def effect(self):
        if self is self.DRAW:
            return {"op": "draw", "player": "$controller", "count": 1, "private": True}
        return {
            "op": "create_token", "controller": "$controller",
            "name": fixed_ordinary_token_name("Knight"), "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature — Knight", TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
                "colors": ["W"], "power": "2", "toughness": "2",
            },
        }

    @property
    def template(self):
        return TEMPLATE_PREFIX + self.name.lower() + "-fixed-controller-result-v1"


def active_turn_second_action_runtime_dependencies(program):
    if (MECHANIC not in program.coverage and CAPABILITY not in program.capability_dependencies
            and not str(program.provenance.get("template_id") or "").startswith(TEMPLATE_PREFIX)):
        return ()
    try:
        action = ActiveTurnSecondAction(program.event)
    except ValueError as exc:
        raise ValueError("The fixed second-action result requires its original draw or cast event") from exc
    if (
        program.active_zone != "battlefield" or not program.ability_id.startswith("trigger:")
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or program.trigger_limit is not None or MECHANIC not in program.coverage
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or stable_json(thaw_value(program.event_condition)) != stable_json(action.condition)
        or stable_json(thaw_value(program.effects)) != stable_json([action.effect])
    ):
        raise ValueError("A second-action trigger requires the active player, exact ordinal and original result")
    return action.dependencies
