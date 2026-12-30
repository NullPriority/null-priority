//! An authenticated location in an immutable ordered ability body.

use super::instruction::Operation;
use serde::{Deserialize, Serialize};

/// The first V4 controls require no deeper nested body than this. The loader
/// applies the same bound to every reachable authored child before admission.
pub const MAX_CHILD_DEPTH: usize = 4;

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionPath {
    root: u32,
    children: Vec<InstructionChild>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionChild {
    pub branch: InstructionBranch,
    pub slot: u16,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InstructionBranch {
    Sequence,
    Optional,
    Then,
    Else,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EffectCondition {
    PaidKicker,
    PriorZoneCardType {
        slot: u8,
        origin: crate::game::state::Zone,
        card_type: super::CardType,
    },
}

impl InstructionPath {
    pub fn flat(root: usize) -> Option<Self> {
        Some(Self {
            root: u32::try_from(root).ok()?,
            children: Vec::new(),
        })
    }

    pub fn root(&self) -> usize {
        self.root as usize
    }

    pub fn children(&self) -> &[InstructionChild] {
        &self.children
    }

    pub fn parent(&self) -> Option<Self> {
        let mut path = self.clone();
        path.children.pop()?;
        Some(path)
    }

    pub fn child(&self, branch: InstructionBranch, slot: usize) -> Option<Self> {
        if self.children.len() >= MAX_CHILD_DEPTH {
            return None;
        }
        let mut next = self.clone();
        next.children.push(InstructionChild {
            branch,
            slot: u16::try_from(slot).ok()?,
        });
        Some(next)
    }
}

impl InstructionBranch {
    const ORDERED: [Self; 4] = [Self::Sequence, Self::Optional, Self::Then, Self::Else];

    pub(crate) fn body(self, operation: &Operation) -> Option<&[Operation]> {
        match (self, operation) {
            (Self::Sequence, Operation::Sequence { body }) => Some(body),
            (Self::Optional, Operation::OptionalControlled { optional }) => Some(&optional.body),
            (Self::Then, Operation::Conditional { then_body, .. }) => Some(then_body),
            (Self::Else, Operation::Conditional { else_body, .. }) => Some(else_body),
            _ => None,
        }
    }
}

/// Walk immutable program authority in authored order, checking every address.
pub(crate) fn visit_instruction_paths<'a>(
    body: &'a [Operation],
    mut visit: impl FnMut(&InstructionPath, &'a Operation),
) -> Result<(), &'static str> {
    for (root, operation) in body.iter().enumerate() {
        let path =
            InstructionPath::flat(root).ok_or("instruction root exceeds the authored bound")?;
        visit_instruction(&path, operation, &mut visit)?;
    }
    Ok(())
}

fn visit_instruction<'a>(
    path: &InstructionPath,
    operation: &'a Operation,
    visit: &mut impl FnMut(&InstructionPath, &'a Operation),
) -> Result<(), &'static str> {
    visit(path, operation);
    for branch in InstructionBranch::ORDERED {
        if let Some(body) = branch.body(operation) {
            for (slot, child) in body.iter().enumerate() {
                let child_path = path
                    .child(branch, slot)
                    .ok_or("instruction child exceeds the authored bound")?;
                visit_instruction(&child_path, child, visit)?;
            }
        }
    }
    Ok(())
}
