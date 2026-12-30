use serde::{Deserialize, Serialize};

use crate::game::artifacts::{AbilityId, CardId};
use crate::game::combat::{CombatPrompt, CommanderZoneDecision};
use crate::game::effects::EffectContinuation;
use crate::game::events::{DamageContinuation, TriggerOrder};
use crate::game::state::{GameResult, ObjectRef, SeatId, StackId};
use crate::game::wire::{DecisionId, Target};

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

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Direction {
    #[default]
    Forward,
    Reverse,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnState {
    pub number: u64,
    pub active: SeatId,
    pub step: Step,
    pub priority: Option<SeatId>,
    pub direction: Direction,
}

impl Default for TurnState {
    fn default() -> Self {
        Self {
            number: 0,
            active: SeatId(0),
            step: Step::Opening,
            priority: None,
            direction: Direction::Forward,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProgramRef {
    pub card: CardId,
    pub ability: Option<AbilityId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackKind {
    Spell,
    ActivatedAbility,
    TriggeredAbility,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackObject {
    pub controller: SeatId,
    pub kind: StackKind,
    pub source: Option<ObjectRef>,
    pub program: ProgramRef,
    pub targets: Vec<Target>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackEntry {
    pub id: StackId,
    pub object: StackObject,
    pub instruction: usize,
    pub targets_checked: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum SchedulerEvent {
    MulliganRound { round: u32 },
    Kept { seat: SeatId, cards: usize },
    MulliganDeclared { seat: SeatId, round: u32 },
    MulliganRedrawn { seat: SeatId, penalty: usize },
    TurnBegan { active: SeatId, number: u64 },
    StepBegan { active: SeatId, step: Step },
    PriorityPassed { seat: SeatId, mana: [u32; 6] },
    StackAdded { stack: StackId, controller: SeatId },
    StackResolved { stack: StackId },
    StackFizzled { stack: StackId },
    PlayerEliminated { seat: SeatId },
    GameEnded { result: GameResult },
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SchedulerState {
    pub(crate) turn: TurnState,
    pub(crate) initialized: bool,
    pub(crate) next_decision: u64,
    pub(crate) next_stack: u64,
    pub(crate) opening: OpeningRound,
    pub(crate) passes: Vec<SeatId>,
    pub(crate) stack: Vec<StackEntry>,
    pub(crate) pending: Option<PendingDecision>,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OpeningRound {
    pub(crate) number: u32,
    pub(crate) remaining: Vec<SeatId>,
    pub(crate) redrawing: Vec<SeatId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PendingDecision {
    pub(crate) id: DecisionId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) issued_revision: Option<u64>,
    pub(crate) actor: SeatId,
    pub(crate) kind: PendingKind,
}

/// Work to be resumed only after state-based actions and waiting triggers settle.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum AfterChecks {
    Priority { anchor: SeatId },
    Cleanup { force_priority: bool },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum PendingKind {
    Opening,
    Priority,
    CleanupDiscard {
        count: usize,
    },
    Combat {
        prompt: CombatPrompt,
        remaining: Vec<SeatId>,
    },
    CombatReplacement(Box<DamageContinuation>),
    Effect(Box<EffectContinuation>),
    CommanderZone {
        request: CommanderZoneDecision,
        resume: AfterChecks,
    },
    TriggerOrder {
        request: TriggerOrder,
        resume: AfterChecks,
    },
}
