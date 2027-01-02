//! Thin forwarding shims delegating `crate::game::effects::<mod>::*`
//! to `np-rules-effects-{private,library,core,zones,permanents,rules}`
//! and `np-rules-effects-runtime`.
#![allow(unused_imports, dead_code, ambiguous_glob_reexports, clippy::all)]

mod shim_prelude {
    pub(super) use np_card_program::artifacts::*;
    pub(super) use np_card_program::artifacts::action_targets::*;
    pub(super) use np_card_program::artifacts::continuous::*;
    pub(super) use np_card_program::artifacts::cost::*;
    pub(super) use np_card_program::artifacts::effect_operands::*;
    pub(super) use np_card_program::artifacts::instruction::*;
    pub(super) use np_card_program::artifacts::instruction_path::*;
    pub(super) use np_card_program::artifacts::library::*;
    pub(super) use np_card_program::artifacts::quantity::*;
    pub(super) use np_card_program::artifacts::recipient::*;
    pub(super) use np_card_program::artifacts::token_die::*;
    pub(super) use np_card_program::combat_spec::*;
    pub(super) use np_card_program::layer_spec::*;
    pub(super) use np_rules_state_data::actions::*;
    pub(super) use np_rules_state_data::combat::*;
    pub(super) use np_rules_state_data::effects::*;
    pub(super) use np_rules_state_data::effects::basic_land_type::*;
    pub(super) use np_rules_state_data::effects::choose_mana::*;
    pub(super) use np_rules_state_data::effects::choose_option::*;
    pub(super) use np_rules_state_data::effects::choose_untap_lands::*;
    pub(super) use np_rules_state_data::effects::controlled_attachment_set::*;
    pub(super) use np_rules_state_data::effects::copy_retarget::*;
    pub(super) use np_rules_state_data::effects::counter_kind_choice::*;
    pub(super) use np_rules_state_data::effects::counter_placement::*;
    pub(super) use np_rules_state_data::effects::creature_type::*;
    pub(super) use np_rules_state_data::effects::discover::*;
    pub(super) use np_rules_state_data::effects::dungeon::*;
    pub(super) use np_rules_state_data::effects::exploit::*;
    pub(super) use np_rules_state_data::effects::library::*;
    pub(super) use np_rules_state_data::effects::proliferate::*;
    pub(super) use np_rules_state_data::effects::reveal_colored_hand::*;
    pub(super) use np_rules_state_data::effects::soulbond::*;
    pub(super) use np_rules_state_data::effects::tempt::*;
    pub(super) use np_rules_state_data::effects::time_travel::*;
    pub(super) use np_rules_state_data::events::*;
    pub(super) use np_rules_state_data::events;
    pub(super) use np_rules_state_data::layers::*;
    pub(super) use np_rules_state_data::scheduler::*;
    pub(super) use np_rules_state_data::state::*;
    pub(super) use np_rules_state_data::wire::*;
    pub(super) use std::collections::BTreeMap;
}

pub(crate) mod action_permission_rules {
    use super::shim_prelude::*;
    pub use np_rules_effects_permissions::action_permission_rules::*;
    pub fn can_play_forest_from_own_graveyard(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, candidate: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::can_play_forest_from_own_graveyard(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, actor, candidate)
    }
    pub fn can_activate_controlled_creature_as_haste(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::can_activate_controlled_creature_as_haste(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, actor)
    }
    pub fn controlled_planeswalker_loyalty_cap(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::controlled_planeswalker_loyalty_cap(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, actor)
    }
    pub fn source_has_self_loyalty_instant(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::source_has_self_loyalty_instant(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, source)
    }
    pub fn has_battlefield_top_library_land_action_permission(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::has_battlefield_top_library_land_action_permission(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, actor)
    }
    pub fn has_battlefield_top_library_spell_permission(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, face: CardFaceRef<'_>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::action_permission_rules::has_battlefield_top_library_spell_permission(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, actor, face)
    }
}
pub(crate) mod admission {
    pub use np_rules_effects_core::admission::*;
}
pub(crate) mod airbend {
    pub use np_rules_effects_zones::airbend::*;
}
pub(crate) mod amounts {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::amounts::*;
    pub fn magnitude(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, expr: &np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_core::amounts::magnitude(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, expr)
    }
    pub mod recipient_receipts {
    pub use np_rules_effects_core::amounts::recipient_receipts::*;
    }
}
pub(crate) mod attached_permanent {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::attached_permanent::*;
    pub fn resolve_attached_permanent(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, required_types: &[np_card_program::artifacts::CardType], required_color: Option<np_card_program::artifacts::ManaColor>) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::resolve_attached_permanent(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, source, required_types, required_color)
    }
    pub fn prepare_enchanted_fight(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: Option<u8>) -> Result<Vec<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::attached_permanent::prepare_enchanted_fight(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, slot)
    }
}
pub(crate) mod attack_milestone {
    pub use np_rules_effects_rules::attack_milestone::*;
}
pub(crate) mod attack_modifiers {
    pub use np_rules_effects_permanents::attack_modifiers::*;
}
pub(crate) mod basic_land_type {
    pub use np_rules_effects_permanents::basic_land_type::*;
}
pub(crate) mod batch {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::batch::*;
    pub fn destruction_event_proposals(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, batch: &DestructionBatch, cause: Option<np_rules_state_data::events::EventId>) -> Result<Vec<events::DestructionProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::destruction_event_proposals(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, batch, cause)
    }
    pub fn bound_player(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, recipient: &np_card_program::artifacts::RecipientRef) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::batch::bound_player(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, recipient)
    }
    pub mod allocated {
    pub use np_rules_effects_core::batch::allocated::*;
    }
    pub mod canonical {
    pub use np_rules_effects_core::batch::canonical::*;
    }
}
pub(crate) mod bindings {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::bindings::*;
    pub fn bound_object_controller(state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, object: np_rules_state_data::state::ObjectRef) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::bound_object_controller(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, entry, object)
    }
    pub fn legal_target_object(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::legal_target_object(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, slot)
    }
    pub fn source_facts(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::events::DamageSource>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::source_facts(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry)
    }
    pub fn declared_attack_defending_player(state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::bindings::declared_attack_defending_player(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, entry)
    }
}
pub(crate) mod bounded_hand_cast {
    pub use np_rules_effects_permissions::bounded_hand_cast::*;
    pub mod bounds {
    pub use np_rules_effects_permissions::bounded_hand_cast::bounds::*;
    }
}
pub(crate) mod cases {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::cases::*;
    pub fn solve_condition_holds(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, controller: np_rules_state_data::state::SeatId, condition: CaseSolveCondition) -> Result<bool, np_rules_state_data::events::EventError> {
        np_rules_effects_core::cases::solve_condition_holds(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, source, controller, condition)
    }
}
pub(crate) mod cast_permissions {
    pub use np_rules_effects_permissions::cast_permissions::*;
}
pub(crate) mod cast_targeted_graveyard {
    pub use np_rules_effects_permissions::cast_targeted_graveyard::*;
}
pub(crate) mod champion {
    use super::shim_prelude::*;
    use np_rules_effects_zones::EffectProgress;
    pub use np_rules_effects_zones::champion::*;
    pub fn start_move(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, pair: ChampionPairKey, request: &ChampionRequest, selected: Option<np_rules_state_data::state::ObjectRef>) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::champion::start_move(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, pair, request, selected).map(crate::game::effects::host_zones::to_rt_effect_progress)
    }
    pub fn validate_move(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate, selected: Option<np_rules_state_data::state::ObjectRef>, continuation: &np_rules_state_data::events::ZoneContinuation) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::champion::validate_move(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, predicate, selected, continuation)
    }
}
pub(crate) mod choose_graveyard_return {
    use super::shim_prelude::*;
    pub use np_rules_effects_zones::choose_graveyard_return::*;
    pub fn validate_exile_choice_zone(state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, spec: &ChooseGraveyardReturnSpec, continuation: &np_rules_state_data::events::ZoneContinuation) -> Result<Option<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_graveyard_return::validate_exile_choice_zone(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, entry, spec, continuation)
    }
    pub fn commit_selected_zone(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, spec: &ChooseGraveyardReturnSpec, draft: np_rules_effects_zones::host::ZoneDraft, exile_subject: Option<np_rules_state_data::state::ObjectRef>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_graveyard_return::commit_selected_zone(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, spec, draft, exile_subject)
    }
}
pub(crate) mod choose_mana {
    use super::shim_prelude::*;
    use np_rules_effects_zones::EffectProgress;
    pub use np_rules_effects_zones::choose_mana::*;
    pub fn optional_islands_request(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<ChooseManaRequest>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_mana::optional_islands_request(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry)
    }
    pub fn resume(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: ChooseManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_mana::resume(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, request, selection).map(crate::game::effects::host_zones::to_rt_effect_progress)
    }
}
pub(crate) mod choose_option {
    use super::shim_prelude::*;
    use np_rules_effects_zones::EffectProgress;
    use np_rules_effects_zones::host::*;
    pub use np_rules_effects_zones::choose_option::*;
    pub fn collective_proposals(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Vec<np_rules_state_data::events::damage::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::collective_proposals(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, path)
    }
    pub fn finish_collective(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, progress: np_rules_effects_zones::host::DamageProgress) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::choose_option::finish_collective(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, path, progress).map(crate::game::effects::host_zones::to_rt_effect_progress)
    }
}
pub(crate) mod choose_untap_lands {
    pub use np_rules_effects_permanents::choose_untap_lands::*;
}
pub(crate) mod cipher {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::cipher::*;
    pub fn valid_encoding(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, link: ExileLink) -> bool {
        np_rules_effects_rules::cipher::valid_encoding(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, link)
    }
    pub fn validate_trigger(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, trigger: &Trigger) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_rules::cipher::validate_trigger(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, trigger)
    }
    pub fn disclosed_origin(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::cipher::disclosed_origin(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, source)
    }
    pub fn valid_child(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, announcement: np_rules_state_data::events::EventId, parent: np_rules_state_data::state::StackId, actor: np_rules_state_data::state::SeatId, link: ExileLink, damage: np_rules_state_data::events::EventId, transient: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::cipher::valid_child(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, announcement, parent, actor, link, damage, transient)
    }
    pub fn authorizes_copy_cast_move(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, proposal: &np_rules_state_data::events::ZoneProposal, creation: np_rules_state_data::events::EventId) -> bool {
        np_rules_effects_rules::cipher::authorizes_copy_cast_move(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, proposal, creation)
    }
}
pub(crate) mod clash {
    pub use np_rules_effects_library::clash::*;
}
pub(crate) mod committed_sacrifice {
    pub use np_rules_effects_zones::committed_sacrifice::*;
}
pub(crate) mod conditional_counter {
    use super::shim_prelude::*;
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::conditional_counter::*;
    pub fn dynamic_amount(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, slot: usize, amount: &np_card_program::artifacts::quantity::AmountExpr) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::conditional_counter::dynamic_amount(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, slot, amount)
    }
    pub fn resume_result(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection, result: &np_card_program::artifacts::instruction::CounterPaymentResult) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::conditional_counter::resume_result(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, request, selection, result).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
    pub fn resume(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::conditional_counter::resume(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, request, selection).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
}
pub(crate) mod conditional_destruction {
    pub use np_rules_effects_zones::conditional_destruction::*;
}
pub(crate) mod conditional_zone_moves {
    use super::shim_prelude::*;
    use np_rules_effects_zones::EffectProgress;
    pub use np_rules_effects_zones::conditional_zone_moves::*;
    pub fn finish_reanimate_damage(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, progress: np_rules_effects_zones::host::DamageProgress, targets: Vec<np_rules_state_data::state::ObjectRef>, path: np_card_program::artifacts::instruction_path::InstructionPath) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::conditional_zone_moves::finish_reanimate_damage(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, progress, targets, path).map(crate::game::effects::host_zones::to_rt_effect_progress)
    }
}
pub(crate) mod connive {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::connive::*;
    pub fn publish(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, subject: np_rules_state_data::state::ObjectRef, actor: np_rules_state_data::state::SeatId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::connive::publish(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, subject, actor)
    }
}
pub(crate) mod controlled_attachment_set {
    pub use np_rules_effects_permanents::controlled_attachment_set::*;
}
pub(crate) mod copy_retarget {
    pub use np_rules_effects_permanents::copy_retarget::*;
}
pub(crate) mod copy_transform {
    pub use np_rules_effects_permanents::copy_transform::*;
}
pub(crate) mod counter_followup {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::counter_followup::*;
    pub fn authorize_context_stack_counter_target(state: &np_rules_state_data::state::State, resolving: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::StackId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::counter_followup::authorize_context_stack_counter_target(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, resolving, target)
    }
}
pub(crate) mod counter_kind_choice {
    pub use np_rules_effects_permanents::counter_kind_choice::*;
}
pub(crate) mod counter_placement {
    pub use np_rules_effects_permanents::counter_placement::*;
}
pub(crate) mod creature_modifiers {
    pub use np_rules_effects_permanents::creature_modifiers::*;
}
pub(crate) mod creature_type {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::creature_type::*;
    pub fn controlled_creatures_of_type(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId, subtype: &str) -> Result<u32, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::creature_type::controlled_creatures_of_type(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, controller, subtype)
    }
}
pub(crate) mod cumulative_upkeep {
    use super::shim_prelude::*;
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::cumulative_upkeep::*;
    pub fn resume(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::cumulative_upkeep::resume(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, request, selection).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
    pub mod units {
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::cumulative_upkeep::units::*;
    }
}
pub(crate) mod damage_recipient_tokens {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::damage_recipient_tokens::*;
    pub fn capture_departing_artifacts(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, departing: &[np_rules_state_data::state::SeatId]) -> Result<BTreeMap<np_rules_state_data::state::SeatId, u32>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::damage_recipient_tokens::capture_departing_artifacts(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, departing)
    }
}
pub(crate) mod day_night {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::day_night::*;
    pub fn on_entry(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, object: np_rules_state_data::state::ObjectRef, arrival: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_rules::day_night::on_entry(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, object, arrival)
    }
}
pub(crate) mod death_combat {
    use super::shim_prelude::*;
    pub use np_rules_effects_zones::death_combat::*;
    pub fn own_death_damage_proposals(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Vec<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::death_combat::own_death_damage_proposals(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry)
    }
}
pub(crate) mod death_returns {
    use super::shim_prelude::*;
    pub use np_rules_effects_zones::death_returns::*;
    pub fn aura_sba_host_death(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Option<np_rules_state_data::events::EventId> {
        np_rules_effects_zones::death_returns::aura_sba_host_death(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, source)
    }
}
pub(crate) mod delayed {
    use super::shim_prelude::*;
    pub use np_rules_effects_permissions::delayed::*;
    pub fn schedule_cleanup_for_kind(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId, objects: &[np_rules_state_data::state::ObjectRef], kind: np_rules_effects_permissions::delayed::DelayedCleanupKind, cause: np_rules_state_data::events::EventId, spec: Option<TriggerSpec>) -> Result<ScheduledCleanup, np_rules_state_data::events::EventError> {
        np_rules_effects_permissions::delayed::schedule_cleanup_for_kind(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, controller, objects, kind, cause, spec)
    }
    pub fn schedule_token_cleanup(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId, objects: &[np_rules_state_data::state::ObjectRef], cleanup: TokenCleanup, cause: np_rules_state_data::events::EventId, spec: Option<TriggerSpec>) -> Result<ScheduledCleanup, np_rules_state_data::events::EventError> {
        np_rules_effects_permissions::delayed::schedule_token_cleanup(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, controller, objects, cleanup, cause, spec)
    }
    pub mod arrival_watch {
    pub use np_rules_effects_permissions::delayed::arrival_watch::*;
    }
}
pub(crate) mod delayed_schedule {
    pub use np_rules_effects_permissions::delayed_schedule::*;
}
pub(crate) mod designations {
    use super::shim_prelude::*;
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::designations::*;
    pub fn execute_transform_operation(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target_slot: Option<u8>, ability_timestamp: Option<u64>) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::designations::execute_transform_operation(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, target_slot, ability_timestamp).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
    pub fn reconcile_static_ascend(catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::designations::reconcile_static_ascend(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, catalog, state)
    }
}
pub(crate) mod discard_draw_up_to {
    pub use np_rules_effects_library::discard_draw_up_to::*;
}
pub(crate) mod discard_hands {
    use super::shim_prelude::*;
    use np_rules_effects_library::EffectProgress;
    use np_rules_effects_library::host::*;
    pub use np_rules_effects_library::discard_hands::*;
    pub mod optional {
    use np_rules_effects_library::EffectProgress;
    use np_rules_effects_library::host::*;
    pub use np_rules_effects_library::discard_hands::optional::*;
    pub fn finish_damage(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, progress: np_rules_effects_library::host::DamageProgress) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discard_hands::optional::finish_damage(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, path, progress).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
    }
}
pub(crate) mod discover {
    use super::shim_prelude::*;
    use np_rules_effects_library::EffectProgress;
    pub use np_rules_effects_library::discover::*;
    pub fn shuffle_then_discover(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath, object: np_rules_state_data::state::ObjectRef, owner: np_rules_state_data::state::SeatId, limit: u32) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::discover::shuffle_then_discover(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, path, object, owner, limit).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
    pub fn authorized_exile_hit(state: &np_rules_state_data::state::State, parent: np_rules_state_data::state::StackId, announcement: np_rules_state_data::events::EventId, path: &np_card_program::artifacts::instruction_path::InstructionPath, source: np_rules_state_data::state::ObjectRef, limit: u32) -> Option<np_rules_state_data::state::SeatId> {
        np_rules_effects_library::discover::authorized_exile_hit(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, parent, announcement, path, source, limit)
    }
    pub fn validates_declared_settlement(state: &np_rules_state_data::state::State, parent: np_rules_state_data::state::StackId, source: np_rules_state_data::state::ObjectRef, limit: u32, committed: np_rules_state_data::events::EventId) -> bool {
        np_rules_effects_library::discover::validates_declared_settlement(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, parent, source, limit, committed)
    }
}
pub(crate) mod draws {
    use super::shim_prelude::*;
    use np_rules_effects_library::EffectProgress;
    pub use np_rules_effects_library::draws::*;
    pub fn start(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, seat: np_rules_state_data::state::SeatId, amount: u32) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::start(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, seat, amount).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
    pub fn apnap_plan(state: &np_rules_state_data::state::State, seats: &[np_rules_state_data::state::SeatId], amount: u32) -> Result<Vec<(np_rules_state_data::state::SeatId, u32)>, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::apnap_plan(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, seats, amount)
    }
    pub fn start_many(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, plan: Vec<(np_rules_state_data::state::SeatId, u32)>) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::draws::start_many(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, plan).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
    pub mod public_count {
    use np_rules_effects_library::EffectProgress;
    pub use np_rules_effects_library::draws::public_count::*;
    }
}
pub(crate) mod dungeon {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::dungeon::*;
    pub mod rooms {
    use super::super::shim_prelude::*;
    pub use np_rules_effects_rules::dungeon::rooms::*;
    pub fn ready(catalog: &np_rules_state_data::artifacts::Catalog, state: &np_rules_state_data::state::State, apnap: &[np_rules_state_data::state::SeatId]) -> Result<Vec<(np_rules_state_data::state::SeatId, DungeonVisit, np_rules_state_data::state::ObjectRef)>, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::ready(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, catalog, state, apnap)
    }
    pub fn validate_history(catalog: &np_rules_state_data::artifacts::Catalog, state: &np_rules_state_data::state::State) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::validate_history(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, catalog, state)
    }
    pub fn begin(catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, owner: np_rules_state_data::state::SeatId) -> Result<np_rules_effects_rules::dungeon::VentureProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::begin(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, catalog, state, owner)
    }
    pub fn resume(catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, request: np_rules_state_data::effects::dungeon::VentureRoomRequest, selection: &np_rules_state_data::wire::Selection, actor: np_rules_state_data::state::SeatId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::dungeon::rooms::resume(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, catalog, state, request, selection, actor)
    }
    }
    #[cfg(test)]
    pub(crate) mod tests {
        #[allow(unused_imports)] use crate::game::ext_prelude::*;
        use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog, ManaColor, ManaCost, Operation, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone};
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        use np_rules_effects_rules::dungeon::DUNGEON_CHOICE_SLOT;
        const ALICE: SeatId = SeatId(0);
        const SPELL_ID: &str = "30000000-0000-0000-0000-000000000001";
        fn dummy_catalog() -> Catalog {
            let pin = "1".repeat(64);
            fixture_catalog_v6(vec![CardDefinition {
                layout: Default::default(), secondary_face: None, snow: false, world: false,
                id: SPELL_ID.into(), name: "Dungeon Test Spell".into(),
                card_types: vec![CardType::Sorcery], legendary: false, basic: false, token: false,
                subtypes: vec![], power: None, toughness: None, keywords: vec![],
                colors: vec![ManaColor::Black], color_identity: vec![ManaColor::Black],
                mana_cost: Some(ManaCost { generic: 1, colored: [0, 0, 1, 0, 0, 0] }),
                aura_enchant: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{SPELL_ID}:spell"), kind: AbilityKind::Spell, targets: vec![],
                    instructions: vec![Operation::Draw { amount: 1 }], costs: None, modes: vec![],
                    mode_count: None, min_modes: None, max_modes: None, allow_repeat_modes: false,
                    target_groups: vec![],
                }],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(), rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin, commander_legal: true,
                },
                saga_final_chapter: None,
            }]).unwrap()
        }
        pub(crate) fn setup_state(player_count: usize) -> (Catalog, State) {
            let mut catalog = dummy_catalog();
            catalog.install_dungeon_test_programs().unwrap();
            let players = (0..player_count).map(|i| FixturePlayer { label: format!("P{}", i + 1), life: 40 }).collect();
            let state = State::from_fixture(&catalog, Fixture {
                game_id: "fixture-dungeon-initiative".into(), seed: 7, first_player: ALICE,
                config: GameConfig::default(), players,
                cards: vec![FixtureCard {
                    definition: SPELL_ID.into(), owner: ALICE, controller: ALICE,
                    zone: Zone::Hand, tapped: false, commander: false,
                }],
            }).unwrap();
            (catalog, state)
        }
        pub(crate) fn pick(room: &str) -> Selection {
            Selection { choices: vec![ChoiceInput {
                slot: DUNGEON_CHOICE_SLOT.into(),
                values: vec![ChoiceValue::Option { id: room.into() }],
            }] }
        }
    }
    pub mod untap {
    pub use np_rules_effects_rules::dungeon::untap::*;
    }
}
pub(crate) mod earthbend {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::earthbend::*;
    pub fn reconcile_earthbend_returns(catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, cause: Option<np_rules_state_data::events::EventId>) -> Result<EarthbendReturnOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::earthbend::reconcile_earthbend_returns(&crate::game::effects::host_core::RuntimeEffectsCoreHost, catalog, state, cause)
    }
}
pub(crate) mod echo {
    use super::shim_prelude::*;
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::echo::*;
    pub fn resume(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: np_rules_state_data::actions::ResolutionManaRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::echo::resume(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, request, selection).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
}
pub(crate) mod exile_top_choose {
    use super::shim_prelude::*;
    use np_rules_effects_library::EffectProgress;
    pub use np_rules_effects_library::exile_top_choose::*;
    pub fn resume_exile_top_and_choose_for_play(state: &mut np_rules_state_data::state::State, _catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: ChooseExiledForPlayRequest, selection: &np_rules_state_data::wire::Selection, pilot: np_rules_state_data::state::SeatId) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::exile_top_choose::resume_exile_top_and_choose_for_play(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, _catalog, entry, request, selection, pilot).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
}
pub(crate) mod exploit {
    use super::shim_prelude::*;
    pub use np_rules_effects_zones::exploit::*;
    pub fn publish_outcome(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, outcome: &ExploitOutcome) -> Result<Option<np_rules_state_data::events::EventId>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::exploit::publish_outcome(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, outcome)
    }
}
pub(crate) mod extra_combat {
    pub use np_rules_effects_permanents::extra_combat::*;
}
pub(crate) mod gain_control {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::gain_control::*;
    pub fn reconcile_attached_source_control(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, cause: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::reconcile_attached_source_control(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, source, cause)
    }
    pub fn reconcile_departed_attachment_control(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, arrivals: &[np_rules_state_data::events::ZoneArrival]) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::gain_control::reconcile_departed_attachment_control(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, arrivals)
    }
}
pub(crate) mod gain_control_set {
    pub use np_rules_effects_permanents::gain_control_set::*;
}
pub(crate) mod goad {
    use super::shim_prelude::*;
    use np_rules_effects_permanents::EffectProgress;
    pub use np_rules_effects_permanents::goad::*;
    pub fn detain_opposing_nonlands(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, maximum_mana_value: u16) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::goad::detain_opposing_nonlands(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, maximum_mana_value)
    }
}
pub(crate) mod graveyard_aura {
    pub use np_rules_effects_permanents::graveyard_aura::*;
}
pub(crate) mod intrinsic {
    pub use np_rules_effects_rules::intrinsic::*;
}
pub(crate) mod keyword_share {
    pub use np_rules_effects_permanents::keyword_share::*;
}
pub(crate) mod kinship {
    pub use np_rules_effects_library::kinship::*;
}
pub(crate) mod land_animation {
    pub use np_rules_effects_permanents::land_animation::*;
}
pub(crate) mod library {
    use super::shim_prelude::*;
    use np_rules_effects_library::EffectProgress;
    pub use np_rules_effects_library::library::*;
    pub fn finish_creature_window(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, looked: usize, bottom: usize, into_hand: bool) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::finish_creature_window(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, looked, bottom, into_hand).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
    pub fn move_library_cards_with_cause(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, cards: &[np_rules_state_data::state::ObjectRef], destination: np_rules_state_data::state::Zone, move_cause: Option<np_rules_state_data::events::EventId>) -> Result<Vec<np_rules_state_data::events::ZoneArrival>, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::move_library_cards_with_cause(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, cards, destination, move_cause)
    }
    pub fn offer_keep_or_bottom(state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, path: np_card_program::artifacts::instruction_path::InstructionPath, object: np_rules_state_data::state::ObjectRef) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::offer_keep_or_bottom(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, entry, path, object).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
    pub fn finish_search(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, actor: np_rules_state_data::state::SeatId, owner: np_rules_state_data::state::SeatId, moved: usize) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_library::library::finish_search(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, actor, owner, moved)
    }
}
pub(crate) mod library_piles {
    pub use np_rules_effects_library::library_piles::*;
}
pub(crate) mod linked_exile {
    use super::shim_prelude::*;
    pub use np_rules_effects_zones::linked_exile::*;
    pub mod cohorts {
    pub use np_rules_effects_zones::linked_exile::cohorts::*;
    }
    pub fn reconcile_linked_exile_departures(catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, cause: Option<np_rules_state_data::events::EventId>) -> Result<LinkedReturnOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::linked_exile::reconcile_linked_exile_departures(&crate::game::effects::host_core::RuntimeEffectsCoreHost, catalog, state, cause)
    }
}
pub(crate) mod lone_blocker {
    use super::shim_prelude::*;
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::lone_blocker::*;
    pub fn slot(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, bound_target: Option<np_rules_state_data::wire::Target>) -> Result<Option<(np_rules_state_data::state::SeatId, np_rules_state_data::wire::ChoiceSlot)>, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::lone_blocker::slot(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, bound_target)
    }
    pub fn commit(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, bound_target: Option<np_rules_state_data::wire::Target>, except: Option<np_rules_state_data::state::ObjectRef>) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::lone_blocker::commit(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, bound_target, except).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
}
pub(crate) mod mana_op {
    pub use np_rules_effects_core::mana_op::*;
}
pub(crate) mod manifest {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::manifest::*;
    pub fn put_private_cards_face_down(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: &[np_rules_state_data::state::ObjectRef], cause: Option<np_rules_state_data::events::EventId>) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::put_private_cards_face_down(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, actor, domain, selected, cause)
    }
    pub fn execute_manifest_dread(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: Option<np_rules_state_data::state::ObjectRef>, cause: Option<np_rules_state_data::events::EventId>) -> Result<ManifestDreadResult, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::execute_manifest_dread(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, actor, domain, selected, cause)
    }
    pub fn target_controller(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_effects_permanents::scheduler::StackEntry) -> Result<Option<np_rules_state_data::state::SeatId>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::target_controller(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry)
    }
    pub fn place_manifest_result_counters(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, result: ManifestResult, count: u32) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::manifest::place_manifest_result_counters(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, actor, result, count)
    }
    pub fn turn_manifested_face_up(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, occurrence: np_rules_state_data::state::ObjectRef) -> Result<(), np_rules_state_data::state::StateError> {
        np_rules_effects_permanents::manifest::turn_manifested_face_up(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, actor, occurrence)
    }
}
pub(crate) mod modal_occurrence {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::modal_occurrence::*;
    pub fn frame(catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<np_rules_state_data::scheduler::StackEntry>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::modal_occurrence::frame(&crate::game::effects::host_core::RuntimeEffectsCoreHost, catalog, entry)
    }
}
pub(crate) mod mode_body {
    pub use np_rules_effects_core::mode_body::*;
}
pub(crate) mod modifiers {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::modifiers::*;
    pub fn attach_source(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::modifiers::attach_source(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, target)
    }
}
pub(crate) mod move_library {
    pub use np_rules_effects_library::move_library::*;
}
pub(crate) mod normalized {
    use super::shim_prelude::*;
    use np_rules_effects_core::EffectProgress;
    pub use np_rules_effects_core::normalized::*;
    pub fn prepare(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<np_rules_effects_core::batch::canonical::PreparedCanonicalEffect>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::normalized::prepare(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, path)
    }
    pub fn finish_damage_for_operation(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, progress: np_rules_effects_core::host::DamageProgress, operation: &np_rules_state_data::artifacts::Operation) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::normalized::finish_damage_for_operation(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, progress, operation)
    }
}
pub(crate) mod opening_hand_reveal {
    pub use np_rules_effects_rules::opening_hand_reveal::*;
}
pub(crate) mod optional {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::optional::*;
    pub fn result_available(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::optional::result_available(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry)
    }
    pub fn commit_result(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::optional::commit_result(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry)
    }
}
pub(crate) mod optional_payment {
    pub use np_rules_effects_core::optional_payment::*;
}
pub(crate) mod original_retarget {
    pub use np_rules_effects_permanents::original_retarget::*;
}
pub(crate) mod own_commander {
    use super::shim_prelude::*;
    use np_rules_effects_rules::EffectProgress;
    pub use np_rules_effects_rules::own_commander::*;
    pub fn resume_return_own_commander_to_hand(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: ReturnOwnCommanderRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::own_commander::resume_return_own_commander_to_hand(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, request, selection).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
    pub fn resume_owned_commander_mv_draw_lose_life(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: OwnedCommanderManaValueRequest, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::own_commander::resume_owned_commander_mv_draw_lose_life(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, request, selection).and_then(crate::game::effects::host_rules::to_rt_effect_progress)
    }
}
pub(crate) mod parley {
    pub use np_rules_effects_library::parley::*;
}
pub(crate) mod path {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::path::*;
    pub fn operation_at<'a>(catalog: &'a np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<&'a np_card_program::artifacts::Operation, np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::operation_at(&crate::game::effects::host_core::RuntimeEffectsCoreHost, catalog, entry, path)
    }
    pub fn validate_held_conditions(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, active: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::validate_held_conditions(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, active)
    }
    pub fn after_child_commit(catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, path: &np_card_program::artifacts::instruction_path::InstructionPath) -> Result<Option<np_card_program::artifacts::instruction_path::InstructionPath>, np_rules_state_data::wire::Error> {
        np_rules_effects_core::path::after_child_commit(&crate::game::effects::host_core::RuntimeEffectsCoreHost, catalog, entry, path)
    }
}
pub(crate) mod player_hit {
    pub use np_rules_effects_rules::player_hit::*;
}
pub(crate) mod prevention {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::prevention::*;
    pub fn apply_chosen_source_shield(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, chosen_source: np_rules_state_data::state::ObjectRef, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, duration: Option<np_card_program::layer_spec::Duration>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_chosen_source_shield(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, chosen_source, subject, mode, duration)
    }
    pub fn apply_chosen_source_controller_reflection(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, chosen_source: np_rules_state_data::state::ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_chosen_source_controller_reflection(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, chosen_source)
    }
    pub fn apply_chosen_source_redirection(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, chosen_source: np_rules_state_data::state::ObjectRef, subject: &DamagePreventionSubject, destination: &DamagePreventionSubject, duration: Option<np_card_program::layer_spec::Duration>, chosen_source_redirection_version: Option<u32>) -> Result<bool, np_rules_state_data::wire::Error> {
        np_rules_effects_core::prevention::apply_chosen_source_redirection(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, chosen_source, subject, destination, duration, chosen_source_redirection_version)
    }
}
pub(crate) mod private_selection {
    pub use np_rules_effects_private::private_selection::*;
    pub mod arrival_hand {
    pub use np_rules_effects_private::private_selection::arrival_hand::*;
    }
    pub mod hand_inspection {
    pub use np_rules_effects_private::private_selection::hand_inspection::*;
    }
    pub mod keep_permanent_types {
    pub use np_rules_effects_private::private_selection::keep_permanent_types::*;
    }
    pub mod shared_entry_return {
    pub use np_rules_effects_private::private_selection::shared_entry_return::*;
    }
    pub mod target_library_inspection {
    pub use np_rules_effects_private::private_selection::target_library_inspection::*;
    }
}
pub(crate) mod proliferate {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::proliferate::*;
    pub fn remaining_for_creature_arrivals(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<(np_card_program::artifacts::instruction_path::InstructionPath, usize), np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::proliferate::remaining_for_creature_arrivals(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry)
    }
}
pub(crate) mod public_object_choice {
    pub use np_rules_effects_zones::public_object_choice::*;
}
pub(crate) mod put_graveyard_targets_in_library {
    pub use np_rules_effects_zones::put_graveyard_targets_in_library::*;
}
pub(crate) mod reanimation {
    pub use np_rules_effects_zones::reanimation::*;
}
pub(crate) mod reanimation_riders {
    pub use np_rules_effects_zones::reanimation_riders::*;
}
pub(crate) mod remove_from_combat {
    pub use np_rules_effects_permanents::remove_from_combat::*;
}
pub(crate) mod result_draws {
    pub use np_rules_effects_library::result_draws::*;
}
pub(crate) mod return_random_gy {
    pub use np_rules_effects_zones::return_random_gy::*;
}
pub(crate) mod reveal_colored_hand {
    use super::shim_prelude::*;
    pub use np_rules_effects_private::reveal_colored_hand::*;
    pub fn damage_proposal(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, target: u8, amount: u32) -> Result<Option<np_rules_state_data::events::DamageProposal>, np_rules_state_data::wire::Error> {
        np_rules_effects_private::reveal_colored_hand::damage_proposal(&crate::game::effects::host_private::RuntimeEffectsPrivateHost, state, catalog, entry, target, amount)
    }
}
pub(crate) mod reveal_until {
    pub use np_rules_effects_private::reveal_until::*;
}
pub(crate) mod revealed_exile {
    pub use np_rules_effects_private::revealed_exile::*;
}
pub(crate) mod search_departed_name {
    pub use np_rules_effects_private::search_departed_name::*;
}
pub(crate) mod search_named {
    pub use np_rules_effects_private::search_named::*;
}
pub(crate) mod search_partition {
    pub use np_rules_effects_private::search_partition::*;
}
pub(crate) mod seat_draw_offer {
    use super::shim_prelude::*;
    use np_rules_effects_library::EffectProgress;
    pub use np_rules_effects_library::seat_draw_offer::*;
    pub fn slot(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, seat: np_rules_state_data::state::SeatId) -> Result<np_rules_state_data::wire::ChoiceSlot, np_rules_state_data::wire::Error> {
        np_rules_effects_library::seat_draw_offer::slot(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, seat)
    }
    pub fn resume(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, seat: np_rules_state_data::state::SeatId, actor: np_rules_state_data::state::SeatId, selection: &np_rules_state_data::wire::Selection) -> Result<crate::game::effects::EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_library::seat_draw_offer::resume(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog, entry, seat, actor, selection).map(crate::game::effects::host_library::to_rt_effect_progress)
    }
}
pub(crate) mod selection_targets {
    pub use np_rules_effects_core::selection_targets::*;
}
pub(crate) mod siege_defeat {
    pub use np_rules_effects_permanents::siege_defeat::*;
}
pub(crate) mod soulbond {
    pub use np_rules_effects_permanents::soulbond::*;
}
pub(crate) mod spell_gift {
    pub use np_rules_effects_rules::spell_gift::*;
}
pub(crate) mod spell_grants {
    pub use np_rules_effects_permissions::spell_grants::*;
}
pub(crate) mod spell_names {
    use super::shim_prelude::*;
    pub use np_rules_effects_permissions::spell_names::*;
    pub fn record_cast(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, event: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::spell_names::record_cast(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, event)
    }
}
pub(crate) mod static_payment {
    use super::shim_prelude::*;
    pub use np_rules_effects_permissions::static_payment::*;
    pub fn active_grants(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, actor: np_rules_state_data::state::SeatId, card: &np_rules_state_data::state::Card, face: np_rules_state_data::state::FaceState, method: CastMethod) -> Result<Vec<np_rules_state_data::artifacts::static_payment::StaticCastPaymentSource>, np_rules_state_data::wire::Error> {
        np_rules_effects_permissions::static_payment::active_grants(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, actor, card, face, method)
    }
    pub fn validate_history(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_permissions::static_payment::validate_history(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog)
    }
}
pub(crate) mod static_permissions {
    use super::shim_prelude::*;
    pub use np_rules_effects_permissions::static_permissions::*;
    pub fn may_play_own_discarded_land(state: &np_rules_state_data::state::State, printed: &np_card_program::artifacts::CardDefinition, actor: np_rules_state_data::state::SeatId, source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_permissions::static_permissions::may_play_own_discarded_land(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, printed, actor, source)
    }
}
pub(crate) mod tap_state {
    pub use np_rules_effects_permanents::tap_state::*;
}
pub(crate) mod target_reveal {
    use super::shim_prelude::*;
    use np_rules_effects_core::EffectProgress;
    pub use np_rules_effects_core::target_reveal::*;
    pub fn validate_revealed_entry(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, receipt: &LibraryRevealReceipt, continuation: &events::ZoneContinuation) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::validate_revealed_entry(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, authored, receipt, continuation)
    }
    pub fn validate_aura_choice(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, receipt: &LibraryRevealReceipt, choice: &np_rules_state_data::attachments::AuraEntryChoice) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::validate_aura_choice(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, authored, receipt, choice)
    }
    pub fn validate_aura_host(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, receipt: &LibraryRevealReceipt, aura_host: &AuraHost) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::validate_aura_host(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, authored, receipt, aura_host)
    }
    pub fn accepted_aura_host(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, receipt: LibraryRevealReceipt, choice: np_rules_state_data::attachments::AuraEntryChoice, recipient: np_rules_state_data::state::ObjectRef, authored: &np_card_program::artifacts::instruction_path::InstructionPath, grant: np_rules_state_data::scheduler::NativeDecisionReceipt) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::accepted_aura_host(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, receipt, choice, recipient, authored, grant)
    }
    pub fn finish_revealed_entry(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, receipt: LibraryRevealReceipt, attachment: Option<AuraHost>, progress: np_rules_effects_core::host::ZoneProgress) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_core::target_reveal::finish_revealed_entry(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, entry, receipt, attachment, progress)
    }
}
pub(crate) mod temporary_activation {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::temporary_activation::*;
    pub fn active<'a>(state: &np_rules_state_data::state::State, catalog: &'a np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef) -> Result<Vec<&'a np_card_program::artifacts::AbilityDefinition>, np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::active(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, source)
    }
    pub fn validate_journal(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::validate_journal(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog)
    }
    pub fn validate_activation(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, id: &str) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::temporary_activation::validate_activation(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, id)
    }
}
pub(crate) mod tempt {
    pub use np_rules_effects_rules::tempt::*;
}
pub(crate) mod throne {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::throne::*;
    pub fn validate_entry_option(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, options: &np_rules_state_data::events::ZoneOptions, proposals: &[np_rules_state_data::events::ZoneProposal]) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::throne::validate_entry_option(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, options, proposals)
    }
}
pub(crate) mod time_travel {
    pub use np_rules_effects_permanents::time_travel::*;
}
pub(crate) mod token_die {
    pub use np_rules_effects_permanents::token_die::*;
}
pub(crate) mod tokens {
    use super::shim_prelude::*;
    use np_rules_effects_permanents::EffectProgress;
    pub use np_rules_effects_permanents::tokens::*;
    pub fn populate_candidates(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::populate_candidates(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, controller)
    }
    pub fn copy_populate_choice(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, operation: &np_card_program::artifacts::Operation, chosen: np_rules_state_data::state::ObjectRef) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::copy_populate_choice(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, operation, chosen)
    }
    pub fn amass_options(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, controller: np_rules_state_data::state::SeatId) -> Result<Vec<np_rules_state_data::state::ObjectRef>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::amass_options(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, controller)
    }
    pub fn apply_amass_to_army(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, army: np_rules_state_data::state::ObjectRef, count: u32, subtype: &str) -> Result<EffectProgress, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::tokens::apply_amass_to_army(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, catalog, entry, army, count, subtype)
    }
    pub mod attacking {
    use np_rules_effects_permanents::EffectProgress;
    pub use np_rules_effects_permanents::tokens::attacking::*;
    }
    pub mod copy_batch {
    use np_rules_effects_permanents::EffectProgress;
    pub use np_rules_effects_permanents::tokens::copy_batch::*;
    }
    pub mod declared_attack {
    use np_rules_effects_permanents::EffectProgress;
    pub use np_rules_effects_permanents::tokens::declared_attack::*;
    }
    pub mod encore {
    use np_rules_effects_permanents::EffectProgress;
    pub use np_rules_effects_permanents::tokens::encore::*;
    }
}
pub(crate) mod tomb {
    pub use np_rules_effects_zones::tomb::*;
}
pub(crate) mod turn_result {
    pub use np_rules_effects_core::turn_result::*;
}
pub(crate) mod venture_limits {
    pub use np_rules_effects_rules::venture_limits::*;
}
pub(crate) mod venture_wizard {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::venture_wizard::*;
    pub fn disclosed_copy(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, _source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::venture_wizard::disclosed_copy(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, entry, _source)
    }
    pub fn was_free_cast_source(state: &np_rules_state_data::state::State, parent: np_rules_state_data::state::StackId, announcement: np_rules_state_data::events::EventId, source: np_rules_state_data::state::ObjectRef) -> bool {
        np_rules_effects_rules::venture_wizard::was_free_cast_source(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, parent, announcement, source)
    }
    pub fn validate_free_cast(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, parent: &np_rules_state_data::scheduler::StackEntry, source: np_rules_state_data::state::ObjectRef) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_rules::venture_wizard::validate_free_cast(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, parent, source)
    }
}
pub(crate) mod zone_results {
    use super::shim_prelude::*;
    pub use np_rules_effects_zones::zone_results::*;
    pub fn validate_recycle_graveyards_continuation(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: &RecycleGraveyardsContinuation) -> Result<(), np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::validate_recycle_graveyards_continuation(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, request)
    }
    pub fn resume_recycle_graveyards_into_libraries(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, request: RecycleGraveyardsContinuation, selected: np_rules_state_data::events::zone::ZoneSelection) -> Result<RecycleGraveyardsStep, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::resume_recycle_graveyards_into_libraries(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, request, selected)
    }
    pub fn validate_madness_cast_choice(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, entry: &np_rules_state_data::scheduler::StackEntry, authored: &np_card_program::artifacts::instruction_path::InstructionPath, exiled_object: np_rules_state_data::state::ObjectRef, cast_instead: bool) -> Result<Option<np_rules_state_data::events::zone::MadnessRedirect>, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::validate_madness_cast_choice(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, catalog, entry, authored, exiled_object, cast_instead)
    }
    pub fn decline_madness_to_graveyard(state: &mut np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry, exiled_object: np_rules_state_data::state::ObjectRef) -> Result<np_rules_state_data::events::ZoneProposal, np_rules_state_data::wire::Error> {
        np_rules_effects_zones::zone_results::decline_madness_to_graveyard(&crate::game::effects::host_zones::RuntimeEffectsZonesHost, state, entry, exiled_object)
    }
    pub mod graveyard_exile_results {
    pub use np_rules_effects_zones::zone_results::graveyard_exile_results::*;
    }
    pub mod mixed_exile {
    pub use np_rules_effects_zones::zone_results::mixed_exile::*;
    }
}
