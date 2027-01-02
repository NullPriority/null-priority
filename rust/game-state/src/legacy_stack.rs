//! Pure data types and admission checks for ordinary legacy spell stacks.

use np_card_program::artifacts::{AbilityDefinition, AbilityKind, Operation, TargetRequirement};
use np_game_types::{
    identity::{DecisionId, SeatId, StackId},
    object::Zone,
    turn::Step,
};

use crate::core::ManaPool;

/// Address declared or captured by the verified historical record. Resolving
/// it must use the recorded generation, never just the current physical card.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct HistoricalObjectOccurrence {
    pub id: String,
    pub incarnation: u32,
}

/// Legacy serialized stack ID and ref. The numeric ordinal is the native
/// stack ID for this restored window. The legacy opaque ID remains wire data.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacyStackIdentity {
    pub ordinal: StackId,
    pub opaque_id: String,
}

impl LegacyStackIdentity {
    pub fn reference(&self) -> String {
        format!("S{}", self.ordinal.0)
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LegacyStackTarget {
    Player(SeatId),
    Object(HistoricalObjectOccurrence),
    Stack(StackId),
}

/// Historical paid facts from an admitted committed ordinary cast. These
/// are never passed to the payment solver as permission or paid results.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacySettledCast {
    pub origin: Zone,
    pub disposition: Zone,
    pub mana: ManaPool,
}

/// Closed ordinary priority state. An unconsumed multi-actor response,
/// payment proposal, active hold, or resolving continuation never enters
/// this struct; the stock reader must reject those unowned wire shapes.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacyPriorityAuthority {
    pub decision: DecisionId,
    pub revision: u64,
    pub actor: SeatId,
    pub active: SeatId,
    pub turn: u64,
    pub step: Step,
    pub step_occurrence: u64,
    pub priority_epoch: u64,
    pub passes: Vec<SeatId>,
}

pub fn valid_wire_id(id: &str) -> bool {
    id.len() == 32
        && id
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

pub fn targets_match_requirements(
    ability: &AbilityDefinition,
    targets: &[LegacyStackTarget],
) -> bool {
    matches!(ability.kind, AbilityKind::Spell)
        && targets.len() == ability.targets.len()
        && ability
            .targets
            .iter()
            .zip(targets)
            .all(|(requirement, target)| {
                matches!(
                    (requirement, target),
                    (
                        TargetRequirement::AnyTarget,
                        LegacyStackTarget::Player(_) | LegacyStackTarget::Object(_)
                    ) | (TargetRequirement::Player, LegacyStackTarget::Player(_))
                        | (
                            TargetRequirement::Creature | TargetRequirement::Object { .. },
                            LegacyStackTarget::Object(_)
                        )
                        | (
                            TargetRequirement::StackSpell { .. },
                            LegacyStackTarget::Stack(_)
                        )
                )
            })
}

/// This scope is a legacy compatibility gate. It never selects a runtime
/// operation. Only checked artifact operations whose ordinary continuation
/// has no paid-unit, source departure or historical fact dependencies enter.
pub fn resumes_without_historical_payment_dependencies(ability: &AbilityDefinition) -> bool {
    !ability.instructions.is_empty()
        && ability.instructions.iter().all(|operation| {
            matches!(
                operation,
                Operation::Damage { .. }
                    | Operation::Draw { .. }
                    | Operation::GainLife { .. }
                    | Operation::ReturnToHand { .. }
                    | Operation::Destroy { .. }
                    | Operation::Exile { .. }
                    | Operation::CounterStackTarget { .. }
            )
        })
}
