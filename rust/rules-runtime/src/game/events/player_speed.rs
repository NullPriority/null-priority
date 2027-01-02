//! Thin shim forwarding to np_rules_events_domains::player_speed.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use crate::game::wire::Error;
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

pub use np_rules_events_domains::player_speed::is_inherent_program;
pub use np_rules_events_domains::player_speed::is_inherent_trigger;
pub use np_rules_events_domains::player_speed::validate_trigger;
pub use np_rules_events_domains::player_speed::start;
pub use np_rules_events_domains::player_speed::resolve_increase;
pub use np_rules_events_domains::player_speed::validate_designations;

pub fn discover_increase(state: &mut State, catalog: &Catalog, loser: SeatId, loss: EventId) -> Result<(), EventError> {
    np_rules_events_domains::player_speed::discover_increase(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, loser, loss)
}
pub fn validate_stack(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    np_rules_events_domains::player_speed::validate_stack(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, entry)
}
