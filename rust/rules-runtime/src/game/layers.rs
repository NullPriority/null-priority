//! Thin forwarding shim wiring `np-rules-layers` into `np-rules-native`.

pub mod conditional_groups;
pub(crate) mod facts;
pub(crate) mod predicates;
pub(crate) mod runtime_host;
#[cfg(test)]
mod tests;

pub use facts::CharacteristicRead;
pub use predicates::{
    ExtendedObjectFilters, MatchContext, matches, matches_any, matches_live_combat_state,
    matches_source_facts, matches_with_state, select_battlefield, select_battlefield_any,
    select_battlefield_extended,
};

use runtime_host::RuntimeLayerHost;

// Pure types, traits, constants, and host-free functions re-exported directly:
pub use np_rules_layers::{
    ActiveAbilities, BASIC_LAND_TYPES, CastingSubject, CharacteristicFacts,
    CharacteristicFactsExt, CopyValues, CopyValuesExt, Duration, EffectiveCreature,
    ExtendedReduction, FaceDownPreset, FaceDownValues, HandLimit, InfluenceOrigin,
    InfluenceSnapshot, InfluenceTurn, LayerOperation, LayerStep, LayersRuleModes,
    LinkedExileModifierScope, Modifier, NameStickerEdit, PermanentStatusChange,
    PermanentStatuses, PermanentStatusesExt, PhaseReturn, PhaseReturnExt, PhaseStatusUpdate,
    PhasingLifecycle, PhasingLifecycleExt, PhasingRecord, PhasingRecordExt, PreparedSoulbond,
    ReadStage, RecipientQuantityKind, RecipientQuantityOperand, RecipientSelector,
    SoulbondMember, SoulbondPair, SoulbondPairExt, SourceContinuityHistory,
    SourceContinuityHistoryExt, SourceContinuitySnapshot, SourceTransition, StaticModifier,
    TextBoxSnapshot, TextTransferMode, TimedModifier, TimedModifierExt,
    add_oracle_names, add_rules_text_line, apply_color_add, apply_color_remove, apply_color_set,
    apply_subtype_add, apply_subtype_remove, apply_subtype_set, apply_type_add,
    apply_type_remove, apply_type_set, expire_bound_land_source,
    expire_dungeon_turn_changes, expire_end_of_combat, expire_end_of_turn,
    expire_on_recipient_controller_untap, expire_on_turn_advance, expire_on_upkeep,
    expire_tapped_source_modifiers, format_keyword_labels,
    has_dungeon_turn_change, has_granted_enchant_creature, insert_name_sticker,
    is_changeling_label, is_current_resolving_spell, is_defensive_keyword,
    is_defensive_keyword_label, is_enchantment_subtype, is_non_creature_subtype,
    keyword_from_label, keywords_unique, name_with_sticker, order_layer_effects,
    printed_mana_value, printed_mana_value_for_face, prune_stale_modifiers,
    remove_color_protection, remove_defensive_ability_labels, remove_defensive_keyword_families,
    set_captured_text_box, share_creature_type, share_land_type,
    source_continuity_holds, stack_spell_color, station_ability_active,
    transfer_text,
};

use std::collections::{BTreeMap, BTreeSet};
use crate::game::{
    artifacts::{
        AbilityDefinition, AbilityId, CardDefinition, CardType, Catalog,
        CounterKind, Keyword, ManaColor, ManaCost, ObjectPredicate,
        entry::BasicLandType,
        quantity::{EffectiveStat, PlayerMaximumMetric, PublicCondition, QuantityModifier, QueryQuantity},
    },
    combat::declaration_rules::DeclarationRestriction,
    events::{Event, EventId},
    state::{Card, FaceState, ObjectRef, SeatId, State, Zone},
    wire::Error,
};

pub fn activation_available(state: &State, catalog: &Catalog, source: ObjectRef, ability: &str) -> Result<bool, Error> {
    np_rules_layers::activation_available(&RuntimeLayerHost, state, catalog, source, ability)
}

pub fn active_granted_abilities(read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<np_rules_state_data::artifacts::continuous::GrantedAbility>, Error> {
    np_rules_layers::active_granted_abilities(&read.inner, source)
}

pub fn active_granted_triggers<'a>(read: &CharacteristicRead<'a>, source: ObjectRef) -> Result<Vec<AbilityDefinition>, Error> {
    np_rules_layers::active_granted_triggers(&read.inner, source)
}

pub fn active_source_abilities<'a>(read: &CharacteristicRead<'a>, source: ObjectRef) -> Result<Option<ActiveAbilities<'a>>, Error> {
    np_rules_layers::active_source_abilities(&read.inner, source)
}

pub fn active_source_abilities_for_intrinsic_mana<'a>(read: &CharacteristicRead<'a>, source: ObjectRef) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, Error> {
    np_rules_layers::active_source_abilities_for_intrinsic_mana(&read.inner, source)
}

pub fn active_ward_abilities(read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<np_rules_state_data::artifacts::continuous::GrantedAbility>, Error> {
    np_rules_layers::active_ward_abilities(&read.inner, source)
}

pub fn add_card_types_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, types: Vec<CardType>) -> Result<bool, Error> {
    np_rules_layers::add_card_types_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, types)
}

pub fn add_copy_values_for_duration(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], values: CopyValues, duration: Duration) -> Result<bool, Error> {
    np_rules_layers::add_copy_values_for_duration(&RuntimeLayerHost, state, catalog, recipients, values, duration)
}

pub fn add_creature_subtype_persistent(state: &mut State, catalog: &Catalog, target: ObjectRef, subtype: String) -> Result<bool, Error> {
    np_rules_layers::add_creature_subtype_persistent(&RuntimeLayerHost, state, catalog, target, subtype)
}

pub fn add_creature_subtype_set_until_end_of_turn(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], set: np_rules_state_data::artifacts::instruction::CreatureSubtypeSet, delta: Option<[i32; 2]>) -> Result<bool, Error> {
    np_rules_layers::add_creature_subtype_set_until_end_of_turn(&RuntimeLayerHost, state, catalog, recipients, set, delta)
}

pub fn add_declaration_restriction_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, rule: DeclarationRestriction) -> Result<(), Error> {
    np_rules_layers::add_declaration_restriction_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, rule)
}

pub fn add_land_creature_animation_persistent(state: &mut State, catalog: &Catalog, target: ObjectRef) -> Result<bool, Error> {
    np_rules_layers::add_land_creature_animation_persistent(&RuntimeLayerHost, state, catalog, target)
}

pub fn add_modifier_through_next_turn(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], controller: SeatId, modifier: Modifier) -> Result<bool, Error> {
    np_rules_layers::add_modifier_through_next_turn(&RuntimeLayerHost, state, catalog, recipients, controller, modifier)
}

pub fn add_permanent_color_until_end_of_turn(state:&mut State, catalog:&Catalog, target:ObjectRef, color:ManaColor) -> Result<(),Error> {
    np_rules_layers::add_permanent_color_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, color)
}

pub fn add_quantity_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, quantity: &QuantityModifier, keywords: Vec<Keyword>, context: MatchContext) -> Result<bool, Error> {
    np_rules_layers::add_quantity_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, quantity, keywords, context)
}

pub fn add_quantity_until_end_of_turn_set(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], quantity: &QuantityModifier, keywords: Vec<Keyword>, context: MatchContext) -> Result<bool, Error> {
    np_rules_layers::add_quantity_until_end_of_turn_set(&RuntimeLayerHost, state, catalog, recipients, quantity, keywords, context)
}

pub fn add_subtypes_and_modifier_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, added_subtypes: Vec<String>, modifier: Option<Modifier>) -> Result<(), Error> {
    np_rules_layers::add_subtypes_and_modifier_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, added_subtypes, modifier)
}

pub fn add_switch_pt_for_duration(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], duration: Duration) -> Result<bool, Error> {
    np_rules_layers::add_switch_pt_for_duration(&RuntimeLayerHost, state, catalog, recipients, duration)
}

pub fn add_until_controller_next_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, controller: SeatId, change: np_rules_state_data::artifacts::instruction::NextTurnCreatureChange) -> Result<(), Error> {
    np_rules_layers::add_until_controller_next_turn(&RuntimeLayerHost, state, catalog, target, controller, change)
}

pub fn add_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, modifier: Modifier) -> Result<(), Error> {
    np_rules_layers::add_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, modifier)
}

pub fn add_until_end_of_turn_set(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], modifier: Modifier) -> Result<(), Error> {
    np_rules_layers::add_until_end_of_turn_set(&RuntimeLayerHost, state, catalog, recipients, modifier)
}

pub fn add_while_source_tapped(state: &mut State, catalog: &Catalog, source: ObjectRef, target: ObjectRef, modifier: Modifier) -> Result<bool, Error> {
    np_rules_layers::add_while_source_tapped(&RuntimeLayerHost, state, catalog, source, target, modifier)
}

pub fn add_while_source_tapped_set(state: &mut State, catalog: &Catalog, source: ObjectRef, recipients: &[ObjectRef], modifier: Modifier) -> Result<bool, Error> {
    np_rules_layers::add_while_source_tapped_set(&RuntimeLayerHost, state, catalog, source, recipients, modifier)
}

pub fn add_zone_object_keywords(state: &mut State, catalog: &Catalog, target: ObjectRef, keywords: Vec<Keyword>) -> Result<(), Error> {
    np_rules_layers::add_zone_object_keywords(&RuntimeLayerHost, state, catalog, target, keywords)
}

pub fn apply_citizen_bonus_until_end_of_turn(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef]) -> Result<(), Error> {
    np_rules_layers::apply_citizen_bonus_until_end_of_turn(&RuntimeLayerHost, state, catalog, recipients)
}

pub fn base_power(state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<i32>, Error> {
    np_rules_layers::base_power(&RuntimeLayerHost, state, catalog, target)
}

pub fn become_aura_enchant_creature_persistent(state: &mut State, catalog: &Catalog, target: ObjectRef) -> Result<bool, Error> {
    np_rules_layers::become_aura_enchant_creature_persistent(&RuntimeLayerHost, state, catalog, target)
}

pub fn carry_suspend_haste(state: &mut State, spell: ObjectRef, arrival: ObjectRef, controller: SeatId) -> Result<(), Error> {
    np_rules_layers::carry_suspend_haste(&RuntimeLayerHost, state, spell, arrival, controller)
}

pub fn casting_characteristics(state: &State, catalog: &Catalog, subject: CastingSubject) -> Result<CharacteristicFacts, Error> {
    np_rules_layers::casting_characteristics(&RuntimeLayerHost, state, catalog, subject)
}

pub fn casting_characteristics_for_face(state: &State, catalog: &Catalog, subject: CastingSubject, face: FaceState) -> Result<CharacteristicFacts, Error> {
    np_rules_layers::casting_characteristics_for_face(&RuntimeLayerHost, state, catalog, subject, face)
}

pub fn casting_characteristics_for_method(state: &State, catalog: &Catalog, subject: CastingSubject, face: FaceState, bestow: bool) -> Result<CharacteristicFacts, Error> {
    np_rules_layers::casting_characteristics_for_method(&RuntimeLayerHost, state, catalog, subject, face, bestow)
}

pub fn component_ability_active(state: &State, card: &Card, owner: &CardDefinition, ability_id: &str) -> bool {
    np_rules_layers::component_ability_active(&RuntimeLayerHost, state, card, owner, ability_id)
}

pub fn controller_largest_creature_type_group(state: &State, catalog: &Catalog, controller: SeatId) -> Result<u32, Error> {
    np_rules_layers::controller_largest_creature_type_group(&RuntimeLayerHost, state, catalog, controller)
}

pub fn copy_values_from_object(state: &State, catalog: &Catalog, model_ref: ObjectRef) -> Result<Option<CopyValues>, Error> {
    np_rules_layers::copy_values_from_object(&RuntimeLayerHost, state, catalog, model_ref)
}

pub fn count_controlled_distinct_basic_land_types(state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i64>, Error> {
    np_rules_layers::count_controlled_distinct_basic_land_types(&RuntimeLayerHost, state, catalog, controller)
}

pub fn count_controlled_type(state: &State, catalog: &Catalog, controller: SeatId, card_type: CardType) -> Result<i32, Error> {
    np_rules_layers::count_controlled_type(&RuntimeLayerHost, state, catalog, controller, card_type)
}

pub fn count_devotion(state: &State, catalog: &Catalog, controller: SeatId, colors: &[ManaColor]) -> Result<Option<i64>, Error> {
    np_rules_layers::count_devotion(&RuntimeLayerHost, state, catalog, controller, colors)
}

pub fn count_graveyard_distinct_types(state: &State, catalog: &Catalog, owner: SeatId) -> Result<Option<i64>, Error> {
    np_rules_layers::count_graveyard_distinct_types(&RuntimeLayerHost, state, catalog, owner)
}

pub fn count_zone_objects(state: &State, catalog: &Catalog, seat: Option<SeatId>, zone: Zone, predicate: &ObjectPredicate, context: MatchContext, stage: ReadStage) -> Result<Option<i64>, Error> {
    np_rules_layers::count_zone_objects(&RuntimeLayerHost, state, catalog, seat, zone, predicate, context, stage)
}

pub fn current_characteristics(state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
    np_rules_layers::current_characteristics(&RuntimeLayerHost, state, catalog, target)
}

pub fn current_creature_counts(state: &State, catalog: &Catalog) -> Result<BTreeMap<SeatId, i64>, Error> {
    np_rules_layers::current_creature_counts(&RuntimeLayerHost, state, catalog)
}

pub fn current_fixed_mana_cost(state: &State, catalog: &Catalog, card: &Card) -> Result<Option<np_rules_state_data::artifacts::ManaCost>, Error> {
    np_rules_layers::current_fixed_mana_cost(&RuntimeLayerHost, state, catalog, card)
}

pub fn current_turn_events<'s>(state: &'s State) -> Result<Vec<&'s Event>, Error> {
    np_rules_layers::current_turn_events(&RuntimeLayerHost, state)
}

pub fn distinct_attackers_this_turn(state: &State, controller: Option<SeatId>) -> Result<usize, Error> {
    np_rules_layers::distinct_attackers_this_turn(&RuntimeLayerHost, state, controller)
}

pub fn effective_creature(state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<EffectiveCreature>, Error> {
    np_rules_layers::effective_creature(&RuntimeLayerHost, state, catalog, target)
}

pub fn expired_soulbond_pairs(read: &CharacteristicRead<'_>) -> Result<Vec<SoulbondPair>, Error> {
    np_rules_layers::expired_soulbond_pairs(&read.inner)
}

pub fn grant_throne_hexproof(state: &mut State, catalog: &Catalog, target: ObjectRef, player: SeatId) -> Result<(), Error> {
    np_rules_layers::grant_throne_hexproof(&RuntimeLayerHost, state, catalog, target, player)
}

pub fn granted_as_unblocked(read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<bool, Error> {
    np_rules_layers::granted_as_unblocked(&read.inner, source)
}

pub fn hand_limit(state: &State, catalog: &Catalog, seat: SeatId) -> Result<HandLimit, Error> {
    np_rules_layers::hand_limit(&RuntimeLayerHost, state, catalog, seat)
}

pub fn has_active_activated_tap_ability(read: &CharacteristicRead<'_>, source: ObjectRef, facts: &CharacteristicFacts) -> Result<bool, Error> {
    np_rules_layers::has_active_activated_tap_ability(&read.inner, source, facts)
}

pub fn install_reanimated_form(state: &mut State, catalog: &Catalog, object: ObjectRef, form: np_rules_state_data::artifacts::instruction::ReanimatedForm) -> Result<(), Error> {
    np_rules_layers::install_reanimated_form(&RuntimeLayerHost, state, catalog, object, form)
}

pub fn install_suspend_creature_haste(state: &mut State, catalog: &Catalog, receipt: np_rules_state_data::events::EventId) -> Result<(), Error> {
    np_rules_layers::install_suspend_creature_haste(&RuntimeLayerHost, state, catalog, receipt)
}

pub fn live_soulbond_partner(read: &CharacteristicRead<'_>, object: ObjectRef) -> Result<Option<ObjectRef>, Error> {
    np_rules_layers::live_soulbond_partner(&read.inner, object)
}

pub fn match_outcome_prohibited(read: &CharacteristicRead<'_>, seat: SeatId, winning: bool) -> Result<bool, Error> {
    np_rules_layers::match_outcome_prohibited(&read.inner, seat, winning)
}

pub fn object_exceeds_reference_stats(state: &State, catalog: &Catalog, reference: ObjectRef, candidate: ObjectRef) -> Result<Option<bool>, Error> {
    np_rules_layers::object_exceeds_reference_stats(&RuntimeLayerHost, state, catalog, reference, candidate)
}

pub fn owned_creature_flash(state: &State, catalog: &Catalog, card: &Card) -> Result<bool, Error> {
    np_rules_layers::owned_creature_flash(&RuntimeLayerHost, state, catalog, card)
}

pub fn plan_departed_phasing_ready(state: &State, seats: &[SeatId]) -> Result<Vec<PhaseStatusUpdate>, Error> {
    np_rules_layers::plan_departed_phasing_ready(&RuntimeLayerHost, state, seats)
}

pub fn plan_departure_phase_in(state: &State, departures: &[ObjectRef]) -> Result<Vec<PhaseStatusUpdate>, Error> {
    np_rules_layers::plan_departure_phase_in(&RuntimeLayerHost, state, departures)
}

pub fn plan_phase_in(state: &State, requested: &[ObjectRef]) -> Result<Vec<PhaseStatusUpdate>, Error> {
    np_rules_layers::plan_phase_in(&RuntimeLayerHost, state, requested)
}

pub fn plan_phase_out(state: &State, roots: &[ObjectRef], requested: PhaseReturn) -> Result<Vec<PhaseStatusUpdate>, Error> {
    np_rules_layers::plan_phase_out(&RuntimeLayerHost, state, roots, requested)
}

pub fn plan_untap_phasing(state: &State, catalog: &Catalog, active: SeatId) -> Result<Vec<PhaseStatusUpdate>, Error> {
    np_rules_layers::plan_untap_phasing(&RuntimeLayerHost, state, catalog, active)
}

pub fn player_has_protection_from_opponents(read: &CharacteristicRead<'_>, player: SeatId) -> Result<bool, Error> {
    np_rules_layers::player_has_protection_from_opponents(&read.inner, player)
}

pub fn players_attacked_by_source(state: &State, source: ObjectRef) -> Result<std::collections::BTreeSet<np_rules_state_data::state::SeatId>, Error> {
    np_rules_layers::players_attacked_by_source(&RuntimeLayerHost, state, source)
}

pub fn prepare_soulbond(read: &CharacteristicRead<'_>, first: ObjectRef, second: ObjectRef, controller: SeatId) -> Result<PreparedSoulbond, Error> {
    np_rules_layers::prepare_soulbond(&read.inner, first, second, controller)
}

pub fn prospective_disguise_facts(state: &State, catalog: &Catalog, subject: CastingSubject) -> Result<CharacteristicFacts, Error> {
    np_rules_layers::prospective_disguise_facts(&RuntimeLayerHost, state, catalog, subject)
}

pub fn public_condition_holds(state: &State, catalog: &Catalog, condition: &PublicCondition, context: MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
    np_rules_layers::public_condition_holds(&RuntimeLayerHost, state, catalog, condition, context, recipient)
}

pub fn public_effect_condition_holds(state: &State, catalog: &Catalog, condition: &PublicCondition, context: MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
    np_rules_layers::public_effect_condition_holds(&RuntimeLayerHost, state, catalog, condition, context, recipient)
}

pub fn quantity_stat_deltas(state: &State, catalog: &Catalog, modifier: &QuantityModifier, context: MatchContext) -> Result<Option<(i32, i32)>, Error> {
    np_rules_layers::quantity_stat_deltas(&RuntimeLayerHost, state, catalog, modifier, context)
}

pub fn read_quantity(state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i32>, Error> {
    np_rules_layers::read_quantity(&RuntimeLayerHost, state, catalog, quantity, context, stage)
}

pub fn read_quantity_wide(state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i64>, Error> {
    np_rules_layers::read_quantity_wide(&RuntimeLayerHost, state, catalog, quantity, context, stage)
}

pub fn read_source_stat(state: &State, catalog: &Catalog, source: ObjectRef, characteristic: EffectiveStat) -> Result<Option<i32>, Error> {
    np_rules_layers::read_source_stat(&RuntimeLayerHost, state, catalog, source, characteristic)
}

pub fn read_target_stat(state: &State, catalog: &Catalog, target: ObjectRef, characteristic: EffectiveStat) -> Result<Option<i32>, Error> {
    np_rules_layers::read_target_stat(&RuntimeLayerHost, state, catalog, target, characteristic)
}

pub fn reduce_extended<'a>(frame: &CharacteristicRead<'a>, predicate: &ObjectPredicate, reduction: ExtendedReduction, context: MatchContext, stage: ReadStage, members: impl Iterator<Item = Result<Option<&'a Card>, Error>>) -> Result<i64, Error> {
    np_rules_layers::reduce_extended(&RuntimeLayerHost, &frame.inner, predicate, reduction, context, stage, members)
}

pub fn remove_keywords_until_end_of_turn_set(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], keywords: Vec<Keyword>) -> Result<(), Error> {
    np_rules_layers::remove_keywords_until_end_of_turn_set(&RuntimeLayerHost, state, catalog, recipients, keywords)
}

pub fn resolve_linked_exile_stats(state: &State, catalog: &Catalog, source: ObjectRef, scope: LinkedExileModifierScope) -> Result<(i32, i32), Error> {
    np_rules_layers::resolve_linked_exile_stats(&RuntimeLayerHost, state, catalog, source, scope)
}

pub fn resolve_linked_exile_subtypes(state: &State, catalog: &Catalog, source: ObjectRef) -> Result<Vec<String>, Error> {
    np_rules_layers::resolve_linked_exile_subtypes(&RuntimeLayerHost, state, catalog, source)
}

pub fn retains_ability_granted_at(state: &State, catalog: &Catalog, source: ObjectRef, timestamp: u64) -> Result<bool, Error> {
    np_rules_layers::retains_ability_granted_at(&RuntimeLayerHost, state, catalog, source, timestamp)
}

pub fn set_base_characteristic_persistent(state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>) -> Result<bool, Error> {
    np_rules_layers::set_base_characteristic_persistent(&RuntimeLayerHost, state, catalog, target, base_power, base_toughness)
}

pub fn set_base_pt_persistent(state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: i32, base_toughness: i32) -> Result<bool, Error> {
    np_rules_layers::set_base_pt_persistent(&RuntimeLayerHost, state, catalog, target, base_power, base_toughness)
}

pub fn set_base_pt_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: i32, base_toughness: i32) -> Result<bool, Error> {
    np_rules_layers::set_base_pt_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, base_power, base_toughness)
}

pub fn set_basic_land_type_for_duration(state:&mut State, catalog:&Catalog, recipients:&[ObjectRef], basic_land_type:BasicLandType, duration:Duration) -> Result<bool,Error> {
    np_rules_layers::set_basic_land_type_for_duration(&RuntimeLayerHost, state, catalog, recipients, basic_land_type, duration)
}

pub fn set_basic_land_type_until_end_of_turn(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], basic_land_type: BasicLandType) -> Result<bool, Error> {
    np_rules_layers::set_basic_land_type_until_end_of_turn(&RuntimeLayerHost, state, catalog, recipients, basic_land_type)
}

pub fn set_basic_land_type_while_bound(state: &mut State, catalog: &Catalog, target: ObjectRef, source: ObjectRef, basic: BasicLandType, requires_presence: bool) -> Result<bool, Error> {
    np_rules_layers::set_basic_land_type_while_bound(&RuntimeLayerHost, state, catalog, target, source, basic, requires_presence)
}

pub fn set_controller_creature_bases_to_hand_size(state: &mut State, catalog: &Catalog, controller: np_rules_state_data::state::SeatId) -> Result<bool, Error> {
    np_rules_layers::set_controller_creature_bases_to_hand_size(&RuntimeLayerHost, state, catalog, controller)
}

pub fn set_creature_type_until_end_of_turn(state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], creature_type: String) -> Result<bool, Error> {
    np_rules_layers::set_creature_type_until_end_of_turn(&RuntimeLayerHost, state, catalog, recipients, creature_type)
}

pub fn set_source_characteristics_for_duration(state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration) -> Result<bool, Error> {
    np_rules_layers::set_source_characteristics_for_duration(&RuntimeLayerHost, state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
}

pub fn set_source_characteristics_until_end_of_turn(state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool) -> Result<bool, Error> {
    np_rules_layers::set_source_characteristics_until_end_of_turn(&RuntimeLayerHost, state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities)
}

pub fn set_source_characteristics_with_protection(state: &mut State, catalog: &Catalog, target: ObjectRef, protection_color: Option<ManaColor>, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration) -> Result<bool, Error> {
    np_rules_layers::set_source_characteristics_with_protection(&RuntimeLayerHost, state, catalog, target, protection_color, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
}

pub fn set_stack_spell_color(state: &mut State, catalog: &Catalog, source: ObjectRef, colors: Vec<ManaColor>) -> Result<(), Error> {
    np_rules_layers::set_stack_spell_color(&RuntimeLayerHost, state, catalog, source, colors)
}

pub fn soulbond_candidates(read: &CharacteristicRead<'_>, source: ObjectRef, controller: SeatId, entered: Option<ObjectRef>) -> Result<Vec<ObjectRef>, Error> {
    np_rules_layers::soulbond_candidates(&read.inner, source, controller, entered)
}

pub fn suppress_source_damage_rule(state: &mut State, catalog: &Catalog, source: ObjectRef, id: String, announcement: np_rules_state_data::events::EventId) -> Result<bool, Error> {
    np_rules_layers::suppress_source_damage_rule(&RuntimeLayerHost, state, catalog, source, id, announcement)
}

pub fn unique_player_maximum(state: &State, catalog: &Catalog, metric: &PlayerMaximumMetric) -> Result<Option<SeatId>, Error> {
    np_rules_layers::unique_player_maximum(&RuntimeLayerHost, state, catalog, metric)
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), Error> {
    np_rules_layers::validate_journal(&RuntimeLayerHost, state, catalog)
}

pub fn validate_soulbond_book(read: &CharacteristicRead<'_>) -> Result<(), Error> {
    np_rules_layers::validate_soulbond_book(&read.inner)
}
