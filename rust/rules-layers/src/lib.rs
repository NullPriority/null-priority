#![forbid(unsafe_code)]
//! Extracted authoritative continuous-effect layer evaluator (`np-rules-layers`).
//!
//! Operates directly on `np-rules-state-data`, `np-game-state`, `np-game-catalog`,
//! `np-card-program`, `np-game-types`, `np-mana`, and `np-rule-kernel`. Unextracted
//! host queries from `state`, `combat`, `events`, `attachments`, `scheduler`, and
//! `effects` are supplied through [`LayerHost`].

#[cfg(feature = "native-game")]
#[path = "."]
mod crate_impl {
    pub mod host;
    pub use host::{AttachmentLink, LayerHost, LiveAbilityPrograms};

    pub use self::continuity::{
        SourceContinuityHistory, SourceContinuityHistoryExt, SourceContinuitySnapshot,
        SourceTransition, source_continuity_holds,
    };
    pub use self::facts::{
        ActiveAbilities, CastingSubject, CharacteristicFacts, CharacteristicFactsExt,
        CharacteristicRead, activation_available, active_granted_abilities,
        active_granted_triggers, active_source_abilities,
        active_source_abilities_for_intrinsic_mana, active_ward_abilities, base_power,
        casting_characteristics, casting_characteristics_for_face,
        casting_characteristics_for_method, current_characteristics, effective_creature,
        granted_as_unblocked, has_active_activated_tap_ability, match_outcome_prohibited,
        owned_creature_flash, player_has_protection_from_opponents, printed_mana_value,
        printed_mana_value_for_face, prospective_disguise_facts, retains_ability_granted_at,
    };
    pub use self::forms::{
        CopyValues, CopyValuesExt, FaceDownPreset, FaceDownValues, NameStickerEdit,
        TextBoxSnapshot, TextTransferMode, add_oracle_names, apply_color_add, apply_color_remove,
        apply_color_set, apply_subtype_add, apply_subtype_remove, apply_subtype_set,
        apply_type_add, apply_type_remove, apply_type_set, copy_values_from_object,
        current_fixed_mana_cost, insert_name_sticker, is_changeling_label,
        is_enchantment_subtype, is_non_creature_subtype, name_with_sticker,
        set_captured_text_box, transfer_text,
    };
    pub use self::hand_limit::{HandLimit, hand_limit};
    pub use self::influence::{InfluenceOrigin, InfluenceSnapshot, InfluenceTurn};
    pub use self::keyword_order::{
        add_rules_text_line, format_keyword_labels, is_defensive_keyword,
        is_defensive_keyword_label, keyword_from_label, remove_color_protection,
        remove_defensive_ability_labels, remove_defensive_keyword_families,
    };
    pub use self::modifiers::{
        Duration, LayerOperation, LayerStep, LinkedExileModifierScope, Modifier,
        RecipientQuantityKind, RecipientQuantityOperand, TimedModifier, TimedModifierExt,
        add_card_types_until_end_of_turn, add_copy_values_for_duration,
        add_creature_subtype_persistent, add_creature_subtype_set_until_end_of_turn,
        add_declaration_restriction_until_end_of_turn, add_land_creature_animation_persistent,
        add_modifier_through_next_turn, add_permanent_color_until_end_of_turn,
        add_quantity_until_end_of_turn, add_quantity_until_end_of_turn_set,
        add_subtypes_and_modifier_until_end_of_turn, add_switch_pt_for_duration,
        add_until_controller_next_turn, add_until_end_of_turn, add_until_end_of_turn_set,
        add_while_source_tapped, add_while_source_tapped_set, add_zone_object_keywords,
        apply_citizen_bonus_until_end_of_turn, apply_modify_if_no_abilities,
        become_aura_enchant_creature_persistent, carry_stack_spell_color, carry_suspend_haste,
        component_ability_active, evaluate_layer7_stats, evaluate_recipient_quantity_delta,
        expire_bound_land_source, expire_dungeon_turn_changes, expire_end_of_combat,
        expire_end_of_turn, expire_on_recipient_controller_untap, expire_on_turn_advance,
        expire_on_upkeep, expire_tapped_source_modifiers, grant_throne_hexproof,
        has_dungeon_turn_change, has_granted_enchant_creature, install_reanimated_form,
        install_suspend_creature_haste, is_current_resolving_spell, keywords_unique,
        order_layer_effects, prune_stale_modifiers, remove_keywords_until_end_of_turn_set,
        resolve_linked_exile_stats, resolve_linked_exile_subtypes,
        set_base_characteristic_persistent, set_base_pt_persistent,
        set_base_pt_until_end_of_turn, set_basic_land_type_for_duration,
        set_basic_land_type_until_end_of_turn, set_basic_land_type_while_bound,
        set_controller_creature_bases_to_hand_size, set_creature_type_until_end_of_turn,
        set_source_characteristics_for_duration, set_source_characteristics_until_end_of_turn,
        set_source_characteristics_with_protection, set_stack_spell_color, stack_spell_color,
        station_ability_active, suppress_source_damage_rule, validate_journal,
    };
    pub use self::phasing::{
        LayersRuleModes, PhaseReturn, PhaseReturnExt, PhaseStatusUpdate, PhasingLifecycle,
        PhasingLifecycleExt, PhasingRecord, PhasingRecordExt, plan_departed_phasing_ready,
        plan_departure_phase_in, plan_phase_in, plan_phase_out, plan_untap_phasing,
    };
    pub use self::predicates::{
        ExtendedObjectFilters, MatchContext, matches, matches_any, matches_live_combat_state,
        matches_source_facts, matches_with_state, select_battlefield, select_battlefield_any,
        select_battlefield_extended,
    };
    pub use self::quantities::{
        BASIC_LAND_TYPES, ExtendedReduction, ReadStage, controller_largest_creature_type_group,
        count_controlled_distinct_basic_land_types, count_controlled_type, count_devotion,
        count_graveyard_distinct_types, count_zone_objects, current_creature_counts,
        current_turn_events, distinct_attackers_this_turn, object_exceeds_reference_stats,
        players_attacked_by_source, public_condition_holds, public_effect_condition_holds,
        quantity_stat_deltas, read_quantity, read_quantity_wide, read_source_stat,
        read_target_stat, reduce_extended, unique_player_maximum,
    };
    pub use self::soulbond::{
        PreparedSoulbond, SoulbondMember, SoulbondPair, SoulbondPairExt, expired_soulbond_pairs,
        live_soulbond_partner, prepare_soulbond, soulbond_candidates, validate_soulbond_book,
    };
    pub use self::state_marks::{PermanentStatusChange, PermanentStatuses, PermanentStatusesExt};
    pub use np_card_program::layer_spec::{RecipientSelector, StaticModifier};

    mod conditional_flash;
    pub mod conditional_groups;
    mod continuity;
    mod enchanted_equipment;
    mod facts;
    pub mod forms;
    pub mod hand_limit;
    mod influence;
    pub mod keyword_order;
    pub mod modifiers;
    mod phasing;
    pub mod predicates;
    mod quantities;
    mod soulbond;
    mod state_marks;
    #[cfg(test)]
    mod tests;

    use np_rules_state_data::artifacts::{CardDefinition, Catalog, Keyword};
    use np_rules_state_data::state::Card;
    use np_rules_state_data::wire::{Error, ErrorCode};

    /// A changeling shares a type with any typed creature, including another
    /// changeling. Artifact, enchantment and land subtypes never qualify.
    pub fn share_creature_type(left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool {
        let typed = |f: &CharacteristicFacts| {
            f.all_creature_types || f.subtypes.iter().any(|k| !forms::is_non_creature_subtype(k))
        };
        if left.all_creature_types || right.all_creature_types {
            return typed(left) && typed(right);
        }
        left.subtypes.iter().any(|k| {
            !forms::is_non_creature_subtype(k)
                && right.subtypes.iter().any(|o| k.eq_ignore_ascii_case(o))
        })
    }

    pub fn share_land_type(left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool {
        left.subtypes.iter().any(|k| {
            forms::is_land_subtype(k) && right.subtypes.iter().any(|o| k.eq_ignore_ascii_case(o))
        })
    }

    #[derive(Clone, Debug, Eq, PartialEq)]
    pub struct EffectiveCreature {
        pub power: i32,
        pub toughness: i32,
        pub keywords: Vec<Keyword>,
    }
    impl EffectiveCreature {
        pub fn has_keyword(&self, keyword: Keyword) -> bool { self.keywords.contains(&keyword) }
    }

    pub(crate) fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
        catalog.card(&card.definition).ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, format!("live object has an unknown card definition: {}", card.definition))
        })
    }
}

#[cfg(feature = "native-game")]
pub use crate_impl::*;
