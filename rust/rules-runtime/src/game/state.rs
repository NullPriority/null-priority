//! Thin forwarding shim wiring `np-rules-state` into `np-rules-native`.

pub mod archive;
pub mod exile_links;
pub mod goad;
pub mod legacy;
pub mod legacy_stack;
pub mod links;
pub mod player_counters;
pub mod private_domains;
pub(crate) mod runtime_host;
#[cfg(test)]
mod tests;

use std::collections::BTreeSet;
use runtime_host::RuntimeStateHost;
use serde::{Deserialize, Serialize};

use crate::game::{
    artifacts::{
        AbilityId, CardDefinition, CardId, CardPrinting, CardType, Catalog,
        CommanderPairingKind, CommanderPermission, ManaColor, ManaCost, ManaSpendRestriction,
        ObjectPredicate, RegisteredDeck,
        instruction::{TemporaryCastTimingScope, TokenCopyException},
    },
    combat::CombatState,
    effects::spell_names::SpellNameLedger,
    events::{Event, EventId},
    layers::{PermanentStatusChange, PermanentStatuses, PhaseStatusUpdate, PhasingRecord, PreparedSoulbond, SoulbondPair, SourceContinuityHistory},
    rules_profile::RulesProfile,
    scheduler::SchedulerState,
};
use np_game_state::{
    library::{ExplorePeek, LibrarySearchReceipt},
    mana::RestrictedManaTiers,
    object_forms::FaceDownMetadata,
    registration::OpeningCard,
};
use np_rules_state::host::DepartedTurnBoundary;
use np_rules_state::{PreparedPlayPermission, ZoneArrival, ZoneMoveAuthority};
use np_rules_state::legacy::LegacyPriorityCandidate;
use np_rules_state_data::state::play_permissions::{
    ExileDesignation, GraveyardCastDesignation, GraveyardCastKind, Permission,
    ResolutionFreeCast, ResolutionGraveyardCast, ResolvedNextSpellCostGrant,
    TemporaryCastTimingGrant,
};
pub use np_game_types::object::{AttachmentEffect, AttachmentTarget};

pub use legacy::LegacyPriorityAuthorityExt;

// Pure types, constants, functions, and zero-host ext traits re-exported directly:
pub use np_rules_state::{
    AbilityResolutionEntry, AcquiredControlTurnCount, BestowForm, COMMANDER_DECK_SIZE, Card,
    CardExt, CardLegacyExt, CardObjectsExt, ChampionPairKey, CommanderDesignationId,
    ConsumedPlayPermission, ConsumedPlayPermissionExt, ControlHistoryMode, CopiedTokenForm,
    CounterTimestampSemantics, DeckSetup, DistinctTriggerModeEntry, EmblemObject,
    ExileDesignationKind, ExileDesignationKindExt, ExileLink, ExileLinkLifetime, FaceDownForm,
    FaceState, Fixture, FixtureCard, FixturePlayer, GameConfig, GameConfigExt,
    GameConfigRegistrationExt, GameFormat, GameResult, GoadDesignation, GoadExpiry,
    GraveyardCastKindExt, HiddenInformationMode, LibraryKnowledgeMode, LibraryPosition,
    ManaClearBoundary, ManaConversionLot, ManaPool, ManaRetention, ManaSourceLot, ObjectId,
    ObjectKind, ObjectLki, ObjectRef, OrderedMatchSetup, OrderedSeatSetup,
    PermanentEntryIdentityMode, PermittedPlayPrice, PhysicalCardId, PlayPermissionDuration,
    PlayPermissionDurationExt, PlayPermissionId, PlayPermissionView, Player, PlayerCounterName,
    PlayerCounterTransition, PlayerCountersExt, PlayerExt, PlayerSetup, PlayerUpkeepClockExt,
    PrivateDomain, PrivateZoneScope, RegisteredCopy, RegisteredMatchSetup, RegisteredSeatSetup,
    ReversibleManaStamp, RoomDoor, RoomDoorTransition, SeatId, SharedTypeDoors, SiegeMode,
    SnapshotTimeline, SpentManaPortion, StackId, State, StateCountersExt, StateCountersExt2,
    StateEntryDesignationExt, StateError, StateExileLinksPureExt, StateGoadPureExt, StateLibraryDisclosurePureExt, StateLibraryPureExt, StateLinksPureExt, StateManaPureExt, StateObjectFormsPureExt, StateObjectsPureExt, StatePlayPermissionsPureExt, StatePlayerCountersExt, StatePreparationExt,
    StatePrivateDomainsExt, StatePureExt, StateRegistrationPureExt, StateRngExt, StateRuleModes, StateTransactionExt, StateUpkeepClockExt,
    StockImportOrigin, StockOpeningProof, SyntheticTokenForm, TemporaryCastTimingGrantExt,
    TraceLevel, UntapSourceLock, UpkeepBoundary, UpkeepStamp,
    VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION, Zone, commander_review, enabled, is_enabled,
    is_false, is_standard_seat_limit, is_zero_u8, resolve_ordered_setup, standard_seat_limit,
    validate_emblems, zone_is_indexed, zone_is_public,
};

pub use np_rules_state::host::{FaceUpExileProof, ResolvedZoneMove, ResolvedZoneMoves};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct Snapshot(np_rules_state::Snapshot);

impl Snapshot {
    pub fn timeline_anchor(&self) -> SnapshotTimeline {
        self.0.timeline_anchor(&RuntimeStateHost)
    }

    pub fn state(&self) -> &State {
        self.0.state()
    }

    pub fn restore(self, catalog: &crate::game::artifacts::Catalog) -> Result<State, StateError> {
        self.0.restore(&RuntimeStateHost, catalog)
    }

    pub fn restore_with_stock_anchor(
        self,
        catalog: &crate::game::artifacts::Catalog,
        anchor: &State,
    ) -> Result<State, StateError> {
        self.0
            .restore_with_stock_anchor(&RuntimeStateHost, catalog, anchor)
    }
}

pub trait StateExt: np_rules_state::StatePureExt {
    fn new(catalog: &Catalog, setup: DeckSetup) -> Result<Self, StateError>;
    fn from_fixture(catalog: &Catalog, fixture: Fixture) -> Result<Self, StateError>;
    fn validate_designations(&self) -> Result<(), StateError>;
    fn validate_dungeon_state(&self) -> Result<(), StateError>;
    fn snapshot(&self, catalog_fingerprint: &str) -> Snapshot;
    fn into_snapshot(self, catalog_fingerprint: &str) -> Snapshot;
    fn eliminate_many(&mut self, seats: &[SeatId]) -> Result<Vec<(ObjectRef, ObjectRef)>, StateError>;
    fn set_mana(&mut self, seat: SeatId, mana: ManaPool) -> Result<(), StateError>;
}

impl StateExt for State {
    fn new(catalog: &Catalog, setup: DeckSetup) -> Result<Self, StateError> {
        <State as np_rules_state::StateExt>::new(&RuntimeStateHost, catalog, setup)
    }
    fn from_fixture(catalog: &Catalog, fixture: Fixture) -> Result<Self, StateError> {
        <State as np_rules_state::StateExt>::from_fixture(&RuntimeStateHost, catalog, fixture)
    }
    fn validate_designations(&self) -> Result<(), StateError> {
        <State as np_rules_state::StateExt>::validate_designations(&self, &RuntimeStateHost)
    }
    fn validate_dungeon_state(&self) -> Result<(), StateError> {
        <State as np_rules_state::StateExt>::validate_dungeon_state(&self, &RuntimeStateHost)
    }
    fn snapshot(&self, catalog_fingerprint: &str) -> Snapshot {
        Snapshot(<State as np_rules_state::StateExt>::snapshot(&self, catalog_fingerprint))
    }
    fn into_snapshot(self, catalog_fingerprint: &str) -> Snapshot {
        Snapshot(<State as np_rules_state::StateExt>::into_snapshot(self, catalog_fingerprint))
    }
    fn eliminate_many(&mut self, seats: &[SeatId]) -> Result<Vec<(ObjectRef, ObjectRef)>, StateError> {
        <State as np_rules_state::StateExt>::eliminate_many(self, &RuntimeStateHost, seats)
    }
    fn set_mana(&mut self, seat: SeatId, mana: ManaPool) -> Result<(), StateError> {
        <State as np_rules_state::StateExt>::set_mana(self, &RuntimeStateHost, seat, mana)
    }
}

pub trait StateExileLinksExt: np_rules_state::StateExileLinksPureExt {
    fn validate_exile_links(&self, catalog: &Catalog) -> Result<(), StateError>;
}

impl StateExileLinksExt for State {
    fn validate_exile_links(&self, catalog: &Catalog) -> Result<(), StateError> {
        <State as np_rules_state::StateExileLinksExt>::validate_exile_links(&self, &RuntimeStateHost, catalog)
    }
}

pub trait StateGoadExt: np_rules_state::StateGoadPureExt {
    fn attached_goaders_with_read(state: &State, catalog: &np_rules_state_data::artifacts::Catalog, card: &np_rules_state::Card) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error>;
    fn attached_goaders(&self, catalog: &np_rules_state_data::artifacts::Catalog, object: ObjectRef) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error>;
    fn is_goaded_including_attached(&self, catalog: &np_rules_state_data::artifacts::Catalog, object: ObjectRef) -> Result<bool, np_rules_state_data::wire::Error>;
    fn validate_goad_designations(&self, card: &np_rules_state::Card) -> Result<(), StateError>;
    fn goad_expiry_is_current(&self, entry: GoadDesignation) -> bool;
}

impl StateGoadExt for State {
    fn attached_goaders_with_read(state: &State, catalog: &np_rules_state_data::artifacts::Catalog, card: &np_rules_state::Card) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error> {
        <State as np_rules_state::StateGoadExt>::attached_goaders_with_read(&RuntimeStateHost, state, catalog, card)
    }
    fn attached_goaders(&self, catalog: &np_rules_state_data::artifacts::Catalog, object: ObjectRef) -> Result<Vec<SeatId>, np_rules_state_data::wire::Error> {
        <State as np_rules_state::StateGoadExt>::attached_goaders(&self, &RuntimeStateHost, catalog, object)
    }
    fn is_goaded_including_attached(&self, catalog: &np_rules_state_data::artifacts::Catalog, object: ObjectRef) -> Result<bool, np_rules_state_data::wire::Error> {
        <State as np_rules_state::StateGoadExt>::is_goaded_including_attached(&self, &RuntimeStateHost, catalog, object)
    }
    fn validate_goad_designations(&self, card: &np_rules_state::Card) -> Result<(), StateError> {
        <State as np_rules_state::StateGoadExt>::validate_goad_designations(&self, &RuntimeStateHost, card)
    }
    fn goad_expiry_is_current(&self, entry: GoadDesignation) -> bool {
        <State as np_rules_state::StateGoadExt>::goad_expiry_is_current(&self, &RuntimeStateHost, entry)
    }
}

pub trait StateLegacyExt: Sized {
    fn from_verified_stock_priority(catalog: &Catalog, candidate: LegacyPriorityCandidate, profile: RulesProfile, origin: StockImportOrigin) -> Result<Self, StateError>;
}

impl StateLegacyExt for State {
    fn from_verified_stock_priority(catalog: &Catalog, candidate: LegacyPriorityCandidate, profile: RulesProfile, origin: StockImportOrigin) -> Result<Self, StateError> {
        <State as np_rules_state::StateLegacyExt>::from_verified_stock_priority(&RuntimeStateHost, catalog, candidate, profile, origin)
    }
}

pub trait StateLibraryExt: np_rules_state::StateLibraryPureExt {
    fn surveil_top(&mut self, owner: SeatId, requested: usize, original_top: &[ObjectRef], keep_top: &[ObjectRef], to_graveyard: &[ObjectRef]) -> Result<Vec<ObjectRef>, StateError>;
    fn mill_top(&mut self, owner: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError>;
}

impl StateLibraryExt for State {
    fn surveil_top(&mut self, owner: SeatId, requested: usize, original_top: &[ObjectRef], keep_top: &[ObjectRef], to_graveyard: &[ObjectRef]) -> Result<Vec<ObjectRef>, StateError> {
        <State as np_rules_state::StateLibraryExt>::surveil_top(self, &RuntimeStateHost, owner, requested, original_top, keep_top, to_graveyard)
    }
    fn mill_top(&mut self, owner: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError> {
        <State as np_rules_state::StateLibraryExt>::mill_top(self, &RuntimeStateHost, owner, count)
    }
}

pub trait StateLibraryDisclosureExt: np_rules_state::StateLibraryDisclosurePureExt {
    fn reveal_exact_library_top(&mut self, owner: SeatId, occurrence: ObjectRef, event: EventId) -> Result<(), StateError>;
    fn validate_library_top_disclosures(&self) -> Result<(), StateError>;
}

impl StateLibraryDisclosureExt for State {
    fn reveal_exact_library_top(&mut self, owner: SeatId, occurrence: ObjectRef, event: EventId) -> Result<(), StateError> {
        <State as np_rules_state::StateLibraryDisclosureExt>::reveal_exact_library_top(self, &RuntimeStateHost, owner, occurrence, event)
    }
    fn validate_library_top_disclosures(&self) -> Result<(), StateError> {
        <State as np_rules_state::StateLibraryDisclosureExt>::validate_library_top_disclosures(&self, &RuntimeStateHost)
    }
}

pub trait StateLinksExt: np_rules_state::StateLinksPureExt {
    fn attach_to_object(&mut self, source: ObjectRef, target: ObjectRef) -> Result<(), StateError>;
    fn attach_to_object_with_effect(&mut self, source: ObjectRef, target: ObjectRef, effect: Option<np_rules_state::AttachmentEffect>) -> Result<(), StateError>;
    fn attach_to_player(&mut self, catalog: &Catalog, source: ObjectRef, target: SeatId) -> Result<(), StateError>;
    fn detach(&mut self, reference: ObjectRef) -> Result<Option<AttachmentTarget>, StateError>;
    fn sync_control_effects_on_link_change(&mut self) -> Result<(), StateError>;
}

impl StateLinksExt for State {
    fn attach_to_object(&mut self, source: ObjectRef, target: ObjectRef) -> Result<(), StateError> {
        <State as np_rules_state::StateLinksExt>::attach_to_object(self, &RuntimeStateHost, source, target)
    }
    fn attach_to_object_with_effect(&mut self, source: ObjectRef, target: ObjectRef, effect: Option<np_rules_state::AttachmentEffect>) -> Result<(), StateError> {
        <State as np_rules_state::StateLinksExt>::attach_to_object_with_effect(self, &RuntimeStateHost, source, target, effect)
    }
    fn attach_to_player(&mut self, catalog: &Catalog, source: ObjectRef, target: SeatId) -> Result<(), StateError> {
        <State as np_rules_state::StateLinksExt>::attach_to_player(self, &RuntimeStateHost, catalog, source, target)
    }
    fn detach(&mut self, reference: ObjectRef) -> Result<Option<AttachmentTarget>, StateError> {
        <State as np_rules_state::StateLinksExt>::detach(self, &RuntimeStateHost, reference)
    }
    fn sync_control_effects_on_link_change(&mut self) -> Result<(), StateError> {
        <State as np_rules_state::StateLinksExt>::sync_control_effects_on_link_change(self, &RuntimeStateHost)
    }
}

pub trait StateManaExt: np_rules_state::StateManaPureExt {
    fn eligible_restricted_mana(&self, seat: SeatId, permits: &dyn Fn(&ManaSpendRestriction) -> bool,) -> Result<(ManaPool, ManaPool), StateError>;
    fn spend_mana(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool) -> Result<(), StateError>;
    fn spend_mana_with_receipt(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool) -> Result<Vec<SpentManaPortion>, StateError>;
    fn snow_pool(&self, seat: SeatId, allow_creature_only: bool) -> Result<ManaPool, StateError>;
    fn snow_tiers(&self, seat: SeatId) -> Result<(ManaPool, ManaPool), StateError>;
    fn spend_mana_with_snow(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool) -> Result<(), StateError>;
    fn spend_mana_with_snow_receipt(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool) -> Result<Vec<SpentManaPortion>, StateError>;
    fn debit_mana(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool, collect_portions: bool, permits: &dyn Fn(&ManaSpendRestriction) -> bool,) -> Result<Vec<SpentManaPortion>, StateError>;
    fn commit_mana_production(&mut self, seat: SeatId, paid_tap: Option<ObjectRef>, additions: &[ManaSourceLot]) -> Result<(), StateError>;
    fn bind_mana_production_events(&mut self, seat: SeatId, first_new_lot: usize, events: &[EventId]) -> Result<(), StateError>;
    fn mana_production_matches(&self, seat: SeatId, lot: &ManaSourceLot, id: EventId, full: bool) -> bool;
    fn undo_reversible_mana(&mut self, seat: SeatId, source: ObjectRef, expected: &ReversibleManaStamp) -> Result<ManaPool, StateError>;
    fn validate_mana_lots(&self, catalog: &Catalog) -> Result<(), StateError>;
}

impl StateManaExt for State {
    fn eligible_restricted_mana(&self, seat: SeatId, permits: &dyn Fn(&ManaSpendRestriction) -> bool,) -> Result<(ManaPool, ManaPool), StateError> {
        <State as np_rules_state::StateManaExt>::eligible_restricted_mana(&self, &RuntimeStateHost, seat, permits)
    }
    fn spend_mana(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool) -> Result<(), StateError> {
        <State as np_rules_state::StateManaExt>::spend_mana(self, &RuntimeStateHost, seat, total, creature_only)
    }
    fn spend_mana_with_receipt(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool) -> Result<Vec<SpentManaPortion>, StateError> {
        <State as np_rules_state::StateManaExt>::spend_mana_with_receipt(self, &RuntimeStateHost, seat, total, creature_only)
    }
    fn snow_pool(&self, seat: SeatId, allow_creature_only: bool) -> Result<ManaPool, StateError> {
        <State as np_rules_state::StateManaExt>::snow_pool(&self, &RuntimeStateHost, seat, allow_creature_only)
    }
    fn snow_tiers(&self, seat: SeatId) -> Result<(ManaPool, ManaPool), StateError> {
        <State as np_rules_state::StateManaExt>::snow_tiers(&self, &RuntimeStateHost, seat)
    }
    fn spend_mana_with_snow(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool) -> Result<(), StateError> {
        <State as np_rules_state::StateManaExt>::spend_mana_with_snow(self, &RuntimeStateHost, seat, total, creature_only, snow_unrestricted, snow_creature_only)
    }
    fn spend_mana_with_snow_receipt(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool) -> Result<Vec<SpentManaPortion>, StateError> {
        <State as np_rules_state::StateManaExt>::spend_mana_with_snow_receipt(self, &RuntimeStateHost, seat, total, creature_only, snow_unrestricted, snow_creature_only)
    }
    fn debit_mana(&mut self, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool, collect_portions: bool, permits: &dyn Fn(&ManaSpendRestriction) -> bool,) -> Result<Vec<SpentManaPortion>, StateError> {
        <State as np_rules_state::StateManaExt>::debit_mana(self, &RuntimeStateHost, seat, total, creature_only, snow_unrestricted, snow_creature_only, collect_portions, permits)
    }
    fn commit_mana_production(&mut self, seat: SeatId, paid_tap: Option<ObjectRef>, additions: &[ManaSourceLot]) -> Result<(), StateError> {
        <State as np_rules_state::StateManaExt>::commit_mana_production(self, &RuntimeStateHost, seat, paid_tap, additions)
    }
    fn bind_mana_production_events(&mut self, seat: SeatId, first_new_lot: usize, events: &[EventId]) -> Result<(), StateError> {
        <State as np_rules_state::StateManaExt>::bind_mana_production_events(self, &RuntimeStateHost, seat, first_new_lot, events)
    }
    fn mana_production_matches(&self, seat: SeatId, lot: &ManaSourceLot, id: EventId, full: bool) -> bool {
        <State as np_rules_state::StateManaExt>::mana_production_matches(&self, &RuntimeStateHost, seat, lot, id, full)
    }
    fn undo_reversible_mana(&mut self, seat: SeatId, source: ObjectRef, expected: &ReversibleManaStamp) -> Result<ManaPool, StateError> {
        <State as np_rules_state::StateManaExt>::undo_reversible_mana(self, &RuntimeStateHost, seat, source, expected)
    }
    fn validate_mana_lots(&self, catalog: &Catalog) -> Result<(), StateError> {
        <State as np_rules_state::StateManaExt>::validate_mana_lots(&self, &RuntimeStateHost, catalog)
    }
}

pub trait StateObjectFormsExt: np_rules_state::StateObjectFormsPureExt {
    fn commit_permanent_status_change(&mut self, object: ObjectRef, change: PermanentStatusChange) -> Result<PermanentStatuses, StateError>;
    fn commit_soulbond(&mut self, catalog: &Catalog, prepared: PreparedSoulbond) -> Result<SoulbondPair, StateError>;
    fn reconcile_soulbond(&mut self, catalog: &Catalog) -> Result<Vec<SoulbondPair>, StateError>;
    fn validate_retained_soulbond(&self, catalog: &Catalog) -> Result<(), StateError>;
    fn apply_phase_status_updates(&mut self, updates: &[PhaseStatusUpdate]) -> Result<(), StateError>;
    fn flip_permanent(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<bool, StateError>;
    fn transform_object(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<FaceState, StateError>;
    fn transform_cohort(&mut self, catalog: &Catalog, members: &[ObjectRef]) -> Result<(), StateError>;
    fn transform_object_if_untransformed_since(&mut self, catalog: &Catalog, occurrence: ObjectRef, ability_timestamp: u64) -> Result<Option<FaceState>, StateError>;
    fn install_declared_back_face(&mut self, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> Result<(), StateError>;
    fn validate_face_state(&self, catalog: &Catalog, card: &Card) -> Result<(), StateError>;
    fn create_copy_of_object(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, zone: Zone, tapped: bool, additional_type: Option<CardType>) -> Result<ObjectRef, StateError>;
    fn turn_face_down_face_up(&mut self, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef, metadata: Option<&FaceDownMetadata>) -> Result<FaceDownForm, StateError>;
    fn face_up_special_action_price(&self, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost>;
    fn turn_disguise_face_up(&mut self, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Result<(), np_rules_state_data::wire::Error>;
    fn manifest_turn_price(&self, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost>;
    fn turn_manifest_face_up(&mut self, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef) -> Result<(), StateError>;
    fn validate_manifest_turns(&self, catalog: &Catalog) -> Result<(), StateError>;
    fn validate_face_down_form(&self, catalog: &Catalog, card: &Card) -> Result<(), StateError>;
}

impl StateObjectFormsExt for State {
    fn commit_permanent_status_change(&mut self, object: ObjectRef, change: PermanentStatusChange) -> Result<PermanentStatuses, StateError> {
        let mapped = match change {
            PermanentStatusChange::BecomeMonstrous(v) => np_rules_state::host::PermanentStatusChange::BecomeMonstrous(v),
            PermanentStatusChange::BecomeRenowned => np_rules_state::host::PermanentStatusChange::BecomeRenowned,
            PermanentStatusChange::Harness => np_rules_state::host::PermanentStatusChange::Harness,
            PermanentStatusChange::SetClassLevel { expected, level } => np_rules_state::host::PermanentStatusChange::SetClassLevel { expected, level },
            PermanentStatusChange::Unearth => np_rules_state::host::PermanentStatusChange::Unearth,
            PermanentStatusChange::BecomeSaddled => np_rules_state::host::PermanentStatusChange::BecomeSaddled,
            PermanentStatusChange::SolveCase => np_rules_state::host::PermanentStatusChange::SolveCase,
        };
        <State as np_rules_state::StateObjectFormsExt>::commit_permanent_status_change(self, object, mapped)
    }
    fn commit_soulbond(&mut self, catalog: &Catalog, prepared: PreparedSoulbond) -> Result<SoulbondPair, StateError> {
        let mapped = np_rules_state::host::PreparedSoulbond {
            controller: prepared.controller,
            first: prepared.first,
            second: prepared.second,
        };
        <State as np_rules_state::StateObjectFormsExt>::commit_soulbond(self, &RuntimeStateHost, catalog, mapped)
    }
    fn reconcile_soulbond(&mut self, catalog: &Catalog) -> Result<Vec<SoulbondPair>, StateError> {
        <State as np_rules_state::StateObjectFormsExt>::reconcile_soulbond(self, &RuntimeStateHost, catalog)
    }
    fn validate_retained_soulbond(&self, catalog: &Catalog) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::validate_retained_soulbond(&self, &RuntimeStateHost, catalog)
    }
    fn apply_phase_status_updates(&mut self, updates: &[PhaseStatusUpdate]) -> Result<(), StateError> {
        let mapped: Vec<np_rules_state::host::PhaseStatusUpdate> = updates
            .iter()
            .map(|u| np_rules_state::host::PhaseStatusUpdate {
                object: u.object,
                expected: u.expected,
                after: u.after,
                tap_on_return: u.tap_on_return,
            })
            .collect();
        <State as np_rules_state::StateObjectFormsExt>::apply_phase_status_updates(self, &RuntimeStateHost, &mapped)
    }
    fn flip_permanent(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<bool, StateError> {
        <State as np_rules_state::StateObjectFormsExt>::flip_permanent(self, &RuntimeStateHost, catalog, occurrence)
    }
    fn transform_object(&mut self, catalog: &Catalog, occurrence: ObjectRef) -> Result<FaceState, StateError> {
        <State as np_rules_state::StateObjectFormsExt>::transform_object(self, &RuntimeStateHost, catalog, occurrence)
    }
    fn transform_cohort(&mut self, catalog: &Catalog, members: &[ObjectRef]) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::transform_cohort(self, &RuntimeStateHost, catalog, members)
    }
    fn transform_object_if_untransformed_since(&mut self, catalog: &Catalog, occurrence: ObjectRef, ability_timestamp: u64) -> Result<Option<FaceState>, StateError> {
        <State as np_rules_state::StateObjectFormsExt>::transform_object_if_untransformed_since(self, &RuntimeStateHost, catalog, occurrence, ability_timestamp)
    }
    fn install_declared_back_face(&mut self, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::install_declared_back_face(self, &RuntimeStateHost, catalog, arrival, destination)
    }
    fn validate_face_state(&self, catalog: &Catalog, card: &Card) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::validate_face_state(&self, &RuntimeStateHost, catalog, card)
    }
    fn create_copy_of_object(&mut self, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, zone: Zone, tapped: bool, additional_type: Option<CardType>) -> Result<ObjectRef, StateError> {
        <State as np_rules_state::StateObjectFormsExt>::create_copy_of_object(self, &RuntimeStateHost, catalog, owner, controller, source, zone, tapped, additional_type)
    }
    fn turn_face_down_face_up(&mut self, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef, metadata: Option<&FaceDownMetadata>) -> Result<FaceDownForm, StateError> {
        <State as np_rules_state::StateObjectFormsExt>::turn_face_down_face_up(self, &RuntimeStateHost, catalog, actor, occurrence, metadata)
    }
    fn face_up_special_action_price(&self, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost> {
        <State as np_rules_state::StateObjectFormsExt>::face_up_special_action_price(&self, &RuntimeStateHost, catalog, actor, reference)
    }
    fn turn_disguise_face_up(&mut self, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Result<(), np_rules_state_data::wire::Error> {
        <State as np_rules_state::StateObjectFormsExt>::turn_disguise_face_up(self, &RuntimeStateHost, catalog, actor, reference)
    }
    fn manifest_turn_price(&self, catalog: &Catalog, actor: SeatId, reference: ObjectRef) -> Option<ManaCost> {
        <State as np_rules_state::StateObjectFormsExt>::manifest_turn_price(&self, &RuntimeStateHost, catalog, actor, reference)
    }
    fn turn_manifest_face_up(&mut self, catalog: &Catalog, actor: SeatId, occurrence: ObjectRef) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::turn_manifest_face_up(self, &RuntimeStateHost, catalog, actor, occurrence)
    }
    fn validate_manifest_turns(&self, catalog: &Catalog) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::validate_manifest_turns(&self, &RuntimeStateHost, catalog)
    }
    fn validate_face_down_form(&self, catalog: &Catalog, card: &Card) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectFormsExt>::validate_face_down_form(&self, &RuntimeStateHost, catalog, card)
    }
}

pub trait StateObjectsExt: np_rules_state::StateObjectsPureExt {
    fn move_object(&mut self, reference: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<ObjectRef, StateError>;
    fn move_object_with_library_position(&mut self, reference: ObjectRef, destination: Zone, controller: Option<SeatId>, library_position: LibraryPosition) -> Result<ObjectRef, StateError>;
    fn commit_resolved_zone_moves(&mut self, resolved: &np_rules_state::host::ResolvedZoneMoves) -> Result<Vec<ObjectRef>, StateError>;
    fn plan_zone_move(&self, reference: ObjectRef, destination: Zone, controller: Option<SeatId>, commander_replacement_resolved: bool, authority: ZoneMoveAuthority<'_>, library_position: LibraryPosition) -> Result<Option<ZoneArrival>, StateError>;
    fn commit_zone_plans(&mut self, plans: Vec<(ObjectRef, Option<ZoneArrival>)>, below_current_library_top: bool) -> Result<Vec<ObjectRef>, StateError>;
    fn apply_zone_move(&mut self, plan: ZoneArrival) -> ObjectRef;
    fn change_control(&mut self, reference: ObjectRef, controller: SeatId) -> Result<(), StateError>;
    fn set_tapped(&mut self, reference: ObjectRef, tapped: bool) -> Result<(), StateError>;
    fn draw(&mut self, seat: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError>;
    fn bottom_hand(&mut self, seat: SeatId, objects: &[ObjectRef]) -> Result<(), StateError>;
    fn return_hand_to_library(&mut self, seat: SeatId) -> Result<(), StateError>;
    fn plan_hand_to_library(&self, seat: SeatId, objects: impl IntoIterator<Item = ObjectRef>) -> Result<Vec<(ObjectRef, Option<ZoneArrival>)>, StateError>;
    fn validate(&self, catalog: &Catalog) -> Result<(), StateError>;
}

impl StateObjectsExt for State {
    fn move_object(&mut self, reference: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<ObjectRef, StateError> {
        <State as np_rules_state::StateObjectsExt>::move_object(self, &RuntimeStateHost, reference, destination, controller)
    }
    fn move_object_with_library_position(&mut self, reference: ObjectRef, destination: Zone, controller: Option<SeatId>, library_position: LibraryPosition) -> Result<ObjectRef, StateError> {
        <State as np_rules_state::StateObjectsExt>::move_object_with_library_position(self, &RuntimeStateHost, reference, destination, controller, library_position)
    }
    fn commit_resolved_zone_moves(&mut self, resolved: &np_rules_state::host::ResolvedZoneMoves) -> Result<Vec<ObjectRef>, StateError> {
        <State as np_rules_state::StateObjectsExt>::commit_resolved_zone_moves(self, &RuntimeStateHost, resolved)
    }
    fn plan_zone_move(&self, reference: ObjectRef, destination: Zone, controller: Option<SeatId>, commander_replacement_resolved: bool, authority: ZoneMoveAuthority<'_>, library_position: LibraryPosition) -> Result<Option<ZoneArrival>, StateError> {
        <State as np_rules_state::StateObjectsExt>::plan_zone_move(&self, &RuntimeStateHost, reference, destination, controller, commander_replacement_resolved, authority, library_position)
    }
    fn commit_zone_plans(&mut self, plans: Vec<(ObjectRef, Option<ZoneArrival>)>, below_current_library_top: bool) -> Result<Vec<ObjectRef>, StateError> {
        <State as np_rules_state::StateObjectsExt>::commit_zone_plans(self, &RuntimeStateHost, plans, below_current_library_top)
    }
    fn apply_zone_move(&mut self, plan: ZoneArrival) -> ObjectRef {
        <State as np_rules_state::StateObjectsExt>::apply_zone_move(self, &RuntimeStateHost, plan)
    }
    fn change_control(&mut self, reference: ObjectRef, controller: SeatId) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectsExt>::change_control(self, &RuntimeStateHost, reference, controller)
    }
    fn set_tapped(&mut self, reference: ObjectRef, tapped: bool) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectsExt>::set_tapped(self, &RuntimeStateHost, reference, tapped)
    }
    fn draw(&mut self, seat: SeatId, count: usize) -> Result<Vec<ObjectRef>, StateError> {
        <State as np_rules_state::StateObjectsExt>::draw(self, &RuntimeStateHost, seat, count)
    }
    fn bottom_hand(&mut self, seat: SeatId, objects: &[ObjectRef]) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectsExt>::bottom_hand(self, &RuntimeStateHost, seat, objects)
    }
    fn return_hand_to_library(&mut self, seat: SeatId) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectsExt>::return_hand_to_library(self, &RuntimeStateHost, seat)
    }
    fn plan_hand_to_library(&self, seat: SeatId, objects: impl IntoIterator<Item = ObjectRef>) -> Result<Vec<(ObjectRef, Option<ZoneArrival>)>, StateError> {
        <State as np_rules_state::StateObjectsExt>::plan_hand_to_library(&self, &RuntimeStateHost, seat, objects)
    }
    fn validate(&self, catalog: &Catalog) -> Result<(), StateError> {
        <State as np_rules_state::StateObjectsExt>::validate(&self, &RuntimeStateHost, catalog)
    }
}

pub trait StatePlayPermissionsExt: np_rules_state::StatePlayPermissionsPureExt {
    fn bank_play_permissions(&mut self, proof: &FaceUpExileProof) -> Result<Vec<PlayPermissionId>, StateError>;
    fn valid_play_permission_departure(&self, receipt: &ConsumedPlayPermission) -> bool;
    fn play_permission_consumed(&self, receipt: &ConsumedPlayPermission) -> bool;
    fn validate_stack_play_permissions(&self, catalog: &Catalog) -> Result<(), StateError>;
    fn next_spell_cost_reduction(&self, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts, face_down: bool) -> i64;
    fn has_next_spell_free_cast(&self, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts) -> bool;
    fn consume_next_spell_cost_grants(&mut self, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts, face_down: bool, used_free_cast: bool) ;
    fn validate_play_permissions(&self) -> Result<(), StateError>;
}

impl StatePlayPermissionsExt for State {
    fn bank_play_permissions(&mut self, proof: &FaceUpExileProof) -> Result<Vec<PlayPermissionId>, StateError> {
        <State as np_rules_state::StatePlayPermissionsExt>::bank_play_permissions(self, &RuntimeStateHost, proof)
    }
    fn valid_play_permission_departure(&self, receipt: &ConsumedPlayPermission) -> bool {
        <State as np_rules_state::StatePlayPermissionsExt>::valid_play_permission_departure(&self, &RuntimeStateHost, receipt)
    }
    fn play_permission_consumed(&self, receipt: &ConsumedPlayPermission) -> bool {
        <State as np_rules_state::StatePlayPermissionsExt>::play_permission_consumed(&self, &RuntimeStateHost, receipt)
    }
    fn validate_stack_play_permissions(&self, catalog: &Catalog) -> Result<(), StateError> {
        <State as np_rules_state::StatePlayPermissionsExt>::validate_stack_play_permissions(&self, &RuntimeStateHost, catalog)
    }
    fn next_spell_cost_reduction(&self, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts, face_down: bool) -> i64 {
        <State as np_rules_state::StatePlayPermissionsExt>::next_spell_cost_reduction(&self, &RuntimeStateHost, actor, facts, face_down)
    }
    fn has_next_spell_free_cast(&self, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts) -> bool {
        <State as np_rules_state::StatePlayPermissionsExt>::has_next_spell_free_cast(&self, &RuntimeStateHost, actor, facts)
    }
    fn consume_next_spell_cost_grants(&mut self, actor: SeatId, facts: &np_rules_state_data::layers::CharacteristicFacts, face_down: bool, used_free_cast: bool)  {
        <State as np_rules_state::StatePlayPermissionsExt>::consume_next_spell_cost_grants(self, &RuntimeStateHost, actor, facts, face_down, used_free_cast)
    }
    fn validate_play_permissions(&self) -> Result<(), StateError> {
        <State as np_rules_state::StatePlayPermissionsExt>::validate_play_permissions(&self, &RuntimeStateHost)
    }
}

pub trait StateRegistrationExt: np_rules_state::StateRegistrationPureExt {
    fn new_registered(catalog: &Catalog, setup: RegisteredMatchSetup) -> Result<Self, StateError>;
    fn new_verified_stock_registered(catalog: &Catalog, setup: RegisteredMatchSetup, origin: StockImportOrigin, proof: StockOpeningProof) -> Result<Self, StateError>;
    fn build_registered(catalog: &Catalog, setup: RegisteredMatchSetup, stock: Option<(StockImportOrigin, StockOpeningProof)>) -> Result<Self, StateError>;
}

impl StateRegistrationExt for State {
    fn new_registered(catalog: &Catalog, setup: RegisteredMatchSetup) -> Result<Self, StateError> {
        <State as np_rules_state::StateRegistrationExt>::new_registered(&RuntimeStateHost, catalog, setup)
    }
    fn new_verified_stock_registered(catalog: &Catalog, setup: RegisteredMatchSetup, origin: StockImportOrigin, proof: StockOpeningProof) -> Result<Self, StateError> {
        <State as np_rules_state::StateRegistrationExt>::new_verified_stock_registered(&RuntimeStateHost, catalog, setup, origin, proof)
    }
    fn build_registered(catalog: &Catalog, setup: RegisteredMatchSetup, stock: Option<(StockImportOrigin, StockOpeningProof)>) -> Result<Self, StateError> {
        <State as np_rules_state::StateRegistrationExt>::build_registered(&RuntimeStateHost, catalog, setup, stock)
    }
}
