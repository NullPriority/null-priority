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

fn is_landfall_ordinal_ladder(ability: &AbilityDefinition, root: &Operation) -> bool {
    use crate::game::artifacts::{CardType, ControllerRelation, ManaColor, ObjectPredicate};
    use crate::game::artifacts::instruction::ManaRetention;
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::{AmountExpr, PublicCondition};
    use crate::game::state::Zone;

    fn branches(operation: &Operation, expected: u32) -> Option<(&[Operation], &[Operation])> {
        let Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::AbilityResolutionOrdinal { ordinal }),
            then_body,
            else_body,
        } = operation else {
            return None;
        };
        (*ordinal == expected).then_some((then_body, else_body))
    }

    if !predicates::is_controlled_land_entry(&ability.kind)
        || ability.has_mode_shape()
        || ability.costs.is_some()
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || ability.instructions.as_slice() != std::slice::from_ref(root)
    {
        return false;
    }
    let Some(([Operation::GainLife { amount: 4 }], [second])) = branches(root, 1) else {
        return false;
    };
    let Some((mana, [third])) = branches(second, 2) else {
        return false;
    };
    let Some(([Operation::DamageBatch { batch }], [])) = branches(third, 3) else {
        return false;
    };
    let colors = [ManaColor::White, ManaColor::Blue, ManaColor::Red, ManaColor::Green];
    let planeswalkers = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_all: vec![CardType::Planeswalker],
        ..ObjectPredicate::default()
    };
    mana.len() == colors.len()
        && mana.iter().zip(colors).all(|(operation, expected)| matches!(operation,
            Operation::AddMana {
                color, amount: AmountExpr::Fixed(1), retain_until: ManaRetention::EndOfStep,
                spend_restriction: None, recipient: None,
            } if *color == expected))
        && batch.amount == AmountExpr::Fixed(4)
        && matches!(batch.recipients.as_slice(),
            [RecipientRef::Opponents, RecipientRef::Battlefield { predicate }] if *predicate == planeswalkers)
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
            if matches!(operation, Operation::ChooseTurnMana { .. })
                && (!path.children().is_empty() || mode.is_some() || instructions.len() != 1)
            {
                return Err(invalid_artifact("retained mana requires a standalone trigger"));
            }
            if catalog.schema_version() < 4 && operation.requires_v4() {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 4",
                ));
            }
            if matches!(operation, Operation::ProhibitPreventionUntilEndOfTurn)
                && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || mode.is_some() || !path.children().is_empty() || instructions.len() != 1
                    || !targets.is_empty() || !target_groups.is_empty())
            {
                return Err(invalid_artifact("turn prevention prohibition requires one untargeted spell"));
            }
            if let Operation::ProhibitNextUntapEventObject {
                source: crate::game::artifacts::instruction::EventObjectRef::AttackingSource, steps,
            } = operation {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
                let self_attack = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked | TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack { subject: AttackSubject::Source },
                        cardinality: Cardinality::EachMember,
                        limit: None, intervening: None,
                    })
                });
                if catalog.schema_version() < 6 || !self_attack || *steps != 1
                    || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || instructions.len() != 1 || !path.children().is_empty()
                {
                    return Err(invalid_artifact("source untap prohibition requires a single self attack"));
                }
            }
            if matches!(operation, Operation::ProliferateThenPhaseOut)
                && !(catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Spell)
                    && mode.is_none() && targets.is_empty() && target_groups.is_empty()
                    && instructions.len() == 1 && path.children().is_empty())
            {
                return Err(invalid_artifact("controlled phase-out needs one untargeted proliferate spell"));
            }
            if let Operation::ChooseManaAmount { amount, .. } = operation {
                use crate::game::artifacts::quantity::AmountExpr;
                let scope = match amount {
                    AmountExpr::PublicQuery { .. } => matches!(ability.kind, AbilityKind::Triggered { .. }),
                    _ => matches!(ability.kind, AbilityKind::Spell),
                };
                if !scope || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some() || !path.children().is_empty()
                {
                    return Err(invalid_artifact("variable mana needs its untargeted resolving frame"));
                }
            }
            if let Operation::ChooseCardsApnap { selection } = operation {
                use crate::game::artifacts::ApnapAction;
                if matches!(selection.action, ApnapAction::DiscardOrLoseLife { .. } | ApnapAction::SacrificeOrLoseFour) {
                    use crate::game::events::Timing;
                    use crate::game::scheduler::Step;
                    let AbilityKind::Triggered { event } = &ability.kind else {
                        return Err(invalid_artifact("object payment requires a triggered choice"));
                    };
                    let subs = event.subscriptions();
                    let timing_ok = match (selection.action, event, subs) {
                        (ApnapAction::DiscardOrLoseLife { loss: 5 },
                            crate::game::artifacts::TriggerEvent::SpellCast { predicate }, _) => {
                            use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
                            use crate::game::state::Zone;
                            catalog.schema_version() >= 6
                                && mode.is_none() && path.children().is_empty()
                                && instructions.len() == 1
                                && predicate == &ObjectPredicate {
                                    zones: vec![Zone::Stack],
                                    controller: ControllerRelation::Opponent,
                                    ..ObjectPredicate::default()
                                }
                        }
                        (action, _, [sub]) => matches!(
                            (action, &sub.timing),
                            (ApnapAction::DiscardOrLoseLife { loss: 5 }, Timing::SpellCast { .. })
                                | (ApnapAction::DiscardOrLoseLife { loss: 3 | 6 }, Timing::Step { step: Step::Upkeep, .. })
                                | (ApnapAction::SacrificeOrLoseFour, Timing::Step { step: Step::End, .. })
                        ),
                        _ => false,
                    };
                    if !timing_ok || !targets.is_empty() || !target_groups.is_empty() {
                        return Err(invalid_artifact("object payment lacks its occurrence binding"));
                    }
                    selection.validate()?;
                }
            }
            if let Operation::GiveControl {
                recipient: crate::game::artifacts::RecipientRef::UniquePlayerMaximum { metric }, ..
            } = operation {
                use crate::game::artifacts::{TriggerEvent, quantity::PublicCondition, trigger::PlayerRelation};
                use crate::game::events::{InterveningCondition, SourceRoster, StepPlayer, Timing};
                use crate::game::scheduler::Step;
                if !targets.is_empty() || !target_groups.is_empty() || instructions.len() != 1
                    || !path.children().is_empty() || !ability.modes.is_empty()
                    || !matches!(&ability.kind, crate::game::artifacts::AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub)
                    } if sub.source == SourceRoster::Battlefield && sub.limit.is_none()
                        && matches!(sub.timing, Timing::Step {
                            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                        })
                        && matches!(&sub.intervening, Some(InterveningCondition::Public {
                            condition: PublicCondition::UniquePlayerMaximum { metric: guard }
                        }) if guard == metric))
                {
                    return Err(invalid_artifact("unique control recipient needs matching controller upkeep guard"));
                }
            }
            let targets = if let Operation::PlaceSourceDepartureCounters { target, death_only } = operation {
                use crate::game::artifacts::action_targets::TargetCount;
                use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                let expected = if *death_only { ZoneTiming::Dies } else { ZoneTiming::Leave };
                let valid_trigger = matches!(&ability.kind, AbilityKind::Triggered {
                    event: crate::game::artifacts::TriggerEvent::Subscription(sub)
                } if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none()
                    && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::Zone {
                        transition, subject: SubjectRelation::Source, predicate, ..
                    } if *transition == expected && (*death_only ||
                        predicate.state_predicate.as_ref().and_then(|state| state.has_any_counter) == Some(true))));
                if !valid_trigger || *target != 0 || mode.is_some() || instructions.len() != 1
                    || !path.children().is_empty() || ability.costs.is_some()
                {
                    return Err(invalid_artifact("departure counters require a self-departure trigger"));
                }
                match (targets, target_groups) {
                    ([_], []) => targets,
                    ([], [group]) if *death_only && group.count == TargetCount::UpTo(1)
                        && group.division.is_none() && group.division_spec.is_none() => {
                            std::slice::from_ref(&group.requirement)
                        }
                    _ => return Err(invalid_artifact("departure counters need a single creature slot")),
                }
            } else {
                targets
            };
            if matches!(operation, Operation::RestoreCreatureControlToOwners)
                && (!path.children().is_empty() || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some() || instructions.len() != 1
                    || !(matches!(ability.kind, AbilityKind::Triggered { .. }) || stack_activation(&ability.kind)))
            {
                return Err(invalid_artifact("restore creature control requires one untargeted trigger or activation"));
            }
            if let Operation::DiscardHands {
                players: RecipientRef::ContextPlayer, random_count,
            } = operation {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::events::{DamageRecipientKind, SelfCombatDamageRecipient, Timing};
                let damage_to_player = matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::Subscription(sub) if matches!(sub.timing,
                            Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, .. }
                            | Timing::SelfDamageDealt { recipient: DamageRecipientKind::Player, .. })));
                if !damage_to_player || *random_count != Some(1) || !targets.is_empty()
                    || !target_groups.is_empty() || instructions.len() != 1 || !path.children().is_empty()
                {
                    return Err(invalid_artifact("random event discard needs a player damage trigger"));
                }
            }
            if matches!(operation, Operation::DiscardRandomAmount { .. })
                && (!matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(targets, [crate::game::artifacts::TargetRequirement::Player])
                    || !target_groups.is_empty() || instructions.len() != 1 || !path.children().is_empty()
                    || !ability.costs.as_ref().is_some_and(|price| price.x_units == 1))
            {
                return Err(invalid_artifact("random discard X needs a single player and one paid X"));
            }
            if let Operation::ExileTopWithTypeRewards { rewards } = operation {
                use crate::game::artifacts::{CardType, ManaColor, trigger::PlayerRelation};
                use crate::game::events::{StepPlayer, Timing};
                use crate::game::scheduler::Step;
                operation.validate()?;
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("exile rewards require a trigger"));
                };
                let subs = event.subscriptions();
                let first = rewards[0].token_definition().and_then(|id| catalog.token(id));
                let second = rewards[1].token_definition().and_then(|id| catalog.token(id));
                if catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty()
                    || instructions.len() != 1 || !targets.is_empty() || !target_groups.is_empty()
                    || subs.len() != 1 || !matches!(subs[0].timing, Timing::Step {
                        step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                    })
                    || !first.is_some_and(|card| card.card_types == [CardType::Creature]
                        && card.colors == [ManaColor::Red] && card.subtypes == ["dinosaur"]
                        && card.power == Some(3) && card.toughness == Some(1)
                        && card.keywords.is_empty() && card.abilities.is_empty() && !card.legendary)
                    || !second.is_some_and(|card| card.subtypes == ["treasure"]
                        && crate::game::artifacts::token::is_exact_ability_token(card))
                {
                    return Err(invalid_artifact("exile reward definitions or upkeep binding differ"));
                }
            }
            amounts_and_damage::validate_mill_count_binding(operation, targets)?;
            if matches!(operation, Operation::DrawForAmount { .. }) && !path.children().is_empty() {
                return Err(invalid_artifact("targeted X draw requires a top-level spell instruction"));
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
                    | Operation::CollectiveSourceDamage { .. } | Operation::ChooseOption { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::PutGraveyardTargetsInLibrary { .. }
                    | Operation::MoveSourceToOwnerZone { .. }
                    | Operation::MoveEnchantedCreature { .. }
                    | Operation::ReturnSpellToHand { .. }
                    | Operation::DiscardRandomAmount { .. } | Operation::DiscardHands { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::ShuffleHandThenDraw { .. }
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
                    | Operation::ChooseTurnMana { .. }
                    | Operation::ChooseMana { .. }
                    | Operation::OfferManaForOpponentsIslands
                    | Operation::ChooseManaAmount { .. }
                    | Operation::Proliferate
                    | Operation::RevealColoredHandThenEffect { .. }
                    | Operation::ChooseUntapLands { .. }
                    | Operation::PlaceCountersOnTargetPlayerSet { .. }
                    | Operation::PlaceCountersOnSet { .. }
                    | Operation::DoubleCountersOnSet { .. }
                    | Operation::RestoreCreatureControlToOwners
                    | Operation::GainControlSet { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::AddCountersAmount { .. }
                    | Operation::AddSourceCountersAmount { .. }
                    | Operation::EntrantPower { .. }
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
                    | Operation::ReturnCounterlessDeathTapped
                    | Operation::AddSourceTypesUntilEndOfTurn { .. }
                    | Operation::ReanimateDepartedPermanent
                    | Operation::DeathReturnWithCounter { .. }
                    | Operation::Amass { .. }
                    | Operation::Populate
                    | Operation::CreatePromisedToken { .. }
                    | Operation::InvestigateSequential { .. }
                    | Operation::CreateAttackingOpponentToken { .. }
                    | Operation::CreateTokensForDepartureCounters { .. }
                    | Operation::Monstrosity { .. }
                    | Operation::Renown { .. }
                    | Operation::SpellAscend
                    | Operation::BecomeSaddled
                    | Operation::ChangeSingleSpellTarget
                    | Operation::CopyStackItem { .. }
                    | Operation::PhaseOutTargets {}
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::Goad { .. }
                    | Operation::GoadCreatures { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTopWithCounters { .. }
                    | Operation::ManifestDreadAttachSource
                    | Operation::ManifestTop
                    | Operation::ManifestTopTwo | Operation::ManifestHand
                    | Operation::CloakTop | Operation::CloakTopFiveChooseTwo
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
                    | Operation::ExileDeathForReflexive { .. }
                    | Operation::ExileDistinctControllerTargets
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
                    | Operation::AttachTargetEquipment { .. }
                    | Operation::AttachTargetToEntry { .. }
                    | Operation::ReflexiveTrigger { .. }
                    | Operation::RemoveFromCombat { .. }
                    | Operation::GrantNextUncounterable { .. }
                    | Operation::GrantNextSpellCostReduction { .. }
            ) {
                operation.validate()?;
            }
            if let Operation::RemoveFromCombat { untap_after:true, .. } = operation
                && (!stack_activation(&ability.kind) || targets.len()!=1 || !target_groups.is_empty()
                    || instructions.len()!=1 || mode.is_some() || !path.children().is_empty())
            {
                return Err(invalid_artifact("post-removal untap requires one activated combat target"));
            }
            if crate::game::effects::choose_option::chosen_transfer(operation) {
                use crate::game::artifacts::action_targets::TargetCount;
                let [donor,recipient] = target_groups else { return Err(invalid_artifact("counter transfer requires two groups")); };
                if catalog.schema_version() < 6 || !stack_activation(&ability.kind)
                    || !path.children().is_empty() || instructions.len()!=1 || mode.is_some()
                    || !targets.is_empty() || ![donor,recipient].iter().all(|group| {
                        group.globally_distinct && group.count == TargetCount::Fixed(1)
                            && group.requirement.is_battlefield_object()
                            && group.division.is_none() && group.division_spec.is_none()
                    })
                    || !matches!(&donor.requirement, crate::game::artifacts::TargetRequirement::Object { predicate }
                        if predicate.controller == crate::game::artifacts::ControllerRelation::ContextController)
                {
                    return Err(invalid_artifact("invalid chosen counter transfer operands"));
                }
            }
            if let Operation::TapWhileSourceControlled { optional } = operation {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::events::{Cardinality, SourceRoster, Timing, ZoneTiming};
                let entry_trigger = match &ability.kind {
                    AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield } => true,
                    AbilityKind::Triggered { event } => !event.subscriptions().is_empty()
                        && event.subscriptions().iter().all(|sub| {
                            sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember
                                && matches!(&sub.timing,
                                    Timing::Zone { transition: ZoneTiming::Enter, .. }
                                    | Timing::ZoneFiltered { transition: ZoneTiming::Enter, .. })
                        }),
                    _ => false,
                };
                if catalog.schema_version() < 6 || !entry_trigger || mode.is_some()
                    || !path.children().is_empty() || instructions.len() != 1 || ability.costs.is_some()
                    || !Operation::controlled_tap_targets_match(*optional, targets, target_groups)
                {
                    return Err(invalid_artifact("controlled-source restraint requires an entry creature target"));
                }
            }
            if let Operation::AttachTargetEquipment { to_source } = operation {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::artifacts::trigger::PlayerRelation;
                use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
                use crate::game::scheduler::Step;
                let valid = match &ability.kind {
                    AbilityKind::Triggered { event } => {
                        let self_entry = matches!(event, TriggerEvent::SelfEnteredBattlefield);
                        let combat = matches!(event, TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Step {
                                step: Step::BeginningCombat,
                                player: StepPlayer::Controller(PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            },
                            cardinality: Cardinality::EachMember, limit: None, intervening: None,
                        }));
                        (combat || (self_entry && !*to_source)) && targets.is_empty()
                            && ability.costs.is_none() && !ability.has_mode_shape()
                            && target_groups == Operation::triggered_equipment_groups(*to_source, self_entry).as_slice()
                    }
                    _ => {
                        let controlled = matches!(&ability.kind, AbilityKind::Activated { .. })
                            && stack_activation(&ability.kind);
                        (controlled || matches!(&ability.kind, AbilityKind::Spell))
                            && target_groups.is_empty()
                            && Operation::equipment_targets_match(targets, controlled, *to_source)
                    }
                };
                if catalog.schema_version() < 6 || !valid || mode.is_some()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("invalid fixed Equipment attachment operands"));
                }
            }
            if let Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::MillAndFollowup {
                followup: crate::game::artifacts::MillFollowup::ReturnOneOrSourceCounter { .. }, ..
            }} = operation {
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("entry mill requires a single untargeted trigger"));
                }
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
            if matches!(operation, Operation::DamageByPlayerCount { .. }) {
                operation.validate()?;
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || ability.has_mode_shape() || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("per-player count damage needs one untargeted spell operation"));
                }
            }
            if let Operation::DamageFromOccurrence { amount, target } = operation {
                use crate::game::artifacts::{TargetRequirement, TriggerEvent};
                use crate::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryReduction};
                use crate::game::events::{Cardinality, Timing, ZoneTiming};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("event damage requires a triggered ability"));
                };
                let valid = match amount {
                    AmountExpr::Fixed(1..) => predicates::is_attack_occurrence_binding(catalog.schema_version(), &ability.kind),
                    AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                        if quantity.domain == QueryDomain::Battlefield
                            && quantity.reduction == QueryReduction::Count
                            && quantity.predicate.controller == crate::game::artifacts::ControllerRelation::ContextController
                            && quantity.predicate.subtypes_all.len() == 1 =>
                        matches!(event, TriggerEvent::EnteredBattlefield { .. })
                            || (!event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub|
                                sub.cardinality == Cardinality::EachMember
                                && matches!(sub.timing, Timing::Zone { transition: ZoneTiming::Enter, .. }))),
                    _ => false,
                };
                if !valid || *target != 0 || !matches!(targets, [TargetRequirement::AnyTarget])
                    || mode.is_some() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("damage must bind one attacker or entrant and one target"));
                }
            }
            if matches!(operation, Operation::DamageOpponentsByArrivalCount) {
                use crate::game::artifacts::{CardType, ControllerRelation, TriggerEvent};
                use crate::game::events::{Cardinality, SourceRoster, Timing, ZoneTiming};
                let qualified = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub)
                } if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::OneOrMore
                    && matches!(&sub.timing, Timing::Zone { transition: ZoneTiming::Enter, predicate, .. }
                        if predicate.controller == ControllerRelation::ContextController
                            && (predicate.types_all.contains(&CardType::Artifact)
                                || predicate.types_any == [CardType::Artifact])));
                if catalog.schema_version() < 6 || !qualified || !targets.is_empty()
                    || !target_groups.is_empty() || !path.children().is_empty()
                    || instructions.len() != 1 || mode.is_some()
                {
                    return Err(invalid_artifact("arrival count damage needs one controlled artifact arrival batch"));
                }
            }
            if let Operation::ProhibitNextUntapEventObject {
                source: crate::game::artifacts::instruction::EventObjectRef::BlockCounterpart,
                steps,
            } = operation {
                use crate::game::artifacts::{CardType, ObjectPredicate, TriggerEvent};
                use crate::game::events::{Cardinality, SourceRoster, Timing};
                use crate::game::state::Zone;
                if catalog.schema_version() < 6 || *steps != 1 || !targets.is_empty()
                    || mode.is_some() || !target_groups.is_empty() || !path.children().is_empty()
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub)
                    } if sub.source == SourceRoster::Battlefield
                        && sub.cardinality == Cardinality::EachMember
                        && sub.limit.is_none()
                        && sub.intervening.is_none()
                        && matches!(&sub.timing, Timing::BlockPair { attacker: Some(predicate) }
                            if predicate == &ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            }))
                {
                    return Err(invalid_artifact("block counterpart untap prohibition requires its creature pair"));
                }
            }
            if matches!(operation, Operation::LoseOnUnpaidUpkeep)
                && !(catalog.schema_version() >= 6
                    && mode.is_none() && !ability.has_mode_shape()
                    && targets.is_empty() && target_groups.is_empty()
                    && matches!(ability.kind, AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::DelayedBoundary
                    })
                    && matches!(instructions, [payment] if payment.is_upkeep_loss_payment())
                    && path.children().len() == 1)
            {
                return Err(invalid_artifact("upkeep loss requires its exact delayed payment branch"));
            }
            if matches!(operation, Operation::GoadAttackTargets)
                || target_groups.iter().any(|group| group.count ==
                    crate::game::artifacts::action_targets::TargetCount::OpponentsAttackedThisTurn)
            {
                use crate::game::artifacts::{CounterKind, TriggerEvent};
                use crate::game::artifacts::action_targets::TargetGroup;
                use crate::game::artifacts::instruction::MultiTargetCounterAmount;
                use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
                let ok = match operation {
                    Operation::GoadAttackTargets =>
                        target_groups == [TargetGroup::attack_history_creatures(false)]
                            && matches!(&ability.kind, AbilityKind::Triggered {
                                event: TriggerEvent::SelfAttacked | TriggerEvent::Subscription(Subscription {
                                    source: SourceRoster::Battlefield,
                                    timing:Timing::Attack {subject:AttackSubject::Source},
                                    cardinality:Cardinality::EachMember,limit:None,intervening:None,
                                })
                            }),
                    Operation::AddCountersToTargets {
                        targets:slots, kind:CounterKind::PlusOnePlusOne,
                        count:MultiTargetCounterAmount::Fixed(1), up_to:None,
                        support_source_context:None, announced_target_count:true,
                    } => slots.is_empty() && target_groups == [TargetGroup::attack_history_creatures(true)]
                        && matches!(&ability.kind, AbilityKind::Triggered {
                            event:TriggerEvent::Subscription(Subscription {
                                source:SourceRoster::Battlefield,
                                timing:Timing::Attack {subject:AttackSubject::Controlled},
                                cardinality:Cardinality::OneOrMore,limit:None,intervening:None,
                            })
                        }),
                    _ => false,
                };
                if !ok || catalog.schema_version() < 6 || mode.is_some()
                    || ability.has_mode_shape() || ability.costs.is_some() || !targets.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("attack-history targets require one exact group and attack trigger"));
                }
            }
            if matches!(operation, Operation::DestroySource) {
                if catalog.schema_version() < 6 || !path.children().is_empty()
                    || !matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldAnyPlayer)
                {
                    return Err(invalid_artifact("public destruction requires its own activation"));
                }
            }
            if matches!(operation, Operation::DestroyBlockingPair) {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
                if catalog.schema_version() < 6 || mode.is_some() || ability.has_mode_shape()
                    || ability.costs.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::BlockPair { attacker: Some(_) },
                            cardinality: Cardinality::EachMember,
                            limit: None, intervening: None,
                        }),
                    })
                {
                    return Err(invalid_artifact("paired destruction requires one untargeted blocker trigger"));
                }
            }
            if matches!(operation, Operation::LifeBatch { batch }
                if batch.losers == RecipientRef::OccurrenceOwner)
                && (!path.children().is_empty() || mode.is_some())
            {
                return Err(invalid_artifact("graveyard owner loss requires its original trigger body"));
            }
            if matches!(operation, Operation::RepeatCombatDamageToOtherOpponents
                | Operation::AttackerDamageEachOpponent { .. })
            {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::events::{AttackSubject, Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("event damage requires a triggered ability"));
                };
                let exact = match (operation, event) {
                    (Operation::AttackerDamageEachOpponent { amount: 1.. },
                        TriggerEvent::SelfAttacked | TriggerEvent::Attacked { .. }) => true,
                    (Operation::AttackerDamageEachOpponent { amount: 1.. },
                        TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                            timing: Timing::Attack { subject: AttackSubject::Source | AttackSubject::Controlled },
                            limit: None, intervening: None,
                        })) => true,
                    (Operation::RepeatCombatDamageToOtherOpponents,
                        TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                            timing: Timing::SelfCombatDamage {
                                recipient: SelfCombatDamageRecipient::Player, opponents_only: true,
                            },
                            limit: None, intervening: None,
                        })) => true,
                    _ => false,
                };
                if !exact || mode.is_some() || ability.has_mode_shape() || ability.costs.is_some()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("opponent damage requires its exact untargeted event"));
                }
            }
            if let Operation::DamageBlockCounterpart { amount } = operation {
                use crate::game::artifacts::TriggerEvent;
                use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};

                let pair = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::BlockCounterpartPair { counterpart: None }
                            | Timing::BecomesBlockedBy { blocker: Some(_) },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    })
                });
                if !pair || *amount == 0
                    || mode.is_some()
                    || ability.has_mode_shape()
                    || ability.costs.is_some()
                    || !targets.is_empty()
                    || !target_groups.is_empty()
                    || !path.children().is_empty()
                    || instructions.len() != 1
                {
                    return Err(invalid_artifact(
                        "block counterpart damage requires a single untargeted per-pair trigger",
                    ));
                }
            }
            if matches!(operation, Operation::CreaturePowerDamageBy {
                mode: crate::game::combat::creature_damage::CreatureDamageMode::DoublePower, ..
            }) || (matches!(operation, Operation::CreaturePowerDamage {
                mode: crate::game::combat::creature_damage::CreatureDamageMode::DoublePower, ..
            }) && (catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty())) {
                return Err(invalid_artifact("double power requires a schema 6 two-target spell body"));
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
            if let Operation::SelectFromHand {
                instruction: crate::game::artifacts::HandSelection::RecruitDiscard { token }
            } = operation {
                let exact_sequence = matches!(instructions,
                    [Operation::Sequence { body }] if body.len() == 2
                        && matches!(body[0],Operation::Draw { amount:1 }) && &body[1] == operation);
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || mode.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !exact_sequence || path.children().len() != 1 || token.is_empty()
                {
                    return Err(invalid_artifact("recruit requires one draw then its private discard"));
                }
            }
            let root = &instructions[path.root()];
            if matches!(operation, Operation::SpellAscend)
                && (path.root() != 0 || !path.children().is_empty() || mode.is_some())
            {
                return Err(invalid_artifact("spell ascend must be the first top-level instruction"));
            }
            if matches!(operation, Operation::CounterUnlessPaidAmount { result: Some(_), .. }
                | Operation::EntrantPower { .. })
                && (!path.children().is_empty() || instructions.len() != 1 || mode.is_some())
            {
                return Err(invalid_artifact("event or conditional payment must be a sole root"));
            }
            if matches!(operation, Operation::ExileDeathForReflexive { .. })
                && !(matches!(root, Operation::OptionalControlled { .. })
                    && path.children().len() == 1 && instructions.len() == 1 && mode.is_none())
            {
                return Err(invalid_artifact("death exile must be a single optional payment"));
            }
            if matches!(operation, Operation::ExileDistinctControllerTargets) {
                return Err(invalid_artifact("per-opponent exile requires the generated death trigger"));
            }
            let ordered = matches!(
                root,
                Operation::Library { .. }
                    | Operation::Sequence { .. }
                    | Operation::Conditional { .. }
            );
            let graveyard_result =
                catalog.schema_version() >= 5 && super::zone_results::is_creature_exile_body(root);
            let mut graveyard_token_condition = false;
            if let Operation::Conditional {
                condition: condition @ crate::game::artifacts::instruction_path::EffectCondition::PriorZoneCardType { .. },
                ..
            } = operation
                && let Some(token) = zone_results::graveyard_creature_exile_token(root)
            {
                use crate::game::artifacts::{ActivationAccess, ActivationResult, ActivationTiming, CardType, ObjectPredicate, TargetRequirement};
                use crate::game::artifacts::object_predicate::SeatRelation;
                use crate::game::state::Zone;
                let any_graveyard = ObjectPredicate {
                    zones: vec![Zone::Graveyard], ..Default::default()
                };
                let opponent_graveyard = ObjectPredicate {
                    owner: Some(SeatRelation::Opponent), ..any_graveyard.clone()
                };
                let declared_target = matches!(targets,
                    [TargetRequirement::Object { predicate }] if *predicate == any_graveyard
                ) || matches!(targets,
                    [TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }]
                        if *predicate == opponent_graveyard
                );
                if catalog.schema_version() < 6 || instructions.len() != 1 || mode.is_some()
                    || !target_groups.is_empty() || !declared_target
                    || !matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::BattlefieldController
                            && activation.timing == ActivationTiming::Priority
                            && activation.result == ActivationResult::Stack)
                    || !catalog.token(token).is_some_and(|definition|
                        definition.card_types == [CardType::Creature] && definition.abilities.is_empty())
                {
                    return Err(invalid_artifact("graveyard creature token requires one public graveyard target and a fixed creature token"));
                }
                condition.validate()?;
                graveyard_token_condition = true;
            }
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
                && !graveyard_token_condition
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
                    || (then_body
                        .iter()
                        .chain(else_body.iter())
                        .any(|child| matches!(child, Operation::Conditional { .. }))
                        && !is_landfall_ordinal_ladder(ability, operation))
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
                        | Operation::CollectiveSourceDamage { .. } | Operation::ChooseOption { .. }
                        | Operation::CounterStackFollowup { .. }
                        | Operation::CounterUnlessPaidAmount { result: Some(_), .. }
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
                    } else if matches!(root, Operation::CounterStackFollowup { .. }
                        | Operation::CounterUnlessPaidAmount { result: Some(_), .. }) {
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
