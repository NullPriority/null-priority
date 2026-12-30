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
mod destruction_regeneration;
mod draw_progress;
mod entry;
mod entry_precommit;
mod history;
mod library_disclosure;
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
mod turn_occurrences;
mod zone;

pub use counters::{
    CounterAmountUpdate, CounterDirection, CounterPaymentCause, CounterReceipt, PaidCounterRemoval,
    PreparedCounters, ResolvedCounterLeg, commit_counters, counter_name, prepare_counter_payment,
    prepare_resolved_counters, validate_paid_counter_removal,
};
pub use damage::{
    DamageContinuation, DamageDraft, DamageKeywords, DamageModifier, DamageModifierEffect,
    DamageProgress, DamageProposal, DamageScope, DamageSource, DamageTarget, ModifierId,
    NewDamageModifier, PreventionAftermath, PreventionAmount, ReplacementChoice, ReplacementOption,
    ReplacementSelection, SourceColors, commit_combat_damage, commit_damage_with_catalog,
    commit_damage_with_catalog_cause, expire_damage_modifiers, prepare_damage_with_catalog,
    register_damage_modifier, resume_damage_with_catalog,
    validate_damage_continuation_with_catalog,
};
pub use departures::{
    CapturedDeparture, DepartureCause, DepartureDemand, DepartureHistory, DepartureReceipt,
    PaidDepartureKind, QuantityDemand, departure, paid_departure,
};
pub(crate) use departures::{capture_elimination_departures, publish_elimination_departures};
pub(crate) use destruction_regeneration::validate_regeneration_targets;
pub use destruction_regeneration::{
    DestructionCause, DestructionDraft, DestructionOutcome, DestructionProposal,
    commit_destructions, expire_regeneration_shields, grant_regeneration_shield,
    prepare_destructions,
};
pub(crate) use draw_progress::drawn_card_matches;
pub use draw_progress::{
    DrawProgress, DrawResult, commit_draw_one, prepare_draw_one, validate_draw_continuation,
};
pub use history::event_at;
pub use library_disclosure::{
    ExileFace, FaceUpExileProof, LibraryRevealReceipt, face_up_exile_proof_matches,
    public_library_top_matches, publish_effect_discard, publish_face_up_exile,
    publish_selected_library_reveal, reveal_public_library_top, shuffle_library_for_effect,
    validate_held_public_library_reveal, validate_owner_library_shuffle,
};
pub use library_results::{
    CommittedLibraryAction, EntryRequirement, LibraryActionKind, move_zone_search_result,
    publish_library_result,
};
pub use life::{LifeBatch, LifeGainPlan, apply_life_batch, apply_life_gain};
pub(crate) use mana_production::mana_modes;
pub(crate) use mana_production::publish_resolution_mana_paid;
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
    AttackSubject, BoundMember, Cardinality, DrawFacts, DrawMode, InterveningCondition,
    SourceRoster, StepPlayer, SubjectRelation, Subscription, Timing, UsageLimit, ZoneDetails,
    ZoneTiming,
};
pub use tap::{CommittedTapCause, TapManaScope, commit_ordinary_tap, commit_ordinary_taps};
pub use triggers::{
    DelayClock, DelayedTriggerId, Trigger, TriggerId, TriggerOrder, TriggerProgress, TriggerSpec,
    advance_delays, next_triggers, order_triggers, schedule_trigger, validate_trigger_order,
};
pub use turn_occurrences::controller_created_token_this_turn;

pub use zone::{
    ConditionalEntryCounter, ZoneArrival, ZoneChoice, ZoneChoiceKind, ZoneContinuation,
    ZoneDeparture, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal, ZoneSelection,
    commit_zone_change, commit_zone_change_attached, commit_zone_change_with_demands,
    move_stack_spell_zone, move_zone, move_zone_attached, move_zone_for_cost, move_zones,
    prepare_zone_change, prepare_zone_with_options, publish_created_token_entries,
    publish_token_entries, publish_token_entry, publish_zone_change, resume_zone_change,
    validate_zone_continuation,
};
pub(crate) use zone::{
    ResolvedZoneMoves, commit_permitted_zone_change, commit_stack_spell_zone,
    validate_permitted_zone_arrival,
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
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
    },
    TriggeredManaProduced {
        seat: SeatId,
        producer: ObjectRef,
        provider: ObjectRef,
        ability: AbilityId,
        bundle: crate::game::artifacts::ManaBundle,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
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
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        snow: bool,
    },
    ResolutionManaPaid {
        stack: crate::game::state::StackId,
        payer: SeatId,
        spent: super::state::ManaPool,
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
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        kicker_paid: bool,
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
    TokensCreated {
        creator: SeatId,
        turn_sequence: u64,
        objects: Vec<ObjectRef>,
    },
    UpkeepAnchored {
        active: SeatId,
        timestamp: u64,
        previous: Option<EventId>,
        echo_eligible: Vec<ObjectRef>,
    },
    LibraryShuffled {
        owner: SeatId,
    },
    LibraryTopRevealed {
        owner: SeatId,
        object: ObjectRef,
        definition: crate::game::artifacts::CardId,
    },
    SelectedLibraryRevealed {
        owner: SeatId,
        contents: Vec<ExileFace>,
    },
    EffectDiscarded {
        actor: SeatId,
        owner: SeatId,
        members: Vec<EventId>,
    },
    FaceUpExiled {
        actor: SeatId,
        price: super::state::PermittedPlayPrice,
        issued_own_turn: u64,
        contents: Vec<ExileFace>,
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
    EntryLifePaid {
        seat: SeatId,
        amount: u32,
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
        #[serde(default, skip_serializing_if = "Option::is_none")]
        payment: Option<CounterPaymentCause>,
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
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        equipment: Vec<crate::game::attachments::AttachedCombatObserver>,
    },
    RegenerationShieldCreated {
        subject: ObjectRef,
        creator: SeatId,
        stack: crate::game::state::StackId,
        slot: u16,
        expires_in_turn: u64,
    },
    RegenerationApplied {
        subject: ObjectRef,
        shield: EventId,
        cause: DestructionCause,
        marked_damage: u32,
        deathtouch_damage: bool,
        removed_from_combat: bool,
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
    #[serde(default, skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    private_zone_links: std::collections::BTreeMap<EventId, departures::PrivateZoneLink>,
    #[serde(default, skip_serializing_if = "subscriptions::TriggerUsage::is_empty")]
    trigger_usage: subscriptions::TriggerUsage,
    #[serde(default, skip_serializing_if = "subscriptions::DrawHistory::is_empty")]
    draws: subscriptions::DrawHistory,
    #[serde(
        default,
        skip_serializing_if = "turn_occurrences::TurnOccurrences::is_empty"
    )]
    turn_occurrences: turn_occurrences::TurnOccurrences,
    damage: damage::ModifierState,
    #[serde(
        default,
        skip_serializing_if = "destruction_regeneration::RegenerationState::is_empty"
    )]
    regeneration: destruction_regeneration::RegenerationState,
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
        self.regeneration.validate(&self.journal)?;
        for (id, link) in &self.private_zone_links {
            if !history::event_at_rows(&self.journal, *id)
                .is_some_and(|event| link.validate_event(event))
            {
                return Err(EventError::Invalid(
                    "private movement has no sanitized committed event",
                ));
            }
        }
        self.departures
            .validate(&self.journal, &self.private_zone_links)?;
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
        self.draws.validate_turn(committed_turn)?;
        self.regeneration.validate_turn(committed_turn)
    }

    pub fn validate_catalog(&self, catalog: &Catalog) -> Result<(), EventError> {
        if catalog.schema_version() < 5 && !self.private_zone_links.is_empty() {
            return Err(EventError::Invalid(
                "private movement receipts require the V5 carrier",
            ));
        }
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

pub(crate) fn validate_turn_occurrences(state: &State) -> Result<(), EventError> {
    state.events.turn_occurrences.validate(state)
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
