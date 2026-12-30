//! Closed recipient and result contracts for ordered effect instructions.

use super::ObjectPredicate;
use super::instruction::Operation;
use super::quantity::AmountExpr;
use serde::{Deserialize, Serialize};

/// Replaces the initial instruction-local recipient enum. Its original unit
/// variant keeps the same wire form when it moves to this shared module.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientRef {
    Controller,
    AnnouncedTarget { slot: u8 },
    TargetController { slot: u8 },
    TargetOwner { slot: u8 },
    DeclaredAttack,
    Opponents,
    Battlefield { predicate: ObjectPredicate },
}

impl RecipientRef {
    pub fn announced_slot(&self) -> Option<usize> {
        match self {
            Self::AnnouncedTarget { slot }
            | Self::TargetController { slot }
            | Self::TargetOwner { slot } => Some(usize::from(*slot)),
            _ => None,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageBatch {
    pub amount: AmountExpr,
    pub recipients: Vec<RecipientRef>,
}

impl DamageBatch {
    /// A second explicit group is presently closed only when the primary
    /// group contains players and the second contains battlefield objects.
    pub fn has_closed_groups(&self) -> bool {
        matches!(
            self.recipients.as_slice(),
            [RecipientRef::Opponents | RecipientRef::Battlefield { .. }]
                | [RecipientRef::Opponents, RecipientRef::Battlefield { .. }]
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CompanionGain {
    None,
    Simultaneous {
        amount: AmountExpr,
        recipient: RecipientRef,
    },
    CommittedLoss {
        recipient: RecipientRef,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeBatch {
    pub amount: AmountExpr,
    pub losers: RecipientRef,
    pub gain: CompanionGain,
}

impl LifeBatch {
    pub fn has_closed_recipients(&self) -> bool {
        self.losers == RecipientRef::Opponents
            && match &self.gain {
                CompanionGain::None => true,
                CompanionGain::Simultaneous { recipient, .. }
                | CompanionGain::CommittedLoss { recipient } => {
                    *recipient == RecipientRef::Controller
                }
            }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RegenerationPolicy {
    Allowed,
    Prohibited,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionBatch {
    pub recipients: RecipientRef,
    pub regeneration: RegenerationPolicy,
}

impl DestructionBatch {
    pub fn has_closed_recipients(&self) -> bool {
        matches!(
            self.recipients,
            RecipientRef::AnnouncedTarget { .. } | RecipientRef::Battlefield { .. }
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalControlled {
    pub actor: RecipientRef,
    pub body: Vec<Operation>,
}

impl OptionalControlled {
    pub fn has_closed_body(&self) -> bool {
        use super::library::LibraryInstruction;
        use super::private_selection::HandSelection;
        self.has_legacy_closed_body()
            || matches!(
                (&self.actor, self.body.as_slice()),
                (
                    RecipientRef::TargetController { slot: 0 },
                    [Operation::Library {
                        instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0 }
                    }]
                )
            )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::Library {
                        instruction: LibraryInstruction::SearchBasicLand { .. }
                            | LibraryInstruction::Selection { .. }
                            | LibraryInstruction::Shuffle
                    }] | [Operation::ReturnToHand { target: 0 }]
                        | [Operation::Damage {
                            amount: 1,
                            target: 0
                        }]
                        | [
                            Operation::Draw { amount: 2 },
                            Operation::SelectFromHand {
                                instruction: HandSelection::Discard { count: 1 }
                            }
                        ]
                )
    }

    pub(crate) fn has_legacy_closed_body(&self) -> bool {
        self.actor == RecipientRef::Controller
            && match self.body.as_slice() {
                [Operation::Draw { amount } | Operation::GainLife { amount }] => *amount > 0,
                [Operation::DestructionBatch { batch }] => {
                    batch.recipients == RecipientRef::AnnouncedTarget { slot: 0 }
                        && batch.regeneration == RegenerationPolicy::Allowed
                }
                _ => false,
            }
    }
}
