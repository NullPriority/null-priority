//! Source preparation may occur on the primary frame or after a closed conditional result.

use np_program_mechanics::artifacts::action_targets::TargetGroup;
use np_program_mechanics::artifacts::activation::ActivationAccess;
use np_program_mechanics::artifacts::instruction_path::EffectCondition;
use np_program_mechanics::artifacts::quantity::{OpponentGreaterMetric, PublicCondition};
use crate::AdmissionCatalog;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, Operation, RecipientRef,
    TargetRequirement, TriggerEvent,
};

pub fn admitted_target(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    target: u8,
) -> bool {
use np_program_mechanics::artifacts::{ActivationTiming, CardType, ObjectPredicate};
    use np_game_types::object::Zone;

    catalog.schema_version() == 6
        && target == 0
        && groups.is_empty()
        && !ability.has_mode_shape()
        && instructions == [Operation::PrepareTarget { target }]
        && (targets == [TargetRequirement::Creature]
            || targets == [TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }])
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.timing == ActivationTiming::Priority
                && activation.result == ActivationResult::Stack)
}

pub fn admitted_result(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
) -> bool {
    if catalog.schema_version() < 6
        || !groups.is_empty()
        || ability.has_mode_shape()
        || !catalog.card_for_ability(&ability.id).is_some_and(|card| {
            card.paid_prepared_inset().is_some()
                && card
                    .abilities
                    .iter()
                    .any(|primary| primary.id == ability.id)
        })
    {
        return false;
    }
    match instructions {
        [Operation::PrepareSource] => {
            targets.is_empty()
                && (matches!(ability.kind, AbilityKind::Triggered { .. })
                    || matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack))
        }
        body => {
            conditional_creation(ability, targets, body)
                || attack_exile_preparation(ability, targets, body)
        }
    }
}

fn attack_exile_preparation(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    body: &[Operation],
) -> bool {
    use np_program_mechanics::artifacts::instruction::OptionalPaymentCost;
    use np_program_mechanics::artifacts::object_predicate::SeatRelation;
use np_program_mechanics::artifacts::{ControllerRelation, ObjectPredicate};
    use np_program_events::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
    use np_game_types::object::Zone;

    let source_attacked = matches!(
        &ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked
        } | AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Source
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            })
        }
    );
    source_attacked
        && targets.is_empty()
        && matches!(body, [Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::ExileFromGraveyard { predicate, amount: 8 },
            mandatory: false, then_body, else_body,
        }] if then_body == &[Operation::PrepareSource] && else_body.is_empty()
            && *predicate == (ObjectPredicate {
                zones: vec![Zone::Graveyard], controller: ControllerRelation::ContextController,
                owner: Some(SeatRelation::ContextController), token: Some(false),
                known_to_actor: Some(true), ..Default::default()
            }))
}

fn conditional_creation(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    body: &[Operation],
) -> bool {
    matches!(
        ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield
        }
    ) && targets == [TargetRequirement::Player]
        && matches!(body, [
            Operation::CreateToken {
                count: 1, recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false, attacking: false, cleanup: None, ..
            },
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::CreatureCount,
                }),
                then_body, else_body,
            },
        ] if then_body == &[Operation::PrepareSource] && else_body.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::fixture_ability;

    #[test]
    fn attack_preparation_requires_the_controller_eight_card_exile_and_no_decline_effect() {
        use np_program_mechanics::artifacts::instruction::OptionalPaymentCost;
        use np_program_mechanics::artifacts::object_predicate::SeatRelation;
    use np_program_mechanics::artifacts::{ControllerRelation, ObjectPredicate};
        use np_game_types::object::Zone;
        let cost = OptionalPaymentCost::ExileFromGraveyard {
            amount: 8,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                controller: ControllerRelation::ContextController,
                owner: Some(SeatRelation::ContextController),
                token: Some(false),
                known_to_actor: Some(true),
                ..Default::default()
            },
        };
        let pay = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost,
            mandatory: false,
            then_body: vec![Operation::PrepareSource],
            else_body: vec![],
        };
        let ability = fixture_ability(
            "fixture:attack",
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![pay.clone()],
        );
        assert!(attack_exile_preparation(
            &ability,
            &[],
            &ability.instructions
        ));
        let mut wrong = pay;
        let Operation::OfferOptionalPayment {
            cost: OptionalPaymentCost::ExileFromGraveyard { amount, .. },
            ..
        } = &mut wrong
        else {
            unreachable!()
        };
        *amount = 7;
        assert!(!attack_exile_preparation(&ability, &[], &[wrong]));
        let mut wrong = ability.clone();
        wrong.kind = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };
        assert!(!attack_exile_preparation(&wrong, &[], &wrong.instructions));
    }

    #[test]
    fn conditional_preparation_keeps_creation_and_guard_in_order() {
        let create = Operation::CreateToken {
            token: "fixture-token".into(),
            count: 1,
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            tapped: false,
            attacking: false,
            cleanup: None,
        };
        let guarded = Operation::Conditional {
            condition: EffectCondition::PublicCondition(
                PublicCondition::OpponentHasGreaterMetric {
                    metric: OpponentGreaterMetric::CreatureCount,
                },
            ),
            then_body: vec![Operation::PrepareSource],
            else_body: vec![],
        };
        let ability = fixture_ability(
            "fixture:trigger",
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![TargetRequirement::Player],
            vec![create.clone(), guarded.clone()],
        );
        assert!(conditional_creation(
            &ability,
            &ability.targets,
            &ability.instructions
        ));
        assert!(!conditional_creation(
            &ability,
            &ability.targets,
            &[guarded, create]
        ));
        assert!(!conditional_creation(
            &ability,
            &[TargetRequirement::OpponentPlayer],
            &ability.instructions
        ));
    }
}
