#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Library, piles, discover, exile-top, parley, clash, kinship, draws, and
//! discard effect handlers extracted from `rules-runtime/src/game/effects/`.

#[cfg(all(test, feature = "native-game"))]
mod test_host;
#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub use host::{
    AdmittedInstruction, CommittedLibraryAction, CounterDirection, CounterDraft, DamageDraft,
    DamageProgress, DepartureDemand, DrawMode, DrawProgress, DrawReplacementOutcome,
    DrawReplacementSpec, DrawResult, DrawWithReplacementResult, EffectDecision, EffectProgress,
    EffectsLibraryHost, EntryRequirement, ExilePlayProof, InstructionOutcome, LifeBatch,
    LifeGainPlan, MatchContext, PaymentQuote, PrefixPlan, PreparedCanonicalEffect,
    ResolvedCounterLeg, ZoneDraft, ZoneProgress,
};

#[cfg(feature = "native-game")]
pub mod clash;
#[cfg(feature = "native-game")]
pub mod discard_draw_up_to;
#[cfg(feature = "native-game")]
pub mod discard_hands;
#[cfg(feature = "native-game")]
pub mod discover;
#[cfg(feature = "native-game")]
pub mod draws;
#[cfg(feature = "native-game")]
pub mod exile_top_choose;
#[cfg(feature = "native-game")]
pub mod kinship;
#[cfg(feature = "native-game")]
pub mod library;
#[cfg(feature = "native-game")]
pub mod library_piles;
#[cfg(feature = "native-game")]
pub mod move_library;
#[cfg(feature = "native-game")]
pub mod parley;
#[cfg(feature = "native-game")]
pub mod result_draws;
#[cfg(feature = "native-game")]
pub mod seat_draw_offer;

#[cfg(feature = "native-game")]
pub use self::clash::RequestExt2;
#[cfg(feature = "native-game")]
pub use self::discard_draw_up_to::DiscardDrawUpToChoiceExt;
#[cfg(feature = "native-game")]
pub use self::discard_hands::{DiscardHandsMoveExt, RequestExt5};
#[cfg(feature = "native-game")]
pub use self::draws::DrawHoldExt;
#[cfg(feature = "native-game")]
pub use self::exile_top_choose::ChooseExiledForPlayRequestExt;
#[cfg(feature = "native-game")]
pub use self::library_piles::{PileRequestExt, RoundExt, WindowExt};

#[cfg(feature = "native-game")]
pub use self::compat::{
    completed, effect_error, invalid_state, pending_effect,
};

#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::clash::{Phase as ClashPhase, Request as ClashRequest};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::discard_draw_up_to::DiscardDrawUpToChoice;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::discard_hands::optional::{
    Choices as OptionalRedrawChoices, Request as OptionalRedrawRequest,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::discard_hands::DiscardHandsMove;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::discover::{
    DiscoverMove, DiscoverRequest, Move as DiscoverMoveStep,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::draws::{DrawAttempt, DrawHold};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::exile_top_choose::ChooseExiledForPlayRequest;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::library::LibraryRequest;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::library_piles::{PileRequest, Round, Window};
