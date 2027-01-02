//! Thin shim forwarding to np_rules_events_domains::combat_observers.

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

pub use np_rules_events_domains::combat_observers::{CommittedDamageFacts, SourceCombatHit};
pub use np_rules_events_domains::combat_observers::is_trample_damage_cohort;
pub use np_rules_events_domains::combat_observers::damage_event_facts;
pub use np_rules_events_domains::combat_observers::controlled_trample_damage_total;
pub use np_rules_events_domains::combat_observers::source_hits;
pub use np_rules_events_domains::combat_observers::received_combat_damage;
pub use np_rules_events_domains::combat_observers::controlled_player_hit;
pub use np_rules_events_domains::combat_observers::source_player_hit_amount;
pub use np_rules_events_domains::combat_observers::total_source_damage_in_step;
pub use np_rules_events_domains::combat_observers::damage_dealt_to_target_in_step;
pub use np_rules_events_domains::combat_observers::declared_attack_count;
pub use np_rules_events_domains::combat_observers::declared_attackers_for_seat;
pub use np_rules_events_domains::combat_observers::is_solo_attack;
pub use np_rules_events_domains::combat_observers::other_declared_attackers;
pub use np_rules_events_domains::combat_observers::distinct_defending_players_attacked;
pub use np_rules_events_domains::combat_observers::other_defending_players;
pub use np_rules_events_domains::combat_observers::defending_player_has_most_life;
pub use np_rules_events_domains::combat_observers::has_stronger_co_attacker;
pub use np_rules_events_domains::combat_observers::matches_receipt;

pub fn publish_blocks(state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError> {
    np_rules_events_domains::combat_observers::publish_blocks(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, event)
}
pub fn publish_damage(state: &mut State, catalog: &Catalog, event: EventId) -> Result<(), EventError> {
    np_rules_events_domains::combat_observers::publish_damage(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, event)
}
