//! Declarative forwarding shim macro for board effect modules (`core`, `zones`, `permanents`, `private`).

#[macro_export]
macro_rules! define_effects_board_shims {
    () => {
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
pub(crate) mod cases {
    use super::shim_prelude::*;
    pub use np_rules_effects_core::cases::*;
    pub fn solve_condition_holds(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, source: np_rules_state_data::state::ObjectRef, controller: np_rules_state_data::state::SeatId, condition: CaseSolveCondition) -> Result<bool, np_rules_state_data::events::EventError> {
        np_rules_effects_core::cases::solve_condition_holds(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, source, controller, condition)
    }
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
pub(crate) mod committed_sacrifice {
    pub use np_rules_effects_zones::committed_sacrifice::*;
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
pub(crate) mod damage_recipient_tokens {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::damage_recipient_tokens::*;
    pub fn capture_departing_artifacts(state: &np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, departing: &[np_rules_state_data::state::SeatId]) -> Result<BTreeMap<np_rules_state_data::state::SeatId, u32>, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::damage_recipient_tokens::capture_departing_artifacts(&crate::game::effects::host_core::RuntimeEffectsCoreHost, state, catalog, departing)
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
pub(crate) mod earthbend {
    use super::shim_prelude::*;
    pub use np_rules_effects_permanents::earthbend::*;
    pub fn reconcile_earthbend_returns(catalog: &np_rules_state_data::artifacts::Catalog, state: &mut np_rules_state_data::state::State, cause: Option<np_rules_state_data::events::EventId>) -> Result<EarthbendReturnOutcome, np_rules_state_data::wire::Error> {
        np_rules_effects_permanents::earthbend::reconcile_earthbend_returns(&crate::game::effects::host_core::RuntimeEffectsCoreHost, catalog, state, cause)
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
pub(crate) mod keyword_share {
    pub use np_rules_effects_permanents::keyword_share::*;
}
pub(crate) mod land_animation {
    pub use np_rules_effects_permanents::land_animation::*;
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
pub(crate) mod selection_targets {
    pub use np_rules_effects_core::selection_targets::*;
}
pub(crate) mod siege_defeat {
    pub use np_rules_effects_permanents::siege_defeat::*;
}
pub(crate) mod soulbond {
    pub use np_rules_effects_permanents::soulbond::*;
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
    };
}
