from __future__ import annotations

from dataclasses import dataclass

from .concealed_linked_cast_model import EXILE as CONCEALED_EXILE
from .rules.controller_private_top_exile_model import CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, EACH_PRIVATE_TOP_OPERATION
from .opponent_library_exile_model import EACH_OPPONENT_TOP_EXILE_OPERATION, OPPONENT_LIBRARY_EXILE_PLAY_OPERATION

REANIMATE_OPERATION = "".join(("re", "animate"))


@dataclass(frozen=True, slots=True)
class EffectFamilyContract:
    family_id: str
    semantic_family: str
    rule_references: tuple[str, ...]
    operations: frozenset[str]


EFFECT_FAMILY_CONTRACTS = (
    EffectFamilyContract(
        family_id='compiled-emblem-creation.v1', semantic_family='effect.emblem-creation',
        rule_references=('114.1', '114.2', '114.3', '114.4', '114.5'),
        operations=frozenset({'create_compiled_emblem'}),
    ),
    EffectFamilyContract(
        family_id="state-and-permissions.v1",
        semantic_family="effect.state-permissions",
        rule_references=("609.1", "716.2a"),
        operations=frozenset(
            {
                "add_counter_selected",
                "delayed_mana",
                "delayed_pact_payment",
                CONCEALED_EXILE,
                CONTROLLER_PRIVATE_TOP_EXILE_OPERATION,
                EACH_PRIVATE_TOP_OPERATION,
                EACH_OPPONENT_TOP_EXILE_OPERATION,
                "goad",
                "gain_class_level",
                "increase_speed",
                "set_day_night",
                "mana",
                OPPONENT_LIBRARY_EXILE_PLAY_OPERATION,
                "grant_next_spell_payment",
                "grant_cast_cascade",
                "next_spell_improvise",
                "next_spell_uncounterable",
                "protect_stack_spell_from_counter",
                "grant_next_spell_cost_reduction",
                "grant_target_graveyard_escape",
                "grant_target_graveyard_flashback",
                "grant_graveyard_spell_set_flashback",
                "grant_owned_graveyard_turn_play",
                "grant_uncounterable_hexproof_from_colors_until_end",
                "grant_turn_spell_source_color_protection",
                "grant_turn_creature_target_prohibition",
                "all_player_turn_rule",
                "veil_of_summer",
            }
        ),
    ),
    EffectFamilyContract(
        family_id="zones-and-attachments.v1",
        semantic_family="effect.zone-attachment",
        rule_references=("111.2", "400.7", "701.3"),
        operations=frozenset(
            {
                "attach",
                "unattach",
                "create_attached_token",
                "bestow_prepare",
                "bounce",
                "destroy",
                "destroy_selected",
                "discard",
                "exchange_artifact_zones",
                "exile",
                "exile_all",
                "exile_graveyard",
                "exile_opponent_graveyards",
                "exile_opponents_graveyards_for_turn_cast",
                "exile_for_linked_loyalty_emblem",
                "return_opponents_graveyard_exile_pool",
                "return_uncast_random_hand_exile",
                "exile_top_library_card",
                "linked_exile_return",
                "return_linked_exiled_objects",
                "apply_voyage_choice",
                "exile_vehicle_damage_land_play",
                "recover_source_result",
                "mill",
                "modify_all_matching_permanents_until_end_of_turn",
                "move",
                "move_if_in_zone",
                "prepare_graveyard_creature_aura",
                "pump_controlled_creatures",
                REANIMATE_OPERATION,
                "reanimate_attached_creature_aura",
                "reveal_top_permanent",
                "sacrifice",
                "shuffle_graveyard_bottom_random",
                "shuffle_into_library",
            }
        ),
    ),
    EffectFamilyContract(
        family_id="damage-life-and-turns.v1",
        semantic_family="effect.damage-turn",
        rule_references=("120.3", "500.7"),
        operations=frozenset(
            {
                "control_next_turn",
                "bounce_power_counters",
                "exile_donate_source",
                "free_hand_spell_attack",
                "grant_equipped_and_controlled_subtype_keyword_eot",
                "attack_copy_attacking_modified_creatures",
                "attack_look_top_power_permanent",
                "active_opponent_graveyard_entry",
                "each_player_reveal_mv_loss",
                "opponent_gy_library_reanimate",
                "life_gained_pay_token",
                "sac_power_loss_or_penalty",
                "exile_mv_x_gy_creature_create_token_with_x_counters",
                "optional_pay_x_search",
                "dynamic_punisher_sacrifice",
                "turn_died_gy_batch_return",
                "place_counter_grant_death_reward",
                "counter_bound_death_reward_resolve",
                "protection_from_player_until_next_turn",
                "return_cycling_permanent_cards_from_graveyard",
                "land_search_recipient",
                "colored_hand_reveal_shrink",
                "subtype_sacrifice_reflexive",
                "subtype_sacrifice_reflexive_opponents",
                "cast_gy_free_spell_exile",
                "copy_single_target_all_others",
                "resolve_dual_opponent_step",
                "enchanted_death_lesser_mv_hand_put",
                "enchanted_death_lesser_mv_reattach_aura",
                "unplayed_opponent_land_entry",
                "move_planeswalker_entry_loyalty_counter",
                "reveal_top_split_hand_graveyard",
                "graveyard_upkeep_die_roll_return",
                "corrupted_opponent_reanimate",
                "exile_dead_creature_and_investigate",
                "schedule_self_death_next_upkeep_return",
                "resolve_self_death_next_upkeep_return",
                "etb_look_top_keep_one_mill_rest",
                "etb_mill_return_type_or_counter",
                "etb_or_attack_distinct_powers_double_strike",
                "etb_or_attack_draw_exile_foretell",
                "etb_opponent_sacrifice_unless_pay",
                "etb_hand_exile_until_ltb",
                "etb_hand_exile_until_ltb_return",
                "adjust_each_counter_kind_on_target",
                "etb_sacrifice_unless_random_discard",
                "reveal_hand_draw_per_match",
                "remove_ability_fragment",
                "mana_activation_limit_eot_sacrifice",
                "each_player_draw_up_to_or_gain_life",
                "tap_any_number_creatures_gain_life",
                "modify_pt_per_blocker_beyond_first_eot",
                "etb_any_player_sac_land_top_library",
                "etb_each_opponent_declaration_token",
                "etb_each_opponent_party_drain",
                "upkeep_destroy_least_power_self_sac",
                "upkeep_counter_set_pt_keyword",
                "upkeep_each_mill_exile_copy",
                "schedule_next_loyalty_ability_copy",
                "resolve_next_loyalty_ability_copy",
                "each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn",
                "exile_self_and_nonflying_attacker",
                "put_self_counter_if_damaged_opponent_this_turn",
                "search_opp_lib_onto_bf",
                "search_lib_any_number_exile",
                "counter_opponent_abilities",
                "counter_or_destroy_blue",
                "counter_stack",
                "create_emblem",
                "create_modified_token_copy",
                "create_token_copy_if_controlled_count",
                "create_token_if_distinct_controlled_names",
                "create_treasure",
                "creature_power_damage",
                "damage",
                "damage_each_opponent",
                "destroy_selected_and_reward_source",
                "end_turn",
                "end_combat",
                "suppress_source_combat_damage",
                "heal",
                "time_travel",
                "energy",
                "extra_turn",
                "reverse_turn_order",
                "grant_ability_marker",
                "grant_ability_fragment",
                "protection_from_everything_until_next_turn",
                "return_transformed",
                "sacrifice_if_present",
            }
        ),
    ),
    EffectFamilyContract(
        family_id="life-effects.v2",
        semantic_family="effect.life",
        rule_references=(
            "119.1",
            "119.2",
            "119.3",
            "119.4",
            "119.5",
            "608.2c",
            "614.1",
            "616.1",
        ),
        operations=frozenset(
            {
                "drain_each_opponent",
                "drain_opponent",
                "life",
                "lose_life",
                "lose_life_each_opponent",
                "lose_life_equal_mana_value",
                "set_life_total",
                "exchange_life_and_source_characteristic",
                "exchange_two_life_totals",
            }
        ),
    ),
    EffectFamilyContract(
        family_id="damage-modifiers.v1",
        semantic_family="effect.damage-modifier",
        rule_references=("609.7", "615.1", "615.5", "615.9"),
        operations=frozenset(
            {
                "create_damage_prevention_shield",
                "create_damage_redirection",
            }
        ),
    ),
    EffectFamilyContract(
        family_id="declaration-effects.v1",
        semantic_family="effect.declaration",
        rule_references=("508.1c", "509.1b", "611.2c"),
        operations=frozenset(
            {"grant_declaration_restriction_until_end_of_turn", "require_blocking_this_combat", "detain_permanents",
             "double_power_require_block_this_combat",
             "restrict_permanent_actions_until_next_turn", "commit_apnap_counter_attack_truce",
             "schedule_chosen_attack_turn", "grant_opponent_block_control_this_turn",
             "grant_combat_controller_override_this_turn",
             "opponent_choose_lone_blocker"}
        ),
    ),
    EffectFamilyContract(
        family_id="objects-stack-and-tokens.v1",
        semantic_family="effect.object-stack-token",
        rule_references=(
            "111.2",
            "205.1b",
            "208.5",
            "611.2c",
            "613.1d",
            "613.1e",
            "613.1f",
            "613.1g",
            "613.4b",
            "613.4c",
            "701.5",
            "701.27",
            "707.2",
        ),
        operations=frozenset(
            {
                "add_subtype",
                "add_subtype_until_end_of_turn",
                "add_type",
                "add_type_until_end_of_turn",
                "add_types_until_end_of_turn",
                "become_saddled",
                "apply_source_characteristics_until_end_of_turn",
                "exchange_text_boxes_duration",
                "change_control",
                "change_control_until_end_of_turn",
                "copy_until_end_of_turn",
                "counter",
                "counter_all_subtype",
                "create_token",
                "create_token_batch",
                "create_token_copy_with_haste_and_delayed_sac_unless_pay",
                "create_token_if_no_controlled_subtype",
                "delayed_trigger",
                "etb_mana_spent_graveyard_return",
                "resolve_next_creature_cast_entry_counter",
                "brynhildr_exile_top_for_lore_turn",
                "resolve_next_creature_cast_haste",
                "schedule_fixed_object_action",
                "resolve_fixed_object_action",
                "grant_cast_permission",
                "grant_additional_planeswalker_loyalty_use",
                "grant_keyword_until_end_of_turn",
                "grant_play_without_mana_cost",
                "look_top",
                "modify_stats_until_end_of_turn",
                "note",
                "player_draw_mana_tax",
                "reorder_top",
                "transform",
                "turn_face_up",
                "unbound_flourishing_copy_x_object",
                "unbound_flourishing_double_x",
                "phase_out_permanent",
            }
        ),
    ),
)


def effect_family_contract(family_id: str) -> EffectFamilyContract:
    for contract in EFFECT_FAMILY_CONTRACTS:
        if contract.family_id == family_id:
            return contract
    raise KeyError(f"Unknown effect family {family_id!r}")


def effect_operation_contracts() -> tuple[tuple[str, EffectFamilyContract], ...]:
    return tuple(
        (operation, contract)
        for contract in EFFECT_FAMILY_CONTRACTS
        for operation in sorted(contract.operations)
    )
