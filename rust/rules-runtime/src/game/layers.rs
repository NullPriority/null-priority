//! One current and prospective characteristic evaluator for admitted object predicates.

mod continuity;
mod conditional_flash;
mod enchanted_equipment;
mod facts;
pub(crate) use facts::casting_characteristics_for_method;
mod forms;
pub(crate) use forms::{is_enchantment_subtype, is_non_creature_subtype};
mod hand_limit;
mod influence;
mod keyword_order;
mod modifiers;
mod phasing;
pub(crate) mod predicates;
mod quantities;
mod soulbond;
mod state_marks;
pub mod conditional_groups;
#[cfg(test)]
mod tests;

use serde::{Deserialize, Serialize};

use super::artifacts::{CardDefinition, Catalog, Keyword};
use super::state::Card;
use super::wire::{Error, ErrorCode};

pub use continuity::{
    SourceContinuityHistory, SourceContinuitySnapshot, SourceTransition, source_continuity_holds,
};
/// A changeling shares a type with any typed creature, including another
/// changeling. Artifact, enchantment and land subtypes never qualify.
pub(crate) fn share_creature_type(left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool {
    let typed = |facts: &CharacteristicFacts| facts.all_creature_types
        || facts.subtypes.iter().any(|kind| !forms::is_non_creature_subtype(kind));
    if left.all_creature_types || right.all_creature_types {
        return typed(left) && typed(right);
    }
    left.subtypes.iter().any(|kind| !forms::is_non_creature_subtype(kind)
        && right.subtypes.iter().any(|other| kind.eq_ignore_ascii_case(other)))
}

pub(crate) use forms::current_fixed_mana_cost;
pub(crate) fn share_land_type(left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool {
    left.subtypes.iter().any(|kind| forms::is_land_subtype(kind)
        && right.subtypes.iter().any(|other| kind.eq_ignore_ascii_case(other)))
}

pub use forms::{
    CopyValues, FaceDownPreset, FaceDownValues, NameStickerEdit, TextBoxSnapshot,
    TextTransferMode, add_oracle_names, apply_color_add, apply_color_remove, apply_color_set,
    apply_subtype_add, apply_subtype_remove, apply_subtype_set, apply_type_add, apply_type_remove,
    apply_type_set, copy_values_from_object, insert_name_sticker, is_changeling_label, name_with_sticker,
    set_captured_text_box, transfer_text,
};
pub use influence::{InfluenceOrigin, InfluenceSnapshot, InfluenceTurn};
pub use keyword_order::{
    add_rules_text_line, format_keyword_labels, is_defensive_keyword, is_defensive_keyword_label,
    keyword_from_label, remove_color_protection, remove_defensive_ability_labels,
    remove_defensive_keyword_families,
};
pub use phasing::{
    LayersRuleModes, PhaseReturn, PhaseStatusUpdate, PhasingLifecycle, PhasingRecord,
    plan_departed_phasing_ready,
    plan_departure_phase_in, plan_phase_in, plan_phase_out, plan_untap_phasing,
};
pub(crate) use facts::{prospective_disguise_facts, retains_ability_granted_at};
pub(crate) use quantities::controller_largest_creature_type_group;
pub use facts::{
    CastingSubject, CharacteristicFacts, base_power, casting_characteristics,
    current_characteristics, effective_creature, printed_mana_value, printed_mana_value_for_face,
};
pub(crate) use facts::{
    casting_characteristics_for_face, CharacteristicRead, activation_available, active_granted_abilities, active_granted_triggers, active_source_abilities, active_ward_abilities,
    player_has_protection_from_opponents,
    match_outcome_prohibited,
    granted_as_unblocked,
    owned_creature_flash,
    active_source_abilities_for_intrinsic_mana, has_active_activated_tap_ability,
};
pub(crate) use hand_limit::{HandLimit, hand_limit};
pub(crate) use modifiers::{
    apply_citizen_bonus_until_end_of_turn,
    add_subtypes_and_modifier_until_end_of_turn, add_zone_object_keywords, add_while_source_tapped, add_while_source_tapped_set,
    expire_tapped_source_modifiers, set_stack_spell_color, stack_spell_color,
    add_permanent_color_until_end_of_turn,
    is_current_resolving_spell, carry_stack_spell_color, install_reanimated_form,
    carry_suspend_haste, install_suspend_creature_haste,
    component_ability_active, has_granted_enchant_creature, keywords_unique, suppress_source_damage_rule,
    station_ability_active,
};
pub(crate) use modifiers::{
    expire_bound_land_source, set_basic_land_type_for_duration, set_basic_land_type_while_bound,
    expire_on_recipient_controller_untap,
    add_until_controller_next_turn, add_modifier_through_next_turn, add_creature_subtype_set_until_end_of_turn,
    set_controller_creature_bases_to_hand_size,
    expire_dungeon_turn_changes, has_dungeon_turn_change,
    grant_throne_hexproof,
};
pub(crate) use modifiers::set_source_characteristics_with_protection;
pub use modifiers::{
    Duration, LayerOperation, LayerStep, LinkedExileModifierScope, Modifier,
    RecipientQuantityKind, RecipientQuantityOperand, TimedModifier,
    add_card_types_until_end_of_turn, add_copy_values_for_duration, add_switch_pt_for_duration, add_creature_subtype_persistent,
    add_declaration_restriction_until_end_of_turn, add_land_creature_animation_persistent,
    become_aura_enchant_creature_persistent,
    add_quantity_until_end_of_turn,
    add_quantity_until_end_of_turn_set, add_until_end_of_turn, add_until_end_of_turn_set,
    apply_modify_if_no_abilities, evaluate_layer7_stats, evaluate_recipient_quantity_delta,
    expire_end_of_combat, expire_end_of_turn, expire_on_turn_advance, expire_on_upkeep,
    order_layer_effects, prune_stale_modifiers, remove_keywords_until_end_of_turn_set,
    resolve_linked_exile_stats, resolve_linked_exile_subtypes,
    set_base_characteristic_persistent, set_base_pt_persistent, set_base_pt_until_end_of_turn,
    set_basic_land_type_until_end_of_turn, set_creature_type_until_end_of_turn,
    set_source_characteristics_for_duration, set_source_characteristics_until_end_of_turn,
    validate_journal,
};
pub use predicates::{
    ExtendedObjectFilters, MatchContext, matches, matches_any, matches_source_facts,
    matches_with_state, select_battlefield, select_battlefield_any, select_battlefield_extended,
};
pub use quantities::{
    BASIC_LAND_TYPES, ExtendedReduction, ReadStage, count_controlled_distinct_basic_land_types,
    count_controlled_type, count_devotion, count_graveyard_distinct_types, count_zone_objects,
    object_exceeds_reference_stats, public_condition_holds, quantity_stat_deltas, read_quantity,
    read_quantity_wide, read_source_stat, read_target_stat,
};
pub(crate) use quantities::public_effect_condition_holds;
pub(crate) use quantities::{
    current_creature_counts, current_turn_events, distinct_attackers_this_turn,
    players_attacked_by_source, reduce_extended,
    unique_player_maximum,
};
pub use state_marks::{PermanentStatusChange, PermanentStatuses};
pub use soulbond::{PreparedSoulbond, SoulbondMember, SoulbondPair};
pub(crate) use soulbond::{
    expired_soulbond_pairs, live_soulbond_partner, prepare_soulbond, soulbond_candidates,
    validate_soulbond_book,
};

/// Original V1 pack value, converted after verifying that wire's digest.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientSelector {
    ControlledCreatures,
    OtherControlledCreatures,
    AllCreatures,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticModifier {
    pub selector: RecipientSelector,
    pub modifier: Modifier,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectiveCreature {
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

impl EffectiveCreature {
    pub fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
    catalog.card(&card.definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            format!(
                "live object has an unknown card definition: {}",
                card.definition
            ),
        )
    })
}
