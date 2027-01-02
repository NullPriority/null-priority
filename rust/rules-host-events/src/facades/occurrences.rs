//! Host-bound facade wrappers for `events::occurrences`.

use np_card_program::artifacts::trigger::LifeDirection;
use np_card_program::artifacts::{ManaColor, TriggerMultiplierRuleV2};
use np_card_program::event_spec::subscriptions::Subscription;
use np_rules_events_core::subscriptions::{DrawMode, Observer};
pub use np_rules_events_core::ward::PreparedWard;
use np_rules_events_departures::events::library_results::CommittedLibraryAction;
use np_rules_events_occurrences::host::{
    CharacteristicRead, EventOccurrencesHost, Observer as OccObserver, SourceCombatHit,
};
use np_rules_events_occurrences::occurrences::{PreparedTargetAnnouncement, ZoneBeforeWindow};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AttachedCombatObserver;
use np_rules_state_data::combat::enlist::EnlistReceipt;
use np_rules_state_data::combat::{
    AttackAssignment, AttackDeclaration, AttackRecipient, DeclaredBlockPair,
};
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::events::zone::{ZoneArrival, ZoneDeparture};
use np_rules_state_data::events::{DamageSource, DamageTarget, EventError, EventId, EventKind};
use np_rules_state_data::layers::{CharacteristicFacts, PhaseReturn};
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{FaceState, ManaPool, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
fn to_occ_draw_mode(mode: DrawMode) -> np_rules_events_occurrences::events::DrawMode {
    match mode {
        DrawMode::Opening => np_rules_events_occurrences::events::DrawMode::Opening,
        DrawMode::DuringPlay => np_rules_events_occurrences::events::DrawMode::DuringPlay,
    }
}

#[inline]
pub fn publish_ward_triggers(
    state: &mut State,
    cause: EventId,
    against: StackId,
    actor: SeatId,
    observed: Vec<PreparedWard>,
) -> Result<(), EventError> {
    np_rules_events_core::ward::publish_ward_triggers(
        state,
        cause,
        against,
        actor,
        observed,
        np_rules_events_occurrences::occurrences::enqueue_discovery,
    )
}

#[inline]
pub fn publish_timing_subscribers_with_read<
    C: EventsHostCallbacks,
    Contexts: IntoIterator<Item = TriggerContext>,
>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    resolve: impl FnMut(
        &State,
        &CharacteristicRead<'_>,
        &Subscription,
        OccObserver,
    ) -> Result<Contexts, EventError>,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_timing_subscribers_with_read(
        host, state, catalog, event, zones, resolve,
    )
}

#[inline]
pub fn damage_source_for_object<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<DamageSource>, EventError> {
    np_rules_events_occurrences::occurrences::damage_source_for_object(
        host, state, catalog, reference,
    )
}

#[inline]
pub fn damage_source_for_resolution<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    sealed: Option<DamageSource>,
) -> Result<Option<DamageSource>, EventError> {
    np_rules_events_occurrences::occurrences::damage_source_for_resolution(
        host, state, catalog, reference, sealed,
    )
}

#[inline]
pub fn enqueue_suspend<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    event: EventId,
    context: TriggerContext,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::enqueue_suspend(
        host, state, catalog, source, event, context,
    )
}

#[inline]
pub fn trigger_multiplier_v2_additional<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    spec: &TriggerSpec,
    cause: EventId,
    context: TriggerContext,
    active_rules: &[(ObjectRef, &TriggerMultiplierRuleV2)],
) -> Result<u32, EventError> {
    np_rules_events_occurrences::occurrences::trigger_multiplier_v2_additional(
        host,
        state,
        catalog,
        spec,
        cause,
        context,
        active_rules,
    )
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn enqueue_discovery_with_multipliers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    spec: TriggerSpec,
    context: TriggerContext,
    source_damage: Option<DamageSource>,
    multipliable: bool,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::enqueue_discovery_with_multipliers(
        host,
        state,
        catalog,
        event,
        spec,
        context,
        source_damage,
        multipliable,
    )
}

#[inline]
pub fn publish_day_night_observers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_day_night_observers(
        host, state, catalog, event,
    )
}

#[inline]
pub fn publish_timing_subscribers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    zones: &[Zone],
    mut resolve: impl FnMut(&Subscription, Observer) -> Result<Option<TriggerContext>, EventError>,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_timing_subscribers(
        host,
        state,
        catalog,
        event,
        zones,
        |subscription, observer| {
            resolve(
                subscription,
                Observer {
                    source: observer.source,
                    owner: observer.owner,
                    controller: observer.controller,
                    zone: observer.zone,
                },
            )
        },
    )
}

#[inline]
pub fn publish_step<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    number: u64,
    active: SeatId,
    step: Step,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_step(host, state, catalog, number, active, step)
}

#[inline]
pub fn commit_goad<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_occurrences::occurrences::commit_goad(
        host,
        state,
        catalog,
        entry,
        permanent,
        rest_of_game,
    )
}

#[inline]
pub fn commit_untap_phasing<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    boundary: EventId,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::commit_untap_phasing(host, state, catalog, boundary)
}

#[inline]
pub fn commit_departure_phase_returns<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    arrivals: &[ZoneArrival],
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::commit_departure_phase_returns(host, state, arrivals)
}

#[inline]
pub fn commit_effect_phase_out<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    roots: &[ObjectRef],
    requested: PhaseReturn,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_occurrences::occurrences::commit_effect_phase_out(
        host, state, catalog, entry, roots, requested,
    )
}

#[inline]
pub fn publish_committed_draw<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_committed_draw(
        host,
        state,
        catalog,
        seat,
        to_occ_draw_mode(mode),
    )
}

#[inline]
pub fn publish_committed_draw_with_cause<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_committed_draw_with_cause(
        host,
        state,
        catalog,
        seat,
        to_occ_draw_mode(mode),
        cause,
    )
}

#[inline]
pub fn intervening_condition_holds<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, EventError> {
    np_rules_events_occurrences::occurrences::intervening_condition_holds(host, state, catalog, entry)
}

#[inline]
pub fn entry_spent_color<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    subject: ObjectRef,
    event: EventId,
    color: ManaColor,
) -> Result<bool, EventError> {
    np_rules_events_occurrences::occurrences::entry_spent_color(host, state, subject, event, color)
}

#[inline]
pub fn publish_library_subscribers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    result: CommittedLibraryAction,
) -> Result<(), EventError> {
    let occ_result = np_rules_events_occurrences::events::CommittedLibraryAction {
        actor: result.actor,
        library_owner: result.library_owner,
        kind: result.kind,
        cause: result.cause,
    };
    np_rules_events_occurrences::occurrences::publish_library_subscribers(
        host, state, catalog, event, occ_result,
    )
}

#[inline]
pub fn discover_effect_block<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    attacker: ObjectRef,
    controller: SeatId,
    attached: &[ObjectRef],
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_effect_block(
        host, state, catalog, event, attacker, controller, attached,
    )
}

#[inline]
pub fn publish_target_announcement<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    prepared: PreparedTargetAnnouncement,
    stack: StackId,
    placement: EventId,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_target_announcement(
        host, state, catalog, prepared, stack, placement,
    )
}

#[inline]
pub fn validate_target_announcements<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::validate_target_announcements(host, state)
}

#[inline]
pub fn publish_committed_crime<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    placement: EventId,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_committed_crime(host, state, catalog, placement)
}

#[inline]
pub fn publish_action_event<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    kind: EventKind,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_action_event(host, state, catalog, kind)
}

#[inline]
pub fn capture_entry<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
) -> Result<Option<CharacteristicFacts>, EventError> {
    np_rules_events_occurrences::occurrences::capture_entry(host, state, catalog, reference)
}

#[inline]
pub fn capture_zone_before<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    departures: &[ZoneDeparture],
) -> Result<ZoneBeforeWindow, EventError> {
    np_rules_events_occurrences::occurrences::capture_zone_before(host, state, catalog, departures)
}

#[inline]
pub fn publish_zone_subscriptions<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_zone_subscriptions(
        host, state, catalog, before, events,
    )
}

#[inline]
pub fn publish_became_monstrous<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    amount: u32,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_occurrences::occurrences::publish_became_monstrous(
        host, state, catalog, permanent, amount,
    )
}

#[inline]
pub fn publish_exerted<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    linked_program: &str,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_occurrences::occurrences::publish_exerted(
        host,
        state,
        catalog,
        permanent,
        linked_program,
    )
}

#[inline]
pub fn publish_exploited<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    sacrificed: ObjectRef,
    controller: SeatId,
    zone_event: EventId,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_occurrences::occurrences::publish_exploited(
        host, state, catalog, source, sacrificed, controller, zone_event,
    )
}

#[inline]
pub fn publish_transformation<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    before: CharacteristicFacts,
    from_face: FaceState,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_transformation(
        host, state, catalog, before, from_face, cause,
    )
}

#[inline]
pub fn publish_discard_subscribers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_discard_subscribers(
        host, state, catalog, event,
    )
}

#[inline]
pub fn publish_prior_zone_subscriptions<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    before: ZoneBeforeWindow,
    events: &[EventId],
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_prior_zone_subscriptions(
        host, state, before, events,
    )
}

#[inline]
pub fn publish_attack_declaration<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    declaration: AttackDeclaration,
    attackers: Vec<AttackAssignment>,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_attack_declaration(
        host,
        state,
        catalog,
        declaration,
        attackers,
    )
}

#[inline]
pub fn publish_blocking_pairs<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    declaration: EventId,
    pairs: Vec<DeclaredBlockPair>,
) -> Result<EventId, EventError> {
    np_rules_events_occurrences::occurrences::publish_blocking_pairs(
        host,
        state,
        catalog,
        declaration,
        pairs,
    )
}

#[inline]
pub fn discover_unblocked_attackers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    declaration: EventId,
    attackers: &[ObjectRef],
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_unblocked_attackers(
        host,
        state,
        catalog,
        event,
        declaration,
        attackers,
    )
}

#[inline]
pub fn source_combat_hits<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    committed_damage_event: EventId,
    source: ObjectRef,
    opponents_only: bool,
    include_object_targets: bool,
) -> Result<Vec<SourceCombatHit>, EventError> {
    np_rules_events_occurrences::occurrences::source_combat_hits(
        host,
        state,
        committed_damage_event,
        source,
        opponents_only,
        include_object_targets,
    )
}

#[inline]
pub fn source_combat_player_damage<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    committed_damage_event: EventId,
    source: ObjectRef,
    recipient: SeatId,
) -> Result<u32, EventError> {
    np_rules_events_occurrences::occurrences::source_combat_player_damage(
        host,
        state,
        committed_damage_event,
        source,
        recipient,
    )
}

#[inline]
pub fn attached_equipment_observers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    wearer: ObjectRef,
) -> Result<Vec<AttachedCombatObserver>, EventError> {
    np_rules_events_occurrences::occurrences::attached_equipment_observers(
        host, state, catalog, wearer,
    )
}

#[inline]
pub fn discover_dealt<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    target: DamageTarget,
    combat: bool,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_dealt(
        host, state, catalog, event, target, combat,
    )
}

#[inline]
pub fn publish_dungeon_completion_observers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_dungeon_completion_observers(
        host, state, catalog, event,
    )
}

#[inline]
pub fn discover_life<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    seat: SeatId,
    direction: LifeDirection,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_life(
        host, state, catalog, event, seat, direction,
    )
}

#[inline]
pub fn discover_counter_placed<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
    amount: u32,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_counter_placed(
        host, state, catalog, event, subject, counter, amount,
    )
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn discover_counter_removed<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    subject: ObjectRef,
    counter: &str,
    amount: u32,
    before: u32,
    after: u32,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_counter_removed(
        host, state, catalog, event, subject, counter, amount, before, after,
    )
}

#[inline]
pub fn discover_attachment_changed<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    attachment: ObjectRef,
    target_is_player: bool,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_attachment_changed(
        host,
        state,
        catalog,
        event,
        attachment,
        target_is_player,
    )
}

#[inline]
pub fn discover_mutated<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    permanent: ObjectRef,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_mutated(host, state, catalog, event, permanent)
}

#[inline]
pub fn discover_class_level_changed<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
    permanent: ObjectRef,
    level: u8,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::discover_class_level_changed(
        host, state, catalog, event, permanent, level,
    )
}

#[inline]
pub fn publish_class_level_changed<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    permanent: ObjectRef,
    level: u8,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_occurrences::occurrences::publish_class_level_changed(
        host, state, catalog, permanent, level,
    )
}

#[inline]
pub fn publish_room_unlocked<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    cause: Option<EventId>,
    permanent: ObjectRef,
    door: RoomDoor,
    became_fully_unlocked: bool,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::publish_room_unlocked(
        host,
        state,
        catalog,
        cause,
        permanent,
        door,
        became_fully_unlocked,
    )
}

#[inline]
pub fn attacking_opponent_for_token<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    context: TriggerContext,
) -> Result<Option<SeatId>, EventError> {
    np_rules_events_occurrences::occurrences::attacking_opponent_for_token(
        host, state, catalog, controller, context,
    )
}

#[inline]
pub fn attack_recipient_for_trigger<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    context: &TriggerContext,
) -> Result<Option<AttackRecipient>, EventError> {
    np_rules_events_occurrences::occurrences::attack_recipient_for_trigger(host, state, context)
}

#[inline]
pub fn defending_player_for_block_pair_trigger<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    context: &TriggerContext,
) -> Result<Option<SeatId>, EventError> {
    np_rules_events_occurrences::occurrences::defending_player_for_block_pair_trigger(
        host, state, context,
    )
}

#[inline]
pub fn validate_trigger_receipt<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::validate_trigger_receipt(host, state, catalog, trigger)
}

#[inline]
pub fn validate_waiting_trigger_receipts<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    np_rules_events_occurrences::occurrences::validate_waiting_trigger_receipts(host, state, catalog)
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn bound_enlist_donor<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    cause: EventId,
    source: ObjectRef,
    controller: SeatId,
    definition: &str,
    ability: &str,
    reflexive: bool,
) -> Option<ObjectRef> {
    np_rules_events_occurrences::occurrences::bound_enlist_donor(
        host, state, catalog, cause, source, controller, definition, ability, reflexive,
    )
}

#[inline]
pub fn publish_enlisted<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    receipt: EnlistReceipt,
) -> Result<EventId, EventError> {
    np_rules_events_core::enlist::publish_enlisted(
        state,
        catalog,
        receipt,
        |s, r| EventOccurrencesHost::enlist_receipt_is_valid(host, s, r),
        |s, c, attacker, def_id| {
            let read = CharacteristicRead::new(host, s, c);
            Ok(EventOccurrencesHost::active_source_abilities(host, &read, attacker)
                .map_err(EventError::Dependency)?
                .is_some_and(|active| active.registry_owner.id == def_id))
        },
        |s, c, attacker| {
            np_rules_events_occurrences::occurrences::damage_source_for_object(
                host, s, c, attacker,
            )
        },
        |s, c, event, pending| {
            np_rules_events_occurrences::occurrences::enqueue_discoveries_with_multipliers(
                host, s, c, event, pending,
            )
        },
    )
}

#[inline]
pub fn publish_spell_mana_paid<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    source: ObjectRef,
    spent: ManaPool,
) -> Result<(), EventError> {
    np_rules_events_core::expend::publish_spell_mana_paid(
        state,
        catalog,
        seat,
        source,
        spent,
        |s, c, event, before, spent, seat, source| {
            np_rules_events_occurrences::occurrences::publish_timing_subscribers(
                host,
                s,
                c,
                event,
                &[Zone::Battlefield],
                |sub, observer| {
                    Ok(np_rules_events_core::expend::resolve_expend_timing(
                        &sub.timing,
                        observer.controller,
                        before,
                        spent,
                        seat,
                        source,
                    ))
                },
            )
        },
    )
}
