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
        crate::game::artifacts::library::MillPlayer::EntrantController => {
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate, TriggerEvent};
            use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
            let predicate = ObjectPredicate {
                zones: vec![crate::game::state::Zone::Battlefield], types_all: vec![CardType::Land],
                controller: ControllerRelation::Opponent, ..Default::default()
            };
            let exact = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                    timing: Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                        token: None, mana_value_at_most: None, equipped: None, predicate: actual },
                }),
            } if *actual == predicate);
            if !exact || version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
                || !matches!(ability.instructions.as_slice(), [
                    Operation::Library { instruction: LibraryInstruction::ExileTop {
                        count: 2, player: crate::game::artifacts::library::MillPlayer::EntrantController, face_down: false,
                    } },
                    Operation::Draw { amount: 2 },
                ])
            {
                return Err(invalid_artifact("entrant-controller library movement requires exact land occurrence and draw"));
            }
        }
        crate::game::artifacts::library::MillPlayer::TapSubjectController => {
            use crate::game::artifacts::{ObjectPredicate, TriggerEvent};
            use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, TapManaScope, Timing};
            use crate::game::state::Zone;
            let expected = |attached| ObjectPredicate {
                zones: vec![Zone::Battlefield],
                is_source_attached_object: attached,
                ..Default::default()
            };
            let valid = matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::Tap {
                        subject: SubjectRelation::Any, predicate, becomes_tapped, mana_scope: TapManaScope::AnyTap,
                    } if *predicate == expected(becomes_tapped.then_some(true))));
            if version < 6 || !valid || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
            {
                return Err(invalid_artifact("tap-subject mill needs its exact tap occurrence"));
            }
        }
        crate::game::artifacts::library::MillPlayer::DefendingPlayer => {
            if version < 6 || !super::predicates::is_defending_player_occurrence_binding(version, &ability.kind) {
                return Err(invalid_artifact("defending-player mill needs a declared attack or blocker occurrence"));
            }
        }
        crate::game::artifacts::library::MillPlayer::AttackingCreatureController => {
            if version < 6 || !is_attack_occurrence_binding(version, &ability.kind) {
                return Err(invalid_artifact(format!(
                    "ability {} lacks an attack occurrence binding for mill",
                    ability.id
                )));
            }
        }
        crate::game::artifacts::library::MillPlayer::TargetGroup { group } => {
            if version < 6
                || (group != 0 && !(group == 1
                    && crate::game::artifacts::target_plan::admits_optional_destroy_player_mill(
                        ability, targets, &ability.target_groups)))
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

pub(super) fn is_announced_x_creature_control_copy(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> bool {
    if !matches!(operation, Operation::Sequence { .. })
        || !matches!(ability.kind, AbilityKind::Spell)
        || ability.has_mode_shape() || !ability.target_groups.is_empty()
        || ability.costs.as_ref() != Some(&crate::game::artifacts::CostSpec {
            x_units: 1, ..Default::default()
        })
        || ability.instructions.as_slice() != std::slice::from_ref(operation)
    {
        return false;
    }
    let (target, body) = Operation::announced_x_creature_control_copy();
    targets == [target] && *operation == body
}

pub(in crate::game::effects) fn is_named_hand_cast_win(ability: &AbilityDefinition, operation: &Operation) -> bool {
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::state::{LibraryPosition, Zone};
    matches!(ability.kind, AbilityKind::Spell) && ability.costs.is_none()
        && !ability.has_mode_shape() && ability.targets.is_empty() && ability.target_groups.is_empty()
        && ability.instructions.as_slice() == std::slice::from_ref(operation)
        && matches!(operation, Operation::Conditional {
            condition: EffectCondition::NamedHandCastAfterAnother { .. }, then_body, else_body,
        } if then_body.as_slice() == [Operation::WinGame { recipient: RecipientRef::Controller }]
            && else_body.as_slice() == [
                Operation::MoveSourceToOwnerZone {
                    destination: Zone::Library, position: Some(LibraryPosition::FromTop(7)),
                },
                Operation::GainLife { amount: 7 },
            ])
}

pub(super) fn is_grouped_player_mill(operation: &Operation) -> bool {
    use crate::game::artifacts::library::MillPlayer;
    matches!(operation, Operation::Library {
        instruction: LibraryInstruction::Mill { player: MillPlayer::TargetGroup { .. }, .. },
    })
}

pub(super) fn has_upkeep_monarch_target_group_mill(
    ability: &AbilityDefinition,
    then_body: &[Operation],
    else_body: &[Operation],
) -> bool {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::library::MillPlayer;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;
    let mill = |count| Operation::Library {
        instruction: LibraryInstruction::Mill { count, player: MillPlayer::TargetGroup { group: 0 } },
    };
    matches!(&ability.kind, AbilityKind::Triggered { event }
        if matches!(event.subscriptions(), [Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, intervening: None, limit: None, ..
        }]))
        && ability.costs.is_none() && !ability.has_mode_shape()
        && ability.target_groups == [TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Player, TargetCount::AnyNumber { minimum: 0 },
        )]
        && then_body == [mill(10)] && else_body == [mill(2)]
}

pub(super) fn has_damage_then_other_cast_draw(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> bool {
    use crate::game::artifacts::instruction_path::EffectCondition;
    matches!(ability.kind, AbilityKind::Spell)
        && !ability.has_mode_shape()
        && ability.target_groups.is_empty()
        && targets == [TargetRequirement::AnyTarget]
        && matches!(operation, Operation::Conditional {
            condition: EffectCondition::OtherSpellCastThisTurn, then_body, else_body,
        } if else_body.is_empty() && then_body.as_slice() == [Operation::Draw { amount: 1 }])
        && matches!(ability.instructions.as_slice(), [
            Operation::Damage { target: 0, amount: 2 }, branch,
        ] if branch == operation)
}

pub(super) fn has_damage_then_announced_scry(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> bool {
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::instruction_path::EffectCondition;
    matches!(operation, Operation::Conditional {
        condition: EffectCondition::AnnouncedXAtLeast { minimum: 4 }, then_body, else_body,
    } if else_body.is_empty() && matches!(then_body.as_slice(), [Operation::Library {
        instruction: LibraryInstruction::Scry { count: 2 },
    }]))
        && matches!(ability.kind, AbilityKind::Spell)
        && !ability.has_mode_shape() && ability.target_groups.is_empty()
        && targets == [TargetRequirement::Creature]
        && ability.costs.as_ref() == Some(&crate::game::artifacts::CostSpec {
            x_units: 1, ..Default::default()
        })
        && matches!(ability.instructions.as_slice(), [
            Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
            branch,
        ] if branch == operation)
}

fn selected_kicker_result_branch(ability: &AbilityDefinition, targets: &[TargetRequirement], operation: &Operation) -> bool {
    use crate::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone, CardType, ObjectPredicate};
    use crate::game::artifacts::cost::ObjectCost;
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::selected_cost::SelectedOperation;
    use crate::game::layers::Modifier;
    use crate::game::state::Zone;

    let Some(ObjectCost::Selected { term }) = ability.costs.as_ref().and_then(|cost| cost.kicker_object.as_deref())
        else { return false };
    let Some(payment) = &term.predicate else { return false };
    if !matches!(ability.kind, AbilityKind::Spell) || ability.has_mode_shape()
        || !ability.target_groups.is_empty() || term.operation != SelectedOperation::Sacrifice
    {
        return false;
    }
    let [Operation::Conditional { condition: EffectCondition::PaidKicker, then_body, else_body }] = ability.instructions.as_slice()
        else { return false };
    let ([kicked], [base]) = (then_body.as_slice(), else_body.as_slice()) else { return false };
    if operation != kicked && operation != base { return false; }
    let stats = |amount| Operation::ModifyTarget { target: 0, condition: None,
        modifier: Modifier { power: amount, toughness: amount, ..Modifier::default() } };
    if targets == [TargetRequirement::Creature]
        || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate))
    {
        return term.count == 1
            && (payment.types_all == [CardType::Creature] || payment.types_any == [CardType::Artifact, CardType::Creature])
            && base == &stats(-2) && (kicked == &stats(-5) || kicked == &stats(-6));
    }
    let discard = |count| Operation::ChooseCardsApnap { selection: ApnapSelection {
        players: RecipientRef::AnnouncedTarget { slot: 0 }, zone: ApnapZone::Hand,
        predicate: ObjectPredicate { zones: vec![Zone::Hand], ..ObjectPredicate::default() },
        count, count_expr: None, alternative_discard: None, minimum: None, hidden: true, action: ApnapAction::Discard,
    } };
    term.count == 2 && payment.types_all == [CardType::Land]
        && targets == [TargetRequirement::Player] && kicked == &discard(3) && base == &discard(2)
}

fn discards_one_from_own_hand(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::cost::ObjectCost;
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation};

    let valid = |term: &SelectedCost| {
        term.operation == SelectedOperation::Discard
            && term.access == PayerAccess::OwnHand
            && term.count == 1
            && term.predicate.is_none()
    };
    ability.costs.as_ref().is_some_and(|cost| {
        matches!(cost.objects.as_slice(), [ObjectCost::Discard])
            || matches!(cost.objects.as_slice(), [ObjectCost::Selected { term }] if valid(term))
    })
}

pub(super) fn scheduled_sacrifice_alternative(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate, RecipientRef};
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Timing};
    use crate::game::scheduler::Step;
    use crate::game::state::Zone;

    let [Operation::OfferOptionalPayment {
        payer, cost: OptionalPaymentCost::Sacrifice { predicate, amount },
        mandatory:false, then_body, else_body,
    }] = ability.instructions.as_slice() else { return false; };
    let AbilityKind::Triggered { event } = &ability.kind else { return false; };
    let [subscription] = event.subscriptions() else { return false; };
    if subscription.source != SourceRoster::Battlefield || subscription.cardinality != Cardinality::EachMember
        || subscription.limit.is_some() || subscription.intervening.is_some()
        || ability.has_mode_shape() || !ability.target_groups.is_empty() || !then_body.is_empty()
    {
        return false;
    }
    let upkeep = matches!(&subscription.timing, Timing::Step {
        step:Step::Upkeep, player:StepPlayer::Controller(PlayerRelation::Opponent), only_first_postcombat_main:false,
    });
    let end = matches!(&subscription.timing, Timing::Step {
        step:Step::End, player:StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main:false,
    });
    (upkeep && ability.targets.is_empty() && *payer == RecipientRef::ContextPlayer && *amount == 1
        && *predicate == (ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
            controller:ControllerRelation::Any, ..Default::default() })
        && else_body.as_slice() == [Operation::DamageTo { amount:2, recipient:RecipientRef::ContextPlayer }])
        || (end && ability.targets == [TargetRequirement::OpponentPlayer] && *payer == RecipientRef::AnnouncedTarget { slot:0 }
            && *amount == 2 && *predicate == (ObjectPredicate { zones:vec![Zone::Battlefield],
                types_none:vec![CardType::Land], token:Some(false), ..Default::default() })
            && else_body.as_slice() == [Operation::Draw { amount:2 }])
}

pub(super) fn scheduled_upkeep_life_return(ability: &AbilityDefinition, child: &Operation) -> bool {
    use crate::game::artifacts::{ApnapAction, ApnapZone, ObjectPredicate, RecipientRef};
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    use crate::game::state::Zone;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Timing};
    use crate::game::scheduler::Step;

    ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && matches!(&ability.kind, AbilityKind::Triggered { event } if matches!(event.subscriptions(),
            [sub] if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none() && matches!(sub.timing, Timing::Step {
                    step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false,
                })))
        && matches!(ability.instructions.as_slice(), [Operation::OfferOptionalPayment {
            payer: RecipientRef::ContextPlayer, cost: OptionalPaymentCost::PayLife { amount: 2 },
            mandatory: false, then_body, else_body,
        }] if then_body.is_empty() && else_body.as_slice() == std::slice::from_ref(child))
        && matches!(child, Operation::ChooseCardsApnap { selection }
            if selection.action == ApnapAction::ReturnToHand
                && selection.players == RecipientRef::ContextPlayer && selection.zone == ApnapZone::Battlefield
                && selection.count == 1 && selection.count_expr.is_none() && !selection.hidden
                && selection.minimum.is_none() && selection.alternative_discard.is_none()
                && selection.predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))
}

pub(super) fn exact_target_energy_reanimation(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::{CardType, ObjectPredicate};
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    use crate::game::state::{PlayerCounterName, Zone};

    matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape()
        && ability.costs.is_none() && ability.targets.is_empty()
        && ability.target_groups.as_slice() == [TargetGroup::new(TargetGroupId(0), TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Artifact, CardType::Creature], ..Default::default() },
            maximum_mana_value: None,
        }, TargetCount::up_to(1))]
        && matches!(ability.instructions.as_slice(), [
            Operation::PlacePlayerCounters { recipient: RecipientRef::Controller, counter, amount: 2 },
            Operation::OfferOptionalPayment { payer: RecipientRef::Controller, mandatory: false,
                cost: OptionalPaymentCost::PayEnergyForTargetManaValue, then_body, else_body },
        ] if *counter == PlayerCounterName::energy() && else_body.is_empty()
            && matches!(then_body.as_slice(), [Operation::Reanimate { target: 0, entry_counter: None }]))
}

pub(super) fn life_gain_draw_payment(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::instruction::OptionalPaymentCost;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation, TriggerEvent};
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
    ability.targets.is_empty() && ability.target_groups.is_empty()
        && ability.costs.is_none() && !ability.has_mode_shape()
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            })
        })
        && matches!(ability.instructions.as_slice(), [Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayLifeFromGain,
            mandatory: false, then_body, else_body,
        }] if then_body.as_slice() == [Operation::DrawAmount {
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        }] && else_body.is_empty())
}

pub(super) fn validate_ordered_leaf(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
    depth: usize,
    has_siblings: bool,
    version: u16,
) -> Result<(), Error> {
    if version >= 6 && depth == 1
        && matches!(operation, Operation::DestroyForControllerTokens { .. } | Operation::ModifySelectionDynamic { .. })
        && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
            if optional.has_optional_occurrence_result() && optional.body.as_slice() == std::slice::from_ref(operation))
    {
        return Ok(());
    }
    if let Operation::DamageBatch { batch } = operation
        && version >= 6 && depth == 1 && targets.is_empty() && ability.target_groups.is_empty()
        && matches!(&ability.kind, AbilityKind::Triggered { event } if matches!(event.subscriptions(), [sub]
            if matches!(sub.timing, crate::game::events::Timing::Library {
                action: crate::game::events::LibraryTiming::FirstSurveilPlayer, ..
            })))
        && matches!(ability.instructions.as_slice(), [Operation::Sequence { body }]
            if matches!(body.as_slice(), [first, Operation::GainLife { amount: 1 }] if first == operation))
        && batch.amount == crate::game::artifacts::quantity::AmountExpr::Fixed(1)
        && batch.recipients == [RecipientRef::Opponents]
    {
        return Ok(());
    }
    if let Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } } = operation {
        use crate::game::artifacts::{RevealedSearchPartition, TriggerEvent};
        use crate::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
        let source = match partition {
            RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand => targets.is_empty()
                && matches!(&ability.kind, AbilityKind::Triggered { event } if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                        && matches!(sub.timing, Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. }))),
            _ => targets == [TargetRequirement::OpponentPlayer] && matches!(ability.kind, AbilityKind::Spell),
        };
        if version < 6 || !source || !ability.target_groups.is_empty()
            || ability.has_mode_shape() || depth != 0 || has_siblings
        {
            return Err(invalid_artifact("public search partition requires one opponent and its own resolving spell"));
        }
        return Ok(());
    }
    if version >= 6 && exact_target_energy_reanimation(ability)
        && (matches!(operation, Operation::OfferOptionalPayment { .. }) && depth == 0
            || matches!(operation, Operation::Reanimate { target: 0, entry_counter: None }) && depth == 1)
    {
        return Ok(());
    }
    if let Operation::OfferOptionalPayment {
        payer, cost: crate::game::artifacts::instruction::OptionalPaymentCost::PayEnergyForTargetManaValue,
        then_body, else_body, mandatory,
    } = operation {
        use crate::game::artifacts::{CardType, ObjectPredicate};
        use crate::game::layers::Duration;
        use crate::game::state::{PlayerCounterName, Zone};
        let subject = matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.types_any.len() == 2 && predicate.types_any.contains(&CardType::Artifact)
                && predicate.types_any.contains(&CardType::Creature) && *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: predicate.types_any.clone(), ..Default::default()
                }));
        if version < 6 || depth != 0 || !subject || !ability.target_groups.is_empty()
            || !matches!(ability.kind, AbilityKind::Spell) || ability.has_mode_shape() || ability.costs.is_some()
            || *payer != RecipientRef::Controller || *mandatory || !else_body.is_empty()
            || !matches!(then_body.as_slice(), [Operation::GainControl {
                target: 0, duration: Duration::ZoneObject, source_bound: false,
            }])
            || !matches!(ability.instructions.as_slice(), [Operation::PlacePlayerCounters {
                    recipient: RecipientRef::Controller, counter, amount: 4,
                }, offer] if *counter == PlayerCounterName::energy() && offer == operation)
        {
            return Err(invalid_artifact("target mana-value energy requires its exact gain and control sequence"));
        }
        return Ok(());
    }
    if let Operation::Library { instruction: LibraryInstruction::Clash { .. } } = operation {
        use crate::game::artifacts::TriggerEvent;
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
        let source = match &ability.kind {
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield } => true,
            AbilityKind::Triggered { event } => matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(sub.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. })),
            _ => false,
        };
        if version < 6 || !source || !targets.is_empty() || !ability.target_groups.is_empty()
            || ability.has_mode_shape() || ability.costs.is_some() || depth != 0 || has_siblings
        {
            return Err(invalid_artifact("clash requires the exact untargeted entry trigger"));
        }
        return Ok(());
    }
    if let Operation::Library { instruction: instruction @ LibraryInstruction::Parley { reward } } = operation {
        use crate::game::artifacts::{TriggerEvent, library::ParleyReward};
        use crate::game::events::{AttackSubject, Timing};
        let source = match (&ability.kind, reward) {
            (AbilityKind::Spell, ParleyReward::NonlandTokens { .. }) => true,
            (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
                ParleyReward::NonlandSourceCounters) => true,
            (AbilityKind::Triggered { event }, ParleyReward::LandTokensAndNonlandPump { .. }) =>
                matches!(event.subscriptions(), [sub]
                    if matches!(sub.timing, Timing::Step {
                        step: crate::game::scheduler::Step::BeginningCombat,
                        player: crate::game::events::StepPlayer::Controller(
                            crate::game::artifacts::trigger::PlayerRelation::Controller
                        ), ..
                    })),
            (AbilityKind::Triggered { event }, ParleyReward::NonlandTokens { .. }
                | ParleyReward::NonlandAttackingPump) =>
                matches!(event, TriggerEvent::SelfAttacked)
                    || matches!(event.subscriptions(), [sub]
                        if matches!(sub.timing, Timing::Attack { subject: AttackSubject::Source, .. })),
            _ => false,
        };
        if version < 6 || !source || !targets.is_empty() || !ability.target_groups.is_empty()
            || ability.has_mode_shape() || depth != 0 || has_siblings
        {
            return Err(invalid_artifact("public top reveal requires its exact untargeted reward and draw"));
        }
        return instruction.clone().validate();
    }
    if let Operation::Library {
        instruction: instruction @ LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. },
    } = operation {
        if version != 6 || !targets.is_empty() || !ability.target_groups.is_empty()
            || ability.has_mode_shape() || depth != 0 || has_siblings
            || !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                    && activation.cost.loyalty_delta.is_some_and(|delta| delta < 0)
                    && stack_activation(&ability.kind))
        {
            return Err(invalid_artifact("revealed legendary reward needs its exact loyalty activation"));
        }
        return instruction.clone().validate();
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::RevealCreatureOtherwiseMayBottom }) {
        use crate::game::events::{Cardinality, SourceRoster, Timing};
        if version != 6 || !targets.is_empty() || !ability.target_groups.is_empty()
            || ability.has_mode_shape() || depth != 0 || has_siblings
            || !matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event.subscriptions(), [sub]
                    if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                        && sub.intervening.is_none() && sub.limit.is_none()
                        && sub.timing == Timing::opponent_casts_a_spell()))
        {
            return Err(invalid_artifact("public creature reveal requires its opponent cast trigger"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::RevealLandTappedOtherwiseDraw }) {
        if version < 6 || !stack_activation(&ability.kind) || !targets.is_empty()
            || !ability.target_groups.is_empty() || ability.has_mode_shape() || depth != 0
            || !matches!(ability.instructions.as_slice(), [
                Operation::Library { instruction: LibraryInstruction::Scry { count: 1 } }, revealed,
            ] if revealed == operation)
        {
            return Err(invalid_artifact("tapped land or draw needs the preceding controller scry"));
        }
        return Ok(());
    }
    if let Operation::DamageAmount { target: 0, amount } = operation
        && depth == 1 && targets == [TargetRequirement::AnyTarget]
        && matches!(ability.kind, AbilityKind::Spell)
        && version >= 6 && !ability.has_mode_shape() && ability.target_groups.is_empty()
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
    {
        use crate::game::artifacts::instruction_path::EffectCondition;
        use crate::game::artifacts::quantity::{
            AmountArithmetic, AmountExpr, BoundAmountRef, EffectiveStat, NumericComparison, PublicCondition,
        };
        let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        let increased = AmountExpr::Adjusted {
            expr: Box::new(x.clone()), arithmetic: AmountArithmetic { offset: 2, ..Default::default() },
        };
        if (amount == &x || amount == &increased) && matches!(ability.instructions.as_slice(),
            [Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::ControllerCreatureNumericExists {
                    characteristic: EffectiveStat::Power, comparison: NumericComparison::AtLeast,
                    value: 4, exclude_source: false,
                }), then_body, else_body,
            }] if then_body.as_slice() == [Operation::DamageAmount { target: 0, amount: increased }]
                && else_body.as_slice() == [Operation::DamageAmount { target: 0, amount: x }])
        {
            return Ok(());
        }
    }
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
    if let Operation::Library { instruction: instruction @ LibraryInstruction::SurveilAmount { .. } } = operation {
        use crate::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
        use crate::game::events::{StepPlayer, Timing};
        if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
            || depth != 0 || has_siblings || ability.has_mode_shape()
            || !matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if matches!(sub.timing, Timing::Step {
                    step: crate::game::scheduler::Step::End,
                    player: StepPlayer::Controller(PlayerRelation::Controller), ..
                }))
        {
            return Err(invalid_artifact("surveil amount requires the controller's exact end step"));
        }
        return instruction.clone().validate();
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
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::Selection {
        selection: crate::game::artifacts::LibrarySelection::OrderTopByPaidX,
    }}) {
        if version < 6 || depth != 0 || has_siblings || !targets.is_empty()
            || !ability.target_groups.is_empty() || !stack_activation(&ability.kind)
            || !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController)
            || !ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1 && !cost.loyalty_x)
        {
            return Err(invalid_artifact("variable top order requires one paid X stack activation"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::Selection {
        selection: crate::game::artifacts::LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard,
    }}) {
        if version < 6 || depth != 0 || has_siblings || !targets.is_empty()
            || !ability.target_groups.is_empty() || ability.has_mode_shape()
            || !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack)
        {
            return Err(invalid_artifact("public reveal with optional graveyard needs its battlefield activation"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::Selection {
        selection:crate::game::artifacts::LibrarySelection::TopLandTappedOrBottom,
    }}) {
        if version < 6 || depth != 0 || has_siblings || !targets.is_empty()
            || !ability.target_groups.is_empty() || ability.has_mode_shape()
            || !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack)
        {
            return Err(invalid_artifact("private land or bottom requires its battlefield activation"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::Selection {
        selection: crate::game::artifacts::LibrarySelection::TopLandTappedOtherwiseHand,
    }}) {
        use crate::game::events::{SourceRoster, Timing, ZoneTiming};
        let valid = matches!(&ability.kind, AbilityKind::Triggered { event }
            if !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub| {
                sub.source == SourceRoster::Battlefield && matches!(&sub.timing,
                    Timing::Zone { transition: ZoneTiming::Enter, .. }
                    | Timing::ZoneFiltered { transition: ZoneTiming::Enter, .. })
            }));
        if version < 6 || !valid || !targets.is_empty() || !ability.target_groups.is_empty() {
            return Err(invalid_artifact("private top land or hand requires an untargeted arrival trigger"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::ExploreEntrant }) {
        use crate::game::events::{SourceRoster, Timing, ZoneTiming};
        let valid = matches!(&ability.kind, AbilityKind::Triggered { event }
            if !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub| {
                sub.source == SourceRoster::Battlefield && matches!(&sub.timing,
                    Timing::Zone { transition: ZoneTiming::Enter, predicate, .. }
                    if predicate.types_all.contains(&crate::game::artifacts::CardType::Creature)
                        && predicate.controller == crate::game::artifacts::object_predicate::ControllerRelation::ContextController)
            }));
        if version < 6 || !valid || !targets.is_empty() || !ability.target_groups.is_empty() {
            return Err(invalid_artifact("entrant explore requires an untargeted controlled creature arrival"));
        }
        return Ok(());
    }
    if let Operation::Library {
        instruction: instruction @ LibraryInstruction::MillAndFollowup {
            count, player, followup: crate::game::artifacts::MillFollowup::OwnGraveyardToHand { .. },
        },
    } = operation {
        if version < 6 || *count != 3 || *player != crate::game::artifacts::MillPlayer::AllActive
            || !targets.is_empty() || !ability.target_groups.is_empty() || ability.has_mode_shape()
            || depth != 0 || has_siblings || !matches!(ability.kind, AbilityKind::Spell)
        {
            return Err(invalid_artifact("mill and retrieve needs its exact all-player mill and own graveyard result"));
        }
        return instruction.clone().validate();
    }
    if matches!(operation, Operation::Library {
        instruction: LibraryInstruction::EachPlayerRevealTopLoseManaValueToHand
            | LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals
            | LibraryInstruction::ExileTopGrantPlayAndModifySourcePower,
    }) {
        let required_step = if matches!(operation, Operation::Library {
            instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals,
        }) {
            (crate::game::scheduler::Step::End, crate::game::events::StepPlayer::Controller(
                crate::game::artifacts::trigger::PlayerRelation::Any))
        } else {
            (crate::game::scheduler::Step::Upkeep, crate::game::events::StepPlayer::Controller(
                crate::game::artifacts::trigger::PlayerRelation::Controller))
        };
        use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        if version < 6 || depth != 0 || has_siblings || !targets.is_empty()
            || !ability.target_groups.is_empty() || ability.has_mode_shape() || ability.costs.is_some()
            || !matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event.subscriptions(), [Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step { step, player, only_first_postcombat_main: false },
                    cardinality: Cardinality::EachMember, intervening: None, limit: None,
                }] if (*step, *player) == required_step))
        {
            return Err(invalid_artifact("scheduled library effect lacks its exact untargeted step"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::LookCreatureToHandOrDraw }) {
        if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty() || ability.has_mode_shape()
            || !matches!(ability.kind, AbilityKind::Spell) || depth != 0 || has_siblings
        {
            return Err(invalid_artifact("creature-card look and fallback draw require one untargeted spell"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library {
        instruction: LibraryInstruction::RevealTopDrawIfCreature | LibraryInstruction::LookAtEachLibraryTop,
    }) {
        let exact = if matches!(operation, Operation::Library { instruction: LibraryInstruction::RevealTopDrawIfCreature }) {
            depth == 1 && matches!(ability.instructions.as_slice(), [
                Operation::Library { instruction: LibraryInstruction::Scry { count: 3 } },
                Operation::OptionalControlled { optional },
            ] if optional.is_optional_creature_reveal_draw() && optional.body == [operation.clone()])
        } else {
            depth == 0 && matches!(ability.instructions.as_slice(), [Operation::Draw { amount: 2 }, look]
                if look == operation)
        };
        if version < 6 || !exact || !targets.is_empty() || !ability.target_groups.is_empty()
            || ability.has_mode_shape() || !matches!(ability.kind, AbilityKind::Spell)
        {
            return Err(invalid_artifact("top look or reveal must have its authored ordered spell body"));
        }
        return Ok(());
    }
    if let Operation::Library { instruction: instruction @ LibraryInstruction::ScryAmount { amount } } = operation {
        use crate::game::artifacts::quantity::AmountExpr;
        use crate::game::events::{SubjectRelation, Timing, ZoneTiming};
        let source_power = matches!(amount, AmountExpr::SourceStat { .. });
        let single_entry = matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event, crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield)
                || !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub| matches!(&sub.timing,
                    Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. }
                    | Timing::ZoneFiltered { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. })));
        if matches!(amount, AmountExpr::Captured(crate::game::artifacts::quantity::BoundAmountRef::CastSnowManaCount))
            && (!matches!(ability.kind, AbilityKind::Spell) || depth != 0
                || !matches!(ability.instructions.as_slice(), [first, Operation::Draw { amount: 3 }] if first == operation))
        {
            return Err(invalid_artifact("snow scry requires the following controller draw"));
        }
        if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
            || !is_resolving_kind(&ability.kind) || source_power && !single_entry
        {
            return Err(invalid_artifact("dynamic scry requires an untargeted resolving quantity"));
        }
        instruction.clone().validate()?;
        return Ok(());
    }
    if matches!(operation, Operation::Library {
        instruction: LibraryInstruction::ExileTopForCombatImpulse { .. }
    }) {
        use crate::game::events::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Timing};
        let source = matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [subscription]
                if subscription.source == SourceRoster::Battlefield
                    && subscription.cardinality == Cardinality::EachMember
                    && matches!(subscription.timing, Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player, ..
                    })));
        if version < 6 || !source || !targets.is_empty() || !ability.target_groups.is_empty() {
            return Err(invalid_artifact("combat impulse needs a single self combat damage player occurrence"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::Library { instruction: LibraryInstruction::ExileTopForFreePlay }) {
        let ordered = matches!(ability.instructions.as_slice(), [
            Operation::Library { instruction: LibraryInstruction::Shuffle },
            Operation::Library { instruction: LibraryInstruction::ExileTopForFreePlay },
        ]) || matches!(ability.instructions.as_slice(), [Operation::Sequence { body }]
            if matches!(body.as_slice(), [
                Operation::Library { instruction: LibraryInstruction::Shuffle },
                Operation::Library { instruction: LibraryInstruction::ExileTopForFreePlay },
            ]));
        if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
            || !(matches!(ability.kind, AbilityKind::Spell) || stack_activation(&ability.kind))
            || !ordered
        {
            return Err(invalid_artifact("free top play requires the authored shuffle and exile sequence"));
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
                        | LibraryInstruction::ScryAmount { .. }
                        | LibraryInstruction::VariableSelection { .. }
                        | LibraryInstruction::RevealUntil { .. }
                        | LibraryInstruction::Mill { .. }
                        | LibraryInstruction::MillAndFollowup { .. }
                        | LibraryInstruction::MillAmount { .. }
                        | LibraryInstruction::MillAmountAndFollowup { .. }
                        | LibraryInstruction::MillTargetGroupEachGraveyard { .. }
                        | LibraryInstruction::ShuffleTargetPlayer
                        | LibraryInstruction::PlayAttackerTopWhileExiled
                        | LibraryInstruction::PlayOpponentsTopWhileExiled
                        | LibraryInstruction::PlayOpponentTopThisTurn
                        | LibraryInstruction::PlayOpponentTopThreeNextOwnTurn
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
            if let LibraryInstruction::VariableSelection {
                look_count, maximum, predicate_groups,
                remainder_order: crate::game::artifacts::RemainderOrder::ControllerChosen, ..
            } = instruction {
                let source_ok = matches!(ability.kind, AbilityKind::Spell)
                    || (crate::game::artifacts::library::exact_artifact_scaled_selection(
                        look_count, *maximum, predicate_groups,
                    ) && matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::BattlefieldController
                            && activation.timing == ActivationTiming::Priority
                            && activation.result == ActivationResult::Stack
                            && activation.cost.tap_source));
                if version != 6 || !source_ok || depth != 0 || has_siblings || ability.has_mode_shape()
                    || !targets.is_empty() || !ability.target_groups.is_empty()
                {
                    return Err(invalid_artifact("ordered battlefield window requires one exact untargeted source body"));
                }
            }
            if let LibraryInstruction::VariableSelection { selection_policy, .. } = instruction {
                use crate::game::artifacts::VariableSelectionPolicy;
                if *selection_policy == VariableSelectionPolicy::RandomMatching {
                    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                    if version != 6 || depth != 0 || has_siblings || ability.has_mode_shape()
                        || !targets.is_empty() || !ability.target_groups.is_empty()
                        || !matches!(&ability.kind, AbilityKind::Triggered { event }
                            if matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember && sub.intervening.is_none()
                                && sub.limit.is_none() && matches!(sub.timing, Timing::Zone {
                                    transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source,
                                    ref predicate, token: None, mana_value_at_most: None, equipped: None,
                                } if *predicate == (crate::game::artifacts::ObjectPredicate {
                                    zones: vec![crate::game::state::Zone::Battlefield], ..Default::default()
                                }))))
                    {
                        return Err(invalid_artifact("random creature window requires its exact battlefield departure trigger"));
                    }
                }
                if let VariableSelectionPolicy::UpToSourceChosenCreatureType { keep_remainder_top } = selection_policy {
                    use crate::game::artifacts::trigger::PlayerRelation;
                    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Timing};
                    use crate::game::scheduler::Step;
                    let source_ok = if *keep_remainder_top {
                        matches!(&ability.kind, AbilityKind::Triggered { event }
                            if matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember && sub.intervening.is_none()
                                && sub.limit.is_none() && matches!(sub.timing, Timing::Step {
                                    step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                                    only_first_postcombat_main: false,
                                })))
                    } else {
                        matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                                && stack_activation(&ability.kind))
                    };
                    if version != 6 || !source_ok || depth != 0 || has_siblings || ability.has_mode_shape()
                        || !targets.is_empty() || !ability.target_groups.is_empty()
                    {
                        return Err(invalid_artifact("chosen creature window needs its exact upkeep or activation"));
                    }
                }
                let exact_source = match selection_policy {
                    VariableSelectionPolicy::UpToMatchingOrDoubleFaced =>
                        matches!(ability.kind, AbilityKind::Triggered {
                            event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
                        }) || matches!(&ability.kind, AbilityKind::Triggered {
                            event: crate::game::artifacts::TriggerEvent::Subscription(sub),
                        } if sub.source == crate::game::events::SourceRoster::Battlefield
                            && sub.cardinality == crate::game::events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, crate::game::events::Timing::Zone {
                                transition: crate::game::events::ZoneTiming::Enter,
                                subject: crate::game::events::SubjectRelation::Source, ..
                            })),
                    VariableSelectionPolicy::UpToMatchingWithEntryCounters { .. } =>
                        matches!(ability.kind, AbilityKind::Spell),
                    _ => true,
                };
                if matches!(selection_policy, VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                    | VariableSelectionPolicy::UpToMatchingWithEntryCounters { .. })
                    && (version != 6 || !exact_source || depth != 0 || has_siblings
                        || ability.has_mode_shape() || !targets.is_empty() || !ability.target_groups.is_empty())
                {
                    return Err(invalid_artifact("fixed library window lacks its exact source ability"));
                }
            }
            if matches!(instruction, LibraryInstruction::VariableSelection {
                selection_policy: crate::game::artifacts::VariableSelectionPolicy::UpToMatchingControlledLands, ..
            }) && (version != 6 || !matches!(&ability.kind,
                AbilityKind::Activated { activation } if stack_activation(&ability.kind)
                    && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController)
                || depth != 0 || has_siblings || ability.has_mode_shape()
                || !targets.is_empty() || !ability.target_groups.is_empty())
            {
                return Err(invalid_artifact("controlled-land creature window requires one untargeted battlefield activation"));
            }
            if matches!(instruction, LibraryInstruction::VariableSelection {
                look_count: crate::game::artifacts::quantity::AmountExpr::Captured(
                    crate::game::artifacts::quantity::BoundAmountRef::CastManaSpentTotal),
                ..
            }) && (version < 6 || !matches!(ability.kind, AbilityKind::Spell)
                || depth != 0 || has_siblings || !targets.is_empty()
                || !ability.target_groups.is_empty())
            {
                return Err(invalid_artifact("paid mana library window requires one untargeted spell body"));
            }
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
            if matches!(instruction, LibraryInstruction::PlayOpponentsTopWhileExiled) {
                use crate::game::artifacts::trigger::PlayerRelation;
                use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
                if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                    || depth != 0 || ability.has_mode_shape() || ability.instructions.len() != 1
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Step {
                                step: crate::game::scheduler::Step::End,
                                player: StepPlayer::Controller(PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            },
                            cardinality: Cardinality::EachMember,
                            limit: None, intervening: None,
                        })
                    })
                {
                    return Err(invalid_artifact("opponent library cohort requires one controller end-step trigger"));
                }
            }
            if matches!(instruction, LibraryInstruction::PlayOpponentTopThreeNextOwnTurn)
                && (version < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(targets, [TargetRequirement::OpponentPlayer])
                    || depth != 0 || has_siblings || ability.has_mode_shape() || !ability.target_groups.is_empty())
            {
                return Err(invalid_artifact("foreign library prefix requires one opponent and one resolving spell"));
            }
            if matches!(instruction, LibraryInstruction::PlayOpponentTopThisTurn)
                && (!stack_activation(&ability.kind) || !matches!(targets, [TargetRequirement::OpponentPlayer]))
            {
                return Err(invalid_artifact("foreign impulse requires one activated opponent target"));
            }
            if let LibraryInstruction::ExileAmountAndPermit { amount } = instruction {
                use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
                let valid = match amount {
                    AmountExpr::Captured(BoundAmountRef::AnnouncedX) =>
                        matches!(ability.kind, AbilityKind::Spell)
                            && ability.costs.as_ref().is_some_and(|costs| costs.x_units > 0),
                    AmountExpr::Captured(BoundAmountRef::SourceEntryX) =>
                        matches!(ability.kind, AbilityKind::Triggered {
                            event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
                        }),
                    AmountExpr::PublicQuery { .. } =>
                        is_attack_occurrence_binding(version, &ability.kind)
                        || matches!(&ability.kind, AbilityKind::Triggered { event }
                            if matches!(event.subscriptions(), [subscription]
                                if subscription.source == crate::game::events::SourceRoster::Battlefield
                                    && matches!(subscription.timing, crate::game::events::Timing::Attack { .. }))),
                    _ => false,
                };
                if !valid || !targets.is_empty() || !ability.target_groups.is_empty() {
                    return Err(invalid_artifact("impulse amount lacks its exact spell or trigger binding"));
                }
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
            if let LibraryInstruction::Selection {
                selection: crate::game::artifacts::LibrarySelection::SearchLibrary { filter, .. },
            } = instruction && let Some(rule) = &filter.search_rule
            {
                use crate::game::artifacts::LibrarySearchRule;
                match rule {
                    LibrarySearchRule::RevealedCreatureToHandOrGraveyard
                    | LibrarySearchRule::PlainsTappedOrHandIfBehind => {
                        let exact_source = match rule {
                            LibrarySearchRule::RevealedCreatureToHandOrGraveyard =>
                                matches!(ability.kind, AbilityKind::Spell),
                            _ => matches!(&ability.kind, AbilityKind::Activated { activation }
                                if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                                    && activation.result == crate::game::artifacts::ActivationResult::Stack),
                        };
                        if version < 6 || !exact_source || depth != 0 || !targets.is_empty()
                            || ability.has_mode_shape() || !ability.target_groups.is_empty()
                            || ability.instructions.as_slice() != std::slice::from_ref(operation)
                        {
                            return Err(invalid_artifact("search placement choice needs its exact standalone source"));
                        }
                    }
                    LibrarySearchRule::UnrestrictedFindBeforeRandomDiscard => {
                        let body = match ability.instructions.as_slice() {
                            [Operation::Sequence { body }] => body.as_slice(),
                            body => body,
                        };
                        if version < 6 || !matches!(ability.kind, AbilityKind::Spell)
                            || !targets.is_empty() || !ability.target_groups.is_empty() || ability.has_mode_shape()
                            || !matches!(body, [search,
                                Operation::DiscardHands { players: RecipientRef::Controller, random_count: Some(1) },
                                Operation::Library { instruction: LibraryInstruction::Shuffle },
                            ] if search == operation)
                        {
                            return Err(invalid_artifact("unrestricted find requires its exact following random discard and shuffle"));
                        }
                    }
                    LibrarySearchRule::PermanentSubtypeToGraveyardThenSourceCopies { subtype } => {
                        use crate::game::artifacts::{ActivationAccess, ActivationResult};
                        if version != 6 || depth != 0 || has_siblings || !targets.is_empty()
                            || !ability.target_groups.is_empty() || ability.has_mode_shape()
                            || !crate::game::effects::CREATURE_SUBTYPES.contains(&subtype.as_str())
                            || !matches!(&ability.kind, AbilityKind::Activated { activation }
                                if activation.access == ActivationAccess::BattlefieldController
                                    && activation.result == ActivationResult::Stack)
                        {
                            return Err(invalid_artifact("graveyard search copy requires one subtype and a battlefield activation"));
                        }
                    }
                    LibrarySearchRule::LegendaryPermanentBelowSourcePower => {
                        use crate::game::artifacts::{ActivationAccess, ActivationResult};
                        if version != 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                            || ability.has_mode_shape() || ability.costs.is_some()
                            || ability.instructions.as_slice() != std::slice::from_ref(operation)
                            || !matches!(&ability.kind, AbilityKind::Activated { activation }
                                if activation.access == ActivationAccess::BattlefieldController
                                    && activation.result == ActivationResult::Stack)
                        {
                            return Err(invalid_artifact("legendary permanent search requires its activated source"));
                        }
                    }
                    LibrarySearchRule::ManaValueByControlledLands
                    | LibrarySearchRule::ColorSharedWithLegendaryCreature => {
                        if version < 6 || !targets.is_empty() || !matches!(ability.kind, AbilityKind::Spell) {
                            return Err(invalid_artifact("public library filter requires a resolving untargeted spell"));
                        }
                        if matches!(rule, LibrarySearchRule::ColorSharedWithLegendaryCreature) {
                            let body = match ability.instructions.as_slice() {
                                [Operation::Sequence { body }] => body.as_slice(),
                                body => body,
                            };
                            if !matches!(body, [Operation::TemptWithTheRing, search] if search == operation) {
                                return Err(invalid_artifact("shared-color library search follows its exact Ring temptation"));
                            }
                        }
                    }
                    LibrarySearchRule::ManaValueByBlackDevotion
                        if version < 6 || !targets.is_empty()
                            || !matches!(&ability.kind, AbilityKind::Triggered { event }
                                if matches!(event, crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield)
                                    || matches!(event.subscriptions(), [sub]
                                        if matches!(sub.timing, crate::game::events::Timing::Zone {
                                            transition: crate::game::events::ZoneTiming::Enter,
                                            subject: crate::game::events::SubjectRelation::Source, ..
                                        }))) =>
                    {
                        return Err(invalid_artifact("devotion library search requires the source entry trigger"));
                    }
                    _ => {}
                }
                if let Some(card_type) = rule.paid_sacrifice_type() {
                    use crate::game::artifacts::{ObjectPredicate, cost::ObjectCost, selected_cost::PayerAccess};
                    let matches_type = |predicate: &ObjectPredicate| {
                        predicate.zones == [crate::game::state::Zone::Battlefield]
                            && (predicate.types_any == [card_type] || predicate.types_all == [card_type])
                    };
                    let has_cost = ability.costs.as_ref().is_some_and(|cost| match cost.objects.as_slice() {
                        [ObjectCost::Sacrifice { predicate }] => matches_type(predicate),
                        [ObjectCost::Selected { term }] => term.is_sacrifice() && term.count == 1
                            && term.access == PayerAccess::ControlledBattlefield
                            && term.predicate.as_ref().is_some_and(matches_type),
                        _ => false,
                    });
                    let kind_matches = match rule {
                        LibrarySearchRule::PaidArtifactNextManaValue
                        | LibrarySearchRule::PaidCreatureNextManaValue { .. } => {
                            matches!(&ability.kind, AbilityKind::Activated { activation }
                                if activation.access == ActivationAccess::BattlefieldController
                                    && activation.timing == ActivationTiming::Sorcery
                                    && activation.cost.tap_source
                                    && !activation.cost.sacrifice_source
                                    && activation.result == ActivationResult::Stack)
                        }
                        _ => matches!(ability.kind, AbilityKind::Spell),
                    };
                    if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || !has_cost || !kind_matches
                    {
                        return Err(invalid_artifact("paid library search needs one matching battlefield sacrifice"));
                    }
                }
                if matches!(rule, LibrarySearchRule::BasicLandTappedThenUntapIfFour
                    | LibrarySearchRule::PairedForestAndPlains | LibrarySearchRule::TwoBasicLandsWithSharedType)
                    && (version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || !matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.access == ActivationAccess::BattlefieldController
                                && activation.cost.tap_source && activation.cost.sacrifice_source
                                && activation.result == ActivationResult::Stack))
                {
                    return Err(invalid_artifact("land search needs its exact source payment"));
                }
                if matches!(rule, LibrarySearchRule::CreatureCohortManaValueAtMostSix) {
                    use crate::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
                    if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape()
                        || !matches!(&ability.kind, AbilityKind::Triggered { event }
                            if matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                                && matches!(sub.timing, Timing::Zone {
                                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
                                } | Timing::ZoneFiltered {
                                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
                                })))
                    {
                        return Err(invalid_artifact("creature cohort search requires an exact self-death trigger"));
                    }
                }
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
            condition: crate::game::artifacts::instruction_path::EffectCondition::NamedHandCastAfterAnother { .. },
            ..
        } if version >= 6 && depth == 0 && is_named_hand_cast_win(ability, operation) => {}
        Operation::MoveSourceToOwnerZone {
            destination: crate::game::state::Zone::Library,
            position: Some(crate::game::state::LibraryPosition::FromTop(7)),
        } if version >= 6 && depth == 1 && ability.instructions.first()
            .is_some_and(|root| is_named_hand_cast_win(ability, root)) => {}
        Operation::Conditional {
            condition: crate::game::artifacts::instruction_path::EffectCondition::OtherSpellCastThisTurn,
            ..
        } if version >= 6 && depth == 0
            && has_damage_then_other_cast_draw(ability, targets, operation) => {}
        Operation::Conditional {
            condition: crate::game::artifacts::instruction_path::EffectCondition::AnnouncedXAtLeast { .. },
            ..
        } if version >= 6 && depth == 0
            && has_damage_then_announced_scry(ability, targets, operation) => {}
        Operation::Conditional {
            condition: crate::game::artifacts::instruction_path::EffectCondition::PaidKicker,
            then_body,
            else_body,
        } if matches!(ability.kind, AbilityKind::Spell)
            && ability
                .costs
                .as_ref()
                .is_some_and(|costs| costs.has_kicker())
            && ((matches!(then_body.as_slice(), [Operation::Draw { amount }] if *amount > 0)
                && else_body.is_empty())
                || (version >= 6 && !then_body.is_empty())) => {}
        Operation::SelectFromHand {
            instruction: crate::game::artifacts::HandSelection::RecruitDiscard { token }
        } if version >= 6 && depth == 1 && !token.is_empty()
            && targets.is_empty() && matches!(ability.kind, AbilityKind::Triggered { .. }) => {}
        Operation::DrawAmount { amount: crate::game::artifacts::quantity::AmountExpr::Captured(
            crate::game::artifacts::quantity::BoundAmountRef::CommittedEventAmount,
        ) } if version >= 6 && depth == 1 && !has_siblings && life_gain_draw_payment(ability) => {}
        Operation::Draw { amount } if depth > 0 && *amount > 0 => {}
        Operation::DrawFor { recipient: RecipientRef::AttackingPlayer, amount: 1 }
            if version >= 6 && depth == 1 && !has_siblings
                && crate::game::events::occurrences::attached_player_attack_reward(ability)
                    == Some(crate::game::events::occurrences::AttachedPlayerAttackReward::OptionalDiscardDraw) => {}
        Operation::DrawFor { recipient: RecipientRef::AttackingPlayer, .. } =>
            return Err(invalid_artifact("attacking-player draw requires its discarded-card payment")),
        Operation::DrawFor { amount, .. } if version >= 6 && depth > 0 && *amount > 0 => {}
        Operation::DiscardDrawUpTo { .. } if version >= 6 && depth > 0 => {}
        Operation::GainLife { amount }
            if version >= 6 && depth > 0 && *amount > 0 && i32::try_from(*amount).is_ok() => {}
        Operation::InvestigateSequential { clue_token, .. }
            if version == 6 && depth == 1 && matches!(ability.instructions.as_slice(),
                [Operation::OptionalControlled { optional }]
                    if optional.optional_single_clue_candidate() == Some(clue_token.as_str())) => {}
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
        Operation::FlipSourcePermanent
            if version >= 6 && depth == 1 && matches!(ability.kind, AbilityKind::Triggered { .. }) => {}
        Operation::ReflexiveOwnDeathPowerDamage { target: 0 }
            if version == 6 && depth > 0 && targets == [TargetRequirement::AnyTarget]
                && crate::game::effects::is_reflexive_own_death_power(ability) => {}
        Operation::TapTarget { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::FightWithEnchantedCreature { target: Some(0) }
            if version >= 6 && depth == 1 && !has_siblings => {}
        Operation::TapTargetWhileSourceRemainsTapped { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::UntapTarget { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::ModifyTarget { .. } | Operation::ChooseCardsApnap { .. }
            if version >= 6 && depth == 1 && selected_kicker_result_branch(ability, targets, operation) => {}
        Operation::ChooseCardsApnap { .. }
            if version >= 6 && depth == 1 && !has_siblings
                && scheduled_upkeep_life_return(ability, operation) => {}
        Operation::ChooseCardsApnap { .. } | Operation::ChoosePublicObject {
            choice: crate::game::artifacts::instruction::PublicObjectChoice::ControlledLandToHand,
        } if version >= 6 && depth == 1 && !has_siblings
            && super::super::public_object_choice::allows_land_return_branch(ability, targets, operation) => {}
        Operation::ModifyTarget { target: 0, condition: None, modifier }
            if version == 6 && depth == 1 && !has_siblings && stack_activation(&ability.kind)
                && !ability.has_mode_shape() && ability.target_groups.is_empty()
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if battlefield_creature(predicate)
                        && predicate.types_none == [crate::game::artifacts::CardType::Artifact])
                && (modifier.power != 0 || modifier.toughness != 0)
                && modifier.keywords.is_empty() && modifier.remove_keywords.is_empty()
                && modifier.granted_abilities.is_empty() && modifier.protection.is_empty()
                && matches!(ability.instructions.as_slice(), [Operation::Sequence { body }]
                    if matches!(body.as_slice(),
                        [Operation::ModifyTargetCharacteristics {
                            target: 0, until_controller_next_turn: false, derived_base: None, persistent: false,
                            base_power: None, base_toughness: None, card_types: Some(types), colors: None,
                            subtypes: None, keywords, retain_types: true, retain_creature_subtypes: false,
                            remove_all_abilities: false,
                        }, stat]
                        if types == &[crate::game::artifacts::CardType::Artifact]
                            && keywords.is_empty() && stat == operation)) => {}
        Operation::ModifyTarget { target: 0, condition: None, modifier }
            if version >= 6 && depth == 1 && matches!(ability.kind, AbilityKind::Spell)
                && !ability.has_mode_shape() && ability.target_groups.is_empty()
                && (targets == [TargetRequirement::Creature]
                    || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
                && (modifier.power != 0 || modifier.toughness != 0)
                && modifier.protection.is_empty() && modifier.keywords.is_empty()
                && modifier.remove_keywords.is_empty() && modifier.granted_abilities.is_empty()
                && {
                    use crate::game::combat::declaration_rules::DeclarationRestriction;
                    let sequence = match ability.instructions.as_slice() {
                        [sequence @ Operation::Sequence { .. }]
                        | [Operation::UntapTarget { target: 0 }, sequence @ Operation::Sequence { .. }] =>
                            Some(sequence),
                        _ => None,
                    };
                    matches!(sequence, Some(Operation::Sequence { body }) if matches!(body.as_slice(), [
                        first, Operation::GrantDeclarationRestriction { target: 0,
                            restriction: DeclarationRestriction::AdditionalBlockCapacity { .. }
                                | DeclarationRestriction::UnlimitedBlockCapacity,
                        },
                    ] if first == operation))
                } => {}
        Operation::ModifyTarget { target, condition: None, modifier }
            if version >= 6
                && depth > 0
                && matches!(ability.kind, AbilityKind::Spell)
                && !modifier.protection.is_empty()
                && modifier.power == 0 && modifier.toughness == 0
                && modifier.keywords.is_empty() && modifier.remove_keywords.is_empty()
                && modifier.granted_abilities.is_empty()
                && targets.get(usize::from(*target))
                    .is_some_and(|requirement| is_permanent_target_requirement(requirement, version)) => {}
        Operation::ModifySourceCharacteristics {
            protection_color: None,
            base_power: None, base_toughness: None, card_types: None, colors: Some(colors),
            subtypes: None, keywords, retain_types: false, retain_creature_subtypes: false,
            remove_all_abilities: false, persistent: false,
        } if version >= 6 && depth > 0 && stack_activation(&ability.kind)
            && targets.is_empty() && colors.len() == 1 && keywords.is_empty()
            && discards_one_from_own_hand(ability) => {}
        Operation::ModifySource { modifier }
            if version >= 6 && depth == 1 && stack_activation(&ability.kind)
                && targets.is_empty() && ability.target_groups.is_empty()
                && !ability.has_mode_shape() && discards_one_from_own_hand(ability)
                && (modifier.power != 0 || modifier.toughness != 0)
                && modifier.keywords.is_empty() && modifier.remove_keywords.is_empty()
                && modifier.granted_abilities.is_empty() && modifier.protection.is_empty()
                && matches!(ability.instructions.as_slice(), [Operation::Sequence { body }]
                    if matches!(body.as_slice(), [
                        Operation::ModifySourceCharacteristics {
                            protection_color: None,
                            base_power: None, base_toughness: None, card_types: None,
                            colors: Some(colors), subtypes: None, keywords,
                            retain_types: false, retain_creature_subtypes: false,
                            remove_all_abilities: false, persistent: false,
                        },
                        stat,
                    ] if colors.len() == 1 && keywords.is_empty() && stat == operation)) => {}
        Operation::ModifyTargetSubtypes { .. }
            if version >= 6 && depth > 0 && is_resolving_kind(&ability.kind) => {}
        Operation::AddTargetColorUntilEndOfTurn { color, target: 0 }
            if version >= 6 && depth == 1 && stack_activation(&ability.kind)
                && ability.instructions == [Operation::add_artifact_and_color(*color)] => {}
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
        Operation::BoundedHandCast { .. }
            if version == 6 && depth == 0 && is_resolving_kind(&ability.kind)
                && !ability.has_mode_shape()
                && crate::game::effects::bounded_hand_cast::admits_parent(operation, ability) => {}
        Operation::ProhibitSourceUntapDuringActorsNextUntap
            if version >= 6 && depth == 1 && stack_activation(&ability.kind)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.cost.tap_source)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.zones == [crate::game::state::Zone::Battlefield] && predicate.types_all == [crate::game::artifacts::CardType::Creature]
                        && predicate.combat_state == Some(crate::game::artifacts::CombatStateFilter::AttackingOrBlocking))
                && matches!(ability.instructions.as_slice(), [Operation::Sequence { body }]
                    if matches!(body.as_slice(), [
                        Operation::Damage { target: 0, amount: 1.. },
                        Operation::ProhibitSourceUntapDuringActorsNextUntap,
                    ])) => {}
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
        | Operation::CastTargetedGraveyardSpell { .. }
        | Operation::GrantCastPermission { .. }
        | Operation::ExileTopAndChooseForPlay { .. }
        | Operation::GrantDeclarationRestriction { .. }
        | Operation::GrantSetDeclarationRestriction { .. }
        | Operation::DestroyAllWithFollowup { .. }
        | Operation::MovePublicZoneSet { .. }
        | Operation::RemoveAllCounters { .. }
        | Operation::RemoveAllOpponentPlayerCounters
        | Operation::RemoveAllSourceCounters { .. }
        | Operation::ClearSourceCountersThenUntap { .. }
        | Operation::MovePublicZoneSetWithFollowup { .. }
        | Operation::TapWhileSourceControlled { .. }
        | Operation::DestroyCreatureIf { .. }
        | Operation::AttachTargetEquipment { .. }
        | Operation::AttachTargetAuraOrEquipment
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
        Operation::AddCountersAndCreatureSubtype { .. } if version >= 6 && depth > 0 => {}
        Operation::DamageAmount {
            amount: crate::game::artifacts::quantity::AmountExpr::Captured(crate::game::artifacts::quantity::BoundAmountRef::ReflexiveSacrificedCreaturePower { .. }), ..
        } if version >= 6 && depth > 0 => {}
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
                        && (scheduled_sacrifice_alternative(ability) && *amount == 2
                            || matches!(&ability.kind, AbilityKind::Triggered {
                                event: crate::game::artifacts::TriggerEvent::Subscription(sub)
                            } if matches!(sub.timing, crate::game::events::Timing::Draw {
                                player: crate::game::artifacts::trigger::PlayerRelation::Opponent,
                                ordinal: None,
                            }) && sub.source == crate::game::events::SourceRoster::Battlefield
                                && matches!(sub.intervening, Some(crate::game::events::InterveningCondition::BattlefieldCountAtLeast { minimum: 1, .. })))),
                    _ => false,
                }
                && is_resolving_kind(&ability.kind) => {}
        Operation::ReanimateSourceUntapped
            if version >= 6 && depth == 1 && !has_siblings && targets.is_empty()
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: crate::game::artifacts::TriggerEvent::Subscription(sub),
                } if sub.is_graveyard_power_combat_step())
                && matches!(ability.instructions.as_slice(), [Operation::OfferOptionalManaPayment {
                    payer: RecipientRef::Controller, then_body, else_body, ..
                }] if else_body.is_empty()
                    && then_body.as_slice() == [Operation::ReanimateSourceUntapped]) => {}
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
        // The result operand validator checks the exact optional combat-hit parent.
        Operation::SetTargetBasicLandType {
            target: 0, basic: crate::game::artifacts::entry::BasicLandType::Plains,
            duration: crate::game::layers::Duration::UntilSourceBattlefieldExit,
        } if version >= 6 && depth == 1 => {}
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
                    }
                    | CreatureTypeChoiceEffect::TreasureForControlledCreatures { .. } => false,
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
