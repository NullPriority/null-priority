//! Thin shim forwarding to np_rules_events_zones::events::entry_observers.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use super::{
    CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal,
    DamageSource, DamageTarget, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts,
    DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, ModifierId,
    NewDamageModifier, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal,
};
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardId, CardType, Catalog, CounterKind,
    ManaBundle, ManaColor, ManaCost, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
#[allow(unused_imports)]
use crate::game::combat::{AttackDeclaration, AttackRecipient, DeclaredBlockPair};
#[allow(unused_imports)]
use crate::game::layers::CharacteristicFacts;
#[allow(unused_imports)]
use crate::game::scheduler::{StackEntry, Step};
#[allow(unused_imports)]
use crate::game::state::{Card, ManaPool, ManaSourceLot, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};
#[allow(unused_imports)]
use std::collections::{BTreeMap, BTreeSet};

pub use np_rules_events_zones::events::entry_observers::{EntryForm, BattleEntryStatus, IntrinsicEntryCheck};
pub(super) use np_rules_events_zones::events::entry_observers::needs_departure_names;
pub(crate) use np_rules_events_zones::events::entry_observers::shares_public_name;
pub(super) use np_rules_events_zones::events::entry_observers::classify_entry_form;

pub(super) fn other_entered_land_subtype_count(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entrant: ObjectRef,
    event: EventId,
    subtype: &str,
    minimum: i32,
) -> Result<bool, EventError>  {
    np_rules_events_zones::events::entry_observers::other_entered_land_subtype_count(&super::host_zones::RuntimeEventsZonesHost, state, catalog, controller, entrant, event, subtype, minimum)
}
pub(super) fn entrant_name_absent(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    resolving: bool,
) -> Result<bool, EventError>  {
    np_rules_events_zones::events::entry_observers::entrant_name_absent(&super::host_zones::RuntimeEventsZonesHost, state, catalog, controller, subject, event, resolving)
}
pub(super) fn departed_with_equipment(
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
) -> Result<bool, EventError>  {
    np_rules_events_zones::events::entry_observers::departed_with_equipment(&super::host_zones::RuntimeEventsZonesHost, state, catalog, subject)
}
pub(super) fn inspect_intrinsic_entry(
    state: &State,
    catalog: &Catalog,
    arrived: ObjectRef,
) -> Result<IntrinsicEntryCheck, EventError>  {
    np_rules_events_zones::events::entry_observers::inspect_intrinsic_entry(&super::host_zones::RuntimeEventsZonesHost, state, catalog, arrived)
}
pub(super) fn validate_battle_and_saga_entry(
    state: &State,
    catalog: &Catalog,
    arrived: ObjectRef,
) -> Result<IntrinsicEntryCheck, EventError>  {
    np_rules_events_zones::events::entry_observers::validate_battle_and_saga_entry(&super::host_zones::RuntimeEventsZonesHost, state, catalog, arrived)
}
pub(super) fn publish_entry_observers(
    state: &mut State,
    catalog: &Catalog,
    before: super::occurrences::ZoneBeforeWindow,
    arrival_events: &[EventId],
    intrinsic_counters: &[(ObjectRef, EventId, Vec<(CounterKind, u32)>)],
) -> Result<Vec<EventId>, EventError>  {
    let wrapped = np_rules_events_zones::host::ZoneBeforeWindow(Box::new(before));
    np_rules_events_zones::events::entry_observers::publish_entry_observers(&super::host_zones::RuntimeEventsZonesHost, state, catalog, wrapped, arrival_events, intrinsic_counters)
}
