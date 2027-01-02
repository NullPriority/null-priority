//! Internal layers forwarding shim delegating directly to `np-rules-layers`
//! via [`crate::EffectsFlowCallbacks::layer_host`].

#![allow(unused_imports, dead_code, clippy::all)]

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::quantity::{EffectiveStat, PublicCondition, QueryQuantity};
use np_card_program::artifacts::{CardDefinition, CardType, Keyword, ManaColor, ObjectPredicate};
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::combat_spec::DeclarationRestriction;
use np_card_program::layer_spec::{Duration, Modifier};
use np_rules_layers::CharacteristicFacts;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{Card, ObjectRef, SeatId, StackId, State};
use np_rules_state_data::artifacts::CardId;
use np_rules_state_data::wire::Error;

pub(crate) use np_rules_layers::{matches, matches_with_state, select_battlefield, CharacteristicRead, MatchContext, ReadStage, ActiveAbilities, CopyValues, TextBoxSnapshot, PermanentStatusChange};

pub(crate) fn mana_value_of(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<u32>, Error> {
    np_rules_layers::predicates::mana_value_of(cb.layer_host(), state, catalog, target)
}

pub(crate) fn active_granted_abilities(read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<np_rules_state_data::artifacts::continuous::GrantedAbility>, Error> {
    np_rules_layers::active_granted_abilities(read, source)
}

pub(crate) fn active_source_abilities<'a>(read: &CharacteristicRead<'a>, source: ObjectRef) -> Result<Option<ActiveAbilities<'a>>, Error> {
    np_rules_layers::active_source_abilities(read, source)
}

pub(crate) fn add_card_types_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, types: Vec<CardType>) -> Result<bool, Error> {
    np_rules_layers::add_card_types_until_end_of_turn(cb.layer_host(), state, catalog, target, types)
}

pub(crate) fn add_copy_values_for_duration(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], values: CopyValues, duration: Duration) -> Result<bool, Error> {
    np_rules_layers::add_copy_values_for_duration(cb.layer_host(), state, catalog, recipients, values, duration)
}

pub(crate) fn add_creature_subtype_persistent(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, subtype: String) -> Result<bool, Error> {
    np_rules_layers::add_creature_subtype_persistent(cb.layer_host(), state, catalog, target, subtype)
}

pub(crate) fn add_creature_subtype_set_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], set: np_rules_state_data::artifacts::instruction::CreatureSubtypeSet, delta: Option<[i32; 2]>) -> Result<bool, Error> {
    np_rules_layers::add_creature_subtype_set_until_end_of_turn(cb.layer_host(), state, catalog, recipients, set, delta)
}

pub(crate) fn add_declaration_restriction_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, rule: DeclarationRestriction) -> Result<(), Error> {
    np_rules_layers::add_declaration_restriction_until_end_of_turn(cb.layer_host(), state, catalog, target, rule)
}

pub(crate) fn add_modifier_through_next_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], controller: SeatId, modifier: Modifier) -> Result<bool, Error> {
    np_rules_layers::add_modifier_through_next_turn(cb.layer_host(), state, catalog, recipients, controller, modifier)
}

pub(crate) fn add_permanent_color_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state:&mut State, catalog:&Catalog, target:ObjectRef, color:ManaColor) -> Result<(),Error> {
    np_rules_layers::add_permanent_color_until_end_of_turn(cb.layer_host(), state, catalog, target, color)
}

pub(crate) fn add_subtypes_and_modifier_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, added_subtypes: Vec<String>, modifier: Option<Modifier>) -> Result<(), Error> {
    np_rules_layers::add_subtypes_and_modifier_until_end_of_turn(cb.layer_host(), state, catalog, target, added_subtypes, modifier)
}

pub(crate) fn add_switch_pt_for_duration(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], duration: Duration) -> Result<bool, Error> {
    np_rules_layers::add_switch_pt_for_duration(cb.layer_host(), state, catalog, recipients, duration)
}

pub(crate) fn add_until_controller_next_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, controller: SeatId, change: np_rules_state_data::artifacts::instruction::NextTurnCreatureChange) -> Result<(), Error> {
    np_rules_layers::add_until_controller_next_turn(cb.layer_host(), state, catalog, target, controller, change)
}

pub(crate) fn add_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, modifier: Modifier) -> Result<(), Error> {
    np_rules_layers::add_until_end_of_turn(cb.layer_host(), state, catalog, target, modifier)
}

pub(crate) fn add_until_end_of_turn_set(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], modifier: Modifier) -> Result<(), Error> {
    np_rules_layers::add_until_end_of_turn_set(cb.layer_host(), state, catalog, recipients, modifier)
}

pub(crate) fn add_while_source_tapped(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, source: ObjectRef, target: ObjectRef, modifier: Modifier) -> Result<bool, Error> {
    np_rules_layers::add_while_source_tapped(cb.layer_host(), state, catalog, source, target, modifier)
}

pub(crate) fn add_while_source_tapped_set(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, source: ObjectRef, recipients: &[ObjectRef], modifier: Modifier) -> Result<bool, Error> {
    np_rules_layers::add_while_source_tapped_set(cb.layer_host(), state, catalog, source, recipients, modifier)
}

pub(crate) fn add_zone_object_keywords(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, keywords: Vec<Keyword>) -> Result<(), Error> {
    np_rules_layers::add_zone_object_keywords(cb.layer_host(), state, catalog, target, keywords)
}

pub(crate) fn component_ability_active(cb: &impl crate::EffectsFlowCallbacks, state: &State, card: &Card, owner: &CardDefinition, ability_id: &str) -> bool {
    np_rules_layers::component_ability_active(cb.layer_host(), state, card, owner, ability_id)
}

pub(crate) fn count_controlled_distinct_basic_land_types(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i64>, Error> {
    np_rules_layers::count_controlled_distinct_basic_land_types(cb.layer_host(), state, catalog, controller)
}

pub(crate) fn count_controlled_type(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, controller: SeatId, card_type: CardType) -> Result<i32, Error> {
    np_rules_layers::count_controlled_type(cb.layer_host(), state, catalog, controller, card_type)
}

pub(crate) fn current_characteristics(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
    np_rules_layers::current_characteristics(cb.layer_host(), state, catalog, target)
}

pub(crate) fn grant_throne_hexproof(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, player: SeatId) -> Result<(), Error> {
    np_rules_layers::grant_throne_hexproof(cb.layer_host(), state, catalog, target, player)
}


pub(crate) fn match_outcome_prohibited(read: &CharacteristicRead<'_>, seat: SeatId, winning: bool) -> Result<bool, Error> {
    np_rules_layers::match_outcome_prohibited(read, seat, winning)
}


pub(crate) fn public_condition_holds(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, condition: &PublicCondition, context: MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
    np_rules_layers::public_condition_holds(cb.layer_host(), state, catalog, condition, context, recipient)
}

pub(crate) fn read_quantity(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i32>, Error> {
    np_rules_layers::read_quantity(cb.layer_host(), state, catalog, quantity, context, stage)
}

pub(crate) fn read_source_stat(cb: &impl crate::EffectsFlowCallbacks, state: &State, catalog: &Catalog, source: ObjectRef, characteristic: EffectiveStat) -> Result<Option<i32>, Error> {
    np_rules_layers::read_source_stat(cb.layer_host(), state, catalog, source, characteristic)
}


pub(crate) fn set_base_characteristic_persistent(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>) -> Result<bool, Error> {
    np_rules_layers::set_base_characteristic_persistent(cb.layer_host(), state, catalog, target, base_power, base_toughness)
}

pub(crate) fn set_basic_land_type_for_duration(cb: &impl crate::EffectsFlowCallbacks, state:&mut State, catalog:&Catalog, recipients:&[ObjectRef], basic_land_type:BasicLandType, duration:Duration) -> Result<bool,Error> {
    np_rules_layers::set_basic_land_type_for_duration(cb.layer_host(), state, catalog, recipients, basic_land_type, duration)
}

pub(crate) fn set_basic_land_type_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], basic_land_type: BasicLandType) -> Result<bool, Error> {
    np_rules_layers::set_basic_land_type_until_end_of_turn(cb.layer_host(), state, catalog, recipients, basic_land_type)
}

pub(crate) fn set_basic_land_type_while_bound(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, source: ObjectRef, basic: BasicLandType, requires_presence: bool) -> Result<bool, Error> {
    np_rules_layers::set_basic_land_type_while_bound(cb.layer_host(), state, catalog, target, source, basic, requires_presence)
}

pub(crate) fn set_controller_creature_bases_to_hand_size(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, controller: np_rules_state_data::state::SeatId) -> Result<bool, Error> {
    np_rules_layers::set_controller_creature_bases_to_hand_size(cb.layer_host(), state, catalog, controller)
}

pub(crate) fn set_creature_type_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, recipients: &[ObjectRef], creature_type: String) -> Result<bool, Error> {
    np_rules_layers::set_creature_type_until_end_of_turn(cb.layer_host(), state, catalog, recipients, creature_type)
}

pub(crate) fn set_source_characteristics_for_duration(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration) -> Result<bool, Error> {
    np_rules_layers::set_source_characteristics_for_duration(cb.layer_host(), state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
}

pub(crate) fn set_source_characteristics_until_end_of_turn(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool) -> Result<bool, Error> {
    np_rules_layers::set_source_characteristics_until_end_of_turn(cb.layer_host(), state, catalog, target, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities)
}

pub(crate) fn set_source_characteristics_with_protection(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, target: ObjectRef, protection_color: Option<ManaColor>, base_power: Option<i32>, base_toughness: Option<i32>, card_types: Option<Vec<CardType>>, colors: Option<Vec<ManaColor>>, subtypes: Option<Vec<String>>, keywords: Vec<Keyword>, retain_types: bool, retain_creature_subtypes: bool, remove_all_abilities: bool, duration: Duration) -> Result<bool, Error> {
    np_rules_layers::set_source_characteristics_with_protection(cb.layer_host(), state, catalog, target, protection_color, base_power, base_toughness, card_types, colors, subtypes, keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration)
}

pub(crate) fn set_stack_spell_color(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, source: ObjectRef, colors: Vec<ManaColor>) -> Result<(), Error> {
    np_rules_layers::set_stack_spell_color(cb.layer_host(), state, catalog, source, colors)
}

pub(crate) fn suppress_source_damage_rule(cb: &impl crate::EffectsFlowCallbacks, state: &mut State, catalog: &Catalog, source: ObjectRef, id: String, announcement: np_rules_state_data::events::EventId) -> Result<bool, Error> {
    np_rules_layers::suppress_source_damage_rule(cb.layer_host(), state, catalog, source, id, announcement)
}
