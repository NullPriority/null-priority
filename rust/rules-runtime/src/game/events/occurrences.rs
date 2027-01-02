//! Thin shim forwarding to `np_rules_host_events::facades::occurrences`.

use super::host_occurrences::RuntimeEventOccurrencesHost as H;
use super::{DamageSource, DamageTarget, EventError, EventId, EventKind, Subscription, Trigger, TriggerSpec, ZoneArrival, ZoneDeparture};
use crate::game::artifacts::trigger::LifeDirection;
use crate::game::artifacts::Catalog;
use crate::game::combat::{AttackAssignment, AttackDeclaration, AttackRecipient, DeclaredBlockPair};
use crate::game::layers::CharacteristicFacts;
use crate::game::scheduler::{StackEntry, Step};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use np_rules_host_events::facades::occurrences as f;

pub use np_rules_events_core::paid_entry_method::entered_using_escape;
pub use np_rules_events_core::phasing::{copied_phase_trigger_event, equipped_phasing_activation};
pub use np_rules_events_core::ward::ward_receipt;
pub use np_rules_events_occurrences::host::SourceCombatHit;
pub use np_rules_events_occurrences::occurrences::{
    AttachedPlayerAttackReward, PreparedTargetAnnouncement, TriggerContextExt, WARD_ABILITY,
    ZoneBeforeWindow, active_granted_trigger_programs, attacking_opponent_for_exile,
    bound_soulbond_entry, bound_spell_x, bound_zone_cohort_count, cast_has_printed_x,
    catalog_counts_filtered_deaths, claim_optional_trigger_result, direct_attack_seats,
    enqueue_discoveries, enqueue_discovery, enqueue_granted_discovery,
    entry_attached_player_attack_reward, entry_was_kicked, grouped_attack_drawer,
    has_waiting_triggers, is_source_sacrifice_event, opponent_attacking_attached_player,
    optional_trigger_result_available, paid_reflexive_creature_facts, prepare_target_announcement,
    publish_soulbond, record_entry_paid_method, saddled_at_source_attack, self_entry_mana_spent,
    source_programs, tracks_defended_attack, trigger_prohibition_blocks,
    validate_soulbond_pair_events,
};
pub use np_rules_state_data::events::occurrences::{TargetedPermanent, TriggerContext, TriggerReceiptId};

pub fn publish_ward_triggers(state: &mut State, cause: EventId, against: crate::game::state::StackId, actor: SeatId, observed: Vec<crate::game::actions::PreparedWard>) -> Result<(), EventError> {
    f::publish_ward_triggers(state, cause, against, actor, observed.into_iter().map(|w| f::PreparedWard { source: w.source, controller: w.controller, card: w.card, cost: w.cost }).collect())
}
pub fn publish_timing_subscribers_with_read<Contexts: IntoIterator<Item = TriggerContext>>(state: &mut State, catalog: &Catalog, event: EventId, zones: &[Zone], resolve: impl FnMut(&State, &np_rules_events_occurrences::host::CharacteristicRead<'_>, &Subscription, np_rules_events_occurrences::host::Observer) -> Result<Contexts, EventError>) -> Result<(), EventError> { f::publish_timing_subscribers_with_read(&H, state, catalog, event, zones, resolve) }
pub fn damage_source_for_object(state: &State, catalog: &Catalog, reference: ObjectRef) -> Result<Option<DamageSource>, EventError> { f::damage_source_for_object(&H, state, catalog, reference) }
pub fn damage_source_for_resolution(state: &State, catalog: &Catalog, reference: ObjectRef, sealed: Option<DamageSource>) -> Result<Option<DamageSource>, EventError> { f::damage_source_for_resolution(&H, state, catalog, reference, sealed) }
pub fn enqueue_suspend(state: &mut State, catalog: &Catalog, source: ObjectRef, event: EventId, context: TriggerContext) -> Result<(), EventError> { f::enqueue_suspend(&H, state, catalog, source, event, context) }
pub fn trigger_multiplier_v2_additional(state: &State, catalog: &Catalog, spec: &TriggerSpec, cause: EventId, context: TriggerContext, active_rules: &[(ObjectRef, &crate::game::artifacts::TriggerMultiplierRuleV2)]) -> Result<u32, EventError> { f::trigger_multiplier_v2_additional(&H, state, catalog, spec, cause, context, active_rules) }
pub fn enqueue_discovery_with_multipliers(state: &mut State, catalog: &Catalog, event: EventId, spec: TriggerSpec, context: TriggerContext, source_damage: Option<DamageSource>, multipliable: bool) -> Result<(), EventError> { f::enqueue_discovery_with_multipliers(&H, state, catalog, event, spec, context, source_damage, multipliable) }
pub fn publish_day_night_observers(state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError> { f::publish_day_night_observers(&H, state, catalog, event) }
pub fn publish_timing_subscribers(state: &mut State, catalog: &Catalog, event: EventId, zones: &[Zone], resolve: impl FnMut(&super::Subscription, super::subscriptions::Observer) -> Result<Option<TriggerContext>, EventError>) -> Result<(), EventError> { f::publish_timing_subscribers(&H, state, catalog, event, zones, resolve) }
pub fn publish_step(state: &mut State, catalog: &Catalog, number: u64, active: SeatId, step: Step) -> Result<EventId, EventError> { f::publish_step(&H, state, catalog, number, active, step) }
pub fn commit_goad(state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool) -> Result<Option<EventId>, EventError> { f::commit_goad(&H, state, catalog, entry, permanent, rest_of_game) }
pub fn commit_untap_phasing(state: &mut State, catalog: &Catalog, boundary: EventId) -> Result<(), EventError> { f::commit_untap_phasing(&H, state, catalog, boundary) }
pub fn commit_departure_phase_returns(state: &mut State, arrivals: &[ZoneArrival]) -> Result<(), EventError> { f::commit_departure_phase_returns(&H, state, arrivals) }
pub fn commit_effect_phase_out(state: &mut State, catalog: &Catalog, entry: &StackEntry, roots: &[ObjectRef], requested: crate::game::layers::PhaseReturn) -> Result<Option<EventId>, EventError> { f::commit_effect_phase_out(&H, state, catalog, entry, roots, requested) }
pub fn publish_committed_draw(state: &mut State, catalog: &Catalog, seat: SeatId, mode: super::subscriptions::DrawMode) -> Result<EventId, EventError> { f::publish_committed_draw(&H, state, catalog, seat, mode) }
pub fn publish_committed_draw_with_cause(state: &mut State, catalog: &Catalog, seat: SeatId, mode: super::subscriptions::DrawMode, cause: Option<EventId>) -> Result<EventId, EventError> { f::publish_committed_draw_with_cause(&H, state, catalog, seat, mode, cause) }
pub fn intervening_condition_holds(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, EventError> { f::intervening_condition_holds(&H, state, catalog, entry) }
pub fn entry_spent_color(state: &State, subject: ObjectRef, event: EventId, color: crate::game::artifacts::ManaColor) -> Result<bool, EventError> { f::entry_spent_color(&H, state, subject, event, color) }
pub fn publish_library_subscribers(state: &mut State, catalog: &Catalog, event: EventId, result: super::library_results::CommittedLibraryAction) -> Result<(), EventError> { f::publish_library_subscribers(&H, state, catalog, event, result) }
pub fn discover_effect_block(state: &mut State, catalog: &Catalog, event: EventId, attacker: ObjectRef, controller: SeatId, attached: &[ObjectRef]) -> Result<(), EventError> { f::discover_effect_block(&H, state, catalog, event, attacker, controller, attached) }
pub fn publish_target_announcement(state: &mut State, catalog: &Catalog, prepared: PreparedTargetAnnouncement, stack: crate::game::state::StackId, placement: EventId) -> Result<EventId, EventError> { f::publish_target_announcement(&H, state, catalog, prepared, stack, placement) }
pub fn validate_target_announcements(state: &State) -> Result<(), EventError> { f::validate_target_announcements(&H, state) }
pub fn publish_committed_crime(state: &mut State, catalog: &Catalog, placement: EventId) -> Result<(), EventError> { f::publish_committed_crime(&H, state, catalog, placement) }
pub fn publish_action_event(state: &mut State, catalog: &Catalog, kind: EventKind) -> Result<EventId, EventError> { f::publish_action_event(&H, state, catalog, kind) }
pub fn capture_entry(state: &State, catalog: &Catalog, reference: ObjectRef) -> Result<Option<CharacteristicFacts>, EventError> { f::capture_entry(&H, state, catalog, reference) }
pub fn capture_zone_before(state: &State, catalog: &Catalog, departures: &[ZoneDeparture]) -> Result<ZoneBeforeWindow, EventError> { f::capture_zone_before(&H, state, catalog, departures) }
pub fn publish_zone_subscriptions(state: &mut State, catalog: &Catalog, before: ZoneBeforeWindow, events: &[EventId]) -> Result<(), EventError> { f::publish_zone_subscriptions(&H, state, catalog, before, events) }
pub fn publish_became_monstrous(state: &mut State, catalog: &Catalog, permanent: ObjectRef, amount: u32) -> Result<Option<EventId>, EventError> { f::publish_became_monstrous(&H, state, catalog, permanent, amount) }
pub fn publish_exerted(state: &mut State, catalog: &Catalog, permanent: ObjectRef, linked_program: &str) -> Result<Option<EventId>, EventError> { f::publish_exerted(&H, state, catalog, permanent, linked_program) }
pub fn publish_exploited(state: &mut State, catalog: &Catalog, source: ObjectRef, sacrificed: ObjectRef, controller: SeatId, zone_event: EventId) -> Result<Option<EventId>, EventError> { f::publish_exploited(&H, state, catalog, source, sacrificed, controller, zone_event) }
pub fn publish_transformation(state: &mut State, catalog: &Catalog, before: CharacteristicFacts, from_face: crate::game::state::FaceState, cause: Option<EventId>) -> Result<(), EventError> { f::publish_transformation(&H, state, catalog, before, from_face, cause) }
pub fn publish_discard_subscribers(state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError> { f::publish_discard_subscribers(&H, state, catalog, event) }
pub fn publish_prior_zone_subscriptions(state: &mut State, before: ZoneBeforeWindow, events: &[EventId]) -> Result<(), EventError> { f::publish_prior_zone_subscriptions(&H, state, before, events) }
pub fn publish_attack_declaration(state: &mut State, catalog: &Catalog, declaration: AttackDeclaration, attackers: Vec<AttackAssignment>) -> Result<EventId, EventError> { f::publish_attack_declaration(&H, state, catalog, declaration, attackers) }
pub fn publish_blocking_pairs(state: &mut State, catalog: &Catalog, declaration: EventId, pairs: Vec<DeclaredBlockPair>) -> Result<EventId, EventError> { f::publish_blocking_pairs(&H, state, catalog, declaration, pairs) }
pub fn discover_unblocked_attackers(state: &mut State, catalog: &Catalog, event: EventId, declaration: EventId, attackers: &[ObjectRef]) -> Result<(), EventError> { f::discover_unblocked_attackers(&H, state, catalog, event, declaration, attackers) }
pub fn source_combat_hits(state: &State, committed_damage_event: EventId, source: ObjectRef, opponents_only: bool, include_object_targets: bool) -> Result<Vec<SourceCombatHit>, EventError> { f::source_combat_hits(&H, state, committed_damage_event, source, opponents_only, include_object_targets) }
pub fn source_combat_player_damage(state: &State, committed_damage_event: EventId, source: ObjectRef, recipient: SeatId) -> Result<u32, EventError> { f::source_combat_player_damage(&H, state, committed_damage_event, source, recipient) }
pub fn attached_equipment_observers(state: &State, catalog: &Catalog, wearer: ObjectRef) -> Result<Vec<crate::game::attachments::AttachedCombatObserver>, EventError> { f::attached_equipment_observers(&H, state, catalog, wearer) }
pub fn discover_dealt(state: &mut State, catalog: &Catalog, event: EventId, target: DamageTarget, combat: bool) -> Result<(), EventError> { f::discover_dealt(&H, state, catalog, event, target, combat) }
pub fn publish_dungeon_completion_observers(state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError> { f::publish_dungeon_completion_observers(&H, state, catalog, event) }
pub fn discover_life(state: &mut State, catalog: &Catalog, event: EventId, seat: SeatId, direction: LifeDirection) -> Result<(), EventError> { f::discover_life(&H, state, catalog, event, seat, direction) }
pub fn discover_counter_placed(state: &mut State, catalog: &Catalog, event: EventId, subject: ObjectRef, counter: &str, amount: u32) -> Result<(), EventError> { f::discover_counter_placed(&H, state, catalog, event, subject, counter, amount) }
pub fn discover_counter_removed(state: &mut State, catalog: &Catalog, event: EventId, subject: ObjectRef, counter: &str, amount: u32, before: u32, after: u32) -> Result<(), EventError> { f::discover_counter_removed(&H, state, catalog, event, subject, counter, amount, before, after) }
pub fn discover_attachment_changed(state: &mut State, catalog: &Catalog, event: EventId, attachment: ObjectRef, target_is_player: bool) -> Result<(), EventError> { f::discover_attachment_changed(&H, state, catalog, event, attachment, target_is_player) }
pub fn discover_mutated(state: &mut State, catalog: &Catalog, event: EventId, permanent: ObjectRef) -> Result<(), EventError> { f::discover_mutated(&H, state, catalog, event, permanent) }
pub fn discover_class_level_changed(state: &mut State, catalog: &Catalog, event: EventId, permanent: ObjectRef, level: u8) -> Result<(), EventError> { f::discover_class_level_changed(&H, state, catalog, event, permanent, level) }
pub fn publish_class_level_changed(state: &mut State, catalog: &Catalog, permanent: ObjectRef, level: u8) -> Result<Option<EventId>, EventError> { f::publish_class_level_changed(&H, state, catalog, permanent, level) }
pub fn publish_room_unlocked(state: &mut State, catalog: &Catalog, cause: Option<EventId>, permanent: ObjectRef, door: crate::game::state::RoomDoor, became_fully_unlocked: bool) -> Result<(), EventError> { f::publish_room_unlocked(&H, state, catalog, cause, permanent, door, became_fully_unlocked) }
pub fn attacking_opponent_for_token(state: &State, catalog: &Catalog, controller: SeatId, context: TriggerContext) -> Result<Option<SeatId>, EventError> { f::attacking_opponent_for_token(&H, state, catalog, controller, context) }
pub fn attack_recipient_for_trigger(state: &State, context: &TriggerContext) -> Result<Option<AttackRecipient>, EventError> { f::attack_recipient_for_trigger(&H, state, context) }
pub fn defending_player_for_block_pair_trigger(state: &State, context: &TriggerContext) -> Result<Option<SeatId>, EventError> { f::defending_player_for_block_pair_trigger(&H, state, context) }
pub fn validate_trigger_receipt(state: &State, catalog: &Catalog, trigger: &Trigger) -> Result<(), EventError> { f::validate_trigger_receipt(&H, state, catalog, trigger) }
pub fn validate_waiting_trigger_receipts(state: &State, catalog: &Catalog) -> Result<(), EventError> { f::validate_waiting_trigger_receipts(&H, state, catalog) }
pub fn bound_enlist_donor(state: &State, catalog: &Catalog, cause: EventId, source: ObjectRef, controller: SeatId, definition: &str, ability: &str, reflexive: bool) -> Option<ObjectRef> { f::bound_enlist_donor(&H, state, catalog, cause, source, controller, definition, ability, reflexive) }
pub fn publish_enlisted(state: &mut State, catalog: &Catalog, receipt: crate::game::combat::enlist::EnlistReceipt) -> Result<EventId, EventError> { f::publish_enlisted(&H, state, catalog, receipt) }
pub fn publish_spell_mana_paid(state: &mut State, catalog: &Catalog, seat: SeatId, source: ObjectRef, spent: crate::game::state::ManaPool) -> Result<(), EventError> { f::publish_spell_mana_paid(&H, state, catalog, seat, source, spent) }

#[cfg(test)]
mod tests;
