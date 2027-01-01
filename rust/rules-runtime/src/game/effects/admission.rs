//! Validate each authored effect once and produce its immutable executable operand.

mod amounts_and_damage;
mod behavior;
mod header;
mod ordered_leaves;
mod predicates;
mod result_operands;
mod targets;

use super::{invalid_artifact, modifiers, stack_activation, zone_results};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, Catalog, ModeDefinition, Operation, RecipientRef,
};
use crate::game::artifacts::effect_operands::{
    CanonicalEffect, normalize_with_controller_damage_authority,
};
use crate::game::artifacts::instruction_path::{InstructionPath, visit_instruction_paths};
use crate::game::wire::Error;
use amounts_and_damage::validate_target_reference;
use behavior::validate_target_use;
use header::{enclosing_choose_option_target, validate_header, validate_root};
use ordered_leaves::validate_ordered_leaf;
use predicates::{is_resolving_kind, is_self_tap, is_spell_or_triggered};

#[cfg(test)]
use crate::game::events;
#[cfg(test)]
use crate::game::artifacts::{
    ActivationResult, ActivationTiming, CardType, ControllerRelation, CounterKind, Keyword,
    ObjectPredicate, TargetRequirement, TriggerEvent,
};
#[cfg(test)]
use crate::game::artifacts::library::LibraryInstruction;
#[cfg(test)]
use crate::game::artifacts::quantity::BoundAmountRef;
#[cfg(test)]
use crate::game::state::Zone;
#[cfg(test)]
use predicates::subtype_only_selection_v6;
#[cfg(test)]
use targets::operation_target_is_supported;

pub(crate) struct AdmittedInstruction {
    pub path: InstructionPath,
    pub operand: CanonicalEffect,
}

#[derive(Debug)]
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
            amounts_and_damage::validate_mill_count_binding(operation, targets)?;
            if catalog.schema_version() < 6 && operation.requires_v6() {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 6",
                ));
            }
            if matches!(
                operation,
                Operation::CreateTokenCopy { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::CommittedSacrifice { .. }
                    | Operation::OfferOptionalManaPayment { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnToHandTargets { .. }
                    | Operation::ModifyTargetSubtypes { .. }
                    | Operation::ReturnLinkedExiled { .. }
                    | Operation::Transform { .. }
                    | Operation::MadnessCastChoice { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::ScheduleExtraCombat { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::CreateDamageRedirection { .. }
                    | Operation::AddMana { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::PutGraveyardTargetsInLibrary { .. }
                    | Operation::MoveSourceToOwnerZone { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::DiscardHandsThenDraw { .. }
                    | Operation::SearchNamedLibraryOrGraveyard { .. }
                    | Operation::SearchTargetNamedLibrary { .. }
                    | Operation::Exploit
                    | Operation::ChooseGraveyardCardToZone { .. }
                    | Operation::TemptWithTheRing
                    | Operation::VentureIntoDungeon
                    | Operation::TakeInitiative
                    | Operation::CumulativeUpkeep { .. }
                    | Operation::ScheduleDelayedTrigger { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ExchangePermanentControl { .. }
                    | Operation::GiveControl { .. }
                    | Operation::ChooseMana { .. }
                    | Operation::Proliferate
                    | Operation::RevealColoredHandThenEffect { .. }
                    | Operation::ChooseUntapLands { .. }
                    | Operation::PlaceCountersOnSet { .. }
                    | Operation::DoubleCountersOnSet { .. }
                    | Operation::GainControlSet { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::AddCountersAmount { .. }
                    | Operation::AddSourceCountersAmount { .. }
                    | Operation::AddEventObjectCounters { .. }
                    | Operation::ModifyBoundAttackerDynamic { .. }
                    | Operation::ModifyBoundEntryObject { .. }
                    | Operation::PlaceCountersOnSetAmount { .. }
                    | Operation::PlacePlayerCountersAmount { .. }
                    | Operation::ModifySourceCharacteristics { .. }
                    | Operation::ModifySelectionCharacteristics { .. }
                    | Operation::ModifyTargetCharacteristics { .. }
                    | Operation::ModifySourceAttachment { .. }
                    | Operation::UntapSourceAttachment { .. }
                    | Operation::RegenerateSourceAttachment { .. }
                    | Operation::GrantSourceAttachmentDeclarationRestriction { .. }
                    | Operation::InspectHandAndAct { .. }
                    | Operation::InspectTargetLibrary { .. }
                    | Operation::Bolster { .. }
                    | Operation::AddSourceTypesUntilEndOfTurn { .. }
                    | Operation::DeathReturnWithCounter { .. }
                    | Operation::Amass { .. }
                    | Operation::Populate
                    | Operation::InvestigateSequential { .. }
                    | Operation::Monstrosity { .. }
                    | Operation::Renown { .. }
                    | Operation::BecomeSaddled
                    | Operation::CopyStackItem { .. }
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::Goad { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTop
                    | Operation::ManifestDread
                    | Operation::ManifestTopAttachSourceAsAura
                    | Operation::KinshipReveal { .. }
                    | Operation::Discover { .. }
                    | Operation::ReturnOwnCommanderToHand
                    | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
                    | Operation::Connive { .. }
                    | Operation::OfferModularCounterTransfer { .. }
                    | Operation::OfferGraftCounterMovement
                    | Operation::ChooseMyriadTokenDestinations
                    | Operation::EncoreTokens
                    | Operation::Extort
                    | Operation::RecycleGraveyardsIntoLibraries { .. }
                    | Operation::ReturnRandomGraveyardCards { .. }
                    | Operation::PrepareSource
                    | Operation::GainClassLevel { .. }
                    | Operation::ChooseCreatureType { .. }
                    | Operation::ChooseBasicLandType { .. }
                    | Operation::AddCountersToTargets { .. }
                    | Operation::CounterContextStack { .. }
                    | Operation::SuspectSourceAttachment
                    | Operation::SuspectSource
                    | Operation::ClearSuspected { .. }
                    | Operation::Endure { .. }
                    | Operation::ReanimateWithFollowup { .. }
                    | Operation::ReanimateControllerGraveyardTop { .. }
                    | Operation::ReanimateContextCardLki { .. }
                    | Operation::ReturnContextCardLkiToOwnerHand { .. }
                    | Operation::ReanimateAttachmentDeparture { .. }
                    | Operation::ModifyTargets { .. }
                    | Operation::ChooseAttackingTokenDestinations { .. }
                    | Operation::ExileSourceAttachment { .. }
                    | Operation::DestroySourceAttachment { .. }
                    | Operation::TapSourceAttachment { .. }
                    | Operation::TapEventObject { .. }
                    | Operation::ProhibitNextUntapEventObject { .. }
        | Operation::DestroyEventObject { .. }
                    | Operation::PhaseOutSource
                    | Operation::ApplyDelayedReferredObject { .. }
                    | Operation::MoveEventCardToOwnerZone { .. }
                    | Operation::ExileDeathArrivals
                    | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
                    | Operation::ReanimateGraveyardTargetsWithSelfDamage
                    | Operation::ExileDiscardedCardForPlay { .. }
                    | Operation::BoundedHandCast { .. }
                    | Operation::CastTargetedGraveyardSpell { .. }
                    | Operation::GrantCastPermission { .. }
                    | Operation::ExileTopAndChooseForPlay { .. }
                    | Operation::GrantSetDeclarationRestriction { .. }
                    | Operation::DestroyAllWithFollowup { .. }
                    | Operation::MovePublicZoneSetWithFollowup { .. }
                    | Operation::AttachTargetToEntry { .. }
                    | Operation::ReflexiveTrigger { .. }
                    | Operation::RemoveFromCombat { .. }
                    | Operation::GrantNextSpellCostReduction { .. }
            ) {
                operation.validate()?;
            }
            let targets = if matches!(operation, Operation::AttachTargetToEntry { .. }) {
                use crate::game::artifacts::action_targets::{
                    TargetCount, TargetGroup, TargetGroupId,
                };
                use crate::game::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
                use crate::game::events::{Cardinality, SourceRoster, Timing, ZoneTiming};
                use crate::game::state::Zone;

                let expected_group = TargetGroup::new(
                    TargetGroupId(0),
                    TargetRequirement::Object {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["equipment".to_owned()],
                            ..ObjectPredicate::default()
                        },
                    },
                    TargetCount::UpTo(1),
                );
                let entry_trigger = matches!(&ability.kind, AbilityKind::Triggered { event }
                    if !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub|
                        sub.source == SourceRoster::Battlefield
                            && sub.cardinality == Cardinality::EachMember
                            && matches!(&sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, ..
                            } | Timing::ZoneFiltered {
                                transition: ZoneTiming::Enter, ..
                            })
                    ));
                if catalog.schema_version() < 6
                    || !entry_trigger
                    || mode.is_some()
                    || !path.children().is_empty()
                    || ability.costs.is_some()
                    || instructions != [Operation::AttachTargetToEntry { target: 0 }]
                    || !targets.is_empty()
                    || target_groups != [expected_group]
                {
                    return Err(invalid_artifact(
                        "entry attachment needs one up-to-one controlled Equipment group and a per-entry trigger",
                    ));
                }
                // Check the one *possible* slot using the existing scalar operand
                // validators. Never flatten the actual zero-or-one declaration.
                std::slice::from_ref(&target_groups[0].requirement)
            } else {
                targets
            };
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
                        | Operation::DiscardDrawUpTo { .. }
                        | Operation::GainLife { .. }
                        | Operation::AddCounters { .. }
                        | Operation::AddSourceCounters { .. }
                        | Operation::AddCountersAmount { .. }
                        | Operation::AddSourceCountersAmount { .. }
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
                    instructions.len() > 1,
                    catalog.schema_version(),
                )?;
                if matches!(
                    operation,
                    Operation::TapTarget { .. }
                        | Operation::UntapTarget { .. }
                        | Operation::ModifyTargetSubtypes { .. }
                        | Operation::ModifyTargetCharacteristics { .. }
                        | Operation::GainControl { .. }
                        | Operation::GiveControl { .. }
                        | Operation::DestructionBatch { .. }
                        | Operation::Detain { .. }
                        | Operation::Suspect { .. }
                        | Operation::OfferModularCounterTransfer { .. }
                        | Operation::ProhibitNextUntap { .. }
                        | Operation::TapTargetWhileSourceRemainsTapped { .. }
                        | Operation::CreateToken {
                            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                            ..
                        }
                ) && !matches!(root, Operation::Sequence { .. })
                {
                    return Err(invalid_artifact(
                        "ordered tap, untap, subtype modify, gain control, destruction batch, detain, suspect, untap prohibition, and targeted token children require a sequence",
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
                            } | Operation::CreateTokenDynamicPT {
                                recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                                ..
                            } | Operation::CreateTokenCopy {
                                recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                                ..
                            } | Operation::GiveControl { .. }
                            | Operation::ExchangePermanentControl { .. }
                        )
                    {
                        let seq_prev = if matches!(operation, Operation::GiveControl { .. })
                            && let [child] = path.children()
                            && let Some(slot) = usize::from(child.slot).checked_sub(1)
                        {
                            child.branch.body(root).and_then(|body| body.get(slot))
                        } else {
                            None
                        };
                        validate_target_reference(
                            catalog,
                            ability,
                            targets,
                            target_groups,
                            operation,
                            seq_prev,
                            None,
                        )?;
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
                fn check_target_slots(
                    cond: &crate::game::artifacts::quantity::PublicCondition,
                    target_count: usize,
                ) -> Result<(), Error> {
                    use crate::game::artifacts::quantity::PublicCondition;
                    match cond {
                        PublicCondition::TargetMatches { slot, .. }
                        | PublicCondition::TargetEnteredThisTurn { slot }
                        | PublicCondition::TargetCharacteristicAtMost { slot, .. }
                        | PublicCondition::OriginalTargetControllerEqualsResolver { slot, .. } => {
                            if usize::from(*slot) >= target_count {
                                return Err(invalid_artifact(
                                    "target-slot public condition exceeds ability target count",
                                ));
                            }
                        }
                        PublicCondition::All { conditions }
                        | PublicCondition::Any { conditions } => {
                            for child in conditions {
                                check_target_slots(child, target_count)?;
                            }
                        }
                        _ => {}
                    }
                    Ok(())
                }
                let crate::game::artifacts::instruction_path::EffectCondition::PublicCondition(inner) = condition else {
                    unreachable!()
                };
                check_target_slots(inner, targets.len())?;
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
                    } else if public_condition_root && path.children().len() == 1 {
                        path.root()
                            .checked_sub(1)
                            .and_then(|index| instructions.get(index))
                    } else {
                        None
                    }
                } else {
                    path.root()
                        .checked_sub(1)
                        .and_then(|index| instructions.get(index))
                };
                let enclosing_choose_target = if catalog.schema_version() >= 6 {
                    enclosing_choose_option_target(root, path)
                } else {
                    None
                };
                target_used |= validate_root(
                    catalog,
                    ability,
                    targets,
                    instructions,
                    target_groups,
                    operation,
                    previous,
                    enclosing_choose_target,
                )?;
            }
            normalize_with_controller_damage_authority(
                operation.clone(),
                catalog.schema_version() < 6 || is_self_tap(&ability.kind),
            )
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

#[cfg(test)]
mod tests;
