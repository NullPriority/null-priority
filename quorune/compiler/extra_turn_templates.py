from __future__ import annotations

"""Fixed extra turns through the existing current-turn scheduling owner."""

from . import regex_working_set as re

from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .descriptor_template_common import player_target_schema
from .oracle_source_text import without_parenthetical_reminder
from ..public_history_query_model import SPELL_COLOR_HISTORY_FIELD
from ..compensated_turn_control import COMPENSATION_FIELD
from ..turn_priority_model import FIXED_NEXT_TURN_CONTROL_MECHANIC, TURN_CONTROL_LIFETIME_VERSION_FIELD
from ..rules.fixed_rule_action_coverage import FIXED_END_TURN_CAPABILITY, FIXED_END_TURN_MECHANIC

FIXED_EXTRA_TURN_MECHANIC = "fixed-extra-turn-after-current"
FIXED_EXTRA_TURN_CAPABILITY = "turn.extra.fixed_after_current"
END_TURN_VERSION_FIELD = "end_turn_version"
EXTRA_TURN_END_STEP_LOSS_FIELD = "extra_turn_end_step_loss_version"
OPPONENT_CAST_EXTRA_TURN_COLOR_FIELD = "opponent_cast_color"
_COLOR_NAMES = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
_OPPONENT_COLOR_EXTRA_TURN = re.compile(
    rf"Take an extra turn after this one if an opponent cast a (?P<color>{'|'.join(_COLOR_NAMES)}) spell this turn\.",
    re.IGNORECASE,
)

_EXTRA_TURN_END_STEP_LOSS = re.compile(
    r"Take an extra turn after this one\. At the beginning of that turn['’]s end step, you lose the game\.?",
    re.I,
)
_LOCKED_INDESTRUCTIBLE_EXTRA_TURN = re.compile(
    r"Creatures you control gain indestructible\. " + _EXTRA_TURN_END_STEP_LOSS.pattern,
    re.I,
)
_EXTRA_TURN = re.compile(
    rf"(?P<subject>Take|You take|Target player takes|Target opponent takes) "
    rf"(?P<count>an|{FIXED_COUNT_PATTERN}) extra turn(?P<plural>s)? after this one\.?",
    re.IGNORECASE,
)


_NEXT_TURN_CONTROL = re.compile(
    r"You control target player during that player['’]s next turn\.", re.IGNORECASE
)


def fixed_next_turn_control_target(*, compensated=False):
    relation = "opponent" if compensated else "any"
    return player_target_schema(relation)


def fixed_next_turn_control_instruction(*, compensated=False):
    return {"op": "control_next_turn", "player": "$target.0", TURN_CONTROL_LIFETIME_VERSION_FIELD: 1,
            **({COMPENSATION_FIELD: 1, "source": "$source"} if compensated else {})}


def compensated_source_cast_turn_control_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.discover_capability_shapes import original_source_cast_condition

    normalized = " ".join(body.casefold().split()).replace("’", "'")
    if ((binding.event.value, binding.active_zone) != ("spell.cast", "stack")
            or FrozenMap(binding.event_condition or {}) != original_source_cast_condition()
            or body != binding.body or normalized != (
                "you gain control of target opponent during that player's next turn. after that turn, "
                "that player takes an extra turn."
            )):
        return None
    return ("compensated-next-turn-control-v1", (fixed_next_turn_control_instruction(compensated=True),),
            fixed_next_turn_control_target(compensated=True), (FIXED_NEXT_TURN_CONTROL_MECHANIC, "cr-115-targets"))


def fixed_next_turn_control_effect_template(text: str):
    material = " ".join(without_parenthetical_reminder(text).split())
    if not _NEXT_TURN_CONTROL.fullmatch(material):
        return None
    return ("fixed-next-turn-control-v1", (fixed_next_turn_control_instruction(),),
            fixed_next_turn_control_target(), (FIXED_NEXT_TURN_CONTROL_MECHANIC, "cr-115-targets"))


def fixed_end_turn_effect_template(text: str):
    material = " ".join(without_parenthetical_reminder(text).casefold().split())
    if material == "end the combat phase.":
        return ("end-combat-v1",
                ({"op": "end_turn", END_TURN_VERSION_FIELD: 2},),
                None, (FIXED_END_TURN_MECHANIC,))
    if material not in {"end the turn", "end the turn."}:
        return None
    return ("fixed-end-turn-v1", ({"op": "end_turn", END_TURN_VERSION_FIELD: 1},),
            None, (FIXED_END_TURN_MECHANIC,))


def fixed_extra_turn_end_step_loss_effect():
    return {"op": "extra_turn", "player": "$controller", "source": "$source",
            EXTRA_TURN_END_STEP_LOSS_FIELD: 1}


def opponent_color_extra_turn_effect(color: str):
    return {"op": "extra_turn", "player": "$controller", "source": "$source",
            OPPONENT_CAST_EXTRA_TURN_COLOR_FIELD: color, SPELL_COLOR_HISTORY_FIELD: 1}


def fixed_extra_turn_effect_template(text: str):
    from .main_phase_combats import controlled_attacker_combat_template

    normalized = " ".join(text.split())
    if controlled_attackers := controlled_attacker_combat_template(normalized):
        return controlled_attackers
    if match := _OPPONENT_COLOR_EXTRA_TURN.fullmatch(normalized):
        color = _COLOR_NAMES[match["color"].casefold()]
        return ("fixed-opponent-cast-color-extra-turn-v1", (opponent_color_extra_turn_effect(color),),
                None, (FIXED_EXTRA_TURN_MECHANIC,))
    if _LOCKED_INDESTRUCTIBLE_EXTRA_TURN.fullmatch(normalized):
        from ..zone_object_keyword_model import controlled_creature_indestructible_effect

        return ("locked-indestructible-extra-turn-loss-v1",
                (controlled_creature_indestructible_effect(), fixed_extra_turn_end_step_loss_effect()),
                None, (FIXED_EXTRA_TURN_MECHANIC,))
    if _EXTRA_TURN_END_STEP_LOSS.fullmatch(normalized):
        return ("fixed-extra-turn-end-step-loss-v1", (fixed_extra_turn_end_step_loss_effect(),),
                None, (FIXED_EXTRA_TURN_MECHANIC,))
    match = _EXTRA_TURN.fullmatch(normalized)
    if match is None:
        return None
    count = fixed_number(match["count"])
    if not 1 <= count <= 10 or bool(match["plural"]) != (count != 1):
        return None
    targeted = match["subject"].casefold() not in {"take", "you take"}
    relation = "opponent" if "opponent" in match["subject"].casefold() else "any"
    schema = player_target_schema(relation) if targeted else None
    player = "$target.0" if targeted else "$controller"
    effects = tuple({"op": "extra_turn", "player": player, "source": "$source"} for _ in range(count))
    mechanics = (FIXED_EXTRA_TURN_MECHANIC, *(("cr-115-targets",) if targeted else ()))
    return "fixed-extra-turn-after-current-v1", effects, schema, mechanics


TURN_REVERSAL_CAPABILITY = "turn_order.reverse.effect"
TURN_REVERSAL_MECHANIC = "fixed-reverse-turn-order"
TURN_REVERSAL_OPERATION = "reverse_turn_order"


def turn_reversal_instruction():
    return {"op": TURN_REVERSAL_OPERATION, "version": 1}


def turn_reversal_activation(ability, *, type_line, source_line, public_timing):
    from .activated_costs import activated_ability_cost, reversal_price_is_closed

    if (public_timing is not None or not type_line
            or "artifact" not in type_line.casefold().partition("—")[0].split()
            or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.target_schema is not None or ability.activation_conditions
            or without_parenthetical_reminder(source_line) != "{T}, Exile this artifact: Reverse the game's turn order."
            or ability.effect_text != "Reverse the game's turn order."
            or not reversal_price_is_closed(activated_ability_cost(ability))):
        return None
    return ("fixed-reverse-turn-order-v1", (turn_reversal_instruction(),),
            None, (TURN_REVERSAL_MECHANIC,))
