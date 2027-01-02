//! Thin shim forwarding to np_rules_events_domains::board_mana.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use crate::game::artifacts::activation::BoardManaAmount;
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


pub fn public_board_amount(state: &State, catalog: &Catalog, actor: SeatId, rule: &BoardManaAmount) -> Result<u32, Error> {
    np_rules_events_domains::board_mana::public_board_amount(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, actor, rule)
}
