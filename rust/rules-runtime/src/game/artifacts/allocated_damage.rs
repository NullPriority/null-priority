//! Validate announced damage allocations once, then bind surviving occurrences.

use super::action_targets::TargetGroupId;
use super::cost::{CostDeclaration, CostSlotId};
use super::quantity::AmountExpr;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AllocatedDamage {
    Split {
        group: TargetGroupId,
        total: u32,
    },
    MultiKickerEach {
        group: TargetGroupId,
        kicker_slot: CostSlotId,
        amount: AmountExpr,
    },
}

fn invalid(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

impl AllocatedDamage {
    pub(crate) fn group(&self) -> TargetGroupId {
        match self {
            Self::Split { group, .. } | Self::MultiKickerEach { group, .. } => *group,
        }
    }

    pub(crate) fn doses(
        &self,
        declaration: &CostDeclaration,
        count: u16,
        resolve_amount: impl FnOnce(&AmountExpr) -> Result<u32, Error>,
    ) -> Result<Vec<u32>, Error> {
        let group = match self {
            Self::Split { group, .. } | Self::MultiKickerEach { group, .. } => *group,
        };
        let [declared] = declaration.target_groups.as_slice() else {
            return Err(invalid(
                "allocated damage requires its exact declared target group",
            ));
        };
        if declared.group != group || declared.count != count {
            return Err(invalid(
                "allocated damage has a different announced target cohort",
            ));
        }
        match self {
            Self::Split { .. } => {
                // Actions owns the same fixed-total/share validation used by
                // the original announcement and restored paid declaration.
                Ok(declaration
                    .damage_shares
                    .iter()
                    .map(|share| share.amount)
                    .collect())
            }
            Self::MultiKickerEach {
                kicker_slot,
                amount,
                ..
            } => {
                let paid = declaration
                    .repetitions(*kicker_slot)
                    .ok_or_else(|| invalid("multikicker count was never authorized"))?;
                if paid.checked_add(1) != Some(u32::from(count))
                    || !declaration.damage_shares.is_empty()
                {
                    return Err(invalid(
                        "multi-target damage contradicts its paid target count",
                    ));
                }
                let each = resolve_amount(amount)?;
                Ok(vec![each; usize::from(count)])
            }
        }
    }
}
