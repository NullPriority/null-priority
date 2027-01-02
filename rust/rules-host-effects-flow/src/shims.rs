//! Declarative forwarding shim macro for flow effect modules (`rules`, `library`, `permissions`).

#[macro_export]
macro_rules! define_effects_flow_shims {
    () => {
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
pub(crate) mod attack_milestone {
    pub use np_rules_effects_rules::attack_milestone::*;
}
pub(crate) mod bounded_hand_cast {
    pub use np_rules_effects_permissions::bounded_hand_cast::*;
    pub mod bounds {
    pub use np_rules_effects_permissions::bounded_hand_cast::bounds::*;
    }
}
pub(crate) mod cast_permissions {
    pub use np_rules_effects_permissions::cast_permissions::*;
}
pub(crate) mod cast_targeted_graveyard {
    pub use np_rules_effects_permissions::cast_targeted_graveyard::*;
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
pub(crate) mod day_night {
    use super::shim_prelude::*;
    pub use np_rules_effects_rules::day_night::*;
    pub fn on_entry(state: &mut np_rules_state_data::state::State, catalog: &np_rules_state_data::artifacts::Catalog, object: np_rules_state_data::state::ObjectRef, arrival: np_rules_state_data::events::EventId) -> Result<(), np_rules_state_data::events::EventError> {
        np_rules_effects_rules::day_night::on_entry(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, state, catalog, object, arrival)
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
    pub(crate) use super::dungeon_tests as tests;
    pub mod untap {
    pub use np_rules_effects_rules::dungeon::untap::*;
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
pub(crate) mod intrinsic {
    pub use np_rules_effects_rules::intrinsic::*;
}
pub(crate) mod kinship {
    pub use np_rules_effects_library::kinship::*;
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
pub(crate) mod move_library {
    pub use np_rules_effects_library::move_library::*;
}
pub(crate) mod opening_hand_reveal {
    pub use np_rules_effects_rules::opening_hand_reveal::*;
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
pub(crate) mod player_hit {
    pub use np_rules_effects_rules::player_hit::*;
}
pub(crate) mod result_draws {
    pub use np_rules_effects_library::result_draws::*;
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
    };
}
