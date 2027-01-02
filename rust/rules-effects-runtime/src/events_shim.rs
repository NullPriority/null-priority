//! Minimal internal `np-rules-events-*` wrapper delegating via `EffectsRuntimeCallbacks`.

#![allow(dead_code, clippy::all)]

use std::collections::BTreeMap;

use np_card_program::artifacts::{CounterKind, ManaBundle};
use np_rules_effects_dispatch::host::{DestructionProgress, FaceUpExileProof};
use np_rules_events_core::subscriptions::DrawMode;
use np_rules_events_domains::counters::{
    CounterDirection, CounterReceipt, PreparedCounters, ResolvedCounterLeg,
};
use np_rules_events_domains::damage::DamageProgress;
use np_rules_events_domains::draw_progress::DrawResult;
pub(crate) use np_rules_events_domains::life::{LifeBatch, LifeGainPlan};
pub(crate) use np_rules_events_zones::data_ext::DepartureDemand;
use np_rules_events_zones::events::zone::{ZoneDraft, ZoneProgress};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::damage::{DamageContinuation, DamageSource, ReplacementSelection};
use np_rules_state_data::events::departures::DepartureReceipt;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionContinuation, DestructionSelection,
};
use np_rules_state_data::events::zone::ZoneSelection;
use np_rules_state_data::events::{
    EventError, EventId, EventKind, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ManaPool, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, StackId, State,
};

use crate::EffectsRuntimeCallbacks;

pub(crate) fn counter_name(kind: CounterKind) -> &'static str {
    np_rules_events_domains::counters::counter_name(kind)
}

pub(crate) fn departure<'a, C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &'a State,
    reference: ObjectRef,
) -> Option<&'a DepartureReceipt> {
    cb.events_departure(state, reference)
}

pub(crate) fn emit_caused<C: EffectsRuntimeCallbacks>(
    _cb: &C,
    state: &mut State,
    cause: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    np_rules_events_core::emit_caused(state, cause, kind)
}

pub(crate) fn apply_life_batch<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    batch: LifeBatch,
) -> Result<(), EventError> {
    np_rules_events_domains::life::apply_life_batch(state, catalog, cb.events_domains_host(), batch)
}

pub(crate) fn lose_life<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    amount: u32,
    source: Option<DamageSource>,
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_domains::life::lose_life(
        state,
        catalog,
        cb.events_domains_host(),
        seat,
        amount,
        source,
        cause,
    )
}

pub(crate) fn received_combat_damage<C: EffectsRuntimeCallbacks>(
    _cb: &C,
    state: &State,
    event: EventId,
    source: ObjectRef,
) -> Result<(SeatId, u32), EventError> {
    np_rules_events_domains::combat_observers::received_combat_damage(state, event, source)
}

pub(crate) fn prepare_resolved_counters_with_actor<C: EffectsRuntimeCallbacks>(
    _cb: &C,
    state: &State,
    legs: Vec<ResolvedCounterLeg>,
    actor: Option<SeatId>,
) -> Result<PreparedCounters, EventError> {
    np_rules_events_domains::counters::prepare_resolved_counters_with_actor(state, legs, actor)
}

pub(crate) fn commit_counters_with_catalog<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    prepared: PreparedCounters,
) -> Result<Vec<CounterReceipt>, EventError> {
    np_rules_events_domains::counters::commit_counters_with_catalog(
        state,
        catalog,
        cb.events_domains_host(),
        prepared,
    )
}

pub(crate) fn validate_draw_continuation<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
    continuation: &ZoneContinuation,
) -> Result<(), EventError> {
    np_rules_events_domains::draw_progress::validate_draw_continuation(
        state,
        catalog,
        cb.events_domains_host(),
        seat,
        cause,
        continuation,
    )
}

pub(crate) fn commit_draw_one<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
    draft: Option<ZoneDraft>,
) -> Result<DrawResult, EventError> {
    cb.events_commit_draw_one(state, catalog, seat, mode, draft)
}

pub(crate) fn validate_damage_continuation_with_catalog<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    continuation: &DamageContinuation,
) -> Result<(), EventError> {
    np_rules_events_domains::damage::validate_damage_continuation_with_catalog(
        state,
        catalog,
        cb.events_domains_host(),
        continuation,
    )
}

pub(crate) fn resume_damage_with_catalog<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    continuation: DamageContinuation,
    selection: ReplacementSelection,
) -> Result<DamageProgress, EventError> {
    np_rules_events_domains::damage::resume_damage_with_catalog(
        state,
        catalog,
        cb.events_domains_host(),
        continuation,
        selection,
    )
}

pub(crate) fn validate_destruction_continuation<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    continuation: &DestructionContinuation,
) -> Result<(), EventError> {
    cb.events_validate_destruction_continuation(state, catalog, continuation)
}

pub(crate) fn resume_destruction<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    continuation: DestructionContinuation,
    selection: DestructionSelection,
) -> Result<DestructionProgress, EventError> {
    cb.events_resume_destruction(state, catalog, continuation, selection)
}

pub(crate) fn prepare_zone_with_options<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
    options: ZoneOptions,
) -> Result<ZoneProgress, EventError> {
    np_rules_events_zones::events::zone::prepare_zone_with_options(
        cb.events_zones_host(),
        state,
        catalog,
        proposals,
        options,
    )
}

pub(crate) fn validate_zone_continuation<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    continuation: &ZoneContinuation,
) -> Result<(), EventError> {
    np_rules_events_zones::events::zone::validate_zone_continuation(
        cb.events_zones_host(),
        state,
        catalog,
        continuation,
    )
}

pub(crate) fn resume_zone_change<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    continuation: ZoneContinuation,
    selection: ZoneSelection,
) -> Result<ZoneProgress, EventError> {
    np_rules_events_zones::events::zone::resume_zone_change(
        cb.events_zones_host(),
        state,
        catalog,
        continuation,
        selection,
    )
}

pub(crate) fn commit_zone_change<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change(
        cb.events_zones_host(),
        state,
        catalog,
        draft,
    )
}

pub(crate) fn commit_zone_change_with_demands<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change_with_demands(
        cb.events_zones_host(),
        state,
        catalog,
        draft,
        demands,
    )
}

pub(crate) fn publish_hand_disclosure<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    cause: Option<EventId>,
    kind: EventKind,
) -> Result<EventId, EventError> {
    cb.events_publish_hand_disclosure(state, cause, kind)
}

pub(crate) fn publish_effect_discard<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    cb.events_publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
}

pub(crate) fn publish_face_up_exile_with_duration<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    actor: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
    price: PermittedPlayPrice,
    duration: PlayPermissionDuration,
) -> Result<FaceUpExileProof, EventError> {
    cb.events_publish_face_up_exile_with_duration(state, actor, arrivals, cause, price, duration)
}

pub(crate) fn publish_resolution_mana_paid_with_catalog<C: EffectsRuntimeCallbacks>(
    _cb: &C,
    state: &mut State,
    catalog: &Catalog,
    resolving: StackId,
    payer: SeatId,
    spent: ManaPool,
    cause: Option<EventId>,
    target_spell: Option<StackId>,
) -> Result<EventId, EventError> {
    np_rules_events_domains::mana_production::publish_resolution_mana_paid_with_catalog(
        state, catalog, resolving, payer, spent, cause, target_spell,
    )
}

pub(crate) fn produce_effect_mana<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    bundle: ManaBundle,
) -> Result<EventId, EventError> {
    np_rules_events_domains::mana_production::produce_effect_mana(
        state,
        catalog,
        cb.events_domains_host(),
        entry,
        bundle,
    )
}

pub(crate) fn produce_fixed_effect_mana<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: SeatId,
    bundle: ManaBundle,
    retain_until: np_card_program::artifacts::ManaRetention,
    restriction: Option<np_card_program::artifacts::ManaSpendRestriction>,
) -> Result<EventId, EventError> {
    np_rules_events_domains::mana_production::produce_fixed_effect_mana(
        state,
        catalog,
        cb.events_domains_host(),
        entry,
        recipient,
        bundle,
        retain_until,
        restriction,
    )
}

pub(crate) fn initiative_beneficiary<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<SeatId, np_rules_state_data::wire::Error> {
    np_rules_events_domains::initiative::beneficiary(state, catalog, cb.events_domains_host(), entry)
}

pub(crate) fn initiative_venture_cause<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EventId, np_rules_state_data::wire::Error> {
    np_rules_events_domains::initiative::venture_cause(state, catalog, cb.events_domains_host(), entry)
}
