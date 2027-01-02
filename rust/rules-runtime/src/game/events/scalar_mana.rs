//! Thin shim forwarding to np_rules_events_domains::scalar_mana.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use crate::game::artifacts::cost::PaidObjectCost;
use crate::game::artifacts::activation::{ManaOutput, ScalarManaAmount};
use crate::game::wire::{Error, ManaModeId};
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

pub use np_rules_events_domains::scalar_mana::is_paid_sacrifice_mana_output;
pub use np_rules_events_domains::scalar_mana::scalar_mana_modes_for_count;

pub fn live_allocation_amount(state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, amount: &ScalarManaAmount) -> Result<u32, Error> {
    np_rules_events_domains::scalar_mana::live_allocation_amount(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, actor, source, amount)
}
pub fn preview_paid_sacrifice_mana_modes(state: &State, catalog: &Catalog, actor: SeatId, chosen: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    np_rules_events_domains::scalar_mana::preview_paid_sacrifice_mana_modes(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, actor, chosen, output)
}
pub fn scalar_mana_modes_with_paid(state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability_id: &str, output: &ManaOutput, paid_objects: &[PaidObjectCost]) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    np_rules_events_domains::scalar_mana::scalar_mana_modes_with_paid(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, actor, source, ability_id, output, paid_objects)
}
