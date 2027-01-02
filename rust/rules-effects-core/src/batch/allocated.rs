//! Bind declared damage shares to the existing canonical simultaneous batch.

use super::super::{amounts, bindings, invalid_state};
use super::{
    checked_damage_total, damage_proposals_from_targets, damage_source_or,
    damage_target_from_wire, validate_damageable_target,
};
use crate::host::EffectsCoreHost;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::artifacts::action_targets::{DamageShare, DeclaredTargetGroup, TargetGroup, TargetGroupId};
use crate::compat::AllocatedDamageExt;
use np_rules_state_data::artifacts::allocated_damage::AllocatedDamage;
use np_rules_state_data::artifacts::cost::CostDeclaration;
use np_rules_state_data::artifacts::quantity::AmountExpr;
use np_rules_state_data::events::{DamageProposal, DamageSource, DamageTarget};
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::State;
use np_rules_state_data::wire::{Error, ErrorCode, Target};
use std::collections::BTreeSet;

fn invalid_selection(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

/// Enforce CR 115.3 distinctness within a target group and validate any
/// `distinct_controllers` seat snapshot recorded at cast time.
#[cfg(test)]
fn validate_distinct_targets(
    group: &TargetGroup,
    declaration: &CostDeclaration,
    announced: &[Target],
) -> Result<(), Error> {
    validate_distinct_targets_in(group, &declaration.target_groups, announced)
}

pub fn validate_distinct_targets_in(
    group: &TargetGroup,
    declared_groups: &[DeclaredTargetGroup],
    announced: &[Target],
) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for target in announced {
        if !seen.insert(*target) {
            return Err(invalid_selection(
                "allocated damage targets must be distinct",
            ));
        }
    }
    let declared = declared_groups
        .iter()
        .find(|item| item.group == group.id)
        .ok_or_else(|| {
            invalid_selection("allocated damage requires its exact declared target group")
        })?;
    if usize::from(declared.count) != announced.len() {
        return Err(invalid_selection(
            "allocated damage has a different announced target cohort",
        ));
    }
    if group.distinct_controllers {
        if declared.controllers.len() != announced.len() {
            return Err(invalid_selection(
                "allocated damage lost its distinct controller declaration",
            ));
        }
        let mut controllers = BTreeSet::new();
        for seat in &declared.controllers {
            if !controllers.insert(*seat) {
                return Err(invalid_selection(
                    "allocated damage requires distinct target controllers",
                ));
            }
        }
    } else if !declared.controllers.is_empty() {
        return Err(invalid_selection(
            "allocated damage carries unexpected controller constraints",
        ));
    }
    Ok(())
}

/// Verify exact split-share conservation: every occurrence in `0..count` carries
/// a positive share belonging to `group`, and their checked sum equals `expected_total`.
pub fn validate_split_shares(
    group: TargetGroupId,
    count: u16,
    expected_total: u32,
    shares: &[DamageShare],
) -> Result<Vec<u32>, Error> {
    if expected_total == 0 {
        return Err(invalid_selection("allocated damage total must be positive"));
    }
    if shares.len() != usize::from(count) {
        return Err(invalid_selection(
            "allocated damage shares do not match declared target count",
        ));
    }
    let mut amounts = Vec::with_capacity(shares.len());
    let mut sum = 0u32;
    for (index, share) in shares.iter().enumerate() {
        if share.group != group || usize::from(share.occurrence) != index {
            return Err(invalid_selection(
                "allocated damage shares do not match declared target occurrences",
            ));
        }
        if share.amount == 0 {
            return Err(invalid_selection(
                "each allocated damage share must be positive",
            ));
        }
        sum = sum
            .checked_add(share.amount)
            .ok_or_else(|| invalid_selection("allocated damage share sum overflowed"))?;
        amounts.push(share.amount);
    }
    if sum != expected_total {
        return Err(invalid_selection(
            "allocated damage shares do not match declared total",
        ));
    }
    Ok(amounts)
}

/// Validate exact conservation across every `AllocatedDamage` variant before
/// binding surviving recipients.
#[cfg(test)]
fn checked_doses(
    operand: &AllocatedDamage,
    declaration: &CostDeclaration,
    count: u16,
    resolve_amount: impl FnOnce(&AmountExpr) -> Result<u32, Error>,
) -> Result<Vec<u32>, Error> {
    checked_doses_in(
        operand,
        Some(declaration),
        &declaration.target_groups,
        &declaration.damage_shares,
        count,
        resolve_amount,
    )
}

fn checked_doses_in(
    operand: &AllocatedDamage,
    paid_declaration: Option<&CostDeclaration>,
    declared_groups: &[DeclaredTargetGroup],
    damage_shares: &[DamageShare],
    count: u16,
    resolve_amount: impl FnOnce(&AmountExpr) -> Result<u32, Error>,
) -> Result<Vec<u32>, Error> {
    let group = operand
        .group()
        .ok_or_else(|| invalid_selection("allocated damage requires a single target group"))?;
    let [declared] = declared_groups else {
        return Err(invalid_selection(
            "allocated damage requires its exact declared target group",
        ));
    };
    if declared.group != group || declared.count != count {
        return Err(invalid_selection(
            "allocated damage has a different announced target cohort",
        ));
    }
    let doses = match operand {
        AllocatedDamage::Split { group, total } => {
            validate_split_shares(*group, count, *total, damage_shares)?
        }
        AllocatedDamage::SplitAmount { group, total } => {
            let expected = resolve_amount(total)?;
            validate_split_shares(*group, count, expected, damage_shares)?
        }
        AllocatedDamage::SplitByAnnouncedX { .. } | AllocatedDamage::MultiKickerEach { .. } => {
            let declaration = paid_declaration.ok_or_else(|| {
                invalid_state("multikicker allocated damage requires a paid cast declaration")
            })?;
            let doses = operand.doses(declaration, count, resolve_amount)?;
            if doses.len() != usize::from(count) {
                return Err(invalid_selection(
                    "uniform allocated damage does not match declared target count",
                ));
            }
            doses
        }
        AllocatedDamage::EachTarget { amount, .. } => {
            if !damage_shares.is_empty() {
                return Err(invalid_selection(
                    "uniform per-target damage cannot carry split shares",
                ));
            }
            let each = resolve_amount(amount)?;
            vec![each; usize::from(count)]
        }
        AllocatedDamage::FixedTargetRoles { .. } => {
            return Err(invalid_selection(
                "fixed target role damage resolves per role group",
            ));
        }
    };
    doses
        .iter()
        .try_fold(0u32, |acc, &amount| acc.checked_add(amount))
        .ok_or_else(|| invalid_selection("allocated damage total overflowed"))?;
    Ok(doses)
}

/// The action owner supplies the exact original group and a positionally
/// retained current validity result. No vanished target donates its share.
pub fn prepare(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operand: &AllocatedDamage,
) -> Result<Vec<DamageProposal>, Error> {
    if !entry.triggered_damage_shares.is_empty() && entry.paid_cost.is_some() {
        return Err(invalid_state(
            "allocated damage carries both triggered shares and a paid cast receipt",
        ));
    }
    if !entry.triggered_target_groups.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.target_groups.is_empty())
    {
        return Err(invalid_state(
            "allocated damage carries both triggered and paid target groups",
        ));
    }
    let (paid_declaration, damage_shares) = if let Some(receipt) =
        entry.paid_cost.as_ref()
    {
        if receipt.payer != entry.object.controller
            || entry.object.program.ability.as_deref() != Some(receipt.ability.as_str())
        {
            return Err(invalid_state(
                "allocated damage does not belong to this cast receipt",
            ));
        }
        (
            Some(&receipt.declaration),
            receipt.declaration.damage_shares.as_slice(),
        )
    } else if entry.object.kind == StackKind::TriggeredAbility {
        (
            None,
            entry.triggered_damage_shares.as_slice(),
        )
    } else {
        return Err(invalid_state(
            "allocated damage has no actual spell declaration",
        ));
    };
    let declared_groups = bindings::effective_target_groups(host, state, entry)?;
    let ability = super::super::resolution_ability(host, catalog, entry)?
        .ok_or_else(|| invalid_state("allocated damage has no bound ability"))?;
    let view = bindings::target_context(entry);
    if let AllocatedDamage::FixedTargetRoles { roles } = operand {
        if roles.is_empty() {
            return Err(invalid_selection(
                "fixed target role damage requires at least one role",
            ));
        }
        if !damage_shares.is_empty() {
            return Err(invalid_selection(
                "fixed target role damage cannot carry split shares",
            ));
        }
        let active_groups = if ability.has_mode_shape() {
            let body = host.bound_ability_body(ability, entry.paid_cost.as_ref())?;
            if !matches!(body.instructions, [np_rules_state_data::artifacts::Operation::AllocatedDamage { allocation }]
                if allocation == operand)
            {
                return Err(invalid_state("fixed role damage does not belong to the selected mode"));
            }
            body.target_groups
        } else {
            ability.target_groups.as_slice()
        };
        let mut seen_groups = BTreeSet::new();
        let mut targets = Vec::new();
        for role in roles {
            if !seen_groups.insert(role.group) {
                return Err(invalid_selection(
                    "fixed target role damage repeats a target group",
                ));
            }
            if role.amount == 0 {
                return Err(invalid_selection(
                    "fixed target role damage amount must be positive",
                ));
            }
            let group = active_groups.iter().find(|item| item.id == role.group)
                .ok_or_else(|| {
                    invalid_state("allocated damage missing its authored target group")
                })?;
            let announced = crate::bound_group(
                declared_groups,
                &entry.object.targets,
                group.id,
            )?;
            validate_distinct_targets_in(group, declared_groups, announced)?;
            for target in announced {
                if !host.target_is_legal(
                    state,
                    catalog,
                    view,
                    &group.requirement,
                    target,
                )? {
                    continue;
                }
                let damage_target = damage_target_from_wire(
                    *target,
                    "allocated damage has a non-damageable target",
                )?;
                validate_damageable_target(host, state, catalog, damage_target)?;
                targets.push((damage_target, role.amount));
            }
        }
        let source = damage_source_or(host, state, catalog, entry, || {
            invalid_state("allocated damage lost its exact source facts")
        })?;
        let result = damage_proposals_from_targets(source, targets);
        checked_damage_total(&result)?;
        return Ok(result);
    }
    let group_id = operand
        .group()
        .ok_or_else(|| invalid_selection("allocated damage requires a single target group"))?;
    let group = ability
        .target_groups
        .iter()
        .find(|item| item.id == group_id)
        .ok_or_else(|| invalid_state("allocated damage missing its authored target group"))?;
    let announced = crate::bound_group(
        declared_groups,
        &entry.object.targets,
        group.id,
    )?;
    validate_distinct_targets_in(group, declared_groups, announced)?;
    if announced.is_empty()
        && (matches!(operand, AllocatedDamage::Split { total, .. }
            if group.optional_damage_split() == Some(*total))
            || (group.optional_combat_x_split()
                && matches!(operand, AllocatedDamage::SplitAmount {
                    total: AmountExpr::Captured(np_rules_state_data::artifacts::quantity::BoundAmountRef::AnnouncedX), ..
                })
                && bindings::paid_announced_x(host, state, catalog, entry).is_ok())
            || (group.optional_doubled_damage_split()
                && matches!(operand, AllocatedDamage::SplitByAnnouncedX { total, .. }
                    if group.division_spec.as_ref().is_some_and(|division| &division.total == total))
                && bindings::paid_announced_x(host, state, catalog, entry).is_ok()))
    {
        if !damage_shares.is_empty() || declared_groups.len() != 1 {
            return Err(invalid_selection("an empty damage split cannot retain shares or extra groups"));
        }
        return Ok(Vec::new());
    }
    let surviving = announced
        .iter()
        .map(|target| {
            if !host.target_is_legal(
                state,
                catalog,
                view,
                &group.requirement,
                target,
            )? {
                return Ok(None);
            }
            let damage_target =
                damage_target_from_wire(*target, "allocated damage has a non-damageable target")?;
            validate_damageable_target(host, state, catalog, damage_target)?;
            Ok(Some(damage_target))
        })
        .collect::<Result<Vec<_>, Error>>()?;
    let count = u16::try_from(surviving.len())
        .map_err(|_| invalid_state("announced target group exceeds its compiled limit"))?;
    let doses = checked_doses_in(
        operand,
        paid_declaration,
        declared_groups,
        damage_shares,
        count,
        |amount| amounts::magnitude(host, state, catalog, entry, amount),
    )?;
    let source = damage_source_or(host, state, catalog, entry, || {
        invalid_state("allocated damage lost its exact source facts")
    })?;
    let result = proposals(source, &surviving, &doses);
    checked_damage_total(&result)?;
    Ok(result)
}

fn proposals(
    source: DamageSource,
    surviving: &[Option<DamageTarget>],
    doses: &[u32],
) -> Vec<DamageProposal> {
    damage_proposals_from_targets(
        source,
        surviving
            .iter()
            .zip(doses)
            .filter_map(|(receiver, &amount)| receiver.map(|target| (target, amount))),
    )
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::events::DamageKeywords;
    use np_rules_state_data::state::SeatId;

    #[test]
    fn invalid_target_drops_its_share_without_rebalancing() {
        let source = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: DamageKeywords::default(),
            colors: Default::default(),
            protection_creature: None,
        };
        let target = DamageTarget::Player(SeatId(2));
        let proposed = proposals(source, &[None, Some(target)], &[1, 2]);
        assert_eq!(proposed.len(), 1);
        assert_eq!(proposed[0].target, target);
        assert_eq!(proposed[0].amount, 2);
        assert!(proposals(source, &[None, None], &[1, 2]).is_empty());
    }

    #[test]
    fn zero_amount_shares_are_omitted_and_multikicker_doses_match_uniform_proposals() {
        let source = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: DamageKeywords::default(),
            colors: Default::default(),
            protection_creature: None,
        };
        let p1 = DamageTarget::Player(SeatId(1));
        let p2 = DamageTarget::Player(SeatId(2));
        let filtered = proposals(source, &[Some(p1), Some(p2)], &[0, 3]);
        assert_eq!(filtered.len(), 1);
        assert_eq!((filtered[0].target, filtered[0].amount), (p2, 3));

        let uniform = super::super::uniform_damage_proposals(source, [p1, p2], 2);
        assert_eq!(uniform, proposals(source, &[Some(p1), Some(p2)], &[2, 2]));
        assert!(super::super::uniform_damage_proposals(source, [p1, p2], 0).is_empty());
    }

    fn declared_group(
        group: TargetGroupId,
        count: u16,
        controllers: Vec<SeatId>,
        damage_shares: Vec<DamageShare>,
    ) -> CostDeclaration {
        use np_rules_state_data::artifacts::action_targets::DeclaredTargetGroup;
        CostDeclaration {
            target_groups: vec![DeclaredTargetGroup {
                group,
                count,
                controllers,
            }],
            damage_shares,
            ..CostDeclaration::default()
        }
    }

    #[test]
    fn split_amount_enforces_exact_conservation_and_occurrence_identity() {
        use np_rules_state_data::artifacts::quantity::BoundAmountRef;
        let group = TargetGroupId(0);
        let op = AllocatedDamage::SplitAmount {
            group,
            total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        };
        let exact = declared_group(
            group,
            2,
            Vec::new(),
            vec![
                DamageShare {
                    group,
                    occurrence: 0,
                    amount: 2,
                },
                DamageShare {
                    group,
                    occurrence: 1,
                    amount: 3,
                },
            ],
        );
        assert_eq!(checked_doses(&op, &exact, 2, |_| Ok(5)).unwrap(), vec![2, 3]);
        // Under-allocation and over-allocation both fail closed.
        assert!(checked_doses(&op, &exact, 2, |_| Ok(6)).is_err());
        assert!(checked_doses(&op, &exact, 2, |_| Ok(4)).is_err());
        // Zero declared total fails closed.
        assert!(checked_doses(&op, &exact, 2, |_| Ok(0)).is_err());

        // Zero share violates CR 601.2d.
        let with_zero = declared_group(
            group,
            2,
            Vec::new(),
            vec![
                DamageShare {
                    group,
                    occurrence: 0,
                    amount: 5,
                },
                DamageShare {
                    group,
                    occurrence: 1,
                    amount: 0,
                },
            ],
        );
        assert!(checked_doses(&op, &with_zero, 2, |_| Ok(5)).is_err());

        // Wrong group id or out-of-order occurrence fails closed.
        let wrong_occ = declared_group(
            group,
            2,
            Vec::new(),
            vec![
                DamageShare {
                    group,
                    occurrence: 1,
                    amount: 2,
                },
                DamageShare {
                    group,
                    occurrence: 0,
                    amount: 3,
                },
            ],
        );
        assert!(checked_doses(&op, &wrong_occ, 2, |_| Ok(5)).is_err());

        let wrong_group = declared_group(
            group,
            1,
            Vec::new(),
            vec![DamageShare {
                group: TargetGroupId(1),
                occurrence: 0,
                amount: 5,
            }],
        );
        assert!(checked_doses(&op, &wrong_group, 1, |_| Ok(5)).is_err());

        // Overflowing share sum fails closed.
        let overflow = declared_group(
            group,
            2,
            Vec::new(),
            vec![
                DamageShare {
                    group,
                    occurrence: 0,
                    amount: u32::MAX,
                },
                DamageShare {
                    group,
                    occurrence: 1,
                    amount: 1,
                },
            ],
        );
        assert!(checked_doses(&op, &overflow, 2, |_| Ok(u32::MAX)).is_err());
    }

    #[test]
    fn each_target_doses_uniformly_rejects_shares_and_checks_distinct_targets() {
        use np_rules_state_data::artifacts::action_targets::{TargetCount, TargetRequirement};
        let group_id = TargetGroupId(0);
        let op = AllocatedDamage::EachTarget {
            group: group_id,
            amount: AmountExpr::Fixed(3),
        };
        let decl = declared_group(group_id, 2, Vec::new(), Vec::new());
        assert_eq!(checked_doses(&op, &decl, 2, |_| Ok(3)).unwrap(), vec![3, 3]);

        // Zero targets produce empty doses cleanly.
        let empty = declared_group(group_id, 0, Vec::new(), Vec::new());
        assert!(checked_doses(&op, &empty, 0, |_| Ok(3)).unwrap().is_empty());

        // Uniform per-target damage cannot carry split shares.
        let bad = declared_group(
            group_id,
            2,
            Vec::new(),
            vec![DamageShare {
                group: group_id,
                occurrence: 0,
                amount: 3,
            }],
        );
        assert!(checked_doses(&op, &bad, 2, |_| Ok(3)).is_err());

        // Total overflow across uniform targets fails closed.
        assert!(checked_doses(&op, &decl, 2, |_| Ok(u32::MAX)).is_err());

        let group = TargetGroup::new(group_id, TargetRequirement::AnyTarget, TargetCount::UpTo(2));
        let p1 = Target::Player { seat: SeatId(1) };
        let p2 = Target::Player { seat: SeatId(2) };
        assert!(validate_distinct_targets(&group, &decl, &[p1, p2]).is_ok());
        assert!(validate_distinct_targets(&group, &decl, &[p1, p1]).is_err());

        let distinct_ctrl = TargetGroup {
            distinct_controllers: true,
            ..group
        };
        let distinct_decl = declared_group(group_id, 2, vec![SeatId(1), SeatId(2)], Vec::new());
        assert!(validate_distinct_targets(&distinct_ctrl, &distinct_decl, &[p1, p2]).is_ok());
        let dup_ctrl_decl = declared_group(group_id, 2, vec![SeatId(1), SeatId(1)], Vec::new());
        assert!(validate_distinct_targets(&distinct_ctrl, &dup_ctrl_decl, &[p1, p2]).is_err());
    }
}
