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
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::history::event_kind_at;
    use super::super::subscriptions::{
        AttackSubject, BlockSubject, Cardinality, DamageRecipientKind, InterveningConditionRuntime,
        ObservationWindow, Observer, PlayerAttackedAttacker, PlayerAttackedDefender,
        SelfCombatDamageRecipient, SourceRoster, Subscription, SubscriptionContext, Timing,
        UsageLimit, ZoneMember, match_actual_step,
    };
    use super::super::{
        DamageSource, DamageTarget, Event, EventError, EventId, EventKind, Trigger, TriggerId,
        TriggerSpec, ZoneDeparture, emit, emit_caused,
    };
    use crate::game::artifacts::trigger::{AttachmentChangeKind, LifeDirection};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog,
        ControllerRelation, ObjectPredicate, Operation, TriggerEvent, TriggerMultiplierPredicate,
    };
    use crate::game::combat::{
        self, AttackAssignment, AttackDeclaration, AttackRecipient, CombatEvent, DeclaredAttack,
        DeclaredBlockPair,
    };
    use crate::game::scheduler::{SchedulerEvent, Step, active_player, turn};
    use crate::game::state::{AttachmentTarget, ObjectId, ObjectRef, SeatId, State, Zone};
    use crate::game::layers::{MatchContext, current_characteristics};
    use np_rules_events_domains::events::ZoneProgress;
    use np_rules_events_core::counters::{
        counter_count_at_occurrence, counter_removed_range, rewind_counter_removed_range,
    };
    use np_rules_events_occurrences::occurrences::{
        Occurrence, attack_declaration, block_occurrence_member,
        defends_player_or_walker, dies_observer_eligible,
        entry_receipt_holds, event_kind, increment_exceeds_size,
        matches_block_subject_row, matches_life_gain, matches_permanent_activation,
        matches_spell_cast_in_state, saga_chapter_reached,
        zone_member_at,
    };

    fn occ_host() -> &'static np_rules_host_events::EventsAdapter<super::super::host_core::RuntimeEventsCallbacks> {
        &super::super::host_occurrences::RuntimeEventOccurrencesHost
    }
    fn to_occ_obs(o: Observer) -> np_rules_events_occurrences::host::Observer {
        np_rules_events_occurrences::host::Observer {
            source: o.source, owner: o.owner, controller: o.controller, zone: o.zone,
        }
    }
    fn matches_attack_subject_in_state(
        state: &State, catalog: &Catalog, declaration: EventId, member: u32,
        attacker: ObjectRef, source: ObjectRef, controller: SeatId, subject: &AttackSubject,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::matches_attack_subject_in_state(
            occ_host(), state, catalog, declaration, member, attacker, source, controller, subject,
        )
    }
    fn matches_block_pair_attacker(
        attacker_predicate: Option<&ObjectPredicate>,
        attacker_facts: Option<&CharacteristicFacts>,
        controller: SeatId,
        source: ObjectRef,
    ) -> bool {
        np_rules_events_occurrences::occurrences::matches_block_pair_attacker(
            occ_host(), attacker_predicate, attacker_facts, controller, source,
        )
    }
    fn bound_self_became_monstrous_subscription(
        state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription, source: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::bound_self_became_monstrous_subscription(
            occ_host(), state, catalog, trigger, subscription, source,
        )
    }
    fn bound_self_exerted_subscription(
        state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription, source: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::bound_self_exerted_subscription(
            occ_host(), state, catalog, trigger, subscription, source,
        )
    }
    fn bound_self_exploited_subscription(
        state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription, source: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::bound_self_exploited_subscription(
            occ_host(), state, catalog, trigger, subscription, source,
        )
    }
    fn bound_timing_subscription(
        state: &State, catalog: &Catalog, trigger: &Trigger, subscription: &Subscription, source: ObjectRef,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::bound_timing_subscription(
            occ_host(), state, catalog, trigger, subscription, source,
        )
    }
    fn crime_matches(
        subscription: &Subscription, observer: Observer, actor: SeatId, active: Option<SeatId>,
    ) -> bool {
        np_rules_events_occurrences::occurrences::crime_matches(
            occ_host(), subscription, to_occ_obs(observer), actor, active,
        )
    }
    fn discover(
        state: &mut State, catalog: &Catalog, event: EventId, occurrence: Occurrence<'_>,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover(
            occ_host(), state, catalog, event, occurrence,
        )
    }
    fn entry_comparison_holds(
        state: &State, catalog: &Catalog, comparison: super::super::EntryComparison,
        source: ObjectRef, controller: SeatId, subject: ObjectRef, event: EventId,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::entry_comparison_holds(
            occ_host(), state, catalog, comparison, source, controller, subject, event,
        )
    }
    fn commit_draw_one(
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        mode: super::super::DrawMode,
        draft: Option<np_rules_events_domains::events::ZoneDraft>,
    ) -> Result<super::super::draw_progress::DrawResult, EventError> {
        let dom_mode = match mode {
            super::super::DrawMode::Opening => np_rules_events_domains::events::DrawMode::Opening,
            super::super::DrawMode::DuringPlay => np_rules_events_domains::events::DrawMode::DuringPlay,
        };
        np_rules_events_domains::draw_progress::commit_draw_one(
            state,
            catalog,
            &super::super::host_domains::RuntimeEventsDomainsHost,
            seat,
            dom_mode,
            draft,
        )
    }
    fn matches_dies_observer(
        receipt: &super::super::DepartureReceipt,
        observer: Observer,
        filter: &crate::game::events::death_observers::DiesObserverFilter,
        counters_before: Option<&std::collections::BTreeMap<String, u32>>,
    ) -> bool {
        let dep_obs = np_rules_events_departures::data_ext::Observer {
            source: observer.source,
            owner: observer.owner,
            controller: observer.controller,
            zone: observer.zone,
        };
        crate::game::events::death_observers::matches_dies_observer(
            receipt,
            dep_obs,
            filter,
            counters_before,
        )
    }
    fn match_zone_subscription_batch(
        state: &State, catalog: Option<&Catalog>, subscription: &Subscription,
        observer: Observer, window: ObservationWindow, events: &[EventId],
        members: &[np_rules_events_occurrences::host::ZoneMember<'_>],
    ) -> Result<Vec<np_rules_events_occurrences::host::SubscriptionContext>, EventError> {
        np_rules_events_occurrences::occurrences::match_zone_subscription_batch(
            occ_host(), state, catalog, subscription, to_occ_obs(observer), window, events, members,
        )
    }
    fn matches_leave_graveyard_details(
        subscription: &Subscription, observer: Observer, prior: ObjectRef, destination: Zone,
        details: &super::super::ZoneDetails, card_owner: SeatId, active: Option<SeatId>,
    ) -> Option<ObjectRef> {
        np_rules_events_occurrences::occurrences::matches_leave_graveyard_details(
            occ_host(), subscription, to_occ_obs(observer), prior, destination, details, card_owner, active,
        )
    }
    fn matches_sacrificed_details(
        subscription: &Subscription, observer: Observer, prior: ObjectRef,
        details: &super::super::ZoneDetails, active: Option<SeatId>,
    ) -> Option<ObjectRef> {
        np_rules_events_occurrences::occurrences::matches_sacrificed_details(
            occ_host(), subscription, to_occ_obs(observer), prior, details, active,
        )
    }
    fn matches_spell_cast_event_base(
        state: &State, read: &np_rules_events_occurrences::host::CharacteristicRead<'_>, origin: Zone,
        kicker_paid: bool, spent: [u32; 6], spent_sources: &[crate::game::state::SpentManaPortion],
        targets: &[crate::game::wire::Target], facts: &CharacteristicFacts, timing: &Timing,
        trigger_source: ObjectRef, trigger_controller: SeatId,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::matches_spell_cast_event_base(
            occ_host(), state, read, origin, kicker_paid, spent, spent_sources, targets, facts,
            timing, trigger_source, trigger_controller,
        )
    }
    fn observes_transformation(
        subscription: &Subscription, source: ObjectRef, controller: SeatId,
        after: &CharacteristicFacts, transformed_face: Option<&str>,
    ) -> bool {
        np_rules_events_occurrences::occurrences::observes_transformation(
            occ_host(), subscription, source, controller, after, transformed_face,
        )
    }
    fn opponent_land_condition(
        state: &State, catalog: &Catalog, guard: &super::super::InterveningCondition,
        controller: SeatId, subject: ObjectRef, event: EventId,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::opponent_land_condition(
            occ_host(), state, catalog, guard, controller, subject, event,
        )
    }
    fn source_trigger_enabled(
        state: &State, catalog: &Catalog, card: &crate::game::state::Card,
        programs: np_rules_events_occurrences::host::LiveAbilityPrograms<'_>, ability_id: &str,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::occurrences::source_trigger_enabled(
            occ_host(), state, catalog, card, programs, ability_id,
        )
    }
    fn matches_counter_removed(
        timing: &Timing, source: ObjectRef, controller: SeatId, subject_facts: &CharacteristicFacts,
        counter: &str, before: u32, after: u32,
    ) -> bool {
        super::super::subscriptions::matches_counter_removed(
            &super::super::host_core::RuntimeEventsCoreHost,
            timing, source, controller, subject_facts, counter, before, after,
        )
    }

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn facts(id: u64, controller: SeatId, zone: Zone, types: Vec<CardType>) -> CharacteristicFacts {
        CharacteristicFacts {
            reference: obj(id, 1),
            zone,
            controller,
            name: "fixture".into(),
            types,
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(2),
        }
    }

    fn sub(timing: Timing) -> Subscription {
        Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }
    }

    #[test]
    fn three_graveyard_branches_each_publish_only_their_actual_creature_movement() {
        use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::quantity::AmountExpr;
        use crate::game::artifacts::recipient::{DamageBatch, RecipientRef};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{SubjectRelation, ZoneProposal, ZoneTiming, move_zone};

        let a = SeatId(0);
        let b = SeatId(1);
        let source = "00000000-0000-0000-0000-000000000140";
        let other = "00000000-0000-0000-0000-000000000141";
        let creature = |zone| ObjectPredicate {
            zones: vec![zone], types_any: vec![CardType::Creature], ..Default::default()
        };
        let mut observer = w8_base_card(source, "Grave Observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        observer.abilities.push(fixture_ability(format!("{source}:watch"),
            AbilityKind::Triggered { event: TriggerEvent::Subscriptions(vec![
                sub(Timing::LeaveGraveyard {
                    owner: PlayerRelation::Controller, predicate: creature(Zone::Graveyard),
                    active_player_only: false, destination: None,
                }),
                sub(Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Other,
                    predicate: creature(Zone::Battlefield),
                    token: None, mana_value_at_most: None, equipped: None,
                }),
                sub(Timing::ZoneFiltered {
                    transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Any,
                    predicate: creature(Zone::Graveyard),
                    token: None, mana_value_at_most: None, equipped: None,
                    from_zone: None, exclude_from_zone: Some(Zone::Battlefield),
                    to_zones: vec![], active_player_only: false,
                }),
            ]) }, vec![], vec![Operation::DamageBatch { batch: DamageBatch {
                recipients: vec![RecipientRef::Opponents], amount: AmountExpr::Fixed(1),
            }}],
        ));
        let member = w8_base_card(other, "Grave Member", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let catalog = fixture_catalog_v6(vec![observer, member]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (source,a,Zone::Battlefield), (other,a,Zone::Graveyard), (other,b,Zone::Graveyard),
            (other,b,Zone::Battlefield), (other,b,Zone::Hand),
        ]);

        let move_first = |state: &mut State, owner, origin, destination| {
            let object = state.card(state.objects_in(owner, origin)[0]).unwrap().reference();
            let proposal = ZoneProposal::for_object(state, object, destination, None).unwrap();
            move_zone(state, &catalog, proposal).unwrap().event
        };
        move_first(&mut state, b, Zone::Graveyard, Zone::Hand);
        assert!(!has_waiting_triggers(&state));
        let events = [
            move_first(&mut state, a, Zone::Graveyard, Zone::Exile),
            move_first(&mut state, b, Zone::Battlefield, Zone::Graveyard),
            move_first(&mut state, b, Zone::Hand, Zone::Graveyard),
        ];
        let receipts = state.events.triggers.waiting().collect::<Vec<_>>();
        assert_eq!(receipts.iter().map(|trigger| trigger.cause).collect::<Vec<_>>(), events);
        for trigger in receipts {
            validate_trigger_receipt(&state, &catalog, trigger).unwrap();
        }
    }

    #[test]
    fn graveyard_self_return_dredge_replays_only_the_departing_source() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{DrawReplacementOutcome, ZoneProposal, commit_dredge_draw, move_zone};
        let (owner, opponent) = (SeatId(0), SeatId(1));
        let id = "63000000-0000-0000-0000-000000000230";
        let mut definition = w8_base_card(
            id, "Graveyard return observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        let subscription = Subscription {
            source: SourceRoster::Graveyard,
            ..sub(Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                active_player_only: false,
                destination: Some(Zone::Hand),
            })
        };
        subscription.validate().unwrap();
        let mut wrong = subscription.clone();
        if let Timing::LeaveGraveyard { predicate, .. } = &mut wrong.timing {
            predicate.is_source = false;
        }
        assert!(wrong.validate().is_err());
        definition.abilities.push(fixture_ability(
            format!("{id}:return"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![],
            vec![Operation::GainLife { amount: 2 }],
        ));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, owner, Zone::Graveyard), (id, owner, Zone::Graveyard),
            (id, opponent, Zone::Graveyard), (id, owner, Zone::Library), (id, owner, Zone::Library),
        ]);
        crate::game::events::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(owner, Zone::Graveyard)[0]).unwrap().reference();
        let exiled = state.card(state.objects_in(owner, Zone::Graveyard)[1]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, exiled, Zone::Exile, None).unwrap();
        let wrong_destination = move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(!has_waiting_triggers(&state));

        let DrawReplacementOutcome::Dredged { returned, .. } =
            commit_dredge_draw(&mut state, &catalog, owner, source, 2, None).unwrap()
        else {
            panic!("dredge must produce the committed return");
        };
        let waiting = state.events.triggers.waiting().collect::<Vec<_>>();
        assert_eq!(waiting.len(), 1);
        let trigger = waiting[0];
        assert_eq!(trigger.source, Some(source));
        assert_eq!(trigger.controller, owner);
        assert_eq!(trigger.cause, returned.event);
        assert!(crate::game::events::event_time(&state, returned.event).is_some());
        assert!(state.object(source).is_err());
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();

        let mut forged = trigger.clone();
        forged.source = Some(exiled);
        forged.cause = wrong_destination.event;
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn other_lands_count_includes_the_observer_and_rechecks_after_departure() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{ZoneProposal, move_zone};

        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000142";
        let other = "00000000-0000-0000-0000-000000000143";
        let mut land = w8_base_card(id, "Count observer", vec![CardType::Land],
            vec!["forest"], vec![], false, None);
        land.abilities.push(fixture_ability(format!("{id}:entry"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                intervening: Some(super::super::InterveningCondition::OtherEnteredLandSubtypeCount {
                    subtype: "forest".into(), minimum: 5,
                }),
                ..sub(Timing::Zone {
                    transition: super::super::ZoneTiming::Enter,
                    subject: super::super::SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Land], subtypes_all: vec!["forest".into()],
                        ..ObjectPredicate::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                })
            }),
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let regular = w8_base_card(other, "Other Forest", vec![CardType::Land],
            vec!["forest"], vec![], false, None);
        let catalog = fixture_catalog_v6(vec![land, regular]).unwrap();
        let fixture = vec![
            (id, seat, Zone::Battlefield), (other, seat, Zone::Battlefield),
            (other, seat, Zone::Battlefield), (other, seat, Zone::Battlefield),
            (other, seat, Zone::Hand), (other, seat, Zone::Hand),
        ];
        let mut state = w8_state(&catalog, fixture);
        let first = state.card(state.objects_in(seat, Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, first, Zone::Battlefield, Some(seat)).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(!has_waiting_triggers(&state));

        let second = state.card(state.objects_in(seat, Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, second, Zone::Battlefield, Some(seat)).unwrap();
        let entered = move_zone(&mut state, &catalog, proposal).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.cause, entered.event);
        validate_trigger_receipt(&state, &catalog, &trigger).unwrap();

        let observes = |state: &State, object| super::super::entry_observers::other_entered_land_subtype_count(
            state, &catalog, seat, object, entered.event, "forest", 5,
        );
        assert!(observes(&state, entered.object).unwrap());
        assert!(observes(&state, first).is_err());
        let source = trigger.source.unwrap();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert!(!observes(&state, entered.object).unwrap());
    }

    #[test]
    fn opposing_draw_exception_uses_the_first_draw_of_each_actual_draw_step() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::{DrawMode, DrawProgress, ZoneProgress, commit_draw_one, prepare_draw_one};
        let a = SeatId(0);
        let b = SeatId(1);
        let id = "00000000-0000-0000-0000-000000000133";
        let mut source = w8_base_card(id, "Draw watcher", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        source.abilities.push(fixture_ability(format!("{id}:draw"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub(Timing::OpponentDrawExceptFirstDrawStep)),
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let catalog = fixture_catalog_v6(vec![source]).unwrap();
        let mut state = w8_state(&catalog, vec![(id,a,Zone::Battlefield), (id,b,Zone::Library),
            (id,b,Zone::Library), (id,b,Zone::Library), (id,b,Zone::Library), (id,a,Zone::Library)]);
        super::super::enable_event_time(&mut state).unwrap();
        begin_receipted_test_turn(&mut state, a);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        let draw = |state: &mut State, seat| {
            let DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Complete(draft)) =
                prepare_draw_one(state, &catalog, seat, None).unwrap()
                else { panic!("draw needs a library card") };
            self::commit_draw_one(state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
        };
        draw(&mut state, a);
        assert!(!has_waiting_triggers(&state));
        begin_receipted_test_turn(&mut state, b);
        enter_receipted_test_step(&mut state, &catalog, Step::Draw);
        draw(&mut state, b);
        assert!(!has_waiting_triggers(&state));
        draw(&mut state, b);
        assert_eq!(state.events.triggers.waiting().count(), 1);

        // An extra draw step has a different step occurrence on the same turn.
        enter_receipted_test_step(&mut state, &catalog, Step::Draw);
        draw(&mut state, b);
        assert_eq!(state.events.triggers.waiting().count(), 1);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        draw(&mut state, b);
        assert_eq!(state.events.triggers.waiting().count(), 2);
        let restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
    }

    #[test]
    fn committed_token_creation_separates_members_batches_and_first_turn_proof() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::publish_created_token_entries;
        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000135";
        let mut card = w8_base_card(id, "Token observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        for (suffix, cardinality, creatures_only, first_this_turn) in [
            ("each", Cardinality::EachMember, false, false),
            ("creature", Cardinality::OneOrMore, true, false),
            ("first", Cardinality::OneOrMore, false, true),
        ] {
            card.abilities.push(fixture_ability(format!("{id}:{suffix}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    cardinality, ..sub(Timing::TokensCreated { creatures_only, first_this_turn })
                }) }, vec![], vec![Operation::Draw { amount: 1 }]));
        }
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, seat, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let first = state.create_synthetic_incubator_token(&catalog, seat, seat, source).unwrap();
        let second = state.create_synthetic_incubator_token(&catalog, seat, seat, source).unwrap();
        publish_created_token_entries(&mut state, &catalog, seat, &[first, second]).unwrap();
        let count = |state: &State, suffix: &str| state.events.triggers.waiting()
            .filter(|trigger| trigger.ability.ends_with(suffix)).count();
        assert_eq!(count(&state, ":each"), 2);
        assert_eq!(count(&state, ":first"), 1);
        assert_eq!(count(&state, ":creature"), 0);

        let token = state.create_synthetic_army_token(&catalog, seat, seat, source, "zombie".into()).unwrap();
        publish_created_token_entries(&mut state, &catalog, seat, &[token]).unwrap();
        assert_eq!(count(&state, ":each"), 3);
        assert_eq!(count(&state, ":first"), 1);
        assert_eq!(count(&state, ":creature"), 1);
        let found = state.events.triggers.waiting().find(|trigger| trigger.ability.ends_with(":creature")).unwrap();
        assert!(matches!(found.context, TriggerContext::SubscribedZone { subject, .. } if subject == token));
        let restored = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let forged = Trigger { context: TriggerContext::SubscribedZone { subject: first, event: found.cause }, ..found.clone() };
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn transform_operation_publishes_exact_counter_recipient_and_rejects_old_incarnation() {
        use crate::game::artifacts::{CounterKind, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::instruction::EventCounterBinding;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::{FaceState, StackId};

        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000146";
        let ability_id = format!("{id}:transformation");
        let mut card = w8_base_card(id, "Conversion Observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        card.abilities.push(fixture_ability(ability_id.clone(), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub(Timing::Transformed {
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::ContextController,
                    subtypes_any: vec!["phyrexian".into()],
                    ..Default::default()
                },
            })),
        }, vec![], vec![Operation::AddEventObjectCounters {
            binding: EventCounterBinding::TransformedObject,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, seat, Zone::Battlefield)]);
        let observer = state.card(state.objects_in(seat, Zone::Battlefield)[0]).unwrap().reference();
        let token = state.create_synthetic_incubator_token(&catalog, seat, seat, observer).unwrap();
        let mut entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: seat,
                kind: StackKind::ActivatedAbility,
                source: Some(token),
                program: ProgramRef { card: id.into(), ability: None },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(!has_waiting_triggers(&state));
        let before_placement = state.clone();
        assert!(crate::game::effects::designations::execute_transform_operation(
            &mut state, &catalog, &entry, None, None,
        ).is_err());
        assert_eq!(state, before_placement);
        emit(&mut state, EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StackAdded {
            stack: entry.id, controller: seat, disclosure: None,
        })).unwrap();
        crate::game::effects::designations::execute_transform_operation(
            &mut state, &catalog, &entry, None, None,
        ).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.source, Some(observer));
        assert!(matches!(event_kind_at(&state, trigger.cause),
            Some(EventKind::PermanentTransformed { before, after, from_face: FaceState::Front,
                to_face: FaceState::Back }) if before.reference == token && after.reference == token
                && !before.has_type(CardType::Creature) && after.has_type(CardType::Creature)));
        validate_trigger_receipt(&state, &catalog, &trigger).unwrap();
        let already_transformed = state.clone();
        assert!(matches!(
            crate::game::effects::designations::execute_transform_operation(
                &mut state, &catalog, &entry, None, None,
            ).unwrap(),
            crate::game::effects::EffectProgress::Complete(crate::game::effects::InstructionOutcome::Skipped)
        ));
        assert_eq!(state, already_transformed);
        let mut forged = trigger.clone();
        forged.source = Some(token);
        assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());

        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(observer);
        entry.object.program.ability = Some(ability_id);
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
        });
        let stale = state.clone();
        crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.counter_count(token, super::super::counter_name(CounterKind::PlusOnePlusOne)), Ok(1));
        let mut stale = stale;
        stale.move_object(token, Zone::Exile, None).unwrap();
        assert!(matches!(
            crate::game::effects::resolve_next_instruction(&mut stale, &catalog, &entry).unwrap(),
            crate::game::effects::EffectProgress::Complete(crate::game::effects::InstructionOutcome::Skipped)
        ));
    }

    #[test]
    fn transform_observation_uses_new_characteristics_and_controller() {
        let mut after = facts(1, SeatId(0), Zone::Battlefield, vec![CardType::Creature]);
        let controlled_nonhuman = sub(Timing::Transformed {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: crate::game::artifacts::ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                subtypes_none: vec!["human".into()],
                ..Default::default()
            },
        });
        assert!(observes_transformation(&controlled_nonhuman, obj(5, 1), SeatId(0), &after, None));
        assert!(!observes_transformation(&controlled_nonhuman, obj(5, 1), SeatId(1), &after, None));
        after.subtypes.push("human".into());
        assert!(!observes_transformation(&controlled_nonhuman, obj(5, 1), SeatId(0), &after, None));
    }

    #[test]
    fn player_or_planeswalker_observer_excludes_a_protected_battle() {
        use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
        let defender = SeatId(1);
        let filter = sub(Timing::Attack { subject: AttackSubject::DefendingPlayerOrPlaneswalker });
        let object = |kind| AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent { object: obj(2, 1), kind },
            defending_player: defender,
        });
        for (recipient, expected) in [
            (AttackRecipient::Player(defender), true),
            (AttackRecipient::Player(SeatId(2)), false),
            (object(AttackedPermanentKind::Planeswalker), true),
            (object(AttackedPermanentKind::Battle), false),
        ] {
            let attack = DeclaredAttack {
                attached_attack_sources: Vec::new(),
                facts: facts(1, SeatId(0), Zone::Battlefield, vec![CardType::Creature]),
                recipient,
                commander: None,
                token: None,
                equipment: Vec::new(),
                had_counter: false,
                saddled: false,
            };
            let player = sub(Timing::Attack { subject: AttackSubject::DirectPlayerAttack {
                opponent_only: false, minimum_power: None, has_counter: false,
            }});
            let battle = sub(Timing::Attack { subject: AttackSubject::SourceAttackingBattle });
            assert_eq!(Occurrence::Attack(&attack, 0, 1).matches_subscription(occ_host(), &player, obj(9, 1), defender),
                recipient == AttackRecipient::Player(defender));
            assert_eq!(Occurrence::Attack(&attack, 0, 1).matches_subscription(occ_host(), &battle, attack.facts.reference, SeatId(0)),
                recipient == object(AttackedPermanentKind::Battle));
            assert!(!Occurrence::Attack(&attack, 0, 1).matches_subscription(occ_host(), &battle, obj(9, 1), defender));
            assert_eq!(Occurrence::Attack(&attack, 0, 1)
                .matches_subscription(occ_host(), &filter, obj(9, 1), defender), expected);
        }
    }

    #[test]
    fn sealed_zone_relations_require_positive_attachment_or_explicit_nonblocking_fact() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{SubjectRelation, ZoneDetails, ZoneTiming};
        let id = "00000000-0000-0000-0000-000000000777";
        let def = w8_base_card(id, "Observation fixture", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let controller = SeatId(0);
        let mut state = w8_state(&catalog, vec![(id, controller, Zone::Battlefield)]);
        let prior = facts(1, controller, Zone::Battlefield, vec![CardType::Creature]);
        let observer = Observer {
            source: prior.reference, controller, owner: controller, zone: Zone::Battlefield,
        };
        for (enter, blocking, attached, expected) in [
            (true, None, true, true), (true, None, false, false),
            (false, Some(false), false, true), (false, Some(true), false, false),
            (false, None, false, false),
        ] {
            let arrived = facts(2, SeatId(1), Zone::Battlefield, vec![CardType::Creature]);
            let mut details = ZoneDetails::departure(None, (!enter).then(|| prior.clone()), false, None);
            details.blocking_before = blocking;
            if attached { details.controller_attachments.push(observer.source); }
            let event = emit(&mut state, EventKind::ZoneChanged {
                from: (!enter).then_some(prior.reference),
                origin: if enter { Zone::Hand } else { Zone::Battlefield },
                to: Some(if enter { arrived.reference } else { obj(1, 2) }),
                destination: if enter { Zone::Battlefield } else { Zone::Graveyard },
                entry: enter.then_some(arrived), details: Some(details),
            }).unwrap();
            let subscription = sub(Timing::Zone {
                transition: if enter { ZoneTiming::Enter } else { ZoneTiming::Dies },
                subject: if enter { SubjectRelation::ControlledByEnchantedPlayer } else { SubjectRelation::SourceNotBlocking },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: if enter { vec![CardType::Creature] } else { vec![] },
                    ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            });
            let member = zone_member_at(&state, event).unwrap();
            let matched = match_zone_subscription_batch(&state, Some(&catalog),
                &subscription, observer, subscription.window(), &[event], &[member]).unwrap();
            assert_eq!(!matched.is_empty(), expected);
        }
    }

    #[test]
    fn attack_occurrence_supports_battalion_exalted_and_controlled() {
        let controller = SeatId(0);
        let attacker = DeclaredAttack {
            attached_attack_sources: Vec::new(),
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(SeatId(1)),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
        };
        let battalion = sub(Timing::Attack {
            subject: AttackSubject::SelfWithMinAttackers { minimum: 3 },
        });
        let exalted = sub(Timing::Attack {
            subject: AttackSubject::ControlledAlone,
        });
        let controlled = sub(Timing::Attack {
            subject: AttackSubject::Controlled,
        });

        let solo = Occurrence::Attack(&attacker, 0, 1);
        assert!(solo.matches_subscription(occ_host(), &exalted, obj(9, 1), controller));
        assert!(!solo.matches_subscription(occ_host(), &exalted, obj(9, 1), SeatId(1)));
        assert!(!solo.matches_subscription(occ_host(), &battalion, obj(1, 1), controller));
        assert!(solo.matches_subscription(occ_host(), &controlled, obj(9, 1), controller));

        let trio = Occurrence::Attack(&attacker, 0, 3);
        assert!(!trio.matches_subscription(occ_host(), &exalted, obj(9, 1), controller));
        assert!(trio.matches_subscription(occ_host(), &battalion, obj(1, 1), controller));
        assert!(!trio.matches_subscription(occ_host(), &battalion, obj(2, 1), controller));
        assert!(trio.matches_subscription(occ_host(), &controlled, obj(9, 1), controller));
    }

    #[test]
    fn self_combat_damage_player_or_battle_excludes_planeswalkers() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let source = obj(1, 1);
        let subscription = sub(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::PlayerOrBattle,
            opponents_only: false,
        });
        let occurrence = |target, battle, planeswalker, combat| Occurrence::Damage {
            recipient: opponent,
            combat,
            target,
            damage_source: Some(source),
            target_is_creature: false,
            target_is_planeswalker: planeswalker,
            target_is_battle: battle,
            equipment: &[],
        };
        let object = DamageTarget::Object(obj(5, 1));
        assert!(occurrence(DamageTarget::Player(opponent), false, false, true)
            .matches_subscription(occ_host(), &subscription, source, controller));
        assert!(occurrence(object, true, false, true).matches_subscription(occ_host(), &subscription, source, controller));
        assert!(!occurrence(object, false, true, true).matches_subscription(occ_host(), &subscription, source, controller));
        assert!(!occurrence(object, true, false, false).matches_subscription(occ_host(), &subscription, source, controller));
        assert!(!occurrence(object, true, false, true).matches_subscription(occ_host(), &subscription, obj(2, 1), controller));
    }

    #[test]
    fn permanent_activation_checks_controller_and_sealed_types() {
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::PermanentAbilityActivated {
                player: crate::game::artifacts::trigger::PlayerRelation::Opponent,
                types_any: vec![CardType::Creature, CardType::Land],
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        };
        assert!(sub.requires_v6() && sub.validate().is_ok());
        assert!(matches_permanent_activation(&sub, SeatId(0), SeatId(1), &[CardType::Land]));
        assert!(!matches_permanent_activation(&sub, SeatId(0), SeatId(0), &[CardType::Creature]));
        assert!(!matches_permanent_activation(&sub, SeatId(0), SeatId(1), &[CardType::Artifact]));
        assert!(!matches_permanent_activation(&sub, SeatId(0), SeatId(1), &[]));
        sub.cardinality = Cardinality::OneOrMore;
        assert!(sub.validate().is_err());
    }

    #[test]
    fn damage_occurrence_covers_noncombat_battle_and_self_damage() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let battle_dmg = Occurrence::Damage {
            recipient: opponent,
            combat: false,
            target: DamageTarget::Object(obj(5, 1)),
            damage_source: Some(obj(1, 1)),
            target_is_creature: false,
            target_is_planeswalker: false,
            target_is_battle: true,
            equipment: &[],
        };
        let self_battle = sub(Timing::SelfDamageDealt {
            recipient: DamageRecipientKind::PlayerOrPlaneswalkerOrBattle,
            combat: Some(false),
            opponents_only: true,
        });
        let combat_only = sub(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle,
            opponents_only: false,
        });
        let to_self_any = sub(Timing::DamageDealtToSelf { combat: None });
        let to_self_combat = sub(Timing::DamageDealtToSelf { combat: Some(true) });

        assert!(battle_dmg.matches_subscription(occ_host(), &self_battle, obj(1, 1), controller));
        assert!(!battle_dmg.matches_subscription(occ_host(), &self_battle, obj(1, 1), opponent));
        assert!(!battle_dmg.matches_subscription(occ_host(), &combat_only, obj(1, 1), controller));
        assert!(battle_dmg.matches_subscription(occ_host(), &to_self_any, obj(5, 1), opponent));
        assert!(!battle_dmg.matches_subscription(occ_host(), &to_self_any, obj(6, 1), opponent));
        assert!(!battle_dmg.matches_subscription(occ_host(), &to_self_combat, obj(5, 1), opponent));

        let combat_battle = Occurrence::Damage {
            recipient: opponent,
            combat: true,
            target: DamageTarget::Object(obj(5, 1)),
            damage_source: Some(obj(1, 1)),
            target_is_creature: false,
            target_is_planeswalker: false,
            target_is_battle: true,
            equipment: &[],
        };
        assert!(combat_battle.matches_subscription(occ_host(), &combat_only, obj(1, 1), controller));
        assert!(combat_battle.matches_subscription(occ_host(), &to_self_combat, obj(5, 1), opponent));
    }

    #[test]
    fn spell_cast_and_life_subscriptions_match_through_occurrence() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let spell = facts(7, opponent, Zone::Stack, vec![CardType::Sorcery]);
        let opp_noncreature = sub(Timing::SpellCast {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::Opponent,
                types_none: vec![CardType::Creature],
                ..Default::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: None,
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        });
        let cast_occ = Occurrence::Cast(&spell);
        assert!(cast_occ.matches_subscription(occ_host(), &opp_noncreature, obj(1, 1), controller));
        assert!(!cast_occ.matches_subscription(occ_host(), &opp_noncreature, obj(1, 1), opponent));

        let gain_sub = sub(Timing::Life {
            recipient: crate::game::artifacts::trigger::PlayerRelation::Controller,
            direction: LifeDirection::Gain,
        });
        let gain_occ = Occurrence::Life {
            seat: controller,
            direction: LifeDirection::Gain,
            amount: 3,
        };
        let loss_occ = Occurrence::Life {
            seat: controller,
            direction: LifeDirection::Loss,
            amount: 1,
        };
        assert!(gain_occ.matches_subscription(occ_host(), &gain_sub, obj(1, 1), controller));
        assert!(!loss_occ.matches_subscription(occ_host(), &gain_sub, obj(1, 1), controller));
        assert!(!gain_occ.matches_subscription(occ_host(), &gain_sub, obj(1, 1), opponent));

        let gained_min = TriggerEvent::LifeGained {
            recipient: crate::game::artifacts::trigger::PlayerRelation::Controller,
            minimum: Some(3),
        };
        assert!(gain_occ.matches_legacy(occ_host(), &gained_min, obj(1, 1), controller));
        assert!(!gain_occ.matches_legacy(occ_host(), &gained_min, obj(1, 1), opponent));
        let lost_min = TriggerEvent::LifeLost {
            recipient: crate::game::artifacts::trigger::PlayerRelation::Controller,
            minimum: Some(2),
        };
        assert!(!loss_occ.matches_legacy(occ_host(), &lost_min, obj(1, 1), controller));

        let enchantment = facts(8, controller, Zone::Battlefield, vec![CardType::Enchantment]);
        assert!(Occurrence::Entry(&enchantment).matches_legacy(occ_host(), 
            &TriggerEvent::Constellation,
            obj(1, 1),
            controller,
        ));
        assert!(!Occurrence::Entry(&enchantment).matches_legacy(occ_host(), 
            &TriggerEvent::Constellation,
            obj(1, 1),
            opponent,
        ));
        assert!(Occurrence::Cast(&spell).matches_legacy(occ_host(), 
            &TriggerEvent::Prowess,
            obj(1, 1),
            opponent,
        ));
        assert!(!Occurrence::Cast(&spell).matches_legacy(occ_host(), 
            &TriggerEvent::Prowess,
            obj(1, 1),
            controller,
        ));
        let creature_attacker = DeclaredAttack {
            attached_attack_sources: Vec::new(),
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(opponent),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
        };
        assert!(Occurrence::Attack(&creature_attacker, 0, 3).matches_legacy(occ_host(), 
            &TriggerEvent::Battalion,
            obj(1, 1),
            controller,
        ));
        assert!(!Occurrence::Attack(&creature_attacker, 0, 2).matches_legacy(occ_host(), 
            &TriggerEvent::Battalion,
            obj(1, 1),
            controller,
        ));
        assert!(
            Occurrence::CounterPlaced {
                subject: &enchantment,
                counter: "lore",
                amount: 1,
                counter_range: Some((0, 1)),
                actor: None,
            }
            .matches_legacy(occ_host(), 
                &TriggerEvent::CounterPlaced {
                    kind: Some(crate::game::artifacts::CounterKind::Lore),
                    predicate: None,
                },
                obj(8, 1),
                controller,
            )
        );
        assert!(
            !Occurrence::AttachmentChanged {
                attachment: &enchantment,
                target_is_player: false,
                had_previous: false,
            }
            .matches_legacy(occ_host(), 
                &TriggerEvent::AttachmentChanged {
                    change: AttachmentChangeKind::Unattached,
                    predicate: None,
                },
                obj(8, 1),
                controller,
            )
        );
        assert!(
            Occurrence::AttachmentChanged {
                attachment: &enchantment,
                target_is_player: false,
                had_previous: true,
            }
            .matches_legacy(occ_host(), 
                &TriggerEvent::AttachmentChanged {
                    change: AttachmentChangeKind::Unattached,
                    predicate: None,
                },
                obj(8, 1),
                controller,
            )
        );
        let self_dmg = Occurrence::Damage {
            recipient: controller,
            combat: true,
            target: DamageTarget::Object(obj(1, 1)),
            damage_source: Some(obj(9, 1)),
            target_is_creature: true,
            target_is_planeswalker: false,
            target_is_battle: false,
            equipment: &[],
        };
        assert!(self_dmg.matches_legacy(occ_host(), 
            &TriggerEvent::DamageDealtToSelf { combat: Some(true) },
            obj(1, 1),
            controller,
        ));
        assert!(!self_dmg.matches_legacy(occ_host(), 
            &TriggerEvent::DamageDealtToSelf { combat: Some(false) },
            obj(1, 1),
            controller,
        ));
    }

    #[test]
    fn counter_and_attachment_occurrences_handle_kindred_world_lore_defense_and_loyalty() {
        let controller = SeatId(0);
        let mut kindred_world = facts(
            12,
            controller,
            Zone::Battlefield,
            vec![CardType::Kindred, CardType::Enchantment],
        );
        kindred_world.world = true;
        let kindred_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Kindred],
            ..Default::default()
        };

        let battle = facts(13, controller, Zone::Battlefield, vec![CardType::Battle]);
        let pw = facts(
            14,
            controller,
            Zone::Battlefield,
            vec![CardType::Planeswalker],
        );

        let lore_sub = sub(Timing::CounterPlaced {
            subject: super::super::SubjectRelation::Any,
            predicate: kindred_pred.clone(),
            counter: Some("lore".into()),
            per_counter: false,
            threshold: None,
            actor_controller: false,
        });
        assert!(
            Occurrence::CounterPlaced {
                subject: &kindred_world,
                counter: "lore",
                amount: 1,
                counter_range: Some((0, 1)),
                actor: None,
            }
            .matches_subscription(occ_host(), &lore_sub, obj(99, 1), controller)
        );
        assert!(
            Occurrence::CounterPlaced {
                subject: &battle,
                counter: "defense",
                amount: 4,
                counter_range: Some((0, 4)),
                actor: None,
            }
            .matches_legacy(occ_host(), 
                &TriggerEvent::CounterPlaced {
                    kind: Some(crate::game::artifacts::CounterKind::Defense),
                    predicate: None,
                },
                obj(13, 1),
                controller,
            )
        );
        assert!(
            Occurrence::CounterPlaced {
                subject: &pw,
                counter: "loyalty",
                amount: 3,
                counter_range: Some((0, 3)),
                actor: None,
            }
            .matches_legacy(occ_host(), 
                &TriggerEvent::CounterPlaced {
                    kind: Some(crate::game::artifacts::CounterKind::Loyalty),
                    predicate: None,
                },
                obj(14, 1),
                controller,
            )
        );

        let perm_attach_sub = sub(Timing::AttachmentChanged {
            subject: super::super::SubjectRelation::Any,
            predicate: kindred_pred.clone(),
            target_kind: super::super::subscriptions::AttachmentTargetKind::Permanent,
        });
        let player_attach_sub = sub(Timing::AttachmentChanged {
            subject: super::super::SubjectRelation::Any,
            predicate: kindred_pred,
            target_kind: super::super::subscriptions::AttachmentTargetKind::Player,
        });
        assert!(
            Occurrence::AttachmentChanged {
                attachment: &kindred_world,
                target_is_player: false,
                had_previous: true,
            }
            .matches_subscription(occ_host(), &perm_attach_sub, obj(99, 1), controller)
        );
        assert!(
            !Occurrence::AttachmentChanged {
                attachment: &kindred_world,
                target_is_player: true,
                had_previous: false,
            }
            .matches_subscription(occ_host(), &perm_attach_sub, obj(99, 1), controller)
        );
        assert!(
            Occurrence::AttachmentChanged {
                attachment: &kindred_world,
                target_is_player: true,
                had_previous: false,
            }
            .matches_subscription(occ_host(), &player_attach_sub, obj(99, 1), controller)
        );
    }

    #[test]
    fn wave4_block_subjects_and_block_pair_match_expected_rows() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let attacker = obj(1, 1);
        let blocker = obj(2, 1);
        let aura = obj(3, 1);
        let equipment = obj(4, 1);
        let bystander = obj(5, 1);

        let mut flyer_facts = facts(1, opponent, Zone::Battlefield, vec![CardType::Creature]);
        flyer_facts
            .keywords
            .push(crate::game::artifacts::Keyword::Flying);
        let blocker_facts = facts(2, controller, Zone::Battlefield, vec![CardType::Creature]);

        let row = DeclaredBlockPair {
            attacker,
            blocker,
            attacker_facts: Some(flyer_facts),
            blocker_facts: Some(blocker_facts),
            equipment: vec![crate::game::attachments::AttachedCombatObserver {
                equipment,
                controller,
                wearer: attacker,
                timestamp: 1,
            }],
        };

        let another_blocker = DeclaredBlockPair { blocker: obj(6, 1), ..row.clone() };
        let same_blocker = DeclaredBlockPair { attacker: obj(7, 1), ..row.clone() };
        for subject in [BlockSubject::Any, BlockSubject::Controlled] {
            assert_ne!(
                block_occurrence_member(subject, bystander, &row),
                block_occurrence_member(subject, bystander, &another_blocker),
            );
            assert_eq!(
                block_occurrence_member(subject, bystander, &row),
                block_occurrence_member(subject, bystander, &same_blocker),
            );
        }
        assert_eq!(
            block_occurrence_member(BlockSubject::SourceBecomesBlocked, attacker, &row),
            block_occurrence_member(BlockSubject::SourceBecomesBlocked, attacker, &another_blocker),
        );

        assert!(matches_block_subject_row(
            BlockSubject::Source,
            blocker,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::Source,
            attacker,
            opponent,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::SourceBecomesBlocked,
            attacker,
            opponent,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::SourceBecomesBlocked,
            blocker,
            controller,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::SourceBlocksOrBecomesBlocked,
            attacker,
            opponent,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::SourceBlocksOrBecomesBlocked,
            blocker,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::SourceBlocksOrBecomesBlocked,
            bystander,
            controller,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::Any,
            bystander,
            controller,
            None,
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::Controlled,
            bystander,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::Controlled,
            bystander,
            opponent,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::AttachedBlocker,
            aura,
            controller,
            Some(AttachmentTarget::Object(attacker)),
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::AttachedBlocker,
            aura,
            controller,
            Some(AttachmentTarget::Object(blocker)),
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::AttachedBlocker, equipment, controller, None, &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::AttachedCreature,
            aura,
            controller,
            Some(AttachmentTarget::Object(blocker)),
            &row,
        ));
        assert!(matches_block_subject_row(
            BlockSubject::AttachedCreature,
            equipment,
            controller,
            None,
            &row,
        ));
        assert!(!matches_block_subject_row(
            BlockSubject::AttachedCreature,
            aura,
            controller,
            Some(AttachmentTarget::Object(bystander)),
            &row,
        ));

        let flying_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_all: vec![crate::game::artifacts::Keyword::Flying],
            ..Default::default()
        };
        let reach_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_all: vec![crate::game::artifacts::Keyword::Reach],
            ..Default::default()
        };
        assert!(matches_block_pair_attacker(
            None,
            row.attacker_facts.as_ref(),
            controller,
            blocker,
        ));
        assert!(matches_block_pair_attacker(
            Some(&flying_pred),
            row.attacker_facts.as_ref(),
            controller,
            blocker,
        ));
        assert!(!matches_block_pair_attacker(
            Some(&reach_pred),
            row.attacker_facts.as_ref(),
            controller,
            blocker,
        ));
    }

    #[test]
    fn wave4_unemitted_timings_and_state_attack_subjects_do_not_fake_fire() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let attacker = DeclaredAttack {
            attached_attack_sources: Vec::new(),
            facts: facts(1, controller, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(opponent),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
        };
        let attack_occ = Occurrence::Attack(&attacker, 0, 2);

        assert!(!attack_occ.matches_subscription(occ_host(), 
            &sub(Timing::Attack {
                subject: AttackSubject::SourceAttackingMostLife,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!attack_occ.matches_subscription(occ_host(), 
            &sub(Timing::Attack {
                subject: AttackSubject::SourceWithStrongerCoAttacker,
            }),
            obj(1, 1),
            controller,
        ));

        let spell = facts(7, controller, Zone::Stack, vec![CardType::Instant]);
        let cast_occ = Occurrence::Cast(&spell);
        let bf_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..Default::default()
        };
        let gy_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..Default::default()
        };
        let stack_pred = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..Default::default()
        };
        assert!(!cast_occ.matches_subscription(occ_host(), 
            &sub(Timing::TurnedFaceUp {
                subject: super::super::SubjectRelation::Any,
                predicate: bf_pred.clone(),
                actor: crate::game::artifacts::trigger::PlayerRelation::Any,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_subscription(occ_host(), 
            &sub(Timing::Sacrificed {
                subject: super::super::SubjectRelation::Any,
                predicate: bf_pred,
                previous_controller: crate::game::artifacts::trigger::PlayerRelation::Any,
                token: None,
                during_own_turn: false,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_subscription(occ_host(), 
            &sub(Timing::LeaveGraveyard {
                owner: crate::game::artifacts::trigger::PlayerRelation::Controller,
                predicate: gy_pred,
                active_player_only: false,
                destination: None,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_subscription(occ_host(), 
            &sub(Timing::SpellCastOrCopy {
                subject: super::super::SubjectRelation::Any,
                predicate: stack_pred,
                copies_only: false,
            }),
            obj(1, 1),
            controller,
        ));
        assert!(!cast_occ.matches_legacy(occ_host(), 
            &TriggerEvent::SelfCardDiscarded,
            obj(7, 1),
            controller,
        ));
        assert!(!cast_occ.matches_legacy(occ_host(), 
            &TriggerEvent::DelayedBoundary,
            obj(7, 1),
            controller,
        ));
    }

    #[test]
    fn sacrificed_details_require_flag_and_match_filters() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let bf_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        let observer = Observer {
            source: obj(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let sac_sub = sub(Timing::Sacrificed {
            subject: super::super::SubjectRelation::Other,
            predicate: bf_pred,
            previous_controller: crate::game::artifacts::trigger::PlayerRelation::Controller,
            token: Some(false),
            during_own_turn: true,
        });
        let creature = facts(2, controller, Zone::Battlefield, vec![CardType::Creature]);
        let mut details = super::super::ZoneDetails::departure(None, Some(creature.clone()), false, None);
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            None
        );

        details.sacrificed = true;
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            Some(obj(2, 1))
        );
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(opponent)),
            None
        );
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(9, 1), &details, Some(controller)),
            None
        );
        details.token = true;
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            None
        );
        details.token = false;
        let self_observer = Observer {
            source: obj(2, 1),
            ..observer
        };
        assert_eq!(
            matches_sacrificed_details(&sac_sub, self_observer, obj(2, 1), &details, Some(controller)),
            None
        );
        let opp_creature = facts(2, opponent, Zone::Battlefield, vec![CardType::Creature]);
        details.before = Some(opp_creature);
        assert_eq!(
            matches_sacrificed_details(&sac_sub, observer, obj(2, 1), &details, Some(controller)),
            None
        );
    }

    #[test]
    fn leave_graveyard_details_check_origin_destination_owner_and_turn() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let gy_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        let observer = Observer {
            source: obj(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let leave_sub = sub(Timing::LeaveGraveyard {
            owner: crate::game::artifacts::trigger::PlayerRelation::Controller,
            predicate: gy_pred,
            active_player_only: true,
            destination: None,
        });
        let gy_card = facts(3, controller, Zone::Graveyard, vec![CardType::Creature]);
        let details = super::super::ZoneDetails::departure(None, Some(gy_card), false, None);

        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &details,
                controller,
                Some(controller),
            ),
            Some(obj(3, 1))
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Graveyard,
                &details,
                controller,
                Some(controller),
            ),
            None
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &details,
                opponent,
                Some(controller),
            ),
            None
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &details,
                controller,
                Some(opponent),
            ),
            None
        );
        let wrong_zone_details = super::super::ZoneDetails::departure(
            None,
            Some(facts(3, controller, Zone::Battlefield, vec![CardType::Creature])),
            false,
            None,
        );
        assert_eq!(
            matches_leave_graveyard_details(
                &leave_sub,
                observer,
                obj(3, 1),
                Zone::Exile,
                &wrong_zone_details,
                controller,
                Some(controller),
            ),
            None
        );
    }

    #[test]
    fn counter_removed_legacy_enforces_kind_amount_and_last_only() {
        let controller = SeatId(0);
        let permanent = facts(12, controller, Zone::Battlefield, vec![CardType::Creature]);
        let vanishing = TriggerEvent::CounterRemoved {
            kind: Some(crate::game::artifacts::CounterKind::Time),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            }),
            last_only: true,
        };
        let last_time = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 1,
            counter_range: Some((1, 0)),
        };
        let non_last_time = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 1,
            counter_range: Some((2, 1)),
        };
        let wrong_kind = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "+1/+1",
            amount: 1,
            counter_range: Some((1, 0)),
        };
        let zero_removed = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 0,
            counter_range: Some((1, 1)),
        };
        let replay = Occurrence::CounterRemoved {
            subject: &permanent,
            counter: "time",
            amount: 1,
            counter_range: None,
        };

        assert_eq!(
            last_time.context(EventId(42)),
            TriggerContext::CounterRemoved {
                event: EventId(42),
                subject: obj(12, 1),
            }
        );
        assert!(last_time.matches_legacy(occ_host(), &vanishing, obj(12, 1), controller));
        assert!(!non_last_time.matches_legacy(occ_host(), &vanishing, obj(12, 1), controller));
        assert!(!wrong_kind.matches_legacy(occ_host(), &vanishing, obj(12, 1), controller));
        assert!(!zero_removed.matches_legacy(occ_host(), &vanishing, obj(12, 1), controller));
        assert!(replay.matches_legacy(occ_host(), &vanishing, obj(12, 1), controller));
    }

    #[test]
    fn wave4_saga_chapter_legacy_uses_lore_crossing_semantics() {
        let controller = SeatId(0);
        let saga = facts(20, controller, Zone::Battlefield, vec![CardType::Enchantment]);

        assert!(saga_chapter_reached("lore", 0, 1, 1));
        assert!(saga_chapter_reached("lore", 1, 3, 2));
        assert!(saga_chapter_reached("lore", 1, 3, 3));
        assert!(!saga_chapter_reached("lore", 2, 3, 2));
        assert!(!saga_chapter_reached("lore", 0, 1, 2));
        assert!(!saga_chapter_reached("+1/+1", 0, 1, 1));
        assert!(!saga_chapter_reached("lore", 0, 1, 0));

        let jump = Occurrence::CounterPlaced {
            subject: &saga,
            counter: "lore",
            amount: 2,
            counter_range: Some((1, 3)),
            actor: None,
        };
        assert!(!jump.matches_legacy(occ_host(), &TriggerEvent::SagaChapter { chapter: 1 }, obj(20, 1), controller));
        assert!(jump.matches_legacy(occ_host(), &TriggerEvent::SagaChapter { chapter: 2 }, obj(20, 1), controller));
        assert!(jump.matches_legacy(occ_host(), &TriggerEvent::SagaChapter { chapter: 3 }, obj(20, 1), controller));
        assert!(!jump.matches_legacy(occ_host(), &TriggerEvent::SagaChapter { chapter: 2 }, obj(21, 1), controller));

        let replay = Occurrence::CounterPlaced {
            subject: &saga,
            counter: "lore",
            amount: 1,
            counter_range: None,
            actor: None,
        };
        assert!(replay.matches_legacy(occ_host(), &TriggerEvent::SagaChapter { chapter: 1 }, obj(20, 1), controller));
        assert!(!replay.matches_legacy(occ_host(), &TriggerEvent::SagaChapter { chapter: 0 }, obj(20, 1), controller));
    }

    #[test]
    fn graveyard_dies_observer_eligibility_and_zone_isolation() {
        use crate::game::events::death_observers::{
            DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter, matches_dies_observer,
        };
        use crate::game::events::departures::DepartureReceipt;
        use crate::game::events::subscriptions::StepPlayer;

        let owner_filter = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            ..DiesObserverFilter::default()
        };
        let attached_filter = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            ..DiesObserverFilter::default()
        };
        let self_inc_filter = DiesObserverFilter {
            subject: DiesSubjectFilter::SelfIncarnation,
            ..DiesObserverFilter::default()
        };

        // Eligible graveyard observer fires from Graveyard.
        assert!(dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        // Battlefield-only observer never leaks into Graveyard (and vice versa).
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Battlefield,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Battlefield,
            Zone::Battlefield,
            false,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        // Zone mismatch, face-down, phased-out, and battlefield-only subjects rejected.
        assert!(!dies_observer_eligible(
            Zone::Hand,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            true,
            false,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            true,
            SourceRoster::Graveyard,
            &owner_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &attached_filter,
        ));
        assert!(!dies_observer_eligible(
            Zone::Graveyard,
            Zone::Graveyard,
            false,
            false,
            SourceRoster::Graveyard,
            &self_inc_filter,
        ));

        // Graveyard observer matches DepartureReceipt with counters_before across serde roundtrip.
        let gy_observer = Observer {
            source: obj(50, 2),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Graveyard,
        };
        let dying = obj(20, 1);
        let receipt_json = serde_json::json!({
            "before": {
                "object": dying,
                "origin": "battlefield",
                "definition": "test-creature",
                "owner": 0,
                "controller": 0,
                "physical": 100,
                "commander": null
            },
            "event": 42,
            "destination": "graveyard",
            "arrival": { "id": 20, "incarnation": 2 },
            "cause": { "kind": "move" },
            "facts": {
                "effective": {
                    "reference": dying,
                    "zone": "battlefield",
                    "controller": 0,
                    "name": "Test Creature",
                    "types": ["creature"],
                    "subtypes": [],
                    "legendary": false,
                    "colors": [],
                    "power": 2,
                    "toughness": 2,
                    "keywords": []
                },
                "counters_before": { "+1/+1": 1 }
            }
        });
        let receipt: DepartureReceipt = serde_json::from_value(receipt_json).unwrap();
        let roundtrip: DepartureReceipt =
            serde_json::from_str(&serde_json::to_string(&receipt).unwrap()).unwrap();
        assert_eq!(roundtrip.counters_before().and_then(|m| m.get("+1/+1")), Some(&1));

        let counter_owner_filter = DiesObserverFilter {
            owner: DiesOwnerRelation::SourceOwner,
            required_counter: Some(crate::game::artifacts::CounterKind::PlusOnePlusOne),
            ..DiesObserverFilter::default()
        };
        assert!(self::matches_dies_observer(
            &roundtrip,
            gy_observer,
            &counter_owner_filter,
            roundtrip.counters_before(),
        ));
        assert!(!self::matches_dies_observer(
            &roundtrip,
            gy_observer,
            &counter_owner_filter,
            None,
        ));
        let other_owner = Observer {
            owner: SeatId(1),
            controller: SeatId(1),
            ..gy_observer
        };
        assert!(!self::matches_dies_observer(
            &roundtrip,
            other_owner,
            &counter_owner_filter,
            roundtrip.counters_before(),
        ));

        // Upkeep step subscriptions stay strictly isolated to their declared SourceRoster zone.
        let gy_upkeep = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Owner,
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        let bf_upkeep = Subscription {
            source: SourceRoster::Battlefield,
            ..gy_upkeep.clone()
        };
        assert!(
            match_actual_step(&gy_upkeep, gy_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_some()
        );
        assert!(
            match_actual_step(&bf_upkeep, gy_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        let cmd_observer = Observer {
            zone: Zone::Command,
            ..gy_observer
        };
        let cmd_upkeep = Subscription {
            source: SourceRoster::Command,
            ..gy_upkeep.clone()
        };
        assert!(
            match_actual_step(&cmd_upkeep, cmd_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_some()
        );
        assert!(
            match_actual_step(&cmd_upkeep, gy_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        assert!(
            match_actual_step(&bf_upkeep, cmd_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        assert!(
            match_actual_step(&gy_upkeep, cmd_observer, EventId(7), 1, SeatId(0), Step::Upkeep)
                .unwrap()
                .is_none()
        );
        let stack_spell = facts(90, SeatId(0), Zone::Stack, vec![CardType::Creature]);
        let cmd_cast_event = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Command,
            timing: Timing::SpellCast {
                subject: super::super::SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        });
        assert!(
            Occurrence::Cast(&stack_spell)
                .matching_subscription_in(occ_host(), &cmd_cast_event, obj(50, 2), SeatId(0), SourceRoster::Command)
                .is_some()
        );
        assert!(
            Occurrence::Cast(&stack_spell)
                .matching_subscription_in(occ_host(), &cmd_cast_event, obj(50, 2), SeatId(0), SourceRoster::Battlefield)
                .is_none()
        );
    }

    #[test]
    fn command_cast_observer_rejects_wrong_controller_source_and_subtype() {
        let source = obj(50, 2);
        let seat = SeatId(0);
        let subscription = Subscription {
            source: SourceRoster::Command,
            timing: Timing::other_subtype_spell_by_controller("vampire"),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(super::super::InterveningCondition::SourceInZone { zone: Zone::Command }),
        };
        subscription.validate().unwrap();
        let event = TriggerEvent::Subscription(subscription);
        let restored: TriggerEvent = serde_json::from_slice(&serde_json::to_vec(&event).unwrap()).unwrap();
        let mut spell = facts(90, seat, Zone::Stack, vec![CardType::Creature]);
        spell.subtypes = vec!["Vampire".into()];
        let matched = |facts: &CharacteristicFacts, roster| {
            Occurrence::Cast(facts).matching_subscription_in(occ_host(), &restored, source, seat, roster).is_some()
        };
        assert!(matched(&spell, SourceRoster::Command));
        assert!(!matched(&spell, SourceRoster::Battlefield));
        spell.controller = SeatId(1);
        assert!(!matched(&spell, SourceRoster::Command));
        spell.controller = seat;
        spell.subtypes.clear();
        assert!(!matched(&spell, SourceRoster::Command));
        spell.subtypes.push("Vampire".into());
        spell.reference = source;
        assert!(!matched(&spell, SourceRoster::Command));
    }

    #[test]
    fn counter_removed_last_only_uses_real_before_and_after_counts() {
        let controller = SeatId(0);
        let subject = obj(31, 1);
        let permanent = facts(31, controller, Zone::Battlefield, vec![CardType::Creature]);
        let vanishing_timing = Timing::CounterRemoved {
            owner_only: false,
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("time".into()),
            last_only: true,
            exile_source: false,
        };

        // Direct matches_counter_removed checks: only after == 0 fires for last_only.
        assert!(matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            1,
            0,
        ));
        assert!(matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            3,
            0,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            3,
            2,
        ));

        // Rewind from live baseline recovers each committed event's real (before, after).
        let later_remove = Event {
            id: EventId(11),
            cause: None,
            kind: EventKind::CounterRemoved {
                subject,
                counter: "time".into(),
                amount: 1,
                payment: None, actor: None,
            },
        };
        let later_place = Event {
            id: EventId(12),
            cause: None,
            kind: EventKind::CounterPlaced {
                subject,
                counter: "time".into(),
                amount: 1,
                actor: None,
                was_creature: None,
                recipient_controller: None,
            },
        };
        // Batched removals (10 then 11) with final live count 0:
        // event 10 removed from 2 -> 1 (must NOT fire last_only),
        // event 11 removed from 1 -> 0 (MUST fire last_only).
        let range_first = rewind_counter_removed_range(
            0,
            None,
            std::iter::once(&later_remove),
            subject,
            "time",
            1,
        );
        assert_eq!(range_first, Some((2, 1)));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            range_first.unwrap().0,
            range_first.unwrap().1,
        ));

        // Removal followed by placement (live count 1) still recovers (1, 0).
        let range_before_place = rewind_counter_removed_range(
            1,
            None,
            std::iter::once(&later_place),
            subject,
            "time",
            1,
        );
        assert_eq!(range_before_place, Some((1, 0)));
        assert!(matches_counter_removed(
            &vanishing_timing,
            subject,
            controller,
            &permanent,
            "time",
            range_before_place.unwrap().0,
            range_before_place.unwrap().1,
        ));

        // Departure baseline ignores events at or after departure event id.
        let post_dep_place = Event {
            id: EventId(15),
            cause: None,
            kind: EventKind::CounterPlaced {
                subject,
                counter: "time".into(),
                amount: 2,
                actor: None,
                was_creature: None,
                recipient_controller: None,
            },
        };
        let range_departed = rewind_counter_removed_range(
            0,
            Some(EventId(15)),
            [&later_remove, &post_dep_place].into_iter(),
            subject,
            "time",
            1,
        );
        assert_eq!(range_departed, Some((2, 1)));
    }

    #[test]
    fn panharmonicon_and_roaming_throne_multiply_triggers_with_cr603_2d_guards() {
        use crate::game::artifacts::continuous::{
            AttachedFormChange, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
            CardProvenance, ContinuousModifier, ControllerRelation, ManaCost, Operation,
            TargetRequirement, fixture_catalog_v6,
        };
        use crate::game::layers::Modifier;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const PANHARMONICON: &str = "50000000-0000-0000-0000-000000000001";
        const ROAMING_THRONE: &str = "50000000-0000-0000-0000-000000000002";
        const ETB_WIZARD: &str = "50000000-0000-0000-0000-000000000003";
        const ETB_WATCHER: &str = "50000000-0000-0000-0000-000000000004";
        const ENCHANTMENT_ENTRY: &str = "50000000-0000-0000-0000-000000000005";
        const NON_WIZARD: &str = "50000000-0000-0000-0000-000000000006";
        const HUMBLE_EQUIP: &str = "50000000-0000-0000-0000-000000000007";

        let base_card = |id: &str, name: &str, types: Vec<CardType>, subtypes: Vec<&str>| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: types.clone(),
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: subtypes.into_iter().map(Into::into).collect(),
                power: types.contains(&CardType::Creature).then_some(2),
                toughness: types.contains(&CardType::Creature).then_some(2),
                keywords: Vec::new(),
                colors: Vec::new(),
                color_identity: Vec::new(),
                mana_cost: Some(ManaCost {
                    generic: 4,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{id}:fixture:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }],
                source: CardProvenance {
                    oracle_source_hash: "a".repeat(64),
                    rulings_source_hash: "b".repeat(64),
                    card_program_fingerprint: "c".repeat(64),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };

        let mut panharmonicon =
            base_card(PANHARMONICON, "Panharmonicon", vec![CardType::Artifact], vec![]);
        panharmonicon.abilities.push(AbilityDefinition {
            id: format!("{PANHARMONICON}:fixture:mult"),
            kind: AbilityKind::TriggerMultiplier {
                additional_count: 1,
                exclude_self: false,
                predicate: TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut roaming_throne = base_card(
            ROAMING_THRONE,
            "Roaming Throne",
            vec![CardType::Artifact, CardType::Creature],
            vec!["Golem"],
        );
        roaming_throne.abilities.push(AbilityDefinition {
            id: format!("{ROAMING_THRONE}:fixture:mult"),
            kind: AbilityKind::TriggerMultiplier {
                additional_count: 1,
                exclude_self: true,
                predicate: TriggerMultiplierPredicate::AnotherCreatureOfChosenType,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        roaming_throne.abilities.push(AbilityDefinition {
            id: format!("{ROAMING_THRONE}:fixture:etb"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut etb_wizard = base_card(
            ETB_WIZARD,
            "ETB Wizard",
            vec![CardType::Creature],
            vec!["Wizard"],
        );
        etb_wizard.abilities.push(AbilityDefinition {
            id: format!("{ETB_WIZARD}:fixture:etb"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut etb_watcher = base_card(
            ETB_WATCHER,
            "ETB Watcher",
            vec![CardType::Creature],
            vec!["Wizard"],
        );
        etb_watcher.abilities.push(AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{ETB_WATCHER}:fixture:watch"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::EnteredBattlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    },
                },
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });

        let enchantment_entry = base_card(
            ENCHANTMENT_ENTRY,
            "Plain Enchantment",
            vec![CardType::Enchantment],
            vec![],
        );

        let mut non_wizard = base_card(
            NON_WIZARD,
            "ETB Bear",
            vec![CardType::Creature],
            vec!["Bear"],
        );
        non_wizard.abilities.push(AbilityDefinition {
            id: format!("{NON_WIZARD}:fixture:etb"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        let mut humble_equip = base_card(
            HUMBLE_EQUIP,
            "Humble Equipment",
            vec![CardType::Artifact],
            vec!["equipment"],
        );
        humble_equip.abilities.extend([
            AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{HUMBLE_EQUIP}:fixture:loss"),
                kind: AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::AttachedObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Artifact],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection: Vec::new(),
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: vec![
                            AttachedFormChange::AddCardType {
                                card_type: CardType::Creature,
                            },
                            AttachedFormChange::RemoveAllAbilities,
                        ],
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                        station_symbols: None,
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{HUMBLE_EQUIP}:fixture:equip"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                }],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            },
        ]);

        // Validation rejects out-of-range additional_count and non-permanent shell.
        let mut zero_mult = panharmonicon.clone();
        zero_mult.abilities[1].kind = AbilityKind::TriggerMultiplier {
            additional_count: 0,
            exclude_self: false,
            predicate: TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
        };
        assert!(fixture_catalog_v6(vec![zero_mult]).is_err());

        let mut huge_mult = panharmonicon.clone();
        huge_mult.abilities[1].kind = AbilityKind::TriggerMultiplier {
            additional_count: 17,
            exclude_self: false,
            predicate: TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
        };
        assert!(fixture_catalog_v6(vec![huge_mult]).is_err());

        let mut instant_mult = base_card("50000000-0000-0000-0000-000000000099", "Bad", vec![CardType::Instant], vec![]);
        instant_mult.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        instant_mult.abilities.push(panharmonicon.abilities[1].clone());
        instant_mult.abilities[1].id = "50000000-0000-0000-0000-000000000099:fixture:mult".into();
        assert!(fixture_catalog_v6(vec![instant_mult]).is_err());

        let catalog = fixture_catalog_v6(vec![
            panharmonicon,
            roaming_throne,
            etb_wizard,
            etb_watcher,
            enchantment_entry,
            non_wizard,
            humble_equip,
        ])
        .unwrap();

        let make_state = |cards: Vec<(&str, SeatId, Zone)>| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "trigger-multiplier-tests".into(),
                    seed: 42,
                    first_player: A,
                    config: GameConfig::default(),
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: cards
                        .into_iter()
                        .map(|(definition, controller, zone)| FixtureCard {
                            definition: definition.into(),
                            owner: controller,
                            controller,
                            zone,
                            tapped: false,
                            commander: false,
                        })
                        .collect(),
                },
            )
            .unwrap()
        };

        let fire_entry = |state: &mut State, entered: ObjectRef, source: ObjectRef, ability: &str| {
            let before = state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source) && t.ability == ability)
                .count();
            let entry_facts = current_characteristics(state, &catalog, entered)
                .unwrap()
                .unwrap();
            let event = emit(
                state,
                EventKind::ZoneChanged {
                    from: None,
                    origin: Zone::Hand,
                    to: Some(entered),
                    destination: Zone::Battlefield,
                    entry: Some(entry_facts.clone()),
                    details: None,
                },
            )
            .unwrap();
            discover(state, &catalog, event, Occurrence::Entry(&entry_facts)).unwrap();
            let after = state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source) && t.ability == ability)
                .count();
            after - before
        };

        let self_etb_ability = format!("{ETB_WIZARD}:fixture:etb");
        let watcher_ability = format!("{ETB_WATCHER}:fixture:watch");

        // 0 Panharmonicons -> 1x.
        let mut s0 = make_state(vec![(ETB_WIZARD, A, Zone::Battlefield)]);
        let w0 = s0.battlefield().next().unwrap().reference();
        assert_eq!(fire_entry(&mut s0, w0, w0, &self_etb_ability), 1);

        // 1 Panharmonicon -> 2x.
        let mut s1 = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let w1 = s1
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s1, w1, w1, &self_etb_ability), 2);

        // 2 Panharmonicons -> 3x (additive stacking).
        let mut s2 = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let w2 = s2
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s2, w2, w2, &self_etb_ability), 3);

        // ability_loss_at suppresses Panharmonicon -> 1x.
        let mut s_loss = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (HUMBLE_EQUIP, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let p_loss = s_loss
            .battlefield()
            .find(|c| c.definition == PANHARMONICON)
            .unwrap()
            .reference();
        let eq_loss = s_loss
            .battlefield()
            .find(|c| c.definition == HUMBLE_EQUIP)
            .unwrap()
            .reference();
        let w_loss = s_loss
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        s_loss.attach_to_object(eq_loss, p_loss).unwrap();
        assert_eq!(fire_entry(&mut s_loss, w_loss, w_loss, &self_etb_ability), 1);

        // Phased-out Panharmonicon does not multiply -> 1x.
        let mut s_phased = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let p_phased = s_phased
            .battlefield()
            .find(|c| c.definition == PANHARMONICON)
            .unwrap()
            .reference();
        let w_phased = s_phased
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        s_phased.object_mut(p_phased).unwrap().phased_out = true;
        assert_eq!(
            fire_entry(&mut s_phased, w_phased, w_phased, &self_etb_ability),
            1
        );

        // Non-artifact/non-creature enchantment ETB is NOT multiplied -> 1x.
        let mut s_ench = make_state(vec![
            (PANHARMONICON, A, Zone::Battlefield),
            (ETB_WATCHER, A, Zone::Battlefield),
            (ENCHANTMENT_ENTRY, A, Zone::Battlefield),
        ]);
        let watcher_e = s_ench
            .battlefield()
            .find(|c| c.definition == ETB_WATCHER)
            .unwrap()
            .reference();
        let ench = s_ench
            .battlefield()
            .find(|c| c.definition == ENCHANTMENT_ENTRY)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s_ench, ench, watcher_e, &watcher_ability), 1);

        // CR 603.2d and Panharmonicon ruling 2021-03-19 (row 37381): controller
        // of the triggered permanent matters. The entrant may belong to either seat.
        // Each row emits one entry. Inspect both the watcher and the entrant's
        // own trigger so granting an extra trigger to every player also fails.
        for (multiplier, observer, entrant, watcher_count, self_count) in [
            (A, B, A, 1, 2),
            (A, B, B, 1, 1),
            (A, A, A, 2, 2),
            (A, A, B, 2, 1),
            (B, B, A, 2, 1),
        ] {
            let mut state = make_state(vec![
                (PANHARMONICON, multiplier, Zone::Battlefield),
                (ETB_WATCHER, observer, Zone::Battlefield),
                (ETB_WIZARD, entrant, Zone::Battlefield),
            ]);
            let watcher = state
                .battlefield()
                .find(|card| card.definition == ETB_WATCHER)
                .unwrap()
                .reference();
            let wizard = state
                .battlefield()
                .find(|card| card.definition == ETB_WIZARD)
                .unwrap()
                .reference();
            assert_eq!(state.events.triggers.waiting().count(), 0);
            assert_eq!(
                fire_entry(&mut state, wizard, watcher, &watcher_ability),
                watcher_count,
                "watcher count: multiplier {multiplier:?}, watcher {observer:?}, entrant {entrant:?}"
            );
            let waiting = state.events.triggers.waiting().collect::<Vec<_>>();
            assert_eq!(waiting.len(), watcher_count + self_count);
            let cause = waiting[0].cause;
            for trigger in &waiting {
                assert_eq!(trigger.cause, cause);
                assert_eq!(trigger.context, TriggerContext::Entry { permanent: wizard });
            }
            for (source, controller, ability, expected) in [
                (watcher, observer, &watcher_ability, watcher_count),
                (wizard, entrant, &self_etb_ability, self_count),
            ] {
                assert_eq!(
                    waiting
                        .iter()
                        .filter(|t| {
                            t.source == Some(source)
                                && t.controller == controller
                                && t.ability.as_str() == ability.as_str()
                        })
                        .count(),
                    expected,
                    "wrong source, controller or ability for {ability}"
                );
            }
        }

        // Roaming Throne fails closed without chosen_creature_type -> 1x.
        let mut s_rt_unset = make_state(vec![
            (ROAMING_THRONE, A, Zone::Hand),
            (ETB_WIZARD, A, Zone::Battlefield),
        ]);
        let rt_hand = s_rt_unset
            .objects_in(A, Zone::Hand)
            .first()
            .copied()
            .unwrap();
        let rt_unset = s_rt_unset
            .move_object(s_rt_unset.card(rt_hand).unwrap().reference(), Zone::Battlefield, None)
            .unwrap();
        let w_unset = s_rt_unset
            .battlefield()
            .find(|c| c.definition == ETB_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(
            fire_entry(&mut s_rt_unset, w_unset, w_unset, &self_etb_ability),
            1
        );

        // Roaming Throne with "Wizard" doubles another Wizard (2x), excludes self (1x),
        // and ignores non-Wizard creatures (1x).
        let throne_etb = format!("{ROAMING_THRONE}:fixture:etb");
        let bear_etb = format!("{NON_WIZARD}:fixture:etb");
        s_rt_unset
            .install_entry_creature_type(rt_unset, "Wizard")
            .unwrap();
        assert_eq!(
            fire_entry(&mut s_rt_unset, w_unset, w_unset, &self_etb_ability),
            2
        );
        assert_eq!(
            fire_entry(&mut s_rt_unset, rt_unset, rt_unset, &throne_etb),
            1
        );
        let mut s_rt_bear = make_state(vec![
            (ROAMING_THRONE, A, Zone::Hand),
            (NON_WIZARD, A, Zone::Battlefield),
        ]);
        let rt_bear_hand = s_rt_bear
            .objects_in(A, Zone::Hand)
            .first()
            .copied()
            .unwrap();
        let rt_bear = s_rt_bear
            .move_object(s_rt_bear.card(rt_bear_hand).unwrap().reference(), Zone::Battlefield, None)
            .unwrap();
        s_rt_bear
            .install_entry_creature_type(rt_bear, "Wizard")
            .unwrap();
        let bear = s_rt_bear
            .battlefield()
            .find(|c| c.definition == NON_WIZARD)
            .unwrap()
            .reference();
        assert_eq!(fire_entry(&mut s_rt_bear, bear, bear, &bear_etb), 1);
    }

    fn w8_base_card(
        id: &str,
        name: &str,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        colors: Vec<crate::game::artifacts::ManaColor>,
        legendary: bool,
        power: Option<i32>,
    ) -> CardDefinition {
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
            ActivationSpec, ActivationTiming, CardProvenance, ManaCost, ManaOutput, Operation,
        };
        let is_land = types.contains(&CardType::Land);
        let is_spell = types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
        let abilities = if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:fixture:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: if is_spell {
                    vec![Operation::Draw { amount: 1 }]
                } else {
                    Vec::new()
                },
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: types,
            world: false,
            legendary,
            snow: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power,
            toughness: power,
            keywords: Vec::new(),
            color_identity: colors.clone(),
            colors,
            mana_cost: if is_land {
                None
            } else {
                Some(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                })
            },
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: "a".repeat(64),
                rulings_source_hash: "b".repeat(64),
                card_program_fingerprint: "c".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn w8_state(catalog: &Catalog, cards: Vec<(&str, SeatId, Zone)>) -> State {
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let mut stack_cards = Vec::new();
        let fixture_cards = cards
            .into_iter()
            .map(|(definition, controller, zone)| {
                let fixture_zone = if zone == Zone::Stack {
                    stack_cards.push((definition, controller));
                    Zone::Hand
                } else {
                    zone
                };
                FixtureCard {
                    definition: definition.into(),
                    owner: controller,
                    controller,
                    zone: fixture_zone,
                    tapped: false,
                    commander: false,
                }
            })
            .collect();
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "w8-occurrences-tests".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: fixture_cards,
            },
        )
        .unwrap();
        for (definition, controller) in stack_cards {
            let reference = state
                .objects_in(controller, Zone::Hand)
                .iter()
                .copied()
                .filter_map(|id| state.card(id))
                .find(|card| card.definition == definition)
                .unwrap()
                .reference();
            state
                .move_object(reference, Zone::Stack, Some(controller))
                .unwrap();
        }
        state
    }

    fn w8_spec(source: ObjectRef, controller: SeatId, card: &str) -> TriggerSpec {
        TriggerSpec {
            source: Some(source),
            controller,
            card: card.into(),
            ability: format!("{card}:fixture:trig"),
        }
    }

    fn w8_emit_entry(state: &mut State, catalog: &Catalog, entered: ObjectRef) -> (EventId, TriggerContext) {
        let entry_facts = current_characteristics(state, catalog, entered)
            .unwrap()
            .unwrap();
        let event = emit(
            state,
            EventKind::ZoneChanged {
                from: None,
                origin: Zone::Hand,
                to: Some(entered),
                destination: Zone::Battlefield,
                entry: Some(entry_facts),
                details: None,
            },
        )
        .unwrap();
        (event, TriggerContext::Entry { permanent: entered })
    }

    fn w8_emit_departure(
        state: &mut State,
        catalog: &Catalog,
        departed: ObjectRef,
        destination: Zone,
    ) -> EventId {
        let before = current_characteristics(state, catalog, departed)
            .unwrap()
            .unwrap();
        emit(
            state,
            EventKind::ZoneChanged {
                from: Some(departed),
                origin: Zone::Battlefield,
                to: None,
                destination,
                entry: None,
                details: Some(super::super::ZoneDetails {
                    chosen_entry_type: None,
                    before: Some(before),
                    token: false,
                    mana_value: Some(2),
                    commander: None,
                    kicked_entry: None,
                    entered_tapped: None,
                    paid_entry_copy: None,
                    unpaid_tribute_link: None,
                    madness_cast: None,
                    entry_paid_method: None,
                    promised_gift: None,
                    equipped: None,
                    blocking_before: None,
                    controller_attachments: Vec::new(),
                    sacrificed: false,
                    milled: false,
                    entered_face_down: false,
                    participants: None,
                }),
            },
        )
        .unwrap()
    }

    #[test]
    fn exiling_owned_graveyard_cards_binds_only_the_matching_members() {
        use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{ZoneProgress, ZoneProposal, prepare_zone_change, commit_zone_change};

        let a = SeatId(0);
        let b = SeatId(1);
        let id = "60000000-0000-0000-0000-000000000091";
        let mut card = w8_base_card(id, "Graveyard Observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        card.abilities.push(fixture_ability(format!("{id}:trigger"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                cardinality: Cardinality::OneOrMore,
                ..sub(Timing::LeaveGraveyard {
                    owner: PlayerRelation::Controller, active_player_only: false,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard], ..ObjectPredicate::default()
                    },
                    destination: Some(Zone::Exile),
                })
            }),
        }, vec![], vec![Operation::CounterSourceByArrivalCount]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id,a,Zone::Battlefield), (id,a,Zone::Graveyard), (id,a,Zone::Graveyard),
            (id,a,Zone::Graveyard), (id,b,Zone::Graveyard),
        ]);
        let prior = |state: &State, seat, index| {
            state.card(state.objects_in(seat, Zone::Graveyard)[index]).unwrap().reference()
        };
        let first = prior(&state, a, 0);
        let second = prior(&state, a, 1);
        let hand = prior(&state, a, 2);
        let other = prior(&state, b, 0);
        let proposals = [(first,Zone::Exile), (second,Zone::Exile), (hand,Zone::Hand), (other,Zone::Exile)]
            .into_iter().map(|(object, destination)| {
                ZoneProposal::for_object(&state, object, destination, None).unwrap()
            }).collect();
        let ZoneProgress::Complete(draft) = prepare_zone_change(&state, &catalog, proposals).unwrap()
            else { panic!("ordinary moves should require no choice") };
        commit_zone_change(&mut state, &catalog, draft).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap();
        assert_eq!(state.events.triggers.waiting().count(), 1);
        let Some(EventKind::ZoneCohort { members }) = event_kind_at(&state, trigger.cause)
            else { panic!("expected precise exile membership") };
        assert_eq!(members.iter().map(|row| row.subject).collect::<Vec<_>>(), vec![first, second]);
        validate_trigger_receipt(&state, &catalog, trigger).unwrap();
    }

    #[test]
    fn face_down_entry_receipt_filters_actual_arrivals_and_survives_turning_up() {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{ZoneProgress, ZoneProposal, prepare_zone_change, commit_zone_change};
        use crate::game::state::FaceDownForm;

        let observer_id = "60000000-0000-0000-0000-000000000088";
        let creature_id = "60000000-0000-0000-0000-000000000089";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut observer = w8_base_card(observer_id, "Entry Observer", vec![CardType::Enchantment],
            vec![], vec![], false, None);
        observer.abilities.push(fixture_ability(format!("{observer_id}:trigger"),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::FaceDownEntry {
                    predicate: ObjectPredicate {
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Creature],
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                })),
            }, vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let creature = w8_base_card(creature_id, "Example Creature", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let catalog = fixture_catalog_v6(vec![observer, creature]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (observer_id,a,Zone::Battlefield), (creature_id,a,Zone::Hand),
            (creature_id,a,Zone::Library), (creature_id,b,Zone::Library),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let ordinary = state.card(state.objects_in(a, Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, ordinary, Zone::Battlefield, Some(a)).unwrap();
        let ZoneProgress::Complete(draft) =
            prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else { panic!("ordinary entry needs no choice") };
        commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert!(!has_waiting_triggers(&state));

        for player in [b, a] {
            let hidden = state.card(state.objects_in(player, Zone::Library)[0]).unwrap().reference();
            super::super::zone::enter_face_down(
                &mut state, &catalog, player, hidden, FaceDownForm::Manifest, None,
            ).unwrap();
            if player == b {
                assert!(!has_waiting_triggers(&state));
            }
        }
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(state.events.triggers.waiting().count(), 1);
        let TriggerContext::SubscribedZone { subject, event } = trigger.context
            else { panic!("expected exact arrival receipt") };
        assert!(matches!(event_kind_at(&state, event),
            Some(EventKind::ZoneChanged {
                from: None, origin: Zone::Library, to: Some(to),
                entry: Some(facts), details: Some(details), ..
            }) if *to == subject && facts.reference == subject
                && facts.name != "Example Creature" && details.entered_face_down));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        state.turn_face_down_face_up(&catalog, a, subject, None).unwrap();
        assert!(!state.object(subject).unwrap().face_down);
        validate_trigger_receipt(&state, &catalog, &trigger).unwrap();
    }

    #[test]
    fn conditional_trigger_grant_checks_the_live_roster_at_discovery() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, ControllerRelation, ObjectPredicate};
        use crate::game::artifacts::quantity::{PublicCondition, ConditionSubject, QueryDomain, QueryQuantity, QueryReduction};
        let source = "60000000-0000-0000-0000-000000000081";
        let other = "60000000-0000-0000-0000-000000000082";
        let a = SeatId(0);
        let b = SeatId(1);
        let grant = fixture_ability(format!("{source}:grant"),
            AbilityKind::ConditionalTriggerGrant {
                ability: format!("{source}:trigger"),
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    minimum: 1,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                        predicate: ObjectPredicate {
                            controller: ControllerRelation::ContextController,
                            zones: vec![Zone::Battlefield], subtypes_all:vec!["cleric".into()], ..Default::default()
                        }
                    },
                },
            }, vec![], vec![]);
        let mut provider = w8_base_card(source, "Observer", vec![CardType::Artifact], vec![], vec![], false,None);
        let mut bad = provider.clone();
        bad.abilities.push(grant.clone());
        assert!(fixture_catalog_v6(vec![bad]).is_err());
        let key = format!("{source}:trigger");
        provider.abilities.push(fixture_ability(key.clone(), AbilityKind::Triggered {
            event: TriggerEvent::SpellCast { predicate: ObjectPredicate {
                zones: vec![Zone::Stack], ..Default::default()
            }},
        }, vec![], vec![crate::game::artifacts::Operation::Draw { amount: 1 }]));
        provider.abilities.push(grant);
        let catalog = fixture_catalog_v6(vec![provider,
            w8_base_card(other,"Body",vec![CardType::Creature],vec!["cleric"],vec![],false,Some(1)),
        ]).unwrap();
        let mut state = w8_state(&catalog, vec![(source,a,Zone::Battlefield),(other,b,Zone::Battlefield)]);
        let cleric = state.battlefield().find(|c| c.definition == other).unwrap().reference();
        let enabled = |state: &State| source_trigger_enabled(state,&catalog,
            state.battlefield().find(|c| c.definition == source).unwrap(),
            np_rules_events_occurrences::host::LiveAbilityPrograms::single(&catalog.card(source).unwrap().abilities),&key).unwrap();
        assert!(!enabled(&state));
        state.change_control(cleric,a).unwrap();
        assert!(enabled(&state));
        state.object_mut(cleric).unwrap().phased_out = true;
        assert!(!enabled(&state));
    }

    #[test]
    fn trigger_multiplier_v2_covers_named_staples_and_cr603_2d_guards() {
        use crate::game::artifacts::{
            ManaColor, TriggerMultiplierFaction, TriggerMultiplierPredicateV2,
            TriggerMultiplierRuleV2, fixture_catalog, fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const ALLY: &str = "60000000-0000-0000-0000-000000000001";
        const ELEMENTAL: &str = "60000000-0000-0000-0000-000000000002";
        const COLORLESS_PERM: &str = "60000000-0000-0000-0000-000000000003";
        const COLORED_SPELL: &str = "60000000-0000-0000-0000-000000000004";
        const SHAMAN: &str = "60000000-0000-0000-0000-000000000005";
        const WIZARD: &str = "60000000-0000-0000-0000-000000000006";
        const LAND: &str = "60000000-0000-0000-0000-000000000007";
        const CLOUD: &str = "60000000-0000-0000-0000-000000000008";
        const EQUIPMENT: &str = "60000000-0000-0000-0000-000000000009";
        const COLORLESS_SPELL: &str = "60000000-0000-0000-0000-00000000000a";

        let defs = vec![
            w8_base_card(ALLY, "Ally Creature", vec![CardType::Creature], vec!["Ally"], vec![ManaColor::White], false, Some(2)),
            w8_base_card(ELEMENTAL, "Elemental", vec![CardType::Creature], vec!["Elemental"], vec![ManaColor::Red], false, Some(3)),
            w8_base_card(COLORLESS_PERM, "Echoes Permanent", vec![CardType::Enchantment], vec![], vec![], false, None),
            w8_base_card(COLORED_SPELL, "Colored Instant", vec![CardType::Instant], vec![], vec![ManaColor::Blue], false, None),
            w8_base_card(SHAMAN, "Shaman", vec![CardType::Creature], vec!["Shaman"], vec![ManaColor::Red], false, Some(1)),
            w8_base_card(WIZARD, "Wizard", vec![CardType::Creature], vec!["Wizard"], vec![ManaColor::Blue], false, Some(1)),
            w8_base_card(LAND, "Forest", vec![CardType::Land], vec!["Forest"], vec![], false, None),
            w8_base_card(CLOUD, "Cloud", vec![CardType::Creature], vec!["Human", "Soldier"], vec![ManaColor::White], true, Some(2)),
            w8_base_card(EQUIPMENT, "Sword", vec![CardType::Artifact], vec!["Equipment"], vec![], false, None),
            w8_base_card(COLORLESS_SPELL, "Eldrazi Instant", vec![CardType::Instant], vec![], vec![], false, None),
        ];
        let catalog = fixture_catalog_v6(defs.clone()).unwrap();
        let catalog_v3 = fixture_catalog(defs).unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (ALLY, A, Zone::Battlefield),
                (ALLY, B, Zone::Battlefield),
                (ELEMENTAL, A, Zone::Battlefield),
                (ELEMENTAL, A, Zone::Battlefield),
                (COLORLESS_PERM, A, Zone::Battlefield),
                (COLORLESS_PERM, A, Zone::Battlefield),
                (COLORLESS_SPELL, A, Zone::Stack),
                (COLORED_SPELL, A, Zone::Stack),
                (SHAMAN, A, Zone::Battlefield),
                (WIZARD, A, Zone::Battlefield),
                (WIZARD, A, Zone::Battlefield),
                (LAND, B, Zone::Battlefield),
                (CLOUD, A, Zone::Battlefield),
                (EQUIPMENT, A, Zone::Battlefield),
            ],
        );

        let ally_a = state.battlefield().find(|c| c.definition == ALLY && c.controller == A).unwrap().reference();
        let ally_b = state.battlefield().find(|c| c.definition == ALLY && c.controller == B).unwrap().reference();
        let elems: Vec<_> = state.battlefield().filter(|c| c.definition == ELEMENTAL).map(|c| c.reference()).collect();
        let (elem_1, elem_2) = (elems[0], elems[1]);
        let echoes: Vec<_> = state.battlefield().filter(|c| c.definition == COLORLESS_PERM).map(|c| c.reference()).collect();
        let (echoes_1, echoes_2) = (echoes[0], echoes[1]);
        let colorless_spell = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack
                    && card.controller == A
                    && card.definition == COLORLESS_SPELL
            })
            .unwrap()
            .reference();
        let colored_spell = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack
                    && card.controller == A
                    && card.definition == COLORED_SPELL
            })
            .unwrap()
            .reference();
        let shaman = state.battlefield().find(|c| c.definition == SHAMAN).unwrap().reference();
        let wizards: Vec<_> = state.battlefield().filter(|c| c.definition == WIZARD).map(|c| c.reference()).collect();
        let (wiz_1, wiz_2) = (wizards[0], wizards[1]);
        let opp_land = state.battlefield().find(|c| c.definition == LAND).unwrap().reference();
        let cloud = state.battlefield().find(|c| c.definition == CLOUD).unwrap().reference();
        let equip = state.battlefield().find(|c| c.definition == EQUIPMENT).unwrap().reference();

        let (land_evt, land_ctx) = w8_emit_entry(&mut state, &catalog, opp_land);
        let (ally_evt, ally_ctx) = w8_emit_entry(&mut state, &catalog, ally_a);

        // Katara, the Fearless (SourceSubtype: "ally")
        let katara = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::SourceSubtype,
            subtype: Some("ally".into()),
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), ally_evt, ally_ctx, &[(ally_a, &katara)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(shaman, A, SHAMAN), ally_evt, ally_ctx, &[(ally_a, &katara)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_b, B, ALLY), ally_evt, ally_ctx, &[(ally_a, &katara)]).unwrap(), 0);

        // Twinflame Travelers (AnotherSourceSubtype: "elemental")
        let twinflame = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::AnotherSourceSubtype,
            subtype: Some("elemental".into()),
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(elem_1, A, ELEMENTAL), ally_evt, ally_ctx, &[(elem_1, &twinflame)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(elem_2, A, ELEMENTAL), ally_evt, ally_ctx, &[(elem_1, &twinflame)]).unwrap(), 1);

        // Echoes of Eternity (ColorlessSpellOrAnotherPermanent)
        let echoes_rule = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::ColorlessSpellOrAnotherPermanent,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(echoes_1, A, COLORLESS_PERM), ally_evt, ally_ctx, &[(echoes_1, &echoes_rule)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(echoes_2, A, COLORLESS_PERM), ally_evt, ally_ctx, &[(echoes_1, &echoes_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(colorless_spell, A, COLORLESS_SPELL), ally_evt, TriggerContext::Cast { spell: colorless_spell, caster: A }, &[(echoes_1, &echoes_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(colored_spell, A, COLORED_SPELL), ally_evt, TriggerContext::Cast { spell: colored_spell, caster: A }, &[(echoes_1, &echoes_rule)]).unwrap(), 0);

        // Harmonic Prodigy (ShamanOrAnotherWizard)
        let prodigy = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::ShamanOrAnotherWizard,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(shaman, A, SHAMAN), ally_evt, ally_ctx, &[(wiz_1, &prodigy)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(wiz_1, A, WIZARD), ally_evt, ally_ctx, &[(wiz_1, &prodigy)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(wiz_2, A, WIZARD), ally_evt, ally_ctx, &[(wiz_1, &prodigy)]).unwrap(), 1);

        // Ancient Greenwarden (LandEnters) â€” including opponent's land causing A's permanent trigger.
        let greenwarden = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::LandEnters,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), land_evt, land_ctx, &[(echoes_1, &greenwarden)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), ally_evt, ally_ctx, &[(echoes_1, &greenwarden)]).unwrap(), 0);

        // Cloud, Midgar Mercenary (EquippedSourceOrAttachedEquipment)
        let cloud_rule = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::EquippedSourceOrAttachedEquipment,
            subtype: None,
            required_faction: None,
        };
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(cloud, A, CLOUD), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 0);
        state.attach_to_object(equip, cloud).unwrap();
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(cloud, A, CLOUD), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(equip, A, EQUIPMENT), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ally_a, A, ALLY), ally_evt, ally_ctx, &[(cloud, &cloud_rule)]).unwrap(), 0);

        // Windcrag Siege (Mardu faction gate fails closed until designation exists on State).
        let windcrag = TriggerMultiplierRuleV2 {
            rule: TriggerMultiplierPredicateV2::CreatureAttacks,
            subtype: None,
            required_faction: Some(TriggerMultiplierFaction::Mardu),
        };
        let ally_a_facts = current_characteristics(&state, &catalog, ally_a).unwrap().unwrap();
        let atk_evt = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: ally_a_facts,
                        recipient: AttackRecipient::Player(B),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog,
                &w8_spec(ally_a, A, ALLY),
                atk_evt,
                TriggerContext::Attack {
                    declaration: atk_evt,
                    member: 0,
                    attacker: ally_a,
                    recipient: AttackRecipient::Player(B),
                },
                &[(echoes_1, &windcrag)],
            )
            .unwrap(),
            0
        );

        // Additive stacking + schema v3 gate + phased-out guard.
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog,
                &w8_spec(ally_a, A, ALLY),
                land_evt,
                land_ctx,
                &[(ally_a, &katara), (echoes_1, &greenwarden)],
            )
            .unwrap(),
            2
        );
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog_v3,
                &w8_spec(ally_a, A, ALLY),
                land_evt,
                land_ctx,
                &[(ally_a, &katara)],
            )
            .unwrap(),
            0
        );
        state.object_mut(echoes_1).unwrap().phased_out = true;
        assert_eq!(
            trigger_multiplier_v2_additional(
                &state,
                &catalog,
                &w8_spec(ally_a, A, ALLY),
                land_evt,
                land_ctx,
                &[(ally_a, &katara), (echoes_1, &greenwarden)],
            )
            .unwrap(),
            1
        );
    }

    #[test]
    fn trigger_multiplier_v2_covers_remaining_event_rules() {
        use crate::game::artifacts::{
            ManaColor, TriggerMultiplierPredicateV2, TriggerMultiplierRuleV2, fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const LEGEND_CREATURE: &str = "61000000-0000-0000-0000-000000000001";
        const ARTIFACT: &str = "61000000-0000-0000-0000-000000000002";
        const NINJA: &str = "61000000-0000-0000-0000-000000000003";
        const WIZARD: &str = "61000000-0000-0000-0000-000000000004";
        const BIRD: &str = "61000000-0000-0000-0000-000000000005";
        const BIG_BEAR: &str = "61000000-0000-0000-0000-000000000006";
        const SORCERY: &str = "61000000-0000-0000-0000-000000000007";
        const ENCHANTMENT: &str = "61000000-0000-0000-0000-000000000008";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(LEGEND_CREATURE, "Legend", vec![CardType::Creature], vec!["Human"], vec![ManaColor::White], true, Some(2)),
            w8_base_card(ARTIFACT, "Relic", vec![CardType::Artifact], vec![], vec![], false, None),
            w8_base_card(NINJA, "Ninja", vec![CardType::Creature], vec!["Ninja"], vec![ManaColor::Blue], false, Some(2)),
            w8_base_card(WIZARD, "Wizard", vec![CardType::Creature], vec!["Wizard"], vec![ManaColor::Blue], false, Some(1)),
            w8_base_card(BIRD, "Bird", vec![CardType::Creature], vec!["Bird"], vec![ManaColor::Green], false, Some(1)),
            w8_base_card(BIG_BEAR, "Big Bear", vec![CardType::Creature], vec!["Bear"], vec![ManaColor::Green], false, Some(4)),
            w8_base_card(SORCERY, "Ponder", vec![CardType::Sorcery], vec![], vec![ManaColor::Blue], false, None),
            w8_base_card(ENCHANTMENT, "Plain Enchant", vec![CardType::Enchantment], vec![], vec![ManaColor::White], false, None),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (LEGEND_CREATURE, A, Zone::Battlefield),
                (ARTIFACT, A, Zone::Battlefield),
                (NINJA, A, Zone::Battlefield),
                (WIZARD, A, Zone::Battlefield),
                (WIZARD, B, Zone::Battlefield),
                (BIRD, A, Zone::Battlefield),
                (BIG_BEAR, B, Zone::Battlefield),
                (SORCERY, A, Zone::Stack),
                (ENCHANTMENT, A, Zone::Battlefield),
            ],
        );

        let legend = state.battlefield().find(|c| c.definition == LEGEND_CREATURE).unwrap().reference();
        let artifact = state.battlefield().find(|c| c.definition == ARTIFACT).unwrap().reference();
        let ninja = state.battlefield().find(|c| c.definition == NINJA).unwrap().reference();
        let wiz_a = state.battlefield().find(|c| c.definition == WIZARD && c.controller == A).unwrap().reference();
        let wiz_b = state.battlefield().find(|c| c.definition == WIZARD && c.controller == B).unwrap().reference();
        let bird = state.battlefield().find(|c| c.definition == BIRD).unwrap().reference();
        let bear_b = state.battlefield().find(|c| c.definition == BIG_BEAR).unwrap().reference();
        let ench = state.battlefield().find(|c| c.definition == ENCHANTMENT).unwrap().reference();
        let sorcery = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack && card.controller == A && card.definition == SORCERY
            })
            .unwrap()
            .reference();

        let spec_a = w8_spec(ench, A, ENCHANTMENT);
        let mult_rule = |rule, subtype: Option<&str>| TriggerMultiplierRuleV2 {
            rule,
            subtype: subtype.map(Into::into),
            required_faction: None,
        };

        // CreatureDies (Teysa / Drivnod)
        let dies_evt = w8_emit_departure(&mut state, &catalog, bear_b, Zone::Graveyard);
        let ench_dies = w8_emit_departure(&mut state, &catalog, ench, Zone::Graveyard);
        let teysa = mult_rule(TriggerMultiplierPredicateV2::CreatureDies, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), dies_evt, TriggerContext::None, &[(artifact, &teysa)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), ench_dies, TriggerContext::None, &[(artifact, &teysa)]).unwrap(), 0);

        // LegendaryOrArtifactEntersLeaves (Gandalf the White)
        let (art_etb, art_ctx) = w8_emit_entry(&mut state, &catalog, artifact);
        let leg_ltb = w8_emit_departure(&mut state, &catalog, legend, Zone::Exile);
        let gandalf = mult_rule(TriggerMultiplierPredicateV2::LegendaryOrArtifactEntersLeaves, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, art_etb, art_ctx, &[(artifact, &gandalf)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, leg_ltb, TriggerContext::None, &[(artifact, &gandalf)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, ench_dies, TriggerContext::None, &[(artifact, &gandalf)]).unwrap(), 0);

        // EnteringSubtype (Naban) & ControlledEnteringLandOrSubtype (Traveling Chocobo)
        let (wiz_a_etb, wiz_a_ctx) = w8_emit_entry(&mut state, &catalog, wiz_a);
        let (wiz_b_etb, wiz_b_ctx) = w8_emit_entry(&mut state, &catalog, wiz_b);
        let (bird_etb, bird_ctx) = w8_emit_entry(&mut state, &catalog, bird);
        let naban = mult_rule(TriggerMultiplierPredicateV2::EnteringSubtype, Some("wizard"));
        let chocobo = mult_rule(TriggerMultiplierPredicateV2::ControlledEnteringLandOrSubtype, Some("bird"));
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, wiz_a_etb, wiz_a_ctx, &[(artifact, &naban)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, wiz_b_etb, wiz_b_ctx, &[(artifact, &naban)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, bird_etb, bird_ctx, &[(artifact, &chocobo)]).unwrap(), 1);

        // Isshin vs Wulfgar
        let bear_b_facts = current_characteristics(&state, &catalog, bear_b).unwrap().unwrap();
        let opp_atk = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: B,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: B,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: bear_b_facts,
                        recipient: AttackRecipient::Player(A),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        let isshin = mult_rule(TriggerMultiplierPredicateV2::CreatureAttacks, None);
        let wulfgar = mult_rule(TriggerMultiplierPredicateV2::ControlledCreatureAttacks, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, opp_atk, TriggerContext::None, &[(artifact, &isshin)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, opp_atk, TriggerContext::None, &[(artifact, &wulfgar)]).unwrap(), 0);

        // Felix Five-Boots (ControlledCombatDamagePlayer)
        let dmg_evt = emit(
            &mut state,
            EventKind::Damage {
                source: DamageSource {
                    object: Some(ninja),
                    controller: A,
                    keywords: super::super::DamageKeywords::default(),
                    colors: super::super::SourceColors::default(),
                    protection_creature: Some(true),
                },
                target: DamageTarget::Player(B),
                attempted: 2,
                dealt: 2,
                combat: true,
                assigned_target: None,
                combat_source: None,
                affected: Some(B),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        let felix = mult_rule(TriggerMultiplierPredicateV2::ControlledCombatDamagePlayer, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, dmg_evt, TriggerContext::Damage { event: dmg_evt }, &[(artifact, &felix)]).unwrap(), 1);

        // Veyran (CastOrCopyInstantSorcery) & Krang (PlayerDrawsCard)
        let sorcery_facts = current_characteristics(&state, &catalog, sorcery).unwrap();
        let cast_evt = emit(
            &mut state,
            EventKind::SpellCast {
                seat: A,
                source: sorcery,
                origin: Zone::Hand,
                ability: format!("{SORCERY}:fixture:spell"),
                targets: Vec::new(),
                spent: [0; 6],
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: Vec::new(),
                default_destination: None,
                facts: sorcery_facts,
            },
        )
        .unwrap();
        let veyran = mult_rule(TriggerMultiplierPredicateV2::CastOrCopyInstantSorcery, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, cast_evt, TriggerContext::Cast { spell: sorcery, caster: A }, &[(artifact, &veyran)]).unwrap(), 1);
        let draw_evt = emit(&mut state, EventKind::CardDrawn { seat: B, facts: None }).unwrap();
        let krang = mult_rule(TriggerMultiplierPredicateV2::PlayerDrawsCard, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &spec_a, draw_evt, TriggerContext::Draw { event: draw_evt }, &[(artifact, &krang)]).unwrap(), 1);

        // Annie Joins Up, Delney, Splinter
        let annie = mult_rule(TriggerMultiplierPredicateV2::LegendaryCreatureSource, None);
        let delney = mult_rule(TriggerMultiplierPredicateV2::PowerAtMostTwoCreatureSource, None);
        let splinter = mult_rule(TriggerMultiplierPredicateV2::NinjaCreatureSource, None);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), draw_evt, TriggerContext::None, &[(artifact, &annie)]).unwrap(), 1);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ninja, A, NINJA), draw_evt, TriggerContext::None, &[(artifact, &annie)]).unwrap(), 0);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(ninja, A, NINJA), draw_evt, TriggerContext::None, &[(artifact, &delney), (artifact, &splinter)]).unwrap(), 2);
        assert_eq!(trigger_multiplier_v2_additional(&state, &catalog, &w8_spec(legend, A, LEGEND_CREATURE), draw_evt, TriggerContext::None, &[(artifact, &splinter)]).unwrap(), 0);
    }

    #[test]
    fn trigger_prohibition_blocks_suppresses_etb_ltb_and_dies_rules() {
        use crate::game::artifacts::{
            ManaColor, TriggerProhibitionKind, TriggerProhibitionRule, fixture_catalog,
            fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CREATURE: &str = "62000000-0000-0000-0000-000000000001";
        const ARTIFACT: &str = "62000000-0000-0000-0000-000000000002";
        const ENCHANTMENT: &str = "62000000-0000-0000-0000-000000000003";
        const PROHIBITOR: &str = "62000000-0000-0000-0000-000000000004";
        const STACK_SPELL: &str = "62000000-0000-0000-0000-000000000005";

        let defs = vec![
            w8_base_card(CREATURE, "Creature", vec![CardType::Creature], vec!["Bear"], vec![ManaColor::Green], false, Some(2)),
            w8_base_card(ARTIFACT, "Artifact", vec![CardType::Artifact], vec![], vec![], false, None),
            w8_base_card(ENCHANTMENT, "Enchantment", vec![CardType::Enchantment], vec![], vec![ManaColor::White], false, None),
            w8_base_card(PROHIBITOR, "Prohibitor", vec![CardType::Artifact], vec![], vec![], false, None),
            w8_base_card(STACK_SPELL, "Spell", vec![CardType::Instant], vec![], vec![ManaColor::Blue], false, None),
        ];
        let catalog = fixture_catalog_v6(defs.clone()).unwrap();
        let catalog_v3 = fixture_catalog(defs).unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (PROHIBITOR, A, Zone::Battlefield),
                (CREATURE, A, Zone::Battlefield),
                (CREATURE, B, Zone::Battlefield),
                (ARTIFACT, A, Zone::Battlefield),
                (ENCHANTMENT, B, Zone::Battlefield),
                (STACK_SPELL, B, Zone::Stack),
            ],
        );
        let prohibitor = state.battlefield().find(|c| c.definition == PROHIBITOR).unwrap().reference();
        let creature_a = state.battlefield().find(|c| c.definition == CREATURE && c.controller == A).unwrap().reference();
        let creature_b = state.battlefield().find(|c| c.definition == CREATURE && c.controller == B).unwrap().reference();
        let artifact = state.battlefield().find(|c| c.definition == ARTIFACT).unwrap().reference();
        let ench_b = state.battlefield().find(|c| c.definition == ENCHANTMENT).unwrap().reference();
        let spell_b = state
            .cards()
            .find(|card| {
                card.zone == Zone::Stack && card.controller == B && card.definition == STACK_SPELL
            })
            .unwrap()
            .reference();

        let (cr_etb, cr_ctx) = w8_emit_entry(&mut state, &catalog, creature_b);
        let (art_etb, art_ctx) = w8_emit_entry(&mut state, &catalog, artifact);
        let (ench_etb, ench_ctx) = w8_emit_entry(&mut state, &catalog, ench_b);
        let cr_dies = w8_emit_departure(&mut state, &catalog, creature_b, Zone::Graveyard);
        let ench_dies = w8_emit_departure(&mut state, &catalog, ench_b, Zone::Graveyard);

        let torpor_orb = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventCreatureEnters };
        let doorkeeper = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventArtifactCreatureEnters };
        let hushbringer = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventCreatureEntersDies };
        let elesh_norn = TriggerProhibitionRule { rule: TriggerProhibitionKind::PreventOpponentPermanentEnters };

        // Torpor Orb / Hushwing Gryff / Tocatli Honor Guard
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &torpor_orb)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), art_etb, art_ctx, &[(prohibitor, &torpor_orb)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_dies, TriggerContext::None, &[(prohibitor, &torpor_orb)]));

        // Doorkeeper Thrull / Karn, Argent Defender
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), art_etb, art_ctx, &[(prohibitor, &doorkeeper)]));
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &doorkeeper)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), ench_etb, ench_ctx, &[(prohibitor, &doorkeeper)]));

        // Hushbringer
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &hushbringer)]));
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_dies, TriggerContext::None, &[(prohibitor, &hushbringer)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), ench_dies, TriggerContext::None, &[(prohibitor, &hushbringer)]));

        // Elesh Norn, Mother of Machines
        assert!(trigger_prohibition_blocks(&state, &catalog, &w8_spec(ench_b, B, ENCHANTMENT), ench_etb, ench_ctx, &[(prohibitor, &elesh_norn)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), ench_etb, ench_ctx, &[(prohibitor, &elesh_norn)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(spell_b, B, STACK_SPELL), ench_etb, ench_ctx, &[(prohibitor, &elesh_norn)]));
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(ench_b, B, ENCHANTMENT), cr_dies, TriggerContext::None, &[(prohibitor, &elesh_norn)]));

        // Schema v3 gate and phased-out guard
        assert!(!trigger_prohibition_blocks(&state, &catalog_v3, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &torpor_orb)]));
        state.object_mut(prohibitor).unwrap().phased_out = true;
        assert!(!trigger_prohibition_blocks(&state, &catalog, &w8_spec(creature_a, A, CREATURE), cr_etb, cr_ctx, &[(prohibitor, &torpor_orb)]));
    }

    #[test]
    fn damage_received_attachment_receipt_survives_reattachment_and_restore() {
        use crate::game::artifacts::{
            DamageDealtFilter, DamageRecipientFilter, fixture_ability, fixture_catalog_v6,
        };
        use crate::game::events::{
            DamageProgress, DamageProposal, DamageSource, commit_damage_with_catalog,
            prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let attachment = "62000000-0000-0000-0000-000000000005";
        let first = "62000000-0000-0000-0000-000000000006";
        let second = "62000000-0000-0000-0000-000000000007";
        let dealer = "62000000-0000-0000-0000-000000000008";
        let mut equipment = w8_base_card(
            attachment, "Attached observer", vec![CardType::Artifact], vec!["Equipment"],
            vec![], false, None,
        );
        equipment.abilities.push(fixture_ability(
            format!("{attachment}:damage_received"),
            AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered {
                    filter: DamageDealtFilter {
                        recipient: DamageRecipientFilter::SourceAttachedCreature,
                        ..DamageDealtFilter::default()
                    },
                    batch: false, limit: None, intervening: None,
                },
            },
            vec![],
            vec![Operation::DestroyEventObject {
                ref_kind: crate::game::artifacts::instruction::EventObjectRef::DamagedPermanent,
                regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
            }],
        ));
        let creature = |id, name| w8_base_card(
            id, name, vec![CardType::Creature], vec![], vec![], false, Some(4),
        );
        let catalog = fixture_catalog_v6(vec![
            equipment, creature(first, "First wearer"), creature(second, "Second wearer"),
            creature(dealer, "Dealer"),
        ]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (attachment, alice, Zone::Battlefield), (first, alice, Zone::Battlefield),
            (second, alice, Zone::Battlefield), (dealer, bob, Zone::Battlefield),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let object = |id: &str| state.battlefield().find(|card| card.definition == id).unwrap().reference();
        let [attachment, first, second, dealer] = [object(attachment), object(first), object(second), object(dealer)];
        let damage = |state: &mut State, sender, seat, subject, amount| {
            let DamageProgress::Complete(draft) = prepare_damage_with_catalog(state, &catalog, vec![
                DamageProposal {
                    source: DamageSource {
                        object: Some(sender), controller: seat, keywords: Default::default(),
                        colors: Default::default(), protection_creature: Some(true),
                    },
                    target: DamageTarget::Object(subject), amount, combat: false,
                }
            ]).unwrap() else { panic!("fixture has no damage modifier"); };
            commit_damage_with_catalog(state, &catalog, draft).unwrap();
        };
        state.attach_to_object(attachment, first).unwrap();
        damage(&mut state, first, alice, second, 1);
        assert!(!has_waiting_triggers(&state));
        damage(&mut state, dealer, bob, first, 1);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, attachment);
        assert_eq!(waiting.len(), 1);
        let cause = waiting[0].cause;
        assert!(matches!(event_kind_at(&state, cause),
            Some(EventKind::Damage { source, target: DamageTarget::Object(target), .. })
            if source.object == Some(dealer) && *target == first));

        state.attach_to_object(attachment, second).unwrap();
        damage(&mut state, dealer, bob, first, 1);
        assert_eq!(super::super::triggers::waiting_triggers_for_source(&state, attachment).len(), 1);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let mut forged = waiting[0].clone();
        forged.cause = EventId(cause.0 + 1);
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn damage_dealt_filtered_batch_deduplicates_per_event_group() {
        use crate::game::artifacts::{
            DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation, ManaColor,
            fixture_catalog_v6,
        };

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const C: SeatId = SeatId(2);
        const OBSERVER_PER_TARGET: &str = "62000000-0000-0000-0000-000000000001";
        const OBSERVER_BATCH: &str = "62000000-0000-0000-0000-000000000002";
        const DEALER: &str = "62000000-0000-0000-0000-000000000003";
        const HIT_PLAYER: &str = "62000000-0000-0000-0000-000000000004";

        let make_observer = |id: &str, name: &str, batch: bool| {
            let mut def = w8_base_card(
                id,
                name,
                vec![CardType::Enchantment],
                vec![],
                vec![ManaColor::Red],
                false,
                None,
            );
            def.abilities.push(AbilityDefinition {
                id: format!("{id}:damage_trigger"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::DamageDealtFiltered {
                        filter: DamageDealtFilter {
                            combat_only: None,
                            source_relation: DamageSourceRelation::ControlledBySourceController,
                            source_predicate: None,
                            recipient: DamageRecipientFilter::Player,
                                                    ..DamageDealtFilter::default()
                        },
                        batch,
                        limit: None,
                        intervening: None,
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
            def
        };

        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::object_predicate::{ControllerSeatBinding, ObjectPredicate};
        use crate::game::artifacts::recipient::RegenerationPolicy;

        let mut hit_player = make_observer(HIT_PLAYER, "Per Hit Player", true);
        let ability = hit_player.abilities.last_mut().unwrap();
        ability.target_groups = vec![TargetGroup::new(
            TargetGroupId(0),
            crate::game::artifacts::TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                    types_any: vec![CardType::Artifact, CardType::Enchantment],
                    ..Default::default()
                },
            },
            TargetCount::up_to(1),
        )];
        ability.instructions = vec![Operation::DestroyTargets {
            targets: vec![],
            regeneration: RegenerationPolicy::Allowed,
            announced_target_count: true,
        }];

        let catalog = fixture_catalog_v6(vec![
            make_observer(OBSERVER_PER_TARGET, "Per Target", false),
            make_observer(OBSERVER_BATCH, "Per Batch", true),
            hit_player,
            w8_base_card(
                DEALER,
                "Dealer",
                vec![CardType::Creature],
                vec!["Wizard"],
                vec![ManaColor::Red],
                false,
                Some(2),
            ),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (OBSERVER_PER_TARGET, A, Zone::Battlefield),
                (OBSERVER_BATCH, A, Zone::Battlefield),
                (HIT_PLAYER, A, Zone::Battlefield),
                (DEALER, A, Zone::Battlefield),
            ],
        );
        let obs_per = state
            .battlefield()
            .find(|c| c.definition == OBSERVER_PER_TARGET)
            .unwrap()
            .reference();
        let obs_batch = state
            .battlefield()
            .find(|c| c.definition == OBSERVER_BATCH)
            .unwrap()
            .reference();
        let dealer = state
            .battlefield()
            .find(|c| c.definition == DEALER)
            .unwrap()
            .reference();

        let obs_hit_player = state.battlefield().find(|c| c.definition == HIT_PLAYER)
            .unwrap().reference();

        let make_damage = |state: &mut State, cause: EventId, target: DamageTarget| {
            emit_caused(
                state,
                cause,
                EventKind::Damage {
                    source: DamageSource {
                        object: Some(dealer),
                        controller: A,
                        keywords: super::super::DamageKeywords::default(),
                        colors: super::super::SourceColors::default(),
                        protection_creature: Some(true),
                    },
                    target,
                    attempted: 2,
                    dealt: 2,
                    combat: true,
                    assigned_target: None,
                    combat_source: None,
                    affected: Some(match target {
                        DamageTarget::Player(seat) => seat,
                        DamageTarget::Object(obj) => state.object(obj).unwrap().controller,
                    }),
                    equipment: Vec::new(),
                },
            )
            .unwrap()
        };

        // First batch: non-matching creature hit followed by two player hits.
        let batch_1 = emit(&mut state, EventKind::LifeChanged { seat: B, delta: 0 }).unwrap();
        let dmg_creature = make_damage(&mut state, batch_1, DamageTarget::Object(dealer));
        discover_dealt(&mut state, &catalog, dmg_creature, DamageTarget::Object(dealer), true)
            .unwrap();
        let dmg_b = make_damage(&mut state, batch_1, DamageTarget::Player(B));
        discover_dealt(&mut state, &catalog, dmg_b, DamageTarget::Player(B), true).unwrap();
        let dmg_c = make_damage(&mut state, batch_1, DamageTarget::Player(C));
        discover_dealt(&mut state, &catalog, dmg_c, DamageTarget::Player(C), true).unwrap();

        let count_for = |state: &State, source: ObjectRef| {
            state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source))
                .count()
        };
        assert_eq!(count_for(&state, obs_per), 2);
        assert_eq!(count_for(&state, obs_batch), 1);
        assert_eq!(count_for(&state, obs_hit_player), 2);

        let same_player = make_damage(&mut state, batch_1, DamageTarget::Player(B));
        discover_dealt(&mut state, &catalog, same_player, DamageTarget::Player(B), true).unwrap();
        assert_eq!(count_for(&state, obs_hit_player), 2);

        // Second separate batch: triggers batch observer again.
        let batch_2 = emit(&mut state, EventKind::LifeChanged { seat: C, delta: 0 }).unwrap();
        let dmg_b2 = make_damage(&mut state, batch_2, DamageTarget::Player(B));
        discover_dealt(&mut state, &catalog, dmg_b2, DamageTarget::Player(B), true).unwrap();

        assert_eq!(count_for(&state, obs_per), 4);
        assert_eq!(count_for(&state, obs_batch), 2);
        assert_eq!(count_for(&state, obs_hit_player), 3);
    }

    #[test]
    fn committed_crime_filters_actor_turn_and_exact_source_roster() {
        use crate::game::artifacts::trigger::PlayerRelation;
        let a = SeatId(0);
        let b = SeatId(1);
        let mut observed = Observer { source: obj(1, 1), controller: a, owner: b, zone: Zone::Battlefield };
        let mut rule = sub(Timing::CommittedCrime {
            actor: PlayerRelation::Controller, during_controller_turn: true,
        });
        assert!(crime_matches(&rule, observed, a, Some(a)));
        assert!(!crime_matches(&rule, observed, a, Some(b)));
        assert!(!crime_matches(&rule, observed, b, Some(a)));
        observed.zone = Zone::Graveyard;
        assert!(!crime_matches(&rule, observed, a, Some(a)));
        rule.source = SourceRoster::Graveyard;
        assert!(!crime_matches(&rule, observed, a, Some(a)));
        observed.controller = b;
        assert!(crime_matches(&rule, observed, b, Some(b)));
    }

    #[test]
    fn committed_crime_uses_only_the_initial_targeted_trigger_placement() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::state::StackId;
        use crate::game::wire::Target;
        use crate::game::events::{self, TriggerProgress};
        const ID: &str = "63000000-0000-0000-0000-000000000105";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut card = w8_base_card(ID, "Observer", vec![CardType::Creature], vec![],
            vec![ManaColor::Black], false, Some(2));
        let mut watcher = card.abilities[0].clone();
        watcher.id = format!("{ID}:crime");
        let mut rule = sub(Timing::CommittedCrime {
            actor: PlayerRelation::Any, during_controller_turn: false,
        });
        rule.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        watcher.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(rule) };
        watcher.instructions = vec![Operation::Draw { amount: 1 }];
        card.abilities.push(watcher);
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (ID, a, Zone::Battlefield), (ID, b, Zone::Battlefield), (ID, a, Zone::Hand),
        ]);
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        let opposing = state.cards().find(|card| card.owner == b).unwrap().reference();
        let cause = emit(&mut state, EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: StackId(1), controller: a, disclosure: None,
        })).unwrap();
        let place = |state: &mut State, number, targets| {
            let stack = StackId(number);
            emit_caused(state, cause, EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                stack, controller: a, occurrence: TriggerReceiptId {
                    cause, id: TriggerId(number), discovery: None,
                }, modes: vec![], target_groups: vec![], damage_shares: vec![], targets,
            })).unwrap();
            let id = emit_caused(state, cause, EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack, controller: a, disclosure: None,
            })).unwrap();
            publish_committed_crime(state, &catalog, id).unwrap();
            id
        };
        place(&mut state, 2, vec![Target::Player { seat: a }]);
        assert!(!has_waiting_triggers(&state));
        let first = place(&mut state, 3, vec![Target::Player { seat: b }, Target::Object { object: opposing }]);
        assert!(publish_committed_crime(&mut state, &catalog, first).is_err());
        place(&mut state, 4, vec![Target::Player { seat: b }]);
        assert_eq!(events::history::crime_count_in_turn(&state, 1, Some(a)), 2);
        assert_eq!(events::history::crime_count_in_turn(&state, 1, Some(b)), 0);
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        for seat in [a, b] {
            let TriggerProgress::Ready(batch) = events::next_triggers(&mut state, &[a, b]).unwrap()
            else { panic!("one trigger per controller") };
            assert_eq!(batch.len(), 1);
            assert_eq!((batch[0].controller, batch[0].cause), (seat, first));
            let mut forged = batch[0].clone();
            forged.cause = cause;
            assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());
        }
        assert!(!has_waiting_triggers(&state));
    }

    #[test]
    fn opponent_land_history_requires_another_incarnation_for_that_seat() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::events::InterveningCondition;
        let id = "00000000-0000-0000-0000-000000000777";
        let def = w8_base_card(id, "Entry land", vec![CardType::Land], vec![], vec![], false, None);
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = w8_state(&catalog, vec![(id, b, Zone::Battlefield), (id, b, Zone::Battlefield),
            (id, a, Zone::Battlefield)]);
        let lands: Vec<_> = state.battlefield().filter(|card| card.controller == b)
            .map(|card| card.reference()).collect();
        let ours = state.battlefield().find(|card| card.controller == a).unwrap().reference();
        let (first, _) = w8_emit_entry(&mut state, &catalog, lands[0]);
        let guard = InterveningCondition::EnteringOpponentHadOtherLand;
        assert!(!opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
        w8_emit_entry(&mut state, &catalog, ours);
        assert!(!opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
        w8_emit_entry(&mut state, &catalog, lands[1]);
        assert!(opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
        assert!(!opponent_land_condition(&state, &catalog, &guard, a, lands[1], first).unwrap());
        assert!(!opponent_land_condition(&state, &catalog, &guard, b, lands[0], first).unwrap());
        let ahead = InterveningCondition::EnteringOpponentHasMoreLands;
        assert!(opponent_land_condition(&state, &catalog, &ahead, a, lands[0], first).unwrap());
        state.move_object(lands[1], Zone::Graveyard, None).unwrap();
        assert!(!opponent_land_condition(&state, &catalog, &ahead, a, lands[0], first).unwrap());
        assert!(opponent_land_condition(&state, &catalog, &guard, a, lands[0], first).unwrap());
    }

    #[test]
    fn committed_third_draw_queues_only_exact_graveyard_source() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, trigger::PlayerRelation};
        use crate::game::events::{Cardinality, DrawMode, DrawProgress, SourceRoster, Subscription,
            Timing, ZoneProgress, prepare_draw_one, commit_draw_one};
        let owner = SeatId(0);
        let id = "63000000-0000-0000-0000-000000000009";
        let mut def = w8_base_card(id, "Draw observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        def.abilities.push(fixture_ability(format!("{id}:draw"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Draw { player: PlayerRelation::Controller, ordinal: Some(3) },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::ReanimateSourceTapped]));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, owner, Zone::Graveyard), (id, SeatId(1), Zone::Graveyard),
            (id, owner, Zone::Battlefield), (id, owner, Zone::Library),
            (id, owner, Zone::Library), (id, owner, Zone::Library), (id, owner, Zone::Library),
        ]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = SeatId(1);
        state.scheduler.turn.step = Step::End;
        let source = state.card(state.objects_in(owner, Zone::Graveyard)[0]).unwrap().reference();
        for ordinal in 1..=4 {
            let DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Complete(draft)) =
                prepare_draw_one(&state, &catalog, owner, None).unwrap() else { panic!("draw expected") };
            self::commit_draw_one(&mut state, &catalog, owner, DrawMode::DuringPlay, Some(draft)).unwrap();
            assert_eq!(state.events.triggers.waiting().count(), usize::from(ordinal >= 3));
        }
        let trigger = state.events.triggers.waiting().next().unwrap();
        assert_eq!(trigger.source, Some(source));
        validate_trigger_receipt(&state, &catalog, trigger).unwrap();
    }

    #[test]
    fn second_draw_observes_both_ordinal_and_committed_active_seat() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::{Cardinality, DrawMode, DrawProgress, SourceRoster, Subscription,
            Timing, ZoneProgress, prepare_draw_one, commit_draw_one};
        let (a, b) = (SeatId(0), SeatId(1));
        let id = "63000000-0000-0000-0000-000000000010";
        let mut def = w8_base_card(id, "Draw observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        def.abilities.push(fixture_ability(format!("{id}:draw"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::ActivePlayerSecondDraw,
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![], vec![Operation::Draw { amount: 1 }]));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut cards = vec![(id, a, Zone::Battlefield)];
        cards.extend([a, b].into_iter().flat_map(|seat| [(id, seat, Zone::Library); 3]));
        let mut state = w8_state(&catalog, cards);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = b;
        state.scheduler.turn.step = Step::End;
        for (seat, expected) in [(a,0), (a,0), (b,0), (b,1), (b,1)] {
            let DrawProgress::Zone(np_rules_events_domains::events::ZoneProgress::Complete(draft)) =
                prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("draw expected") };
            self::commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
            assert_eq!(state.events.triggers.waiting().count(), expected);
        }
        let trigger = state.events.triggers.waiting().next().unwrap();
        assert_eq!(trigger.controller, a);
        validate_trigger_receipt(&state, &catalog, trigger).unwrap();
    }

    #[test]
    fn graveyard_enter_and_spell_cast_observers_fire_only_from_graveyard() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const GY_ENTER: &str = "63000000-0000-0000-0000-000000000001";
        const GY_CAST: &str = "63000000-0000-0000-0000-000000000002";
        const CREATURE: &str = "63000000-0000-0000-0000-000000000003";
        const SPELL: &str = "63000000-0000-0000-0000-000000000004";

        let mut enter_def = w8_base_card(
            GY_ENTER,
            "Graveyard Enter Observer",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::Black],
            false,
            Some(2),
        );
        enter_def.abilities.push(AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{GY_ENTER}:enter"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Graveyard,
                    timing: super::super::Timing::Zone {
                        transition: super::super::ZoneTiming::Enter,
                        subject: super::super::SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });

        let mut cast_def = w8_base_card(
            GY_CAST,
            "Graveyard SpellCast Observer",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::Red],
            false,
            Some(2),
        );
        cast_def.abilities.push(AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{GY_CAST}:cast"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Graveyard,
                    timing: super::super::Timing::SpellCast {
                        subject: super::super::SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            ..Default::default()
                        },
                        from_zone: None,
                        exclude_from_zone: None,
                        qualified_spell_cast_number: None,
                        creature_target_controllers: false,
                        kicked: false,
                        matches_source_chosen_color: false,
                        creature_target_controlled_by_source: false,
                        increment_paid_mana_exceeds_source_size: false,
                        zero_mana_spent: false,
                        no_colored_mana_spent: false,
                        paid_with_treasure_mana: false,
                        own_turn: false,
                        off_turn: false,
                        phases: Vec::new(),
                        matches_source_chosen_creature_type: false,
                        has_adventure: false,
                        min_mana_spent: None,
                        qualified_spell_cast_number_ne: None,
                        cast_mana_value_matches_source_counter: None,
                        cast_mana_value_exceeds_source_controller_experience: false,
                        opposing_noncreature_cast_below_source_power: false,
                        cast_paid_mana_exceeds_source_power: false,
                        source_attacking_at_controller_cast: false,
                        controller_cast_creature_spell_power_min: None,
                        has_x_cost: false,
                        caster_x_cost_spell_number: None,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });

        let catalog = fixture_catalog_v6(vec![
            enter_def,
            cast_def,
            w8_base_card(
                CREATURE,
                "Entrant Creature",
                vec![CardType::Creature],
                vec![],
                vec![ManaColor::Green],
                false,
                Some(2),
            ),
            w8_base_card(
                SPELL,
                "Cast Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Red],
                false,
                None,
            ),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (GY_ENTER, A, Zone::Graveyard),
                (GY_ENTER, A, Zone::Hand),
                (GY_ENTER, A, Zone::Library),
                (GY_CAST, A, Zone::Graveyard),
                (GY_CAST, A, Zone::Hand),
                (GY_CAST, A, Zone::Library),
                (CREATURE, A, Zone::Battlefield),
                (SPELL, A, Zone::Stack),
            ],
        );

        let ref_in = |state: &State, def: &str, zone: Zone| {
            state
                .cards()
                .find(|card| card.definition == def && card.zone == zone && card.controller == A)
                .unwrap()
                .reference()
        };

        let enter_gy = ref_in(&state, GY_ENTER, Zone::Graveyard);
        let enter_hand = ref_in(&state, GY_ENTER, Zone::Hand);
        let enter_lib = ref_in(&state, GY_ENTER, Zone::Library);
        let cast_gy = ref_in(&state, GY_CAST, Zone::Graveyard);
        let cast_hand = ref_in(&state, GY_CAST, Zone::Hand);
        let cast_lib = ref_in(&state, GY_CAST, Zone::Library);
        let entrant = ref_in(&state, CREATURE, Zone::Battlefield);
        let spell = ref_in(&state, SPELL, Zone::Stack);

        let (entry_evt, _) = w8_emit_entry(&mut state, &catalog, entrant);
        let before = capture_zone_before(&state, &catalog, &[]).unwrap();
        publish_zone_subscriptions(&mut state, &catalog, before, &[entry_evt]).unwrap();

        let spell_facts = current_characteristics(&state, &catalog, spell).unwrap().unwrap();
        let cast_evt = emit(
            &mut state,
            EventKind::SpellCast {
                seat: A,
                source: spell,
                origin: Zone::Hand,
                ability: format!("{SPELL}:fixture:spell"),
                targets: Vec::new(),
                spent: [0; 6],
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: Vec::new(),
                default_destination: None,
                facts: Some(spell_facts.clone()),
            },
        )
        .unwrap();
        discover(&mut state, &catalog, cast_evt, Occurrence::Cast(&spell_facts)).unwrap();

        let count_for = |state: &State, source: ObjectRef| {
            state
                .events
                .triggers
                .waiting()
                .filter(|t| t.source == Some(source))
                .count()
        };
        assert_eq!(count_for(&state, enter_gy), 1);
        assert_eq!(count_for(&state, enter_hand), 0);
        assert_eq!(count_for(&state, enter_lib), 0);
        assert_eq!(count_for(&state, cast_gy), 1);
        assert_eq!(count_for(&state, cast_hand), 0);
        assert_eq!(count_for(&state, cast_lib), 0);
    }

    #[test]
    fn class_timing_subscribers_wait_for_their_required_level() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::StepPlayer;
        use crate::game::layers::PermanentStatusChange;
        let id = "00000000-0000-0000-0000-000000000779";
        let seat = SeatId(0);
        let mut class = w8_base_card(
            id, "End step Class", vec![CardType::Enchantment], vec!["class"], vec![], false, None,
        );
        let child = format!("{id}:end");
        class.abilities.push(fixture_ability(
            format!("{id}:scope"), AbilityKind::ClassLevelScope {
                minimum_level: 3, child_ability_ids: vec![child.clone()],
            }, vec![], vec![],
        ));
        class.abilities.push(fixture_ability(
            child, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::Step {
                    step: Step::End, player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                })),
            }, vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![class]).unwrap();
        for level in 1..=3 {
            let mut state = w8_state(&catalog, vec![(id, seat, Zone::Battlefield)]);
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = seat;
            state.scheduler.turn.step = Step::End;
            let source = state.battlefield().next().unwrap().reference();
            for next in 2..=level {
                state.commit_permanent_status_change(
                    source, PermanentStatusChange::SetClassLevel {
                        expected: (next > 2).then_some(next - 1), level: next,
                    },
                ).unwrap();
            }
            publish_step(&mut state, &catalog, 1, seat, Step::End).unwrap();
            assert_eq!(state.events.triggers.waiting().count(), usize::from(level == 3));
        }
    }

    #[test]
    fn source_sacrifice_marks_the_effect_departure_only_after_controller_validation() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{ZoneProposal, ZoneProgress, prepare_zone_change, commit_zone_change};
        let id = "00000000-0000-0000-0000-000000000777";
        let definition = w8_base_card(id, "Source sacrifice", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        let source = state.battlefield().next().unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        let ZoneProgress::Complete(mut draft) = prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
            else { panic!("unexpected replacement") };
        assert!(draft.mark_source_sacrifice(source, SeatId(1)).is_err());
        draft.mark_source_sacrifice(source, SeatId(0)).unwrap();
        let arrivals = commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert!(matches!(event_kind(&state, arrivals[0].event),
            Some(EventKind::ZoneChanged { details: Some(details), .. }) if details.sacrificed));
    }

    #[test]
    fn entry_payment_uses_the_matching_cast_and_not_current_controller() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        let id = "00000000-0000-0000-0000-000000000777";
        let definition = w8_base_card(id, "Entry payment", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        let entered = state.battlefield().next().unwrap().reference();
        let spell = obj(9, 1);
        let mut spent = [0; 6];
        spent[ManaColor::Blue.index()] = 1;
        emit(&mut state, EventKind::SpellCast {
            seat: SeatId(1), source: spell, origin: Zone::Hand, ability: format!("{id}:spell"),
            targets: Vec::new(), spent, spent_sources: Vec::new(), kicker_paid: false,
            warped: false, evoked: false, offering: None, announced_x: None, addons: Vec::new(), default_destination: None, facts: None,
        }).unwrap();
        let event = emit(&mut state, EventKind::ZoneChanged {
            from: Some(spell), origin: Zone::Stack, to: Some(entered),
            destination: Zone::Battlefield, entry: None, details: None,
        }).unwrap();
        assert!(entry_spent_color(&state, entered, event, ManaColor::Blue).unwrap());
        assert!(!entry_spent_color(&state, entered, event, ManaColor::White).unwrap());
        assert!(entry_spent_color(&state, spell, event, ManaColor::Blue).is_err());
        let (uncast, _) = w8_emit_entry(&mut state, &catalog, entered);
        assert!(!entry_spent_color(&state, entered, uncast, ManaColor::Blue).unwrap());
    }

    #[test]
    fn paid_self_entry_requires_exact_exile_cast_or_gift_receipt() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{InterveningCondition, ZoneDetails};
        let id = "00000000-0000-0000-0000-000000000777";
        let def = w8_base_card(id, "Paid entry", vec![CardType::Creature], vec![],
            vec![ManaColor::Green], false, Some(2));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        for (i, origin, promised) in [(1, Zone::Exile, None), (3, Zone::Hand, Some(SeatId(1))),
            (5, Zone::Hand, Some(SeatId(0)))] {
            let spell = obj(1, i);
            let entered = obj(1, i+1);
            let cast = emit(&mut state, EventKind::SpellCast {
                seat: SeatId(0), source: spell, origin, ability: format!("{id}:spell"),
                targets: Vec::new(), spent: [0; 6], spent_sources: Vec::new(), kicker_paid: false,
                warped: false, evoked: false, offering: None, announced_x: None, addons: Vec::new(), default_destination: None, facts: None,
            }).unwrap();
            let mut details = ZoneDetails::departure(None, None, false, None);
            assert!(serde_json::to_value(&details).unwrap().get("madness_cast").is_none());
            details.madness_cast = Some(cast);
            details.promised_gift = promised.map(|seat| (cast, seat));
            let event = emit(&mut state, EventKind::ZoneChanged {
                from: Some(spell), origin: Zone::Stack, to: Some(entered), destination: Zone::Battlefield,
                entry: None, details: Some(serde_json::from_value(serde_json::to_value(details).unwrap()).unwrap()),
            }).unwrap();
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::SourceMadnessPaid, entered, event),
                origin == Zone::Exile);
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::SourceGiftPromised, entered, event),
                promised == Some(SeatId(1)));
            assert!(!entry_receipt_holds(&state, &InterveningCondition::SourceGiftPromised, spell, event));
        }
    }

    #[test]
    fn entry_receipts_bind_choice_and_cast_to_one_incarnation() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events::{InterveningCondition, ZoneDetails};
        let id = "00000000-0000-0000-0000-000000000777";
        let definition = w8_base_card(
            id, "Entry receipt", vec![CardType::Creature], vec![], vec![ManaColor::Green], false, Some(2),
        );
        let catalog = fixture_catalog_v6(vec![definition]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        for (incarnation, x, link) in [(1, Some(5), None), (3, Some(4), Some("tribute")), (5, None, Some("other"))] {
            let spell = obj(1, incarnation);
            let entered = obj(1, incarnation + 1);
            emit(&mut state, EventKind::SpellCast {
                seat: SeatId(0), source: spell, origin: Zone::Hand, ability: format!("{id}:spell"),
                targets: Vec::new(), spent: [0; 6], spent_sources: Vec::new(), kicker_paid: false,
                warped: false, evoked: false, offering: None, announced_x: x, addons: Vec::new(), default_destination: None, facts: None,
            }).unwrap();
            let mut details = ZoneDetails::departure(None, None, false, None);
            details.unpaid_tribute_link = link.map(str::to_owned);
            let saved = serde_json::to_value(&details).unwrap();
            assert_eq!(saved.get("unpaid_tribute_link").is_some(), link.is_some());
            let details: ZoneDetails = serde_json::from_value(saved).unwrap();
            assert_eq!(details.unpaid_tribute_link.as_deref(), link);
            let event = emit(&mut state, EventKind::ZoneChanged {
                from: Some(spell), origin: Zone::Stack, to: Some(entered), destination: Zone::Battlefield,
                entry: None, details: Some(details),
            }).unwrap();
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::RavenousEntry, entered, event), x == Some(5));
            assert_eq!(entry_receipt_holds(&state, &InterveningCondition::TributeUnpaid, entered, event), link == Some("tribute"));
            for guard in [InterveningCondition::RavenousEntry, InterveningCondition::TributeUnpaid] {
                assert!(!entry_receipt_holds(&state, &guard, spell, event));
            }
        }
    }

    #[test]
    fn owner_hand_guards_distinguish_ties_empty_and_nonempty_opponents() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::events::InterveningCondition;
        use crate::game::layers::MatchContext;
        let id = "00000000-0000-0000-0000-000000000778";
        let catalog = fixture_catalog_v6(vec![w8_base_card(
            id, "Guard fixture", vec![CardType::Creature], vec![], vec![], false, Some(2),
        )]).unwrap();
        for (own, other, more, empty) in [
            (0, 0, false, true), (1, 0, true, true),
            (1, 1, false, false), (2, 1, true, false), (1, 2, false, false),
        ] {
            let cards = (0..own).map(|_| (id, SeatId(0), Zone::Hand))
                .chain((0..other).map(|_| (id, SeatId(1), Zone::Hand))).collect();
            let state = w8_state(&catalog, cards);
            let ctx = MatchContext { controller: SeatId(0), source: None };
            assert_eq!(InterveningCondition::ControllerHasMoreCardsThanEachOpponent
                .holds(&state, &catalog, ctx).unwrap(), more);
            assert_eq!(InterveningCondition::AnyOpponentHasEmptyHand
                .holds(&state, &catalog, ctx).unwrap(), empty);
        }
    }

    fn begin_receipted_test_turn(state: &mut State, active: SeatId) -> u64 {
        let number = state.scheduler.turn.number + 1;
        state.scheduler.turn.number = number;
        state.scheduler.turn.active = active;
        state.begin_player_turn(active).unwrap();
        emit(state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number })).unwrap();
        number
    }

    fn enter_receipted_test_step(state: &mut State, catalog: &Catalog, step: Step) -> EventId {
        let active = active_player(state);
        let number = turn(state).number;
        state.scheduler.turn.step = step;
        state.scheduler.step_occurrence += 1;
        let occurrence = state.scheduler.step_occurrence;
        if step == Step::Upkeep {
            state.begin_player_upkeep(active, number, occurrence).unwrap();
        }
        publish_step(state, catalog, number, active, step).unwrap()
    }

    #[test]
    fn case_graveyard_threshold_rechecks_exact_controller_and_incarnation() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{InterveningCondition, StepPlayer, ZoneProposal};
        let owner = SeatId(0);
        let opposite = SeatId(1);
        let id = "00000000-0000-0000-0000-000000000781";
        let mut case = w8_base_card(id, "Graveyard Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![], false, None);
        let solve_guard = InterveningCondition::ToSolveGraveyardCount { minimum: 15 };
        let mut solve = sub(Timing::Step { step: Step::End,
            player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false });
        solve.intervening = Some(solve_guard.clone());
        case.abilities.push(fixture_ability(format!("{id}:solve"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(solve),
        }, vec![], vec![Operation::SolveCase]));
        let mut copy = sub(Timing::case_controller_nonlegendary_creature_cast());
        copy.intervening = Some(InterveningCondition::CaseSolved);
        case.abilities.push(fixture_ability(format!("{id}:copy"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(copy),
        }, vec![], vec![Operation::CopyStackItem {
            source: crate::game::artifacts::instruction::StackCopySource::EventSpellCopySource,
            target_mode: crate::game::artifacts::instruction::StackCopyTargetMode::RetainTargetsOnly,
        }]));
        let catalog = fixture_catalog_v6(vec![case]).unwrap();
        let mut cards = vec![(id,owner,Zone::Battlefield),(id,owner,Zone::Hand)];
        cards.extend(std::iter::repeat_n((id,owner,Zone::Graveyard),14));
        cards.extend(std::iter::repeat_n((id,opposite,Zone::Graveyard),15));
        let mut state = w8_state(&catalog, cards);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let hand_id = state.objects_in(owner, Zone::Hand)[0];
        let hand = state.card(hand_id).unwrap().reference();
        begin_receipted_test_turn(&mut state, owner);
        enter_receipted_test_step(&mut state,&catalog,Step::End);
        assert!(!has_waiting_triggers(&state));
        let proposal = ZoneProposal::for_object(&state, hand, Zone::Graveyard, None).unwrap();
        let arrived = super::super::move_zone(&mut state, &catalog, proposal).unwrap();
        begin_receipted_test_turn(&mut state, owner);
        enter_receipted_test_step(&mut state,&catalog,Step::End);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state,source);
        assert_eq!(waiting.len(), 1);
        validate_trigger_receipt(&state,&catalog,&waiting[0]).unwrap();
        let context = MatchContext { controller: owner, source: Some(source) };
        assert!(solve_guard.holds(&state,&catalog,context).unwrap());
        let proposal = ZoneProposal::for_object(&state, arrived.object, Zone::Hand, None).unwrap();
        super::super::move_zone(&mut state,&catalog,proposal).unwrap();
        assert!(!solve_guard.holds(&state,&catalog,context).unwrap());
        let proposal = ZoneProposal::for_object(&state, source, Zone::Hand, None).unwrap();
        super::super::move_zone(&mut state,&catalog,proposal).unwrap();
        assert!(!InterveningCondition::CaseSolved.holds(&state,&catalog,context).unwrap());
    }

    #[test]
    fn case_solves_on_its_own_end_step_and_solved_upkeep_survives_departure() {
        use crate::game::artifacts::{ManaColor, RecipientRef, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::StackId;
        use crate::game::effects::resolve_next_instruction;
        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CASE: &str = "00000000-0000-0000-0000-000000000778";
        let ability_id = format!("{CASE}:trigger:front:n1");
        let upkeep_id = format!("{CASE}:trigger:front:n2");
        let mut def = w8_base_card(CASE, "Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![ManaColor::Red], false, None);
        let trigger = |step, condition| AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step, player: super::super::StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: Some(condition),
            }),
        };
        def.abilities.push(fixture_ability(
            ability_id.clone(), trigger(Step::End, super::super::InterveningCondition::ToSolveEmptyHand),
            vec![], vec![Operation::SolveCase],
        ));
        def.abilities.push(fixture_ability(
            upkeep_id.clone(), trigger(Step::Upkeep, super::super::InterveningCondition::CaseSolved),
            vec![], vec![
                Operation::DiscardHands { players: RecipientRef::Controller, random_count: None },
                Operation::Draw { amount: 2 },
            ],
        ));
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let mut state_true = w8_state(&catalog, vec![(CASE, A, Zone::Battlefield), (CASE, A, Zone::Library)]);
        super::super::enable_event_time(&mut state_true).unwrap();
        begin_receipted_test_turn(&mut state_true, A);
        enter_receipted_test_step(&mut state_true, &catalog, Step::PrecombatMain);
        let case_ref = state_true.battlefield().next().unwrap().reference();
        let held = state_true.objects_in(A, Zone::Library)[0];
        let held = state_true.card(held).unwrap().reference();
        begin_receipted_test_turn(&mut state_true, B);
        enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 0);

        let turn = begin_receipted_test_turn(&mut state_true, A);
        let step_evt = enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 1);
        let queued = state_true.events.triggers.waiting().next().unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        let mut entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep {
                event: step_evt,
                turn,
                source_owner: A,
            },
            trigger_source_damage: queued.source_damage,
            trigger_occurrence: Some(TriggerReceiptId {
                id: queued.id, cause: queued.cause, discovery: queued.discovery,
            }),
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: A,
                kind: StackKind::TriggeredAbility,
                source: Some(case_ref),
                program: ProgramRef {
                    card: CASE.to_string(),
                    ability: Some(ability_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        let mut hand_branch = state_true.clone();
        let proposal = super::super::ZoneProposal::for_object(
            &hand_branch, held, Zone::Hand, None,
        ).unwrap();
        super::super::move_zone(&mut hand_branch, &catalog, proposal).unwrap();
        resolve_next_instruction(&mut hand_branch, &catalog, &entry).unwrap();
        assert!(!hand_branch.object(case_ref).unwrap().permanent_statuses().case_solved);
        resolve_next_instruction(&mut state_true, &catalog, &entry).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);
        let saved = state_true.snapshot(catalog.fingerprint());
        state_true = saved.restore(&catalog).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);

        begin_receipted_test_turn(&mut state_true, B);
        enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        let turn = begin_receipted_test_turn(&mut state_true, A);
        let upkeep = enter_receipted_test_step(&mut state_true, &catalog, Step::Upkeep);
        let queued = state_true.events.triggers.waiting()
            .find(|trigger| trigger.ability == upkeep_id).unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        entry.object.program.ability = Some(upkeep_id);
        entry.trigger_context = TriggerContext::ActualStep { event: upkeep, turn, source_owner: A };
        entry.trigger_source_damage = queued.source_damage;
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: queued.id, cause: queued.cause, discovery: queued.discovery,
        });
        let proposal = super::super::ZoneProposal::for_object(
            &state_true, case_ref, Zone::Graveyard, None,
        ).unwrap();
        let departed = super::super::move_zone(&mut state_true, &catalog, proposal).unwrap().object;
        assert!(!state_true.object(departed).unwrap().permanent_statuses().case_solved);
        assert!(intervening_condition_holds(&state_true, &catalog, &entry).unwrap());
    }

    #[test]
    fn case_public_solve_rechecks_current_lands_and_unlocks_cast_draw() {
        use crate::game::artifacts::{ManaColor, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::StackId;
        use crate::game::effects::resolve_next_instruction;
        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CASE: &str = "00000000-0000-0000-0000-000000000778";
        let ability_id = format!("{CASE}:trigger:front:n1");
        const LAND: &str = "00000000-0000-0000-0000-000000000779";
        const SPELL: &str = "00000000-0000-0000-0000-000000000780";
        use super::super::{CaseSolveCondition, InterveningCondition};
        let draw_id = format!("{CASE}:trigger:front:n2");
        let mut def = w8_base_card(CASE, "Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![ManaColor::Red], false, None);
        let trigger = |step, condition| AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step, player: super::super::StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: Some(condition),
            }),
        };
        def.abilities.push(fixture_ability(
            ability_id.clone(), trigger(Step::End, InterveningCondition::ToSolveCase {
                condition: CaseSolveCondition::ControlledLands { minimum: 1 },
            }),
            vec![], vec![Operation::SolveCase],
        ));
        def.abilities.push(fixture_ability(
            draw_id.clone(),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::case_controller_instant_or_sorcery_cast(),
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: Some(InterveningCondition::CaseSolved),
            }) },
            vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let land = w8_base_card(LAND, "Land fixture", vec![CardType::Land],
            vec![], vec![], false, None);
        let spell = w8_base_card(SPELL, "Sorcery fixture", vec![CardType::Sorcery],
            vec![], vec![ManaColor::Red], false, None);
        let catalog = fixture_catalog_v6(vec![def, land, spell]).unwrap();
        let mut state_true = w8_state(&catalog, vec![
            (CASE, A, Zone::Battlefield), (CASE, A, Zone::Library),
            (LAND, A, Zone::Battlefield), (LAND, B, Zone::Battlefield),
            (SPELL, A, Zone::Hand), (SPELL, B, Zone::Hand),
        ]);
        super::super::enable_event_time(&mut state_true).unwrap();
        begin_receipted_test_turn(&mut state_true, A);
        enter_receipted_test_step(&mut state_true, &catalog, Step::PrecombatMain);
        let case_ref = state_true.battlefield().find(|card| card.definition == CASE).unwrap().reference();
        let held = state_true.battlefield().find(|card| card.definition == LAND && card.controller == A)
            .unwrap().reference();
        begin_receipted_test_turn(&mut state_true, B);
        enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 0);

        let turn = begin_receipted_test_turn(&mut state_true, A);
        let step_evt = enter_receipted_test_step(&mut state_true, &catalog, Step::End);
        assert_eq!(state_true.events.triggers.waiting().count(), 1);
        let queued = state_true.events.triggers.waiting().next().unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep {
                event: step_evt,
                turn,
                source_owner: A,
            },
            trigger_source_damage: queued.source_damage,
            trigger_occurrence: Some(TriggerReceiptId {
                id: queued.id, cause: queued.cause, discovery: queued.discovery,
            }),
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: A,
                kind: StackKind::TriggeredAbility,
                source: Some(case_ref),
                program: ProgramRef {
                    card: CASE.to_string(),
                    ability: Some(ability_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        let mut hand_branch = state_true.clone();
        let proposal = super::super::ZoneProposal::for_object(
            &hand_branch, held, Zone::Graveyard, None,
        ).unwrap();
        super::super::move_zone(&mut hand_branch, &catalog, proposal).unwrap();
        resolve_next_instruction(&mut hand_branch, &catalog, &entry).unwrap();
        assert!(!hand_branch.object(case_ref).unwrap().permanent_statuses().case_solved);
        resolve_next_instruction(&mut state_true, &catalog, &entry).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);
        let saved = state_true.snapshot(catalog.fingerprint());
        state_true = saved.restore(&catalog).unwrap();
        assert!(state_true.object(case_ref).unwrap().permanent_statuses().case_solved);

        let cast = |state: &mut State, seat| {
            let spell = state.cards().find(|card| card.definition == SPELL && card.controller == seat)
                .unwrap().reference();
            let proposal = super::super::ZoneProposal::for_object(state, spell, Zone::Stack, None).unwrap();
            let spell = super::super::move_zone(state, &catalog, proposal).unwrap().object;
            let facts = current_characteristics(state, &catalog, spell).unwrap().unwrap();
            let event = emit(state, EventKind::SpellCast {
                seat, source: spell, origin: Zone::Hand, ability: format!("{SPELL}:fixture:spell"),
                targets: vec![], spent: [0; 6], spent_sources: vec![], kicker_paid: false,
                warped: false, evoked: false, offering: None, announced_x: None, addons: vec![],
                default_destination: None, facts: Some(facts.clone()),
            }).unwrap();
            discover(state, &catalog, event, Occurrence::Cast(&facts)).unwrap();
        };
        let draws = |state: &State| state.events.triggers.waiting()
            .filter(|trigger| trigger.ability == draw_id).count();
        begin_receipted_test_turn(&mut state_true, A);
        enter_receipted_test_step(&mut state_true, &catalog, Step::PrecombatMain);
        begin_receipted_test_turn(&mut hand_branch, A);
        enter_receipted_test_step(&mut hand_branch, &catalog, Step::PrecombatMain);
        cast(&mut hand_branch, A);
        assert_eq!(draws(&hand_branch), 0);
        cast(&mut state_true, B);
        assert_eq!(draws(&state_true), 0);
        cast(&mut state_true, A);
        assert_eq!(draws(&state_true), 1);
        let queued = state_true.events.triggers.waiting()
            .find(|trigger| trigger.ability == draw_id).unwrap().clone();
        validate_trigger_receipt(&state_true, &catalog, &queued).unwrap();
        let mut reward = entry.clone();
        reward.object.program.ability = Some(draw_id.clone());
        reward.trigger_context = queued.context;
        reward.trigger_source_damage = queued.source_damage;
        reward.trigger_occurrence = Some(TriggerReceiptId {
            id: queued.id, cause: queued.cause, discovery: queued.discovery,
        });
        let before = state_true.objects_in(A, Zone::Hand).len();
        resolve_next_instruction(&mut state_true, &catalog, &reward).unwrap();
        assert_eq!(state_true.objects_in(A, Zone::Hand).len(), before + 1);
        let guard = CaseSolveCondition::InstantOrSorcerySpellsCast { minimum: 1 };
        assert!(crate::game::effects::cases::solve_condition_holds(&state_true, &catalog, case_ref, A, guard).unwrap());
        let guard = CaseSolveCondition::InstantOrSorcerySpellsCast { minimum: 2 };
        assert!(!crate::game::effects::cases::solve_condition_holds(&state_true, &catalog, case_ref, A, guard).unwrap());
    }

    #[test]
    fn case_public_solve_reads_controller_metrics_and_receipted_life_gain() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::effects::cases::solve_condition_holds;
        use super::super::CaseSolveCondition as Solve;
        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const CASE: &str = "00000000-0000-0000-0000-000000000778";
        const DETECTIVE: &str = "00000000-0000-0000-0000-000000000781";
        let case = w8_base_card(CASE, "Case fixture", vec![CardType::Enchantment],
            vec!["case"], vec![ManaColor::Red], false, None);
        let detective = w8_base_card(DETECTIVE, "Detective fixture",
            vec![CardType::Creature, CardType::Artifact], vec!["detective"],
            vec![ManaColor::Blue], false, Some(4));
        let catalog = fixture_catalog_v6(vec![case, detective]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (CASE, A, Zone::Battlefield), (DETECTIVE, A, Zone::Battlefield),
            (DETECTIVE, B, Zone::Battlefield),
        ]);
        let case_ref = state.battlefield().find(|card| card.definition == CASE).unwrap().reference();
        super::super::enable_event_time(&mut state).unwrap();
        begin_receipted_test_turn(&mut state, A);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        emit(&mut state, EventKind::LifeChanged { seat: A, delta: 5 }).unwrap();
        emit(&mut state, EventKind::LifeChanged { seat: A, delta: -3 }).unwrap();
        emit(&mut state, EventKind::LifeChanged { seat: B, delta: 3 }).unwrap();
        for (condition, holds) in [
            (Solve::ControlledArtifacts { minimum: 1 }, true),
            (Solve::ControlledArtifacts { minimum: 2 }, false),
            (Solve::ControlledDetectives { minimum: 1 }, true),
            (Solve::ControlledDetectives { minimum: 2 }, false),
            (Solve::ControlledCreaturePower { minimum: 4 }, true),
            (Solve::ControlledCreaturePower { minimum: 5 }, false),
            (Solve::ControlledPermanentColors { minimum: 2 }, true),
            (Solve::ControlledPermanentColors { minimum: 3 }, false),
            (Solve::LifeGained { minimum: 5 }, true),
            (Solve::LifeGained { minimum: 6 }, false),
        ] {
            assert_eq!(solve_condition_holds(&state, &catalog, case_ref, A, condition).unwrap(), holds,
                "{condition:?}");
        }
        begin_receipted_test_turn(&mut state, B);
        enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
        assert!(!solve_condition_holds(&state, &catalog, case_ref, A, Solve::LifeGained { minimum: 1 }).unwrap());
    }

    #[test]
    fn step_intervening_public_condition_checks_trigger_and_resolution_cr_603_4() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::StackId;
        const A: SeatId = SeatId(0);

        const OBS: &str = "00000000-0000-0000-0000-000000000777";
        let ability_id = format!("{OBS}:upkeep");
        let mut def = w8_base_card(
            OBS,
            "Step If Observer",
            vec![CardType::Creature],
            vec![],
            vec![ManaColor::White],
            false,
            Some(2),
        );
        def.abilities.push(AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Battlefield,
                    timing: super::super::Timing::Step {
                        step: Step::End,
                        player: super::super::StepPlayer::Controller(
                            crate::game::artifacts::trigger::PlayerRelation::Controller,
                        ),
                        only_first_postcombat_main: false,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: Some(super::super::InterveningCondition::Public {
                        condition: PublicCondition::ControllerLifeAtLeast { minimum: 10 },
                    }),
                }),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = fixture_catalog_v6(vec![def]).unwrap();

        let make_state_at_upkeep = |life: i32| {
            let mut state = w8_state(&catalog, vec![(OBS, A, Zone::Battlefield)]);
            state.player_mut(A).unwrap().life = life;
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = A;
            state.scheduler.turn.step = Step::End;
            state
        };

        // 1. False at trigger time -> must NOT trigger.
        let mut state_false = make_state_at_upkeep(9);
        publish_step(&mut state_false, &catalog, 1, A, Step::End).unwrap();
        assert_eq!(state_false.events.triggers.waiting().count(), 0);

        // 2. True at trigger time AND true at resolution time -> triggers and holds.
        let mut state_true = make_state_at_upkeep(10);
        let obs_ref = state_true
            .cards()
            .find(|card| card.definition == OBS && card.controller == A)
            .unwrap()
            .reference();
        let step_evt = publish_step(&mut state_true, &catalog, 1, A, Step::End).unwrap();
        assert_eq!(state_true.events.triggers.waiting().count(), 1);
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep {
                event: step_evt,
                turn: 1,
                source_owner: A,
            },
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: A,
                kind: StackKind::TriggeredAbility,
                source: Some(obs_ref),
                program: ProgramRef {
                    card: OBS.to_string(),
                    ability: Some(ability_id),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: false,
        };
        assert!(intervening_condition_holds(&state_true, &catalog, &entry).unwrap());

        // 3. True at trigger time, then FALSE before resolution -> must fizzle per CR 603.4.
        state_true.player_mut(A).unwrap().life = 9;
        assert!(!intervening_condition_holds(&state_true, &catalog, &entry).unwrap());
    }

    #[test]
    fn graveyard_return_observes_owner_and_battlefield_origin_on_opponent_end_step() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::recipient::{OptionalControlled, RecipientRef};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const SOURCE: &str = "00000000-0000-0000-0000-000000000777";
        const ENCHANTMENT: &str = "00000000-0000-0000-0000-000000000778";
        let mut source = w8_base_card(
            SOURCE, "Return observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        source.abilities.push(AbilityDefinition {
            id: format!("{SOURCE}:end"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Graveyard,
                    timing: super::super::Timing::Step {
                        step: Step::End,
                        player: super::super::StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    },
                    cardinality: super::super::Cardinality::EachMember, limit: None,
                    intervening: Some(super::super::InterveningCondition::Public {
                        condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn {
                            card_type: CardType::Enchantment,
                        },
                    }),
                }),
            },
            targets: vec![],
            instructions: vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller, body: vec![Operation::ReturnSourceToHand],
                },
            }],
            costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        });
        let enchantment = w8_base_card(
            ENCHANTMENT, "Enchantment", vec![CardType::Enchantment], vec![],
            vec![], false, None,
        );
        let catalog = fixture_catalog_v6(vec![source, enchantment]).unwrap();
        for (owner, controller, origin, expected) in [
            (A, B, Zone::Battlefield, 1),
            (B, A, Zone::Battlefield, 0),
            (A, A, Zone::Hand, 0),
        ] {
            let mut state = State::from_fixture(&catalog, Fixture {
                game_id: "owner-graveyard-arrival".into(), seed: 7, first_player: A,
                config: GameConfig::default(),
                players: ["A", "B"].into_iter().map(|label| FixturePlayer {
                    label: label.into(), life: 40,
                }).collect(),
                cards: vec![
                    FixtureCard {
                        definition: SOURCE.into(), owner: A, controller: A, zone: Zone::Graveyard,
                        tapped: false, commander: false,
                    },
                    FixtureCard {
                        definition: ENCHANTMENT.into(), owner, controller, zone: origin,
                        tapped: false, commander: false,
                    },
                ],
            }).unwrap();
            super::super::enable_event_time(&mut state).unwrap();
            begin_receipted_test_turn(&mut state, A);
            enter_receipted_test_step(&mut state, &catalog, Step::PrecombatMain);
            begin_receipted_test_turn(&mut state, B);
            let enchantment = state.cards()
                .find(|card| card.definition == ENCHANTMENT).unwrap().reference();
            let proposal = super::super::ZoneProposal::for_object(
                &state, enchantment, Zone::Graveyard, None,
            ).unwrap();
            let movement = super::super::move_zone(&mut state, &catalog, proposal).unwrap();
            if origin == Zone::Battlefield {
                assert!(matches!(event_kind_at(&state, movement.event), Some(EventKind::ZoneChanged {
                    details: Some(details), ..
                }) if details.committed_owner() == Some(owner)
                    && details.before.as_ref().is_some_and(|facts| {
                        facts.reference == enchantment && facts.has_type(CardType::Enchantment)
                    })));
            }
            enter_receipted_test_step(&mut state, &catalog, Step::End);
            assert_eq!(state.events.triggers.waiting().count(), expected);
        }
    }

    #[test]
    fn all_players_life_upkeep_checks_every_live_seat_at_trigger_and_resolution() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};

        const A: SeatId = SeatId(0);
        const C: SeatId = SeatId(2);
        const OBS: &str = "00000000-0000-0000-0000-000000000777";
        let ability_id = format!("{OBS}:upkeep");
        let mut def = w8_base_card(
            OBS, "All-player life upkeep observer", vec![CardType::Artifact], vec![],
            vec![], false, None,
        );
        def.abilities.push(AbilityDefinition {
            id: ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(super::super::Subscription {
                    source: super::super::SourceRoster::Battlefield,
                    timing: super::super::Timing::Step {
                        step: Step::Upkeep,
                        player: super::super::StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: super::super::Cardinality::EachMember,
                    limit: None,
                    intervening: Some(super::super::InterveningCondition::Public {
                        condition: PublicCondition::AllPlayersLifeAtMost { maximum: 10 },
                    }),
                }),
            },
            targets: vec![], instructions: vec![Operation::Transform { target: None }],
            costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        });
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let state = |active, third_life| {
            let mut state = State::from_fixture(&catalog, Fixture {
                game_id: "all-player-life-upkeep".into(), seed: 7, first_player: active,
                config: GameConfig::default(),
                players: [10, 9, third_life].into_iter().enumerate().map(|(i, life)| {
                    FixturePlayer { label: format!("seat-{i}"), life }
                }).collect(),
                cards: vec![FixtureCard {
                    definition: OBS.into(), owner: A, controller: A, zone: Zone::Battlefield,
                    tapped: false, commander: false,
                }],
            }).unwrap();
            super::super::enable_event_time(&mut state).unwrap();
            begin_receipted_test_turn(&mut state, active);
            state
        };

        let mut wrong_turn = state(C, 10);
        enter_receipted_test_step(&mut wrong_turn, &catalog, Step::Upkeep);
        assert_eq!(wrong_turn.events.triggers.waiting().count(), 0);

        let mut above = state(A, 11);
        enter_receipted_test_step(&mut above, &catalog, Step::Upkeep);
        assert_eq!(above.events.triggers.waiting().count(), 0);

        let mut all_in_range = state(A, 10);
        let source = all_in_range.cards().find(|card| card.definition == OBS).unwrap().reference();
        let event = enter_receipted_test_step(&mut all_in_range, &catalog, Step::Upkeep);
        assert_eq!(all_in_range.events.triggers.waiting().count(), 1);
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::ActualStep { event, turn: 1, source_owner: A },
            trigger_source_damage: None, trigger_occurrence: None, public_announcement: None,
            paid_cost: None, action_announcement: None, note: None, previous_effect_result: None,
            triggered_modes: vec![], triggered_target_groups: vec![], triggered_damage_shares: vec![],
            trigger_declaration: None, ward_payment: None, counter_target_snapshot: None,
            is_copy: false, reflexive_body: vec![], reflexive_paid_x: None,
            object: StackObject {
                controller: A, kind: StackKind::TriggeredAbility, source: Some(source),
                program: ProgramRef { card: OBS.into(), ability: Some(ability_id) },
                targets: vec![],
            },
            instruction: 0, targets_checked: false,
        };
        assert!(intervening_condition_holds(&all_in_range, &catalog, &entry).unwrap());
        super::super::apply_life_gain(&mut all_in_range, &catalog, C, 1, None).unwrap();
        assert!(!intervening_condition_holds(&all_in_range, &catalog, &entry).unwrap());
    }

    #[test]
    fn increment_compares_total_paid_to_either_stat_at_each_check() {
        let spent = [1, 0, 1, 0, 0, 1];
        assert!(increment_exceeds_size(spent, Some(2), Some(5)));
        assert!(increment_exceeds_size(spent, Some(5), Some(2)));
        assert!(!increment_exceeds_size(spent, Some(3), Some(3)));
        assert!(!increment_exceeds_size(spent, Some(4), Some(6)));
        assert!(increment_exceeds_size([0; 6], Some(-1), Some(4)));
        assert!(!increment_exceeds_size([0; 6], Some(0), Some(4)));
        assert!(!increment_exceeds_size(spent, None, None));
    }

    #[test]
    fn spell_cast_owner_predicate_matches_on_stack_and_after_counter() {
        use crate::game::artifacts::object_predicate::{ControllerRelation, SeatRelation};
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const OBS: &str = "64000000-0000-0000-0000-000000000001";
        const NONCREATURE: &str = "64000000-0000-0000-0000-000000000002";
        const CREATURE: &str = "64000000-0000-0000-0000-000000000003";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(
                OBS,
                "Owner Cast Observer",
                vec![CardType::Creature],
                vec![],
                vec![ManaColor::Black],
                false,
                Some(2),
            ),
            w8_base_card(
                NONCREATURE,
                "Noncreature Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Blue],
                false,
                None,
            ),
            w8_base_card(
                CREATURE,
                "Creature Spell",
                vec![CardType::Creature],
                vec![],
                vec![ManaColor::Green],
                false,
                Some(2),
            ),
        ])
        .unwrap();

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "spell-cast-owner-tests".into(),
                seed: 11,
                first_player: A,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: OBS.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: NONCREATURE.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: NONCREATURE.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: B,
                        controller: B,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let observer = state
            .cards()
            .find(|card| card.definition == OBS)
            .unwrap()
            .reference();
        let nonowned_nc_hand = state
            .cards()
            .find(|card| card.definition == NONCREATURE && card.owner == B)
            .unwrap()
            .reference();
        let own_nc_hand = state
            .cards()
            .find(|card| card.definition == NONCREATURE && card.owner == A)
            .unwrap()
            .reference();
        let nonowned_cr_hand = state
            .cards()
            .find(|card| card.definition == CREATURE && card.owner == B)
            .unwrap()
            .reference();

        let nonowned_nc = state
            .move_object(nonowned_nc_hand, Zone::Stack, Some(B))
            .unwrap();
        state.object_mut(nonowned_nc).unwrap().controller = A;
        let own_nc = state
            .move_object(own_nc_hand, Zone::Stack, Some(A))
            .unwrap();
        let nonowned_cr = state
            .move_object(nonowned_cr_hand, Zone::Stack, Some(B))
            .unwrap();
        state.object_mut(nonowned_cr).unwrap().controller = A;

        let nonowned_nc_facts = current_characteristics(&state, &catalog, nonowned_nc)
            .unwrap()
            .unwrap();
        let own_nc_facts = current_characteristics(&state, &catalog, own_nc)
            .unwrap()
            .unwrap();
        let nonowned_cr_facts = current_characteristics(&state, &catalog, nonowned_cr)
            .unwrap()
            .unwrap();

        let timing = super::super::Timing::SpellCast {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::ContextController,
                owner: Some(SeatRelation::Opponent),
                types_none: vec![CardType::Creature],
                ..Default::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: None,
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        };

        let read = np_rules_events_occurrences::host::CharacteristicRead::new(occ_host(), &state, &catalog);
        assert!(
            matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Hand,
                false,
                [0; 6],
                &[],
                &[],
                &own_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_cr_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );

        // The observer is 2/2. Ownership of a spell cast from exile is irrelevant.
        let increment = Timing::increment_cast();
        let qualifies = |controller, spent| {
            matches_spell_cast_event_base(
                &state, &read, Zone::Exile, false, spent, &[], &[],
                &nonowned_nc_facts, &increment, observer, controller,
            ).unwrap()
        };
        assert!(qualifies(A, [1, 1, 1, 0, 0, 0]));
        assert!(!qualifies(A, [1, 1, 0, 0, 0, 0]));
        assert!(!qualifies(B, [1, 1, 1, 0, 0, 0]));

        // Countering the spells moves them off the stack (new ObjectRef);
        // cast-time owner matching must still succeed for the matching spell.
        state
            .move_object(nonowned_nc, Zone::Graveyard, None)
            .unwrap();
        state.move_object(own_nc, Zone::Graveyard, None).unwrap();
        state
            .move_object(nonowned_cr, Zone::Graveyard, None)
            .unwrap();
        assert!(state.object(nonowned_nc).is_err());

        let read = np_rules_events_occurrences::host::CharacteristicRead::new(occ_host(), &state, &catalog);
        assert!(
            matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Hand,
                false,
                [0; 6],
                &[],
                &[],
                &own_nc_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
        assert!(
            !matches_spell_cast_event_base(
                &state,
                &read,
                Zone::Exile,
                false,
                [0; 6],
                &[],
                &[],
                &nonowned_cr_facts,
                &timing,
                observer,
                A,
            )
            .unwrap()
        );
    }

    #[test]
    fn spell_cast_qualified_number_minimum_color_count_skips_monocolor() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const OBS: &str = "65000000-0000-0000-0000-000000000001";
        const MONO: &str = "65000000-0000-0000-0000-000000000002";
        const MULTI: &str = "65000000-0000-0000-0000-000000000003";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(
                OBS,
                "Multicolor Observer",
                vec![CardType::Creature],
                vec![],
                vec![],
                false,
                Some(2),
            ),
            w8_base_card(
                MONO,
                "Monocolor Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Blue],
                false,
                None,
            ),
            w8_base_card(
                MULTI,
                "Multicolor Spell",
                vec![CardType::Sorcery],
                vec![],
                vec![ManaColor::Blue, ManaColor::Green],
                false,
                None,
            ),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (OBS, A, Zone::Battlefield),
                (MONO, A, Zone::Stack),
                (MULTI, A, Zone::Stack),
                (MULTI, A, Zone::Stack),
            ],
        );
        let observer = state
            .cards()
            .find(|card| card.definition == OBS)
            .unwrap()
            .reference();
        let mono = state
            .cards()
            .find(|card| card.definition == MONO)
            .unwrap()
            .reference();
        let multis: Vec<ObjectRef> = state
            .cards()
            .filter(|card| card.definition == MULTI)
            .map(|card| card.reference())
            .collect();

        let emit_cast = |state: &mut State, spell: ObjectRef, def: &str| {
            let facts = current_characteristics(state, &catalog, spell)
                .unwrap()
                .unwrap();
            emit(
                state,
                EventKind::SpellCast {
                    seat: A,
                    source: spell,
                    origin: Zone::Hand,
                    ability: format!("{def}:fixture:spell"),
                    targets: Vec::new(),
                    spent: [0; 6],
                    spent_sources: Vec::new(),
                    kicker_paid: false,
                    warped: false,
                    evoked: false,
                    offering: None,
                    announced_x: None,
                    addons: Vec::new(),
                    default_destination: None,
                    facts: Some(facts),
                },
            )
            .unwrap()
        };

        let mono_evt = emit_cast(&mut state, mono, MONO);
        let first_multi_evt = emit_cast(&mut state, multis[0], MULTI);
        let second_multi_evt = emit_cast(&mut state, multis[1], MULTI);

        let timing = super::super::Timing::SpellCast {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                minimum_color_count: Some(2),
                ..Default::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: Some(1),
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        };

        let read = np_rules_events_occurrences::host::CharacteristicRead::new(occ_host(), &state, &catalog);
        assert!(
            !matches_spell_cast_in_state(&state, &read, mono_evt, &timing, observer, A).unwrap()
        );
        assert!(
            matches_spell_cast_in_state(&state, &read, first_multi_evt, &timing, observer, A)
                .unwrap()
        );
        assert!(
            !matches_spell_cast_in_state(&state, &read, second_multi_evt, &timing, observer, A)
                .unwrap()
        );
    }
    #[test]
    fn self_mutated_trigger_discovery_validation_and_roundtrip() {
        use crate::game::artifacts::{fixture_catalog, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const MUTANT: &str = "66000000-0000-0000-0000-000000000001";
        const OTHER: &str = "66000000-0000-0000-0000-000000000002";

        // TriggerContext::Mutated serde round-trip.
        let ctx = TriggerContext::Mutated {
            event: EventId(7),
            permanent: obj(1, 1),
        };
        let encoded = serde_json::to_value(ctx).expect("serialize TriggerContext::Mutated");
        assert_eq!(encoded["kind"], "mutated");
        let decoded: TriggerContext =
            serde_json::from_value(encoded).expect("deserialize TriggerContext::Mutated");
        assert_eq!(decoded, ctx);

        // Occurrence matching: self matches, other and Entry do not.
        let mutant_facts = facts(1, A, Zone::Battlefield, vec![CardType::Creature]);
        let occ = Occurrence::Mutated(&mutant_facts);
        assert!(occ.matches_legacy(occ_host(), &TriggerEvent::SelfMutated, obj(1, 1), A));
        assert!(!occ.matches_legacy(occ_host(), &TriggerEvent::SelfMutated, obj(2, 1), A));
        assert!(!Occurrence::Entry(&mutant_facts).matches_legacy(occ_host(), 
            &TriggerEvent::SelfMutated,
            obj(1, 1),
            A
        ));
        assert_eq!(
            occ.context(EventId(9)),
            TriggerContext::Mutated {
                event: EventId(9),
                permanent: obj(1, 1),
            }
        );

        let mut mutant_card = w8_base_card(
            MUTANT,
            "Vulpikeet Fixture",
            vec![CardType::Creature],
            vec!["Fox", "Bird"],
            vec![crate::game::artifacts::ManaColor::White],
            false,
            Some(2),
        );
        mutant_card.abilities.push(AbilityDefinition {
            id: format!("{MUTANT}:mutate_trigger"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfMutated,
            },
            targets: Vec::new(),
            instructions: vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let other_card = w8_base_card(
            OTHER,
            "Other Creature",
            vec![CardType::Creature],
            vec!["Beast"],
            vec![crate::game::artifacts::ManaColor::Green],
            false,
            Some(2),
        );
        let catalog = fixture_catalog_v6(vec![mutant_card, other_card.clone()]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (MUTANT, A, Zone::Battlefield),
                (OTHER, A, Zone::Battlefield),
            ],
        );
        let mutant_ref = state
            .cards()
            .find(|card| card.definition == MUTANT)
            .unwrap()
            .reference();
        let other_ref = state
            .cards()
            .find(|card| card.definition == OTHER)
            .unwrap()
            .reference();

        let mutate_evt = emit(
            &mut state,
            EventKind::Mutated {
                permanent: mutant_ref,
                merged_card: OTHER.to_string(),
            },
        )
        .unwrap();

        // Wrong permanent rejected before discovery.
        assert!(discover_mutated(&mut state, &catalog, mutate_evt, other_ref).is_err());

        // Valid discovery creates one validated SelfMutated trigger.
        discover_mutated(&mut state, &catalog, mutate_evt, mutant_ref).unwrap();
        assert_eq!(state.events.triggers.waiting().count(), 1);
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.source, Some(mutant_ref));
        assert_eq!(
            trigger.context,
            TriggerContext::Mutated {
                event: mutate_evt,
                permanent: mutant_ref,
            }
        );

        // Forged receipt targeting another object fails validation.
        let mut forged = trigger.clone();
        forged.source = Some(other_ref);
        assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());

        let mut forged_ctx = trigger;
        forged_ctx.context = TriggerContext::Mutated {
            event: mutate_evt,
            permanent: other_ref,
        };
        assert!(validate_trigger_receipt(&state, &catalog, &forged_ctx).is_err());

        // Schema < 6 never discovers SelfMutated triggers.
        let v3_catalog = fixture_catalog(vec![other_card]).unwrap();
        let mut v3_state = w8_state(&v3_catalog, vec![(OTHER, A, Zone::Battlefield)]);
        let v3_ref = v3_state
            .cards()
            .find(|card| card.definition == OTHER)
            .unwrap()
            .reference();
        let v3_evt = emit(
            &mut v3_state,
            EventKind::Mutated {
                permanent: v3_ref,
                merged_card: OTHER.to_string(),
            },
        )
        .unwrap();
        discover_mutated(&mut v3_state, &v3_catalog, v3_evt, v3_ref).unwrap();
        assert_eq!(v3_state.events.triggers.waiting().count(), 0);
    }

    #[test]
    fn self_class_level_changed_discovery_validation_and_roundtrip() {
        use crate::game::artifacts::{fixture_catalog, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const CLASS_ID: &str = "66000000-0000-0000-0000-000000000101";
        const OTHER_ID: &str = "66000000-0000-0000-0000-000000000102";

        // TriggerContext::ClassLevelChanged serde round-trip.
        let ctx = TriggerContext::ClassLevelChanged {
            event: EventId(12),
            permanent: obj(3, 1),
        };
        let encoded = serde_json::to_value(ctx).expect("serialize TriggerContext::ClassLevelChanged");
        assert_eq!(encoded["kind"], "class_level_changed");
        let decoded: TriggerContext =
            serde_json::from_value(encoded).expect("deserialize TriggerContext::ClassLevelChanged");
        assert_eq!(decoded, ctx);

        // Occurrence matching: self + exact level matches; other object / wrong level / Entry do not.
        let class_facts = facts(1, A, Zone::Battlefield, vec![CardType::Enchantment]);
        let occ = Occurrence::ClassLevelChanged {
            facts: &class_facts,
            level: 2,
        };
        assert!(occ.matches_legacy(occ_host(), &TriggerEvent::SelfClassLevelChanged { level: 2 }, obj(1, 1), A));
        assert!(!occ.matches_legacy(occ_host(), &TriggerEvent::SelfClassLevelChanged { level: 3 }, obj(1, 1), A));
        assert!(!occ.matches_legacy(occ_host(), &TriggerEvent::SelfClassLevelChanged { level: 2 }, obj(2, 1), A));
        assert!(!Occurrence::Entry(&class_facts).matches_legacy(occ_host(), 
            &TriggerEvent::SelfClassLevelChanged { level: 2 },
            obj(1, 1),
            A
        ));
        assert_eq!(
            occ.context(EventId(9)),
            TriggerContext::ClassLevelChanged {
                event: EventId(9),
                permanent: obj(1, 1),
            }
        );

        let mut class_card = w8_base_card(
            CLASS_ID,
            "Stormchaser's Talent Fixture",
            vec![CardType::Enchantment],
            vec!["Class"],
            vec![crate::game::artifacts::ManaColor::Blue],
            false,
            None,
        );
        class_card.abilities.push(AbilityDefinition {
            id: format!("{CLASS_ID}:level_2"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfClassLevelChanged { level: 2 },
            },
            targets: Vec::new(),
            instructions: vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        class_card.abilities.push(AbilityDefinition {
            id: format!("{CLASS_ID}:level_3"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfClassLevelChanged { level: 3 },
            },
            targets: Vec::new(),
            instructions: vec![crate::game::artifacts::Operation::Draw { amount: 2 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let other_card = w8_base_card(
            OTHER_ID,
            "Other Class",
            vec![CardType::Enchantment],
            vec!["Class"],
            vec![crate::game::artifacts::ManaColor::White],
            false,
            None,
        );
        let catalog = fixture_catalog_v6(vec![class_card, other_card.clone()]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (CLASS_ID, A, Zone::Battlefield),
                (OTHER_ID, A, Zone::Battlefield),
            ],
        );
        let class_ref = state
            .cards()
            .find(|card| card.definition == CLASS_ID)
            .unwrap()
            .reference();
        let other_ref = state
            .cards()
            .find(|card| card.definition == OTHER_ID)
            .unwrap()
            .reference();

        // Not yet level 2 -> does not emit.
        assert!(publish_class_level_changed(&mut state, &catalog, class_ref, 2).unwrap().is_none());

        // Advance to level 2 -> emits and discovers only the level 2 trigger.
        state
            .commit_permanent_status_change(
                class_ref,
                crate::game::layers::PermanentStatusChange::SetClassLevel {
                    expected: None,
                    level: 2,
                },
            )
            .unwrap();
        let lvl2_evt = publish_class_level_changed(&mut state, &catalog, class_ref, 2)
            .unwrap()
            .expect("level 2 transition emits ClassLevelChanged");
        // Duplicate call for same level/incarnation is suppressed.
        assert!(publish_class_level_changed(&mut state, &catalog, class_ref, 2).unwrap().is_none());
        // Wrong permanent/level rejected before discovery.
        assert!(discover_class_level_changed(&mut state, &catalog, lvl2_evt, other_ref, 2).is_err());
        assert!(discover_class_level_changed(&mut state, &catalog, lvl2_evt, class_ref, 3).is_err());

        assert_eq!(state.events.triggers.waiting().count(), 1);
        validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        let trigger = state.events.triggers.waiting().next().unwrap().clone();
        assert_eq!(trigger.source, Some(class_ref));
        assert_eq!(trigger.ability, format!("{CLASS_ID}:level_2"));
        assert_eq!(
            trigger.context,
            TriggerContext::ClassLevelChanged {
                event: lvl2_evt,
                permanent: class_ref,
            }
        );

        // Forged receipts fail validation.
        let mut forged = trigger.clone();
        forged.source = Some(other_ref);
        assert!(validate_trigger_receipt(&state, &catalog, &forged).is_err());

        let mut forged_lvl = trigger;
        forged_lvl.ability = format!("{CLASS_ID}:level_3");
        assert!(validate_trigger_receipt(&state, &catalog, &forged_lvl).is_err());

        // Schema < 6 never emits or discovers ClassLevelChanged triggers.
        let v3_catalog = fixture_catalog(vec![other_card]).unwrap();
        let mut v3_state = w8_state(&v3_catalog, vec![(OTHER_ID, A, Zone::Battlefield)]);
        let v3_ref = v3_state
            .cards()
            .find(|card| card.definition == OTHER_ID)
            .unwrap()
            .reference();
        let v3_evt = emit(
            &mut v3_state,
            EventKind::ClassLevelChanged {
                permanent: v3_ref,
                controller: A,
                level: 2,
            },
        )
        .unwrap();
        discover_class_level_changed(&mut v3_state, &v3_catalog, v3_evt, v3_ref, 2).unwrap();
        assert_eq!(v3_state.events.triggers.waiting().count(), 0);
    }

    #[test]
    fn self_exploited_receipt_validates_after_source_leaves_battlefield() {
        let controller = SeatId(0);
        let exploiter_id = "00000000-0000-0000-0000-000000000099";
        let mut exploiter = w8_base_card(
            exploiter_id,
            "Exploiter",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(2),
        );
        exploiter.abilities.push(AbilityDefinition {
            id: format!("{exploiter_id}:on_exploit"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfExploited)),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![exploiter]).unwrap();
        let mut state = w8_state(&catalog, vec![(exploiter_id, controller, Zone::Battlefield)]);
        let self_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let leave =
            super::super::ZoneProposal::for_object(&state, self_ref, Zone::Graveyard, None)
                .unwrap();
        let arrival = super::super::move_zone(&mut state, &catalog, leave).unwrap();
        let exploit_event =
            publish_exploited(&mut state, &catalog, self_ref, self_ref, controller, arrival.event)
                .unwrap()
                .expect("self-sacrifice must emit EventKind::Exploited");
        let trigger = super::super::journal(&state)
            .iter()
            .find_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence }
                    if event.cause == Some(exploit_event) =>
                {
                    Some(occurrence.clone())
                }
                _ => None,
            })
            .expect("self-exploited trigger discovered");
        let receipt_sub = sub(Timing::SelfExploited);
        assert!(
            bound_self_exploited_subscription(&state, &catalog, &trigger, &receipt_sub, self_ref)
                .unwrap()
        );
        // Never binds to a different source or to Timing::Sacrificed.
        assert!(
            !bound_self_exploited_subscription(
                &state,
                &catalog,
                &trigger,
                &receipt_sub,
                obj(999, 1)
            )
            .unwrap()
        );
        let sac_sub = sub(Timing::Sacrificed {
            subject: super::super::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            previous_controller: crate::game::artifacts::trigger::PlayerRelation::Controller,
            token: None,
            during_own_turn: false,
        });
        assert!(
            !bound_self_exploited_subscription(&state, &catalog, &trigger, &sac_sub, self_ref)
                .unwrap()
        );
    }

    #[test]
    fn self_became_monstrous_emits_once_and_fails_closed_on_wrong_event() {
        let controller = SeatId(0);
        let card_id = "00000000-0000-0000-0000-000000000147";
        let mut creature = w8_base_card(
            card_id,
            "Ember Swallower",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(4),
        );
        creature.abilities.push(AbilityDefinition {
            id: format!("{card_id}:on_monstrous"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfBecameMonstrous)),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = w8_state(&catalog, vec![(card_id, controller, Zone::Battlefield)]);
        let self_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        // Not yet monstrous -> does not emit.
        assert!(publish_became_monstrous(&mut state, &catalog, self_ref, 3).unwrap().is_none());
        // Transition !monstrous -> monstrous emits once and discovers trigger.
        state
            .commit_permanent_status_change(
                self_ref,
                crate::game::layers::PermanentStatusChange::BecomeMonstrous(3),
            )
            .unwrap();
        let monstrous_event = publish_became_monstrous(&mut state, &catalog, self_ref, 3)
            .unwrap()
            .expect("first monstrous transition emits EventKind::BecameMonstrous");
        // Calling again on the same already-monstrous incarnation does not emit.
        assert!(publish_became_monstrous(&mut state, &catalog, self_ref, 3).unwrap().is_none());
        let trigger = super::super::journal(&state)
            .iter()
            .find_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence }
                    if event.cause == Some(monstrous_event) =>
                {
                    Some(occurrence.clone())
                }
                _ => None,
            })
            .expect("self-became-monstrous trigger discovered");
        let receipt_sub = sub(Timing::SelfBecameMonstrous);
        assert!(
            bound_self_became_monstrous_subscription(&state, &catalog, &trigger, &receipt_sub, self_ref)
                .unwrap()
        );
        // Fails closed on wrong source and wrong timing.
        assert!(
            !bound_self_became_monstrous_subscription(
                &state,
                &catalog,
                &trigger,
                &receipt_sub,
                obj(999, 1),
            )
            .unwrap()
        );
        let exploit_sub = sub(Timing::SelfExploited);
        assert!(
            !bound_self_became_monstrous_subscription(
                &state,
                &catalog,
                &trigger,
                &exploit_sub,
                self_ref,
            )
            .unwrap()
        );
    }

    #[test]
    fn entrant_comparisons_distinguish_power_and_live_creature_count() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use super::super::EntryComparison;
        let small = "00000000-0000-0000-0000-000000000777";
        let big = "00000000-0000-0000-0000-000000000778";
        let def = |id, power| w8_base_card(id, "Test creature", vec![CardType::Creature],
            vec![], vec![ManaColor::Green], false, Some(power));
        let catalog = fixture_catalog_v6(vec![def(small, 1), def(big, 3)]).unwrap();
        let a = SeatId(0);
        let mut state = w8_state(&catalog, vec![(small, a, Zone::Battlefield),
            (big, a, Zone::Battlefield), (small, SeatId(1), Zone::Battlefield)]);
        let source = state.battlefield().find(|card| card.controller == a && card.definition == small).unwrap().reference();
        let subject = state.battlefield().find(|card| card.definition == big).unwrap().reference();
        let (event, _) = w8_emit_entry(&mut state, &catalog, subject);
        let check = |state: &State, comparison| entry_comparison_holds(state, &catalog, comparison, source, a, subject, event).unwrap();
        assert!(check(&state, EntryComparison::OtherGreaterPower));
        assert!(!check(&state, EntryComparison::ControlledOneOne));
        assert!(check(&state, EntryComparison::TwoOtherCreatures));
        assert!(check(&state, EntryComparison::OtherUncastNontoken));
        assert!(!check(&state, EntryComparison::SelfOrControlledNonhandCast));
        state.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(!check(&state, EntryComparison::OtherGreaterPower));
        assert!(!check(&state, EntryComparison::TwoOtherCreatures));
    }

    #[test]
    fn same_turn_attack_fires_once_per_declaration_and_revalidates_after_roundtrip() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};
        use crate::game::events;
        let id = "00000000-0000-0000-0000-000000000777";
        let mut def = w8_base_card(id, "Attack watcher", vec![CardType::Creature], vec![],
            vec![ManaColor::White], false, Some(2));
        let ability = format!("{id}:delayed:0");
        def.abilities.push(AbilityDefinition {
            id: ability.clone(), kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
            targets: vec![], instructions: vec![Operation::UntapControlledCreaturesOnAttack],
            costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        });
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let a = SeatId(0);
        let mut state = w8_state(&catalog, vec![(id, a, Zone::Battlefield), (id, a, Zone::Battlefield)]);
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = a;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active:a, number:1 })).unwrap();
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let cause = events::publish_step(&mut state, &catalog, 1, a, Step::PrecombatMain).unwrap();
        events::schedule_registered_trigger(
            &mut state, &catalog, events::DelayClock::SameTurnAttack { turn:1, attacker:a },
            TriggerSpec { source:None, controller:a, card:id.into(), ability }, cause,
            events::DelayedRegistration { repetition:events::DelayRepetition::Once,
                expires_turn:Some(1), referred:vec![] },
        ).unwrap();
        state.scheduler.turn.step = Step::DeclareAttackers;
        state.scheduler.step_occurrence += 1;
        events::publish_step(&mut state, &catalog, 1, a, Step::DeclareAttackers).unwrap();
        let fired = |state: &State| events::journal(state).iter()
            .filter(|row| matches!(row.kind, EventKind::DelayedTriggerFired { .. })).count();
        publish_attack_declaration(&mut state, &catalog, AttackDeclaration {active:a,members:vec![]}, vec![]).unwrap();
        assert_eq!(fired(&state), 0);
        let members: Vec<_> = state.battlefield().map(|card| DeclaredAttack {
            had_counter: card.counters.values().any(|count| *count > 0),
            attached_attack_sources: Vec::new(),
            facts: current_characteristics(&state, &catalog, card.reference()).unwrap().unwrap(),
            recipient: AttackRecipient::Player(SeatId(1)), commander:None, token:None, equipment:vec![], saddled:false,
        }).collect();
        let attackers: Vec<_> = members.iter().map(|row| AttackAssignment {
            attacker:row.facts.reference, defender:SeatId(1), permanent:None,
        }).collect();
        for _ in 0..2 {
            publish_attack_declaration(&mut state, &catalog,
                AttackDeclaration {active:a,members:members.clone()}, attackers.clone()).unwrap();
            assert_eq!(fired(&state), 1);
            let reopened: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
            events::triggers::validate_delayed_firings(&reopened).unwrap();
        }
    }

    #[test]
    fn w8_creature_attacks_env_subjects_match_and_respect_journal() {
        use crate::game::artifacts::{ManaColor, fixture_catalog_v6};

        const A: SeatId = SeatId(0);
        const B: SeatId = SeatId(1);
        const SRC: &str = "72000000-0000-0000-0000-000000000001";
        const LEGEND: &str = "72000000-0000-0000-0000-000000000002";
        const DINO: &str = "72000000-0000-0000-0000-000000000003";
        const CURSE: &str = "72000000-0000-0000-0000-000000000004";
        const AURA: &str = "72000000-0000-0000-0000-000000000005";

        let catalog = fixture_catalog_v6(vec![
            w8_base_card(SRC, "Aurelia", vec![CardType::Creature], vec!["Angel"], vec![ManaColor::Red], true, Some(3)),
            w8_base_card(LEGEND, "Merry", vec![CardType::Creature], vec!["Halfling"], vec![ManaColor::White], true, Some(2)),
            w8_base_card(DINO, "Other Dino", vec![CardType::Creature], vec!["Dinosaur"], vec![ManaColor::Green], false, Some(3)),
            w8_base_card(CURSE, "Curse", vec![CardType::Enchantment], vec!["Aura"], vec![ManaColor::Green], false, None),
            w8_base_card(AURA, "Glove", vec![CardType::Artifact], vec!["Equipment"], vec![], false, None),
        ])
        .unwrap();

        let mut state = w8_state(
            &catalog,
            vec![
                (SRC, A, Zone::Battlefield),
                (LEGEND, A, Zone::Battlefield),
                (CURSE, A, Zone::Battlefield),
                (AURA, A, Zone::Battlefield),
            ],
        );

        let src = state.battlefield().find(|c| c.definition == SRC).unwrap().reference();
        let legend = state.battlefield().find(|c| c.definition == LEGEND).unwrap().reference();
        let curse = state.battlefield().find(|c| c.definition == CURSE).unwrap().reference();
        let aura = state.battlefield().find(|c| c.definition == AURA).unwrap().reference();
        state.object_mut(curse).unwrap().attached_to = Some(AttachmentTarget::Player(B));
        state.object_mut(aura).unwrap().attached_to = Some(AttachmentTarget::Object(src));

        let src_facts = current_characteristics(&state, &catalog, src).unwrap().unwrap();
        let legend_facts = current_characteristics(&state, &catalog, legend).unwrap().unwrap();

        // Turn 1, first combat phase
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active: A, number: 1 })).unwrap();
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::StepBegan { active: A, step: Step::BeginningCombat })).unwrap();
        let decl1 = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![
                        DeclaredAttack {
                            attached_attack_sources: vec![(aura, A)],
                            facts: src_facts.clone(),
                            recipient: AttackRecipient::Player(B),
                            commander: None,
                            token: None,
                            equipment: Vec::new(),
                            had_counter: false,
                            saddled: false,
                        },
                        DeclaredAttack {
                            attached_attack_sources: Vec::new(),
                            facts: legend_facts.clone(),
                            recipient: AttackRecipient::Player(B),
                            commander: None,
                            token: None,
                            equipment: Vec::new(),
                            had_counter: false,
                            saddled: false,
                        },
                    ],
                }),
            }),
        )
        .unwrap();

        let unblocked = emit(&mut state, EventKind::Combat(CombatEvent::AttackersUnblocked {
            declaration: decl1, attackers: vec![src],
        })).unwrap();
        let unblocked_subscription = sub(Timing::Unblocked { subject: AttackSubject::Source });
        let verify_unblocked = |cause, source, member, attacker, recipient| {
            let occurrence = Trigger {
                id: crate::game::events::TriggerId(1),
                source: Some(source),
                controller: A,
                card: SRC.into(),
                ability: format!("{SRC}:watch"),
                cause,
                context: TriggerContext::Attack {
                    declaration: decl1, member, attacker, recipient,
                },
                source_damage: None,
                discovery: None,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
                granted: false,
            };
            bound_timing_subscription(&state, &catalog, &occurrence, &unblocked_subscription, source).unwrap()
        };
        let defender = AttackRecipient::Player(B);
        assert!(verify_unblocked(unblocked, src, 0, src, defender));
        assert!(!verify_unblocked(decl1, src, 0, src, defender));
        assert!(!verify_unblocked(unblocked, legend, 1, legend, defender));
        assert!(!verify_unblocked(unblocked, src, 1, src, defender));
        assert!(!verify_unblocked(unblocked, src, 0, src, AttackRecipient::Player(A)));

        // A matching first member cannot authorize a different attacker or recipient.
        let mut subscription = sub(Timing::Attack {
            subject: AttackSubject::PlayerAttacks {
                attacker: PlayerAttackedAttacker::Any,
                min_attackers: 1,
            },
        });
        subscription.cardinality = Cardinality::OneOrMore;
        subscription.validate().unwrap();
        let verify = |subscription: &crate::game::events::Subscription, attacker, recipient| {
            let trigger = Trigger {
                id: crate::game::events::TriggerId(1),
                source: Some(src),
                controller: A,
                card: SRC.into(),
                ability: format!("{SRC}:watch"),
                cause: decl1,
                context: TriggerContext::Attack {
                    declaration: decl1, member: 0, attacker, recipient,
                },
                source_damage: None,
                discovery: None,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
                granted: false,
            };
            bound_timing_subscription(&state, &catalog, &trigger, subscription, src).unwrap()
        };
        assert!(verify(&subscription, src, AttackRecipient::Player(B)));
        assert!(!verify(&subscription, legend, AttackRecipient::Player(B)));
        assert!(!verify(&subscription, src, AttackRecipient::Player(A)));

        let self_or_host = AttackSubject::SourceOrAttachedCreature;
        let host_subscription = sub(Timing::Attack { subject: self_or_host.clone() });
        host_subscription.validate().unwrap();
        assert!(verify(&host_subscription, src, AttackRecipient::Player(B)));
        assert!(!verify(&host_subscription, src, AttackRecipient::Player(A)));
        assert!(!verify(&host_subscription, legend, AttackRecipient::Player(B)));
        let has_trigger = |member, attacker, source, controller| {
            matches_attack_subject_in_state(
                &state, &catalog, decl1, member, attacker, source, controller, &self_or_host,
            ).unwrap()
        };
        assert!(has_trigger(0, src, src, A));
        assert!(has_trigger(0, src, aura, A));
        assert!(!has_trigger(1, legend, aura, A));
        assert!(!has_trigger(0, src, aura, B));
        assert!(!has_trigger(0, legend, aura, A));

        let legendary_pair = AttackSubject::TwoLegendaryAttackers;
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &legendary_pair).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, A, &legendary_pair).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A,
            &AttackSubject::TwoFlyingAttackers).unwrap());
        let per_player = |subtypes_all: Vec<String>| AttackSubject::QualifiedPlayerBatch {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                subtypes_all,
                ..Default::default()
            },
        };
        let any = per_player(vec![]);
        let halfling = per_player(vec!["halfling".to_owned()]);
        let per_player_subscription = sub(Timing::Attack { subject: any.clone() });
        per_player_subscription.validate().unwrap();
        assert!(verify(&per_player_subscription, src, AttackRecipient::Player(B)));
        assert!(!verify(&per_player_subscription, src, AttackRecipient::Player(A)));
        assert!(!verify(&per_player_subscription, legend, AttackRecipient::Player(B)));
        let qualifies = |index, attack, subject: &AttackSubject| {
            matches_attack_subject_in_state(&state, &catalog, decl1, index, attack, src, A, subject).unwrap()
        };
        assert!(qualifies(0, src, &any));
        assert!(!qualifies(1, legend, &any));
        assert!(!qualifies(0, src, &halfling));
        assert!(qualifies(1, legend, &halfling));
        assert!(!qualifies(1, src, &halfling));
        let mut split = event_kind(&state, decl1).and_then(attack_declaration).unwrap().clone();
        split.members[0].token = Some(false);
        split.members[1].token = Some(true);
        split.members[1].recipient = AttackRecipient::Player(SeatId(2));
        let mut split_state = state.clone();
        let split_event = emit(&mut split_state, EventKind::Combat(CombatEvent::AttackersDeclared {
            player: A,
            attackers: Vec::new(),
            declaration: Some(split),
        })).unwrap();
        let nontokens = AttackSubject::QualifiedPlayerBatch {
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                token: Some(false),
                ..Default::default()
            },
        };
        assert!(matches_attack_subject_in_state(&split_state, &catalog, split_event, 0, src, src, A, &any).unwrap());
        assert!(matches_attack_subject_in_state(&split_state, &catalog, split_event, 1, legend, src, A, &any).unwrap());
        assert!(matches_attack_subject_in_state(&split_state, &catalog, split_event, 0, src, src, A, &nontokens).unwrap());
        assert!(!matches_attack_subject_in_state(&split_state, &catalog, split_event, 1, legend, src, A, &nontokens).unwrap());


        let sealed = crate::game::artifacts::ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        };
        let qualified_recipient = AttackSubject::QualifiedPlayerOrPlaneswalker {
            predicate: crate::game::artifacts::ObjectPredicate {
                power: Some(crate::game::artifacts::object_predicate::PowerBound::AtMost(3)),
                ..sealed.clone()
            },
        };
        let counted_declaration = AttackSubject::QualifiedDeclaration {
            predicate: sealed,
            minimum: 3,
        };
        let mut spread = event_kind(&state, decl1).and_then(attack_declaration).unwrap().clone();
        spread.members[1].recipient = AttackRecipient::Object(combat::AttackedObject {
            permanent: combat::AttackedPermanent {
                object: obj(110, 1),
                kind: combat::AttackedPermanentKind::Planeswalker,
            },
            defending_player: B,
        });
        let mut battle_attacker = spread.members[0].clone();
        battle_attacker.facts.reference = obj(111, 1);
        battle_attacker.recipient = AttackRecipient::Object(combat::AttackedObject {
            permanent: combat::AttackedPermanent {
                object: obj(112, 1),
                kind: combat::AttackedPermanentKind::Battle,
            },
            defending_player: B,
        });
        spread.members.push(battle_attacker);
        let spread_event = emit(&mut split_state, EventKind::Combat(CombatEvent::AttackersDeclared {
            player: A,
            attackers: Vec::new(),
            declaration: Some(spread),
        })).unwrap();
        let at_occurrence = |event, index, attacker, subject| matches_attack_subject_in_state(
            &split_state, &catalog, event, index, attacker, src, A, subject,
        ).unwrap();
        assert!(at_occurrence(spread_event, 0, src, &qualified_recipient));
        assert!(at_occurrence(spread_event, 1, legend, &qualified_recipient));
        assert!(!at_occurrence(spread_event, 2, obj(111, 1), &qualified_recipient));
        assert!(at_occurrence(spread_event, 0, src, &counted_declaration));
        assert!(!at_occurrence(spread_event, 1, legend, &counted_declaration));
        assert!(!at_occurrence(decl1, 0, src, &counted_declaration));

        let grouped = AttackSubject::PlayerAttacked {
            attacker: PlayerAttackedAttacker::Opponent,
            defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
            min_attackers: 2,
            per_player: false,
        };
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, B, &grouped).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, B, &grouped).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &grouped).unwrap());
        let aim = |kind| AttackRecipient::Object(combat::AttackedObject {
            permanent: combat::AttackedPermanent { object: legend, kind },
            defending_player: B,
        });
        assert!(defends_player_or_walker(aim(combat::AttackedPermanentKind::Planeswalker), B));
        assert!(!defends_player_or_walker(aim(combat::AttackedPermanentKind::Battle), B));
        assert!(!defends_player_or_walker(aim(combat::AttackedPermanentKind::Planeswalker), A));

        // Karlach: fires once (member 0), deduplicated on member 1 during combat 1
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        // PlayerAttacks (CR 508.3c/d): fires once per declaration regardless of recipient count/kind.
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Controller, min_attackers: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Controller, min_attackers: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Opponent, min_attackers: 1 }).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Any, min_attackers: 2 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::PlayerAttacks { attacker: PlayerAttackedAttacker::Any, min_attackers: 3 }).unwrap());
        // Aurelia/Godo: fires on first declared attack this turn
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SourceFirstDeclaredAttackThisTurn).unwrap());
        // Merry: legendary co-attacker present
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SelfWithLegendaryCoAttacker).unwrap());
        // Pugnacious Hammerskull: no other Dinosaur controlled
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SelfWithoutOtherControlledSubtype { subtype: "dinosaur".to_string() }).unwrap());
        // Curse of Predation / Forsaken: fires per creature attacking enchanted player B (no player dedup)
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, curse, A, &AttackSubject::AttackingAttachedPlayer).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 1, legend, curse, A, &AttackSubject::AttackingAttachedPlayer).unwrap());
        // Genji Glove / Hexplate Wallbreaker: first combat attached attacker
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, aura, A, &AttackSubject::AttachedFirstCombat).unwrap());
        // Glimmer Lens: attached attacker + co-attacker (2 total)
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, aura, A, &AttackSubject::AttachedWithMinAttackers { minimum: 2 }).unwrap());
        // Ironsoul Enforcer: 2 attackers -> NOT alone
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SourceOrControlledCommanderAlone).unwrap());

        // Second combat phase same turn: Karlach, Genji Glove, & Aurelia must NOT fire!
        emit(&mut state, EventKind::Scheduler(SchedulerEvent::StepBegan { active: A, step: Step::BeginningCombat })).unwrap();
        let decl2 = emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: src_facts.clone(),
                        recipient: AttackRecipient::Player(B),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, aura, A, &AttackSubject::AttachedFirstCombat).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, aura, A, &AttackSubject::AttachedWithMinAttackers { minimum: 2 }).unwrap());
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, src, A, &AttackSubject::SourceFirstDeclaredAttackThisTurn).unwrap());
        // Replay-stability: decl1 STILL evaluates true for combat 1 even after combat 2 started!
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::ControlledFirstCombat { minimum: 1 }).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, aura, A, &AttackSubject::AttachedFirstCombat).unwrap());
        assert!(matches_attack_subject_in_state(&state, &catalog, decl1, 0, src, src, A, &AttackSubject::SourceFirstDeclaredAttackThisTurn).unwrap());
        // Ironsoul Enforcer: attacking alone matches.
        assert!(matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, src, A, &AttackSubject::SourceOrControlledCommanderAlone).unwrap());
        // Curse attached to A does NOT match attack on B.
        state.object_mut(curse).unwrap().attached_to = Some(AttachmentTarget::Player(A));
        assert!(!matches_attack_subject_in_state(&state, &catalog, decl2, 0, src, curse, A, &AttackSubject::AttackingAttachedPlayer).unwrap());

        // Add a Dinosaur controlled by A: Pugnacious Hammerskull now fails to match.
        let mut dino_state = w8_state(&catalog, vec![(SRC, A, Zone::Battlefield), (DINO, A, Zone::Battlefield)]);
        let d_src = dino_state.battlefield().find(|c| c.definition == SRC).unwrap().reference();
        let d_src_facts = current_characteristics(&dino_state, &catalog, d_src).unwrap().unwrap();
        let d_decl = emit(
            &mut dino_state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: A,
                attackers: Vec::new(),
                declaration: Some(AttackDeclaration {
                    active: A,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: d_src_facts,
                        recipient: AttackRecipient::Player(B),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .unwrap();
        assert!(!matches_attack_subject_in_state(&dino_state, &catalog, d_decl, 0, d_src, d_src, A, &AttackSubject::SelfWithoutOtherControlledSubtype { subtype: "dinosaur".to_string() }).unwrap());
    }

    #[test]
    fn self_exerted_links_only_matching_program_and_fails_closed() {
        let controller = SeatId(0);
        let card_id = "04dc245b-011f-4207-ab5c-1528037200f5";
        let key_a = format!("{card_id}:trigger:front:n2");
        let key_b = format!("{card_id}:trigger:front:n3");
        let mut creature = w8_base_card(
            card_id,
            "Nef-Crop Entangler",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(1),
        );
        creature.abilities.push(AbilityDefinition {
            id: key_a.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfExerted {
                    linked_program: key_a.clone(),
                })),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        creature.abilities.push(AbilityDefinition {
            id: key_b.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::SelfExerted {
                    linked_program: key_b.clone(),
                })),
            },
            targets: vec![],
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature]).unwrap();
        let mut state = w8_state(&catalog, vec![(card_id, controller, Zone::Battlefield)]);
        let self_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let exert_event = publish_exerted(&mut state, &catalog, self_ref, &key_a)
            .unwrap()
            .expect("exert emits EventKind::PermanentExerted");
        let discovered: Vec<Trigger> = super::super::journal(&state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence }
                    if event.cause == Some(exert_event) =>
                {
                    Some(occurrence.clone())
                }
                _ => None,
            })
            .collect();
        assert_eq!(discovered.len(), 1);
        assert_eq!(discovered[0].ability, key_a);
        let sub_a = sub(Timing::SelfExerted {
            linked_program: key_a,
        });
        let sub_b = sub(Timing::SelfExerted {
            linked_program: key_b,
        });
        assert!(
            bound_self_exerted_subscription(&state, &catalog, &discovered[0], &sub_a, self_ref)
                .unwrap()
        );
        assert!(
            !bound_self_exerted_subscription(&state, &catalog, &discovered[0], &sub_b, self_ref)
                .unwrap()
        );
        assert!(
            !bound_self_exerted_subscription(
                &state,
                &catalog,
                &discovered[0],
                &sub_a,
                obj(999, 1),
            )
            .unwrap()
        );
    }

    #[test]
    fn granted_spell_trigger_fires_validates_and_expires_on_eot_and_departure() {
        use crate::game::artifacts::continuous::GrantedAbility;
        use crate::game::layers::{Modifier, add_until_end_of_turn, expire_end_of_turn, prune_stale_modifiers};

        let controller = SeatId(0);
        let creature_id = "00000000-0000-0000-0000-000000000201";
        let spell_id = "00000000-0000-0000-0000-000000000202";
        let granted_id = "trigger:front:n1:granted";

        let creature = w8_base_card(
            creature_id,
            "Grant Target Bear",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(2),
        );
        let embedded_trigger = AbilityDefinition {
            id: granted_id.into(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::DamageDealtToSelf { combat: None })),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let mut spell = w8_base_card(
            spell_id,
            "Strength of Will Fixture",
            vec![CardType::Instant],
            vec![],
            vec![],
            false,
            None,
        );
        spell.abilities = vec![AbilityDefinition {
            id: format!("{spell_id}:spell:front"),
            kind: AbilityKind::Spell,
            targets: vec![crate::game::artifacts::TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            instructions: vec![Operation::ModifyTarget {
                target: 0,
                condition: None,
                modifier: Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![crate::game::artifacts::Keyword::Indestructible],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: vec![GrantedAbility::Triggered {
                        ability_id: granted_id.into(),
                        event: "damage.received".into(),
                        label: "Whenever this creature is dealt damage, draw a card.".into(),
                        body: Some(Box::new(embedded_trigger.clone())),
                    }],
                },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        assert!(
            spell
                .abilities
                .iter()
                .all(|ab| !matches!(ab.kind, AbilityKind::Triggered { .. }))
        );

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature, spell]).unwrap();
        let mut state = w8_state(&catalog, vec![(creature_id, controller, Zone::Battlefield)]);
        let target_ref = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();

        let modifier = Modifier {
            power: 0,
            toughness: 0,
            keywords: vec![crate::game::artifacts::Keyword::Indestructible],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
            granted_abilities: vec![GrantedAbility::Triggered {
                ability_id: granted_id.into(),
                event: "damage.received".into(),
                label: "Whenever this creature is dealt damage, draw a card.".into(),
                body: Some(Box::new(embedded_trigger)),
            }],
        };
        add_until_end_of_turn(&mut state, &catalog, target_ref, modifier.clone()).unwrap();

        let dmg_event = emit(
            &mut state,
            EventKind::Damage {
                source: DamageSource {
                    object: None,
                    controller: SeatId(1),
                    keywords: super::super::DamageKeywords::default(),
                    colors: super::super::SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Object(target_ref),
                attempted: 2,
                dealt: 2,
                combat: false,
                assigned_target: None,
                combat_source: None,
                affected: Some(controller),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        discover_dealt(&mut state, &catalog, dmg_event, DamageTarget::Object(target_ref), false)
            .unwrap();

        let waiting = super::super::triggers::waiting_triggers_for_source(&state, target_ref);
        assert_eq!(waiting.len(), 1);
        let trig = &waiting[0];
        assert!(trig.granted);
        assert_eq!(trig.source, Some(target_ref));
        assert_eq!(trig.controller, controller);
        assert_eq!(trig.ability, granted_id);
        assert_eq!(trig.reflexive_body, vec![Operation::Draw { amount: 1 }]);
        state.events.triggers.validate_catalog(&super::super::host_core::RuntimeEventsCoreHost, &catalog).unwrap();
        validate_trigger_receipt(&state, &catalog, trig).unwrap();

        // CR 514.2 cleanup expiration removes the granted trigger.
        expire_end_of_turn(&mut state);
        let dmg_after_eot = emit(
            &mut state,
            EventKind::Damage {
                source: DamageSource {
                    object: None,
                    controller: SeatId(1),
                    keywords: super::super::DamageKeywords::default(),
                    colors: super::super::SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Object(target_ref),
                attempted: 1,
                dealt: 1,
                combat: false,
                assigned_target: None,
                combat_source: None,
                affected: Some(controller),
                equipment: Vec::new(),
            },
        )
        .unwrap();
        discover_dealt(
            &mut state,
            &catalog,
            dmg_after_eot,
            DamageTarget::Object(target_ref),
            false,
        )
        .unwrap();
        assert_eq!(
            super::super::triggers::waiting_triggers_for_source(&state, target_ref).len(),
            1
        );

        // CR 611.2 / 400.7 zone departure prunes the timed modifier immediately.
        add_until_end_of_turn(&mut state, &catalog, target_ref, modifier).unwrap();
        assert_eq!(state.continuous_effects.len(), 1);
        state
            .move_object(target_ref, Zone::Graveyard, Some(controller))
            .unwrap();
        assert_eq!(prune_stale_modifiers(&mut state), 1);
        assert!(state.continuous_effects.is_empty());
    }

    #[test]
    fn graveyard_ferocious_combat_trigger_rechecks_power_under_the_same_controller() {
        use crate::game::artifacts::{ManaCost, RecipientRef, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::object_predicate::{ControllerRelation, PowerBound};
        use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
        use crate::game::events::{InterveningCondition, SourceRoster, StepPlayer};

        let source_id = "00000000-0000-4000-8000-000000000915";
        let power_id = "00000000-0000-4000-8000-000000000916";
        let you = SeatId(0);
        let other = SeatId(1);
        let mut card = w8_base_card(
            source_id, "Combat return", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        let power = w8_base_card(
            power_id, "Large creature", vec![CardType::Creature], vec![], vec![], false, Some(4),
        );
        let mut subscription = sub(Timing::Step {
            step: Step::BeginningCombat, player: StepPlayer::Owner,
            only_first_postcombat_main: false,
        });
        let guard = InterveningCondition::BattlefieldCountAtLeast {
            minimum: 1,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController,
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
        };
        subscription.source = SourceRoster::Graveyard;
        subscription.intervening = Some(guard.clone());
        assert!(subscription.is_graveyard_power_combat_step());
        let mut wrong = subscription.clone();
        if let Some(InterveningCondition::BattlefieldCountAtLeast { quantity, .. }) = &mut wrong.intervening {
            quantity.predicate.controller = ControllerRelation::Any;
        }
        assert!(wrong.validate().is_err());
        card.abilities.push(fixture_ability(
            format!("{source_id}:return"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost { generic: 0, colored: [0, 0, 0, 1, 0, 0] },
                then_body: vec![Operation::ReanimateSourceUntapped],
                else_body: vec![],
            }],
        ));
        let catalog = fixture_catalog_v6(vec![card, power]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (source_id, you, Zone::Graveyard), (power_id, you, Zone::Battlefield),
            (power_id, other, Zone::Battlefield),
        ]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = you;
        state.scheduler.turn.step = Step::BeginningCombat;
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(you, Zone::Graveyard)[0]).unwrap().reference();
        let large = state.card(state.objects_in(you, Zone::Battlefield)[0]).unwrap().reference();
        let event = publish_step(&mut state, &catalog, 1, you, Step::BeginningCombat).unwrap();
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, event);
        validate_trigger_receipt(&state, &catalog, &waiting[0]).unwrap();
        let context = MatchContext { controller: you, source: Some(source) };
        assert!(guard.holds(&state, &catalog, context).unwrap());
        state.move_object(large, Zone::Graveyard, Some(you)).unwrap();
        assert!(!guard.holds(&state, &catalog, context).unwrap());
    }

    #[test]
    fn upkeep_distinct_creature_names_guard_rechecks_live_battlefield() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6, Operation};
        use crate::game::artifacts::quantity::{
            ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
        };
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::artifacts::RecipientRef;
        use crate::game::events::{InterveningCondition, StepPlayer};
        let player = SeatId(0);
        let opponent = SeatId(1);
        let source_id = "66000000-0000-4000-8000-000000000111";
        let names = [
            ("66000000-0000-4000-8000-000000000112", "First Demon"),
            ("66000000-0000-4000-8000-000000000113", "Second Demon"),
            ("66000000-0000-4000-8000-000000000114", "Third Demon"),
            ("66000000-0000-4000-8000-000000000115", "Fourth Demon"),
        ];
        let mut source = w8_base_card(source_id, "Name Threshold", vec![CardType::Enchantment],
            vec![], vec![], false, None);
        let guard = InterveningCondition::Public {
            condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        subtypes_all: vec!["demon".into()],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctPublicNames,
                },
                minimum: 4,
            },
        };
        let mut subscription = sub(Timing::Step {
            step: Step::Upkeep,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        });
        subscription.intervening = Some(guard.clone());
        source.abilities.push(fixture_ability(format!("{source_id}:threshold"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::WinGame { recipient: RecipientRef::Controller }]));
        let mut definitions = vec![source];
        definitions.extend(names.map(|(id, name)| w8_base_card(id, name, vec![CardType::Creature],
            vec!["demon"], vec![], false, Some(2))));
        let catalog = fixture_catalog_v6(definitions).unwrap();
        let mut state = w8_state(&catalog, vec![
            (source_id, player, Zone::Battlefield), (names[0].0, player, Zone::Battlefield),
            (names[0].0, player, Zone::Battlefield), (names[1].0, player, Zone::Battlefield),
            (names[2].0, player, Zone::Battlefield), (names[3].0, opponent, Zone::Battlefield),
            (names[3].0, player, Zone::Hand),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(player, Zone::Battlefield)[0]).unwrap().reference();
        let context = MatchContext { controller: player, source: Some(source) };
        assert!(!guard.holds(&state, &catalog, context).unwrap());
        let fourth = state.card(state.objects_in(player, Zone::Hand)[0]).unwrap().reference();
        let fourth = state.move_object(fourth, Zone::Battlefield, Some(player)).unwrap();
        begin_receipted_test_turn(&mut state, player);
        let event = enter_receipted_test_step(&mut state, &catalog, Step::Upkeep);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, event);
        validate_trigger_receipt(&state, &catalog, &waiting[0]).unwrap();
        state.move_object(fourth, Zone::Graveyard, Some(player)).unwrap();
        assert!(!guard.holds(&state, &catalog, context).unwrap());
    }

    #[test]
    fn committed_life_gain_uses_player_turn_history_across_source_entry_and_restore() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::events::{LifeGainScope, SourceRoster, apply_life_gain, validate_waiting_trigger_receipts};
        let id = "00000000-0000-4000-8000-000000000913";
        let you = SeatId(0);
        let opponent = SeatId(1);
        let mut card = w8_base_card(
            id, "Life gain observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        for (name, scope, source) in [
            ("first-own-turn", LifeGainScope::FirstOnControllerTurn, SourceRoster::Battlefield),
            ("first", LifeGainScope::FirstForController, SourceRoster::Graveyard),
            ("first-on-battlefield", LifeGainScope::FirstForController, SourceRoster::Battlefield),
            ("opponent", LifeGainScope::Opponent, SourceRoster::Graveyard),
        ] {
            let mut subscription = sub(Timing::LifeGain { scope });
            subscription.source = source;
            card.abilities.push(fixture_ability(
                format!("{id}:{name}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
                vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, you, Zone::Hand), (id, you, Zone::Graveyard), (id, you, Zone::Battlefield),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let grave = state.card(state.objects_in(you, Zone::Graveyard)[0]).unwrap().reference();
        let hand = state.card(state.objects_in(you, Zone::Hand)[0]).unwrap().reference();
        let present = state.card(state.objects_in(you, Zone::Battlefield)[0]).unwrap().reference();
        apply_life_gain(&mut state, &catalog, opponent, 1, None).unwrap();
        apply_life_gain(&mut state, &catalog, you, 2, None).unwrap();
        let move_to_battlefield = crate::game::events::ZoneProposal::for_object(
            &state, hand, Zone::Battlefield, Some(you),
        ).unwrap();
        let late = crate::game::events::move_zone(&mut state, &catalog, move_to_battlefield).unwrap().object;
        apply_life_gain(&mut state, &catalog, you, 3, None).unwrap();

        let early = super::super::triggers::waiting_triggers_for_source(&state, present);
        assert_eq!(early.len(), 2);
        assert!(early.iter().any(|trigger| trigger.ability.ends_with(":first-on-battlefield")));
        assert!(super::super::triggers::waiting_triggers_for_source(&state, late).is_empty());
        let grave_receipts = super::super::triggers::waiting_triggers_for_source(&state, grave);
        assert_eq!(grave_receipts.len(), 2);
        assert!(grave_receipts.iter().any(|trigger| trigger.ability.ends_with(":first")));
        assert!(grave_receipts.iter().any(|trigger| trigger.ability.ends_with(":opponent")));
        assert_eq!(state.events.triggers.waiting().count(), 4);

        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let first = grave_receipts.iter().find(|trigger| trigger.ability.ends_with(":first")).unwrap();
        assert!(matches_life_gain(&restored, first.cause, you, LifeGainScope::FirstOnControllerTurn));
        let last_gain = super::super::journal(&restored).iter().rev().find(|row|
            matches!(row.kind, EventKind::LifeGained { seat, amount: 3, .. } if seat == you)
        ).unwrap().id;
        assert!(!matches_life_gain(&restored, last_gain, you, LifeGainScope::FirstForController));
    }

    #[test]
    fn graveyard_surveil_observation_distinguishes_actor_and_original_source_zone() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{
            CommittedLibraryAction, LibraryActionKind, LibraryTiming, SourceRoster,
            publish_library_result, validate_waiting_trigger_receipts,
        };
        let id = "00000000-0000-4000-8000-000000000914";
        let you = SeatId(0);
        let other = SeatId(1);
        let mut card = w8_base_card(
            id, "Surveil observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        let mut subscription = sub(Timing::Library {
            action: LibraryTiming::SurveilPlayer, player: PlayerRelation::Controller,
        });
        subscription.source = SourceRoster::Graveyard;
        card.abilities.push(fixture_ability(
            format!("{id}:surveil"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, you, Zone::Battlefield), (id, you, Zone::Graveyard)]);
        super::super::enable_event_time(&mut state).unwrap();
        let grave = state.card(state.objects_in(you, Zone::Graveyard)[0]).unwrap().reference();
        let publish = |state: &mut State, actor, kind| {
            publish_library_result(state, &catalog, CommittedLibraryAction {
                actor, library_owner: actor, kind, cause: None,
            }).unwrap()
        };
        let surveil = LibraryActionKind::Surveil { requested: 1, looked: 0, graveyard: 0 };
        publish(&mut state, other, surveil);
        publish(&mut state, you, LibraryActionKind::Scry { requested: 1, looked: 0, bottom: 0 });
        assert!(!has_waiting_triggers(&state));
        let event = publish(&mut state, you, surveil);
        assert_eq!(state.events.triggers.waiting().count(), 1);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, grave);
        assert_eq!(waiting[0].cause, event);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
    }

    #[test]
    fn dungeon_completion_orders_owner_observers_at_real_bottom_room_retirement() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::effects::dungeon::{VentureProgress, rooms, tests::pick};
        use crate::game::events::SourceRoster;
        let id = "00000000-0000-4000-8000-000000000923";
        let owner = SeatId(0);
        let other = SeatId(1);
        let mut watcher = w8_base_card(
            id, "Dungeon completion observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        for (name, source) in [("field", SourceRoster::Battlefield), ("grave", SourceRoster::Graveyard)] {
            let mut subscription = sub(Timing::DungeonCompleted);
            subscription.source = source;
            watcher.abilities.push(fixture_ability(
                format!("{id}:{name}"), AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(subscription),
                }, vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let mut catalog = fixture_catalog_v6(vec![watcher]).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        let mut state = w8_state(&catalog, vec![
            (id, owner, Zone::Battlefield), (id, owner, Zone::Graveyard), (id, other, Zone::Battlefield),
        ]);
        super::super::enable_event_time(&mut state).unwrap();
        let choose = |state: &mut State, room| {
            let VentureProgress::Pending(request) = rooms::begin(&catalog, state, owner).unwrap()
                else { panic!("expected a normal dungeon choice") };
            rooms::resume(&catalog, state, request, &pick(room), owner).unwrap();
        };
        for room in ["lost_mine:0", "lost_mine:1", "lost_mine:3"] {
            choose(&mut state, room);
        }
        assert!(matches!(rooms::begin(&catalog, &mut state, owner).unwrap(), VentureProgress::Complete(_)));
        assert!(!state.events.triggers.waiting().any(|row| row.card == id));
        choose(&mut state, "tomb:0");
        let waiting: Vec<_> = state.events.triggers.waiting().filter(|row| row.card == id).collect();
        assert_eq!(waiting.len(), 2);
        assert_eq!(waiting[0].cause, waiting[1].cause);
        for row in waiting {
            assert_eq!(row.controller, owner);
            validate_trigger_receipt(&state, &catalog, row).unwrap();
        }
        let snapshot = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&snapshot)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(restored.events.triggers.waiting().filter(|row| row.card == id).count(), 2);
    }

    #[test]
    fn library_observers_use_exact_seats_actions_and_saved_receipts() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{
            CommittedLibraryAction, LibraryActionKind, LibraryTiming, publish_library_result,
            validate_waiting_trigger_receipts,
        };

        let id = "00000000-0000-4000-8000-000000000903";
        let mut card = w8_base_card(
            id, "Library observer", vec![CardType::Enchantment], vec![], vec![], false, None,
        );
        let you = SeatId(0);
        let opponent = SeatId(1);
        for (name, action, player, limit) in [
            ("own-search", LibraryTiming::OwnLibrarySearcher, PlayerRelation::Opponent, None),
            ("your-scry", LibraryTiming::ScryPlayer, PlayerRelation::Controller,
                Some(UsageLimit::OncePerTurnLiveIncarnation)),
        ] {
            let mut subscription = sub(Timing::Library { action, player });
            subscription.limit = limit;
            card.abilities.push(fixture_ability(
                format!("{id}:{name}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
                vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, you, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let publish = |state: &mut State, actor, library_owner, kind| {
            publish_library_result(state, &catalog, CommittedLibraryAction {
                actor, library_owner, kind, cause: None,
            }).unwrap()
        };

        let search = LibraryActionKind::Search { searched: true, moved: 0, shuffled: true };
        let skipped = LibraryActionKind::Search { searched: false, moved: 0, shuffled: true };
        publish(&mut state, you, you, search);
        publish(&mut state, opponent, opponent, skipped);
        let wrong_owner = publish(&mut state, opponent, you, search);
        let scry = LibraryActionKind::Scry { requested: 1, looked: 0, bottom: 0 };
        publish(&mut state, opponent, opponent, scry);
        assert!(!has_waiting_triggers(&state));

        let search_cause = publish(&mut state, opponent, opponent, search);
        let scry_cause = publish(&mut state, you, you, scry);
        publish(&mut state, you, you, scry);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 2);
        assert_eq!(waiting[0].cause, search_cause);
        assert_eq!(waiting[1].cause, scry_cause);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();

        let mut forged = waiting[0].clone();
        forged.cause = wrong_owner;
        forged.context = TriggerContext::Library { event: wrong_owner };
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn command_source_upkeep_observes_only_its_controller_and_exact_incarnation() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{
            InterveningCondition, SourceRoster, StepPlayer, validate_waiting_trigger_receipts,
        };
        let id = "00000000-0000-4000-8000-000000000903";
        let mut card = w8_base_card(
            id, "Command upkeep observer", vec![CardType::Creature], vec![], vec![], true, Some(2),
        );
        let owner = SeatId(1);
        let timing = Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        };
        let mut subscription = sub(timing);
        subscription.source = SourceRoster::Command;
        let guard = InterveningCondition::SourceInZone { zone: Zone::Command };
        subscription.intervening = Some(guard.clone());
        card.abilities.push(fixture_ability(
            format!("{id}:upkeep"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::Draw { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, owner, Zone::Command)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.card(state.objects_in(owner, Zone::Command)[0]).unwrap().reference();
        let begin_upkeep = |state: &mut State, active, number| {
            state.scheduler.turn.number = number;
            state.scheduler.turn.active = active;
            state.begin_player_turn(active).unwrap();
            emit(state, EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number })).unwrap();
            state.scheduler.turn.step = Step::Upkeep;
            state.scheduler.step_occurrence += 1;
            let occurrence = state.scheduler.step_occurrence;
            state.begin_player_upkeep(active, number, occurrence).unwrap();
            publish_step(state, &catalog, number, active, Step::Upkeep).unwrap()
        };
        begin_upkeep(&mut state, SeatId(0), 1);
        assert!(!has_waiting_triggers(&state));

        let cause = begin_upkeep(&mut state, owner, 2);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, cause);
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let context = MatchContext { controller: owner, source: Some(source) };
        assert!(guard.holds(&restored, &catalog, context).unwrap());
        let mut moved = restored;
        moved.move_object(source, Zone::Hand, Some(owner)).unwrap();
        assert!(!guard.holds(&moved, &catalog, context).unwrap());
    }

    #[test]
    fn exile_counter_trigger_uses_owned_incarnation_and_each_time_counter() {
        use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
        let id = "00000000-0000-4000-8000-000000000903";
        let owner = SeatId(0);
        let mut card = w8_base_card(id, "Exile removal observer", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let mut subscription = sub(Timing::CounterRemoved {
            owner_only: false,
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Exile], ..Default::default() },
            counter: Some("time".into()), last_only: false, exile_source: true,
        });
        subscription.source = super::super::SourceRoster::Exile;
        card.abilities.push(fixture_ability(format!("{id}:removal"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![], vec![Operation::Draw { amount: 1 }]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, owner, Zone::Exile)]);
        let subject = state.card(state.objects_in(owner, Zone::Exile)[0]).unwrap().reference();
        let event = emit(&mut state, EventKind::CounterRemoved {
            subject, counter: "time".into(), amount: 2, payment: None, actor: None,
        }).unwrap();
        assert!(discover_counter_removed(&mut state, &catalog, event, subject, "time", 1, 2, 1).is_err());
        assert!(discover_counter_removed(&mut state, &catalog, event, subject, "charge", 2, 2, 0).is_err());
        discover_counter_removed(&mut state, &catalog, event, subject, "time", 2, 2, 0).unwrap();
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, subject);
        assert_eq!(waiting.len(), 2);
        for trigger in waiting {
            assert_eq!((trigger.controller, trigger.cause), (owner, event));
            validate_trigger_receipt(&state, &catalog, &trigger).unwrap();
        }
    }

    #[test]
    fn last_defense_discovery_requires_exact_committed_transition_and_survives_restore() {
        use crate::game::artifacts::{CounterKind, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{
            CounterDirection, ResolvedCounterLeg, ZoneProposal, commit_counters_with_catalog,
            move_zone, prepare_resolved_counters,
        };
        let id = "00000000-0000-4000-8000-000000000903";
        let controller = SeatId(0);
        let protector = SeatId(1);
        let mut battle = w8_base_card(
            id, "Defense observer", vec![CardType::Battle], vec!["Siege"], vec![], false, None,
        );
        let subscription = sub(Timing::CounterRemoved {
            owner_only: false,
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some("defense".into()),
            last_only: true,
            exile_source: false,
        });
        battle.abilities.push(fixture_ability(
            format!("{id}:removal"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        ));
        let catalog = fixture_catalog_v6(vec![battle]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, controller, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        state.set_battle_protector(&catalog, source, protector).unwrap();
        let change = |state: &mut State, direction, amount| {
            let prepared = prepare_resolved_counters(state, vec![ResolvedCounterLeg {
                object: source,
                counter: CounterKind::Defense,
                direction,
                amount,
                cause: None,
            }]).unwrap();
            commit_counters_with_catalog(state, &catalog, prepared).unwrap()[0].event
        };
        change(&mut state, CounterDirection::Place, 2);
        let partial = change(&mut state, CounterDirection::Remove, 1);
        assert!(!has_waiting_triggers(&state));
        assert!(discover_counter_removed(
            &mut state, &catalog, partial, source, "defense", 1, 1, 0,
        ).is_err());
        assert!(!has_waiting_triggers(&state));

        let last = change(&mut state, CounterDirection::Remove, 1);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        let [trigger] = waiting.as_slice() else { panic!("one last-defense trigger"); };
        assert_eq!((trigger.controller, trigger.cause), (controller, last));
        assert!(matches!(
            crate::game::sba::prepare(&catalog, &state, &[controller, protector]).unwrap(),
            crate::game::sba::SbaProgress::Stable,
        ));
        change(&mut state, CounterDirection::Place, 1);
        let proposal = ZoneProposal::for_object(&state, source, Zone::Exile, None).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert_eq!(counter_removed_range(&state, partial, source, "defense", 1), Some((2, 1)));
        assert_eq!(counter_removed_range(&state, last, source, "defense", 1), Some((1, 0)));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let mut forged = trigger.clone();
        forged.cause = partial;
        forged.context = TriggerContext::CounterRemoved { event: partial, subject: source };
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
    }

    #[test]
    fn source_counter_threshold_requires_crossing_and_preserves_departed_receipt() {
        use crate::game::artifacts::{CounterKind, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{CounterDirection, ResolvedCounterLeg, ZoneProposal,
            commit_counters_with_catalog, move_zone, prepare_resolved_counters_with_actor};
        let id = "00000000-0000-4000-8000-000000000903";
        let owner = SeatId(0);
        let mut card = w8_base_card(id, "Source threshold", vec![CardType::Creature],
            vec![], vec![], false, Some(2));
        let timing = Timing::CounterPlaced {
            subject: super::super::SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some("+1/+1".into()), per_counter: false, threshold: Some(10),
            actor_controller: false,
        };
        card.abilities.push(fixture_ability(format!("{id}:threshold"),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub(timing)) },
            vec![], vec![Operation::Draw { amount: 5 }, Operation::GainLife { amount: 5 }]));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, owner, Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let place = |state: &mut State, amount| {
            let prepared = prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
                object: source, counter: CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place, amount, cause: None,
            }], Some(SeatId(1))).unwrap();
            commit_counters_with_catalog(state, &catalog, prepared).unwrap()[0].event
        };
        place(&mut state, 9);
        assert!(!has_waiting_triggers(&state));
        let crossed = place(&mut state, 2);
        place(&mut state, 3);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].cause, crossed);
        let proposal = ZoneProposal::for_object(&state, source, Zone::Exile, None).unwrap();
        move_zone(&mut state, &catalog, proposal).unwrap();
        assert_eq!(counter_count_at_occurrence(&state, crossed, source, "+1/+1"), Some(11));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
    }

    #[test]
    fn counter_discoveries_expand_per_member_but_keep_batch_and_turn_limits() {
        use crate::game::events::{
            CounterDirection, ResolvedCounterLeg, commit_counters_with_catalog,
            prepare_resolved_counters_with_actor, validate_waiting_trigger_receipts,
        };
        let id = "00000000-0000-4000-8000-000000000903";
        let mut card = w8_base_card(
            id, "Placement observer", vec![CardType::Creature], vec![], vec![], false, Some(2),
        );
        for (name, per_counter, limited) in [
            ("single", true, false), ("batch", false, false), ("limited", true, true),
        ] {
            let mut subscription = sub(Timing::CounterPlaced {
                subject: super::super::SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                counter: Some("+1/+1".into()), per_counter, threshold: None, actor_controller: true,
            });
            subscription.limit = limited.then_some(UsageLimit::OncePerTurnLiveIncarnation);
            card.abilities.push(crate::game::artifacts::fixture_ability(
                format!("{id}:{name}"),
                AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) },
                vec![], vec![Operation::Draw { amount: 1 }],
            ));
        }
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![card]).unwrap();
        let mut state = w8_state(&catalog, vec![(id, SeatId(0), Zone::Battlefield)]);
        super::super::enable_event_time(&mut state).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let place = |state: &mut State, actor, amount| {
            let prepared = prepare_resolved_counters_with_actor(state, vec![ResolvedCounterLeg {
                object: source, counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place, amount, cause: None,
            }], actor).unwrap();
            commit_counters_with_catalog(state, &catalog, prepared).unwrap()[0].event
        };
        place(&mut state, Some(SeatId(1)), 2);
        place(&mut state, None, 2);
        assert!(!has_waiting_triggers(&state));
        let cause = place(&mut state, Some(SeatId(0)), 3);
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, source);
        assert_eq!(waiting.len(), 5);
        assert!(waiting.iter().all(|trigger| trigger.cause == cause));
        assert_eq!(waiting.iter().filter(|t| t.ability.ends_with(":single")).count(), 3);
        assert!(waiting.windows(2).all(|pair| pair[0].id != pair[1].id
            && pair[0].discovery != pair[1].discovery));
        let saved = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut restored = serde_json::from_slice::<crate::game::state::Snapshot>(&saved)
            .unwrap().restore(&catalog).unwrap();
        validate_waiting_trigger_receipts(&restored, &catalog).unwrap();
        let mut forged = waiting[0].clone();
        forged.cause = EventId(cause.0 + 1);
        assert!(validate_trigger_receipt(&restored, &catalog, &forged).is_err());
        place(&mut restored, Some(SeatId(0)), 2);
        let pending = super::super::triggers::waiting_triggers_for_source(&restored, source);
        assert_eq!(pending.len(), 8);
        assert_eq!(pending.iter().filter(|t| t.ability.ends_with(":limited")).count(), 1);
        assert_eq!(pending.iter().filter(|t| t.ability.ends_with(":batch")).count(), 2);
    }

    #[test]
    fn w9_counter_put_actor_controller_triggers_and_rejects_unknown_or_opponent() {
        use crate::game::events::{
            CounterDirection, ResolvedCounterLeg, commit_counters_with_catalog,
            prepare_resolved_counters, prepare_resolved_counters_with_actor,
        };

        let controller = SeatId(0);
        let opponent = SeatId(1);
        let watcher_id = "00000000-0000-4000-8000-000000000901";
        let creature_id = "00000000-0000-4000-8000-000000000902";

        let mut watcher = w8_base_card(
            watcher_id,
            "Stocking Watcher Fixture",
            vec![CardType::Enchantment],
            vec![],
            vec![],
            false,
            None,
        );
        let trigger_id = format!("{watcher_id}:trigger:front:n1");
        watcher.abilities.push(AbilityDefinition {
            id: trigger_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub(Timing::CounterPlaced {
                    subject: super::super::SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    counter: Some("+1/+1".into()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                })),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let creature = w8_base_card(
            creature_id,
            "Counter Host Bear",
            vec![CardType::Creature],
            vec![],
            vec![],
            false,
            Some(2),
        );

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![watcher, creature]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (watcher_id, controller, Zone::Battlefield),
                (creature_id, controller, Zone::Battlefield),
            ],
        );
        let watcher_ref = state
            .battlefield()
            .find(|c| c.definition == watcher_id)
            .unwrap()
            .reference();
        let host_ref = state
            .battlefield()
            .find(|c| c.definition == creature_id)
            .unwrap()
            .reference();

        let leg = || {
            vec![ResolvedCounterLeg {
                object: host_ref,
                counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                direction: CounterDirection::Place,
                amount: 1,
                cause: None,
            }]
        };

        if !super::super::has_event_time(&state) {
            super::super::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = opponent;
        state.scheduler.turn.step = Step::End;
        let history = |state: &State, actor| {
            super::super::turn_occurrences::put_counter_on_creature_this_turn(state, actor).unwrap()
        };
        // Unknown actor must fail closed.
        let prep_none = prepare_resolved_counters(&state, leg()).unwrap();
        commit_counters_with_catalog(&mut state, &catalog, prep_none).unwrap();
        assert!(super::super::triggers::waiting_triggers_for_source(&state, watcher_ref).is_empty());

        assert!(!history(&state, controller));
        // Opponent placing a counter on controller's creature must not trigger.
        let prep_opp = prepare_resolved_counters_with_actor(&state, leg(), Some(opponent)).unwrap();
        commit_counters_with_catalog(&mut state, &catalog, prep_opp).unwrap();
        assert!(super::super::triggers::waiting_triggers_for_source(&state, watcher_ref).is_empty());

        assert!(history(&state, opponent));
        assert!(!history(&state, controller));
        // Controller placing a counter triggers once and validates against catalog.
        let prep_self =
            prepare_resolved_counters_with_actor(&state, leg(), Some(controller)).unwrap();
        commit_counters_with_catalog(&mut state, &catalog, prep_self).unwrap();
        assert!(history(&state, controller));
        let waiting = super::super::triggers::waiting_triggers_for_source(&state, watcher_ref);
        assert_eq!(waiting.len(), 1);
        assert_eq!(waiting[0].ability, trigger_id);
        validate_trigger_receipt(&state, &catalog, &waiting[0]).unwrap();
    }

    #[test]
    fn source_saddled_attack_triggers_only_when_declared_saddled() {
        let a = SeatId(0);
        let b = SeatId(1);
        let mount_id = "28673657-f05f-4b0a-b80c-939773abdefb";
        let other_id = "00000000-0000-0000-0000-000000000099";
        let trig_id = format!("{mount_id}:trigger:front:n2");
        let saddled_sub = sub(Timing::Attack {
            subject: AttackSubject::SourceSaddled,
        });

        let mut mount_def = w8_base_card(
            mount_id,
            "Gloryheath Lynx",
            vec![CardType::Creature],
            vec!["cat", "mount"],
            vec![crate::game::artifacts::ManaColor::White],
            false,
            Some(2),
        );
        mount_def.abilities.push(AbilityDefinition {
            id: trig_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Subscription(saddled_sub.clone()),
            },
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let other_def = w8_base_card(
            other_id,
            "Plain Mount",
            vec![CardType::Creature],
            vec!["mount"],
            vec![],
            false,
            Some(2),
        );

        // Serde omission when false, round-trip when true.
        let sample_unsaddled = DeclaredAttack {
            attached_attack_sources: Vec::new(),
            facts: facts(1, a, Zone::Battlefield, vec![CardType::Creature]),
            recipient: AttackRecipient::Player(b),
            commander: None,
            token: None,
            equipment: Vec::new(),
            had_counter: false,
            saddled: false,
        };
        let unsaddled_json = serde_json::to_value(&sample_unsaddled).unwrap();
        assert!(unsaddled_json.get("saddled").is_none());
        assert_eq!(
            serde_json::from_value::<DeclaredAttack>(unsaddled_json).unwrap(),
            sample_unsaddled
        );
        let mut sample_saddled = sample_unsaddled.clone();
        sample_saddled.saddled = true;
        let saddled_json = serde_json::to_value(&sample_saddled).unwrap();
        assert_eq!(saddled_json.get("saddled"), Some(&serde_json::json!(true)));
        assert_eq!(
            serde_json::from_value::<DeclaredAttack>(saddled_json).unwrap(),
            sample_saddled
        );

        // Occurrence matching: strictly source && saddled.
        assert!(!Occurrence::Attack(&sample_unsaddled, 0, 1).matches_subscription(occ_host(), 
            &saddled_sub,
            obj(1, 1),
            a
        ));
        assert!(!Occurrence::Attack(&sample_saddled, 0, 1).matches_subscription(occ_host(), 
            &saddled_sub,
            obj(2, 1),
            a
        ));
        assert!(Occurrence::Attack(&sample_saddled, 0, 1).matches_subscription(occ_host(), 
            &saddled_sub,
            obj(1, 1),
            a
        ));

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![mount_def, other_def]).unwrap();
        let mut state = w8_state(
            &catalog,
            vec![
                (mount_id, a, Zone::Battlefield),
                (other_id, a, Zone::Battlefield),
            ],
        );
        let mount = state
            .battlefield()
            .find(|c| c.definition == mount_id)
            .unwrap()
            .reference();
        let other = state
            .battlefield()
            .find(|c| c.definition == other_id)
            .unwrap()
            .reference();
        let mount_facts = current_characteristics(&state, &catalog, mount).unwrap().unwrap();
        let other_facts = current_characteristics(&state, &catalog, other).unwrap().unwrap();

        // Forged saddled: true on an unsaddled permanent fails closed.
        let forged_err = publish_attack_declaration(
            &mut state,
            &catalog,
            AttackDeclaration {
                active: a,
                members: vec![DeclaredAttack {
                    attached_attack_sources: Vec::new(),
                    facts: mount_facts.clone(),
                    recipient: AttackRecipient::Player(b),
                    commander: None,
                    token: None,
                    equipment: Vec::new(),
                    had_counter: false,
                    saddled: true,
                }],
            },
            vec![AttackAssignment {
                attacker: mount,
                defender: b,
                permanent: None,
            }],
        )
        .unwrap_err();
        assert!(forged_err.to_string().contains("saddled"));

        // Attacking while unsaddled discovers zero triggers.
        publish_attack_declaration(
            &mut state,
            &catalog,
            AttackDeclaration {
                active: a,
                members: vec![DeclaredAttack {
                    attached_attack_sources: Vec::new(),
                    facts: mount_facts.clone(),
                    recipient: AttackRecipient::Player(b),
                    commander: None,
                    token: None,
                    equipment: Vec::new(),
                    had_counter: false,
                    saddled: false,
                }],
            },
            vec![AttackAssignment {
                attacker: mount,
                defender: b,
                permanent: None,
            }],
        )
        .unwrap();
        assert!(super::super::triggers::waiting_triggers_for_source(&state, mount).is_empty());

        // Commit BecomeSaddled on mount, then attack alongside unsaddled other.
        state
            .commit_permanent_status_change(
                mount,
                crate::game::layers::PermanentStatusChange::BecomeSaddled,
            )
            .unwrap();
        assert!(state.is_saddled(mount));
        assert!(!state.is_saddled(other));

        publish_attack_declaration(
            &mut state,
            &catalog,
            AttackDeclaration {
                active: a,
                members: vec![
                    DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: mount_facts,
                        recipient: AttackRecipient::Player(b),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: true,
                    },
                    DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: other_facts,
                        recipient: AttackRecipient::Player(b),
                        commander: None,
                        token: None,
                        equipment: Vec::new(),
                        had_counter: false,
                        saddled: false,
                    },
                ],
            },
            vec![
                AttackAssignment {
                    attacker: mount,
                    defender: b,
                    permanent: None,
                },
                AttackAssignment {
                    attacker: other,
                    defender: b,
                    permanent: None,
                },
            ],
        )
        .unwrap();

        let waiting = super::super::triggers::waiting_triggers_for_source(&state, mount);
        assert_eq!(waiting.len(), 1);
        assert!(super::super::triggers::waiting_triggers_for_source(&state, other).is_empty());
        let trig = waiting[0].clone();
        assert_eq!(trig.ability, trig_id);
        assert_eq!(trig.controller, a);
        state.events.triggers.validate_catalog(&super::super::host_core::RuntimeEventsCoreHost, &catalog).unwrap();
        validate_trigger_receipt(&state, &catalog, &trig).unwrap();
        assert!(bound_timing_subscription(&state, &catalog, &trig, &saddled_sub, mount).unwrap());
        assert!(!bound_timing_subscription(&state, &catalog, &trig, &saddled_sub, other).unwrap());

        // CR 702.171b: clearing saddled at cleanup or changing control after declaration
        // does not retroactively invalidate the sealed declaration fact.
        state.clear_saddled_at_cleanup();
        assert!(!state.is_saddled(mount));
        state.change_control(mount, b).unwrap();
        assert!(bound_timing_subscription(&state, &catalog, &trig, &saddled_sub, mount).unwrap());
    }
}
