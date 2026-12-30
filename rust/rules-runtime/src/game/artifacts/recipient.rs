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

    pub fn predicate(&self) -> Option<&ObjectPredicate> {
        match self {
            Self::Battlefield { predicate } => Some(predicate),
            _ => None,
        }
    }

    pub fn is_closed_damage_primary(&self) -> bool {
        matches!(self, Self::Opponents | Self::Battlefield { .. })
    }

    pub fn is_closed_destruction_target(&self) -> bool {
        matches!(
            self,
            Self::AnnouncedTarget { .. } | Self::Battlefield { .. }
        )
    }

    pub fn is_opponent_group(&self) -> bool {
        matches!(self, Self::Opponents)
    }

    pub fn requires_v4(&self) -> bool {
        self.predicate().is_some_and(ObjectPredicate::requires_v4)
    }

    pub fn validate(&self) -> Result<(), crate::game::wire::Error> {
        if let Some(predicate) = self.predicate() {
            predicate.validate()?;
        }
        Ok(())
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
        match self.recipients.as_slice() {
            [primary] => primary.is_closed_damage_primary(),
            [primary, secondary] => {
                primary.is_opponent_group() && secondary.predicate().is_some()
            }
            _ => false,
        }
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
    /// Admits opponent-group loss in all versions; `Controller` and
    /// `AnnouncedTarget` losers require schema-v6 (enforced by
    /// `Operation::requires_v6()` and `effects/admission.rs`).
    pub fn has_closed_recipients(&self) -> bool {
        (self.losers.is_opponent_group()
            || matches!(
                self.losers,
                RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. }
            ))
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
        self.recipients.is_closed_destruction_target()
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn life_batch_has_closed_recipients_covers_v6_losers() {
        for losers in [
            RecipientRef::Opponents,
            RecipientRef::Controller,
            RecipientRef::AnnouncedTarget { slot: 0 },
        ] {
            let batch = LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers,
                gain: CompanionGain::None,
            };
            assert!(batch.has_closed_recipients());
        }
        let with_controller_gain = LifeBatch {
            amount: AmountExpr::Fixed(2),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            },
        };
        assert!(with_controller_gain.has_closed_recipients());
        let bad_gain = LifeBatch {
            amount: AmountExpr::Fixed(2),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::CommittedLoss {
                recipient: RecipientRef::Opponents,
            },
        };
        assert!(!bad_gain.has_closed_recipients());
    }
}
