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
pub struct CounterTargetSnapshot {
    pub stack: StackId,
    pub controller: SeatId,
    pub mana_value: u32,
    pub countered: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub legendary: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub paid_mana: Option<u32>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackEntry {
    pub id: StackId,
    #[serde(default, skip_serializing_if = "TriggerContext::is_none")]
    pub trigger_context: TriggerContext,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub trigger_source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub trigger_occurrence: Option<TriggerReceiptId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub public_announcement: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub paid_cost: Option<crate::game::actions::PaidCostReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub action_announcement: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub note: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) previous_effect_result: Option<crate::game::effects::EffectResultReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) triggered_modes: Vec<crate::game::artifacts::cost::ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) triggered_target_groups:
        Vec<crate::game::artifacts::action_targets::DeclaredTargetGroup>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) triggered_damage_shares:
        Vec<crate::game::artifacts::action_targets::DamageShare>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) trigger_declaration: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) ward_payment: Option<crate::game::actions::WardPaymentCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) counter_target_snapshot: Option<CounterTargetSnapshot>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) is_copy: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) reflexive_body: Vec<crate::game::artifacts::Operation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) reflexive_paid_x: Option<u32>,
    pub object: StackObject,
    pub instruction: usize,
    pub targets_checked: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackDisclosureBasis {
    PublicSource,
    PublicActivation { event: EventId },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStackAnnouncement {
    pub source: ObjectRef,
    pub program: ProgramRef,
    pub basis: StackDisclosureBasis,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declared_modes: Vec<crate::game::artifacts::cost::ModeId>,
}

/// Structural links for a single actual removal from the stack.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackConclusion {
    pub stack: StackId,
    pub controller: SeatId,
    pub kind: StackKind,
    pub announcement: Option<EventId>,
    pub source: Option<ObjectRef>,
    pub arrival: Option<EventId>,
    pub effect_cause: Option<EventId>,
}
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibraryPileReply {
    Opponent { seat: SeatId },
    Divide { first: Vec<crate::game::state::ObjectRef> },
    Take { first_pile: bool },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum SchedulerEvent {
    ManaRecolored {
        seat: SeatId,
        source: ObjectRef,
        ability: crate::game::artifacts::AbilityId,
        color: crate::game::artifacts::ManaColor,
        lots: Vec<crate::game::state::ManaConversionLot>,
    },
    WardAnswered {
        ward: StackId,
        against: StackId,
        payer: SeatId,
        paid: bool,
    },
    WardObserved {
        against: StackId,
        actor: SeatId,
        source: ObjectRef,
        controller: SeatId,
        cost: crate::game::actions::WardPaymentCost,
    },
    PriorityControlEdited {
        seat: SeatId,
        receipt: PriorityEditReceipt,
    },
    PriorityOpportunity {
        seat: SeatId,
        sequence: u64,
        outcome: PriorityWindowOutcome,
        decision: Option<DecisionId>,
        yield_invalidation: Option<YieldInvalidation>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        facts: Option<super::yield_lifetime::PriorityOpportunityFacts>,
    },
    PriorityYieldAccepted {
        seat: SeatId,
        decision: DecisionId,
        policy_hash: [u8; 32],
    },
    MulliganRound {
        round: u32,
    },
    Kept {
        seat: SeatId,
        cards: usize,
    },
    LibraryTopLifeAuthorized {
        actor: SeatId,
        provider: ObjectRef,
        ability: String,
        amount: u32,
    },
    OpeningHandExileRedraw {
        seat: SeatId,
        round: u32,
        source: ObjectRef,
        members: Vec<crate::game::events::EventId>,
        draw_count: usize,
    },
    MulliganDeclared {
        seat: SeatId,
        round: u32,
    },
    MulliganRedrawn {
        seat: SeatId,
        penalty: usize,
    },
    TurnBegan {
        active: SeatId,
        number: u64,
    },
    ExtraTurnScheduled {
        entry: super::turn_agenda::TurnEntry,
    },
    DiscoverShuffledTarget {
        stack: StackId,
        object: ObjectRef,
        owner: SeatId,
        max_mana_value: u32,
    },
    CascadeGrantsLocked {
        sources: Vec<(ObjectRef, crate::game::artifacts::AbilityId)>,
    },
    CascadeScan {
        stack: StackId,
        actor: SeatId,
        start: crate::game::events::EventId,
        missed: Vec<ObjectRef>,
        hit: Option<ObjectRef>,
    },
    CascadeFinished {
        stack: StackId,
        actor: SeatId,
        cast: bool,
    },
    DiscoverScan {
        stack: StackId,
        actor: SeatId,
        path: crate::game::artifacts::InstructionPath,
        max_mana_value: u32,
        start: EventId,
        missed: Vec<ObjectRef>,
        hit: Option<ObjectRef>,
    },
    DiscoverDeclined {
        scan: EventId,
        actor: SeatId,
    },
    PublicDrawCountSealed {
        stack: StackId,
        seat: SeatId,
        count: u32,
    },
    DrawOfferAnswered { stack: StackId, seat: SeatId, accepted: bool },
    DrawOfferStage { stack: StackId, stage: u8 },
    CreatedTokenGroupCleanup {
        announcement: EventId,
    },
    ReanimationDepartureRegistered {
        stack: StackId,
        resolution: EventId,
        path: crate::game::artifacts::InstructionPath,
        controllers_next: bool,
        exile_on_leave: bool,
    },
    TurnAgendaInitialized {
        active: SeatId,
        number: u64,
        ordinary: EventId,
    },
    TurnEntryBegan {
        entry: super::turn_agenda::TurnEntry,
        number: u64,
    },
    TurnSkipped {
        entry: super::turn_agenda::TurnEntry,
        grant: u64,
    },
    ExtraTurnSkippedByStatic {
        entry: super::turn_agenda::TurnEntry,
        source: ObjectRef,
    },
    ExtraTurnDeparted {
        entry: super::turn_agenda::TurnEntry,
    },
    TurnDepartureReconciled {
        owner: SeatId,
        disposition: super::departed_turns::TurnDeparture,
    },
    DepartedTurnVisited {
        owner: SeatId,
        turn: u64,
        extra: Option<super::turn_agenda::TurnEntryId>,
        next_normal: Option<SeatId>,
        skipped: Option<u64>,
    },
    BeginningPhaseScheduled {
        after_main: super::phase_insertion::PhaseBoundary,
        source: super::turn_agenda::TurnGrantSource,
    },
    BeginningPhaseAdvanced {
        boundary: super::phase_insertion::PhaseBoundary,
        from: Step,
        next: Step,
        active_grant: Option<EventId>,
    },
    ExtraCombatScheduled {
        boundary: super::phase_insertion::PhaseBoundary,
        step: Step,
        source: super::turn_agenda::TurnGrantSource,
        #[serde(rename = "schedule_kind")]
        kind: super::phase_insertion::ExtraCombatScheduleKind,
    },
    ExtraCombatAdvanced {
        boundary: super::phase_insertion::PhaseBoundary,
        from: Step,
        next: Option<Step>,
        cleared: bool,
    },
    TurnSkipScheduled {
        player: SeatId,
        grant: u64,
        count: u32,
        source: super::turn_agenda::TurnGrantSource,
    },
    BoundarySkipScheduled {
        player: SeatId,
        grant: u64,
        boundary: super::turn_agenda::SkippableBoundary,
        count: u32,
        scope: crate::game::artifacts::instruction::TurnSkipScope,
        turn_number: u64,
        source: super::turn_agenda::TurnGrantSource,
    },
    BoundarySkipConsumed {
        player: SeatId,
        grant: u64,
        boundary: super::turn_agenda::SkippableBoundary,
        turn_number: u64,
    },
    TurnOrderReversed {
        count: u64,
        source: super::turn_agenda::TurnGrantSource,
    },
    OriginalSpellChoices {
        stack: StackId,
        declaration: super::copied_choices::Choices,
    },
    CopiedSpellChoices {
        stack: StackId,
        controller: SeatId,
        targets: Vec<Target>,
        declaration: super::copied_choices::Choices,
    },
    StackExileCopyDeclared {
        stack: StackId,
        controller: SeatId,
        targets: Vec<Target>,
    },
    AwakenCopyDeclared {
        stack: StackId,
        controller: SeatId,
        targets: Vec<Target>,
    },
    TriggerCopyDeclared {
        stack: StackId,
        original: StackId,
        controller: SeatId,
        targets: Vec<Target>,
    },
    TriggerDeclared {
        stack: StackId,
        controller: SeatId,
        occurrence: TriggerReceiptId,
        modes: Vec<crate::game::artifacts::cost::ModeId>,
        target_groups: Vec<crate::game::artifacts::action_targets::DeclaredTargetGroup>,
        targets: Vec<Target>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        damage_shares: Vec<crate::game::artifacts::action_targets::DamageShare>,
    },
    LandEntryAccepted {
        actor: SeatId,
        source: ObjectRef,
        permission: Option<crate::game::state::PlayPermissionId>,
        decision: DecisionId,
        revision: u64,
        land_plays: u32,
    },
    ReflexiveCreatureSacrificed { actor: SeatId, departure: EventId },
    EnergyChoicePaid {
        actor: SeatId,
        stack: StackId,
        path: crate::game::artifacts::InstructionPath,
        before: u32,
        amount: u16,
    },
    CastLifeReply {
        actor: SeatId, stack: StackId, paid: bool, amount: u32, before: i32,
        loss: Option<EventId>,
    },
    PublicCardChosen {
        actor: SeatId, stack: StackId, object: ObjectRef, power: Option<i32>,
    },
    CreatureSubtypeChosen {
        actor: SeatId, stack: StackId, path: crate::game::artifacts::InstructionPath, subtype: String,
    },
    PermanentSpared {
        actor: SeatId, stack: StackId, object: Option<ObjectRef>,
    },
    EnteringAttackChosen {
        actor: SeatId, stack: StackId, object: ObjectRef, combat: EventId,
        aim: crate::game::combat::AttackRecipient,
    },
    HandSurplusChosen {
        actor: SeatId, stack: StackId, opponent: SeatId, amount: u32,
    },
    LibraryPileReply {
        actor: SeatId,
        stack: StackId,
        path: crate::game::artifacts::InstructionPath,
        reply: LibraryPileReply,
    },
    CollectiveDamageReply {
        actor: SeatId,
        stack: StackId,
        path: crate::game::artifacts::InstructionPath,
        accepted: bool,
    },
    EffectChoiceAccepted {
        actor: SeatId,
        decision: DecisionId,
        revision: u64,
        stack: StackId,
        path: crate::game::artifacts::InstructionPath,
    },
    EffectObjectsAccepted {
        actor: SeatId,
        decision: DecisionId,
        revision: u64,
        stack: StackId,
        path: crate::game::artifacts::InstructionPath,
        objects: Vec<ObjectRef>,
    },
    LibrarySearchPlacementAccepted {
        object: ObjectRef,
        destination: crate::game::state::Zone,
    },
    StepBegan {
        active: SeatId,
        step: Step,
    },
    PriorityPassed {
        seat: SeatId,
        mana: [u32; 6],
    },
    StackAdded {
        stack: StackId,
        controller: SeatId,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        disclosure: Option<PublicStackAnnouncement>,
    },
    RetargetPaymentDeclined {
        payer: SeatId,
        resolver: StackId,
        stack: StackId,
    },
    SpellTargetChanged {
        actor: SeatId,
        resolver: StackId,
        stack: StackId,
        previous: Target,
        replacement: Target,
    },
    StackSingleTargetChanged {
        actor: SeatId,
        resolver: StackId,
        stack: StackId,
        previous: Target,
        replacement: Target,
    },
    StackTargetsChanged {
        actor: SeatId,
        resolver: StackId,
        stack: StackId,
        previous: Vec<Target>,
        replacements: Vec<Target>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        rebound_groups: Option<Vec<crate::game::artifacts::action_targets::DeclaredTargetGroup>>,
    },
    /// Internal exact land play committed during a Runestone room.
    RunestoneLandPlayed {
        exposure: crate::game::events::EventId,
        source: ObjectRef,
        parent: StackId,
        #[serde(default, skip_serializing_if = "crate::game::state::FaceState::is_default")]
        face: crate::game::state::FaceState,
        quota_before: u32,
        quota_after: u32,
    },
    RunestoneClosed { parent: StackId },
    TopLibraryCastOpened {
        parent: StackId,
        actor: SeatId,
        plan: crate::game::artifacts::instruction::TopLibraryCast,
        domain: Vec<crate::game::events::ExileFace>,
    },
    TopLibraryCastClosed { parent: StackId },
    TopLibraryOpponentChosen { seat: SeatId },
    TopLibraryCardExcluded { seat: SeatId, card: ObjectRef },
    /// Internal authenticated resolution-cast receipt, excluded from public offers.
    ResolutionCastCommitted {
        child: StackId,
        decision: DecisionId,
        revision: u64,
        quote: Box<super::child_cast::ChildQuote>,
    },
    CommanderFlashbackLocked {
        seat: SeatId,
        spell: ObjectRef,
        colored: [u32; 6],
        generic: u64,
    },
    HarmonizeCostLocked {
        actor: SeatId,
        spell: ObjectRef,
        ability: crate::game::artifacts::AbilityId,
        creature: Option<ObjectRef>,
        power: Option<i32>,
        x: Option<u32>,
        colored: [u32; 6],
        generic: u64,
        generic_before_tap: u64,
    },
    CipherCopyMade {
        actor: SeatId,
        encoded: ObjectRef,
        source: ObjectRef,
        parent: StackId,
    },
    PreparedCopyMade {
        actor: SeatId,
        carrier: ObjectRef,
        source: ObjectRef,
        ability: crate::game::artifacts::AbilityId,
        price_total: u64,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        hybrid: Option<crate::game::artifacts::ManaColor>,
        #[serde(default, skip_serializing_if = "prepared_fixed_empty")]
        fixed: [u32; 6],
    },
    SpellPlaced {
        stack: StackId,
        actor: SeatId,
        source: ObjectRef,
    },
    StackNoteAuthored {
        stack: StackId,
        note: crate::game::actions::StackNote,
    },
    StackResolved {
        stack: StackId,
    },
    StackFizzled {
        stack: StackId,
    },
    StackTriggerConditionFailed {
        stack: StackId,
    },
    StackRemovedByEffect {
        stack: StackId,
        by: StackId,
    },
    StackCountered {
        stack: StackId,
        by: StackId,
    },
    StackConcluded {
        conclusion: StackConclusion,
    },
    TriggerUnavailable {
        trigger: TriggerId,
    },
    PlayerEliminated {
        seat: SeatId,
    },
    GameEnded {
        result: GameResult,
    },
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
    #[serde(default, skip_serializing_if = "is_zero_u64")]
    pub(crate) step_occurrence: u64,
    #[serde(default, skip_serializing_if = "is_zero_u64")]
    pub(crate) priority_epoch: u64,
    #[serde(default, skip_serializing_if = "is_zero_u64")]
    pub(crate) timeline_generation: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) priority_controls: Option<PriorityControls>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) turn_agenda: Option<super::turn_agenda::TurnAgenda>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) beginning_phases: Option<super::phase_insertion::BeginningInsertions>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) extra_combats: Option<super::phase_insertion::ExtraCombatAgenda>,
    #[serde(default, skip_serializing_if = "ScheduledEndCleanupQueue::is_empty")]
    pub(crate) end_cleanups: ScheduledEndCleanupQueue,
}

impl SchedulerState {
    #[allow(dead_code)]
    pub(crate) fn validate(
        &self,
        known: impl Fn(SeatId) -> bool,
    ) -> Result<(), crate::game::wire::Error> {
        self.end_cleanups.validate(known)
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OpeningRound {
    pub(crate) number: u32,
    pub(crate) remaining: Vec<SeatId>,
    pub(crate) redrawing: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) bottom: Option<super::opening::BottomCohort>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PendingDecision {
    pub(crate) id: DecisionId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) issued_revision: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) priority_grant: Option<OpenGrant<SeatId, DecisionId>>,
    pub(crate) actor: SeatId,
    pub(crate) kind: PendingKind,
}

/// The authenticated role for the currently admitted pilot decisions.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DecisionRole {
    Pilot,
}

/// Work to be resumed only after state-based actions and waiting triggers settle.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum AfterChecks {
    Priority { anchor: SeatId },
    RetainedPriority { anchor: SeatId },
    ConcessionPriority { departed: SeatId, departure: EventId },
    ResolutionPriority { anchor: SeatId, terminal: EventId },
    Cleanup { force_priority: bool },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum PendingKind {
    Opening,
    OpeningBottom,
    Priority,
    CleanupDiscard {
        count: usize,
    },
    Combat {
        prompt: CombatPrompt,
        remaining: Vec<SeatId>,
    },
    CombatReplacement(Box<DamageContinuation>),
    ManaRetention(super::mana_retention::BoundaryChoice),
    Effect(Box<EffectContinuation>),
    SuspendCast { parent: StackId },
    SiegeDefeat(Box<super::siege::Decision>),
    Runestone(Box<super::runestone::Window>),
    TopLibraryCast(Box<super::top_library_cast::Window>),
    CascadeCast { parent: StackId, scan: crate::game::events::EventId },
    MiracleReveal(super::miracle::TurnReveal),
    MiracleCast { parent: StackId },
    Entry(Box<super::entry::EntryFrame>),
    WardPayment(Box<crate::game::actions::WardPaymentRequest>),
    StateBased {
        continuation: Box<SbaContinuation>,
        resume: AfterChecks,
    },
    StateBasedDestruction {
        continuation: Box<crate::game::sba::SbaDestructionContinuation>,
        resume: AfterChecks,
    },
    TriggerTarget {
        trigger: Box<Trigger>,
        remaining: Vec<Trigger>,
        resume: AfterChecks,
    },
    CommanderZone {
        request: CommanderZoneDecision,
        resume: AfterChecks,
    },
    TriggerOrder {
        request: TriggerOrder,
        resume: AfterChecks,
    },
}

pub(super) fn is_zero_u64(value: &u64) -> bool {
    *value == 0
}

impl PendingKind {
    pub(super) fn after_checks(&self) -> Option<&AfterChecks> {
        match self {
            Self::StateBased { resume, .. }
            | Self::StateBasedDestruction { resume, .. }
            | Self::TriggerTarget { resume, .. }
            | Self::TriggerOrder { resume, .. }
            | Self::CommanderZone { resume, .. } => Some(resume),
            _ => None,
        }
    }

    pub(super) fn decision_role(&self) -> DecisionRole {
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

    pub(super) fn decision_kind(&self) -> crate::game::wire::DecisionKind {
        use crate::game::wire::DecisionKind;
        if matches!(self, Self::Priority) {
            DecisionKind::Priority
        } else {
            DecisionKind::Choice
        }
    }
}
