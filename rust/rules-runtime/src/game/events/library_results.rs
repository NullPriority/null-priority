//! Thin shim forwarding to np_rules_events_departures::events::library_results.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use super::{CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal, DamageSource, DamageTarget, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts, DrawMode, Event, EventError, EventId, EventKind, ModifierId, NewDamageModifier, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext, TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal};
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

pub use np_rules_state_data::events::library_results::LibraryActionKind;
pub use np_rules_events_departures::events::library_results::{EntryRequirement, LibraryActionKindExt, CommittedLibraryAction};

pub(crate) fn explorer_facts(
    state: &State, catalog: &Catalog, subject: ObjectRef,
) -> Result<(SeatId, bool, bool), EventError>  {
    np_rules_events_departures::events::library_results::explorer_facts(&super::host_zones::RuntimeEventsZonesHost, state, catalog, subject)
}
pub fn publish_library_result(
    state: &mut State,
    catalog: &Catalog,
    result: CommittedLibraryAction,
) -> Result<EventId, EventError>  {
    np_rules_events_departures::events::library_results::publish_library_result(&super::host_zones::RuntimeEventsZonesHost, state, catalog, result)
}
pub fn move_zone_search_result(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: EntryRequirement,
) -> Result<ZoneArrival, EventError>  {
    np_rules_events_departures::events::library_results::move_zone_search_result(&super::host_zones::RuntimeEventsZonesHost, state, catalog, proposal, entry)
}
