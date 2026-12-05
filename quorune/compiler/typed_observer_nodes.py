"""Compile exact observer-owned trigger shapes before generic rules text."""

from .first_cast_reveal import first_cast_reveal_node
from .florian_top_selection import florian_node
from .level_up_granted_attack import level_up_granted_attack_node
from .token_attack_play import token_attack_play_node
from .attacker_cadet import attacker_damage_node
from .controlled_connive_trigger import controlled_connive_node
from .death_or_exile import death_or_exile_node
from .graveyard_entry_counters import graveyard_entry_counter_node
from .monarch_combat_creatures import monarch_combat_creatures_node
from .bounty_target_and_death import bounty_node
from .fight_block_group_draw import fight_block_node
from .hybrid_combat_payment import hybrid_combat_node


def typed_observer_node(*, card_name, **source):
    return (first_cast_reveal_node(**source)
            or bounty_node(**source)
            or fight_block_node(**source)
            or hybrid_combat_node(**source)
            or level_up_granted_attack_node(card_name=card_name, **source)
            or token_attack_play_node(**source)
            or florian_node(**source)
            or monarch_combat_creatures_node(**source)
            or graveyard_entry_counter_node(card_name=card_name, **source)
            or controlled_connive_node(**source)
            or death_or_exile_node(card_name=card_name, **source)
            or attacker_damage_node(**source))
