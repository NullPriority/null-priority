//! Turn steps and stack categories without scheduler state or execution.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Step {
    #[default]
    Opening,
    Untap,
    Upkeep,
    Draw,
    PrecombatMain,
    BeginningCombat,
    DeclareAttackers,
    DeclareBlockers,
    CombatDamage,
    EndCombat,
    PostcombatMain,
    End,
    Cleanup,
}

impl Step {
    /// Cursor into the ordinary turn steps. Re-entering a step reuses its
    /// position and receives a new `step_occurrence`.
    pub const fn phase_index(self) -> u8 {
        match self {
            Self::Opening | Self::Untap => 0,
            Self::Upkeep => 1,
            Self::Draw => 2,
            Self::PrecombatMain => 3,
            Self::BeginningCombat => 4,
            Self::DeclareAttackers => 5,
            Self::DeclareBlockers => 6,
            Self::CombatDamage => 7,
            Self::EndCombat => 8,
            Self::PostcombatMain => 9,
            Self::End => 10,
            Self::Cleanup => 11,
        }
    }

    pub const fn successor(self) -> Option<Self> {
        Some(match self {
            Self::Opening => Self::Untap,
            Self::Untap => Self::Upkeep,
            Self::Upkeep => Self::Draw,
            Self::Draw => Self::PrecombatMain,
            Self::PrecombatMain => Self::BeginningCombat,
            Self::BeginningCombat => Self::DeclareAttackers,
            Self::DeclareAttackers => Self::DeclareBlockers,
            Self::DeclareBlockers => Self::CombatDamage,
            Self::CombatDamage => Self::EndCombat,
            Self::EndCombat => Self::PostcombatMain,
            Self::PostcombatMain => Self::End,
            Self::End => Self::Cleanup,
            Self::Cleanup => return None,
        })
    }

    pub const fn is_combat(self) -> bool {
        matches!(
            self,
            Self::BeginningCombat
                | Self::DeclareAttackers
                | Self::DeclareBlockers
                | Self::CombatDamage
                | Self::EndCombat
        )
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Direction {
    #[default]
    Forward,
    Reverse,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackKind {
    Spell,
    ActivatedAbility,
    TriggeredAbility,
}

/// Turn or step boundaries that can be skipped by replacement effects (e.g.
/// Fatespinner, Skip your draw step, Stasis/Chronatog, Stonehorn Dignitary).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SkippableBoundary {
    UntapStep,
    UpkeepStep,
    DrawStep,
    CombatPhase,
    NextTurn,
}

impl SkippableBoundary {
    pub fn matches_step(self, step: crate::turn::Step) -> bool {
        use crate::turn::Step;
        match self {
            Self::UntapStep => step == Step::Untap,
            Self::UpkeepStep => step == Step::Upkeep,
            Self::DrawStep => step == Step::Draw,
            Self::CombatPhase => step.is_combat(),
            Self::NextTurn => false,
        }
    }

    /// Returns the step entered directly when this boundary is skipped, or
    /// `None` for whole-turn skips handled at the turn boundary.
    pub fn skip_target_step(self) -> Option<crate::turn::Step> {
        use crate::turn::Step;
        match self {
            Self::UntapStep => Some(Step::Upkeep),
            Self::UpkeepStep => Some(Step::Draw),
            Self::DrawStep => Some(Step::PrecombatMain),
            Self::CombatPhase => Some(Step::PostcombatMain),
            Self::NextTurn => None,
        }
    }
}
