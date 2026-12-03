from __future__ import annotations

"""Closed controller-designation grammar for the monarch variant."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping


MONARCH_MECHANIC = "cr-725-the-monarch"


@dataclass(frozen=True, slots=True)
class FixedMonarchTemplate:
    template_id: str = "become-monarch-controller-v1"

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return (
            self.template_id,
            ({"op": "become_monarch", "player": "$controller"},),
            None,
            (MONARCH_MECHANIC,),
        )


def fixed_monarch_effect_template(text: str) -> FixedMonarchTemplate | None:
    """Lower only the mandatory controller-becomes-monarch instruction."""

    if re.fullmatch(
        r"you become the monarch\.?",
        text.strip(),
        re.IGNORECASE,
    ) is None:
        return None
    return FixedMonarchTemplate()


def monarch_counter_distribution_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.cumulative_object_upkeep import CONTROLLER_UPKEEP
    from ..rules.monarch_counter_distribution import (
        MONARCH_COUNTER_DISTRIBUTION_MECHANICS, monarch_counter_distribution_effects,
        monarch_counter_distribution_target_schema,
    )

    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != FrozenMap(CONTROLLER_UPKEEP)):
        return None
    material = " ".join(body.split()).casefold().replace("’", "'")
    if material != ("distribute two +1/+1 counters among up to two target creatures. then if you're the monarch, "
                    "double the number of +1/+1 counters on each creature you control."):
        return None
    return ("monarch-counter-distribution-doubling-v1", monarch_counter_distribution_effects(),
            monarch_counter_distribution_target_schema(), MONARCH_COUNTER_DISTRIBUTION_MECHANICS)


def monarch_knight_entry_damage_result(binding, body, *, card_name):
    from ..replacement.immutable import FrozenMap
    from ..rules.monarch_knight_entry_damage import (
        MONARCH_KNIGHT_ENTRY_DAMAGE_MECHANICS, guard_monarch_knight_damage, knight_damage_instruction,
    )
    from ..rules.monarch_movement_replacements import MONARCH_MOVEMENT_UPKEEP
    from .damage_templates import fixed_damage_effect_template
    from .declared_effect_amounts import declared_effect_amount_template
    from .token_templates import fixed_token_creation_effect_template

    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != MONARCH_MOVEMENT_UPKEEP):
        return None
    token_text = "Create a 3/1 red Knight creature token."
    damage_text = "This enchantment deals X damage to each opponent, where X is the number of creatures you control."
    material = " ".join(body.split()).casefold().replace("’", "'")
    if material != f"{token_text} Then if you're the monarch, {damage_text}".casefold():
        return None

    def fixed_opponent_damage(text):
        fixed = fixed_damage_effect_template(text, card_name=card_name)
        if fixed is None:
            return None, (), None, ()
        template, effects, target_schema, mechanics = fixed.compiled()
        if (len(effects) != 1 or target_schema is not None or effects[0] !=
                {"op": "damage_each_opponent", "source": "$source", "amount": effects[0].get("amount")}):
            return None, (), None, ()
        return template, (knight_damage_instruction(effects[0]["amount"]),), None, mechanics

    token = fixed_token_creation_effect_template(token_text)
    damage = declared_effect_amount_template(damage_text, source_name=card_name, compile_fixed=fixed_opponent_damage)
    if token is None or damage is None:
        return None
    return ("monarch-knight-entry-damage-v1", (*token.compiled()[1], guard_monarch_knight_damage(damage[1][0])),
            None, MONARCH_KNIGHT_ENTRY_DAMAGE_MECHANICS)


def monarch_selected_player_mill_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.monarch_movement_replacements import MONARCH_MOVEMENT_UPKEEP
    from ..rules.monarch_selected_player_mill import (
        monarch_selected_player_mill_effect, monarch_selected_player_mill_schema,
    )

    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != MONARCH_MOVEMENT_UPKEEP):
        return None
    material = " ".join(body.split()).casefold().replace("’", "'")
    if material != ("any number of target players each mill two cards. "
                    "if you're the monarch, each of those players mills ten cards instead."):
        return None
    return ("monarch-selected-player-mill-v1", (monarch_selected_player_mill_effect(),),
            monarch_selected_player_mill_schema(), ("fixed-resolution-public-condition",))


def monarch_movement_replacement_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.monarch_movement_replacements import (
        MONARCH_MOVEMENT_TEMPLATE, MONARCH_MOVEMENT_UPKEEP, monarch_movement_effect, monarch_movement_target_schema,
    )

    if (binding.event.value != "step.begin" or binding.active_zone != "battlefield" or body != binding.body
            or FrozenMap(binding.event_condition or {}) != MONARCH_MOVEMENT_UPKEEP):
        return None
    material = " ".join(body.split()).casefold().replace("’", "'")
    variants = {
        ("you may put a land card from your hand onto the battlefield. if you're the monarch, "
         "instead you may put a creature or land card from your hand onto the battlefield."): "hand_entry",
        ("return target permanent card with mana value 3 or less from your graveyard to your hand. "
         "if you're the monarch, return that permanent card to the battlefield instead."): "graveyard_destination",
    }
    mode = variants.get(material)
    if mode is None:
        return None
    effect = monarch_movement_effect(mode)
    mechanics = ("fixed-resolution-public-condition",
                 *effect["mechanic_ids"], *effect["otherwise_mechanic_ids"])
    return MONARCH_MOVEMENT_TEMPLATE, (effect,), monarch_movement_target_schema(mode), tuple(dict.fromkeys(mechanics))


__all__ = [
    "MONARCH_MECHANIC",
    "FixedMonarchTemplate",
    "fixed_monarch_effect_template",
    "monarch_counter_distribution_result",
    "monarch_knight_entry_damage_result",
    "monarch_movement_replacement_result",
    "monarch_selected_player_mill_result",
]
