//! Validate each authored effect once and produce its immutable executable operand.

use super::{invalid_artifact, stack_activation};
use crate::game::artifacts::effect_operands::{CanonicalEffect, normalize};
use crate::game::artifacts::instruction_path::{InstructionPath, visit_instruction_paths};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, CardType, Catalog,
    ControllerRelation, CounterKind, Keyword, ModeDefinition, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TriggerEvent,
};
use crate::game::events;
use crate::game::state::Zone;
use crate::game::wire::Error;

pub(crate) struct AdmittedInstruction {
    pub path: InstructionPath,
    pub operand: CanonicalEffect,
}

pub(crate) struct AdmissionFailure {
    pub path: Option<InstructionPath>,
    pub error: Error,
}

impl AdmissionFailure {
    fn body(error: Error) -> Self {
        Self { path: None, error }
    }

    fn instruction(path: &InstructionPath, error: Error) -> Self {
        Self {
            path: Some(path.clone()),
            error,
        }
    }
}

pub fn validate_ability_operations(
    catalog: &Catalog,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    admit_ability_body(catalog, ability, None).map_err(first_failure)?;
    for mode in &ability.modes {
        admit_ability_body(catalog, ability, Some(mode)).map_err(first_failure)?;
    }
    Ok(())
}

fn first_failure(failures: Vec<AdmissionFailure>) -> Error {
    failures
        .into_iter()
        .next()
        .map(|failure| failure.error)
        .unwrap_or_else(|| invalid_artifact("ability admission failed without a diagnostic"))
}

/// Catalog invokes this once per admitted body (or selected-mode definition).
/// Source schema and cross-definition references are already registered.
pub(crate) fn admit_ability_body(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    mode: Option<&ModeDefinition>,
) -> Result<Vec<AdmittedInstruction>, Vec<AdmissionFailure>> {
    let (targets, instructions, target_groups) = match mode {
        Some(mode) => (
            mode.targets.as_slice(),
            mode.instructions.as_slice(),
            mode.target_groups.as_slice(),
        ),
        None => (
            ability.targets.as_slice(),
            ability.instructions.as_slice(),
            ability.target_groups.as_slice(),
        ),
    };
    validate_header(catalog, ability, targets, instructions, target_groups)
        .map_err(|error| vec![AdmissionFailure::body(error)])?;
    let mut target_used = false;
    let mut result = Vec::new();
    let mut failures = Vec::new();
    let topology = visit_instruction_paths(instructions, |path, operation| {
        let checked = (|| {
            if catalog.schema_version() < 4 && operation.requires_v4() {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 4",
                ));
            }
            if matches!(
                operation,
                Operation::AdditionalLandPlay
                    | Operation::Library {
                        instruction: LibraryInstruction::RevealLandOrHand
                    }
            ) {
                return Err(invalid_artifact(
                    "effect requires authoritative land-play or library-disclosure support",
                ));
            }
            if catalog.schema_version() < 6 && operation.requires_v6() {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 6",
                ));
            }
            if matches!(
                operation,
                Operation::CreateTokenCopy { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::OfferOptionalManaPayment { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnLinkedExiled { .. }
                    | Operation::Transform { .. }
                    | Operation::MadnessCastChoice { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::AddMana { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::MoveSourceToOwnerZone { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::SearchNamedLibraryOrGraveyard { .. }
                    | Operation::Exploit
                    | Operation::TemptWithTheRing
                    | Operation::CumulativeUpkeep { .. }
                    | Operation::ScheduleDelayedTrigger { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ChooseMana { .. }
                    | Operation::Proliferate
                    | Operation::PlaceCountersOnSet { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::Bolster { .. }
                    | Operation::AddSourceTypesUntilEndOfTurn { .. }
                    | Operation::DeathReturnWithCounter { .. }
                    | Operation::Amass { .. }
                    | Operation::Populate
                    | Operation::CopyStackItem { .. }
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::Goad { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTop
            ) {
                operation.validate()?;
            }
            if matches!(operation, Operation::SoulbondChoice)
                && (mode.is_some()
                    || !path.children().is_empty()
                    || instructions != [Operation::SoulbondChoice]
                    || !targets.is_empty()
                    || ability.costs.is_some()
                    || !matches!(&ability.kind, AbilityKind::Triggered { event } if event.soulbond_role().is_some()))
            {
                return Err(invalid_artifact(
                    "soulbond requires its exact untargeted entry trigger and one choice",
                ));
            }
            if catalog.schema_version() < 5 && operation.requires_v5() {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 5",
                ));
            }
            let root = &instructions[path.root()];
            let ordered = matches!(
                root,
                Operation::Library { .. }
                    | Operation::Sequence { .. }
                    | Operation::Conditional { .. }
            );
            let graveyard_result =
                catalog.schema_version() >= 5 && super::zone_results::is_creature_exile_body(root);
            let prior_zone_sequence = catalog.schema_version() >= 6
                && super::zone_results::prior_zone_permanent_condition_target(root).is_some();
            let prior_zone_flat = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::Conditional {
                        condition:
                            crate::game::artifacts::instruction_path::EffectCondition::PriorZonePermanentCard {
                                slot, ..
                            },
                        ..
                    } if path
                        .root()
                        .checked_sub(1)
                        .and_then(|index| instructions.get(index))
                        .is_some_and(|prev| matches!(
                            prev,
                            Operation::Exile { target }
                                | Operation::Destroy { target }
                                | Operation::ReturnToHand { target }
                                | Operation::ShuffleTargetIntoOwnerLibrary { target }
                                if target == slot
                        ))
                );
            let prior_zone_result = prior_zone_sequence || prior_zone_flat;
            let public_condition_root = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::Conditional {
                        condition:
                            crate::game::artifacts::instruction_path::EffectCondition::PublicCondition(_),
                        ..
                    }
                );
            let paid_kicker_v6_root = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::Conditional {
                        condition:
                            crate::game::artifacts::instruction_path::EffectCondition::PaidKicker,
                        ..
                    }
                );
            let paid_kicker_general_child = paid_kicker_v6_root
                && !path.children().is_empty()
                && !matches!(
                    operation,
                    Operation::Library { .. }
                        | Operation::Conditional { .. }
                        | Operation::Sequence { .. }
                        | Operation::Draw { .. }
                        | Operation::DrawFor { .. }
                        | Operation::GainLife { .. }
                        | Operation::AddCounters { .. }
                        | Operation::AddSourceCounters { .. }
                );
            if ordered
                && !graveyard_result
                && !prior_zone_result
                && !public_condition_root
                && !paid_kicker_general_child
            {
                if catalog.schema_version() < 4 {
                    return Err(invalid_artifact(
                        "ordered and library operands require the current artifact version",
                    ));
                }
                validate_ordered_leaf(
                    ability,
                    targets,
                    operation,
                    path.children().len(),
                    catalog.schema_version(),
                )?;
                if matches!(
                    operation,
                    Operation::TapTarget { .. }
                        | Operation::Detain { .. }
                        | Operation::Suspect { .. }
                        | Operation::ProhibitNextUntap { .. }
                        | Operation::CreateToken {
                            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                            ..
                        }
                ) && !matches!(root, Operation::Sequence { .. })
                {
                    return Err(invalid_artifact(
                        "ordered tap, detain, suspect, untap prohibition, and targeted token children require a sequence",
                    ));
                }
                if catalog.schema_version() >= 6
                    && !path.children().is_empty()
                    && matches!(root, Operation::Sequence { .. })
                {
                    if operation.target_slot().is_some()
                        || matches!(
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
                        )
                    {
                        validate_target_reference(catalog, ability, targets, operation, None)?;
                        target_used = true;
                    }
                    if let Some(token) = operation.token_definition()
                        && catalog.token(token).is_none()
                    {
                        return Err(invalid_artifact(format!(
                            "ability {} has no token definition for {token}",
                            ability.id
                        )));
                    }
                }
            }
            if public_condition_root
                && path.children().is_empty()
                && let Operation::Conditional {
                    condition:
                        condition @ crate::game::artifacts::instruction_path::EffectCondition::PublicCondition(_),
                    then_body,
                    else_body,
                } = operation
            {
                condition.validate()?;
                if !is_resolving_kind(&ability.kind)
                    || (then_body.is_empty() && else_body.is_empty())
                    || then_body
                        .iter()
                        .chain(else_body.iter())
                        .any(|child| matches!(child, Operation::Conditional { .. }))
                {
                    return Err(invalid_artifact(
                        "public condition requires a resolving frame, non-empty branch, and no nested conditional",
                    ));
                }
            }
            if prior_zone_result
                && let Operation::Conditional {
                    condition:
                        condition @ crate::game::artifacts::instruction_path::EffectCondition::PriorZonePermanentCard {
                            slot, ..
                        },
                    then_body,
                    else_body,
                } = operation
            {
                condition.validate()?;
                if !(is_spell_or_triggered(&ability.kind) || stack_activation(&ability.kind))
                    || usize::from(*slot) >= targets.len()
                    || (then_body.is_empty() && else_body.is_empty())
                {
                    return Err(invalid_artifact(
                        "prior-zone permanent condition requires a resolving frame, bound target slot, and non-empty branch",
                    ));
                }
            }
            let v6_branch_root = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::OfferOptionalManaPayment { .. }
                        | Operation::OfferOptionalPayment { .. }
                        | Operation::ChooseOption { .. }
                        | Operation::CounterStackFollowup { .. }
                        | Operation::Conditional {
                            condition:
                                crate::game::artifacts::instruction_path::EffectCondition::PaidKicker,
                            ..
                        }
                );
            if path.children().is_empty()
                || matches!(root, Operation::OptionalControlled { .. })
                || prior_zone_result
                || public_condition_root
                || v6_branch_root
            {
                let previous = if (public_condition_root || v6_branch_root)
                    && !path.children().is_empty()
                {
                    if let [child] = path.children()
                        && let Some(slot) = usize::from(child.slot).checked_sub(1)
                    {
                        child.branch.body(root).and_then(|body| body.get(slot))
                    } else if matches!(root, Operation::CounterStackFollowup { .. }) {
                        Some(root)
                    } else {
                        None
                    }
                } else {
                    path.root()
                        .checked_sub(1)
                        .and_then(|index| instructions.get(index))
                };
                target_used |= validate_root(
                    catalog,
                    ability,
                    targets,
                    instructions,
                    target_groups,
                    operation,
                    previous,
                )?;
            }
            normalize(operation.clone())
        })();
        match checked {
            Ok(operand) => result.push(AdmittedInstruction {
                path: path.clone(),
                operand,
            }),
            Err(error) => failures.push(AdmissionFailure::instruction(path, error)),
        }
    });
    if let Err(error) = topology {
        failures.push(AdmissionFailure::body(invalid_artifact(error)));
    }
    if failures.is_empty()
        && let Err(error) = validate_target_use(catalog, ability, targets, target_used)
    {
        failures.push(AdmissionFailure::body(error));
    }
    if failures.is_empty() {
        Ok(result)
    } else {
        Err(failures)
    }
}

fn is_spell_or_triggered(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Spell | AbilityKind::OverloadedSpell { .. } | AbilityKind::Triggered { .. }
    )
}

fn is_resolving_kind(kind: &AbilityKind) -> bool {
    is_spell_or_triggered(kind) || stack_activation(kind)
}

fn is_attack_occurrence_binding(version: u16, kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Attacked { .. } | TriggerEvent::SelfAttacked
        }
    ) || (version >= 6
        && matches!(
            kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription)
            } if matches!(subscription.timing, events::Timing::Attack { .. })
                && subscription.cardinality == events::Cardinality::EachMember
        ))
}

fn is_granted_equip(version: u16, kind: &AbilityKind) -> bool {
    version >= 6
        && matches!(
            kind,
            AbilityKind::GrantedEquip { activation }
                if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Sorcery
                    && activation.access
                        == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                    && !activation.cost.tap_source
                    && !activation.cost.sacrifice_source
        )
}

fn battlefield_only(predicate: &ObjectPredicate) -> bool {
    predicate.zones == [Zone::Battlefield]
}

fn validate_battlefield_predicate(predicate: &ObjectPredicate, detail: &str) -> Result<(), Error> {
    predicate.validate()?;
    if !battlefield_only(predicate) {
        return Err(invalid_artifact(detail));
    }
    Ok(())
}

fn validate_header(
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
                    // Parity with artifacts/validation.rs::is_v6_prelude_creature_power_damage_pair.
                    || (targets.len() == 2
                        && matches!(
                            instructions,
                            [
                                Operation::ModifyTarget { target: 0, .. }
                                    | Operation::AddCounters { target: 0, .. }
                                    | Operation::Proliferate,
                                Operation::CreaturePowerDamage {
                                    source: 0,
                                    recipient: 1,
                                    ..
                                }
                            ]
                        )))));
    let multi_target_limit = if catalog.schema_version() >= 6 {
        instructions.iter().find_map(|operation| match operation {
            Operation::ReanimateTargets { targets: slots, .. }
            | Operation::ExileTargets { targets: slots }
            | Operation::LinkedExileSetup {
                subject:
                    crate::game::artifacts::instruction::LinkedExileSubject::Targets { slots },
                ..
            } => Some(slots.len().min(4)),
            Operation::Sequence { body }
                if !body.is_empty()
                    && body.iter().all(|child| {
                        matches!(
                            child,
                            Operation::TapTarget { .. }
                                | Operation::Detain { .. }
                                | Operation::Suspect { .. }
                                | Operation::ProhibitNextUntap { .. }
                        )
                    }) =>
            {
                Some(body.len().min(4))
            }
            Operation::CreateTokenCopy {
                target,
                origin,
                recipient: Some(RecipientRef::AnnouncedTarget { slot }),
                ..
            } if !matches!(
                origin,
                crate::game::artifacts::instruction::CopySpecOrigin::Source
            ) && *slot != *target =>
            {
                Some(2)
            }
            _ => None,
        })
    } else {
        None
    };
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

fn validate_root(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
    previous: Option<&Operation>,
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
    validate_amounts(catalog, ability, operation)?;
    validate_target_reference(catalog, ability, targets, operation, previous)?;
    validate_damage(catalog, ability, targets, operation)?;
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
                player: crate::game::artifacts::library::MillPlayer::Target { .. },
                ..
            }
        }
    );
    Ok(operation.target_slot().is_some()
        || uses_life_target
        || uses_token_recipient_target
        || uses_mill_target
        || matches!(operation, Operation::CreaturePowerDamage { .. })
        || super::zone_results::is_creature_exile_body(operation)
        || super::zone_results::prior_zone_permanent_condition_target(operation).is_some())
}

fn validate_version(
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
            | Operation::ModifySource { .. }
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

fn validate_amounts(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    operation: &Operation,
) -> Result<(), Error> {
    for amount in operation.amount_operands() {
        amount.validate()?;
        if catalog.schema_version() < 6 && amount.requires_v6() {
            return Err(invalid_artifact(
                "effect amount operand requires artifact schema 6",
            ));
        }
        if matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
            && (catalog.schema_version() < 4
                || !matches!(ability.kind, AbilityKind::Spell)
                || !ability
                    .costs
                    .as_ref()
                    .is_some_and(|costs| costs.x_units > 0))
        {
            return Err(invalid_artifact(
                "X operand lacks its exact declared spell price",
            ));
        }
        if let AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) = amount
            && (catalog.schema_version() < 6
                || !matches!(ability.kind, AbilityKind::Spell)
                || !ability
                    .costs
                    .as_ref()
                    .is_some_and(|costs| costs.addons.iter().any(|addon| addon.slot == *slot)))
        {
            return Err(invalid_artifact(
                "paid addon quantity lacks its declared spell addon slot",
            ));
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)
        ) {
            return Err(invalid_artifact(format!(
                "ability {} lacks the declared amount scope",
                ability.id
            )));
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
        ) && !matches!(operation, Operation::GainLifeAmount { .. })
        {
            return Err(invalid_artifact(
                "retained zone result is outside its authorized life operand",
            ));
        }
        if let AmountExpr::Captured(BoundAmountRef::PaidObject { slot, .. }) = amount {
            if !ability
                .costs
                .as_ref()
                .and_then(|cost| cost.object(*slot))
                .is_some_and(|object| {
                    matches!(
                        object,
                        crate::game::artifacts::cost::ObjectCost::Sacrifice { .. }
                    )
                })
            {
                return Err(invalid_artifact(
                    "paid amount requires its declared creature sacrifice slot",
                ));
            }
        }
    }
    Ok(())
}

fn validate_target_reference(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
    previous: Option<&Operation>,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    if let Operation::ReanimateTargets { targets: slots, .. }
    | Operation::ExileTargets { targets: slots }
    | Operation::LinkedExileSetup {
        subject: crate::game::artifacts::instruction::LinkedExileSubject::Targets { slots },
        ..
    } = operation
    {
        for &slot in slots {
            let slot = usize::from(slot);
            let requirement = targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            if !operation_target_is_supported(operation, requirement, catalog.schema_version()) {
                return Err(invalid_artifact(format!(
                    "ability {} has an incompatible target for {operation:?}",
                    ability.id
                )));
            }
        }
        return Ok(());
    }
    if let Some(slot) = operation.target_controller_slot() {
        if !previous.is_some_and(|previous| {
            (matches!(
                previous,
                Operation::Destroy { .. }
                    | Operation::DestructionBatch { .. }
                    | Operation::Exile { .. }
            ) || (catalog.schema_version() >= 6
                && matches!(
                    previous,
                    Operation::CounterStackTarget { .. }
                        | Operation::CounterStackFollowup { .. }
                        | Operation::Damage { .. }
                )))
                && previous.target_slot() == Some(slot)
        }) {
            return Err(invalid_artifact(
                "target-controller token lacks preceding destruction or exile of the same target",
            ));
        }
    }
    if let Some(slot) = operation.target_slot() {
        let requirement = targets.get(slot).ok_or_else(|| {
            invalid_artifact(format!(
                "ability {} refers to missing target slot {slot}",
                ability.id
            ))
        })?;
        let graveyard_exile = matches!(operation, Operation::Exile { .. })
            && matches!(requirement, TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]);
        let widened_exile = matches!(operation, Operation::Exile { .. })
            && matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Battlefield] && !battlefield_creature(predicate));
        let unqualified_mentor = matches!(requirement, TargetRequirement::MentorAttackingCreature)
            && (catalog.schema_version() < 5
                || !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ));
        let graveyard_exile_allowed = matches!(ability.kind, AbilityKind::Spell)
            || (catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                                | TriggerEvent::SelfAttacked
                        }
                    )
                    || is_self_tap(&ability.kind)
                    || is_self_death(&ability.kind)
                    || is_self_left_battlefield(&ability.kind)));
        if !operation_target_is_supported(operation, requirement, catalog.schema_version())
            || unqualified_mentor
            || (graveyard_exile && (!current || !graveyard_exile_allowed))
            || (widened_exile && catalog.schema_version() < 5)
            || (!current
                && matches!(operation, Operation::ReturnToHand { .. })
                && matches!(requirement, TargetRequirement::Object { predicate } if !battlefield_creature(predicate)))
        {
            return Err(invalid_artifact(format!(
                "ability {} has an incompatible target for {operation:?}",
                ability.id
            )));
        }
    }
    Ok(())
}

fn validate_damage(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    match operation {
        Operation::Damage { .. } | Operation::DamageAmount { .. }
            if !has_targeted_damage_frame(catalog, ability) =>
        {
            return Err(Error::unsupported(
                "damage.nonspell_source",
                ability.id.as_str(),
                "targeted damage requires a spell, a sealed self-entry trigger, or a sealed V3 activation",
            ));
        }
        Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        } if !current
            || *amount == 0
            || !targets.is_empty()
            || !tapped_controller_source(&ability.kind) =>
        {
            return Err(invalid_artifact(
                "controller damage requires its exact committed self-tap subscription",
            ));
        }
        Operation::DamageTo { recipient, .. }
            if !matches!(
                recipient,
                RecipientRef::DeclaredAttack | RecipientRef::Controller
            ) =>
        {
            return Err(invalid_artifact(
                "retained damage recipient is not its declared attack",
            ));
        }
        Operation::DamageTo {
            recipient: RecipientRef::DeclaredAttack,
            ..
        } if !is_attack_occurrence_binding(catalog.schema_version(), &ability.kind) => {
            return Err(invalid_artifact(format!(
                "ability {} lacks an attack occurrence binding",
                ability.id
            )));
        }
        Operation::DamageBatch { batch }
            if !batch.has_closed_groups()
                || !(is_spell_or_triggered(&ability.kind)
                    || (catalog.schema_version() >= 6 && stack_activation(&ability.kind))) =>
        {
            return Err(invalid_artifact(
                "scoped damage lacks a proved source or disjoint group",
            ));
        }
        _ => {}
    }
    Ok(())
}

fn validate_behavior(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    if let Some(token) = operation.token_definition()
        && catalog.token(token).is_none()
    {
        return Err(invalid_artifact(format!(
            "ability {} has no token definition for {token}",
            ability.id
        )));
    }
    match operation {
        Operation::CounterStackTarget { target, .. }
        | Operation::CounterStackFollowup { target, .. } => {
            let allowed_kind = matches!(ability.kind, AbilityKind::Spell)
                || (catalog.schema_version() >= 6
                    && (matches!(ability.kind, AbilityKind::Triggered { .. })
                        || matches!(
                            &ability.kind,
                            AbilityKind::Activated { activation }
                                if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                                    && activation.result == ActivationResult::Stack
                        )));
            let self_spell_target = matches!(ability.kind, AbilityKind::Spell)
                && matches!(
                    targets.get(usize::from(*target)),
                    Some(TargetRequirement::StackSpell {
                        exclude_self: false,
                        ..
                    })
                );
            if !allowed_kind || self_spell_target {
                return Err(invalid_artifact(format!(
                    "ability {} is outside the supported spell counter form",
                    ability.id
                )));
            }
        }
        Operation::AttachSource { .. }
            if !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && (activation.timing == ActivationTiming::Sorcery
                        || (catalog.schema_version() >= 6
                            && activation.timing == ActivationTiming::Priority
                            && activation.access
                                == crate::game::artifacts::activation::ActivationAccess::BattlefieldController))
                    && !activation.cost.tap_source && !activation.cost.sacrifice_source)
                && !is_granted_equip(catalog.schema_version(), &ability.kind)
                && !(catalog.schema_version() >= 3
                    && matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                        }
                    ))
                && !(catalog.schema_version() >= 6
                    && matches!(
                        &ability.kind,
                        AbilityKind::Triggered { event }
                            if !matches!(event, TriggerEvent::DelayedBoundary { .. })
                    )) =>
        {
            return Err(invalid_artifact(format!(
                "ability {} does not have a supported equip payment",
                ability.id
            )));
        }
        Operation::GainLife { amount } if i32::try_from(*amount).is_err() => {
            return Err(invalid_artifact(format!(
                "ability {} has a life gain outside the signed life range",
                ability.id
            )));
        }
        Operation::CreateToken {
            count, recipient, ..
        } => {
            if *count == 0 {
                return Err(invalid_artifact("token creation count must be positive"));
            }
            if recipient.as_ref().is_some_and(|value| {
                !matches!(
                    value,
                    RecipientRef::Controller
                        | RecipientRef::TargetController { .. }
                        | RecipientRef::AllPlayers
                        | RecipientRef::Opponents
                ) && !(catalog.schema_version() >= 6
                    && matches!(value, RecipientRef::AnnouncedTarget { .. }))
            }) {
                return Err(invalid_artifact(
                    "token creation has an unsupported controller binding",
                ));
            }
            if let Some(RecipientRef::AnnouncedTarget { slot }) = recipient
                && !matches!(
                    targets.get(usize::from(*slot)),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                )
            {
                return Err(invalid_artifact(
                    "token creation recipient target must name a declared player slot",
                ));
            }
        }
        Operation::CreateTokenAmount { recipient, .. }
        | Operation::CreateTokenCopy { recipient, .. } => {
            if recipient.as_ref().is_some_and(|value| {
                !matches!(
                    value,
                    RecipientRef::Controller
                        | RecipientRef::TargetController { .. }
                        | RecipientRef::AllPlayers
                        | RecipientRef::Opponents
                ) && !(catalog.schema_version() >= 6
                    && matches!(value, RecipientRef::AnnouncedTarget { .. }))
            }) {
                return Err(invalid_artifact(
                    "token creation has an unsupported controller binding",
                ));
            }
            if let Some(RecipientRef::AnnouncedTarget { slot }) = recipient
                && !matches!(
                    targets.get(usize::from(*slot)),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                )
            {
                return Err(invalid_artifact(
                    "token creation recipient target must name a declared player slot",
                ));
            }
        }
        Operation::ProhibitNextUntap { steps, .. } => {
            if !matches!(*steps, 1 | 2) || !is_resolving_kind(&ability.kind) {
                return Err(invalid_artifact(
                    "next-untap prohibition requires 1 or 2 steps on a resolving ability",
                ));
            }
        }
        Operation::Transform { target: None }
            if matches!(
                ability.kind,
                AbilityKind::Spell | AbilityKind::OverloadedSpell { .. }
            ) =>
        {
            return Err(invalid_artifact(
                "self-transform requires a permanent ability frame",
            ));
        }
        Operation::MadnessCastChoice { .. }
            if !matches!(ability.kind, AbilityKind::Triggered { .. }) =>
        {
            return Err(invalid_artifact(
                "madness cast choice requires a triggered exile frame",
            ));
        }
        Operation::CreateTokenAttackThisCombat { token } => {
            let creature = catalog.token(token).is_some_and(is_creature_token);
            let beginning_combat = matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub)
                } if matches!(
                    sub.timing,
                    events::Timing::Step {
                        step: crate::game::scheduler::Step::BeginningCombat,
                        ..
                    }
                )
            );
            if !creature || !beginning_combat {
                return Err(invalid_artifact(
                    "attack-this-combat token requires a creature token and beginning-combat trigger",
                ));
            }
        }
        Operation::CreateTokenFightOpponents { token } => {
            if !targets.is_empty() || !catalog.token(token).is_some_and(is_creature_token) {
                return Err(invalid_artifact(
                    "fight-cohort token requires an untargeted creature token definition",
                ));
            }
        }
        Operation::DrawEachPlayer { amount } if *amount == 0 => {
            return Err(invalid_artifact("draw-each-player amount must be positive"));
        }
        Operation::RemoveAllCounters { predicate, .. } => {
            validate_battlefield_predicate(
                predicate,
                "counter removal predicate is outside the battlefield",
            )?;
        }
        Operation::LifeBatch { batch } => {
            if !life_batch_recipients_admitted(catalog.schema_version(), batch)
                || !(is_spell_or_triggered(&ability.kind)
                    || (catalog.schema_version() >= 6 && stack_activation(&ability.kind)))
            {
                return Err(invalid_artifact(
                    "scoped life lacks a proved source or recipients",
                ));
            }
            if batch.losers == RecipientRef::DeclaredAttack
                && !is_attack_occurrence_binding(catalog.schema_version(), &ability.kind)
            {
                return Err(invalid_artifact(format!(
                    "ability {} lacks an attack occurrence binding",
                    ability.id
                )));
            }
            if matches!(batch.losers, RecipientRef::TargetController { .. })
                && catalog.schema_version() < 6
            {
                return Err(invalid_artifact(
                    "target-controller life loss requires artifact schema 6",
                ));
            }
            if let RecipientRef::AnnouncedTarget { slot } = batch.losers
                && !matches!(
                    targets.get(usize::from(slot)),
                    Some(TargetRequirement::Player)
                )
                && !(catalog.schema_version() >= 6
                    && matches!(
                        targets.get(usize::from(slot)),
                        Some(TargetRequirement::OpponentPlayer)
                    ))
            {
                return Err(invalid_artifact(
                    "scoped life target must name a declared player slot",
                ));
            }
        }
        Operation::DestructionBatch { batch } if !batch.has_closed_recipients() => {
            return Err(invalid_artifact("destruction lacks a closed permanent set"));
        }
        Operation::OptionalControlled { optional }
            if matches!(optional.actor, RecipientRef::TargetController { .. }) =>
        {
            if !optional.has_closed_body()
                || !matches!(ability.kind, AbilityKind::Spell)
                || targets.len() != 1
                || catalog.schema_version() < 6
            {
                return Err(invalid_artifact(
                    "affected optional search needs its exact departed controller",
                ));
            }
        }
        Operation::OptionalControlled { optional }
            if !optional.has_closed_body()
                || (if catalog.schema_version() >= 6 {
                    optional.body[0].target_slot().is_some() && targets.is_empty()
                } else {
                    optional.body[0].target_slot().is_some() != !targets.is_empty()
                })
                || (!targets.is_empty()
                    && if catalog.schema_version() >= 6 {
                        !is_resolving_kind(&ability.kind)
                    } else {
                        !current
                            || !matches!(
                                ability.kind,
                                AbilityKind::Triggered {
                                    event: TriggerEvent::SelfEnteredBattlefield
                                }
                            ) && !(catalog.schema_version() >= 5
                                && is_self_death(&ability.kind))
                    }) =>
        {
            return Err(invalid_artifact(
                "optional instruction lacks its proved controller or closed free body",
            ));
        }
        Operation::AddSourceCounters { .. }
            if !matches!(ability.kind, AbilityKind::Triggered { .. })
                && !(catalog.schema_version() >= 5 && stack_activation(&ability.kind)) =>
        {
            return Err(invalid_artifact(
                "source counter lacks its triggered battlefield binding",
            ));
        }
        _ => {}
    }
    Ok(())
}

fn validate_modifiers(
    version: u16,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    operation: &Operation,
) -> Result<(), Error> {
    match operation {
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            if let Some(predicate) = condition {
                validate_battlefield_predicate(
                    predicate,
                    "target modifier condition is outside the battlefield",
                )?;
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid temporary target modifier"));
            }
        }
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            predicate.validate()?;
            let keyword_only = modifier.power == 0 && modifier.toughness == 0;
            if !battlefield_only(predicate)
                || (!keyword_only
                    && !battlefield_creature(predicate)
                    && !subtype_only_selection_v6(version, predicate))
                || !modifier.is_valid()
            {
                return Err(invalid_artifact(
                    "invalid fixed creature selection modifier",
                ));
            }
        }
        Operation::ModifySelectionDynamic {
            predicate,
            keywords,
            ..
        } => {
            validate_battlefield_predicate(
                predicate,
                "dynamic selection modifier predicate is outside the battlefield",
            )?;
            if (!battlefield_creature(predicate)
                && !subtype_only_selection_v6(version, predicate))
                || !super::modifiers::keywords_unique(keywords)
                || (version < 6 && keywords.iter().copied().any(Keyword::requires_v6))
            {
                return Err(invalid_artifact(
                    "invalid dynamic creature selection modifier",
                ));
            }
        }
        Operation::ModifySource { modifier } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            let targeted_return = version >= 6
                && stack_activation(&ability.kind)
                && admits_return_then_indestructible(targets, instructions);
            if !modifier.is_valid() || !(untargeted || targeted_return) {
                return Err(invalid_artifact(
                    "fixed source modifier lacks a supported source frame",
                ));
            }
        }
        _ => {}
    }
    Ok(())
}

fn subtype_only_selection_v6(version: u16, predicate: &ObjectPredicate) -> bool {
    version >= 6
        && predicate.types_all.is_empty()
        && predicate.types_any.is_empty()
        && (!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
        && !predicate.types_none.contains(&CardType::Creature)
}

fn admits_return_then_indestructible(
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> bool {
    let controlled_human = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        subtypes_any: vec![String::from("human")],
        ..ObjectPredicate::default()
    };
    matches!(targets, [TargetRequirement::Object { predicate }] if predicate == &controlled_human)
        && matches!(instructions,
            [Operation::ReturnToHand { target: 0 }, Operation::ModifySource { modifier }]
                if modifier.power == 0 && modifier.toughness == 0
                    && modifier.keywords == [Keyword::Indestructible])
}

fn validate_target_use(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    uses_target: bool,
) -> Result<(), Error> {
    let aura_target = matches!(ability.kind, AbilityKind::Spell)
        && targets.len() == 1
        && catalog
            .card_for_ability(&ability.id)
            .is_some_and(|card| card.aura_enchant.is_some());
    if !targets.is_empty() && !uses_target && !aura_target {
        return Err(invalid_artifact(format!(
            "ability {} declares an unused target",
            ability.id
        )));
    }
    Ok(())
}

fn validate_result_operands(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    use crate::game::combat::creature_damage::CreatureDamageMode;
    let source = matches!(ability.kind, AbilityKind::Spell);
    let supported = match operation {
        Operation::OptionalControlled { optional }
            if matches!(optional.actor, RecipientRef::TargetController { .. }) =>
        {
            source
                && matches!(instructions, [Operation::Exile {target:0}, Operation::OptionalControlled {optional: actual}] if actual == optional)
        }
        Operation::CounterUnlessPaid { price, .. } => {
            source && price.generic > 0 && price.colored == [0; 6]
        }
        Operation::ControlledAttachmentSet { target } => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
            use crate::game::scheduler::Step;
            catalog.schema_version() >= 6
                && *target == 0
                && targets == [TargetRequirement::PermanentOrPlayer]
                && matches!(instructions, [Operation::ControlledAttachmentSet { target: 0 }])
                && ability.costs.is_none()
                && ability.modes.is_empty()
                && ability.target_groups.is_empty()
                && matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step { step: Step::BeginningCombat, player: StepPlayer::Controller(PlayerRelation::Controller) },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    })
                })
        }
        Operation::AddOneMana => {
            targets.is_empty() && matches!(ability.kind, AbilityKind::Triggered { .. })
        }
        Operation::AllocatedDamage { allocation } => {
            use crate::game::artifacts::action_targets::{
                TargetCount, TargetDivisionKind, TargetDivisionTotal,
            };
            use crate::game::artifacts::allocated_damage::AllocatedDamage;
            if !source || !targets.is_empty() || instructions.len() != 1 {
                return Err(invalid_artifact(
                    "allocated damage needs one exact resolving spell group",
                ));
            }
            let [group] = target_groups else {
                return Err(invalid_artifact(
                    "allocated damage needs its one authored damageable group",
                ));
            };
            let damageable_req = matches!(
                group.requirement,
                TargetRequirement::AnyTarget
                    | TargetRequirement::Creature
                    | TargetRequirement::Player
                    | TargetRequirement::PlayerOrPlaneswalker
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::OpponentPlayerOrPlaneswalker
                    | TargetRequirement::CreatureOrPlaneswalker
                    | TargetRequirement::Planeswalker
                    | TargetRequirement::Battle
            ) || (catalog.schema_version() >= 6
                && matches!(
                    &group.requirement,
                    TargetRequirement::Object { predicate } if battlefield_creature(predicate)
                ));
            let declared_x = ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0);
            group.id == allocation.group()
                && damageable_req
                && match allocation {
                    AllocatedDamage::Split { total, .. } => {
                        let legacy_division =
                            group.division == Some(*total) && group.division_spec.is_none();
                        let spec_division = group.division.is_none()
                            && matches!(
                                &group.division_spec,
                                Some(spec)
                                    if spec.kind == TargetDivisionKind::Damage
                                        && spec.total == TargetDivisionTotal::Fixed(*total)
                            );
                        (legacy_division || spec_division)
                            && matches!(
                                group.count,
                                TargetCount::Range {
                                    minimum: 1,
                                    maximum
                                } | TargetCount::Fixed(maximum)
                                    if maximum > 0 && u32::from(maximum) <= *total
                            )
                    }
                    AllocatedDamage::SplitAmount { total, .. } => {
                        group.division.is_none()
                            && matches!(
                                &group.division_spec,
                                Some(spec)
                                    if spec.kind == TargetDivisionKind::Damage
                                        && match (&spec.total, total) {
                                            (
                                                TargetDivisionTotal::AnnouncedX {
                                                    increment: 0,
                                                    double_from: None,
                                                },
                                                AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                                            ) => declared_x,
                                            (
                                                TargetDivisionTotal::Fixed(expected),
                                                AmountExpr::Fixed(actual),
                                            ) => i32::try_from(*expected).ok() == Some(*actual),
                                            _ => false,
                                        }
                            )
                    }
                    AllocatedDamage::MultiKickerEach {
                        kicker_slot,
                        amount,
                        ..
                    } => {
                        group.division.is_none()
                            && group.division_spec.is_none()
                            && group.count
                                == TargetCount::PaidAddon {
                                    slot: *kicker_slot,
                                    base: 1,
                                }
                            && ability
                                .costs
                                .as_ref()
                                .is_some_and(|cost| {
                                    cost.addons.iter().any(|addon| addon.slot == *kicker_slot)
                                })
                            && matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                            && declared_x
                    }
                    AllocatedDamage::EachTarget { .. } => {
                        group.division.is_none() && group.division_spec.is_none()
                    }
                }
        }
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::BattlefieldCreaturesToHand,
        } => source && targets.is_empty(),
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::OpponentsGraveyardsToExile,
        } => targets.is_empty() && stack_activation(&ability.kind),
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::Filtered {
                    origin,
                    destination,
                    axis,
                    scope,
                    exclude_source,
                    predicate,
                },
        } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && (matches!(
                    (*origin, *destination, *axis),
                    (
                        Zone::Graveyard,
                        Zone::Exile,
                        crate::game::artifacts::instruction::PublicZoneRelationAxis::Owner
                    ) | (Zone::Battlefield, Zone::Hand | Zone::Exile, _)
                ) || (matches!(
                    (*origin, *destination, *axis),
                    (
                        Zone::Graveyard,
                        Zone::Hand,
                        crate::game::artifacts::instruction::PublicZoneRelationAxis::Owner
                    )
                ) && !*exclude_source))
                && predicate.validate().is_ok()
                && match scope {
                    crate::game::artifacts::instruction::PublicZoneSeatScope::TargetPlayer {
                        slot,
                    } => targets
                        .get(usize::from(*slot))
                        .is_some_and(|req| {
                            matches!(
                                req,
                                TargetRequirement::Player | TargetRequirement::OpponentPlayer
                            )
                        }),
                    _ => true,
                }
        }
        Operation::UntapTarget { .. } => {
            if catalog.schema_version() >= 6 {
                is_resolving_kind(&ability.kind)
            } else {
                stack_activation(&ability.kind)
            }
        }
        Operation::Explore => {
            targets.is_empty()
                && (matches!(ability.kind, AbilityKind::Triggered { .. })
                    || stack_activation(&ability.kind))
        }
        Operation::UntapSource => {
            catalog.schema_version() >= 6
                && (matches!(ability.kind, AbilityKind::Triggered { .. })
                    || stack_activation(&ability.kind))
        }
        Operation::CreateTokenThenAttachSource { .. } => {
            targets.is_empty()
                && catalog
                    .card_for_ability(&ability.id)
                    .is_some_and(|card| card.subtypes.iter().any(|subtype| subtype == "equipment"))
                && matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield
                    }
                )
        }
        Operation::Sequence { .. } if super::zone_results::is_creature_exile_body(operation) => {
            stack_activation(&ability.kind)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::DrawFor { recipient, .. } => {
            (source && super::zone_results::is_retained_draw_body(targets, instructions))
                || (catalog.schema_version() >= 6
                    && matches!(recipient, RecipientRef::AnnouncedTarget { .. })
                    && (is_spell_or_triggered(&ability.kind) || stack_activation(&ability.kind)))
        }
        Operation::ShuffleTargetIntoOwnerLibrary { .. } => {
            let reveal_pair = source
                && matches!(
                    instructions,
                    [
                        Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
                        Operation::RevealLibraryTopFor {
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ]
                )
                && matches!(targets, [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield]);
            let v6_standalone = catalog.schema_version() >= 6
                && is_spell_or_triggered(&ability.kind)
                && matches!(
                    instructions,
                    [Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }]
                )
                && matches!(
                    targets,
                    [target]
                        if matches!(
                            target,
                            TargetRequirement::Creature
                                | TargetRequirement::CreatureOrPlaneswalker
                                | TargetRequirement::Planeswalker
                                | TargetRequirement::Battle
                        ) || matches!(
                            target,
                            TargetRequirement::Object { predicate } if battlefield_only(predicate)
                        ) || matches!(
                            target,
                            TargetRequirement::ObjectAlternatives { predicates }
                                if !predicates.is_empty() && predicates.iter().all(battlefield_only)
                        )
                );
            reveal_pair || v6_standalone
        }
        Operation::RevealLibraryTopFor { .. } => {
            source
                && matches!(
                    instructions,
                    [
                        Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
                        Operation::RevealLibraryTopFor {
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ]
                )
                && matches!(targets, [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield])
        }
        Operation::ExtraTurn {
            recipient: RecipientRef::Controller,
        } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && is_resolving_kind(&ability.kind)
        }
        Operation::ExtraTurn {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
        } => {
            source
                && if catalog.schema_version() >= 6 {
                    matches!(
                        targets,
                        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
                    )
                } else {
                    targets == [TargetRequirement::Player] && instructions.len() == 1
                }
        }
        Operation::ExtraTurn { .. } => false,
        Operation::SkipNextTurn {
            recipient: RecipientRef::Controller,
        } => {
            source
                && targets.is_empty()
                && matches!(
                    instructions,
                    [
                        Operation::Draw { amount: 4 },
                        Operation::SkipNextTurn {
                            recipient: RecipientRef::Controller
                        }
                    ]
                )
        }
        Operation::SkipNextTurn { .. } => false,
        Operation::ReanimateSourceTapped => {
            targets.is_empty()
                && instructions.len() == 1
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.access == crate::game::artifacts::activation::ActivationAccess::OwnGraveyard
                    && activation.result == ActivationResult::Stack)
        }
        Operation::Regenerate { target } => {
            if catalog.schema_version() >= 6 {
                instructions == [Operation::Regenerate { target: *target }]
                    && targets == [TargetRequirement::Creature]
                    && matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                            && activation.timing == ActivationTiming::Priority
                            && activation.result == ActivationResult::Stack)
            } else {
                has_selected_sacrifice(ability)
            }
        }
        Operation::RegenerateSource => {
            targets.is_empty()
                && instructions == [Operation::RegenerateSource]
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && (catalog.schema_version() >= 6 || activation.cost.costs_mana())
                        && !activation.cost.reserves_source()
                        && (catalog.schema_version() >= 6 || activation.requirements.is_empty()))
        }
        Operation::GrantDeclarationRestriction { restriction, .. } => {
            restriction.validate(catalog.schema_version())?;
            stack_activation(&ability.kind)
                || matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield
                    }
                )
                || (catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind))
        }
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            restriction.validate(catalog.schema_version())?;
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::AddSourceTypesUntilEndOfTurn { .. } => {
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::DeathReturnWithCounter { entry_counter } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && matches!(
                    entry_counter,
                    CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne
                )
                && matches!(ability.kind, AbilityKind::Triggered { .. })
        }
        Operation::Amass { amount, subtype } => {
            catalog.schema_version() >= 6
                && !subtype.is_empty()
                && amount.validate().is_ok()
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::Populate => {
            catalog.schema_version() >= 6
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::CopyStackItem {
            source: _,
            target_mode: _,
        } => catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind),
        Operation::PhaseOutPermanent { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::Goad {
            target: _,
            rest_of_game: _,
        } => catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind),
        Operation::Detain { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::Suspect { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::ManifestTop => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::Echo { price } => {
            instructions.len() == 1
                && targets.is_empty()
                && (price.generic != 0 || price.colored != [0; 6])
                && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
                    if matches!(subscription.timing, events::Timing::Echo)
                        && subscription.source == events::SourceRoster::Battlefield
                        && subscription.cardinality == events::Cardinality::EachMember)
        }
        Operation::SelectFromHand { instruction } => {
            instruction.is_closed()
                && (source
                    || matches!(ability.kind, AbilityKind::Triggered { .. })
                    || (catalog.schema_version() >= 6 && stack_activation(&ability.kind)))
        }
        Operation::GainLifeAmount { amount, recipient } => {
            let creature_target = targets == [TargetRequirement::Creature]
                || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate));
            let swords_shape = source
                && matches!(
                    instructions,
                    [
                        Operation::Exile { target: 0 },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                                slot: 0,
                                characteristic:
                                    crate::game::artifacts::quantity::EffectiveStat::Power
                            }),
                            recipient: RecipientRef::TargetController { slot: 0 }
                        }
                    ]
                )
                && creature_target;
            let destroy_owner_life = catalog.schema_version() >= 6
                && source
                && matches!(
                    instructions,
                    [
                        Operation::Destroy { target: 0 },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Fixed(amount),
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ] if *amount > 0
                )
                && creature_target;
            let destroy_batch_owner_life = catalog.schema_version() >= 6
                && source
                && matches!(
                    instructions,
                    [
                        Operation::DestructionBatch { batch },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Fixed(amount),
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ] if *amount > 0
                        && batch.recipients == RecipientRef::AnnouncedTarget { slot: 0 }
                )
                && creature_target;
            let v6_general = catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && *recipient == RecipientRef::Controller
                && !matches!(
                    amount,
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
                );
            swords_shape || destroy_owner_life || destroy_batch_owner_life || v6_general
        }
        Operation::Reanimate {
            entry_counter: None,
            ..
        } => {
            source
                || (catalog.schema_version() >= 6
                    && targets.len() == 1
                    && is_resolving_kind(&ability.kind))
        }
        Operation::Reanimate {
            entry_counter: Some(counter),
            ..
        } => {
            source
                && if catalog.schema_version() >= 6 {
                    counter.count > 0
                } else {
                    counter.kind == crate::game::artifacts::CounterKind::PlusOnePlusOne
                        && counter.count == 1
                        && counter.required_type == CardType::Creature
                }
        }
        Operation::TapTarget { .. } => is_resolving_kind(&ability.kind),
        Operation::CreaturePowerDamage {
            source: striker,
            recipient,
            mode,
        } => {
            let is_creature_req = |req: &TargetRequirement| {
                matches!(req, TargetRequirement::Creature)
                    || matches!(req, TargetRequirement::Object { predicate } if battlefield_creature(predicate))
            };
            let is_damageable_object_req = |req: &TargetRequirement| {
                is_creature_req(req)
                    || matches!(
                        req,
                        TargetRequirement::Planeswalker
                            | TargetRequirement::Battle
                            | TargetRequirement::CreatureOrPlaneswalker
                            | TargetRequirement::AnyTarget
                            | TargetRequirement::Player
                            | TargetRequirement::OpponentPlayer
                            | TargetRequirement::PlayerOrPlaneswalker
                            | TargetRequirement::OpponentPlayerOrPlaneswalker
                    )
                    || matches!(
                        req,
                        TargetRequirement::Object { predicate }
                            if battlefield_only(predicate)
                                && !predicate.types_any.is_empty()
                                && predicate.types_any.iter().all(|t| matches!(
                                    t,
                                    CardType::Creature | CardType::Planeswalker | CardType::Battle
                                ))
                    )
            };
            if catalog.schema_version() >= 6 {
                if !source || instructions.is_empty() {
                    return Err(invalid_artifact(
                        "creature damage requires two distinct authored roles in one spell",
                    ));
                }
                match ((*striker, *recipient), targets) {
                    ((0, 0), [only]) if *mode == CreatureDamageMode::OneSided => {
                        is_creature_req(only)
                    }
                    ((0, 1), [from, to]) => match mode {
                        CreatureDamageMode::OneSided => {
                            is_creature_req(from) && is_damageable_object_req(to)
                        }
                        CreatureDamageMode::Fight => is_creature_req(from) && is_creature_req(to),
                        CreatureDamageMode::TrampleExcess => matches!(
                            (from, to),
                            (
                                TargetRequirement::Object { predicate: from },
                                TargetRequirement::Object { predicate: to },
                            ) if battlefield_creature(from)
                                && from.controller == ControllerRelation::ContextController
                                && to.zones == [Zone::Battlefield]
                                && to.controller == ControllerRelation::Opponent
                                && battlefield_creature(to)
                        ),
                    },
                    _ => {
                        return Err(invalid_artifact(
                            "creature damage requires two distinct authored roles in one spell",
                        ));
                    }
                }
            } else {
                if !source || (*striker, *recipient) != (0, 1) || instructions.len() != 1 {
                    return Err(invalid_artifact(
                        "creature damage requires two distinct authored roles in one spell",
                    ));
                }
                matches!(targets, [
                    TargetRequirement::Object { predicate: from },
                    TargetRequirement::Object { predicate: to },
                ] if battlefield_creature(from)
                    && from.controller == ControllerRelation::ContextController
                    && to.zones == [Zone::Battlefield] && to.controller == ControllerRelation::Opponent
                    && match mode {
                        CreatureDamageMode::OneSided => to.types_any == [CardType::Creature, CardType::Planeswalker],
                        CreatureDamageMode::Fight => battlefield_creature(to),
                        CreatureDamageMode::TrampleExcess => battlefield_creature(to),
                    })
            }
        }
        _ => return Ok(()),
    };
    if catalog.schema_version() < 4 || !supported {
        return Err(invalid_artifact(
            "effect requires its exact V4 source, target roles, and ordered result body",
        ));
    }
    Ok(())
}

fn validate_ordered_leaf(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
    depth: usize,
    version: u16,
) -> Result<(), Error> {
    match operation {
        Operation::Library { instruction }
            if (instruction.clone().is_closed()
                && !matches!(
                    instruction,
                    LibraryInstruction::Mill { player, .. }
                        if *player != crate::game::artifacts::library::MillPlayer::Controller
                )
                || (version >= 6
                    && matches!(
                        instruction,
                        LibraryInstruction::Selection {
                            selection:
                                crate::game::artifacts::private_selection::LibrarySelection::TopToHandAndRest { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::TopFilteredToHandAndRest { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::OrderTop { count: 1.. }
                                | crate::game::artifacts::private_selection::LibrarySelection::SearchLand { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::SearchLibrary { .. },
                        }
                        | LibraryInstruction::Mill { .. }
                        | LibraryInstruction::ExileTopAndPermit {
                            count: 1..,
                            graveyard_free: false,
                            ..
                        }
                    )))
                && (matches!(ability.kind, AbilityKind::Spell)
                    || stack_activation(&ability.kind)
                    || version >= 5 && matches!(ability.kind, AbilityKind::Triggered { .. })) =>
        {
            instruction.clone().validate()?;
            if matches!(instruction, LibraryInstruction::SearchBasicLand { .. })
                && !targets.is_empty()
            {
                return Err(invalid_artifact(
                    "basic-land search cannot invent another target or player",
                ));
            }
            if let LibraryInstruction::Mill {
                player: crate::game::artifacts::library::MillPlayer::Target { slot },
                ..
            } = instruction
                && (*slot != 0
                    || !matches!(
                        targets.get(usize::from(*slot)),
                        Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                    ))
            {
                return Err(invalid_artifact(
                    "targeted mill requires a declared player target at slot 0",
                ));
            }
        }
        Operation::Sequence { body } if !body.is_empty() => {}
        Operation::Conditional {
            condition: crate::game::artifacts::instruction_path::EffectCondition::PaidKicker,
            then_body,
            else_body,
        } if matches!(ability.kind, AbilityKind::Spell)
            && ability
                .costs
                .as_ref()
                .is_some_and(|costs| costs.kicker.is_some())
            && ((matches!(then_body.as_slice(), [Operation::Draw { amount }] if *amount > 0)
                && else_body.is_empty())
                || (version >= 6 && !then_body.is_empty())) => {}
        Operation::Draw { amount } if depth > 0 && *amount > 0 => {}
        Operation::DrawFor { amount, .. } if version >= 6 && depth > 0 && *amount > 0 => {}
        Operation::GainLife { amount }
            if version >= 6 && depth > 0 && *amount > 0 && i32::try_from(*amount).is_ok() => {}
        Operation::CreateToken {
            count, recipient, ..
        } if version >= 6
            && depth > 0
            && *count > 0
            && recipient.as_ref().is_none_or(|value| {
                matches!(
                    value,
                    RecipientRef::Controller
                        | RecipientRef::TargetController { .. }
                        | RecipientRef::AnnouncedTarget { .. }
                        | RecipientRef::AllPlayers
                        | RecipientRef::Opponents
                )
            }) => {}
        Operation::TapTarget { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::Detain { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::Suspect { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::ProhibitNextUntap { steps, .. }
            if version >= 6
                && depth > 0
                && matches!(*steps, 1 | 2)
                && is_resolving_kind(&ability.kind) => {}
        Operation::AddCounters { count, .. } if depth > 0 && *count > 0 => {}
        Operation::AddSourceCounters { count, .. } if depth > 0 && *count > 0 => {}
        Operation::PlaceCountersOnSet { .. } if version >= 6 && depth > 0 => {}
        Operation::ReturnSourceToHand
            if version >= 6
                && depth > 0
                && targets.is_empty()
                && is_resolving_kind(&ability.kind) => {}
        _ => {
            return Err(invalid_artifact(
                "ordered child, condition, quantity, or library scope is outside the admitted shape",
            ));
        }
    }
    Ok(())
}

fn life_batch_recipients_admitted(
    version: u16,
    batch: &crate::game::artifacts::recipient::LifeBatch,
) -> bool {
    if batch.has_closed_recipients() {
        return true;
    }
    version >= 6
        && matches!(
            batch.losers,
            RecipientRef::Controller
                | RecipientRef::AllPlayers
                | RecipientRef::AnnouncedTarget { .. }
                | RecipientRef::TargetController { .. }
                | RecipientRef::DeclaredAttack
        )
        && match &batch.gain {
            crate::game::artifacts::recipient::CompanionGain::None => true,
            crate::game::artifacts::recipient::CompanionGain::Simultaneous { recipient, .. }
            | crate::game::artifacts::recipient::CompanionGain::CommittedLoss { recipient } => {
                *recipient == RecipientRef::Controller
            }
        }
}

fn battlefield_creature(predicate: &ObjectPredicate) -> bool {
    battlefield_only(predicate)
        && (predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any == [CardType::Creature])
}

fn operation_target_is_supported(
    operation: &Operation,
    requirement: &TargetRequirement,
    schema_version: u16,
) -> bool {
    let creature = matches!(requirement, TargetRequirement::Creature)
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate));
    let permanent = creature
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_only(predicate))
        || (schema_version >= 6
            && (matches!(
                requirement,
                TargetRequirement::CreatureOrPlaneswalker
                    | TargetRequirement::Planeswalker
                    | TargetRequirement::Battle
            ) || matches!(
                requirement,
                TargetRequirement::ObjectAlternatives { predicates }
                    if !predicates.is_empty() && predicates.iter().all(battlefield_only)
            )));
    match operation {
        Operation::ChooseCardsApnap { selection } if schema_version >= 6 => match selection.players
        {
            RecipientRef::TargetController { .. } | RecipientRef::TargetOwner { .. } => permanent,
            _ => matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            ),
        },
        Operation::ChooseCardsApnap { .. } => false,
        Operation::UntapTarget { .. } => {
            if schema_version >= 6 {
                permanent
            } else {
                matches!(requirement, TargetRequirement::Object { predicate }
                if battlefield_only(predicate) && predicate.subtypes_any == [String::from("forest")])
            }
        }
        Operation::TapTarget { .. } => permanent,
        Operation::Reanimate { entry_counter, .. } => {
            if entry_counter.is_some() && schema_version < 6 {
                matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(3) }
                    if predicate.zones == [Zone::Graveyard]
                        && predicate.types_any == [CardType::Creature, CardType::Artifact])
            } else if schema_version >= 6 {
                let is_non_spell_graveyard = |predicate: &ObjectPredicate| {
                    predicate.zones == [Zone::Graveyard]
                        && predicate
                            .types_all
                            .iter()
                            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
                        && predicate
                            .types_any
                            .iter()
                            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
                };
                super::zone_results::is_bounded_own_graveyard_permanent_target(requirement, 3)
                    || matches!(
                        requirement,
                        TargetRequirement::OwnGraveyard { predicate, .. }
                            | TargetRequirement::AnyGraveyard { predicate, .. }
                            | TargetRequirement::Object { predicate }
                            if is_non_spell_graveyard(predicate)
                    )
            } else {
                super::zone_results::is_bounded_own_graveyard_permanent_target(requirement, 3)
            }
        }
        Operation::OptionalControlled { optional } => optional
            .body
            .first()
            .is_some_and(|child| operation_target_is_supported(child, requirement, schema_version)),
        Operation::AddCounters { .. } if schema_version >= 6 => {
            permanent || matches!(requirement, TargetRequirement::MentorAttackingCreature)
        }
        Operation::AddCounters {
            target: 0,
            kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
            count: 1,
        } => creature || matches!(requirement, TargetRequirement::MentorAttackingCreature),
        Operation::Damage { .. } | Operation::DamageAmount { .. } => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::AnyTarget
                )
                || (schema_version >= 4
                    && matches!(
                        requirement,
                        TargetRequirement::Planeswalker
                            | TargetRequirement::CreatureOrPlaneswalker
                    ))
                || (schema_version >= 6
                    && (matches!(
                        requirement,
                        TargetRequirement::OpponentPlayer
                            | TargetRequirement::PlayerOrPlaneswalker
                            | TargetRequirement::OpponentPlayerOrPlaneswalker
                            | TargetRequirement::Battle
                    ) || matches!(
                        requirement,
                        TargetRequirement::Object { predicate }
                            if battlefield_only(predicate)
                                && !predicate.types_any.is_empty()
                                && predicate.types_any.iter().all(|t| matches!(
                                    t,
                                    CardType::Creature | CardType::Planeswalker | CardType::Battle
                                ))
                    ) || matches!(
                        requirement,
                        TargetRequirement::Object { predicate }
                            if battlefield_only(predicate)
                                && matches!(
                                    predicate.combat_state,
                                    Some(
                                        crate::game::artifacts::CombatStateFilter::Attacking
                                            | crate::game::artifacts::CombatStateFilter::Blocking
                                            | crate::game::artifacts::CombatStateFilter::AttackingOrBlocking
                                            | crate::game::artifacts::CombatStateFilter::UnblockedAttacking
                                            | crate::game::artifacts::CombatStateFilter::BlockedAttacking
                                            | crate::game::artifacts::CombatStateFilter::AttackingAlone
                                            | crate::game::artifacts::CombatStateFilter::BlockingSource
                                            | crate::game::artifacts::CombatStateFilter::BlockedBySource
                                            | crate::game::artifacts::CombatStateFilter::BlockingOrBlockedBySource
                                            | crate::game::artifacts::CombatStateFilter::AttackingActor
                                            | crate::game::artifacts::CombatStateFilter::AttackingActorOrPlaneswalker
                                    )
                                )
                    )))
        }
        Operation::DrawFor { recipient, .. } => {
            if matches!(recipient, RecipientRef::AnnouncedTarget { .. }) && schema_version >= 6 {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            } else {
                permanent
                    || matches!(requirement, TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Graveyard])
            }
        }
        Operation::Exile { .. }
        | Operation::ExileTargets { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::RevealLibraryTopFor { .. } => {
            permanent
                || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
                || (schema_version >= 6
                    && matches!(
                        operation,
                        Operation::Exile { .. } | Operation::ExileTargets { .. }
                    )
                    && matches!(
                        requirement,
                        TargetRequirement::AnyGraveyard { .. }
                            | TargetRequirement::OwnGraveyard { .. }
                    ))
        }
        Operation::ExtraTurn { .. } => {
            matches!(requirement, TargetRequirement::Player)
                || (schema_version >= 6
                    && matches!(requirement, TargetRequirement::OpponentPlayer))
        }
        Operation::OfferOptionalManaPayment { .. } => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::CounterUnlessPaid { .. } => matches!(
            requirement,
            TargetRequirement::StackSpell {
                exclude_self: true,
                ..
            }
        ),
        Operation::ReturnToHand { .. } => {
            permanent
                || matches!(requirement, TargetRequirement::OwnGraveyard { .. })
                || (schema_version >= 6
                    && (matches!(requirement, TargetRequirement::AnyGraveyard { .. })
                        || matches!(requirement, TargetRequirement::Object { predicate }
                            if predicate.zones == [Zone::Graveyard])))
        }
        Operation::Library {
            instruction:
                LibraryInstruction::Mill {
                    player: crate::game::artifacts::library::MillPlayer::Target { .. },
                    ..
                },
        } => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::Filtered {
                    scope:
                        crate::game::artifacts::instruction::PublicZoneSeatScope::TargetPlayer { .. },
                    ..
                },
        } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::LifeBatch { batch } => {
            if matches!(batch.losers, RecipientRef::TargetController { .. }) {
                schema_version >= 6
                    && (permanent
                        || matches!(
                            requirement,
                            TargetRequirement::StackSpell { .. }
                                | TargetRequirement::StackSpellOrAbility { .. }
                        ))
            } else {
                matches!(requirement, TargetRequirement::Player)
                    || (schema_version >= 6
                        && matches!(requirement, TargetRequirement::OpponentPlayer))
            }
        }
        Operation::Destroy { .. }
        | Operation::DestructionBatch { .. }
        | Operation::Transform { .. } => permanent,
        Operation::CreateToken { recipient, .. }
        | Operation::CreateTokenAmount { recipient, .. } => {
            if schema_version >= 6
                && matches!(recipient, Some(RecipientRef::AnnouncedTarget { .. }))
            {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            } else {
                permanent
                    || (schema_version >= 6
                        && matches!(recipient, Some(RecipientRef::TargetController { .. }))
                        && matches!(requirement, TargetRequirement::StackSpell { .. }))
            }
        }
        Operation::CreateTokenCopy {
            recipient, origin, ..
        } => {
            let graveyard_creature_target = schema_version >= 6
                && matches!(
                    origin,
                    crate::game::artifacts::instruction::CopySpecOrigin::GraveyardTarget
                )
                && matches!(recipient, None | Some(RecipientRef::Controller))
                && matches!(
                    requirement,
                    TargetRequirement::OwnGraveyard { predicate, .. }
                        | TargetRequirement::AnyGraveyard { predicate, .. }
                        | TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Graveyard]
                            && (predicate.types_all.contains(&CardType::Creature)
                                || predicate.types_any == [CardType::Creature])
                );
            permanent
                || graveyard_creature_target
                || (schema_version >= 6
                    && matches!(recipient, Some(RecipientRef::TargetController { .. }))
                    && matches!(requirement, TargetRequirement::StackSpell { .. }))
        }
        Operation::ReanimateTargets { .. } => {
            matches!(
                requirement,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            ) || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::CounterStackTarget { .. } => {
            matches!(
                requirement,
                TargetRequirement::StackSpell {
                    exclude_self: true,
                    ..
                }
            ) || (schema_version >= 6
                && matches!(
                    requirement,
                    TargetRequirement::StackSpell { .. } | TargetRequirement::StackAbility { .. }
                ))
        }
        Operation::CounterStackFollowup { .. } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::StackSpell { .. }
                | TargetRequirement::StackSpellOrAbility { .. }
                | TargetRequirement::StackAbility { .. }
        ),
        Operation::CopyStackItem { .. } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::StackSpell { .. }
                | TargetRequirement::StackSpellOrAbility { .. }
                | TargetRequirement::StackAbility { .. }
        ),
        Operation::PhaseOutPermanent { .. } if schema_version >= 6 => permanent,
        Operation::Goad { .. } if schema_version >= 6 => creature,
        Operation::Detain { .. } if schema_version >= 6 => permanent,
        Operation::Suspect { .. } if schema_version >= 6 => creature,
        Operation::ProhibitNextUntap { .. } if schema_version >= 6 => permanent,
        Operation::SetPublicTapState { .. }
        | Operation::OfferOptionalPayment { .. }
        | Operation::DiscardHands { .. }
        | Operation::PlacePlayerCounters { .. }
            if schema_version >= 6 =>
        {
            matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            )
        }
        Operation::CreateDamagePreventionShield { .. } if schema_version >= 6 => {
            permanent
                || matches!(
                    requirement,
                    TargetRequirement::Player
                        | TargetRequirement::OpponentPlayer
                        | TargetRequirement::PlayerOrPlaneswalker
                        | TargetRequirement::OpponentPlayerOrPlaneswalker
                        | TargetRequirement::AnyTarget
                        | TargetRequirement::PermanentOrPlayer
                )
        }
        Operation::ChooseOption { target, .. } if schema_version >= 6 => {
            if target.is_some() {
                permanent
                    || matches!(
                        requirement,
                        TargetRequirement::Player
                            | TargetRequirement::OpponentPlayer
                            | TargetRequirement::AnyTarget
                            | TargetRequirement::PermanentOrPlayer
                    )
            } else {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            }
        }
        Operation::LinkedExileSetup { .. } | Operation::MoveToOwnerLibrary { .. }
            if schema_version >= 6 =>
        {
            permanent
                || matches!(
                    requirement,
                    TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
                )
                || matches!(requirement, TargetRequirement::Object { predicate }
                    if predicate.zones == [Zone::Graveyard])
        }
        Operation::GainControl { .. } if schema_version >= 6 => permanent,
        Operation::ControlledAttachmentSet { .. } => matches!(requirement, TargetRequirement::PermanentOrPlayer),
        Operation::AttachSource { .. } => {
            matches!(requirement, TargetRequirement::Object { predicate }
            if battlefield_creature(predicate) && predicate.controller == ControllerRelation::ContextController)
        }
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            let keyword_only = modifier.power == 0 && modifier.toughness == 0;
            permanent
                && (keyword_only
                    || creature
                    || (schema_version >= 6
                        && matches!(
                            requirement,
                            TargetRequirement::Object { predicate }
                                if battlefield_only(predicate) && !predicate.subtypes_any.is_empty()
                        ))
                    || condition.as_ref().is_some_and(battlefield_creature))
        }
        _ => creature,
    }
}

fn has_targeted_damage_frame(catalog: &Catalog, ability: &AbilityDefinition) -> bool {
    let kind = &ability.kind;
    if catalog.schema_version() >= 6
        && matches!(
            kind,
            AbilityKind::Activated { activation }
                if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack
        )
    {
        return true;
    }
    if catalog.schema_version() >= 6
        && matches!(
            kind,
            AbilityKind::Triggered { event }
                if !matches!(event, TriggerEvent::DelayedBoundary { .. })
        )
    {
        return true;
    }
    if catalog.schema_version() >= 5 && (has_selected_sacrifice(ability) || is_self_death(kind)) {
        return true;
    }
    matches!(kind, AbilityKind::Spell)
        || catalog.schema_version() >= 3
            && matches!(kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Priority
                    && activation.cost.reserves_source() && !activation.cost.costs_mana())
        || catalog.schema_version() >= 2
            && matches!(
                kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield
                }
            )
}

fn tapped_controller_source(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if subscription.source == events::SourceRoster::Battlefield
            && subscription.cardinality == events::Cardinality::EachMember
            && subscription.limit.is_none()
            && subscription.intervening.is_none()
            && matches!(&subscription.timing, events::Timing::Tap {
                subject: events::SubjectRelation::Source,
                predicate,
                becomes_tapped: true,
                mana_scope: events::TapManaScope::AnyTap,
            } if predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() }))
}

fn is_self_tap(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if matches!(&subscription.timing, events::Timing::Tap {
            subject: events::SubjectRelation::Source,
            ..
        }))
}

fn is_self_death(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
    if matches!(&subscription.timing, events::Timing::Zone {
        transition: events::ZoneTiming::Dies,
        subject: events::SubjectRelation::Source,
        ..
    }))
}

fn is_self_left_battlefield(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if matches!(&subscription.timing, events::Timing::Zone {
            transition: events::ZoneTiming::Leave,
            subject: events::SubjectRelation::Source,
            ..
        }))
}

fn is_creature_token(token: &crate::game::artifacts::CardDefinition) -> bool {
    token.has_type(CardType::Creature) && token.power.is_some() && token.toughness.is_some()
}

fn has_selected_sacrifice(ability: &AbilityDefinition) -> bool {
    stack_activation(&ability.kind)
        && ability.costs.as_ref().is_some_and(|costs| {
            matches!(
                costs.objects.as_slice(),
                [crate::game::artifacts::cost::ObjectCost::Sacrifice { .. }]
            ) && costs.x_units == 0
                && costs.kicker.is_none()
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::{AmountExpr, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, ManaColor, ManaCost, TokenDefinition,
        fixture_catalog_v6, fixture_catalog_v6_with_tokens,
    };

    const SPELL_ID: &str = "30000000-0000-0000-0000-000000000001";

    fn spell_card(targets: Vec<TargetRequirement>, instructions: Vec<Operation>) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            snow: false,
            world: false,
            id: SPELL_ID.into(),
            name: "Admission Spell".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL_ID}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions,
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn permanent_card_with_ability(
        kind: AbilityKind,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let mut card = spell_card(vec![], vec![]);
        card.card_types = vec![CardType::Creature];
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:ab1"),
            kind,
            targets,
            instructions,
            costs: None,
            modes: vec![],
            mode_count: None,
            target_groups: vec![],
        });
        card
    }

    #[test]
    fn destroy_accepts_noncreature_permanent_targets() {
        let permanent = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        let card = spell_card(vec![permanent], vec![Operation::Destroy { target: 0 }]);
        assert!(fixture_catalog_v6(vec![card]).is_ok());
    }

    #[test]
    fn zero_count_tokens_and_draws_are_rejected_explicitly() {
        let zero_draw = spell_card(vec![], vec![Operation::DrawEachPlayer { amount: 0 }]);
        let err = fixture_catalog_v6(vec![zero_draw]).unwrap_err().to_string();
        assert!(err.contains("draw-each-player amount must be positive"), "{err}");

        let token_id = format!("token:{SPELL_ID}:spell:0");
        let token = TokenDefinition {
            id: token_id.clone(),
            parent_card: SPELL_ID.into(),
            parent_ability: format!("{SPELL_ID}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["bear".into()],
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        };
        let zero_token = spell_card(
            vec![],
            vec![Operation::CreateToken {
                token: token_id,
                count: 0,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        );
        let err = fixture_catalog_v6_with_tokens(vec![zero_token], vec![token])
            .unwrap_err()
            .to_string();
        assert!(err.contains("token creation count must be positive"), "{err}");
    }

    #[test]
    fn dynamic_modifier_rejects_duplicate_keywords() {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let card = spell_card(
            vec![],
            vec![Operation::ModifySelectionDynamic {
                predicate: predicate.clone(),
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate,
                        reduction: QueryReduction::Count,
                    },
                    read: crate::game::artifacts::quantity::ObjectRead::Current,
                },
                keywords: vec![Keyword::Trample, Keyword::Trample],
            }],
        );
        let err = fixture_catalog_v6(vec![card]).unwrap_err().to_string();
        assert!(err.contains("invalid dynamic creature selection modifier"), "{err}");
    }

    #[test]
    fn explore_and_attack_this_combat_token_reject_wrong_frames() {
        let explore_spell = spell_card(vec![], vec![Operation::Explore]);
        assert!(fixture_catalog_v6(vec![explore_spell]).is_err());

        let token_id = format!("token:{SPELL_ID}:spell:0");
        let token = TokenDefinition {
            id: token_id.clone(),
            parent_card: SPELL_ID.into(),
            parent_ability: format!("{SPELL_ID}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Goblin".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["goblin".into()],
            colors: vec![ManaColor::Red],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        };
        let wrong_attack_token = spell_card(
            vec![],
            vec![Operation::CreateTokenAttackThisCombat { token: token_id }],
        );
        let err = fixture_catalog_v6_with_tokens(vec![wrong_attack_token], vec![token])
            .unwrap_err()
            .to_string();
        assert!(err.contains("beginning-combat trigger"), "{err}");
    }

    #[test]
    fn granted_equip_and_equip_grant_pass_admission_and_reject_bad_shells() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::continuous::EquipGrant;
        use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition};

        let equip_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let granted_id = format!("{SPELL_ID}:granted:equip0");
        let controlled_artifacts = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let mut card = spell_card(vec![], vec![]);
        card.card_types = vec![CardType::Creature];
        card.subtypes = vec!["human".into(), "knight".into()];
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities = vec![
            AbilityDefinition {
                id: format!("{SPELL_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            },
            AbilityDefinition {
                id: format!("{SPELL_ID}:static:equip-grant"),
                kind: AbilityKind::EquipGrant {
                    grant: EquipGrant {
                        recipients: ObjectPredicate {
                            subtypes_any: vec!["equipment".into()],
                            ..controlled_artifacts.clone()
                        },
                        condition: PublicCondition::QuantityAtLeast {
                            subject: ConditionSubject::Source,
                            quantity: QueryQuantity {
                                domain: QueryDomain::Battlefield,
                                predicate: controlled_artifacts,
                                reduction: QueryReduction::Count,
                            },
                            minimum: 3,
                        },
                        ability: granted_id.clone(),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            },
            AbilityDefinition {
                id: granted_id,
                kind: AbilityKind::GrantedEquip {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: vec![equip_target],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            },
        ];
        assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());

        let mut bad_timing = card.clone();
        if let AbilityKind::GrantedEquip { activation } = &mut bad_timing.abilities[2].kind {
            activation.timing = ActivationTiming::Priority;
        }
        assert!(fixture_catalog_v6(vec![bad_timing]).is_err());

        let mut bad_target = card;
        bad_target.abilities[2].targets = vec![TargetRequirement::Player];
        assert!(fixture_catalog_v6(vec![bad_target]).is_err());
    }

    #[test]
    fn target_groups_and_v6_operations_validate_strictly() {
        use crate::game::artifacts::action_targets::{
            TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
            TargetGroupId,
        };
        use crate::game::artifacts::allocated_damage::AllocatedDamage;
        use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
        use crate::game::state::ExileLinkLifetime;

        let mut split_spell = spell_card(
            vec![],
            vec![Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 4,
                },
            }],
        );
        split_spell.abilities[0].target_groups = vec![TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::AnyTarget,
            count: TargetCount::Range {
                minimum: 1,
                maximum: 2,
            },
            division: None,
            division_spec: Some(TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::Fixed(4),
                min_per_target: 1,
            }),
            distinct_controllers: false,
            globally_distinct: false,
            different_from_groups: vec![],
        }];
        assert!(fixture_catalog_v6(vec![split_spell.clone()]).is_ok());

        let mut mixed_targets = split_spell;
        mixed_targets.abilities[0].targets = vec![TargetRequirement::Player];
        assert!(fixture_catalog_v6(vec![mixed_targets]).is_err());

        let life_opponent = spell_card(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(3),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![life_opponent]).is_ok());

        let empty_reanimate = spell_card(
            vec![],
            vec![Operation::ReanimateTargets {
                targets: vec![],
                tapped: false,
                entry_counter: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![empty_reanimate]).is_err());

        let spell_self_transform = spell_card(vec![], vec![Operation::Transform { target: None }]);
        assert!(fixture_catalog_v6(vec![spell_self_transform]).is_err());

        let spell_madness = spell_card(
            vec![],
            vec![Operation::MadnessCastChoice {
                mana: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![spell_madness]).is_err());

        let tapped_to_hand = spell_card(
            vec![],
            vec![Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: crate::game::artifacts::instruction::LinkedReturnDestination::Hand,
                tapped: true,
                delayed_next_end_step: false,
            }],
        );
        assert!(fixture_catalog_v6(vec![tapped_to_hand]).is_err());
    }

    #[test]
    fn tap_target_admits_resolving_sources_and_permanent_targets_only() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;

        let tap_op = || vec![Operation::TapTarget { target: 0 }];
        let artifact_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        let own_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let opponent_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Opponent,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };

        // Positive: spell targeting any creature or non-creature permanent.
        let spell_creature = spell_card(vec![TargetRequirement::Creature], tap_op());
        assert!(fixture_catalog_v6(vec![spell_creature]).is_ok());

        let spell_artifact = spell_card(vec![artifact_target], tap_op());
        assert!(fixture_catalog_v6(vec![spell_artifact]).is_ok());

        // Positive: triggered ability targeting opponent creature.
        let etb_card = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![opponent_creature],
            tap_op(),
        );
        assert!(fixture_catalog_v6(vec![etb_card]).is_ok());

        // Positive: stack-resolving activated ability targeting own creature.
        let stack_activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                tap_source: false,
                sacrifice_source: false,
                exile_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        let activated_card = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation.clone(),
            },
            vec![own_creature],
            tap_op(),
        );
        assert!(fixture_catalog_v6(vec![activated_card]).is_ok());

        // Rejected: non-permanent / non-battlefield targets.
        let tap_player = spell_card(vec![TargetRequirement::Player], tap_op());
        assert!(fixture_catalog_v6(vec![tap_player]).is_err());

        let tap_perm_or_player =
            spell_card(vec![TargetRequirement::PermanentOrPlayer], tap_op());
        assert!(fixture_catalog_v6(vec![tap_perm_or_player]).is_err());

        let graveyard_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let tap_graveyard = spell_card(vec![graveyard_target], tap_op());
        assert!(fixture_catalog_v6(vec![tap_graveyard]).is_err());

        // Rejected: non-resolving ability kind (GrantedEquip).
        let mut non_resolving = spell_card(vec![TargetRequirement::Creature], tap_op());
        non_resolving.abilities[0].kind = AbilityKind::GrantedEquip {
            activation: ActivationSpec {
                timing: ActivationTiming::Sorcery,
                ..stack_activation
            },
        };
        assert!(fixture_catalog_v6(vec![non_resolving]).is_err());
    }

    #[test]
    fn v6_widened_targets_and_sources_preserve_v5_strictness() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::instruction::EntryCounterOperand;
        use crate::game::artifacts::private_selection::{
            ApnapAction, ApnapSelection, ApnapZone, HandSelection,
        };
        use crate::game::artifacts::CounterKind;
        use crate::game::combat::declaration_rules::DeclarationRestriction;
        use crate::game::layers::Modifier;

        let artifact = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let forest = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_any: vec!["forest".into()],
            ..ObjectPredicate::default()
        };
        let subtype_only = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_any: vec!["golem".into()],
            ..ObjectPredicate::default()
        };
        let creature_or_pw = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature, CardType::Planeswalker],
            ..ObjectPredicate::default()
        };
        let graveyard_creature_or_artifact = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature, CardType::Artifact],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: Some(3),
        };
        let graveyard_instant = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Instant],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        let graveyard_creature = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        let bf_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![artifact.clone(), forest.clone()],
        };
        let mixed_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                artifact.clone(),
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            ],
        };

        // 1. UntapTarget: v6 accepts any permanent; v5 stays forest-only.
        let untap = Operation::UntapTarget { target: 0 };
        let artifact_req = TargetRequirement::Object {
            predicate: artifact.clone(),
        };
        let forest_req = TargetRequirement::Object { predicate: forest };
        assert!(operation_target_is_supported(&untap, &artifact_req, 6));
        assert!(!operation_target_is_supported(&untap, &artifact_req, 5));
        assert!(operation_target_is_supported(&untap, &forest_req, 5));

        // 2. AddCounters +1/+1 count 1: v6 accepts non-creature permanent; v5 rejects.
        let plus_one = Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        };
        assert!(operation_target_is_supported(&plus_one, &artifact_req, 6));
        assert!(!operation_target_is_supported(&plus_one, &artifact_req, 5));
        assert!(operation_target_is_supported(
            &plus_one,
            &TargetRequirement::MentorAttackingCreature,
            6
        ));

        // 3. Reanimate: sorted [Creature, Artifact] for entry_counter; v6 permanent types.
        let reanimate_with_counter = Operation::Reanimate {
            target: 0,
            entry_counter: Some(EntryCounterOperand {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
                required_type: CardType::Creature,
            }),
        };
        assert!(operation_target_is_supported(
            &reanimate_with_counter,
            &graveyard_creature_or_artifact,
            6
        ));
        let reanimate_plain = Operation::Reanimate {
            target: 0,
            entry_counter: None,
        };
        assert!(operation_target_is_supported(
            &reanimate_plain,
            &graveyard_creature,
            6
        ));
        assert!(!operation_target_is_supported(
            &reanimate_plain,
            &graveyard_creature,
            5
        ));
        assert!(!operation_target_is_supported(
            &reanimate_plain,
            &graveyard_instant,
            6
        ));

        // 4. Exile: v6 permanent accepts CreatureOrPlaneswalker / Battle / battlefield ObjectAlternatives.
        let exile = Operation::Exile { target: 0 };
        assert!(operation_target_is_supported(
            &exile,
            &TargetRequirement::CreatureOrPlaneswalker,
            6
        ));
        assert!(!operation_target_is_supported(
            &exile,
            &TargetRequirement::CreatureOrPlaneswalker,
            5
        ));
        assert!(operation_target_is_supported(&exile, &bf_alts, 6));
        assert!(!operation_target_is_supported(&exile, &mixed_alts, 6));

        // 5. Damage: v6 accepts battlefield Object with types_any in {Creature, Planeswalker, Battle}.
        let damage = Operation::Damage {
            target: 0,
            amount: 3,
        };
        let dmg_req = TargetRequirement::Object {
            predicate: creature_or_pw,
        };
        assert!(operation_target_is_supported(&damage, &dmg_req, 6));
        assert!(!operation_target_is_supported(&damage, &dmg_req, 5));
        assert!(!operation_target_is_supported(&damage, &artifact_req, 6));

        // 6. ChooseCardsApnap: v6 accepts Player / OpponentPlayer; v5 rejects.
        let apnap = Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                zone: ApnapZone::Hand,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                count: 1,
                minimum: None,
                hidden: false,
                action: ApnapAction::Discard,
            },
        };
        assert!(operation_target_is_supported(
            &apnap,
            &TargetRequirement::OpponentPlayer,
            6
        ));
        assert!(!operation_target_is_supported(
            &apnap,
            &TargetRequirement::OpponentPlayer,
            5
        ));
        let apnap_target_controller = Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::TargetController { slot: 0 },
                zone: ApnapZone::Hand,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                count: 1,
                minimum: None,
                hidden: false,
                action: ApnapAction::Discard,
            },
        };
        let apnap_target_owner = Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::TargetOwner { slot: 0 },
                zone: ApnapZone::Hand,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                },
                count: 1,
                minimum: None,
                hidden: false,
                action: ApnapAction::Discard,
            },
        };
        assert!(operation_target_is_supported(
            &apnap_target_controller,
            &TargetRequirement::Creature,
            6
        ));
        assert!(!operation_target_is_supported(
            &apnap_target_controller,
            &TargetRequirement::Creature,
            5
        ));
        assert!(!operation_target_is_supported(
            &apnap_target_controller,
            &TargetRequirement::OpponentPlayer,
            6
        ));
        assert!(operation_target_is_supported(
            &apnap_target_owner,
            &artifact_req,
            6
        ));
        assert!(!operation_target_is_supported(
            &apnap_target_owner,
            &artifact_req,
            5
        ));

        // 7. ModifyTarget: keyword-only ObjectAlternatives + v6 subtype-only +P/+T.
        let kw_mod = Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
            },
            condition: None,
        };
        assert!(operation_target_is_supported(&kw_mod, &bf_alts, 6));
        assert!(!operation_target_is_supported(&kw_mod, &bf_alts, 5));

        let pt_mod = Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                power: 1,
                toughness: 1,
                keywords: vec![],
            },
            condition: None,
        };
        let subtype_req = TargetRequirement::Object {
            predicate: subtype_only,
        };
        assert!(operation_target_is_supported(&pt_mod, &subtype_req, 6));
        assert!(!operation_target_is_supported(&pt_mod, &subtype_req, 5));

        // 8. V6 source kind widenings.
        let stack_activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                tap_source: false,
                sacrifice_source: false,
                exile_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };

        let untap_src = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation.clone(),
            },
            vec![],
            vec![Operation::UntapSource],
        );
        assert!(fixture_catalog_v6(vec![untap_src]).is_ok());

        let select_hand = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation,
            },
            vec![],
            vec![Operation::SelectFromHand {
                instruction: HandSelection::PutLand,
            }],
        );
        assert!(fixture_catalog_v6(vec![select_hand]).is_ok());

        let cant_block = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: DeclarationRestriction::CantBlock,
            }],
        );
        assert!(fixture_catalog_v6(vec![cant_block]).is_ok());
    }

    #[test]
    fn wave4_regenerate_library_public_condition_reanimate_graveyard_exile_and_counter() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::instruction_path::EffectCondition;
        use crate::game::artifacts::library::{ImpulseDuration, MillPlayer};
        use crate::game::artifacts::private_selection::{
            HandSelection, LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
        };
        use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition};
        use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing, ZoneTiming};

        let stack_activation = |tap_source, sacrifice_source, mana_generic, life_payment| {
            ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: mana_generic,
                        colored: [0; 6],
                    },
                    tap_source,
                    sacrifice_source,
                    exile_source: false,
                    life_payment,
                    loyalty_delta: None,
                    crew_power: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            }
        };

        // 1. RegenerateSource without mana (life payment) & Regenerate with mana+tap / mana+sac-self.
        let regen_self_life = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(false, false, 0, 2),
            },
            vec![],
            vec![Operation::RegenerateSource],
        );
        assert!(fixture_catalog_v6(vec![regen_self_life]).is_ok());

        let regen_target_tap = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(true, false, 1, 0),
            },
            vec![TargetRequirement::Creature],
            vec![Operation::Regenerate { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![regen_target_tap]).is_ok());

        let regen_target_sac = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(false, true, 3, 0),
            },
            vec![TargetRequirement::Creature],
            vec![Operation::Regenerate { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![regen_target_sac]).is_ok());

        // 2. V6 SearchLibrary, Mill with MillPlayer, non-spell ExileTopAndPermit.
        let search_lib = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Creature],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::Hand,
                        reveal: true,
                    },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![search_lib]).is_ok());

        let mill_target = spell_card(
            vec![TargetRequirement::Player],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::Target { slot: 0 },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![mill_target]).is_ok());

        let mill_bad_target = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::Target { slot: 0 },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![mill_bad_target]).is_err());

        let mill_opponents = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(false, false, 1, 0),
            },
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::Opponents,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![mill_opponents]).is_ok());

        let impulse_etb = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![impulse_etb]).is_ok());

        // 3. PublicCondition with target usage (Galvanic Blast) and activation (Zimone and Dina).
        let artifact_count_ge_3 = PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 3,
        };
        let galvanic_blast = spell_card(
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
                then_body: vec![Operation::Damage {
                    target: 0,
                    amount: 4,
                }],
                else_body: vec![Operation::Damage {
                    target: 0,
                    amount: 2,
                }],
            }],
        );
        assert!(fixture_catalog_v6(vec![galvanic_blast]).is_ok());

        let unused_target_cond = spell_card(
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![unused_target_cond]).is_err());

        let nested_cond = spell_card(
            vec![],
            vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
                then_body: vec![Operation::Conditional {
                    condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
                    then_body: vec![Operation::Draw { amount: 1 }],
                    else_body: vec![],
                }],
                else_body: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![nested_cond]).is_err());

        let zimone_cond = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(true, false, 0, 0),
            },
            vec![],
            vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(artifact_count_ge_3),
                then_body: vec![
                    Operation::Draw { amount: 1 },
                    Operation::SelectFromHand {
                        instruction: HandSelection::PutLandTapped,
                    },
                ],
                else_body: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![zimone_cond]).is_ok());

        // 4. V6 Reanimate on resolving triggered/activated with AnyGraveyard / Object graveyard target.
        let any_gy_creature = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        let reanimate_etb = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![any_gy_creature.clone()],
            vec![Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![reanimate_etb]).is_ok());

        let reanimate_act = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(false, false, 2, 0),
            },
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![reanimate_act]).is_ok());

        // 5. V6 graveyard exile allowed on Activated + SelfTapped / SelfDied / SelfAttacked / SelfLeftBattlefield.
        let gy_object = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        let gy_exile_act = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(false, false, 1, 0),
            },
            vec![gy_object.clone()],
            vec![Operation::Exile { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![gy_exile_act]).is_ok());

        for event in [
            TriggerEvent::SelfAttacked,
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Tap {
                    subject: events::SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    becomes_tapped: true,
                    mana_scope: events::TapManaScope::AnyTap,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    subject: events::SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Leave,
                    subject: events::SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        ] {
            let card = permanent_card_with_ability(
                AbilityKind::Triggered { event },
                vec![gy_object.clone()],
                vec![Operation::Exile { target: 0 }],
            );
            assert!(fixture_catalog_v6(vec![card]).is_ok());
        }

        // 6. V6 CounterStackTarget on ETB trigger & battlefield activation (including exclude_self: false).
        let stack_target = TargetRequirement::StackSpell {
            exclude_self: false,
            predicate: None,
        };
        let mystic_snake = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![stack_target.clone()],
            vec![Operation::CounterStackTarget {
                target: 0,
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![mystic_snake]).is_ok());

        let stronghold_machinist = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: stack_activation(true, false, 2, 0),
            },
            vec![stack_target.clone()],
            vec![Operation::CounterStackTarget {
                target: 0,
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![stronghold_machinist]).is_ok());

        let spell_exclude_self_false = spell_card(
            vec![stack_target],
            vec![Operation::CounterStackTarget {
                target: 0,
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![spell_exclude_self_false]).is_err());
    }

    #[test]
    fn wave4_wave5_operations_admit_in_v6_and_reject_bad_targets() {
        use crate::game::artifacts::instruction::{
            DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
            DelayedScheduleTiming, LinkedExileSubject, ManaRetention, OptionalPaymentCost,
        };
        use crate::game::artifacts::CounterKind;
        use crate::game::layers::Duration;
        use crate::game::state::{ExileLinkLifetime, LibraryPosition, PlayerCounterName};

        let artifact = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        let stack_spell = TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        };
        let gy_object = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };

        // Untargeted V6 ops admit cleanly on a spell frame.
        let untargeted_ops = vec![
            Operation::AddMana {
                color: ManaColor::Green,
                amount: AmountExpr::Fixed(1),
                retain_until: crate::game::artifacts::ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            },
            Operation::ChooseMana {
                amount: 1,
                combination: false,
                colors: [true, true, false, false, false],
            },
            Operation::SearchNamedLibraryOrGraveyard {
                name: "Forest".into(),
                optional: true,
            },
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Hand,
                position: None,
            },
            Operation::Exploit,
            Operation::TemptWithTheRing,
            Operation::Proliferate,
            Operation::CumulativeUpkeep {
                cost_per_counter: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            },
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: format!("{SPELL_ID}:ab1"),
                bind_source: true,
            },
            Operation::PlaceCountersOnSet {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            },
            Operation::DiscardHands {
                players: RecipientRef::AllPlayers,
                random_count: None,
            },
        ];
        for op in untargeted_ops {
            let mut card = spell_card(vec![], vec![op.clone()]);
            if matches!(op, Operation::ScheduleDelayedTrigger { .. }) {
                card.abilities.push(AbilityDefinition {
                    id: format!("{SPELL_ID}:ab1"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::DelayedBoundary,
                    },
                    targets: vec![],
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    target_groups: vec![],
                });
            }
            assert!(fixture_catalog_v6(vec![card]).is_ok(), "expected ok for {op:?}");
        }

        // Targeted V6 ops accept their declared target roles (not just creature).
        let targeted_ok = vec![
            (
                TargetRequirement::OpponentPlayer,
                Operation::SetPublicTapState {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    tapped: true,
                    exclude_source: false,
                    target_player: Some(0),
                },
            ),
            (
                TargetRequirement::Player,
                Operation::CreateDamagePreventionShield {
                    subject: DamagePreventionSubject::Target { slot: 0 },
                    mode: DamagePreventionMode::All,
                    damage_kind: DamagePreventionKind::Combat,
                    application_group: None,
                    scope: None,
                },
            ),
            (
                TargetRequirement::OpponentPlayer,
                Operation::OfferOptionalPayment {
                    payer: RecipientRef::AnnouncedTarget { slot: 0 },
                    cost: OptionalPaymentCost::PayLife { amount: 2 },
                    then_body: vec![Operation::Draw { amount: 1 }],
                    else_body: vec![],
                },
            ),
            (
                TargetRequirement::OpponentPlayer,
                Operation::DiscardHands {
                    players: RecipientRef::AnnouncedTarget { slot: 0 },
                    random_count: Some(1),
                },
            ),
            (
                TargetRequirement::OpponentPlayer,
                Operation::PlacePlayerCounters {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    counter: PlayerCounterName::poison(),
                    amount: 1,
                },
            ),
            (
                artifact.clone(),
                Operation::GainControl {
                    target: 0,
                    duration: Duration::UntilEndOfTurn,
                    source_bound: false,
                },
            ),
            (
                gy_object,
                Operation::MoveToOwnerLibrary {
                    target: 0,
                    position: LibraryPosition::Top,
                },
            ),
            (
                artifact.clone(),
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::Targets { slots: vec![0] },
                },
            ),
            (
                stack_spell,
                Operation::CounterStackFollowup {
                    target: 0,
                    body: vec![Operation::Draw { amount: 1 }],
                    destination:
                        crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
                },
            ),
            (
                TargetRequirement::Player,
                Operation::ChooseOption {
                    player: RecipientRef::AnnouncedTarget { slot: 0 },
                    options: vec![vec![Operation::Draw { amount: 1 }]],
                    target: None,
                },
            ),
        ];
        for (req, op) in targeted_ok {
            let card = spell_card(vec![req], vec![op.clone()]);
            assert!(fixture_catalog_v6(vec![card]).is_ok(), "expected ok for {op:?}");
        }

        // Validation catches invalid operands and wrong target categories.
        let bad_gain_control = spell_card(
            vec![TargetRequirement::Player],
            vec![Operation::GainControl {
                target: 0,
                duration: Duration::UntilEndOfTurn,
                source_bound: false,
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_gain_control]).is_err());

        let bad_zero_mana = spell_card(
            vec![],
            vec![Operation::AddMana {
                color: ManaColor::Green,
                amount: AmountExpr::Fixed(0),
                retain_until: crate::game::artifacts::ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_zero_mana]).is_err());

        let bad_followup_self = spell_card(
            vec![TargetRequirement::StackSpell {
                exclude_self: false,
                predicate: None,
            }],
            vec![Operation::CounterStackFollowup {
                target: 0,
                body: vec![Operation::Draw { amount: 1 }],
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_followup_self]).is_err());

        let bad_place_set_non_bf = spell_card(
            vec![],
            vec![Operation::PlaceCountersOnSet {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_place_set_non_bf]).is_err());
    }

    #[test]
    fn wave6_admission_widenings_preserve_v5_and_reject_invalid_targets() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec,
        };
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::quantity::ObjectRead;
        use crate::game::artifacts::recipient::OptionalControlled;
        use crate::game::artifacts::{CapabilityProfile, CounterKind};
        use crate::game::combat::creature_damage::CreatureDamageMode;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };

        let bf_activation = |timing, mana_generic, tap_source, sacrifice_source| ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: mana_generic,
                    colored: [0; 6],
                },
                tap_source,
                sacrifice_source,
                exile_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };

        // 1. UntapTarget: V6 admits spells and triggers; V5 stays activation-only.
        let untap_spell = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::UntapTarget { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![untap_spell.clone()]).is_ok());
        let untap_etb = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![TargetRequirement::Creature],
            vec![Operation::UntapTarget { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![untap_etb]).is_ok());
        let forest_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["forest".into()],
                ..ObjectPredicate::default()
            },
        };
        let untap_spell_v5 = spell_card(
            vec![forest_req],
            vec![Operation::UntapTarget { target: 0 }],
        );
        assert!(catalog_at_version(untap_spell_v5, 5).is_err());
        let untap_player = spell_card(
            vec![TargetRequirement::Player],
            vec![Operation::UntapTarget { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![untap_player]).is_err());

        // 2. CreaturePowerDamage: V6 admits Fight [Creature, Creature] and self-bite (0, 0).
        let clash_of_titans = spell_card(
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::Fight,
            }],
        );
        assert!(fixture_catalog_v6(vec![clash_of_titans.clone()]).is_ok());
        assert!(catalog_at_version(clash_of_titans, 5).is_err());
        let self_bite = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::CreaturePowerDamage {
                source: 0,
                recipient: 0,
                mode: CreatureDamageMode::OneSided,
            }],
        );
        assert!(fixture_catalog_v6(vec![self_bite]).is_ok());
        let bite_player = spell_card(
            vec![TargetRequirement::Creature, TargetRequirement::Player],
            vec![Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::OneSided,
            }],
        );
        assert!(fixture_catalog_v6(vec![bite_player]).is_ok());

        // 3. Targeted damage frame: V6 admits battlefield stack activations (mana, tap, loyalty).
        let shivan_hellkite = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: bf_activation(ActivationTiming::Priority, 2, false, false),
            },
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
        );
        assert!(fixture_catalog_v6(vec![shivan_hellkite.clone()]).is_ok());
        assert!(catalog_at_version(shivan_hellkite, 5).is_err());
        let mut planeswalker_ping = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        life_payment: 0,
                        loyalty_delta: Some(-2),
                        crew_power: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
        );
        planeswalker_ping.card_types = vec![CardType::Planeswalker];
        planeswalker_ping.power = None;
        planeswalker_ping.toughness = None;
        assert!(fixture_catalog_v6(vec![planeswalker_ping]).is_ok());

        // 4. Targeted damage / DamageAmount accept PlayerOrPlaneswalker and OpponentPlayerOrPlaneswalker in V6 only.
        for req in [
            TargetRequirement::PlayerOrPlaneswalker,
            TargetRequirement::OpponentPlayerOrPlaneswalker,
        ] {
            let dmg = spell_card(
                vec![req.clone()],
                vec![Operation::Damage {
                    amount: 4,
                    target: 0,
                }],
            );
            assert!(fixture_catalog_v6(vec![dmg.clone()]).is_ok());
            assert!(catalog_at_version(dmg, 5).is_err());
            let dmg_amt = spell_card(
                vec![req],
                vec![Operation::DamageAmount {
                    amount: AmountExpr::Fixed(3),
                    target: 0,
                }],
            );
            assert!(fixture_catalog_v6(vec![dmg_amt]).is_ok());
        }
        let dmg_artifact = spell_card(
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::Damage {
                amount: 2,
                target: 0,
            }],
        );
        assert!(fixture_catalog_v6(vec![dmg_artifact]).is_err());

        // 5. MentorAttackingCreature AddCounters works in V6 (not just == 5) and still rejects V4.
        let mentor = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![TargetRequirement::MentorAttackingCreature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        );
        assert!(fixture_catalog_v6(vec![mentor.clone()]).is_ok());
        assert!(catalog_at_version(mentor.clone(), 5).is_ok());
        assert!(catalog_at_version(mentor, 4).is_err());

        // 6. OptionalControlled targeted closed body accepts resolving kinds in V6.
        let optional_bounce_act = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: bf_activation(ActivationTiming::Priority, 1, false, false),
            },
            vec![TargetRequirement::Creature],
            vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::ReturnToHand { target: 0 }],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![optional_bounce_act]).is_ok());

        // 7. Nested target use in OfferOptionalManaPayment / ChooseOption counts as using the target.
        let ruthless_sniper = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![TargetRequirement::Creature],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                then_body: vec![Operation::AddCounters {
                    target: 0,
                    kind: CounterKind::MinusOneMinusOne,
                    count: 1,
                }],
                else_body: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![ruthless_sniper]).is_ok());

        let unused_in_optional_mana = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![TargetRequirement::Creature],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![unused_in_optional_mana]).is_err());

        let choose_option_tap = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: bf_activation(ActivationTiming::Priority, 1, true, false),
            },
            vec![TargetRequirement::Creature],
            vec![Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::TapTarget { target: 0 }],
                    vec![Operation::UntapTarget { target: 0 }],
                ],
                target: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![choose_option_tap]).is_ok());

        // 8. General V6 GainLifeAmount on Controller with AmountExpr (preserving Swords restriction).
        let creature_count = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let general_life = spell_card(
            vec![],
            vec![Operation::GainLifeAmount {
                amount: creature_count,
                recipient: RecipientRef::Controller,
            }],
        );
        assert!(fixture_catalog_v6(vec![general_life.clone()]).is_ok());
        assert!(catalog_at_version(general_life, 5).is_err());
        let bad_prior_stat_ctrl = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::Exile { target: 0 },
                Operation::GainLifeAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                        slot: 0,
                        characteristic: crate::game::artifacts::quantity::EffectiveStat::Power,
                    }),
                    recipient: RecipientRef::Controller,
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![bad_prior_stat_ctrl]).is_err());
    }

    #[test]
    fn bolster_positive_amount_and_sequence_counters_and_apnap_tokens_admission() {
        use crate::game::artifacts::CounterKind;

        // Bolster requires positive amount via operation.validate().
        assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![Operation::Bolster { amount: 2 }])]).is_ok());
        assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![Operation::Bolster { amount: 0 }])]).is_err());

        // Sequence containing AddCounters / AddSourceCounters with count > 0 is admitted.
        let seq_counters = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![seq_counters]).is_ok());
        let seq_zero = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![Operation::AddCounters {
                    target: 0,
                    kind: CounterKind::PlusOnePlusOne,
                    count: 0,
                }],
            }],
        );
        assert!(fixture_catalog_v6(vec![seq_zero]).is_err());

        // CreateToken accepts AllPlayers / Opponents, rejects non-player recipients.
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let token = TokenDefinition {
            id: token_id.clone(),
            parent_card: SPELL_ID.into(),
            parent_ability: format!("{SPELL_ID}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["bear".into()],
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        };
        let make_token_spell = |recipient| {
            spell_card(
                vec![],
                vec![Operation::CreateToken {
                    token: token_id.clone(),
                    count: 1,
                    recipient: Some(recipient),
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            )
        };
        assert!(fixture_catalog_v6_with_tokens(
            vec![make_token_spell(RecipientRef::AllPlayers)],
            vec![token.clone()],
        )
        .is_ok());
        assert!(fixture_catalog_v6_with_tokens(
            vec![make_token_spell(RecipientRef::Opponents)],
            vec![token.clone()],
        )
        .is_ok());
        assert!(fixture_catalog_v6_with_tokens(
            vec![make_token_spell(RecipientRef::DeclaredAttack)],
            vec![token],
        )
        .is_err());
    }

    #[test]
    fn wave7_ordered_v4_and_modifier_widenings_preserve_v5() {
        use crate::game::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationSpec,
        };
        use crate::game::artifacts::activation_requirements::{
            ActivationRequirements, SourceCounterCost,
        };
        use crate::game::artifacts::private_selection::{
            LandPlacement, LandSearch, LandSelector, LibraryRestDestination, LibrarySelection,
        };
        use crate::game::artifacts::{CapabilityProfile, CounterKind};
        use crate::game::layers::Modifier;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };

        // 1. Ordered library selections in V6 (V5 stays rejected).
        let top_filtered = spell_card(
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopFilteredToHandAndRest {
                        look_count: 5,
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Library],
                            types_any: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        rest: LibraryRestDestination::Graveyard,
                        random_remainder: false,
                        selected_reveal: true,
                        public_reveal: false,
                    },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![top_filtered.clone()]).is_ok());
        assert!(catalog_at_version(top_filtered, 5).is_err());

        let order_top_4 = spell_card(
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::OrderTop { count: 4 },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![order_top_4.clone()]).is_ok());
        assert!(catalog_at_version(order_top_4, 5).is_err());

        let search_any_land = spell_card(
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: LandSelector::AnyLand,
                            placement: LandPlacement::HandRevealed,
                        },
                    },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![search_any_land.clone()]).is_ok());
        assert!(catalog_at_version(search_any_land, 5).is_err());

        // 2. Sequence with DrawFor validates and marks target used in V6.
        let draw_each_targeted = spell_card(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: 2 },
                    Operation::DrawFor {
                        amount: 2,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![draw_each_targeted.clone()]).is_ok());
        assert!(catalog_at_version(draw_each_targeted, 5).is_err());

        // 3. Sequence with GainLife rejects zero amount.
        let bad_gain_seq = spell_card(
            vec![],
            vec![Operation::Sequence {
                body: vec![Operation::GainLife { amount: 0 }],
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_gain_seq]).is_err());

        // 4. ModifySelection accepts subtype-only battlefield predicate in V6 only.
        let hamlet_captain = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelection {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    subtypes_all: vec!["human".into()],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                },
                modifier: Modifier {
                    power: 1,
                    toughness: 1,
                    keywords: vec![],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![hamlet_captain.clone()]).is_ok());
        assert!(catalog_at_version(hamlet_captain, 5).is_err());

        // 5. ExtraTurn supports Controller and repeated AnnouncedTarget in V6 only.
        let time_walk = spell_card(
            vec![],
            vec![Operation::ExtraTurn {
                recipient: RecipientRef::Controller,
            }],
        );
        assert!(fixture_catalog_v6(vec![time_walk.clone()]).is_ok());
        assert!(catalog_at_version(time_walk, 5).is_err());

        let time_stretch = spell_card(
            vec![TargetRequirement::Player],
            vec![
                Operation::ExtraTurn {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                },
                Operation::ExtraTurn {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![time_stretch.clone()]).is_ok());
        assert!(catalog_at_version(time_stretch, 5).is_err());

        // 6. RegenerateSource with activation requirements admits in V6 only.
        let regen_counter = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements {
                        source_counter: Some(SourceCounterCost {
                            counter: CounterKind::PlusOnePlusOne,
                            amount: 1,
                        }),
                        ..ActivationRequirements::default()
                    },
                },
            },
            vec![],
            vec![Operation::RegenerateSource],
        );
        assert!(fixture_catalog_v6(vec![regen_counter.clone()]).is_ok());
        assert!(catalog_at_version(regen_counter, 5).is_err());

        // 7. AddSourceTypesUntilEndOfTurn admits on resolving permanent abilities in V6 only.
        let crew_like = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::AddSourceTypesUntilEndOfTurn {
                types: vec![CardType::Artifact, CardType::Creature],
            }],
        );
        assert!(fixture_catalog_v6(vec![crew_like.clone()]).is_ok());
        assert!(catalog_at_version(crew_like, 5).is_err());
        let empty_types = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::AddSourceTypesUntilEndOfTurn { types: vec![] }],
        );
        assert!(fixture_catalog_v6(vec![empty_types]).is_err());

        // 8. ExileTargets validates every announced slot in V6.
        let exile_two = spell_card(
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::ExileTargets {
                targets: vec![0, 1],
            }],
        );
        assert!(fixture_catalog_v6(vec![exile_two]).is_ok());
        let exile_bad_slot = spell_card(
            vec![TargetRequirement::Creature, TargetRequirement::Player],
            vec![Operation::ExileTargets {
                targets: vec![0, 1],
            }],
        );
        assert!(fixture_catalog_v6(vec![exile_bad_slot]).is_err());
    }

    #[test]
    fn copy_stack_item_and_phase_out_permanent_admission_v6_gates() {
        use crate::game::artifacts::CapabilityProfile;
        use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };

        let stack_spell = TargetRequirement::StackSpell {
            predicate: None,
            exclude_self: true,
        };
        let stack_spell_or_ability = TargetRequirement::StackSpellOrAbility {
            predicate: None,
            exclude_self: true,
        };

        let copy_spell = spell_card(
            vec![stack_spell.clone()],
            vec![Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }],
        );
        assert!(fixture_catalog_v6(vec![copy_spell.clone()]).is_ok());
        assert!(catalog_at_version(copy_spell, 5).is_err());

        let copy_ability = spell_card(
            vec![stack_spell_or_ability],
            vec![Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }],
        );
        assert!(fixture_catalog_v6(vec![copy_ability]).is_ok());

        let copy_wrong_target = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::Retarget,
            }],
        );
        assert!(fixture_catalog_v6(vec![copy_wrong_target]).is_err());

        let phase_out = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::PhaseOutPermanent { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![phase_out.clone()]).is_ok());
        assert!(catalog_at_version(phase_out, 5).is_err());

        let phase_out_wrong_target = spell_card(
            vec![stack_spell],
            vec![Operation::PhaseOutPermanent { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![phase_out_wrong_target]).is_err());
    }

    #[test]
    fn goad_detain_suspect_manifest_top_admission_v6_gates() {
        use crate::game::artifacts::CapabilityProfile;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };
        let artifact_perm = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        let stack_spell = TargetRequirement::StackSpell {
            predicate: None,
            exclude_self: true,
        };

        // Goad: v6 accept (default + rest_of_game), v5 reject, non-creature reject.
        let goad = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Goad {
                target: 0,
                rest_of_game: false,
            }],
        );
        assert!(fixture_catalog_v6(vec![goad.clone()]).is_ok());
        assert!(catalog_at_version(goad, 5).is_err());

        let goad_rest = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Goad {
                target: 0,
                rest_of_game: true,
            }],
        );
        assert!(fixture_catalog_v6(vec![goad_rest]).is_ok());

        let goad_wrong_target = spell_card(
            vec![artifact_perm.clone()],
            vec![Operation::Goad {
                target: 0,
                rest_of_game: false,
            }],
        );
        assert!(fixture_catalog_v6(vec![goad_wrong_target]).is_err());

        // Detain: v6 accept (non-creature permanent), v5 reject, non-permanent reject.
        let detain = spell_card(
            vec![artifact_perm.clone()],
            vec![Operation::Detain { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![detain.clone()]).is_ok());
        assert!(catalog_at_version(detain, 5).is_err());

        let detain_wrong_target = spell_card(
            vec![stack_spell],
            vec![Operation::Detain { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![detain_wrong_target]).is_err());

        // Suspect: v6 accept (creature), v5 reject, non-creature reject.
        let suspect = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Suspect { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![suspect.clone()]).is_ok());
        assert!(catalog_at_version(suspect, 5).is_err());

        let suspect_wrong_target = spell_card(
            vec![artifact_perm],
            vec![Operation::Suspect { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![suspect_wrong_target]).is_err());

        // ManifestTop: v6 accept (untargeted), v5 reject.
        let manifest = spell_card(vec![], vec![Operation::ManifestTop]);
        assert!(fixture_catalog_v6(vec![manifest.clone()]).is_ok());
        assert!(catalog_at_version(manifest, 5).is_err());
    }

    #[test]
    fn life_batch_declared_attack_requires_attack_trigger() {
        use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};

        // Agate-Blade Assassin shape: SelfAttacked with DeclaredAttack loss + controller gain.
        let agate_blade = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(1),
                        losers: RecipientRef::DeclaredAttack,
                        gain: CompanionGain::None,
                    },
                },
                Operation::GainLife { amount: 1 },
            ],
        );
        assert!(fixture_catalog_v6(vec![agate_blade]).is_ok());

        let drain_attack = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Fixed(2),
                        recipient: RecipientRef::Controller,
                    },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![drain_attack]).is_ok());

        // Adjacent reject: non-attack trigger lacks an attack occurrence binding.
        let etb_reject = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![etb_reject]).is_err());

        // Adjacent reject: spell lacks an attack occurrence binding.
        let spell_reject = spell_card(
            vec![],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![spell_reject]).is_err());

        // Adjacent reject: DeclaredAttack is not an admitted companion gain recipient.
        let bad_gain_reject = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::CommittedLoss {
                        recipient: RecipientRef::DeclaredAttack,
                    },
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_gain_reject]).is_err());
    }

    #[test]
    fn sequence_tap_detain_suspect_admits_multi_target_and_rejects_bad_targets() {
        use crate::game::artifacts::CapabilityProfile;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };
        let artifact_perm = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        let stack_spell = TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        };

        // TapTarget sequence: 2 permanent targets accepted in v6, rejected in v5.
        let tap_two = spell_card(
            vec![artifact_perm.clone(), TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 1 },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![tap_two.clone()]).is_ok());
        assert!(catalog_at_version(tap_two, 5).is_err());

        // Adjacent reject: TapTarget sequence with missing target slot or stack target.
        let tap_missing = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 1 },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![tap_missing]).is_err());

        let tap_stack = spell_card(
            vec![stack_spell.clone()],
            vec![Operation::Sequence {
                body: vec![Operation::TapTarget { target: 0 }],
            }],
        );
        assert!(fixture_catalog_v6(vec![tap_stack]).is_err());

        // Detain sequence: 2 permanent targets accepted in v6, rejected for stack spell.
        let detain_two = spell_card(
            vec![artifact_perm.clone(), TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::Detain { target: 0 },
                    Operation::Detain { target: 1 },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![detain_two]).is_ok());

        let detain_stack = spell_card(
            vec![artifact_perm.clone(), stack_spell],
            vec![Operation::Sequence {
                body: vec![
                    Operation::Detain { target: 0 },
                    Operation::Detain { target: 1 },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![detain_stack]).is_err());

        // Suspect sequence: 2 creatures accepted in v6, non-creature rejected.
        let suspect_two = spell_card(
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::Suspect { target: 0 },
                    Operation::Suspect { target: 1 },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![suspect_two]).is_ok());

        let suspect_artifact = spell_card(
            vec![TargetRequirement::Creature, artifact_perm],
            vec![Operation::Sequence {
                body: vec![
                    Operation::Suspect { target: 0 },
                    Operation::Suspect { target: 1 },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![suspect_artifact]).is_err());
    }

    #[test]
    fn prohibit_next_untap_accepts_permanents_and_rejects_invalid_targets_or_steps() {
        use crate::game::artifacts::CapabilityProfile;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };
        let land_perm = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        };
        let nonland_perm = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_none: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        };

        // Stensia Innkeeper shape: ETB trigger on opponent land.
        let innkeeper = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![land_perm.clone()],
            vec![
                Operation::TapTarget { target: 0 },
                Operation::ProhibitNextUntap {
                    target: 0,
                    steps: 1,
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![innkeeper.clone()]).is_ok());
        assert!(catalog_at_version(innkeeper, 5).is_err());

        // Ojutai shape: nonland permanent with steps = 2 also admitted in v6.
        let ojutai = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![nonland_perm],
            vec![
                Operation::TapTarget { target: 0 },
                Operation::ProhibitNextUntap {
                    target: 0,
                    steps: 2,
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![ojutai]).is_ok());

        // Adjacent rejects: player target and unsupported step count (3).
        let player_target = spell_card(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            }],
        );
        assert!(fixture_catalog_v6(vec![player_target]).is_err());

        let bad_steps = spell_card(
            vec![land_perm],
            vec![Operation::ProhibitNextUntap {
                target: 0,
                steps: 3,
            }],
        );
        assert!(fixture_catalog_v6(vec![bad_steps]).is_err());
    }

    #[test]
    fn sequence_tap_and_prohibit_next_untap_admits_multi_target_and_rejects_bad_shapes() {
        use crate::game::artifacts::CapabilityProfile;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };
        let land_perm = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        };

        // Two-target Snow Day / tap_targets[prohibit_next_untap] shape in Sequence.
        let tap_and_freeze_two = spell_card(
            vec![land_perm, TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 1,
                    },
                    Operation::TapTarget { target: 1 },
                    Operation::ProhibitNextUntap {
                        target: 1,
                        steps: 1,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![tap_and_freeze_two.clone()]).is_ok());
        assert!(catalog_at_version(tap_and_freeze_two, 5).is_err());

        // Single-target Sequence with steps = 2 also admitted in v6.
        let freeze_two_steps = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 2,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![freeze_two_steps]).is_ok());

        // Adjacent rejects: invalid step counts (0 and 3), player target, missing slot, 5 targets.
        for bad_steps in [0, 3] {
            let bad = spell_card(
                vec![TargetRequirement::Creature],
                vec![Operation::Sequence {
                    body: vec![
                        Operation::TapTarget { target: 0 },
                        Operation::ProhibitNextUntap {
                            target: 0,
                            steps: bad_steps,
                        },
                    ],
                }],
            );
            assert!(fixture_catalog_v6(vec![bad]).is_err());
        }

        let player_target = spell_card(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::Sequence {
                body: vec![Operation::ProhibitNextUntap {
                    target: 0,
                    steps: 1,
                }],
            }],
        );
        assert!(fixture_catalog_v6(vec![player_target]).is_err());

        let missing_slot = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 1,
                        steps: 1,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![missing_slot]).is_err());

        let five_targets = spell_card(
            vec![
                TargetRequirement::Creature,
                TargetRequirement::Creature,
                TargetRequirement::Creature,
                TargetRequirement::Creature,
                TargetRequirement::Creature,
            ],
            vec![Operation::Sequence {
                body: vec![
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 1,
                    },
                    Operation::ProhibitNextUntap {
                        target: 1,
                        steps: 1,
                    },
                    Operation::ProhibitNextUntap {
                        target: 2,
                        steps: 1,
                    },
                    Operation::ProhibitNextUntap {
                        target: 3,
                        steps: 1,
                    },
                    Operation::ProhibitNextUntap {
                        target: 4,
                        steps: 1,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![five_targets]).is_err());
    }

    #[test]
    fn create_token_variants_admit_announced_player_target_and_reject_adjacent() {
        use crate::game::artifacts::CapabilityProfile;
        use crate::game::artifacts::instruction::CopySpecOrigin;

        let catalog_at_version = |card: CardDefinition, tokens: Vec<TokenDefinition>, version: u16| {
            Catalog::from_lowered_card(card, tokens, version, CapabilityProfile::CommanderReview)
        };
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let token = TokenDefinition {
            id: token_id.clone(),
            parent_card: SPELL_ID.into(),
            parent_ability: format!("{SPELL_ID}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["bear".into()],
            colors: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        };

        // CreateToken -> AnnouncedTarget { slot: 0 } (v6 ok, v5 err, creature target err).
        let token_for_opp = spell_card(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        );
        assert!(fixture_catalog_v6_with_tokens(vec![token_for_opp.clone()], vec![token.clone()]).is_ok());
        assert!(catalog_at_version(token_for_opp, vec![token.clone()], 5).is_err());

        let token_for_creature = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        );
        assert!(fixture_catalog_v6_with_tokens(vec![token_for_creature], vec![token.clone()]).is_err());

        // CreateToken inside Sequence with AnnouncedTarget { slot: 0 }.
        let seq_path = crate::game::artifacts::instruction_path::InstructionPath::flat(0)
            .unwrap()
            .child(
                crate::game::artifacts::instruction_path::InstructionBranch::Sequence,
                0,
            )
            .unwrap();
        let mut seq_token = token.clone();
        seq_token.id =
            crate::game::artifacts::derivative_id(&format!("{SPELL_ID}:spell"), &seq_path).unwrap();
        seq_token.instruction_path = Some(seq_path);
        let token_in_seq = spell_card(
            vec![TargetRequirement::Player],
            vec![Operation::Sequence {
                body: vec![Operation::CreateToken {
                    token: seq_token.id.clone(),
                    count: 1,
                    recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            }],
        );
        assert!(fixture_catalog_v6_with_tokens(vec![token_in_seq], vec![seq_token]).is_ok());

        // CreateTokenAmount -> AnnouncedTarget { slot: 0 } (ok) and missing slot (err).
        let token_amount_ok = spell_card(
            vec![TargetRequirement::Player],
            vec![Operation::CreateTokenAmount {
                token: token_id.clone(),
                amount: AmountExpr::Fixed(2),
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        );
        assert!(fixture_catalog_v6_with_tokens(vec![token_amount_ok], vec![token.clone()]).is_ok());

        let token_amount_missing = spell_card(
            vec![TargetRequirement::Player],
            vec![Operation::CreateTokenAmount {
                token: token_id,
                amount: AmountExpr::Fixed(2),
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 1 }),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        );
        assert!(fixture_catalog_v6_with_tokens(vec![token_amount_missing], vec![token]).is_err());

        // CreateTokenCopy: target creature at slot 0, recipient player at slot 1 (ok).
        let copy_to_player = spell_card(
            vec![TargetRequirement::Creature, TargetRequirement::OpponentPlayer],
            vec![Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 1 }),
                tapped: false,
                attacking: false,
                cleanup: None,
                origin: CopySpecOrigin::Target,
                copy_exception: None,
                temporary_keywords: vec![],
                keyword_duration: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![copy_to_player]).is_ok());

        // Adjacent reject: CreateTokenCopy with same slot for permanent and player recipient.
        let copy_same_slot = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false,
                attacking: false,
                cleanup: None,
                origin: CopySpecOrigin::Target,
                copy_exception: None,
                temporary_keywords: vec![],
                keyword_duration: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![copy_same_slot]).is_err());
    }

    #[test]
    fn wave7f_life_batch_target_controller_shuffle_and_destroy_owner_life() {
        use crate::game::artifacts::CapabilityProfile;
        use crate::game::artifacts::instruction::CounterTargetDestination;
        use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };
        let stack_spell = TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        };
        let artifact_or_enchantment = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..ObjectPredicate::default()
            },
        };
        let graveyard_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };

        // 1. LifeBatch with TargetController after Destroy (v6 ok, v5 err).
        let destroy_then_lose = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::Destroy { target: 0 },
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(2),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![destroy_then_lose.clone()]).is_ok());
        assert!(catalog_at_version(destroy_then_lose, 5).is_err());

        // LifeBatch with TargetController after CounterStackTarget (Undermine / Countersquall shape).
        let counter_then_lose = spell_card(
            vec![stack_spell.clone()],
            vec![
                Operation::CounterStackTarget {
                    target: 0,
                    destination: CounterTargetDestination::Graveyard,
                },
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(3),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![counter_then_lose]).is_ok());

        // Adjacent reject: standalone TargetController LifeBatch without preceding destroy/exile/counter.
        let standalone_tc_life = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![standalone_tc_life]).is_err());

        // Adjacent reject: TargetController LifeBatch must not target a player.
        let player_tc_life = spell_card(
            vec![TargetRequirement::OpponentPlayer],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![player_tc_life]).is_err());

        // Adjacent reject: AnnouncedTarget LifeBatch still rejects permanent and stack targets.
        let announced_on_creature = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![announced_on_creature]).is_err());

        let announced_on_stack = spell_card(
            vec![stack_spell],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![announced_on_stack]).is_err());

        // 2. Standalone ShuffleTargetIntoOwnerLibrary (Deglamer shape: v6 spell/trigger ok, v5 err, graveyard err).
        let deglamer = spell_card(
            vec![artifact_or_enchantment.clone()],
            vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![deglamer.clone()]).is_ok());
        assert!(catalog_at_version(deglamer, 5).is_err());

        let trigger_shuffle = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![artifact_or_enchantment.clone()],
            vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![trigger_shuffle]).is_ok());

        let graveyard_shuffle = spell_card(
            vec![graveyard_creature],
            vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![graveyard_shuffle]).is_err());

        let shuffle_bad_followup = spell_card(
            vec![artifact_or_enchantment],
            vec![
                Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
                Operation::GainLife { amount: 2 },
            ],
        );
        assert!(fixture_catalog_v6(vec![shuffle_bad_followup]).is_err());

        // 3. Destroy + GainLifeAmount { Fixed, TargetOwner } (Misfortune's Gain / Path of Peace shape).
        let path_of_peace = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::Destroy { target: 0 },
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(4),
                    recipient: RecipientRef::TargetOwner { slot: 0 },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![path_of_peace.clone()]).is_ok());
        assert!(catalog_at_version(path_of_peace, 5).is_err());

        // Adjacent reject: zero fixed amount and mismatched slot.
        let zero_life_destroy = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::Destroy { target: 0 },
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(0),
                    recipient: RecipientRef::TargetOwner { slot: 0 },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![zero_life_destroy]).is_err());

        let wrong_slot_destroy = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::Destroy { target: 0 },
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(4),
                    recipient: RecipientRef::TargetOwner { slot: 1 },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![wrong_slot_destroy]).is_err());
    }

    #[test]
    fn wave8_admission_widenings_positive_reject_and_prev6_gates() {
        use crate::game::artifacts::CapabilityProfile;
        use crate::game::artifacts::CombatStateFilter;
        use crate::game::artifacts::action_targets::{
            TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
            TargetGroupId,
        };
        use crate::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::allocated_damage::AllocatedDamage;
        use crate::game::artifacts::cost::CostSpec;
        use crate::game::artifacts::instruction::{
            CopySpecOrigin, CounterTargetDestination, DamagePreventionKind, DamagePreventionMode,
            DamagePreventionSubject, PublicZoneRelationAxis, PublicZoneSeatScope,
            PublicZoneSelection, TokenCleanup, TokenCopyException, TokenKeywordDuration,
        };
        use crate::game::artifacts::instruction_path::EffectCondition;
        use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };
        let controlled_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let priority_equip = |access: ActivationAccess, timing: ActivationTiming, tap_source: bool| {
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access,
                    timing,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0, 0, 0, 2, 0, 0],
                        },
                        tap_source,
                        sacrifice_source: false,
                        exile_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            }
        };

        // 1. AttachSource: instant-speed equip + non-ETB trigger (V6 ok, V5 err, bad tap/access err).
        let equipment_with = |kind: AbilityKind,
                              targets: Vec<TargetRequirement>,
                              instructions: Vec<Operation>| {
            let mut card = permanent_card_with_ability(kind, targets.clone(), instructions);
            card.card_types = vec![CardType::Artifact];
            card.subtypes = vec!["equipment".to_string()];
            card.power = None;
            card.toughness = None;
            card.abilities.push(AbilityDefinition {
                id: format!("{SPELL_ID}:equip"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 2,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets,
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            });
            card
        };
        let instant_equip = equipment_with(
            priority_equip(
                ActivationAccess::BattlefieldController,
                ActivationTiming::Priority,
                false,
            ),
            vec![controlled_creature.clone()],
            vec![Operation::AttachSource { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![instant_equip.clone()]).is_ok());
        assert!(catalog_at_version(instant_equip, 5).is_err());

        let tap_instant_equip = equipment_with(
            priority_equip(
                ActivationAccess::BattlefieldController,
                ActivationTiming::Priority,
                true,
            ),
            vec![controlled_creature.clone()],
            vec![Operation::AttachSource { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![tap_instant_equip]).is_err());

        let hand_instant_equip = equipment_with(
            priority_equip(
                ActivationAccess::HandOwner,
                ActivationTiming::Priority,
                false,
            ),
            vec![controlled_creature.clone()],
            vec![Operation::AttachSource { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![hand_instant_equip]).is_err());

        let trigger_attach = equipment_with(
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Controlled,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![controlled_creature],
            vec![Operation::AttachSource { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![trigger_attach.clone()]).is_ok());
        assert!(catalog_at_version(trigger_attach, 5).is_err());

        // 2. MovePublicZoneSet::Filtered Graveyard -> Hand with Owner axis (V6 ok, V5 err, exclude_source/controller err).
        let gy_to_hand = |axis: PublicZoneRelationAxis, exclude_source: bool| {
            spell_card(
                vec![],
                vec![Operation::MovePublicZoneSet {
                    selection: PublicZoneSelection::Filtered {
                        origin: Zone::Graveyard,
                        destination: Zone::Hand,
                        axis,
                        scope: PublicZoneSeatScope::Actor,
                        exclude_source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_all: vec![CardType::Enchantment],
                            ..ObjectPredicate::default()
                        },
                    },
                }],
            )
        };
        let chimes = gy_to_hand(PublicZoneRelationAxis::Owner, false);
        assert!(fixture_catalog_v6(vec![chimes.clone()]).is_ok());
        assert!(catalog_at_version(chimes, 5).is_err());
        assert!(fixture_catalog_v6(vec![gy_to_hand(PublicZoneRelationAxis::Owner, true)]).is_err());
        assert!(fixture_catalog_v6(vec![gy_to_hand(PublicZoneRelationAxis::Controller, false)]).is_err());

        // 3. AllocatedDamage with battlefield_creature Object target group (V6 ok, V5 err, noncreature Object err).
        let alloc_card = |predicate: ObjectPredicate| {
            let mut card = spell_card(
                vec![],
                vec![Operation::AllocatedDamage {
                    allocation: AllocatedDamage::Split {
                        group: TargetGroupId(0),
                        total: 3,
                    },
                }],
            );
            card.abilities[0].target_groups = vec![TargetGroup {
                id: TargetGroupId(0),
                requirement: TargetRequirement::Object { predicate },
                count: TargetCount::Range {
                    minimum: 1,
                    maximum: 3,
                },
                division: None,
                division_spec: Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: TargetDivisionTotal::Fixed(3),
                    min_per_target: 1,
                }),
                distinct_controllers: false,
                globally_distinct: false,
                different_from_groups: vec![],
            }];
            card
        };
        let flying_creatures = alloc_card(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        });
        assert!(fixture_catalog_v6(vec![flying_creatures.clone()]).is_ok());
        assert!(catalog_at_version(flying_creatures, 5).is_err());
        let noncreature_group = alloc_card(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        });
        assert!(fixture_catalog_v6(vec![noncreature_group]).is_err());

        // 4. PaidKicker V6 child operations + Sequence PlaceCountersOnSet (V6 ok, V5 err, nested cond err).
        let kicker_damage = |then_body: Vec<Operation>, else_body: Vec<Operation>| {
            let mut card = spell_card(
                vec![TargetRequirement::AnyTarget],
                vec![Operation::Conditional {
                    condition: EffectCondition::PaidKicker,
                    then_body,
                    else_body,
                }],
            );
            card.abilities[0].costs = Some(CostSpec {
                objects: vec![],
                x_units: 0,
                kicker: Some(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
                addons: vec![],
                payment_modifiers: vec![],
                extended_mana: None,
            });
            card
        };
        let roil = kicker_damage(
            vec![Operation::Damage {
                amount: 5,
                target: 0,
            }],
            vec![Operation::Damage {
                amount: 3,
                target: 0,
            }],
        );
        assert!(fixture_catalog_v6(vec![roil.clone()]).is_ok());
        assert!(catalog_at_version(roil, 5).is_err());
        let nested_kicker = kicker_damage(
            vec![Operation::Conditional {
                condition: EffectCondition::PaidKicker,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }],
            vec![],
        );
        assert!(fixture_catalog_v6(vec![nested_kicker]).is_err());

        let seq_counters = spell_card(
            vec![],
            vec![Operation::Sequence {
                body: vec![
                    Operation::PlaceCountersOnSet {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::PlaceCountersOnSet {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Planeswalker],
                            ..ObjectPredicate::default()
                        },
                        kind: CounterKind::Loyalty,
                        count: 1,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![seq_counters.clone()]).is_ok());
        assert!(catalog_at_version(seq_counters, 5).is_err());

        // 5. TargetController after Damage (Rakdos Ickspitter ok V6, V5 err; ReturnToHand stays rejected).
        let ickspitter = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        sacrifice_source: false,
                        exile_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![TargetRequirement::Creature],
            vec![
                Operation::Damage {
                    amount: 1,
                    target: 0,
                },
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(1),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![ickspitter.clone()]).is_ok());
        assert!(catalog_at_version(ickspitter, 5).is_err());
        let vapor_snag_reject = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::ReturnToHand { target: 0 },
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(1),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![vapor_snag_reject]).is_err());

        // 6. Attack occurrence binding via Timing::Attack EachMember (V6 ok, V5 err, OneOrMore/Step err).
        let attack_life = |timing: Timing, cardinality: Cardinality| {
            permanent_card_with_ability(
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing,
                        cardinality,
                        limit: None,
                        intervening: None,
                    }),
                },
                vec![],
                vec![Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(1),
                        losers: RecipientRef::DeclaredAttack,
                        gain: CompanionGain::Simultaneous {
                            amount: AmountExpr::Fixed(1),
                            recipient: RecipientRef::Controller,
                        },
                    },
                }],
            )
        };
        let campaign = attack_life(
            Timing::Attack {
                subject: AttackSubject::Controlled,
            },
            Cardinality::EachMember,
        );
        assert!(fixture_catalog_v6(vec![campaign.clone()]).is_ok());
        assert!(catalog_at_version(campaign, 5).is_err());
        assert!(fixture_catalog_v6(vec![attack_life(
            Timing::Attack {
                subject: AttackSubject::Controlled,
            },
            Cardinality::OneOrMore,
        )])
        .is_err());
        assert!(fixture_catalog_v6(vec![attack_life(
            Timing::Step {
                step: crate::game::scheduler::Step::Upkeep,
                player: crate::game::events::StepPlayer::Controller(PlayerRelation::Controller),
            },
            Cardinality::EachMember,
        )])
        .is_err());

        // 7. Singletons: Noble Vestige, Feldon of the Third Path, Takeno's Cavalry, Deny the Witch.
        let vestige = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        sacrifice_source: false,
                        exile_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![TargetRequirement::PlayerOrPlaneswalker],
            vec![Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(1),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
            }],
        );
        assert!(fixture_catalog_v6(vec![vestige.clone()]).is_ok());
        assert!(catalog_at_version(vestige, 5).is_err());

        let feldon = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 2,
                            colored: [0, 0, 0, 1, 0, 0],
                        },
                        tap_source: true,
                        sacrifice_source: false,
                        exile_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            }],
            vec![Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                origin: CopySpecOrigin::GraveyardTarget,
                copy_exception: Some(TokenCopyException {
                    add_card_types: vec![CardType::Artifact],
                    ..TokenCopyException::default()
                }),
                temporary_keywords: vec![Keyword::Haste],
                keyword_duration: Some(TokenKeywordDuration::ZoneObject),
            }],
        );
        assert!(fixture_catalog_v6(vec![feldon.clone()]).is_ok());
        assert!(catalog_at_version(feldon, 5).is_err());

        let cavalry = |combat_state: Option<CombatStateFilter>| {
            permanent_card_with_ability(
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        subtypes_any: vec!["spirit".into()],
                        combat_state,
                        ..ObjectPredicate::default()
                    },
                }],
                vec![Operation::Damage {
                    amount: 1,
                    target: 0,
                }],
            )
        };
        let takenos = cavalry(Some(CombatStateFilter::AttackingOrBlocking));
        assert!(fixture_catalog_v6(vec![takenos.clone()]).is_ok());
        assert!(catalog_at_version(takenos, 5).is_err());
        assert!(fixture_catalog_v6(vec![cavalry(Some(CombatStateFilter::AttackingOrTapped))]).is_err());
        assert!(fixture_catalog_v6(vec![cavalry(None)]).is_err());

        let deny = spell_card(
            vec![TargetRequirement::StackSpellOrAbility {
                exclude_self: true,
                predicate: None,
            }],
            vec![Operation::CounterStackFollowup {
                target: 0,
                body: vec![Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(2),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                }],
                destination: CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![deny.clone()]).is_ok());
        assert!(catalog_at_version(deny, 5).is_err());
    }

    #[test]
    fn wave8_batch3_return_source_destruction_batch_owner_life_and_stack_ability() {
        use crate::game::artifacts::action_targets::StackAbilityKind;
        use crate::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::instruction::{
            CounterTargetDestination, StackCopySource, StackCopyTargetMode,
        };
        use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
        use crate::game::artifacts::{AuraEnchant, CapabilityProfile};

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };

        // 1. ReturnSourceToHand on schema-v6 Aura activated abilities (top-level + ordered leaf).
        let aura_enchant = AuraEnchant {
            ability: format!("{SPELL_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let make_aura = |targets: Vec<TargetRequirement>, instructions: Vec<Operation>| {
            let mut card = spell_card(vec![aura_enchant.target_requirement()], vec![]);
            card.card_types = vec![CardType::Enchantment];
            card.subtypes = vec!["aura".into()];
            card.aura_enchant = Some(aura_enchant.clone());
            card.abilities.push(AbilityDefinition {
                id: format!("{SPELL_ID}:ab1"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                            tap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets,
                instructions,
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            });
            card
        };
        let aura_bounce = make_aura(vec![], vec![Operation::ReturnSourceToHand]);
        assert!(fixture_catalog_v6(vec![aura_bounce.clone()]).is_ok());
        assert!(catalog_at_version(aura_bounce, 5).is_err());

        let aura_seq_bounce = make_aura(
            vec![],
            vec![Operation::Sequence {
                body: vec![Operation::ReturnSourceToHand],
            }],
        );
        assert!(fixture_catalog_v6(vec![aura_seq_bounce.clone()]).is_ok());
        assert!(catalog_at_version(aura_seq_bounce, 5).is_err());

        let aura_seq_targeted_reject = make_aura(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![Operation::ReturnSourceToHand],
            }],
        );
        assert!(fixture_catalog_v6(vec![aura_seq_targeted_reject]).is_err());

        // 2. DestructionBatch + GainLifeAmount { Fixed, TargetOwner } (Misfortune's Gain / Path of Peace).
        let destroy_batch_owner = |recipients: RecipientRef,
                                   regeneration: RegenerationPolicy,
                                   amount: i32,
                                   life_slot: u8| {
            spell_card(
                vec![TargetRequirement::Creature],
                vec![
                    Operation::DestructionBatch {
                        batch: DestructionBatch {
                            recipients,
                            regeneration,
                        },
                    },
                    Operation::GainLifeAmount {
                        amount: AmountExpr::Fixed(amount),
                        recipient: RecipientRef::TargetOwner { slot: life_slot },
                    },
                ],
            )
        };
        let misfortunes_gain = destroy_batch_owner(
            RecipientRef::AnnouncedTarget { slot: 0 },
            RegenerationPolicy::Allowed,
            4,
            0,
        );
        assert!(fixture_catalog_v6(vec![misfortunes_gain.clone()]).is_ok());
        assert!(catalog_at_version(misfortunes_gain, 5).is_err());

        let no_regen_owner = destroy_batch_owner(
            RecipientRef::AnnouncedTarget { slot: 0 },
            RegenerationPolicy::Prohibited,
            4,
            0,
        );
        assert!(fixture_catalog_v6(vec![no_regen_owner]).is_ok());

        let batch_zero_life = destroy_batch_owner(
            RecipientRef::AnnouncedTarget { slot: 0 },
            RegenerationPolicy::Allowed,
            0,
            0,
        );
        assert!(fixture_catalog_v6(vec![batch_zero_life]).is_err());

        let batch_wrong_slot = destroy_batch_owner(
            RecipientRef::AnnouncedTarget { slot: 0 },
            RegenerationPolicy::Allowed,
            4,
            1,
        );
        assert!(fixture_catalog_v6(vec![batch_wrong_slot]).is_err());

        let batch_sweep_reject = destroy_batch_owner(
            RecipientRef::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            RegenerationPolicy::Allowed,
            4,
            0,
        );
        assert!(fixture_catalog_v6(vec![batch_sweep_reject]).is_err());

        // 3. CounterStackTarget / CounterStackFollowup / CopyStackItem with StackAbility on schema-v6.
        let stack_ability = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: None,
        };
        let stack_activated = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: None,
        };
        let counter_ability = spell_card(
            vec![stack_ability.clone()],
            vec![Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![counter_ability.clone()]).is_ok());
        assert!(catalog_at_version(counter_ability, 5).is_err());

        let counter_followup_ability = spell_card(
            vec![stack_activated],
            vec![Operation::CounterStackFollowup {
                target: 0,
                body: vec![Operation::Draw { amount: 1 }],
                destination: CounterTargetDestination::Graveyard,
            }],
        );
        assert!(fixture_catalog_v6(vec![counter_followup_ability.clone()]).is_ok());
        assert!(catalog_at_version(counter_followup_ability, 5).is_err());

        let copy_ability = spell_card(
            vec![stack_ability],
            vec![Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }],
        );
        assert!(fixture_catalog_v6(vec![copy_ability.clone()]).is_ok());
        assert!(catalog_at_version(copy_ability, 5).is_err());
    }

    #[test]
    fn wave8r_admission_strict_selection_and_optional() {
        use crate::game::artifacts::quantity::ObjectRead;
        use crate::game::artifacts::recipient::OptionalControlled;
        use crate::game::artifacts::CapabilityProfile;
        use crate::game::layers::Modifier;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };

        let dynamic_amount = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };

        // 1. ModifySelectionDynamic admits subtype-only battlefield predicates in V6 only
        //    (Haldir, Lorien Lieutenant shape: Elves you control gain vigilance and +X/+X).
        let elf_all = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_all: vec!["elf".into()],
            exclude_source: true,
            ..ObjectPredicate::default()
        };
        let haldir_all = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelectionDynamic {
                predicate: elf_all.clone(),
                amount: dynamic_amount.clone(),
                keywords: vec![Keyword::Vigilance],
            }],
        );
        assert!(fixture_catalog_v6(vec![haldir_all.clone()]).is_ok());
        assert!(catalog_at_version(haldir_all, 5).is_err());

        let elf_any = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["elf".into()],
            exclude_source: true,
            ..ObjectPredicate::default()
        };
        let haldir_any = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelectionDynamic {
                predicate: elf_any,
                amount: dynamic_amount.clone(),
                keywords: vec![Keyword::Vigilance],
            }],
        );
        assert!(fixture_catalog_v6(vec![haldir_any.clone()]).is_ok());
        assert!(catalog_at_version(haldir_any, 5).is_err());

        // Reject dynamic subtype-only when Creature is excluded, no type/subtype is present,
        // or keywords repeat.
        let excluded_creature_dyn = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelectionDynamic {
                predicate: ObjectPredicate {
                    types_none: vec![CardType::Creature],
                    ..elf_all.clone()
                },
                amount: dynamic_amount.clone(),
                keywords: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![excluded_creature_dyn]).is_err());

        let empty_filter_dyn = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelectionDynamic {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                amount: dynamic_amount.clone(),
                keywords: vec![],
            }],
        );
        assert!(fixture_catalog_v6(vec![empty_filter_dyn]).is_err());

        let dup_kw_dyn = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelectionDynamic {
                predicate: elf_all,
                amount: dynamic_amount,
                keywords: vec![Keyword::Vigilance, Keyword::Vigilance],
            }],
        );
        assert!(fixture_catalog_v6(vec![dup_kw_dyn]).is_err());

        // 2. ModifySelection admits subtype_any-only battlefield predicates in V6 only
        //    (Gnarling Targ shape: Klingons and Warriors you control get +2/+0 and trample).
        let targ_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["klingon".into(), "warrior".into()],
            ..ObjectPredicate::default()
        };
        let gnarling_targ = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelection {
                predicate: targ_pred.clone(),
                modifier: Modifier {
                    power: 2,
                    toughness: 0,
                    keywords: vec![Keyword::Trample],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![gnarling_targ.clone()]).is_ok());
        assert!(catalog_at_version(gnarling_targ, 5).is_err());

        let excluded_creature_fixed = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::ModifySelection {
                predicate: ObjectPredicate {
                    types_none: vec![CardType::Creature],
                    ..targ_pred
                },
                modifier: Modifier {
                    power: 2,
                    toughness: 0,
                    keywords: vec![],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![excluded_creature_fixed]).is_err());

        // 3. OptionalControlled untargeted body alongside a sibling that consumes target 0
        //    is admitted in V6 only; unused or missing targets stay strictly rejected.
        let destroy_and_may_draw = spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::Destroy { target: 0 },
                Operation::OptionalControlled {
                    optional: OptionalControlled {
                        actor: RecipientRef::Controller,
                        body: vec![Operation::Draw { amount: 1 }],
                    },
                },
            ],
        );
        assert!(fixture_catalog_v6(vec![destroy_and_may_draw.clone()]).is_ok());
        assert!(catalog_at_version(destroy_and_may_draw, 5).is_err());

        let unused_target_may_draw = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::Draw { amount: 1 }],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![unused_target_may_draw]).is_err());

        let missing_target_may_bounce = spell_card(
            vec![],
            vec![Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::ReturnToHand { target: 0 }],
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![missing_target_may_bounce]).is_err());

        // 4. ModifyTarget with P/T bonus on ObjectAlternatives (creature or Vehicle shape)
        //    stays strictly rejected until layers/modifiers.rs supports non-creature P/T mods.
        let creature_or_vehicle = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["vehicle".into()],
                    ..ObjectPredicate::default()
                },
            ],
        };
        let motorcycle_pt = Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                power: 2,
                toughness: 0,
                keywords: vec![],
            },
            condition: None,
        };
        assert!(!operation_target_is_supported(
            &motorcycle_pt,
            &creature_or_vehicle,
            6
        ));
    }

    #[test]
    fn wave9a_v6_prelude_creature_power_damage_pair() {
        use crate::game::artifacts::{CapabilityProfile, CounterKind};
        use crate::game::combat::creature_damage::CreatureDamageMode;
        use crate::game::layers::Modifier;

        let catalog_at_version = |card: CardDefinition, version: u16| {
            Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
        };

        let two_creatures = vec![TargetRequirement::Creature, TargetRequirement::Creature];
        let modify_slot0 = Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                power: 1,
                toughness: 1,
                keywords: vec![],
            },
            condition: None,
        };
        let modify_slot1 = Operation::ModifyTarget {
            target: 1,
            modifier: Modifier {
                power: 1,
                toughness: 1,
                keywords: vec![],
            },
            condition: None,
        };
        let counters_slot0 = Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        };
        let counters_slot1 = Operation::AddCounters {
            target: 1,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        };
        let proliferate = Operation::Proliferate;
        let bite_01 = Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::OneSided,
        };
        let bite_10 = Operation::CreaturePowerDamage {
            source: 1,
            recipient: 0,
            mode: CreatureDamageMode::OneSided,
        };

        // V6 accepts all three 2-instruction prelude shapes; V5 rejects all three.
        for prelude in [modify_slot0.clone(), counters_slot0, proliferate] {
            let card = spell_card(two_creatures.clone(), vec![prelude, bite_01.clone()]);
            assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
            assert!(catalog_at_version(card, 5).is_err());
        }

        // Swapped (1, 0) roles are rejected in V6.
        let swapped = spell_card(two_creatures.clone(), vec![modify_slot0.clone(), bite_10]);
        assert!(fixture_catalog_v6(vec![swapped]).is_err());

        // Prelude targeting slot 1 instead of slot 0 is rejected in V6.
        for bad_prelude in [modify_slot1, counters_slot1] {
            let wrong_slot = spell_card(two_creatures.clone(), vec![bad_prelude, bite_01.clone()]);
            assert!(fixture_catalog_v6(vec![wrong_slot]).is_err());
        }

        // Trailing instruction after CreaturePowerDamage is rejected in V6.
        let trailing = spell_card(
            two_creatures,
            vec![
                modify_slot0.clone(),
                bite_01.clone(),
                Operation::Draw { amount: 1 },
            ],
        );
        assert!(fixture_catalog_v6(vec![trailing]).is_err());

        // 3+ targets are rejected in V6.
        let three_targets = spell_card(
            vec![
                TargetRequirement::Creature,
                TargetRequirement::Creature,
                TargetRequirement::Creature,
            ],
            vec![modify_slot0, bite_01],
        );
        assert!(fixture_catalog_v6(vec![three_targets]).is_err());
    }
}
