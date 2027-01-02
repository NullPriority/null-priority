//! Extracted pure data types, rule modes, RNG, and leaf helpers for Null Priority game state.
//!
//! All modules require the `native-game` feature so `--no-default-features` compiles with
//! zero optional dependencies. The authoritative `State` container remains in
//! `np-rules-native` because hoisting its embedded subsystem state (`SchedulerState`,
//! `EventState`, `CombatState`, `TimedModifier`, `ControlEffect`, `DesignationState`,
//! `DungeonState`, `PlayPermissions`, `RulesProfile`) would exceed the 15,000-line
//! crate production budget.

#[cfg(feature = "native-game")]
pub use np_rule_kernel::priority;

#[cfg(feature = "native-game")]
pub mod archive;
#[cfg(feature = "native-game")]
pub mod core;
#[cfg(feature = "native-game")]
pub mod exile_links;
#[cfg(feature = "native-game")]
pub mod goad;
#[cfg(feature = "native-game")]
pub mod legacy;
#[cfg(feature = "native-game")]
pub mod legacy_stack;
#[cfg(feature = "native-game")]
pub mod library;
#[cfg(feature = "native-game")]
pub mod library_disclosure;
#[cfg(feature = "native-game")]
pub mod links;
#[cfg(feature = "native-game")]
pub mod mana;
#[cfg(feature = "native-game")]
pub mod object_forms;
#[cfg(feature = "native-game")]
pub mod objects;
#[cfg(feature = "native-game")]
pub mod player_counters;
#[cfg(feature = "native-game")]
pub mod preparation;
#[cfg(feature = "native-game")]
pub mod private_domains;
#[cfg(feature = "native-game")]
pub mod registration;
#[cfg(feature = "native-game")]
pub mod rng;
#[cfg(feature = "native-game")]
pub mod rule_modes;
#[cfg(feature = "native-game")]
pub mod upkeep_clock;

#[cfg(feature = "native-game")]
pub use crate::core::{
    AbilityId, AbilityResolutionEntry, AcquiredControlTurnCount, AttachmentEffect,
    AttachmentTarget, BestowForm, COMMANDER_DECK_SIZE, CardId, CommanderDesignationId,
    DistinctTriggerModeEntry, EmblemObject, FixtureCard, FixturePlayer, GameFormat, GameResult,
    HiddenInformationMode, ManaPool, ModeId, ObjectId, ObjectKind, ObjectRef, PhysicalCardId,
    PlayerSetup, SeatId, StackId, StateError, StockImportOrigin, TraceLevel,
    VERIFIED_STOCK_OPENING_SNAPSHOT_VERSION, Zone, commander_review, enabled, is_enabled,
    is_false, is_standard_seat_limit, is_zero_u8, standard_seat_limit, validate_emblems,
    zone_is_indexed, zone_is_public,
};
#[cfg(feature = "native-game")]
pub use crate::exile_links::{ChampionPairKey, ExileLink, ExileLinkLifetime};
#[cfg(feature = "native-game")]
pub use crate::goad::{GoadDesignation, GoadExpiry};
#[cfg(feature = "native-game")]
pub use crate::links::ObjectLki;
#[cfg(feature = "native-game")]
pub use crate::mana::{
    ManaClearBoundary, ManaConversionLot, ManaRetention, ManaSourceLot, RestrictedManaTiers,
    ReversibleManaStamp, SpentManaPortion,
};
#[cfg(feature = "native-game")]
pub use crate::object_forms::{
    CopiedTokenForm, FaceDownForm, FaceDownMetadata, FaceState, RoomDoor, RoomDoorTransition,
    SharedTypeDoors, SyntheticTokenForm,
};
#[cfg(feature = "native-game")]
pub use crate::objects::LibraryPosition;
#[cfg(feature = "native-game")]
pub use crate::player_counters::{PlayerCounterName, PlayerCounterTransition};
#[cfg(feature = "native-game")]
pub use crate::private_domains::{PreparedLibraryParcel, PrivateDomain, PrivateZoneScope};
#[cfg(feature = "native-game")]
pub use crate::registration::{
    MatchRegistration, OpeningCard, OrderedSeatSetup, RegisteredCopy, RegisteredSeatSetup,
};
#[cfg(feature = "native-game")]
pub use crate::rng::{RngState, StockOpeningProof};
#[cfg(feature = "native-game")]
pub use crate::rule_modes::{
    ControlHistoryMode, CounterTimestampSemantics, LibraryKnowledgeMode,
    PermanentEntryIdentityMode, StateRuleModes,
};
#[cfg(feature = "native-game")]
pub use crate::upkeep_clock::{UpkeepBoundary, UpkeepStamp};
