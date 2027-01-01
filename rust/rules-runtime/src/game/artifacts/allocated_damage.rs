//! Validate announced damage allocations once, then bind surviving occurrences.

use super::action_targets::{DamageShare, TargetDivision, TargetDivisionKind, TargetDivisionTotal,
    TargetCount, TargetGroupId, validate_positive_u32};
use super::cost::{CostDeclaration, CostSlotId};
use super::instruction::{invalid_artifact, validate_positive_amount_expr};
use super::quantity::AmountExpr;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RoleDamage {
    pub group: TargetGroupId,
    pub amount: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AllocatedDamage {
    Split {
        group: TargetGroupId,
        total: u32,
    },
    SplitAmount {
        group: TargetGroupId,
        total: AmountExpr,
    },
    SplitByAnnouncedX {
        group: TargetGroupId,
        total: TargetDivisionTotal,
    },
    MultiKickerEach {
        group: TargetGroupId,
        kicker_slot: CostSlotId,
        amount: AmountExpr,
    },
    EachTarget {
        group: TargetGroupId,
        amount: AmountExpr,
    },
    FixedTargetRoles {
        roles: Vec<RoleDamage>,
    },
}

fn invalid_selection(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

impl AllocatedDamage {
    pub(crate) fn group(&self) -> Option<TargetGroupId> {
        match self {
            Self::Split { group, .. }
            | Self::SplitAmount { group, .. }
            | Self::SplitByAnnouncedX { group, .. }
            | Self::MultiKickerEach { group, .. }
            | Self::EachTarget { group, .. } => Some(*group),
            Self::FixedTargetRoles { .. } => None,
        }
    }

    pub(crate) fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) const fn is_split(&self) -> bool {
        matches!(self, Self::Split { .. } | Self::SplitAmount { .. } | Self::SplitByAnnouncedX { .. })
    }

    pub(crate) const fn is_uniform(&self) -> bool {
        matches!(self, Self::MultiKickerEach { .. } | Self::EachTarget { .. })
    }

    pub(crate) const fn expects_shares(&self) -> bool {
        self.is_split()
    }

    pub(crate) fn validate_split_shares(
        group: TargetGroupId,
        count: u16,
        expected_total: u32,
        shares: &[DamageShare],
    ) -> Result<Vec<u32>, Error> {
        if expected_total == 0 {
            return Err(invalid_selection(
                "allocated damage total must be positive",
            ));
        }
        if count == 0 || shares.len() != usize::from(count) {
            return Err(invalid_selection(
                "allocated damage shares do not match declared target count",
            ));
        }
        let mut ordered = vec![None; usize::from(count)];
        let mut sum = 0u32;
        for share in shares {
            if share.group != group {
                return Err(invalid_selection(
                    "allocated damage share belongs to a different group",
                ));
            }
            if share.amount == 0 {
                return Err(invalid_selection("allocated damage share must be positive"));
            }
            let slot = usize::from(share.occurrence);
            if slot >= ordered.len() {
                return Err(invalid_selection(
                    "allocated damage share occurrence is out of range",
                ));
            }
            if ordered[slot].replace(share.amount).is_some() {
                return Err(invalid_selection(
                    "allocated damage share repeats a target occurrence",
                ));
            }
            sum = sum
                .checked_add(share.amount)
                .ok_or_else(|| invalid_selection("allocated damage share sum overflowed"))?;
        }
        if sum != expected_total {
            return Err(invalid_selection(
                "allocated damage shares do not match declared total",
            ));
        }
        ordered
            .into_iter()
            .map(|slot| {
                slot.ok_or_else(|| {
                    invalid_selection("allocated damage is missing a target occurrence")
                })
            })
            .collect()
    }

    pub(crate) fn amount_operand(&self) -> Option<&AmountExpr> {
        match self {
            Self::Split { .. } | Self::SplitByAnnouncedX { .. } | Self::FixedTargetRoles { .. } => None,
            Self::SplitAmount { total, .. } => Some(total),
            Self::MultiKickerEach { amount, .. } | Self::EachTarget { amount, .. } => Some(amount),
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Split { total, .. } => {
                validate_positive_u32(*total, "allocated damage total must be positive")
                    .map_err(invalid_artifact)
            }
            Self::SplitAmount { total, .. } => {
                validate_positive_amount_expr(total, "allocated damage total must be positive")
            }
            Self::SplitByAnnouncedX { total, .. } => {
                if !matches!(total, TargetDivisionTotal::AnnouncedX {
                    increment: 1.., double_from: None,
                } | TargetDivisionTotal::AnnouncedX {
                    increment: 0, double_from: Some(1..),
                }) {
                    return Err(invalid_artifact("scaled damage requires its positive X increment or doubling threshold"));
                }
                TargetDivision { kind: TargetDivisionKind::Damage, total: total.clone(), min_per_target: 1 }
                    .validate(TargetCount::AnyNumber { minimum: 0 }).map_err(invalid_artifact)
            }
            Self::MultiKickerEach {
                kicker_slot,
                amount,
                ..
            } => {
                if *kicker_slot == CostSlotId::SOURCE {
                    return Err(invalid_artifact(
                        "multikicker damage requires a declared kicker slot",
                    ));
                }
                validate_positive_amount_expr(amount, "per-target damage amount must be positive")
            }
            Self::EachTarget { amount, .. } => {
                validate_positive_amount_expr(amount, "per-target damage amount must be positive")
            }
            Self::FixedTargetRoles { roles } => {
                if roles.is_empty() {
                    return Err(invalid_artifact(
                        "fixed target role damage requires at least one role",
                    ));
                }
                let mut seen = std::collections::BTreeSet::new();
                for role in roles {
                    if !seen.insert(role.group) {
                        return Err(invalid_artifact(
                            "fixed target role damage repeats a target group",
                        ));
                    }
                    validate_positive_u32(
                        role.amount,
                        "fixed target role damage amount must be positive",
                    )
                    .map_err(invalid_artifact)?;
                }
                Ok(())
            }
        }
    }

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

    pub(crate) fn doses(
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
                let division = TargetDivision { kind: TargetDivisionKind::Damage, total: total.clone(), min_per_target: 1 };
                let expected = division.eval_total(declaration.announced_x).map_err(invalid_selection)?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::BoundAmountRef;

    #[test]
    fn allocated_damage_variants_round_trip_and_validate() {
        let cases = [
            AllocatedDamage::Split {
                group: TargetGroupId(0),
                total: 4,
            },
            AllocatedDamage::SplitAmount {
                group: TargetGroupId(1),
                total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            },
            AllocatedDamage::MultiKickerEach {
                group: TargetGroupId(2),
                kicker_slot: CostSlotId(0),
                amount: AmountExpr::Fixed(3),
            },
            AllocatedDamage::EachTarget {
                group: TargetGroupId(3),
                amount: AmountExpr::Fixed(2),
            },
        ];
        for (index, allocation) in cases.iter().enumerate() {
            assert!(allocation.requires_v6());
            assert_eq!(allocation.group(), Some(TargetGroupId(index as u16)));
            assert!(allocation.validate().is_ok());
            let encoded = serde_json::to_value(allocation).unwrap();
            let decoded: AllocatedDamage = serde_json::from_value(encoded).unwrap();
            assert_eq!(&decoded, allocation);
        }

        assert!(AllocatedDamage::Split {
            group: TargetGroupId(0),
            total: 0,
        }
        .validate()
        .is_err());
        assert!(AllocatedDamage::SplitAmount {
            group: TargetGroupId(0),
            total: AmountExpr::Fixed(0),
        }
        .validate()
        .is_err());
        assert!(AllocatedDamage::MultiKickerEach {
            group: TargetGroupId(0),
            kicker_slot: CostSlotId::SOURCE,
            amount: AmountExpr::Fixed(2),
        }
        .validate()
        .is_err());
        assert!(AllocatedDamage::EachTarget {
            group: TargetGroupId(0),
            amount: AmountExpr::Fixed(-1),
        }
        .validate()
        .is_err());

        // Strict SplitAmount share validation (positional ordering + error cases).
        let g = TargetGroupId(1);
        let ordered = AllocatedDamage::validate_split_shares(
            g,
            2,
            5,
            &[
                DamageShare {
                    group: g,
                    occurrence: 1,
                    amount: 3,
                },
                DamageShare {
                    group: g,
                    occurrence: 0,
                    amount: 2,
                },
            ],
        )
        .unwrap();
        assert_eq!(ordered, vec![2, 3]);

        // Wrong group.
        assert!(AllocatedDamage::validate_split_shares(
            g,
            1,
            3,
            &[DamageShare {
                group: TargetGroupId(2),
                occurrence: 0,
                amount: 3,
            }],
        )
        .is_err());
        // Zero share.
        assert!(AllocatedDamage::validate_split_shares(
            g,
            1,
            3,
            &[DamageShare {
                group: g,
                occurrence: 0,
                amount: 0,
            }],
        )
        .is_err());
        // Duplicate occurrence.
        assert!(AllocatedDamage::validate_split_shares(
            g,
            2,
            4,
            &[
                DamageShare {
                    group: g,
                    occurrence: 0,
                    amount: 2,
                },
                DamageShare {
                    group: g,
                    occurrence: 0,
                    amount: 2,
                },
            ],
        )
        .is_err());
        // Out-of-range occurrence.
        assert!(AllocatedDamage::validate_split_shares(
            g,
            1,
            2,
            &[DamageShare {
                group: g,
                occurrence: 1,
                amount: 2,
            }],
        )
        .is_err());
        // Total mismatch.
        assert!(AllocatedDamage::validate_split_shares(
            g,
            1,
            4,
            &[DamageShare {
                group: g,
                occurrence: 0,
                amount: 3,
            }],
        )
        .is_err());
        // Zero count or zero expected total.
        assert!(AllocatedDamage::validate_split_shares(g, 0, 1, &[]).is_err());
        assert!(AllocatedDamage::validate_split_shares(g, 1, 0, &[]).is_err());
        // Unknown fields denied.
        assert!(serde_json::from_value::<AllocatedDamage>(serde_json::json!({
            "kind": "each_target",
            "group": 0,
            "amount": { "fixed": 2 },
            "extra": 1
        }))
        .is_err());
        assert!(cases[1].is_split());
        assert!(cases[1].expects_shares());
        assert!(cases[3].is_uniform());
        assert!(!cases[3].expects_shares());
    }

    #[test]
    fn fixed_target_roles_round_trips_and_validates() {
        let valid = AllocatedDamage::FixedTargetRoles {
            roles: vec![
                RoleDamage {
                    group: TargetGroupId(0),
                    amount: 4,
                },
                RoleDamage {
                    group: TargetGroupId(1),
                    amount: 3,
                },
            ],
        };
        assert!(valid.requires_v6());
        assert_eq!(valid.group(), None);
        assert!(!valid.is_split());
        assert!(!valid.is_uniform());
        assert!(!valid.expects_shares());
        assert!(valid.amount_operand().is_none());
        assert!(valid.validate().is_ok());

        let encoded = serde_json::to_value(&valid).unwrap();
        let decoded: AllocatedDamage = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, valid);

        // Empty roles rejected.
        assert!(AllocatedDamage::FixedTargetRoles { roles: vec![] }
            .validate()
            .is_err());
        // Duplicate group IDs rejected.
        assert!(AllocatedDamage::FixedTargetRoles {
            roles: vec![
                RoleDamage {
                    group: TargetGroupId(0),
                    amount: 4,
                },
                RoleDamage {
                    group: TargetGroupId(0),
                    amount: 3,
                },
            ],
        }
        .validate()
        .is_err());
        // Zero amount rejected.
        assert!(AllocatedDamage::FixedTargetRoles {
            roles: vec![RoleDamage {
                group: TargetGroupId(0),
                amount: 0,
            }],
        }
        .validate()
        .is_err());
        // Unknown fields rejected on RoleDamage.
        assert!(serde_json::from_value::<AllocatedDamage>(serde_json::json!({
            "kind": "fixed_target_roles",
            "roles": [{ "group": 0, "amount": 4, "extra": 1 }]
        }))
        .is_err());
    }
}
