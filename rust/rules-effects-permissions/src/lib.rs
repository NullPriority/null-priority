#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Cast/action/static permissions, static payment, spell grants, spell names,
//! bounded hand cast, targeted graveyard cast, and delayed triggers extracted
//! from `np-rules-effects-rules`.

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
    ActiveAbilities, AttachmentLink, ChildAuthority, ChildRequest, EffectsPermissionsHost,
    MatchContext,
};

#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::{
    ApprovedOptional, ChooseDamageSourceRequest, DelayClock, DelayRepetition, DelayedTrigger,
    DelayedTriggerId, EffectContinuation, EffectResultReceipt, InstructionFrame,
    PendingInstruction, SpellNameLedger,
};

#[cfg(feature = "native-game")]
pub mod action_permission_rules;
#[cfg(feature = "native-game")]
pub mod bounded_hand_cast;
#[cfg(feature = "native-game")]
pub mod cast_permissions;
#[cfg(feature = "native-game")]
pub mod cast_permissions_grant;
#[cfg(feature = "native-game")]
pub mod cast_targeted_graveyard;
#[cfg(feature = "native-game")]
pub mod delayed;
#[cfg(feature = "native-game")]
pub mod delayed_schedule;
#[cfg(feature = "native-game")]
pub mod spell_grants;
#[cfg(feature = "native-game")]
pub mod spell_names;
#[cfg(feature = "native-game")]
pub mod static_payment;
#[cfg(feature = "native-game")]
pub mod static_permissions;

#[cfg(feature = "native-game")]
pub use self::bounded_hand_cast::BoundedHandCastRequestExt;
#[cfg(feature = "native-game")]
pub use self::cast_targeted_graveyard::CastTargetedGraveyardRequestExt;
#[cfg(feature = "native-game")]
pub use self::delayed::{
    DelayClockExt, DelayedCleanupKindExt, DelayedTriggerExt, RegistrationExt,
};
#[cfg(feature = "native-game")]
pub use self::spell_names::{ResolvingSpellNamesExt, SpellNameLedgerExt};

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
