"""Admit closed turn, stack, and owner-choice descriptors through their owners."""


def turn_result_runtime_resolvers():
    from ..rules.paired_damage_loss import runtime_dependencies as paired_damage_loss
    from ..rules.combat_damage_zones import runtime_dependencies as combat_damage_zones
    from ..rules.cast_random_damage import runtime_dependencies as cast_random_damage
    from ..rules.announced_damage_draw import runtime_dependencies as announced_damage_draw
    from ..rules.bounded_stack_copy import runtime_dependencies as bounded_stack_copy
    from ..rules.cast_x_reveal_creatures import runtime_dependencies as cast_x_creature_reveal
    from ..rules.class_level_restricted_mana import runtime_dependencies as class_level_mana
    from ..rules.contract_aura_token import runtime_dependencies as contract_aura
    from ..rules.damage_discard_sacrifice import runtime_dependencies as damage_discard_sacrifice
    from ..rules.discarded_creature_zombie_copy import runtime_dependencies as discarded_creature_copy
    from ..rules.karazikar_attacks import runtime_dependencies as paired_direct_attacks
    from ..rules.loot_spell_discard_life import runtime_dependencies as loot_spell_discard_life
    from ..rules.mixed_owner_library_choice import runtime_dependencies as mixed_owner_library
    from ..rules.mixed_target_ordered_results import runtime_dependencies as mixed_target_ordered_results
    from ..rules.player_graveyard_selected_shuffle import runtime_dependencies as player_graveyard_selected_shuffle
    from ..rules.postcombat_damage_life_draw import runtime_dependencies as postcombat_damage_life_draw
    from ..rules.sorcerer_class_cast_damage import runtime_dependencies as cast_spell_turn_count_damage

    from ..rules.rdup_6_common import attack_declaration_dependencies
    from ..rules.p2_sa_04 import entry_control_grant_dependencies
    return (
        (attack_declaration_dependencies, "attack_declaration"),
        (entry_control_grant_dependencies, "entry_control_grant"),
        (class_level_mana, "class_level_mana"),
        (bounded_stack_copy, "bounded_stack_copy"),
        (announced_damage_draw, "announced_damage_draw"),
        (cast_spell_turn_count_damage, "cast_spell_turn_count_damage"),
        (discarded_creature_copy, "discarded_creature_copy"),
        (mixed_owner_library, "mixed_owner_library"),
        (postcombat_damage_life_draw, "postcombat_damage_life_draw"),
        (paired_damage_loss, "paired_damage_loss"),
        (combat_damage_zones, "combat_damage_zones"),
        (cast_random_damage, "cast_random_damage"),
        (paired_direct_attacks, "paired_direct_attacks"),
        (damage_discard_sacrifice, "damage_discard_sacrifice"),
        (player_graveyard_selected_shuffle, "player_graveyard_selected_shuffle"),
        (contract_aura, "contract_aura"),
        (mixed_target_ordered_results, "mixed_target_ordered_results"),
        (cast_x_creature_reveal, "cast_x_creature_reveal"),
        (loot_spell_discard_life, "loot_spell_discard_life"),
    )
