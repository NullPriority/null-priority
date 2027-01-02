#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Cumulative upkeep, echo, conditional counter, cipher, designations,
//! day/night, dungeon, tempt, throne, commander, siege, and keyword mechanic
//! effect handlers extracted from `rules-runtime/src/game/effects/`.

#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
mod event_reads;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub use host::{
    ActiveAbilities, AttachmentLink, ChildAuthority, ChildRequest, EffectsRulesHost, MatchContext,
    ReadStage, ResolutionManaRequest, ResolutionPaymentAnswer,
};
#[cfg(all(test, feature = "native-game"))]
mod test_host;

#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::{
    ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, EffectResultReceipt,
    InstructionFrame, PendingInstruction,
};

#[cfg(feature = "native-game")]
pub mod attack_milestone;
#[cfg(feature = "native-game")]
pub mod cipher;
#[cfg(feature = "native-game")]
pub mod conditional_counter;
#[cfg(feature = "native-game")]
pub mod cumulative_upkeep;
#[cfg(feature = "native-game")]
pub mod day_night;
#[cfg(feature = "native-game")]
pub mod designations;
#[cfg(feature = "native-game")]
pub mod dungeon;
#[cfg(feature = "native-game")]
pub mod echo;
#[cfg(feature = "native-game")]
pub mod intrinsic;
#[cfg(feature = "native-game")]
pub mod lone_blocker;
#[cfg(feature = "native-game")]
pub mod opening_hand_reveal;
#[cfg(feature = "native-game")]
pub mod own_commander;
#[cfg(feature = "native-game")]
pub mod player_hit;
#[cfg(feature = "native-game")]
pub mod spell_gift;
#[cfg(feature = "native-game")]
pub mod temporary_activation;
#[cfg(feature = "native-game")]
pub mod tempt;
#[cfg(feature = "native-game")]
pub mod throne;
#[cfg(feature = "native-game")]
pub mod venture_limits;
#[cfg(feature = "native-game")]
pub mod venture_wizard;

#[cfg(feature = "native-game")]
pub use self::cipher::{CopyRequestExt, EncodeMoveExt, EncodeRequestExt};
#[cfg(feature = "native-game")]
pub use self::cumulative_upkeep::{LifeRequestExt, ObjectRequestExt, RequestExt4};
#[cfg(feature = "native-game")]
pub use self::designations::{DayNightDesignationExt, DesignationStateExt};
#[cfg(feature = "native-game")]
pub use self::dungeon::{
    DungeonJourneyExt, DungeonStateExt, DungeonVisitExt, RequestExt6, VentureRoomRequestExt,
};
#[cfg(feature = "native-game")]
pub use self::own_commander::{OwnedCommanderManaValueRequestExt, ReturnOwnCommanderRequestExt};
#[cfg(feature = "native-game")]
pub use self::tempt::{RingBearerRequestExt, RingStateExt};
#[cfg(feature = "native-game")]
pub use self::throne::ThroneRequestExt;
#[cfg(feature = "native-game")]
pub use self::venture_wizard::WizardOfferExt;

#[cfg(feature = "native-game")]
use np_card_program::artifacts::instruction_path::InstructionPath;
#[cfg(feature = "native-game")]
use np_rules_state_data::events::EventId;
#[cfg(feature = "native-game")]
use np_rules_state_data::scheduler::StackEntry;
#[cfg(feature = "native-game")]
use np_rules_state_data::state::SeatId;
#[cfg(feature = "native-game")]
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext};

#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

#[cfg(feature = "native-game")]
pub use np_card_program::admission::invalid_artifact;

#[cfg(feature = "native-game")]
pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

#[cfg(feature = "native-game")]
pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

#[cfg(feature = "native-game")]
pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

#[cfg(feature = "native-game")]
pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

#[cfg(feature = "native-game")]
pub fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> EffectProgress {
    let actor = entry.object.controller;
    let effect = EffectContinuation {
        frame: entry.into(),
        pending,
        branch: None,
        instruction_path: None,
        approved: None,
    };
    EffectProgress::Pending(EffectDecision {
        actor,
        continuation: effect,
    })
}

#[cfg(feature = "native-game")]
pub fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

#[cfg(feature = "native-game")]
pub fn path(entry: &StackEntry) -> Option<InstructionPath> {
    InstructionPath::flat(entry.instruction)
}

#[cfg(feature = "native-game")]
pub mod path {
    use np_card_program::artifacts::instruction_path::InstructionPath;
    use np_card_program::artifacts::Operation;
    use np_rules_state_data::artifacts::Catalog;
    use np_rules_state_data::scheduler::StackEntry;
    use np_rules_state_data::wire::Error;

    pub(crate) fn operation_at<'a>(
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        let ability_id = entry
            .object
            .program
            .ability
            .as_deref()
            .ok_or_else(|| crate::invalid_state("instruction path has no ability"))?;
        let ability = catalog
            .ability(ability_id)
            .ok_or_else(|| crate::invalid_state("instruction path ability missing"))?;
        ability
            .instructions
            .get(path.root())
            .ok_or_else(|| crate::invalid_state("instruction path out of bounds"))
    }
}
