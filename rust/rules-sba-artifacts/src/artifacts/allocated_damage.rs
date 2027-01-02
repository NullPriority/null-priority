//! Bind authored damage allocation to committed declaration evidence.

use super::action_targets::{TargetDivision, TargetDivisionKind};
use super::cost::{CostDeclaration, CostDeclarationExt};
use super::quantity::AmountExpr;
use np_game_catalog::wire::{Error, ErrorCode};

pub use np_card_program::artifacts::allocated_damage::{AllocatedDamage, RoleDamage};

fn invalid_selection(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

pub trait AllocatedDamageExt: Sized {
    fn validate_declared_cohort(
        &self,
        declaration: &CostDeclaration,
        count: u16,
    ) -> Result<(), Error>;

    fn doses(
        &self,
        declaration: &CostDeclaration,
        count: u16,
        resolve_amount: impl FnOnce(&AmountExpr) -> Result<u32, Error>,
    ) -> Result<Vec<u32>, Error>;
}

impl AllocatedDamageExt for AllocatedDamage {
    fn validate_declared_cohort(
        &self,
        declaration: &CostDeclaration,
        count: u16,
    ) -> Result<(), Error> {
        let group = self
            .group()
            .ok_or_else(|| invalid_selection("allocated damage requires a single target group"))?;
        let [declared] = declaration.target_groups.as_slice() else {
            return Err(invalid_selection(
                "allocated damage requires its exact declared target group",
            ));
        };
        if declared.group != group || declared.count != count {
            return Err(invalid_selection(
                "allocated damage has a different announced target cohort",
            ));
        }
        Ok(())
    }

    fn doses(
        &self,
        declaration: &CostDeclaration,
        count: u16,
        resolve_amount: impl FnOnce(&AmountExpr) -> Result<u32, Error>,
    ) -> Result<Vec<u32>, Error> {
        self.validate_declared_cohort(declaration, count)?;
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
            Self::SplitAmount { group, total } => {
                let expected = resolve_amount(total)?;
                Self::validate_split_shares(*group, count, expected, &declaration.damage_shares)
            }
            Self::SplitByAnnouncedX { group, total } => {
                let division = TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: total.clone(),
                    min_per_target: 1,
                };
                let expected = division
                    .eval_total(declaration.announced_x)
                    .map_err(invalid_selection)?;
                Self::validate_split_shares(*group, count, expected, &declaration.damage_shares)
            }
            Self::MultiKickerEach {
                kicker_slot,
                amount,
                ..
            } => {
                let paid = declaration
                    .repetitions(*kicker_slot)
                    .ok_or_else(|| invalid_selection("multikicker count was never authorized"))?;
                if paid.checked_add(1) != Some(u32::from(count))
                    || !declaration.damage_shares.is_empty()
                {
                    return Err(invalid_selection(
                        "multi-target damage contradicts its paid target count",
                    ));
                }
                let each = resolve_amount(amount)?;
                Ok(vec![each; usize::from(count)])
            }
            Self::EachTarget { amount, .. } => {
                if !declaration.damage_shares.is_empty() {
                    return Err(invalid_selection(
                        "uniform per-target damage cannot carry split shares",
                    ));
                }
                let each = resolve_amount(amount)?;
                Ok(vec![each; usize::from(count)])
            }
            Self::FixedTargetRoles { .. } => Err(invalid_selection(
                "fixed target role damage resolves per role group",
            )),
        }
    }
}
