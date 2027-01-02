use crate::{AdmissionCatalog, invalid_artifact};
use np_program_mechanics::artifacts::action_targets::TargetGroup;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, CardId, CardType, ObjectPredicate,
    Operation, TargetRequirement, TriggerEvent,
};
use np_program_events::event_spec as events;
use np_game_types::{object::Zone, error::Error};

pub(super) fn populate_with_haste_and_cleanup(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> bool {
    catalog.schema_version() >= 6
        && targets.is_empty()
        && target_groups.is_empty()
        && instructions == std::slice::from_ref(operation)
        && ability.is_combat_populate_cleanup()
        && ability.created_group_sacrifice_companion()
            .and_then(|id| catalog.ability(&id))
            .is_some_and(AbilityDefinition::is_created_group_sacrifice)
}

pub fn qualified_creation_before_destruction(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    use np_program_mechanics::artifacts::{ManaColor, RecipientRef};
    use np_program_mechanics::artifacts::recipient::RegenerationPolicy;
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Artifact, CardType::Enchantment],
        ..Default::default()
    };
    let valid = catalog.schema_version() == 6 && matches!(ability.kind, AbilityKind::Spell)
        && !ability.has_mode_shape() && targets.is_empty() && target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [
            create @ Operation::CreateToken {
                token, count: 1, recipient: Some(RecipientRef::BattlefieldControllers { predicate }),
                tapped: false, attacking: false, cleanup: None,
            },
            Operation::DestructionBatch { batch },
        ] if create == operation && predicate == &expected
            && batch.recipients == (RecipientRef::Battlefield { predicate: expected.clone() })
            && batch.regeneration == RegenerationPolicy::Allowed
            && catalog.token_at_instruction_root(token, &ability.id, 0).is_some_and(|card| {
                card.card_types == [CardType::Creature] && card.subtypes == ["bear"]
                    && card.colors == [ManaColor::Green] && card.power == Some(2)
                    && card.toughness == Some(2) && !card.legendary
                    && card.keywords.is_empty() && card.abilities.is_empty()
            }));
    if !valid {
        return Err(invalid_artifact("qualified token creation requires its original shared destruction cohort"));
    }
    catalog.validate_operation(operation)
}

pub(super) fn create_declared_attacker_token(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    (token, attacking): (&CardId, &bool),
) -> Result<bool, Error> {
    use events::{
        AttackSubject, Cardinality, PlayerAttackedAttacker, PlayerAttackedDefender, SourceRoster,
        Subscription, Timing,
    };

    let from_opponent_attack = *attacking && instructions == std::slice::from_ref(operation);
    let from_attached_player_attack = !*attacking
        && matches!(
            instructions, [Operation::OptionalControlled { optional }]
                if optional.is_optional_declared_attacker_token()
                    && optional.body.as_slice() == std::slice::from_ref(operation)
        );
    let expected_defender = if from_opponent_attack {
        PlayerAttackedDefender::Opponent
    } else if from_attached_player_attack {
        PlayerAttackedDefender::AttachedPlayer
    } else {
        return Err(invalid_artifact(
            "declared attacker token has an unsupported result body",
        ));
    };
    let own_attack = from_opponent_attack && catalog.token_at_instruction_root(token, &ability.id, 0)
        .is_some_and(|card| {
            use np_program_mechanics::artifacts::ManaColor;
            card.card_types.len() == 2 && card.card_types.contains(&CardType::Creature)
                && card.card_types.contains(&CardType::Enchantment) && card.subtypes == ["glimmer"]
                && card.colors == [ManaColor::White] && card.power == Some(1)
                && card.toughness == Some(1) && !card.legendary
                && card.keywords.is_empty() && card.abilities.is_empty()
        });
    Ok(catalog.schema_version() >= 6
        && targets.is_empty()
        && target_groups.is_empty()
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && catalog
            .token(token)
            .is_some_and(|card| card.card_types.contains(&CardType::Creature))
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                intervening: None, limit: None, timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacked {
                        attacker, defender,
                        min_attackers: 1, per_player: true,
                    },
                },
            }),
        } if (*attacker == PlayerAttackedAttacker::Any && *defender == expected_defender)
            || (own_attack && *attacker == PlayerAttackedAttacker::Controller
                && *defender == PlayerAttackedDefender::AnyPlayer)))
}

pub(super) fn food_for_paid_toughness(
    catalog: &impl AdmissionCatalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[TargetGroup],
    operation: &Operation,
    token: &CardId,
) -> bool {
    use np_program_mechanics::artifacts::selected_cost::SourceRelation;
    use np_program_mechanics::artifacts::{ActivationAccess, ActivationTiming};
    catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
        && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.timing == ActivationTiming::Priority
                && activation.result == ActivationResult::Stack
                && activation.cost.tap_source && !activation.cost.sacrifice_source)
        && ability.costs.as_ref().is_some_and(|cost| matches!(cost.objects.as_slice(), [sacrifice]
            if sacrifice.to_selected_cost().is_some_and(|term| {
                term.is_sacrifice() && term.count == 1 && term.source_relation == SourceRelation::Eligible
                    && term.predicate.is_some_and(|predicate| predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                        ..Default::default()
                    }))
            })))
        && catalog.token_at_instruction_root(token, &ability.id, 0)
            .is_some_and(|card| np_program_mechanics::vocabulary::zone_results::exact_food_token(card, |d| catalog.is_exact_ability_token_for_pack(d, 6)))
}
