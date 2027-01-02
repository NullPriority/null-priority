#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::types::{TurnState, ProgramRef, StackObject, CounterTargetSnapshot, StackEntry, StackDisclosureBasis, PublicStackAnnouncement, StackConclusion, LibraryPileReply, SchedulerEvent, SchedulerState, OpeningRound, PendingDecision, DecisionRole, AfterChecks, PendingKind};

use super::policies::{PriorityControls, PriorityEditReceipt, PriorityWindowOutcome};
use super::turn_agenda::ScheduledEndCleanupQueue;
use crate::priority::yield_policy::{OpenGrant, YieldInvalidation};
use serde::{Deserialize, Serialize};

fn prepared_fixed_empty(fixed: &[u32; 6]) -> bool {
    *fixed == [0; 6]
}

use crate::game::artifacts::{AbilityId, CardId, CardType};
use crate::game::combat::CombatPrompt;
use crate::game::effects::EffectContinuation;
use crate::game::events::{
    DamageContinuation, DamageSource, EventId, Trigger, TriggerContext, TriggerId, TriggerOrder,
    TriggerReceiptId,
};
use crate::game::sba::{CommanderZoneDecision, SbaContinuation};
use crate::game::state::{GameResult, ObjectRef, SeatId, StackId};
use crate::game::wire::{DecisionId, Target};

pub use np_game_types::turn::{Direction, Step};


pub use np_game_types::turn::StackKind;


pub trait SchedulerStateExt: Sized {
    fn validate(
        &self,
        known: impl Fn(SeatId) -> bool,
    ) -> Result<(), crate::game::wire::Error>;
}

impl SchedulerStateExt for SchedulerState {
    fn validate(
        &self,
        known: impl Fn(SeatId) -> bool,
    ) -> Result<(), crate::game::wire::Error> {
        for entry in &self.end_cleanups.entries {
            if !known(entry.controller) {
                return Err(crate::game::wire::Error::new(
                    crate::game::wire::ErrorCode::InvalidState,
                    "Scheduled end cleanup references an unknown seat",
                ));
            }
        }
        Ok(())
    }
}


pub fn is_zero_u64(value: &u64) -> bool {
    *value == 0
}

pub trait PendingKindExt: Sized {
    fn after_checks(&self) -> Option<&AfterChecks>;
    fn decision_role(&self) -> DecisionRole;
    fn decision_kind(&self) -> crate::game::wire::DecisionKind;
}

impl PendingKindExt for PendingKind {
    fn after_checks(&self) -> Option<&AfterChecks> {
        match self {
            Self::StateBased { resume, .. }
            | Self::StateBasedDestruction { resume, .. }
            | Self::TriggerTarget { resume, .. }
            | Self::TriggerOrder { resume, .. }
            | Self::CommanderZone { resume, .. } => Some(resume),
            _ => None,
        }
    }
    fn decision_role(&self) -> DecisionRole {
        match self {
            Self::Opening
            | Self::OpeningBottom
            | Self::Priority
            | Self::CleanupDiscard { .. }
            | Self::Combat { .. }
            | Self::CombatReplacement(_)
            | Self::ManaRetention(_)
            | Self::Effect(_)
            | Self::SuspendCast { .. }
            | Self::SiegeDefeat(_)
            | Self::Runestone(_)
            | Self::TopLibraryCast(_)
            | Self::CascadeCast { .. }
            | Self::MiracleReveal(_)
            | Self::MiracleCast { .. }
            | Self::Entry(_)
            | Self::WardPayment(_)
            | Self::StateBased { .. }
            | Self::StateBasedDestruction { .. }
            | Self::TriggerTarget { .. }
            | Self::CommanderZone { .. }
            | Self::TriggerOrder { .. } => DecisionRole::Pilot,
        }
    }
    fn decision_kind(&self) -> crate::game::wire::DecisionKind {
        use crate::game::wire::DecisionKind;
        if matches!(self, Self::Priority) {
            DecisionKind::Priority
        } else {
            DecisionKind::Choice
        }
    }
}
