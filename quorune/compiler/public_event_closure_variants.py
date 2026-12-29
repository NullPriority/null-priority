from __future__ import annotations
from .received_damage_bindings import RECEIVED_PERMANENT_VARIANTS
from ..crew import FIRST_CREW_COPY_VARIANT, RESOLVED_CREW_VARIANT
from .qualified_zone_event_bindings import ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT
from .designation_event_bindings import DESIGNATION_EVENT_VARIANTS
from ..rules.phase_occurrence_model import PHASE_IN_TOKEN_VARIANT, SPELL_TARGET_PHASE_OUT_VARIANT
from ..rules.airbend_target_announcement import TARGET_ANNOUNCEMENT_AIRBEND_VARIANT
from ..rules.event_damage_sources import ATTACHED_COMBAT_DAMAGE_RESULT, COMMANDER_COMBAT_DAMAGE_RESULT
from ..damage_recipient_model import DAMAGE_PERMANENT_VARIANT
from ..event_card_return import OTHER_LEGENDARY_HAND_RETURN_VARIANT
from ..rules.enchanted_departure_events import ENCHANTED_DEPARTURE_VARIANT
from ..rules.entrant_x_reflexive import ENTRANT_X_VARIANT
from ..attack_batch_model import DIRECT_PLAYER_ATTACK_VARIANTS
from ..dungeon_progress import DUNGEON_COMPLETION_TRIGGER_VARIANT
from ..token_copy_recipient_model import OTHER_NONTOKEN_CREATURE_ENTRY
from ..rules import source_counter_token_threshold
from ..rules.opponent_blight import OPPONENT_BLIGHT_ENTRY_VARIANT
from ..rules.event_subscriptions import (
    COMBAT_PARTICIPANT_DAMAGE_VARIANT, CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_VARIANT,
    GRAVEYARD_CREATURE_TRANSITIONS_VARIANT,
)
from ..rules.source_power_opponent_damage import SOURCE_POWER_OPPONENT_DAMAGE_VARIANT
from ..rules.target_announcements import SOURCE_ATTACK_OR_SPELL_TARGET_VARIANT

"""Finite public event variants admitted by the shared result composer."""

ATTACHED_CREATURE_ATTACK_VARIANTS = frozenset({"enchanted_creature_attacks", "equipped_creature_attacks"})

PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS = frozenset(
    {
        "controller_copies_instant",
        'source_attacks_unblocked',
        'source_or_controlled_commander_attacks_alone',
        PHASE_IN_TOKEN_VARIANT,
        SPELL_TARGET_PHASE_OUT_VARIANT,
        TARGET_ANNOUNCEMENT_AIRBEND_VARIANT,
        "source_transforms_into",
        OTHER_LEGENDARY_HAND_RETURN_VARIANT,
        "controlled_permanent_transforms_into",
        COMMANDER_COMBAT_DAMAGE_RESULT,
        ATTACHED_COMBAT_DAMAGE_RESULT,
        DAMAGE_PERMANENT_VARIANT,
        *DIRECT_PLAYER_ATTACK_VARIANTS,
        ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT,
        "controlled_face_down_permanent_enters",
        "source_enters_from_graveyard",
        "controller_turns_up_permanent",
        "controlled_permanent_turned_face_up",
        "permanent_turned_face_up",
        DUNGEON_COMPLETION_TRIGGER_VARIANT,
        'source_damage_death_history',
        'public_anywhere_graveyard_card',
        RESOLVED_CREW_VARIANT,
        FIRST_CREW_COPY_VARIANT,
        'creature_graveyard_owner',
        'public_land_play',
        'other_land_play_source_sacrifice',
        "controller_life_loss_draw",
        "controller_combat_damaged_by_creature_sacrifice_food_token",
        "opponent_mana_tapped_land_next_untap",
        "opponent_second_draw",
        "any_player_second_draw",
        "any_player_card_draw_damage",
        'singular_qualified_attack',
        'controlled_token_enters',
        "another_controlled_colorless_creature_enters",
        "other_controlled_nontoken_artifact_creature_or_vehicle_enters",
        source_counter_token_threshold.VARIANT,
        OTHER_NONTOKEN_CREATURE_ENTRY,
        "another_controlled_creature_power_at_most",
        ENTRANT_X_VARIANT,
        "source_or_controlled_toughness_greater_than_power_entry",
        OPPONENT_BLIGHT_ENTRY_VARIANT,
        "controlled_enchantment_graveyard",
        "opponent_permanent_graveyard",
        "opponent_controlled_artifact_graveyard",
        "controller_cycles_another",
        "enchanted_creature_damage_an_opponent",
        "enchanted_creature_dies",
        "enchanted_permanent_graveyard",
        ENCHANTED_DEPARTURE_VARIANT,
        *ATTACHED_CREATURE_ATTACK_VARIANTS,
        "equipped_creature_combat_damage_a_player",
        "equipped_creature_combat_damage_a_player_or_battle",
        *{
            f"{relation}_creature_{combat}damage{recipient}"
            for relation in ("enchanted", "equipped")
            for combat in ("", "combat_")
            for recipient in ("", "_a_player", "_an_opponent")
        },
        "equipped_creature_dies",
        "source_card_graveyard_to_hand",
        "one_or_more_controller_creature_cards_leave_graveyard",
        "source_or_controlled_creature_or_artifact_dies",
        "source_or_controlled_nontoken_artifact_to_graveyard_or_exile",
        "this_creature_becomes_blocked_by_creature",
        "a_creature_you_control_becomes_blocked",
        "a_creature_you_control_blocks",
        "enchanted_creature_blocks",
        "a_creature_blocks",
        "the end step",
        "each combat",
    }
) | RECEIVED_PERMANENT_VARIANTS | DESIGNATION_EVENT_VARIANTS

MULTI_EVENT_BINDING_CLOSURE_VARIANTS = frozenset(
    {
        'source_block_pair_counterpart',
        "source_room_door_unlock",
        "controlled_enchantment_entry_or_room_unlock",
        "enchanted_creature_tap_or_received_damage",
        "independent_dual_event",
        "opponent_sacrifice_or_permanent_discard",
        "qualified_zone_event_pair",
        GRAVEYARD_CREATURE_TRANSITIONS_VARIANT,
        CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_VARIANT,
        "source_enters_or_attacks",
        "source_enters_or_dies",
        "source_attacks_or_blocks",
        "source_blocks_or_becomes_blocked",
        "source_enters_or_leaves_the_battlefield",
        "source_enters_or_is_put_into_a_graveyard_from_the_battlefield",
        "source_enters_or_is_turned_face_up",
        "source_enters_or_deals_combat_damage_to_a_player",
        "source_enters_or_becomes_monstrous",
        "source_transform_pair",
        "source_artifact_enters_and_is_sacrificed",
        "enchanted_creature_attacks_or_blocks",
        "equipped_creature_attacks_or_blocks",
        "enchanted_creature_blocks_or_becomes_blocked",
        COMBAT_PARTICIPANT_DAMAGE_VARIANT,
        SOURCE_POWER_OPPONENT_DAMAGE_VARIANT,
        SOURCE_ATTACK_OR_SPELL_TARGET_VARIANT,
        "source_enters_or_opponent_target",
        "source_attacks_or_blocks_with_controlled_dinosaur",
    }
)


PUBLIC_ACTION_VARIANTS = frozenset(
    {
        "controller_attack_batch",
        "controller_attack_batch_at_least_2",
        "controller_attack_batch_at_least_3",
        "player_attack_declared_count_threshold",
        "one_or_more_qualified_attack",
        "controller_cycles",
        "controller_discards_one_or_more_cards",
        "one_or_more_controlled_tokens_enter",
        "controlled_token_leaves",
        "another_controlled_creature_leaves",
        "another_controlled_creature_or_artifact_graveyard",
        "nontoken_creature_enters_controller_graveyard",
        "controlled_nontoken_artifact_graveyard",
        "another_controlled_nontoken_dragon_enters",
        "land_enters_during_controller_turn",
        "source_land_enters_untapped",
        "one_or_more_controlled_creatures_combat_damage_player",
        "one_or_more_controlled_artifact_creatures_combat_damage_player",
        "source_combat_damage_player_or_planeswalker",
        "source_combat_damage_player_or_battle",
        "opponent_dealt_noncombat_damage",
        "controller_sacrifices_source_or_another",
        *{
            f"{actor}_sacrifices_{subject}"
            for actor in ("controller", "opponent", "player")
            for subject in (
                "clue",
                "food",
                "blood_token",
                "token",
                "land",
                "creature",
                "artifact",
                "enchantment",
                "permanent",
                "artifact_or_creature",
                "qualified_permanent",
            )
        },
        *{
            f"source_{subject}_sacrificed"
            for subject in ("aura", "artifact", "creature")
        },
        *{
            f"{actor}_discards_{subject}"
            for actor in ("controller", "opponent", "player")
            for subject in ("card", "land", "creature", "nonland", "noncreature_nonland")
        },
        *{
            "one_or_more_controller_"
            f"{subject}_leave_graveyard{turn}"
            for subject in (
                "cards",
                "creature_cards",
                "artifact_cards",
                "artifact_or_creature_cards",
            )
            for turn in ("", "_during_turn")
        },
    }
)


def fixed_public_event_allows_counter_placement(binding, effects, target_schema, *, grouped_departure):
    """Admit only the reviewed counter producers in the typed event result body."""
    from ..rad_counter_model import is_defending_player_rad_effect
    from ..rules.tap_state_capability_shapes import is_source_untap_counter_sequence
    from ..rules.well_rested_untap import has_instructions as has_granted_untap_instructions
    from ..unblocked_attacker_model import UNBLOCKED_ATTACKER_EVENT, unblocked_defender_poison_effect
    if source_counter_token_threshold.matches_entry(binding):
        return source_counter_token_threshold.ordered_result(effects, target_schema)

    if binding.event.value == "damage.dealt.self" and binding.variant == "source_damage_player":
        from ..rules.event_player_result_shapes import damaged_player_poison

        if target_schema is None and tuple(effects) in ((damaged_player_poison(1),), (damaged_player_poison(2),)):
            return True

    if (binding.event.value, binding.variant) in {
        ("permanent.enter", "source_enters_or_attacks"),
        ("creature.attacks", "controller_attack_batch"),
        ("damage.dealt", "one_or_more_controlled_artifact_creatures_combat_damage_player"),
    } and binding.active_zone == "battlefield" and target_schema is None:
        from .counter_placement_templates import FixedPlayerCounterPlacementTemplate, PlayerCounterPlacementSubject

        reward = FixedPlayerCounterPlacementTemplate(
            count=1, counter_name="energy", subject=PlayerCounterPlacementSubject.CONTROLLER,
        )
        if tuple(effects) == reward.effects and type(effects[0]["amount"]) is int:
            return True
    return (
        grouped_departure
        or (binding.event.value == UNBLOCKED_ATTACKER_EVENT
            and tuple(effects) == (unblocked_defender_poison_effect(),))
        or (binding.event.value == "creature.attacks" and binding.variant in ATTACHED_CREATURE_ATTACK_VARIANTS
            and target_schema is None and len(effects) == 1
            and is_defending_player_rad_effect(effects[0]))
        or (binding.variant == "source_public_tap_state_transition"
            and (is_source_untap_counter_sequence(effects, target_schema)
                 or binding.event.value == "permanent.untap" and has_granted_untap_instructions(effects, target_schema)))
        or (len(effects) == 1 and effects[0].get("op") == "look_top_shared_type_reveal")
    )
