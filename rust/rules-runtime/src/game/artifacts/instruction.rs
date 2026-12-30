//! Closed operands for the one native instruction executor.

use super::quantity::AmountExpr;
pub use super::recipient::RecipientRef;
use super::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled,
};
use super::{CardId, ObjectPredicate};
use crate::game::layers::Modifier;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterKind {
    PlusOnePlusOne,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Damage {
        amount: u32,
        target: u8,
    },
    Draw {
        amount: u32,
    },
    GainLife {
        amount: u32,
    },
    ReturnToHand {
        target: u8,
    },
    Destroy {
        target: u8,
    },
    Exile {
        target: u8,
    },
    AddCounters {
        target: u8,
        kind: CounterKind,
        count: u32,
    },
    AddSourceCounters {
        kind: CounterKind,
        count: u32,
    },
    CreateToken {
        token: CardId,
        count: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
    },
    CreateTokenAmount {
        token: CardId,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
    },
    DamageAmount {
        amount: AmountExpr,
        target: u8,
    },
    DamageTo {
        amount: u32,
        recipient: RecipientRef,
    },
    DamageBatch {
        batch: DamageBatch,
    },
    LifeBatch {
        batch: LifeBatch,
    },
    DestructionBatch {
        batch: DestructionBatch,
    },
    OptionalControlled {
        optional: OptionalControlled,
    },
    CounterStackTarget {
        target: u8,
    },
    AttachSource {
        target: u8,
    },
    ModifyTarget {
        target: u8,
        modifier: Modifier,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        condition: Option<ObjectPredicate>,
    },
    ModifySource {
        modifier: Modifier,
    },
    ModifySelection {
        predicate: ObjectPredicate,
        modifier: Modifier,
    },
}

impl Operation {
    pub fn target_slot(&self) -> Option<usize> {
        match self {
            Self::Damage { target, .. }
            | Self::DamageAmount { target, .. }
            | Self::ReturnToHand { target }
            | Self::Destroy { target }
            | Self::Exile { target }
            | Self::AddCounters { target, .. }
            | Self::CounterStackTarget { target }
            | Self::AttachSource { target }
            | Self::ModifyTarget { target, .. } => Some(usize::from(*target)),
            Self::CreateToken { recipient, .. } | Self::CreateTokenAmount { recipient, .. } => {
                recipient.as_ref().and_then(RecipientRef::announced_slot)
            }
            Self::DestructionBatch { batch } => batch.recipients.announced_slot(),
            _ => None,
        }
    }

    pub fn token_definition(&self) -> Option<&CardId> {
        match self {
            Self::CreateToken { token, .. } | Self::CreateTokenAmount { token, .. } => Some(token),
            _ => None,
        }
    }

    pub fn uses_damage_source(&self) -> bool {
        match self {
            Self::Damage { .. }
            | Self::DamageAmount { .. }
            | Self::DamageTo { .. }
            | Self::DamageBatch { .. } => true,
            Self::OptionalControlled { optional } => {
                optional.body.iter().any(Self::uses_damage_source)
            }
            _ => false,
        }
    }

    pub fn amount_operands(&self) -> impl Iterator<Item = &AmountExpr> {
        let (first, second) = match self {
            Self::DamageAmount { amount, .. } | Self::CreateTokenAmount { amount, .. } => {
                (Some(amount), None)
            }
            Self::DamageBatch { batch } => (Some(&batch.amount), None),
            Self::LifeBatch { batch } => (
                Some(&batch.amount),
                match &batch.gain {
                    CompanionGain::Simultaneous { amount, .. } => Some(amount),
                    _ => None,
                },
            ),
            _ => (None, None),
        };
        [first, second].into_iter().flatten()
    }

    pub fn target_controller_slot(&self) -> Option<usize> {
        match self {
            Self::CreateToken {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Self::CreateTokenAmount {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            } => Some(usize::from(*slot)),
            _ => None,
        }
    }
}
