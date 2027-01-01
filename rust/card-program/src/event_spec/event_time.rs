//! Event phase vocabulary derived from the stable step enum.

use serde::{Deserialize, Serialize};
use np_game_types::turn::Step;

/// A native phase derived only from the authoritative entered Step. This is
/// not the phase of a later observation page or the step's printed label.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EventTimePhase {
    Setup,
    Beginning,
    PrecombatMain,
    Combat,
    PostcombatMain,
    Ending,
}

impl EventTimePhase {
    pub fn for_step(step: Step) -> Self {
        match step {
            Step::Opening => Self::Setup,
            Step::Untap | Step::Upkeep | Step::Draw => Self::Beginning,
            Step::PrecombatMain => Self::PrecombatMain,
            Step::BeginningCombat
            | Step::DeclareAttackers
            | Step::DeclareBlockers
            | Step::CombatDamage
            | Step::EndCombat => Self::Combat,
            Step::PostcombatMain => Self::PostcombatMain,
            Step::End | Step::Cleanup => Self::Ending,
        }
    }
}
