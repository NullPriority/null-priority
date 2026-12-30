use super::artifacts::{AbilityId, Catalog, ManaColor};
use super::layers::CharacteristicFacts;
use super::scheduler::SchedulerEvent;
use super::state::{ObjectRef, SeatId, State, StateError, Zone};
use super::wire::Target;
use serde::{Deserialize, Serialize};
use std::fmt::{self, Display, Formatter};

mod counters;
mod damage;
mod departures;
mod entry;
mod history;
mod library_results;
mod life;
mod mana_production;
mod modifiers;
mod occurrences;
mod owner;
mod replacement_order;
mod subscriptions;
mod tap;
mod triggers;
mod zone;

pub use counters::{
    CounterAmountUpdate, CounterDirection, CounterReceipt, PreparedCounters, ResolvedCounterLeg,
    commit_counters, counter_name, prepare_resolved_counters,
};
pub use damage::{
    DamageContinuation, DamageDraft, DamageKeywords, DamageModifier, DamageModifierEffect,
    DamageProgress, DamageProposal, DamageScope, DamageSource, DamageTarget, ModifierId,
    NewDamageModifier, PreventionAftermath, PreventionAmount, ReplacementChoice, ReplacementOption,
    ReplacementSelection, SourceColors, commit_damage_with_catalog,
    commit_damage_with_catalog_cause, expire_damage_modifiers, prepare_damage_with_catalog,
    register_damage_modifier, resume_damage_with_catalog,
    validate_damage_continuation_with_catalog,
};
pub use departures::{
    CapturedDeparture, DepartureCause, DepartureDemand, DepartureHistory, DepartureReceipt,
    PaidDepartureKind, QuantityDemand, departure, paid_departure,
};
pub(crate) use departures::{capture_elimination_departures, publish_elimination_departures};
pub use history::event_at;
pub use library_results::{
    CommittedLibraryAction, EntryRequirement, LibraryActionKind, move_zone_search_result,
    publish_library_result,
};
pub use life::{LifeBatch, LifeGainPlan, apply_life_batch, apply_life_gain};
pub(crate) use mana_production::mana_modes;
pub use mana_production::{
    ManaLotSpec, ManaProductionProposal, ManaProductionReceipt, PreparedManaProduction,
    commit_mana_production, commit_mana_production_with_undo, prepare_mana_production,
};
pub use occurrences::{
    TriggerContext, TriggerReceiptId, attack_recipient_for_trigger, damage_source_for_object,
    damage_source_for_resolution, has_waiting_triggers, intervening_condition_holds,
    publish_action_event, publish_attack_declaration, publish_committed_draw, publish_step,
    validate_trigger_receipt, validate_waiting_trigger_receipts,
};
pub use owner::change_permanent_control;
pub use subscriptions::{
    BoundMember, Cardinality, DrawFacts, DrawMode, InterveningCondition, SourceRoster, StepPlayer,
    SubjectRelation, Subscription, Timing, UsageLimit, ZoneDetails, ZoneTiming,
};
pub use tap::{CommittedTapCause, TapManaScope, commit_ordinary_tap, commit_ordinary_taps};
pub use triggers::{
    DelayClock, DelayedTriggerId, Trigger, TriggerId, TriggerOrder, TriggerProgress, TriggerSpec,
    advance_delays, next_triggers, order_triggers, schedule_trigger, validate_trigger_order,
};

pub(crate) use zone::ResolvedZoneMoves;
pub use zone::{
    ZoneArrival, ZoneChoice, ZoneContinuation, ZoneDeparture, ZoneDraft, ZoneProgress,
    ZoneProposal, ZoneSelection, commit_zone_change, commit_zone_change_attached,
    commit_zone_change_with_demands, move_zone, move_zone_attached, move_zone_for_cost, move_zones,
    prepare_zone_change, publish_token_entries, publish_token_entry, publish_zone_change,
    resume_zone_change, validate_zone_continuation,
};

#[derive(Debug)]
pub enum EventError {
    Invalid(&'static str),
    Unsupported(&'static str),
    State(StateError),
    Dependency(super::wire::Error),
}

impl Display for EventError {
    fn fmt(&self, formatter: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(message) => write!(formatter, "invalid event transaction: {message}"),
            Self::Unsupported(message) => {
                write!(formatter, "unsupported event capability: {message}")
            }
            Self::State(error) => write!(formatter, "{error}"),
            Self::Dependency(error) => write!(formatter, "event dependency: {error}"),
        }
    }
}

impl std::error::Error for EventError {}

impl From<StateError> for EventError {
    fn from(error: StateError) -> Self {
        Self::State(error)
    }
}

#[derive(Clone, Copy, Debug, Default, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct EventId(pub u64);

impl EventId {
    fn is_zero(&self) -> bool {
        self.0 == 0
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Event {
    pub id: EventId,
    pub cause: Option<EventId>,
    pub kind: EventKind,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "data", rename_all = "snake_case")]
pub enum EventKind {
    Scheduler(SchedulerEvent),
    Combat(super::combat::CombatEvent),
    StateBased(super::sba::SbaEvent),
    TriggerDiscovered {
        occurrence: Trigger,
    },
    LandPlayed {
        seat: SeatId,
        land: ObjectRef,
    },
    ManaAdded {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        color: ManaColor,
        amount: u32,
    },
    ManaProduced {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        bundle: [u32; 6],
        #[serde(default, skip_serializing_if = "Option::is_none")]
        input_spent: Option<crate::game::artifacts::ManaBundle>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        restriction: Option<crate::game::artifacts::ManaSpendRestriction>,
    },
    TriggeredManaProduced {
        seat: SeatId,
        producer: ObjectRef,
        provider: ObjectRef,
        ability: AbilityId,
        bundle: crate::game::artifacts::ManaBundle,
    },
    TapChanged {
        before: CharacteristicFacts,
        tapped: bool,
        cause: CommittedTapCause,
    },
    LibraryAction {
        actor: SeatId,
        owner: SeatId,
        action: LibraryActionKind,
    },
    ManaUndone {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        bundle: crate::game::artifacts::ManaBundle,
    },
    Cycled {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        discard_event: EventId,
    },
    AbilityActivated {
        seat: SeatId,
        source: ObjectRef,
        ability: AbilityId,
        targets: Vec<Target>,
        spent: [u32; 6],
    },
    SpellCast {
        seat: SeatId,
        source: ObjectRef,
        origin: Zone,
        ability: AbilityId,
        targets: Vec<Target>,
        spent: [u32; 6],
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<CharacteristicFacts>,
    },
    ZoneChanged {
        from: Option<ObjectRef>,
        origin: Zone,
        to: Option<ObjectRef>,
        destination: Zone,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry: Option<CharacteristicFacts>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        details: Option<ZoneDetails>,
    },
    ZoneCohort {
        members: Vec<BoundMember>,
    },
    CardDrawn {
        seat: SeatId,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<DrawFacts>,
    },
    LifeChanged {
        seat: SeatId,
        delta: i32,
    },
    LifeGained {
        seat: SeatId,
        amount: u32,
        source: Option<DamageSource>,
    },
    LifeLost {
        seat: SeatId,
        amount: u32,
        source: DamageSource,
    },
    ControlChanged {
        permanent: ObjectRef,
        owner: SeatId,
        previous: SeatId,
        controller: SeatId,
    },
    AttachmentChanged {
        source: ObjectRef,
        target: ObjectRef,
        previous: Option<ObjectRef>,
    },
    CounterRemoved {
        subject: ObjectRef,
        counter: String,
        amount: u32,
    },
    CounterPlaced {
        subject: ObjectRef,
        counter: String,
        amount: u32,
    },
    Damage {
        source: DamageSource,
        target: DamageTarget,
        attempted: u32,
        dealt: u32,
        combat: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        affected: Option<SeatId>,
    },
    DamageReplaced {
        modifier: ModifierId,
        target: DamageTarget,
        previous_amount: u32,
        resulting_amount: u32,
    },
    DamagePrevented {
        modifier: ModifierId,
        target: DamageTarget,
        amount: u32,
    },
    DelayedTriggerFired {
        trigger: DelayedTriggerId,
        controller: SeatId,
        clock: DelayClock,
    },
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventState {
    journal: Vec<Event>,
    #[serde(default, skip_serializing_if = "EventId::is_zero")]
    prefix_through: EventId,
    #[serde(default, skip_serializing_if = "DepartureHistory::is_empty")]
    departures: DepartureHistory,
    #[serde(default, skip_serializing_if = "subscriptions::TriggerUsage::is_empty")]
    trigger_usage: subscriptions::TriggerUsage,
    #[serde(default, skip_serializing_if = "subscriptions::DrawHistory::is_empty")]
    draws: subscriptions::DrawHistory,
    damage: damage::ModifierState,
    triggers: triggers::TriggerState,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    attack_departures: Vec<departures::LegacyAttackDeparture>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    damage_departures: Vec<departures::LegacyDamageDeparture>,
}

/// Uniquely owned history temporarily held by the state transaction.
/// The only permitted write here removes entries after a saved checkpoint.
pub(in crate::game) struct TransactionJournal(Vec<Event>);

impl TransactionJournal {
    pub(in crate::game) fn len(&self) -> usize {
        self.0.len()
    }

    pub(in crate::game) fn truncate(&mut self, committed_len: usize) {
        self.0.truncate(committed_len);
    }
}

impl EventState {
    /// Detach history so the transaction may stage the remaining state.
    /// The state with detached history must not be used for a rules read.
    pub(in crate::game) fn take_transaction_journal(&mut self) -> TransactionJournal {
        TransactionJournal(std::mem::take(&mut self.journal))
    }

    /// Install the uniquely owned history into an empty transfer slot.
    pub(in crate::game) fn install_transaction_journal(&mut self, journal: TransactionJournal) {
        self.journal = journal.0;
    }

    /// Install a verified external prefix before any native causal publication.
    /// Imported stock rows remain with the historical codec. Only real
    /// retained rows can supply a typed fact through event_at().
    pub fn install_verified_prefix(&mut self, through: EventId) -> Result<(), EventError> {
        if !self.journal.is_empty() || !self.prefix_through.is_zero() {
            return Err(EventError::Invalid(
                "event prefix must be restored before native publication",
            ));
        }
        self.prefix_through = through;
        Ok(())
    }

    pub(crate) fn normalize_legacy_departures(&mut self) -> Result<(), EventError> {
        self.departures.restore_legacy(
            std::mem::take(&mut self.attack_departures),
            std::mem::take(&mut self.damage_departures),
        )
    }
    /// Validate base receipts before admitting a restored native checkpoint.
    pub fn validate(&self) -> Result<(), EventError> {
        for (index, event) in self.journal.iter().enumerate() {
            if self.prefix_through.0.checked_add(index as u64 + 1) != Some(event.id.0)
                || event
                    .cause
                    .is_some_and(|cause| cause.0 == 0 || cause >= event.id)
            {
                return Err(EventError::Invalid("journal is missing a causal event"));
            }
        }
        self.damage.validate()?;
        self.departures.validate(&self.journal)?;
        self.draws.validate()?;
        if !self.attack_departures.is_empty() || !self.damage_departures.is_empty() {
            return Err(EventError::Invalid(
                "legacy departure receipts require normalization",
            ));
        }
        self.triggers.validate(self.last_event())
    }

    pub fn validate_timing(&self, committed_turn: u64) -> Result<(), EventError> {
        self.trigger_usage.validate(committed_turn)?;
        self.draws.validate_turn(committed_turn)
    }

    pub fn validate_catalog(&self, catalog: &Catalog) -> Result<(), EventError> {
        self.triggers.validate_catalog(catalog)
    }

    fn last_event(&self) -> EventId {
        self.journal
            .last()
            .map_or(self.prefix_through, |event| event.id)
    }

    fn append(&mut self, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        let previous = self.last_event();
        if cause.is_some_and(|cause| cause.0 == 0 || cause > previous) {
            return Err(EventError::Invalid("event cause is absent"));
        }
        let id = EventId(
            previous
                .0
                .checked_add(1)
                .ok_or(EventError::Invalid("event ID exhausted"))?,
        );
        self.journal.push(Event { id, cause, kind });
        Ok(id)
    }
}

pub fn journal(state: &State) -> &[Event] {
    &state.events.journal
}

pub fn tail(state: &State) -> EventId {
    state.events.last_event()
}

pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let events = journal(state);
    &events[events.partition_point(|event| event.id <= cursor)..]
}

pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
    state.events.append(None, kind)
}

pub fn emit_caused(
    state: &mut State,
    cause: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    state.events.append(Some(cause), kind)
}

#[cfg(test)]
mod transaction_tests {
    use super::*;

    #[test]
    fn transferred_journal_rolls_back_its_suffix_and_preserves_causal_history() {
        let mut original = EventState::default();
        let start = original
            .append(
                None,
                EventKind::CardDrawn {
                    seat: SeatId(0),
                    facts: None,
                },
            )
            .unwrap();
        let cause = original
            .append(
                Some(start),
                EventKind::LifeChanged {
                    seat: SeatId(0),
                    delta: 2,
                },
            )
            .unwrap();
        let sibling = original.clone();
        let before = serde_json::to_vec(&original).unwrap();
        let prefix_allocation = original.journal.as_ptr();

        let journal = original.take_transaction_journal();
        let committed_len = journal.len();
        let mut staged = original.clone();
        staged.install_transaction_journal(journal);
        assert_eq!(staged.journal.as_ptr(), prefix_allocation);
        assert_eq!(staged.journal, sibling.journal);

        let rejected = staged
            .append(
                Some(cause),
                EventKind::CardDrawn {
                    seat: SeatId(1),
                    facts: None,
                },
            )
            .unwrap();
        let mut journal = staged.take_transaction_journal();
        journal.truncate(committed_len);
        original.install_transaction_journal(journal);
        assert_eq!(serde_json::to_vec(&original).unwrap(), before);
        original.validate().unwrap();

        let accepted = original
            .append(
                Some(cause),
                EventKind::LifeChanged {
                    seat: SeatId(1),
                    delta: 1,
                },
            )
            .unwrap();
        assert_eq!(accepted, rejected);
        assert_eq!(original.journal[..committed_len], sibling.journal);
        assert_eq!(original.journal.last().unwrap().cause, Some(cause));
        assert_eq!(sibling.last_event(), cause);
        assert_eq!(serde_json::to_vec(&sibling).unwrap(), before);
        original.validate().unwrap();
    }
}
