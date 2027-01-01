use super::invalid_artifact;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, Catalog, Operation, RecipientRef, TargetRequirement,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::wire::Error;
use super::amounts_and_damage::{validate_amounts, validate_damage, validate_target_reference};
use super::behavior::{validate_behavior, validate_modifiers};
use super::predicates::{is_granted_equip, is_resolving_kind};
use super::result_operands::validate_result_operands;

pub(super) fn validate_header(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
) -> Result<(), Error> {
    if matches!(ability.kind, AbilityKind::GrantedEquip { .. }) {
        if catalog.schema_version() < 6 {
            return Err(invalid_artifact(
                "granted Equip ability requires artifact schema 6",
            ));
        }
        if !is_granted_equip(catalog.schema_version(), &ability.kind)
            || ability.costs.is_some()
            || ability.has_mode_shape()
            || !target_groups.is_empty()
            || targets.len() != 1
            || !matches!(instructions, [Operation::AttachSource { target: 0 }])
        {
            return Err(invalid_artifact(format!(
                "ability {} does not match the admitted granted Equip shell",
                ability.id
            )));
        }
        return Ok(());
    }
    if !target_groups.is_empty() {
        if catalog.schema_version() < 6 {
            return Err(invalid_artifact(
                "target groups require artifact schema 6",
            ));
        }
        if !targets.is_empty() {
            return Err(invalid_artifact(format!(
                "ability {} cannot mix flat targets and target groups",
                ability.id
            )));
        }
        if !is_resolving_kind(&ability.kind) {
            return Err(invalid_artifact(format!(
                "ability {} has target groups on a nonresolving ability",
                ability.id
            )));
        }
        for (index, group) in target_groups.iter().enumerate() {
            if usize::from(group.id.0) != index {
                return Err(invalid_artifact(format!(
                    "ability {} target group IDs must follow authored order",
                    ability.id
                )));
            }
            group.validate().map_err(invalid_artifact)?;
            if let crate::game::artifacts::action_targets::TargetCount::PaidAddon { slot, .. } =
                group.count
                && !ability
                    .costs
                    .as_ref()
                    .is_some_and(|cost| cost.addons.iter().any(|addon| addon.slot == slot))
            {
                return Err(invalid_artifact(format!(
                    "ability {} target group refers to an undeclared addon slot",
                    ability.id
                )));
            }
            for other_id in &group.different_from_groups {
                if !target_groups.iter().any(|other| other.id == *other_id) {
                    return Err(invalid_artifact(format!(
                        "ability {} target group references missing distinct group {}",
                        ability.id, other_id.0
                    )));
                }
            }
        }
    }
    let current = catalog.schema_version() >= 4;
    let creature_damage = current
        && (matches!(instructions, [Operation::CreaturePowerDamage { .. }])
            || (catalog.schema_version() >= 6
                && (matches!(instructions, [Operation::CreaturePowerDamage { .. }, ..])
                    || crate::game::artifacts::target_plan::is_v6_prelude_creature_power_damage_pair(
                        instructions,
                        catalog.schema_version(),
                    ))));
    let multi_target_limit = crate::game::artifacts::target_plan::multi_target_limit(
        instructions,
        catalog.schema_version(),
    );
    let max_targets = if creature_damage {
        2
    } else {
        multi_target_limit.unwrap_or(1)
    };
    if targets.len() > max_targets {
        return Err(invalid_artifact(format!(
            "ability {} has more targets than its represented body",
            ability.id
        )));
    }
    if !is_resolving_kind(&ability.kind) && (!instructions.is_empty() || !targets.is_empty()) {
        return Err(invalid_artifact(format!(
            "ability {} has instructions on a nonresolving ability",
            ability.id
        )));
    }
    Ok(())
}

pub(super) fn enclosing_choose_option_target(root: &Operation, path: &InstructionPath) -> Option<usize> {
    let mut current = root;
    let mut bound = None;
    for child in path.children() {
        if let Operation::ChooseOption {
            target: Some(slot), ..
        } = current
        {
            bound = Some(usize::from(*slot));
        }
        current = child.branch.body(current)?.get(usize::from(child.slot))?;
    }
    bound
}

pub(super) fn validate_root(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
    previous: Option<&Operation>,
    enclosing_choose_target: Option<usize>,
) -> Result<bool, Error> {
    validate_result_operands(
        catalog,
        ability,
        targets,
        instructions,
        target_groups,
        operation,
    )?;
    validate_version(catalog, ability, operation)?;
    validate_amounts(catalog, ability, targets, operation)?;
    validate_target_reference(
        catalog,
        ability,
        targets,
        target_groups,
        operation,
        previous,
        enclosing_choose_target,
    )?;
    validate_damage(
        catalog,
        ability,
        targets,
        operation,
        previous,
        enclosing_choose_target,
    )?;
    validate_behavior(catalog, ability, targets, operation)?;
    validate_modifiers(catalog.schema_version(), ability, targets, instructions, operation)?;
    let uses_life_target = matches!(
        operation,
        Operation::LifeBatch { batch }
            if matches!(
                batch.losers,
                RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }
            )
    );
    let uses_token_recipient_target = matches!(
        operation,
        Operation::CreateToken {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        } | Operation::CreateTokenAmount {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        } | Operation::CreateTokenCopy {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        }
    );
    let uses_mill_target = matches!(
        operation,
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                player: crate::game::artifacts::library::MillPlayer::Target { .. }
                    | crate::game::artifacts::library::MillPlayer::TargetCurrentController { .. },
                ..
            } | LibraryInstruction::MillAndFollowup {
                player: crate::game::artifacts::library::MillPlayer::Target { .. }
                    | crate::game::artifacts::library::MillPlayer::TargetCurrentController { .. },
                ..
            }
        }
    );
    Ok(operation.target_slot().is_some()
        || uses_life_target
        || uses_token_recipient_target
        || uses_mill_target
        || matches!(
            operation,
            Operation::DoubleCountersOnTargets {
                announced_target_count: true,
                ..
            } | Operation::AddCountersToTargets {
                announced_target_count: true,
                ..
            }
        )
        || matches!(operation, Operation::CreaturePowerDamage { .. })
        || super::zone_results::is_creature_exile_body(operation)
        || super::zone_results::prior_zone_permanent_condition_target(operation).is_some())
}

pub(super) fn validate_version(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    operation: &Operation,
) -> Result<(), Error> {
    let expanded = matches!(
        operation,
        Operation::DamageAmount { .. }
            | Operation::DamageBatch { .. }
            | Operation::LifeBatch { .. }
            | Operation::DestructionBatch { .. }
            | Operation::OptionalControlled { .. }
            | Operation::AddSourceCounters { .. }
            | Operation::AddSourceCountersAmount { .. }
            | Operation::ModifySource { .. }
            | Operation::ModifyTargetDynamic { .. }
            | Operation::ModifySourceDynamic { .. }
            | Operation::ModifyBoundAttackerDynamic { .. }
            | Operation::ModifyBoundEntryObject { .. }
            | Operation::OfferGraftCounterMovement
            | Operation::ModifySourceCharacteristics { .. }
            | Operation::ModifySelectionCharacteristics { .. }
            | Operation::ModifyTargetCharacteristics { .. }
            | Operation::ModifySourceAttachment { .. }
            | Operation::UntapSourceAttachment { .. }
            | Operation::RegenerateSourceAttachment { .. }
            | Operation::AddCountersToAttached { .. }
            | Operation::GrantSourceAttachmentDeclarationRestriction { .. }
            | Operation::CreateTokenAmount { .. }
            | Operation::CreateToken {
                recipient: Some(_),
                ..
            }
    );
    if expanded && catalog.schema_version() < 3 {
        return Err(invalid_artifact(format!(
            "ability {} needs a versioned effect operand",
            ability.id
        )));
    }
    Ok(())
}
