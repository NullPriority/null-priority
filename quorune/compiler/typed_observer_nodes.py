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


def specific_observer_node(*, card_name, **source):
    from .sorcerer_class_cast_damage import node as sorcerer_class_cast_damage_node
    from .discarded_creature_zombie_copy import node as discarded_creature_zombie_copy_node
    from .postcombat_damage_life_draw import node as postcombat_damage_life_draw_node
    from .karazikar_attacks import node as karazikar_attack_node
    from .suspect_templates import infinity_end_step_blink_node, infinity_upkeep_reanimation_node
    from .delayed_object_templates import controlled_death_delayed_return_node
    from .linked_landfall_play_nodes import linked_landfall_play_node
    from .graveyard_creature_permission_nodes import nonhand_cast_entry_haste_node
    from .combat_enchantment_copy import combat_enchantment_copy_node
    from .sphinx_attack_mill_cast import sphinx_attack_mill_node
    from .color_cast_land_counter import color_cast_land_counter_node

    for compiler in (
        sorcerer_class_cast_damage_node, discarded_creature_zombie_copy_node,
        postcombat_damage_life_draw_node, karazikar_attack_node,
        nonhand_cast_entry_haste_node, infinity_upkeep_reanimation_node,
    ):
        if (node := compiler(**source)) is not None:
            return node
    return (infinity_end_step_blink_node(card_name=card_name, **source)
            or controlled_death_delayed_return_node(card_name=card_name, **source)
            or linked_landfall_play_node(**source)
            or combat_enchantment_copy_node(card_name=card_name, **source)
            or sphinx_attack_mill_node(**source)
            or typed_observer_node(card_name=card_name, **source)
            or color_cast_land_counter_node(**source))
