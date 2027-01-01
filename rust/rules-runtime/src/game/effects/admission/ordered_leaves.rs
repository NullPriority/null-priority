use super::{invalid_artifact, stack_activation};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationResult, ActivationTiming,
    ChosenCreatureTypeResult,
    CreatureTypeChoiceEffect, CreatureTypeTargetSet, Operation, RecipientRef, TargetRequirement,
};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::wire::Error;
use super::predicates::{
    battlefield_creature, is_attack_occurrence_binding, is_permanent_target_requirement,
    is_resolving_kind,
};

fn filter_uses_discarded_source_mana_value(
    filter: &crate::game::artifacts::private_selection::LibraryCardFilter,
) -> bool {
    filter.mana_value_equal_discarded_source
        || filter
            .any_of
            .iter()
            .any(filter_uses_discarded_source_mana_value)
}

pub(super) fn validate_mill_player(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    player: crate::game::artifacts::library::MillPlayer,
    version: u16,
) -> Result<(), Error> {
    match player {
        crate::game::artifacts::library::MillPlayer::Target { slot } => {
            let slot_ok = slot == 0 || version >= 6;
            if !slot_ok
                || !matches!(
                    targets.get(usize::from(slot)),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                )
            {
                return Err(invalid_artifact(
                    "targeted mill requires a declared player target at the referenced slot",
                ));
            }
        }
        crate::game::artifacts::library::MillPlayer::TargetCurrentController { slot } => {
            if version < 6
                || slot != 0
                || !targets.get(usize::from(slot)).is_some_and(|requirement| {
                    is_permanent_target_requirement(requirement, version)
                        || matches!(
                            requirement,
                            TargetRequirement::StackSpell { .. }
                                | TargetRequirement::StackSpellOrAbility { .. }
                                | TargetRequirement::StackAbility { .. }
                        )
                })
            {
                return Err(invalid_artifact(
                    "target-controller mill requires a declared non-player target at slot 0",
                ));
            }
        }
        crate::game::artifacts::library::MillPlayer::EventRecipient => {
            if version < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. }) {
                return Err(invalid_artifact(format!(
                    "ability {} lacks a trigger context player binding for mill",
                    ability.id
                )));
            }
        }
        crate::game::artifacts::library::MillPlayer::DefendingPlayer
        | crate::game::artifacts::library::MillPlayer::AttackingCreatureController => {
            if version < 6 || !is_attack_occurrence_binding(version, &ability.kind) {
                return Err(invalid_artifact(format!(
                    "ability {} lacks an attack occurrence binding for mill",
                    ability.id
                )));
            }
        }
        crate::game::artifacts::library::MillPlayer::TargetGroup { group } => {
            if version < 6
                || group != 0
                || !ability.target_groups.get(usize::from(group)).is_some_and(|g| {
                    matches!(
                        g.requirement,
                        TargetRequirement::Player | TargetRequirement::OpponentPlayer
                    )
                })
            {
                return Err(invalid_artifact(format!(
                    "ability {} target-group mill requires a v6+ declared player target group at slot 0",
                    ability.id
                )));
            }
        }
        crate::game::artifacts::library::MillPlayer::Controller
        | crate::game::artifacts::library::MillPlayer::AllActive
        | crate::game::artifacts::library::MillPlayer::Opponents => {}
    }
    Ok(())
}

pub(super) fn validate_ordered_leaf(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
    depth: usize,
    has_siblings: bool,
    version: u16,
) -> Result<(), Error> {
    if let Operation::ProhibitNextUntapEventObject {
        source: crate::game::artifacts::instruction::EventObjectRef::PermanentObject,
        steps,
    } = operation {
        use crate::game::artifacts::{CardType, TriggerEvent};
        use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, TapManaScope, Timing};
        use crate::game::state::Zone;
        if version < 6 || *steps != 1 || !targets.is_empty()
            || !matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub)
            } if sub.source == SourceRoster::Battlefield
                && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none()
                && sub.intervening.is_none()
                && matches!(&sub.timing, Timing::Tap {
                    subject: SubjectRelation::Any,
                    predicate,
                    becomes_tapped: true,
                    mana_scope: TapManaScope::PositivePaidMana,
                } if predicate == &ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    controller: ControllerRelation::Opponent,
                    ..ObjectPredicate::default()
                }))
        {
            return Err(invalid_artifact("land untap prohibition needs its exact opposing mana tap"));
        }
    }
    if let Operation::Library { instruction: LibraryInstruction::RevealThroughLand { damaged_player } } = operation {
        use crate::game::artifacts::TriggerEvent;
        use crate::game::events::Timing;
        let admitted = match &ability.kind {
            AbilityKind::Triggered { event: TriggerEvent::SpellCast { .. } | TriggerEvent::SpellCastObserved { .. } } => !damaged_player,
            AbilityKind::Triggered { event: TriggerEvent::DamageDealt { combat: Some(true), .. } } => *damaged_player,
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } => match sub.timing {
                Timing::SpellCast { .. } => !damaged_player,
                Timing::SelfCombatDamage { recipient: crate::game::events::SelfCombatDamageRecipient::Player, .. }
                | Timing::SelfDamageDealt { combat: Some(true), .. } => *damaged_player,
                _ => false,
            },
            _ => false,
        };
        if version < 6 || !admitted || !targets.is_empty() || !ability.target_groups.is_empty()
            || depth != 0 || has_siblings
        {
            return Err(invalid_artifact("land prefix requires a single matching public trigger"));
        }
        return Ok(());
    }
    match operation {
        Operation::Library { instruction: LibraryInstruction::SurveilControlledArtifacts }
            if version >= 6 && targets.is_empty() && matches!(ability.kind, AbilityKind::Spell) => {}
        Operation::Library { instruction: LibraryInstruction::SurveilAttackedOpponents }
            if version >= 6 && targets.is_empty()
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub| {
                        matches!(sub.timing, crate::game::events::Timing::Attack { .. })
                    })) => {}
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
                                | crate::game::artifacts::private_selection::LibrarySelection::TopAllMatchingToHandAndRest { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::TopOptionalSlotsToHandAndRest { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::TopToHandAndTop { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::TopLand
                                | crate::game::artifacts::private_selection::LibrarySelection::TopLandTapped
                                | crate::game::artifacts::private_selection::LibrarySelection::TopOptionalGraveyard { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::OrderTop { count: 1.. }
                                | crate::game::artifacts::private_selection::LibrarySelection::SearchLand { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::SearchLibrary { .. }
                                | crate::game::artifacts::private_selection::LibrarySelection::SearchTargetedLibrary { .. },
                        }
                        | LibraryInstruction::VariableSelection { .. }
                        | LibraryInstruction::RevealUntil { .. }
                        | LibraryInstruction::Mill { .. }
                        | LibraryInstruction::MillAndFollowup { .. }
                        | LibraryInstruction::MillAmount { .. }
                        | LibraryInstruction::MillAmountAndFollowup { .. }
                        | LibraryInstruction::MillTargetGroupEachGraveyard { .. }
                        | LibraryInstruction::ShuffleTargetPlayer
                        | LibraryInstruction::PlayAttackerTopWhileExiled
                        | LibraryInstruction::PlayOpponentTopThisTurn
                        | LibraryInstruction::ExileTop { .. }
                        | LibraryInstruction::ExileAmountAndPermit { .. }
                        | LibraryInstruction::ExileTopAndPermit {
                            count: 1..,
                            graveyard_free: false,
                            ..
                        }
                    )))
                && (matches!(ability.kind, AbilityKind::Spell)
                    || (version >= 6
                        && matches!(ability.kind, AbilityKind::CleavedSpell { .. })
                        && depth == 0 && !has_siblings && targets.is_empty()
                        && ability.target_groups.is_empty()
                        && matches!(instruction, LibraryInstruction::Selection {
                            selection: crate::game::artifacts::private_selection::LibrarySelection::SearchLibrary {
                                filter, max_count: 1, max_count_expr: None,
                                destination: crate::game::artifacts::private_selection::LibrarySearchDestination::Hand,
                                reveal: false, ordered: false, exile_free_cast_this_turn: false,
                            },
                        } if filter.is_empty()))
                    || stack_activation(&ability.kind)
                    || version >= 5 && matches!(ability.kind, AbilityKind::Triggered { .. })
                    || version >= 6 && matches!(ability.kind, AbilityKind::OpeningHandReveal { .. })) =>
        {
            instruction.clone().validate()?;
            if matches!(instruction, LibraryInstruction::ShuffleTargetPlayer)
                && (!stack_activation(&ability.kind) || !matches!(targets, [TargetRequirement::Player]))
            {
                return Err(invalid_artifact("shuffle requires an activated ability and one player target"));
            }
            if matches!(instruction, LibraryInstruction::PlayAttackerTopWhileExiled) {
                use crate::game::events::{AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender, Subscription, Timing};
                if !targets.is_empty() || !ability.target_groups.is_empty() || depth != 0
                    || ability.instructions.len() != 1 || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::Subscription(Subscription {
                            timing: Timing::Attack { subject: AttackSubject::PlayerAttacked {
                                attacker: PlayerAttackedAttacker::Opponent,
                                defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
                                min_attackers: 1, per_player: false,
                            } }, ..
                        })
                    })
                {
                    return Err(invalid_artifact("attacking opponent exile requires a defended attack"));
                }
            }
            if matches!(instruction, LibraryInstruction::PlayOpponentTopThisTurn)
                && (!stack_activation(&ability.kind) || !matches!(targets, [TargetRequirement::OpponentPlayer]))
            {
                return Err(invalid_artifact("foreign impulse requires one activated opponent target"));
            }
            if matches!(instruction, LibraryInstruction::ExileAmountAndPermit { .. })
                && (!matches!(ability.kind, AbilityKind::Spell)
                    || !targets.is_empty()
                    || !ability.costs.as_ref().is_some_and(|costs| costs.x_units > 0))
            {
                return Err(invalid_artifact("impulse X requires an untargeted spell with a variable mana price"));
            }
            if matches!(instruction, LibraryInstruction::Selection {
                selection: crate::game::artifacts::private_selection::LibrarySelection::TopLand
            }) && (!targets.is_empty() || !matches!(&ability.kind, AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::Subscription(crate::game::events::Subscription {
                    timing: crate::game::events::Timing::Step {
                        step: crate::game::scheduler::Step::Upkeep,
                        player: crate::game::events::StepPlayer::Controller(
                            crate::game::artifacts::trigger::PlayerRelation::Controller
                        ), ..
                    }, ..
                })
            })) {
                return Err(invalid_artifact("normal top land entry requires controller upkeep"));
            }
            if matches!(instruction, LibraryInstruction::Selection {
                selection: crate::game::artifacts::private_selection::LibrarySelection::TopLandTapped
            }) && (!targets.is_empty() || !is_attack_occurrence_binding(version, &ability.kind)) {
                return Err(invalid_artifact("top land entry requires the attack occurrence"));
            }
            if matches!(instruction, LibraryInstruction::SearchBasicLand { .. })
                && !targets.is_empty()
                && !(version >= 6 && (depth > 0 || has_siblings))
            {
                return Err(invalid_artifact(
                    "basic-land search cannot invent another target or player",
                ));
            }
            if let LibraryInstruction::Mill { player, .. }
            | LibraryInstruction::MillAndFollowup { player, .. }
            | LibraryInstruction::MillAmount { player, .. }
            | LibraryInstruction::MillAmountAndFollowup { player, .. }
            | LibraryInstruction::ExileTop { player, .. } = instruction
            {
                validate_mill_player(ability, targets, *player, version)?;
            }
            if let LibraryInstruction::MillAmount {
                amount: crate::game::artifacts::quantity::AmountExpr::Captured(
                    crate::game::artifacts::quantity::BoundAmountRef::ContextPlayerHandCount,
                ),
                player,
            } = instruction
            {
                use crate::game::artifacts::trigger::PlayerRelation;
                use crate::game::events::{StepPlayer, Timing};
                use crate::game::scheduler::Step;
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("upkeep hand count needs a triggered subject"));
                };
                let subscriptions = event.subscriptions();
                if version < 6 || !targets.is_empty()
                    || *player != crate::game::artifacts::library::MillPlayer::EventRecipient
                    || subscriptions.len() != 1
                    || !matches!(subscriptions[0].timing, Timing::Step {
                        step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Any), ..
                    })
                {
                    return Err(invalid_artifact("upkeep hand count lost the scheduled player"));
                }
            }
            if let LibraryInstruction::MillTargetGroupEachGraveyard { group } = instruction {
                validate_mill_player(
                    ability,
                    targets,
                    crate::game::artifacts::library::MillPlayer::TargetGroup { group: *group },
                    version,
                )?;
            }
            if let LibraryInstruction::MillAndFollowup {
                followup:
                    crate::game::artifacts::library::MillFollowup::ReflexiveWhenMilled { trigger },
                ..
            }
            | LibraryInstruction::MillAmountAndFollowup {
                followup:
                    crate::game::artifacts::library::MillFollowup::ReflexiveWhenMilled { trigger },
                ..
            } = instruction
            {
                // The reflexive target is announced after milling and belongs to
                // the new trigger, never to the original entry ability.
                if version >= 6
                    && depth == 0
                    && !has_siblings
                    && targets.is_empty()
                    && ability.target_groups.is_empty()
                    && !ability.has_mode_shape()
                    && ability.costs.is_none()
                    && matches!(ability.kind, AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
                    })
                    && matches!(instruction, LibraryInstruction::MillAndFollowup {
                        player: crate::game::artifacts::library::MillPlayer::Controller,
                        count: 1.., ..
                    })
                    && let Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: true,
                        targets: inner,
                        target_groups,
                        body,
                        paid_x_binding: false,
                        ..
                    } = trigger.as_ref()
                    && target_groups.is_empty()
                    && let [TargetRequirement::OwnGraveyard {
                        predicate, maximum_mana_value: None,
                    }] = inner.as_slice()
                    && predicate == &(crate::game::artifacts::ObjectPredicate {
                        zones: vec![crate::game::state::Zone::Graveyard],
                        types_any: vec![crate::game::artifacts::CardType::Land],
                        ..Default::default()
                    })
                    && matches!(body.as_slice(), [Operation::ReanimateTargets {
                        targets: slots, tapped: true, entry_counter: None,
                    }] if slots.as_slice() == [0])
                {
                    // MillAndFollowup::validate checked the wrapper and child.
                    // The regular reference pass also checks slot 0 against inner.
                    return Ok(());
                }
                validate_ordered_leaf(ability, targets, trigger, depth + 1, false, version)?;
            }
            if let LibraryInstruction::Selection { selection } = instruction
                && selection.is_opponent_battlefield_search()
                && (!matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(targets, [TargetRequirement::OpponentPlayer]) || depth != 0)
            {
                return Err(invalid_artifact("foreign battlefield search requires one opponent spell target"));
            }
            if let LibraryInstruction::Selection {
                selection: selection @ crate::game::artifacts::private_selection::LibrarySelection::SearchLibrary { filter, .. },
            } = instruction
                && filter.mana_value_at_most_announced_x
                && stack_activation(&ability.kind)
            {
                let invalid = || invalid_artifact("activated search lacks its announced X price");
                let AbilityKind::Activated { activation } = &ability.kind else {
                    return Err(invalid());
                };
                let paid_x_and_tap = activation.cost.tap_source
                    && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1);
                let paid_loyalty_x = version >= 6
                    && depth == 0 && !has_siblings
                    && ability.target_groups.is_empty() && !ability.has_mode_shape()
                    && activation.timing == ActivationTiming::Sorcery
                    && activation.cost.loyalty_delta == Some(0)
                    && ability.costs.as_ref().is_some_and(|cost| cost.loyalty_x)
                    && selection.is_loyalty_x_artifact_search();
                if !targets.is_empty()
                    || activation.access != ActivationAccess::BattlefieldController
                    || !(paid_x_and_tap || paid_loyalty_x)
                {
                    return Err(invalid());
                }
            }
            if let LibraryInstruction::Selection {
                selection:
                    crate::game::artifacts::private_selection::LibrarySelection::SearchTargetedLibrary {
                        library_player_slot,
                        name_target_slot,
                        ..
                    },
            } = instruction
            {
                if let Some(slot) = library_player_slot {
                    if *slot != 0
                        || !matches!(
                            targets.get(usize::from(*slot)),
                            Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                        )
                    {
                        return Err(invalid_artifact(
                            "targeted library search requires a declared player target at slot 0",
                        ));
                    }
                }
                if let Some(slot) = name_target_slot {
                    if *slot != 0
                        || !targets
                            .get(usize::from(*slot))
                            .is_some_and(|req| is_permanent_target_requirement(req, version))
                    {
                        return Err(invalid_artifact(
                            "target-name library search requires a declared permanent target at slot 0",
                        ));
                    }
                }
            }
            if let LibraryInstruction::Selection {
                selection:
                    crate::game::artifacts::private_selection::LibrarySelection::SearchLibrary {
                        filter,
                        ..
                    }
                    | crate::game::artifacts::private_selection::LibrarySelection::SearchTargetedLibrary {
                        filter,
                        ..
                    },
            } = instruction
                && filter_uses_discarded_source_mana_value(filter)
                && (version < 6
                    || !matches!(
                        &ability.kind,
                        AbilityKind::Activated { activation }
                            if activation.access == ActivationAccess::HandOwner
                                && activation.cost.discard_source
                                && activation.result == ActivationResult::Stack
                    ))
            {
                return Err(invalid_artifact(
                    "discarded-source mana value library filter requires a v6+ HandOwner discard_source stack activation",
                ));
            }
        }
        Operation::Sequence { body } if !body.is_empty() => {}
        Operation::WinGame {
            recipient: RecipientRef::Controller,
        } if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::Conditional {
            condition: crate::game::artifacts::instruction_path::EffectCondition::PublicCondition(_),
            then_body,
            else_body,
        } if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) && !then_body.is_empty() => {
            for child in then_body.iter().chain(else_body.iter()) {
                validate_ordered_leaf(
                    ability,
                    targets,
                    child,
                    depth + 1,
                    then_body.len() > 1 || else_body.len() > 1,
                    version,
                )?;
            }
        }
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
        Operation::SelectFromHand {
            instruction: crate::game::artifacts::HandSelection::RecruitDiscard { token }
        } if version >= 6 && depth == 1 && !token.is_empty()
            && targets.is_empty() && matches!(ability.kind, AbilityKind::Triggered { .. }) => {}
        Operation::Draw { amount } if depth > 0 && *amount > 0 => {}
        Operation::DrawFor { amount, .. } if version >= 6 && depth > 0 && *amount > 0 => {}
        Operation::DiscardDrawUpTo { .. } if version >= 6 && depth > 0 => {}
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
        Operation::TapTargetWhileSourceRemainsTapped { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::UntapTarget { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::ModifyTargetSubtypes { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::ModifyTargetCharacteristics { target, .. }
            if version >= 6
                && depth > 0
                && usize::from(*target) < targets.len()
                && is_resolving_kind(&ability.kind) => {}
        Operation::GainControl { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::ExchangePermanentControl { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::GiveControl { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::DestructionBatch { batch }
            if version >= 6 && depth > 0 && batch.has_closed_recipients() => {}
        Operation::Detain { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::Suspect { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::AddCountersToTargets { .. }
        | Operation::CounterContextStack { .. }
        | Operation::SuspectSourceAttachment
        | Operation::SuspectSource
        | Operation::ClearSuspected { .. }
        | Operation::Endure { .. }
        | Operation::ReanimateControllerGraveyardTop { .. }
        | Operation::ReanimateContextCardLki { .. }
        | Operation::ReturnContextCardLkiToOwnerHand { .. }
        | Operation::ReanimateAttachmentDeparture { .. }
        | Operation::ModifyTargets { .. }
        | Operation::CopyStackItem { .. }
        | Operation::ScheduleDelayedTrigger { .. }
        | Operation::ExileSourceAttachment { .. }
        | Operation::DestroySourceAttachment { .. }
        | Operation::TapSourceAttachment { .. }
        | Operation::AddCountersToAttached { .. }
        | Operation::TapEventObject { .. }
        | Operation::ProhibitNextUntapEventObject { .. }
        | Operation::DestroyEventObject { .. }
        | Operation::PhaseOutSource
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
        | Operation::GrantDeclarationRestriction { .. }
        | Operation::GrantSetDeclarationRestriction { .. }
        | Operation::DestroyAllWithFollowup { .. }
        | Operation::MovePublicZoneSetWithFollowup { .. }
        | Operation::TapWhileSourceControlled { .. }
        | Operation::AttachTargetEquipment { .. }
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachSourceToEntry
        | Operation::AttachEntryToTarget { .. }
        | Operation::CopyUntilEndOfTurn { .. }
        | Operation::GrantNextSpellCostReduction { .. }
        | Operation::SwitchPowerToughness { .. }
        | Operation::MultiplyStats { .. }
        | Operation::ChooseGraveyardCardToZone { .. }
        | Operation::ExchangeLifeTotals { .. }
        | Operation::RequireBlockingThisCombat { .. }
        | Operation::RemoveFromCombat { .. }
        | Operation::NinjutsuEntry
        | Operation::ChooseDamageSource { .. }
        | Operation::Discover { .. }
        | Operation::ReturnOwnCommanderToHand
        | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
        | Operation::RevealColoredHandThenEffect { .. }
        | Operation::ChooseUntapLands { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::ApplyDelayedReferredObject { .. }
            if version >= 6
                && depth > 0
                && matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::DelayedBoundary,
                    }
                ) => {}
        Operation::ReflexiveTrigger {
            targets: rt_targets,
            target_groups: rt_target_groups,
            body,
            ..
        } if version >= 6
            && depth > 0
            && is_resolving_kind(&ability.kind)
            && !body.is_empty() =>
        {
            let eff_targets: &[TargetRequirement] = if !rt_targets.is_empty() {
                rt_targets.as_slice()
            } else if !rt_target_groups.is_empty() {
                &[]
            } else {
                targets
            };
            for child in body {
                validate_ordered_leaf(
                    ability,
                    eff_targets,
                    child,
                    depth + 1,
                    body.len() > 1,
                    version,
                )?;
            }
        }
        Operation::ReanimateWithFollowup { target, .. }
            if version >= 6
                && depth > 0
                && is_resolving_kind(&ability.kind)
                && targets.len() == 1
                && *target == 0 => {}
        Operation::ChooseAttackingTokenDestinations {
            source,
            destination_scope,
            declared_defender_token,
            other_attacker_token_result,
            ..
        } if version >= 6
            && depth > 0
            && is_resolving_kind(&ability.kind)
            && !declared_defender_token
            && !other_attacker_token_result
            && matches!(
                destination_scope,
                crate::game::artifacts::instruction::AttackDestinationScope::ChooseAnyDefender
                    | crate::game::artifacts::instruction::AttackDestinationScope::EachOpponentPlayer
                    | crate::game::artifacts::instruction::AttackDestinationScope::EachOpponentOrTheirPlaneswalker
            )
            && match source {
                crate::game::artifacts::instruction::AttackingTokenSource::Fixed { .. } => true,
                crate::game::artifacts::instruction::AttackingTokenSource::CopyOf {
                    target,
                    ..
                } => targets.get(usize::from(*target)).is_some_and(|requirement| {
                    is_permanent_target_requirement(requirement, version)
                }),
            } => {}
        Operation::OfferModularCounterTransfer { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::OfferGraftCounterMovement
            if version >= 6
                && depth > 0
                && matches!(ability.kind, AbilityKind::Triggered { .. }) => {}
        Operation::ProhibitNextUntap { steps, .. }
            if version >= 6
                && depth > 0
                && matches!(*steps, 1 | 2)
                && is_resolving_kind(&ability.kind) => {}
        Operation::ScheduleExtraCombat { plan }
            if version >= 6
                && depth > 0
                && plan.validate().is_ok()
                && is_resolving_kind(&ability.kind) => {}
        Operation::RemoveChosenCounters { target: 0, up_to_three: false }
            if version >= 6 && depth > 0 && targets.len() == 1
                && is_resolving_kind(&ability.kind) => {}
        Operation::AddCounters { count, .. } if depth > 0 && *count > 0 => {}
        Operation::AddSourceCounters { count, .. } if depth > 0 && *count > 0 => {}
        Operation::AddEventObjectCounters { count, .. } if version >= 6 && depth > 0 && *count > 0 => {}
        Operation::ModifyBoundEntryObject { modifier }
            if version >= 6
                && depth > 0
                && matches!(ability.kind, AbilityKind::Triggered { .. })
                && modifier.is_valid() => {}
        Operation::PlaceCountersOnTargetPlayerSet { target, .. }
            if version >= 6 && depth > 0 && usize::from(*target) < targets.len() => {}
        Operation::PlaceCountersOnSet { .. } if version >= 6 && depth > 0 => {}
        Operation::DoubleCountersOnSet { .. } if version >= 6 && depth > 0 => {}
        Operation::DoubleCountersOnTargets {
            targets: double_targets,
            announced_target_count: false,
            ..
        } if version >= 6
            && depth > 0
            && !double_targets.is_empty()
            && double_targets
                .iter()
                .all(|slot| usize::from(*slot) < targets.len()) => {}
        Operation::ChooseCardsApnap { selection }
            if version >= 6 && depth > 0 && targets.is_empty()
                && matches!(ability.kind, AbilityKind::Triggered { .. })
                && matches!(selection.action, crate::game::artifacts::ApnapAction::DiscardOrLoseLife { loss: 3 | 6 }) =>
        {
            selection.validate()?;
        }
        Operation::GainControlSet { .. } if version >= 6 && depth > 0 => {}
        Operation::AddCountersAmount { .. }
        | Operation::AddSourceCountersAmount { .. }
        | Operation::PlaceCountersOnSetAmount { .. }
        | Operation::PlacePlayerCountersAmount { .. }
            if version >= 6 && depth > 0 => {}
        Operation::UnpreventableDamage { target: 0, amount: 1.. }
            if version >= 6 && depth > 0 && matches!(ability.kind, AbilityKind::Spell)
                && matches!(targets, [TargetRequirement::AnyTarget]) => {}
        Operation::Damage { target, amount }
            if version >= 6
                && depth > 0
                && *amount > 0
                && usize::from(*target) < targets.len()
                && is_resolving_kind(&ability.kind) => {}
        Operation::DamageTo { recipient, amount }
            if version >= 6
                && depth > 0
                && *amount > 0
                && match recipient {
                    RecipientRef::Controller => true,
                    RecipientRef::TargetController { slot } => usize::from(*slot) < targets.len(),
                    RecipientRef::ContextPlayer => targets.is_empty()
                        && matches!(&ability.kind, AbilityKind::Triggered {
                            event: crate::game::artifacts::TriggerEvent::Subscription(sub)
                        } if matches!(sub.timing, crate::game::events::Timing::Draw {
                            player: crate::game::artifacts::trigger::PlayerRelation::Opponent,
                            ordinal: None,
                        }) && sub.source == crate::game::events::SourceRoster::Battlefield
                            && matches!(sub.intervening, Some(crate::game::events::InterveningCondition::BattlefieldCountAtLeast { minimum: 1, .. }))),
                    _ => false,
                }
                && is_resolving_kind(&ability.kind) => {}
        Operation::ReturnSourceToHand
            if version >= 6
                && depth > 0
                && targets.is_empty()
                && is_resolving_kind(&ability.kind) => {}
        Operation::ReturnToHand { target }
            if version >= 6
                && depth > 0
                && usize::from(*target) < targets.len()
                && is_resolving_kind(&ability.kind) => {}
        Operation::ReturnToHandTargets { targets: slots }
            if version >= 6
                && depth > 0
                && !slots.is_empty()
                && is_resolving_kind(&ability.kind) => {}
        Operation::Exile { target }
            if version >= 6
                && depth > 0
                && usize::from(*target) < targets.len()
                && is_resolving_kind(&ability.kind) => {}
        Operation::ExileTargets { targets: slots }
            if version >= 6
                && depth > 0
                && !slots.is_empty()
                && slots.iter().all(|slot| usize::from(*slot) < targets.len())
                && is_resolving_kind(&ability.kind) => {}
        Operation::Regenerate { target }
            if version >= 6
                && depth > 0
                && is_resolving_kind(&ability.kind)
                && targets.get(usize::from(*target)).is_some_and(|requirement| {
                    is_permanent_target_requirement(requirement, version)
                }) => {}
        Operation::RegenerateSource
            if version >= 6
                && depth > 0
                && targets.is_empty()
                && (matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && !activation.cost.reserves_source())
                    || matches!(ability.kind, AbilityKind::Triggered { .. })) => {}
        Operation::ChooseBasicLandType { targets: land_targets, .. }
            if version >= 6
                && depth > 0
                && is_resolving_kind(&ability.kind)
                && match land_targets {
                    crate::game::artifacts::instruction::BasicLandTypeTargetSet::Target0 => {
                        targets.first().is_some_and(|requirement| {
                            matches!(
                                requirement,
                                TargetRequirement::Object { predicate }
                                    if predicate.zones == [crate::game::state::Zone::Battlefield]
                                        && (predicate.types_all.contains(&crate::game::artifacts::CardType::Land)
                                            || predicate.types_any == [crate::game::artifacts::CardType::Land])
                            )
                        })
                    }
                    crate::game::artifacts::instruction::BasicLandTypeTargetSet::ControlledLands => {
                        targets.is_empty()
                    }
                } => {}
        Operation::ChooseCreatureType { effect, .. }
            if version >= 6
                && depth > 0
                && is_resolving_kind(&ability.kind)
                && match effect {
                    CreatureTypeChoiceEffect::SetSubtypes {
                        targets: CreatureTypeTargetSet::Target0,
                    } => targets.first().is_some_and(|requirement| {
                        matches!(requirement, TargetRequirement::Creature)
                            || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate))
                    }),
                    CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                        target_player: Some(player),
                    } => player.announced_slot().is_some_and(|slot| {
                        targets.get(slot).is_some_and(|requirement| {
                            matches!(
                                requirement,
                                TargetRequirement::Player | TargetRequirement::OpponentPlayer
                            )
                        })
                    }),
                    CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                        target_player: None,
                    }
                    | CreatureTypeChoiceEffect::Result {
                        target_player: Some(_),
                        ..
                    }
                    | CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::ControlledCreatureTreasure,
                        ..
                    } => false,
                    CreatureTypeChoiceEffect::SetSubtypes { .. }
                    | CreatureTypeChoiceEffect::ModifyMatching { .. }
                    | CreatureTypeChoiceEffect::Destroy { .. }
                    | CreatureTypeChoiceEffect::Result { .. }
                    | CreatureTypeChoiceEffect::ApnapGraveyardReturn => true,
                } => {}
        _ => {
            return Err(invalid_artifact(
                "ordered child, condition, quantity, or library scope is outside the admitted shape",
            ));
        }
    }
    Ok(())
}

pub(super) fn life_batch_recipients_admitted(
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
                | RecipientRef::ContextPlayer
                | RecipientRef::OccurrenceController
        )
        && match &batch.gain {
            crate::game::artifacts::recipient::CompanionGain::None => true,
            crate::game::artifacts::recipient::CompanionGain::Simultaneous { recipient, .. }
            | crate::game::artifacts::recipient::CompanionGain::CommittedLoss { recipient } => {
                *recipient == RecipientRef::Controller
            }
        }
}
