#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Zone results, committed sacrifice, linked exile, graveyard return, death returns/combat,
//! tomb, reanimation, champion, exploit, airbend, and option-choice effect handlers extracted
//! from `rules-runtime/src/game/effects/`.

#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(all(test, feature = "native-game"))]
mod test_host;

#[cfg(feature = "native-game")]
pub use compat::{
    EffectDecision, EffectProgress, InstructionOutcome, MatchContext,
};
#[cfg(feature = "native-game")]
pub use host::{
    AdmittedInstruction, AuraEntry, AuraEntryFailure, AuraEntryProgress, AuraPlacement,
    CharacteristicRead, CounterDestination, CounterDirection, DamageDraft, DamageProgress,
    DepartureDemand, DrawMode, DrawProgress, DrawResult, DungeonId, DungeonRoomRef,
    EffectsZonesHost, FaceUpExileProof, LifeBatch, LifeChangeResolution, LifeGainPlan,
    ManaRecipient, PreparedAuraAttachment, PreparedCanonicalEffect, PreparedCounters,
    ProtectionSource, ResolvedCounterLeg, TargetContext, ZoneDraft, ZoneProgress,
};

#[cfg(feature = "native-game")]
pub mod airbend;
#[cfg(feature = "native-game")]
pub mod champion;
#[cfg(feature = "native-game")]
pub mod choose_graveyard_return;
#[cfg(feature = "native-game")]
pub mod choose_mana;
#[cfg(feature = "native-game")]
pub mod choose_option;
#[cfg(feature = "native-game")]
pub mod committed_sacrifice;
#[cfg(feature = "native-game")]
pub mod conditional_destruction;
#[cfg(feature = "native-game")]
pub mod conditional_zone_moves;
#[cfg(feature = "native-game")]
pub mod death_combat;
#[cfg(feature = "native-game")]
pub mod death_returns;
#[cfg(feature = "native-game")]
pub mod exploit;
#[cfg(feature = "native-game")]
pub mod linked_exile;
#[cfg(feature = "native-game")]
pub mod public_object_choice;
#[cfg(feature = "native-game")]
pub mod put_graveyard_targets_in_library;
#[cfg(feature = "native-game")]
pub mod reanimation;
#[cfg(feature = "native-game")]
pub mod reanimation_riders;
#[cfg(feature = "native-game")]
pub mod return_random_gy;
#[cfg(feature = "native-game")]
pub mod tomb;
#[cfg(feature = "native-game")]
pub mod zone_results;

#[cfg(feature = "native-game")]
pub use self::champion::ChampionRequestExt;
#[cfg(feature = "native-game")]
pub use self::choose_graveyard_return::{
    ChooseGraveyardReturnRequestExt, ChooseOpponentRequestExt,
};
#[cfg(feature = "native-game")]
pub use self::choose_mana::ChooseManaRequestExt;
#[cfg(feature = "native-game")]
pub use self::choose_option::ChooseOptionRequestExt;
#[cfg(feature = "native-game")]
pub use self::committed_sacrifice::{CommittedSacrificePendingExt, SacrificeChoiceExt};
#[cfg(feature = "native-game")]
pub use self::death_returns::AuraReturnExt;
#[cfg(feature = "native-game")]
pub use self::exploit::ExploitRequestExt;
#[cfg(feature = "native-game")]
pub use self::put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoiceExt;
#[cfg(feature = "native-game")]
pub use self::reanimation_riders::ArrivalKeywordChoiceExt;
#[cfg(feature = "native-game")]
pub use self::tomb::TombRequestExt;
