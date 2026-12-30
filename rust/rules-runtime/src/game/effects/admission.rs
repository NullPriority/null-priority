//! Validate each authored effect once and produce its immutable executable operand.

use super::{invalid_artifact, stack_activation};
use crate::game::artifacts::effect_operands::{CanonicalEffect, normalize};
use crate::game::artifacts::instruction_path::{InstructionPath, visit_instruction_paths};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, CardType, Catalog,
    ControllerRelation, Keyword, ModeDefinition, ObjectPredicate, Operation, RecipientRef,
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
    let (targets, instructions) = match mode {
        Some(mode) => (mode.targets.as_slice(), mode.instructions.as_slice()),
        None => (ability.targets.as_slice(), ability.instructions.as_slice()),
    };
    validate_header(catalog, ability, targets, instructions)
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
            if ordered && !graveyard_result {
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
            }
            if path.children().is_empty() || matches!(root, Operation::OptionalControlled { .. }) {
                let previous = path
                    .root()
                    .checked_sub(1)
                    .and_then(|index| instructions.get(index));
                target_used |=
                    validate_root(catalog, ability, targets, instructions, operation, previous)?;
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
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    let creature_damage =
        current && matches!(instructions, [Operation::CreaturePowerDamage { .. }]);
    if targets.len() > if creature_damage { 2 } else { 1 } {
        return Err(invalid_artifact(format!(
            "ability {} has more targets than its represented body",
            ability.id
        )));
    }
    if !is_spell_or_triggered(&ability.kind)
        && !stack_activation(&ability.kind)
        && (!instructions.is_empty() || !targets.is_empty())
    {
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
    operation: &Operation,
    previous: Option<&Operation>,
) -> Result<bool, Error> {
    validate_result_operands(catalog, ability, targets, instructions, operation)?;
    validate_version(catalog, ability, operation)?;
    validate_amounts(catalog, ability, operation)?;
    validate_target_reference(catalog, ability, targets, operation, previous)?;
    validate_damage(catalog, ability, targets, operation)?;
    validate_behavior(catalog, ability, targets, operation)?;
    validate_modifiers(catalog.schema_version(), ability, targets, instructions, operation)?;
    let uses_life_target = matches!(
        operation,
        Operation::LifeBatch { batch }
            if matches!(batch.losers, RecipientRef::AnnouncedTarget { .. })
    );
    Ok(operation.target_slot().is_some()
        || uses_life_target
        || matches!(operation, Operation::CreaturePowerDamage { .. })
        || super::zone_results::is_creature_exile_body(operation))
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
    if let Some(slot) = operation.target_controller_slot() {
        if !previous.is_some_and(|previous| {
            matches!(
                previous,
                Operation::Destroy { .. } | Operation::DestructionBatch { .. }
            ) && previous.target_slot() == Some(slot)
        }) {
            return Err(invalid_artifact(
                "target-controller token lacks preceding destruction of the same target",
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
            && (catalog.schema_version() != 5
                || !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ));
        if !operation_target_is_supported(operation, requirement, catalog.schema_version())
            || unqualified_mentor
            || (graveyard_exile && (!current || !matches!(ability.kind, AbilityKind::Spell)))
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
        } if !matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Attacked { .. } | TriggerEvent::SelfAttacked
            }
        ) =>
        {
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
        Operation::CounterStackTarget { .. } if !matches!(ability.kind, AbilityKind::Spell) => {
            return Err(invalid_artifact(format!(
                "ability {} is outside the supported spell counter form",
                ability.id
            )));
        }
        Operation::AttachSource { .. }
            if !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack && activation.timing == ActivationTiming::Sorcery
                   && !activation.cost.tap_source && !activation.cost.sacrifice_source)
                && !(catalog.schema_version() >= 3
                    && matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                        }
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
        Operation::CreateToken { recipient, .. }
        | Operation::CreateTokenAmount { recipient, .. } => {
            if recipient.as_ref().is_some_and(|value| {
                !matches!(
                    value,
                    RecipientRef::Controller | RecipientRef::TargetController { .. }
                )
            }) {
                return Err(invalid_artifact(
                    "token creation has an unsupported controller binding",
                ));
            }
        }
        Operation::RemoveAllCounters { predicate, .. } => {
            validate_battlefield_predicate(
                predicate,
                "counter removal predicate is outside the battlefield",
            )?;
        }
        Operation::LifeBatch { batch } => {
            if !life_batch_recipients_admitted(catalog.schema_version(), batch)
                || !is_spell_or_triggered(&ability.kind)
            {
                return Err(invalid_artifact(
                    "scoped life lacks a proved source or recipients",
                ));
            }
            if let RecipientRef::AnnouncedTarget { slot } = batch.losers
                && !matches!(
                    targets.get(usize::from(slot)),
                    Some(TargetRequirement::Player)
                )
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
                || (optional.body[0].target_slot().is_some() != !targets.is_empty())
                || (!targets.is_empty()
                    && (!current
                        || !matches!(
                            ability.kind,
                            AbilityKind::Triggered {
                                event: TriggerEvent::SelfEnteredBattlefield
                            }
                        ) && !(catalog.schema_version() >= 5
                            && is_self_death(&ability.kind)))) =>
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
                || (!keyword_only && !battlefield_creature(predicate))
                || !modifier.is_valid()
            {
                return Err(invalid_artifact(
                    "invalid fixed creature selection modifier",
                ));
            }
        }
        Operation::ModifySelectionDynamic { predicate, .. } => {
            validate_battlefield_predicate(
                predicate,
                "dynamic selection modifier predicate is outside the battlefield",
            )?;
            if !battlefield_creature(predicate) {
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
            use crate::game::artifacts::action_targets::TargetCount;
            use crate::game::artifacts::allocated_damage::AllocatedDamage;
            if !source || !targets.is_empty() || instructions.len() != 1 {
                return Err(invalid_artifact(
                    "allocated damage needs one exact resolving spell group",
                ));
            }
            let [group] = ability.target_groups.as_slice() else {
                return Err(invalid_artifact(
                    "allocated damage needs its one authored damageable group",
                ));
            };
            group.id == allocation.group()
                && group.requirement == TargetRequirement::AnyTarget
                && match allocation {
                    AllocatedDamage::Split { total, .. } => {
                        group.division == Some(*total)
                            && matches!(group.count, TargetCount::Range {minimum:1, maximum} if u32::from(maximum) == *total)
                    }
                    AllocatedDamage::MultiKickerEach {
                        kicker_slot,
                        amount,
                        ..
                    } => {
                        group.division.is_none()
                            && group.count
                                == TargetCount::PaidAddon {
                                    slot: *kicker_slot,
                                    base: 1,
                                }
                            && matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                            && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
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
        Operation::UntapTarget { .. } => stack_activation(&ability.kind),
        Operation::UntapSource => {
            catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Triggered { .. })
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
        Operation::ShuffleTargetIntoOwnerLibrary { .. } | Operation::RevealLibraryTopFor { .. } => {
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
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
        } => source && targets == [TargetRequirement::Player] && instructions.len() == 1,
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
        Operation::Regenerate { .. } => has_selected_sacrifice(ability),
        Operation::RegenerateSource => {
            targets.is_empty()
                && instructions == [Operation::RegenerateSource]
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && activation.cost.costs_mana()
                        && !activation.cost.reserves_source()
                        && activation.requirements.is_empty())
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
        }
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            restriction.validate(catalog.schema_version())?;
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                        }
                    ))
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
                && (source || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::GainLifeAmount { .. } => {
            source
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
                && (targets == [TargetRequirement::Creature]
                    || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
        }
        Operation::Reanimate {
            entry_counter: None,
            ..
        } => source,
        Operation::Reanimate {
            entry_counter: Some(counter),
            ..
        } => {
            source
                && counter.kind == crate::game::artifacts::CounterKind::PlusOnePlusOne
                && counter.count == 1
                && counter.required_type == CardType::Creature
        }
        Operation::TapTarget { .. } => matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield
            }
        ),
        Operation::CreaturePowerDamage {
            source: striker,
            recipient,
            mode,
        } => {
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
            if instruction.is_closed()
                && (matches!(ability.kind, AbilityKind::Spell)
                    || stack_activation(&ability.kind)
                    || version >= 5 && matches!(ability.kind, AbilityKind::Triggered { .. })) =>
        {
            if matches!(instruction, LibraryInstruction::SearchBasicLand { .. })
                && !targets.is_empty()
            {
                return Err(invalid_artifact(
                    "basic-land search cannot invent another target or player",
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
            && matches!(then_body.as_slice(), [Operation::Draw { amount }] if *amount > 0)
            && else_body.is_empty() => {}
        Operation::Draw { amount } if depth > 0 && *amount > 0 => {}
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
            RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. }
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
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_only(predicate));
    match operation {
        Operation::UntapTarget { .. } => {
            matches!(requirement, TargetRequirement::Object { predicate }
            if battlefield_only(predicate) && predicate.subtypes_any == [String::from("forest")])
        }
        Operation::TapTarget { .. } => {
            matches!(requirement, TargetRequirement::Object { predicate }
            if battlefield_creature(predicate) && predicate.controller == ControllerRelation::Opponent)
        }
        Operation::Reanimate { entry_counter, .. } => {
            if entry_counter.is_some() {
                matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(3) }
                    if predicate.zones == [Zone::Graveyard]
                        && predicate.types_any == [CardType::Artifact, CardType::Creature])
            } else {
                super::zone_results::is_bounded_own_graveyard_permanent_target(requirement, 3)
            }
        }
        Operation::OptionalControlled { optional } => optional
            .body
            .first()
            .is_some_and(|child| operation_target_is_supported(child, requirement, schema_version)),
        Operation::AddCounters {
            target: 0,
            kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
            count: 1,
        } => creature || matches!(requirement, TargetRequirement::MentorAttackingCreature),
        Operation::AddCounters { .. } if schema_version >= 6 => permanent,
        Operation::Damage { .. } | Operation::DamageAmount { .. } => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::AnyTarget
                )
        }
        Operation::DrawFor { recipient, .. } => {
            if matches!(recipient, RecipientRef::AnnouncedTarget { .. }) && schema_version >= 6 {
                matches!(requirement, TargetRequirement::Player)
            } else {
                permanent
                    || matches!(requirement, TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Graveyard])
            }
        }
        Operation::Exile { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::RevealLibraryTopFor { .. } => {
            permanent
                || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::ExtraTurn { .. } => matches!(requirement, TargetRequirement::Player),
        Operation::CounterUnlessPaid { .. } => matches!(
            requirement,
            TargetRequirement::StackSpell {
                exclude_self: true,
                ..
            }
        ),
        Operation::ReturnToHand { .. } => {
            permanent || matches!(requirement, TargetRequirement::OwnGraveyard { .. })
        }
        Operation::LifeBatch { .. } => matches!(requirement, TargetRequirement::Player),
        Operation::DestructionBatch { .. }
        | Operation::CreateToken { .. }
        | Operation::CreateTokenAmount { .. } => permanent,
        Operation::CounterStackTarget { .. } => matches!(
            requirement,
            TargetRequirement::StackSpell {
                exclude_self: true,
                ..
            }
        ),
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
                    || condition.as_ref().is_some_and(battlefield_creature))
        }
        _ => creature,
    }
}

fn has_targeted_damage_frame(catalog: &Catalog, ability: &AbilityDefinition) -> bool {
    let kind = &ability.kind;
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

fn is_self_death(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
    if matches!(&subscription.timing, events::Timing::Zone {
        transition: events::ZoneTiming::Dies,
        subject: events::SubjectRelation::Source,
        ..
    }))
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
