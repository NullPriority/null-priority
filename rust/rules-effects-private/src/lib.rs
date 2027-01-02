#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Private selection, search/partition/named/departed, reveal-hand/until/exile
//! effect handlers extracted from `rules-runtime/src/game/effects/`.

#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(all(test, feature = "native-game"))]
mod test_host;

#[cfg(feature = "native-game")]
pub use host::{
    CommittedLibraryAction, CounterDirection, CounterProgress, DamageDraftHandle,
    DamageProgress, DepartureDemand, EffectDecision, EffectProgress, EffectsPrivateHost,
    EventTimeStamp, GoadBatchResult, InstructionOutcome, LibraryProgress, LibrarySearchDecision,
    LifeBatch, LifeGainPlan, MatchContext, ResolutionPaymentAnswer, ResolvedCounterLeg,
    StaticPermissionSource, ZoneDraftHandle, ZoneProgress,
};

#[cfg(feature = "native-game")]
pub mod private_selection;
#[cfg(feature = "native-game")]
pub mod reveal_colored_hand;
#[cfg(feature = "native-game")]
pub mod reveal_until;
#[cfg(feature = "native-game")]
pub mod revealed_exile;
#[cfg(feature = "native-game")]
pub mod search_departed_name;
#[cfg(feature = "native-game")]
pub mod search_named;
#[cfg(feature = "native-game")]
pub mod search_partition;

// Re-export state-data DTOs and local extension traits matching `rules-runtime/src/game/effects.rs`.
#[cfg(feature = "native-game")]
pub use self::private_selection::PrivateOperand;
#[cfg(feature = "native-game")]
pub use self::private_selection::{
    ApnapChoice, ApnapChoiceExt, ApnapMove, ApnapMoveExt, ApnapStep, AuthorizedApnapPrompt,
    AuthorizedPrivatePrompt, HandInspectionMoveExt, HandInspectionRequestExt, PrivateChoice,
    PrivateChoiceExt, PrivateChoiceExt2, PrivateMove, PrivateMoveExt, PrivateOperandExt,
    RevealedHandExt, TargetLibraryInspectionMoveExt, TargetLibraryInspectionRequestExt,
    hand_redraw_player,
};
#[cfg(feature = "native-game")]
pub use self::reveal_colored_hand::{
    RevealColoredHandChoice, RevealColoredHandChoiceExt, damage_proposal, execute_followup,
    scaled_disclosure_amount,
};
#[cfg(feature = "native-game")]
pub use self::reveal_until::{
    PrefixPlan, REVEAL_UNTIL_BOTTOM, REVEAL_UNTIL_GRAVEYARD, decode_remainder_order, prefix_plan,
    resolve_prefix,
};
#[cfg(feature = "native-game")]
pub use self::search_departed_name::{
    Movement as SearchDepartedMovement, Request as SearchDepartedRequest, RequestExt7,
};
#[cfg(feature = "native-game")]
pub use self::search_named::{SearchNamedProgress, SearchNamedRequest, SearchNamedRequestExt};
#[cfg(feature = "native-game")]
pub use self::search_partition::{
    Partitioned as SearchPartitionPartitioned, Phase as SearchPartitionPhase,
    Presentation as SearchPartitionPresentation, PresentationExt,
    Request as SearchPartitionRequest, RequestExt8, Revealed as SearchPartitionRevealed,
};
