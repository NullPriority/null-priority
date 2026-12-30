//! Closed operands for the one native instruction executor.

use super::{CardId, ObjectPredicate};
use crate::game::layers::Modifier;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterKind {
    PlusOnePlusOne,
}

/// An authenticated occurrence can bind a non-targeted recipient independently
/// of the choices a player announced when placing the ability on the stack.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientRef {
    DeclaredAttack,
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
    CreateToken {
        token: CardId,
        count: u32,
    },
    DamageTo {
        amount: u32,
        recipient: RecipientRef,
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
    ModifySelection {
        predicate: ObjectPredicate,
        modifier: Modifier,
    },
}

impl Operation {
    pub fn target_slot(&self) -> Option<usize> {
        match self {
            Self::Damage { target, .. }
            | Self::ReturnToHand { target }
            | Self::Destroy { target }
            | Self::Exile { target }
            | Self::AddCounters { target, .. }
            | Self::CounterStackTarget { target }
            | Self::AttachSource { target }
            | Self::ModifyTarget { target, .. } => Some(usize::from(*target)),
            Self::Draw { .. }
            | Self::GainLife { .. }
            | Self::CreateToken { .. }
            | Self::DamageTo { .. }
            | Self::ModifySelection { .. } => None,
        }
    }
}
