//! Host-bound facade wrappers for `events::zone`.

use std::collections::BTreeMap;

use np_card_program::artifacts::attachment::AuraEnchant;
use np_rules_combat::attachments::{AuraPlacement, PreparedAuraAttachment};
use np_rules_events_departures::events::departures::{DepartureCause, DepartureDemand};
use np_rules_events_departures::events::library_results::EntryRequirement;
use np_rules_events_zones::events::zone::{FaceDownArrival, ZoneDraft, ZoneProgress};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::{
    ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal, ZoneSelection,
};
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ConsumedPlayPermission, ExileDesignationKind, FaceDownForm, LibraryPosition, ObjectRef, SeatId,
    State, Zone,
};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn to_z_demand(d: DepartureDemand) -> np_rules_events_zones::data_ext::DepartureDemand {
    np_rules_events_zones::data_ext::DepartureDemand {
        effective: d.effective,
        offering_cost: d.offering_cost,
        damage: d.damage,
        attachments: d.attachments,
        attack_declaration: d.attack_declaration,
        quantities: d.quantities,
        counters: d.counters,
        modified: d.modified,
        attacking: d.attacking,
    }
}

#[inline]
fn to_z_demands(
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> BTreeMap<ObjectRef, np_rules_events_zones::data_ext::DepartureDemand> {
    demands.into_iter().map(|(k, v)| (k, to_z_demand(v))).collect()
}

#[inline]
fn to_z_entry(entry: EntryRequirement) -> np_rules_events_zones::events::EntryRequirement {
    match entry {
        EntryRequirement::Normal => np_rules_events_zones::events::EntryRequirement::Normal,
        EntryRequirement::Tapped => np_rules_events_zones::events::EntryRequirement::Tapped,
    }
}

#[inline]
fn to_zone_prepared_aura(
    prepared: PreparedAuraAttachment,
) -> np_rules_events_zones::host::PreparedAuraAttachment {
    np_rules_events_zones::host::PreparedAuraAttachment {
        source: prepared.source,
        origin: prepared.origin,
        controller: prepared.controller,
        recipient: prepared.recipient,
        placement: match prepared.placement {
            AuraPlacement::Spell => np_rules_events_zones::host::AuraPlacement::Spell,
            AuraPlacement::Effect => np_rules_events_zones::host::AuraPlacement::Effect,
        },
    }
}

#[inline]
pub fn prepare_zone_change<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
) -> Result<ZoneProgress, EventError> {
    np_rules_events_zones::events::zone::prepare_zone_change(host, state, catalog, proposals)
}

#[inline]
pub fn enter_face_down<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    object: ObjectRef,
    form: FaceDownForm,
    cause: Option<EventId>,
) -> Result<FaceDownArrival, EventError> {
    np_rules_events_zones::events::zone::enter_face_down(
        host, state, catalog, actor, object, form, cause,
    )
}

#[inline]
pub fn prepare_zone_with_options<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
    options: ZoneOptions,
) -> Result<ZoneProgress, EventError> {
    np_rules_events_zones::events::zone::prepare_zone_with_options(
        host, state, catalog, proposals, options,
    )
}

#[inline]
pub fn validate_zone_continuation<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    continuation: &ZoneContinuation,
) -> Result<(), EventError> {
    np_rules_events_zones::events::zone::validate_zone_continuation(
        host,
        state,
        catalog,
        continuation,
    )
}

#[inline]
pub fn resume_zone_change<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    continuation: ZoneContinuation,
    selection: ZoneSelection,
) -> Result<ZoneProgress, EventError> {
    np_rules_events_zones::events::zone::resume_zone_change(
        host,
        state,
        catalog,
        continuation,
        selection,
    )
}

#[inline]
pub fn commit_zone_change<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change(host, state, catalog, draft)
}

#[inline]
pub fn commit_permitted_zone_change<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    permission: ConsumedPlayPermission,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_permitted_zone_change(
        host, state, catalog, draft, permission,
    )
}

#[inline]
pub fn validate_permitted_zone_arrival<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    permission: &ConsumedPlayPermission,
    arrival: EventId,
    successor: ObjectRef,
) -> Result<(), EventError> {
    np_rules_events_zones::events::zone::validate_permitted_zone_arrival(
        host, state, permission, arrival, successor,
    )
}

#[inline]
pub fn commit_zone_change_with_demands<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change_with_demands(
        host,
        state,
        catalog,
        draft,
        to_z_demands(demands),
    )
}

#[inline]
pub fn commit_effect_sacrifices<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_effect_sacrifices(
        host,
        state,
        catalog,
        draft,
        to_z_demands(demands),
    )
}

#[inline]
pub fn commit_zone_change_before_publication<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change_before_publication(
        host, state, catalog, draft, together,
    )
}

#[inline]
pub fn commit_zone_change_before_publication_with_demands<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change_before_publication_with_demands(
        host,
        state,
        catalog,
        draft,
        to_z_demands(demands),
        together,
    )
}

#[inline]
pub fn commit_zone_change_attached<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    enchant: &AuraEnchant,
    prepared: PreparedAuraAttachment,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::commit_zone_change_attached(
        host,
        state,
        catalog,
        draft,
        enchant,
        to_zone_prepared_aura(prepared),
    )
}

#[inline]
pub fn commit_bestowed_spell_to_stack<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    source: ObjectRef,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::commit_bestowed_spell_to_stack(
        host, state, catalog, draft, source,
    )
}

#[inline]
pub fn move_zone_attached<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    enchant: &AuraEnchant,
    prepared: PreparedAuraAttachment,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::move_zone_attached(
        host,
        state,
        catalog,
        proposal,
        enchant,
        to_zone_prepared_aura(prepared),
    )
}

#[inline]
pub fn move_zone_for_cost<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    cause: DepartureCause,
    demand: DepartureDemand,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::move_zone_for_cost(
        host,
        state,
        catalog,
        proposal,
        cause,
        to_z_demand(demand),
    )
}

#[inline]
pub fn move_zones_for_cost<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let costs = costs
        .into_iter()
        .map(|(p, c, d)| (p, c, to_z_demand(d)))
        .collect();
    np_rules_events_zones::events::zone::move_zones_for_cost(host, state, catalog, costs)
}

#[inline]
pub fn move_zone_with_entry<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: EntryRequirement,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::move_zone_with_entry(
        host,
        state,
        catalog,
        proposal,
        to_z_entry(entry),
    )
}

#[inline]
pub fn move_zones<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::move_zones(host, state, catalog, proposals)
}

#[inline]
pub fn commit_hand_special_exile<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    kind: ExileDesignationKind,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::commit_hand_special_exile(
        host, state, catalog, actor, source, kind,
    )
}

#[inline]
pub fn place_disguised_spell<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::place_disguised_spell(host, state, catalog, proposal)
}

#[inline]
pub fn resolve_disguised_spell<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::resolve_disguised_spell(
        host, state, catalog, entry, proposal,
    )
}

#[inline]
pub fn move_zone<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::move_zone(host, state, catalog, proposal)
}

#[inline]
pub fn move_stack_spell_zone<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::move_stack_spell_zone(
        host, state, catalog, entry, proposal,
    )
}

#[inline]
pub fn move_stack_spell_zone_positioned<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposal: ZoneProposal,
    position: Option<LibraryPosition>,
) -> Result<ZoneArrival, EventError> {
    np_rules_events_zones::events::zone::move_stack_spell_zone_positioned(
        host, state, catalog, entry, proposal, position,
    )
}

#[inline]
pub fn commit_stack_spell_zone<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    np_rules_events_zones::events::zone::commit_stack_spell_zone(
        host, state, catalog, entry, draft,
    )
}

#[inline]
pub fn commit_stack_spell_zone_with_attachment<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    draft: ZoneDraft,
    attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let converted = attachment.map(|(enchant, prepared)| (enchant, to_zone_prepared_aura(prepared)));
    np_rules_events_zones::events::zone::commit_stack_spell_zone_with_attachment(
        host, state, catalog, entry, draft, converted,
    )
}

#[inline]
pub fn publish_zone_change<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    from: ObjectRef,
    origin: Zone,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    np_rules_events_zones::events::zone::publish_zone_change(host, state, catalog, from, origin, to)
}

#[inline]
pub fn publish_token_entry<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    np_rules_events_zones::events::zone::publish_token_entry(host, state, catalog, to)
}

#[inline]
pub fn publish_token_entries<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    np_rules_events_zones::events::zone::publish_token_entries(host, state, catalog, arrivals)
}

#[inline]
pub fn publish_created_token_entries<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    creator: SeatId,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    np_rules_events_zones::events::zone::publish_created_token_entries(
        host, state, catalog, creator, arrivals,
    )
}

#[inline]
pub fn publish_distributed_token_entries<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    np_rules_events_zones::events::zone::publish_distributed_token_entries(
        host, state, catalog, arrivals,
    )
}

#[inline]
pub fn authorize_resolving_exile_cast<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    draft: &mut ZoneDraft,
    state: &State,
    catalog: &Catalog,
    quote: &ChildQuote,
) -> Result<(), EventError> {
    draft.authorize_resolving_exile_cast(host, state, catalog, quote)
}
