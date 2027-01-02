//! Cycle-breaker predicates extracted from `ordered_leaves` and
//! `amounts_and_damage` so `np-program-admission-ops` does not depend on
//! `np-card-program`.

use np_game_types::object::Zone;
use np_program_ir::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, ManaColor, Operation,
    RecipientRef, TargetRequirement,
};

pub fn scheduled_sacrifice_alternative(ability: &AbilityDefinition) -> bool {
    use np_program_events::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
    use np_game_types::turn::Step;
    use np_program_ir::artifacts::instruction::OptionalPaymentCost;
    use np_program_ir::artifacts::trigger::PlayerRelation;
    use np_program_ir::artifacts::{CardType, ControllerRelation, ObjectPredicate, RecipientRef};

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

pub fn life_gain_draw_payment(ability: &AbilityDefinition) -> bool {
    use np_program_events::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    use np_program_ir::artifacts::instruction::OptionalPaymentCost;
    use np_program_ir::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use np_program_ir::artifacts::trigger::{LifeDirection, PlayerRelation, TriggerEvent};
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

pub fn is_fixed_discard_x_activation(
    ability: &AbilityDefinition, count: u16, color: ManaColor,
) -> bool {
    use np_program_ir::artifacts::cost::ObjectCost;
    use np_program_ir::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    use np_program_ir::artifacts::{ActivationAccess, CostSpec, ObjectPredicate};
    let AbilityKind::Activated { activation } = &ability.kind else { return false; };
    let mut colored = [0; 6];
    colored[color.index()] = 1;
    let price = &activation.cost;
    let Some(cost) = &ability.costs else { return false; };
    activation.result == ActivationResult::Stack && activation.access == ActivationAccess::BattlefieldController
        && activation.timing == ActivationTiming::Priority && activation.requirements.is_empty()
        && activation.spend_restriction.is_none()
        && price.tap_source && !price.untap_source && !price.sacrifice_source && !price.exile_source
        && !price.discard_source && price.mana.generic == 0 && price.mana.colored == colored
        && price.energy_payment == 0 && price.life_payment == 0 && price.station.is_none()
        && price.crew_power.is_none() && price.loyalty_delta.is_none() && price.selected_cost.is_none()
        && !ability.has_mode_shape() && ability.target_groups.is_empty()
        && matches!(cost.objects.as_slice(), [ObjectCost::Selected { term }]
            if term.operation == SelectedOperation::Discard && term.access == PayerAccess::OwnHand
                && term.source_relation == SourceRelation::Eligible && term.count == count
                && term.predicate.as_ref().is_none_or(|predicate| predicate == &ObjectPredicate {
                    zones: vec![Zone::Hand], ..Default::default()
                }))
        && cost == &CostSpec {x_units: 1, objects: cost.objects.clone(), ..Default::default()}
}

pub fn verify_scheduled_linked_return(
    parent: &AbilityDefinition, child: &AbilityDefinition, index: u32,
) -> bool {
    use np_game_types::object::ExileLinkLifetime;
    use np_program_ir::artifacts::instruction::LinkedExileSubject;
    use np_program_ir::artifacts::TriggerEvent;
    let instructions = if np_program_mechanics::vocabulary::spell_gift::fish_token(parent).is_some() {
        &parent.instructions[1..]
    } else {
        parent.instructions.as_slice()
    };
    index == 1 && child.id == format!("{}:delayed:1", parent.id)
        && matches!(child.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        && child.targets.is_empty() && child.target_groups.is_empty() && child.costs.is_none() && !child.has_mode_shape()
        && matches!((instructions, child.instructions.as_slice()), (
            [Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::DelayedBlinkSet { selection } },
                Operation::ScheduleDelayedTrigger { timing, ability_id, bind_source: true, object_binding: None }],
            [Operation::ReturnDelayedLinkedCohort { arrival }]
        ) if ability_id == &child.id && *timing == selection.timing()
            && selection.matches_source(parent) && *arrival == selection.arrival())
}
