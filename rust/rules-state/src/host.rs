//! Host boundary for the small subset of state operations that delegate to
//! unextracted rules modules (`layers`, `combat`, `events`, `actions`,
//! `scheduler`, `effects`), plus pure read helpers over `np-rules-state-data`.

use std::collections::BTreeMap;

use np_game_types::error::StateError;
use np_game_types::identity::{CommanderDesignationId, EventId, ObjectRef, SeatId};
use np_game_types::object::Zone;
use np_rules_state_data::artifacts::{
    AbilityId, CardDefinition, CardFaceDefinition, CardLayout, Catalog, ManaCost, ObjectPredicate,
};
use np_rules_state_data::effects::ControlEffect;
use np_rules_state_data::events::departures::{DepartureReceipt, DepartureRow, PrivateZoneLink};
use np_rules_state_data::events::event_time_index::EventTimeIndex;
use np_rules_state_data::events::{Event, EventKind};
use np_rules_state_data::layers::{
    CharacteristicFacts, PermanentStatuses, PhasingRecord, SoulbondMember, SoulbondPair,
    SourceContinuityHistory, SourceContinuitySnapshot,
};
use np_rules_state_data::scheduler::{StackEntry, TurnEntryId, TurnState};
use np_rules_state_data::state::{
    Card, ConsumedPlayPermission, ExileLink, FaceState, LibraryPosition, ManaPool,
    PermittedPlayPrice, PlayPermissionDuration, State,
};
use np_rules_state_data::wire;

/// Exact-incarnation status change matching `rules-runtime::game::layers`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PermanentStatusChange {
    BecomeMonstrous(u32),
    BecomeRenowned,
    Harness,
    SetClassLevel { expected: Option<u8>, level: u8 },
    Unearth,
    BecomeSaddled,
    SolveCase,
}

pub trait PermanentStatusesExt: Sized {
    fn is_empty(&self) -> bool;
    fn validate(self) -> Result<(), wire::Error>;
    fn applying(self, change: PermanentStatusChange) -> Result<Self, wire::Error>;
}

impl PermanentStatusesExt for PermanentStatuses {
    fn is_empty(&self) -> bool {
        *self == Self::default()
    }
    fn validate(self) -> Result<(), wire::Error> {
        if self.class_level == Some(0) {
            return Err(wire::Error::new(
                wire::ErrorCode::InvalidState,
                "a current Class has a positive level",
            ));
        }
        Ok(())
    }
    fn applying(self, change: PermanentStatusChange) -> Result<Self, wire::Error> {
        self.validate()?;
        let mut next = self;
        match change {
            PermanentStatusChange::BecomeMonstrous(value) => {
                next.monstrous_value.get_or_insert(value);
            }
            PermanentStatusChange::BecomeRenowned => next.renowned = true,
            PermanentStatusChange::Harness => next.harnessed = true,
            PermanentStatusChange::SetClassLevel { expected, level } => {
                if level == 0 || self.class_level != expected {
                    return Err(wire::Error::new(
                        wire::ErrorCode::InvalidState,
                        "Class level change has a stale or invalid level",
                    ));
                }
                next.class_level = Some(level);
            }
            PermanentStatusChange::Unearth => next.unearthed = true,
            PermanentStatusChange::BecomeSaddled => next.saddled = true,
            PermanentStatusChange::SolveCase => next.case_solved = true,
        }
        Ok(next)
    }
}

/// Untap phasing transition update matching `rules-runtime::game::layers`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PhaseStatusUpdate {
    pub object: ObjectRef,
    pub expected: Option<PhasingRecord>,
    pub after: Option<PhasingRecord>,
    pub tap_on_return: bool,
}

/// Validated soulbond pair candidate matching `rules-runtime::game::layers`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedSoulbond {
    pub controller: SeatId,
    pub first: SoulbondMember,
    pub second: SoulbondMember,
}

pub trait SoulbondPairExt: Sized {
    fn partner(self, object: ObjectRef) -> Option<ObjectRef>;
    fn members(self) -> [SoulbondMember; 2];
}

impl SoulbondPairExt for SoulbondPair {
    fn partner(self, object: ObjectRef) -> Option<ObjectRef> {
        if object == self.first.object {
            Some(self.second.object)
        } else if object == self.second.object {
            Some(self.first.object)
        } else {
            None
        }
    }
    fn members(self) -> [SoulbondMember; 2] {
        [self.first, self.second]
    }
}

pub trait PhasingRecordExt: Sized {
    fn validate(self) -> Result<(), wire::Error>;
}

impl PhasingRecordExt for PhasingRecord {
    fn validate(self) -> Result<(), wire::Error> {
        let returns_on_untap = !matches!(
            self.return_rule,
            np_rules_state_data::layers::PhaseReturn::FollowHost
                | np_rules_state_data::layers::PhaseReturn::UntilSourceLeaves { .. }
        );
        if (self.return_rule == np_rules_state_data::layers::PhaseReturn::FollowHost
            && !matches!(
                self.remembered_attachment,
                Some(np_game_types::object::AttachmentTarget::Object(_))
            ))
            || (self.departed_ready && !returns_on_untap)
        {
            return Err(wire::Error::new(
                wire::ErrorCode::InvalidState,
                "phasing return record disagrees with its relation or lifetime",
            ));
        }
        Ok(())
    }
}

/// Verified face-up exile proof matching `rules-runtime::game::events`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FaceUpExileProof {
    event: EventId,
    actor: SeatId,
    price: PermittedPlayPrice,
    issued_own_turn: u64,
    duration: PlayPermissionDuration,
    issued_turn: Option<u64>,
    arrivals: Vec<ObjectRef>,
}

impl FaceUpExileProof {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        event: EventId,
        actor: SeatId,
        price: PermittedPlayPrice,
        issued_own_turn: u64,
        duration: PlayPermissionDuration,
        issued_turn: Option<u64>,
        arrivals: Vec<ObjectRef>,
    ) -> Self {
        Self { event, actor, price, issued_own_turn, duration, issued_turn, arrivals }
    }
    pub fn event(&self) -> EventId { self.event }
    pub fn actor(&self) -> SeatId { self.actor }
    pub fn arrivals(&self) -> &[ObjectRef] { &self.arrivals }
    pub fn price(&self) -> PermittedPlayPrice { self.price }
    pub fn issued_own_turn(&self) -> u64 { self.issued_own_turn }
    pub fn duration(&self) -> PlayPermissionDuration { self.duration }
    pub fn issued_turn(&self) -> Option<u64> { self.issued_turn }
}

/// Resolved zone-movement batch matching `rules-runtime::game::events`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedZoneMoves(pub Vec<ResolvedZoneMove>);

impl ResolvedZoneMoves {
    pub fn movements(&self) -> &[ResolvedZoneMove] {
        &self.0
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedZoneMove {
    pub reference: ObjectRef,
    pub origin: Zone,
    pub owner: SeatId,
    pub commander: Option<CommanderDesignationId>,
    pub destination: Zone,
    pub library_position: LibraryPosition,
    pub play_permission: Option<ConsumedPlayPermission>,
    pub resolving_exile_cast: bool,
    pub controller: Option<SeatId>,
}

impl ResolvedZoneMove {
    pub fn reference(&self) -> ObjectRef { self.reference }
    pub fn origin(&self) -> Zone { self.origin }
    pub fn owner(&self) -> SeatId { self.owner }
    pub fn commander(&self) -> Option<CommanderDesignationId> { self.commander }
    pub fn destination(&self) -> Zone { self.destination }
    pub fn library_position(&self) -> LibraryPosition { self.library_position }
    pub fn play_permission(&self) -> Option<&ConsumedPlayPermission> { self.play_permission.as_ref() }
    pub fn is_resolving_exile_cast(&self) -> bool { self.resolving_exile_cast }
    pub fn controller(&self) -> Option<SeatId> { self.controller }
}

/// Departed seat turn boundary matching `rules-runtime::game::scheduler`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DepartedTurnBoundary {
    pub owner: SeatId,
    pub turn_sequence: u64,
    pub event: EventId,
    pub extra: Option<TurnEntryId>,
}

impl DepartedTurnBoundary {
    pub fn owner(self) -> SeatId { self.owner }
    pub fn turn_sequence(self) -> u64 { self.turn_sequence }
    pub fn event(self) -> EventId { self.event }
    pub fn extra(self) -> Option<TurnEntryId> { self.extra }
}

/// Minimal live-face query needed by `object_forms`.
pub(crate) fn live_secondary_face<'a>(
    definition: &'a CardDefinition,
    card: &Card,
    has_siege_back_spell: bool,
) -> Option<&'a CardFaceDefinition> {
    let face_state = if card.flipped { FaceState::Back } else { card.face_state };
    if face_state != FaceState::Back || card.face_down {
        return None;
    }
    let active = match card.zone {
        Zone::Battlefield => matches!(
            definition.layout,
            CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
        ),
        Zone::Stack => definition.layout.allows_back_face_on_stack() || has_siege_back_spell,
        _ => false,
    };
    definition.secondary_face.as_ref().filter(|_| active)
}

/// Re-exported source continuity transition matching `rules-runtime::game::layers`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SourceTransition {
    ControlChanged,
    Tapped,
    Untapped,
    PhasedOut,
    PhasedIn,
}

/// Extension helpers over `SourceContinuityHistory` matching `rules-runtime`.
pub(crate) trait SourceContinuityHistoryExt: Sized {
    fn snapshot(self) -> SourceContinuitySnapshot;
    fn observed(self, transition: SourceTransition, timestamp: u64) -> Result<Self, StateError>;
    fn phase_continues(self, captured: SourceContinuitySnapshot) -> bool;
    fn control_continues(self, captured: SourceContinuitySnapshot) -> bool;
    fn tap_continues(self, captured: SourceContinuitySnapshot) -> bool;
}

impl SourceContinuityHistoryExt for SourceContinuityHistory {
    fn snapshot(self) -> SourceContinuitySnapshot {
        SourceContinuitySnapshot {
            control_epoch: self.control_epoch,
            untap_epoch: self.untap_epoch,
            phase_epoch: self.phase_epoch,
        }
    }
    fn observed(mut self, transition: SourceTransition, timestamp: u64) -> Result<Self, StateError> {
        let inc = |e: u64| e.checked_add(1).ok_or(StateError::Limit("source continuity epoch"));
        match transition {
            SourceTransition::ControlChanged => {
                self.control_epoch = inc(self.control_epoch)?;
                self.last_control_timestamp = timestamp;
            }
            SourceTransition::Tapped => self.last_tap_timestamp = timestamp,
            SourceTransition::Untapped => self.untap_epoch = inc(self.untap_epoch)?,
            SourceTransition::PhasedOut => self.phase_epoch = inc(self.phase_epoch)?,
            SourceTransition::PhasedIn => self.last_phase_in_timestamp = timestamp,
        }
        Ok(self)
    }
    fn phase_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_epoch == captured.phase_epoch
    }
    fn control_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_continues(captured) && self.control_epoch == captured.control_epoch
    }
    fn tap_continues(self, captured: SourceContinuitySnapshot) -> bool {
        self.phase_continues(captured) && self.untap_epoch == captured.untap_epoch
    }
}

/// Predicate matching context matching `rules-runtime::game::layers::MatchContext`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Detached append-only event journal storage owned by `StateTransaction`.
#[derive(Clone, Debug, Default)]
pub struct TransactionJournal {
    pub rows: Vec<Event>,
    pub time: Option<EventTimeIndex>,
    pub private_zone_links: BTreeMap<EventId, PrivateZoneLink>,
}

impl TransactionJournal {
    pub fn len(&self) -> usize {
        self.rows.len()
    }
    pub fn is_empty(&self) -> bool {
        self.rows.is_empty()
    }
    pub fn truncate(&mut self, len: usize) {
        let new_tail = if len == 0 {
            None
        } else {
            self.rows.get(len - 1).map(|row| row.id)
        };
        self.rows.truncate(len);
        if let Some(time) = &mut self.time {
            let kept = new_tail.map_or(0, |tail| {
                time.segments.partition_point(|seg| seg.first <= tail)
            });
            time.segments.truncate(kept);
        }
        if let Some(tail) = new_tail {
            self.private_zone_links.retain(|id, _| *id <= tail);
        } else {
            self.private_zone_links.clear();
        }
    }
}

/// Pending counter-amount change matching `rules-runtime::game::events`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CounterAmountUpdate {
    pub object: ObjectRef,
    pub counter: np_rules_state_data::artifacts::CounterKind,
    pub before: u32,
    pub after: u32,
}

pub(crate) fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let events = event_journal(state);
    &events[events.partition_point(|event| event.id <= cursor)..]
}

pub(crate) fn ring_is_empty(ring: &np_rules_state_data::effects::tempt::RingState) -> bool {
    ring.temptation_count == 0 && ring.bearer.is_none() && ring.bearer_control_since.is_none()
}

pub(crate) fn dungeon_is_empty(d: &np_rules_state_data::effects::dungeon::DungeonState) -> bool {
    d.initiative.is_none() && d.journeys.is_empty()
}

pub(crate) fn dungeon_prune_empty(d: &mut np_rules_state_data::effects::dungeon::DungeonState) {
    d.journeys.retain(|_, j| {
        j.active.is_some() || j.completed > 0 || !j.completed_by_dungeon.is_empty()
    });
}

pub(crate) fn spell_name_ledger_with_cast_history()
-> np_rules_state_data::effects::spell_names::SpellNameLedger {
    np_rules_state_data::effects::spell_names::SpellNameLedger {
        known: BTreeMap::new(),
        pending: BTreeMap::new(),
        casts: Some(np_rules_state_data::effects::spell_names::CastNameHistory::default()),
        designations: BTreeMap::new(),
    }
}

/// Pure helpers over `State.events` and `State.scheduler`.
pub(crate) fn event_journal(state: &State) -> &[Event] {
    &state.events.journal
}

pub(crate) fn event_tail(state: &State) -> EventId {
    state
        .events
        .journal
        .last()
        .map_or(state.events.prefix_through, |e| e.id)
}

pub(crate) fn event_at(state: &State, id: EventId) -> Option<&Event> {
    let rows = &state.events.journal;
    let first = rows.first()?.id;
    if first.0 == 0 {
        return None;
    }
    let offset = usize::try_from(id.0.checked_sub(first.0)?).ok()?;
    let event = rows.get(offset)?;
    (event.id == id).then_some(event)
}

pub(crate) fn has_event_time(state: &State) -> bool {
    state.events.event_time.is_some()
}

pub(crate) fn event_time_turn_sequence(state: &State, event: EventId) -> Option<u64> {
    event_at(state, event)?;
    let index = state.events.event_time.as_ref()?;
    let count = index.segments.partition_point(|seg| seg.first <= event);
    count
        .checked_sub(1)
        .map(|i| index.segments[i].time.turn_sequence)
}

pub(crate) fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
    state.events.departures.0.iter().find_map(|row| match row {
        DepartureRow::Committed(r) if r.before.object == reference => Some(r),
        _ => None,
    })
}

pub(crate) fn scheduler_turn(state: &State) -> &TurnState {
    &state.scheduler.turn
}

pub(crate) fn scheduler_stack(state: &State) -> &[StackEntry] {
    &state.scheduler.stack
}

pub(crate) fn take_transaction_journal(state: &mut State) -> TransactionJournal {
    TransactionJournal {
        rows: std::mem::take(&mut state.events.journal),
        time: state.events.event_time.take(),
        private_zone_links: std::mem::take(&mut state.events.private_zone_links),
    }
}

pub(crate) fn install_transaction_journal(state: &mut State, journal: TransactionJournal) {
    state.events.journal = journal.rows;
    state.events.event_time = journal.time;
    state.events.private_zone_links = journal.private_zone_links;
}

/// Callback contract implemented by `np-rules-native` for the handful of state
/// operations that cross into `layers`, `combat`, `events`, `actions`,
/// `scheduler`, or `effects`.
pub trait StateHost {
    // -- scheduler --
    fn decision_owner(&self, state: &State) -> Option<SeatId>;
    fn decision_kind(&self, state: &State) -> Option<wire::DecisionKind>;
    fn has_departed_turn_visit_after(&self, state: &State, owner: SeatId, created: EventId) -> bool;
    fn validates_foreign_resolution_cast(&self, state: &State, catalog: &Catalog, reference: ObjectRef, controller: SeatId) -> bool;

    // -- layers --
    fn attached_goaders(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Vec<SeatId>, wire::Error>;
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, wire::Error>;
    fn matches_predicate(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, ctx: MatchContext) -> bool;
    fn has_granted_enchant_creature(&self, state: &State, reference: ObjectRef) -> bool;
    fn expire_tapped_source_modifiers(&self, state: &mut State, reference: ObjectRef);
    fn expire_bound_land_source(&self, state: &mut State, reference: ObjectRef, for_zone_change: bool);
    fn validate_layers_journal(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn prepare_soulbond(&self, state: &State, catalog: &Catalog, first: ObjectRef, second: ObjectRef, controller: SeatId) -> Result<PreparedSoulbond, wire::Error>;
    fn expired_soulbond_pairs(&self, state: &State, catalog: &Catalog) -> Result<Vec<SoulbondPair>, wire::Error>;
    fn validate_soulbond_book(&self, state: &State, catalog: &Catalog) -> Result<(), wire::Error>;

    // -- combat --
    fn begin_combat(&self, state: &mut State);
    fn validate_removal_from_combat(&self, state: &State, reference: ObjectRef) -> Result<(), StateError>;
    fn remove_from_combat(&self, state: &mut State, reference: ObjectRef) -> Result<(), wire::Error>;

    // -- events --
    fn normalize_legacy_departures(&self, state: &mut State) -> Result<(), StateError>;
    fn install_verified_event_prefix(&self, state: &mut State, through: EventId) -> Result<(), StateError>;
    fn validate_events_for_state(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_player_speed_designations(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_initiative_history(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn public_library_top_matches(&self, state: &State, event: EventId, owner: SeatId, occurrence: ObjectRef) -> bool;
    fn mana_bundle_before(
        &self,
        state: &State,
        id: EventId,
        skip: Option<EventId>,
        produced: [u32; 6],
    ) -> [u32; 6];
    fn exact_mana_cost_payment(&self, spent: &ManaPool, price: &ManaCost) -> bool;
    fn historical_battlefield_control(&self, state: &State, event: EventId, permanent: ObjectRef, controller: SeatId) -> bool;
    fn enchantment_return_authorized(&self, state: &State, catalog: &Catalog, cause: Option<EventId>, death: EventId, graveyard: ObjectRef) -> bool;

    // -- actions --
    fn uses_native_mana_receipts(&self, state: &State) -> bool;
    fn disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost>;
    fn disguise_arrival(&self, state: &State, reference: ObjectRef) -> Option<EventId>;
    fn is_disguised_spell(&self, entry: &StackEntry) -> bool;
    fn validate_disguise_turn_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        event: EventId,
        permanent: ObjectRef,
        controller: SeatId,
        facts: &CharacteristicFacts,
        spent: &ManaPool,
    ) -> bool;
    fn validate_disguise_reveals(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_hand_special_exiles(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_action_histories(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;

    // -- effects --
    fn validate_designations(&self, state: &State) -> Result<(), StateError>;
    fn validate_dungeon_state(&self, state: &State) -> Result<(), StateError>;
    fn validate_dungeon_rooms_history(&self, catalog: &Catalog, state: &State) -> Result<(), StateError>;
    fn validate_spell_name_ledger(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_effect_histories(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_control_journal(&self, state: &State, catalog: &Catalog) -> Result<(), StateError>;
    fn is_attached_source_control(&self, effect: &ControlEffect) -> bool;
    fn synchronize_control_effects(&self, state: &mut State) -> Result<(), StateError>;
    fn valid_cipher_encoding(&self, state: &State, catalog: &Catalog, link: ExileLink) -> bool;
    fn controller_at_payment(&self, state: &State, event: EventId, source: ObjectRef) -> Option<SeatId>;
    fn is_printed_case(&self, definition: &CardDefinition) -> bool;
    fn has_siege_back_spell(&self, definition: &CardDefinition) -> bool;
    fn face_up_exile_proof_matches_timing(
        &self,
        state: &State,
        event: EventId,
        actor: SeatId,
        object: ObjectRef,
        price: PermittedPlayPrice,
        issued_own_turn: u64,
        duration: PlayPermissionDuration,
        issued_turn: Option<u64>,
    ) -> bool;
    fn ability_is_used_in_legacy_event(&self, _event: &EventKind, _ability: &AbilityId) -> bool {
        false
    }
}

/// Minimal micro-extension traits mirroring `np-rules-native` helpers over `np-rules-state-data`.
pub(crate) trait CharacteristicFactsExt {
    fn has_type(&self, card_type: np_rules_state_data::artifacts::CardType) -> bool;
}
impl CharacteristicFactsExt for CharacteristicFacts {
    fn has_type(&self, card_type: np_rules_state_data::artifacts::CardType) -> bool {
        self.types.contains(&card_type)
    }
}
pub(crate) trait ZoneDepartureExt {
    fn is_physical_card(&self) -> bool;
}
impl ZoneDepartureExt for np_rules_state_data::events::ZoneDeparture {
    fn is_physical_card(&self) -> bool {
        self.physical.is_some()
    }
}
pub(crate) trait DepartureReceiptExt {
    fn effective(&self) -> Option<&CharacteristicFacts>;
}
impl DepartureReceiptExt for DepartureReceipt {
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
}
pub(crate) trait ZoneDetailsExt {
    fn matches_participants_if_known(&self, owner: SeatId, controller: SeatId) -> bool;
}
impl ZoneDetailsExt for np_rules_state_data::events::ZoneDetails {
    fn matches_participants_if_known(&self, owner: SeatId, controller: SeatId) -> bool {
        self.participants.is_none_or(|r| r.owner == owner && r.controller == controller)
    }
}
pub(crate) trait TimedModifierExt {
    fn overrides_copiable_values_on(&self, object: ObjectRef) -> bool;
}
impl TimedModifierExt for np_rules_state_data::layers::TimedModifier {
    fn overrides_copiable_values_on(&self, object: ObjectRef) -> bool {
        self.target == object && self.copy_values.is_some()
    }
}

#[cfg(test)]
pub(crate) struct StubHost;

#[cfg(test)]
impl StateHost for StubHost {
    fn decision_owner(&self, _: &State) -> Option<SeatId> { None }
    fn decision_kind(&self, _: &State) -> Option<wire::DecisionKind> { None }
    fn has_departed_turn_visit_after(&self, _: &State, _: SeatId, _: EventId) -> bool { false }
    fn validates_foreign_resolution_cast(&self, _: &State, _: &Catalog, _: ObjectRef, _: SeatId) -> bool { false }
    fn attached_goaders(&self, _: &State, _: &Catalog, _: ObjectRef) -> Result<Vec<SeatId>, wire::Error> { Ok(Vec::new()) }
    fn current_characteristics(&self, _: &State, _: &Catalog, _: ObjectRef) -> Result<Option<CharacteristicFacts>, wire::Error> { Ok(None) }
    fn matches_predicate(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, _ctx: MatchContext) -> bool {
        (predicate.zones.is_empty() || predicate.zones.contains(&facts.zone))
            && (predicate.types_any.is_empty() || predicate.types_any.iter().any(|t| facts.types.contains(t)))
    }
    fn has_granted_enchant_creature(&self, _: &State, _: ObjectRef) -> bool { false }
    fn expire_tapped_source_modifiers(&self, _: &mut State, _: ObjectRef) {}
    fn expire_bound_land_source(&self, _: &mut State, _: ObjectRef, _: bool) {}
    fn validate_layers_journal(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn prepare_soulbond(&self, _: &State, _: &Catalog, _: ObjectRef, _: ObjectRef, _: SeatId) -> Result<PreparedSoulbond, wire::Error> {
        Err(wire::Error::new(wire::ErrorCode::InvalidState, "StubHost"))
    }
    fn expired_soulbond_pairs(&self, _: &State, _: &Catalog) -> Result<Vec<SoulbondPair>, wire::Error> { Ok(Vec::new()) }
    fn validate_soulbond_book(&self, _: &State, _: &Catalog) -> Result<(), wire::Error> { Ok(()) }
    fn begin_combat(&self, _: &mut State) {}
    fn validate_removal_from_combat(&self, _: &State, _: ObjectRef) -> Result<(), StateError> { Ok(()) }
    fn remove_from_combat(&self, _: &mut State, _: ObjectRef) -> Result<(), wire::Error> { Ok(()) }
    fn normalize_legacy_departures(&self, _: &mut State) -> Result<(), StateError> { Ok(()) }
    fn install_verified_event_prefix(&self, _: &mut State, _: EventId) -> Result<(), StateError> { Ok(()) }
    fn validate_events_for_state(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_player_speed_designations(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_initiative_history(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn public_library_top_matches(&self, _: &State, _: EventId, _: SeatId, _: ObjectRef) -> bool { false }
    fn mana_bundle_before(&self, _: &State, _: EventId, _: Option<EventId>, p: [u32; 6]) -> [u32; 6] { p }
    fn exact_mana_cost_payment(&self, _: &ManaPool, _: &ManaCost) -> bool { false }
    fn historical_battlefield_control(&self, _: &State, _: EventId, _: ObjectRef, _: SeatId) -> bool { false }
    fn enchantment_return_authorized(&self, _: &State, _: &Catalog, _: Option<EventId>, _: EventId, _: ObjectRef) -> bool { false }
    fn uses_native_mana_receipts(&self, _: &State) -> bool { false }
    fn disguise_turn_price(&self, _: &CardDefinition) -> Option<ManaCost> { None }
    fn disguise_arrival(&self, _: &State, _: ObjectRef) -> Option<EventId> { None }
    fn is_disguised_spell(&self, _: &StackEntry) -> bool { false }
    fn validate_disguise_turn_receipt(&self, _: &State, _: &Catalog, _: EventId, _: ObjectRef, _: SeatId, _: &CharacteristicFacts, _: &ManaPool) -> bool { false }
    fn validate_disguise_reveals(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_hand_special_exiles(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_action_histories(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_designations(&self, _: &State) -> Result<(), StateError> { Ok(()) }
    fn validate_dungeon_state(&self, _: &State) -> Result<(), StateError> { Ok(()) }
    fn validate_dungeon_rooms_history(&self, _: &Catalog, _: &State) -> Result<(), StateError> { Ok(()) }
    fn validate_spell_name_ledger(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_effect_histories(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn validate_control_journal(&self, _: &State, _: &Catalog) -> Result<(), StateError> { Ok(()) }
    fn is_attached_source_control(&self, _: &ControlEffect) -> bool { false }
    fn synchronize_control_effects(&self, _: &mut State) -> Result<(), StateError> { Ok(()) }
    fn valid_cipher_encoding(&self, _: &State, _: &Catalog, _: ExileLink) -> bool { false }
    fn controller_at_payment(&self, _: &State, _: EventId, _: ObjectRef) -> Option<SeatId> { None }
    fn is_printed_case(&self, _: &CardDefinition) -> bool { false }
    fn has_siege_back_spell(&self, _: &CardDefinition) -> bool { false }
    fn face_up_exile_proof_matches_timing(&self, _: &State, _: EventId, _: SeatId, _: ObjectRef, _: PermittedPlayPrice, _: u64, _: PlayPermissionDuration, _: Option<u64>) -> bool { false }
}
