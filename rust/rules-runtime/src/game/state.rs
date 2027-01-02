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


np_rules_host_effects_board::define_state_shims!();
