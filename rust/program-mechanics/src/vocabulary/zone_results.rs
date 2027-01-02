//! Immutable zone results program contracts.

use crate::artifacts::CardType;
use crate::artifacts::Operation;
use crate::artifacts::RecipientRef;
use crate::artifacts::TargetRequirement;
use crate::artifacts::instruction_path::EffectCondition;
use crate::artifacts::quantity::AmountExpr;
use crate::artifacts::quantity::BoundAmountRef;
use crate::event_spec as events;
use np_game_types::object::Zone;

pub fn graveyard_target_value_pair(first: &Operation, second: &Operation) -> bool {
    let amount = AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue);
    match (first, second) {
        (Operation::ReturnToHand { target: 0 },
            Operation::GainLifeAmount { amount: value, recipient: RecipientRef::Controller }) => *value == amount,
        (Operation::ReanimateTargets { targets, tapped: false, entry_counter: None },
            Operation::GainLifeAmount { amount: value, recipient: RecipientRef::Controller }) =>
                targets.as_slice() == [0] && *value == amount,
        (Operation::Reanimate { target: 0, entry_counter: None }, Operation::LifeBatch { batch }) =>
            batch.amount == amount && batch.losers == RecipientRef::Controller
                && batch.gain == crate::artifacts::recipient::CompanionGain::None,
        (Operation::ReanimateTargets { targets, tapped: false, entry_counter: None }, Operation::LifeBatch { batch }) =>
            targets.as_slice() == [0] && batch.amount == amount && batch.losers == RecipientRef::Controller
                && batch.gain == crate::artifacts::recipient::CompanionGain::None,
        _ => false,
    }
}

pub fn is_shuffle_owner_draw_body(
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> bool {
    matches!(targets, [TargetRequirement::Object { predicate }]
        if predicate.zones == [Zone::Battlefield] && predicate.types_none == [CardType::Land])
        && matches!(instructions, [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::DrawFor { amount: 2, recipient: RecipientRef::TargetOwner { slot: 0 } }
        ])
}

pub fn is_retained_draw_body(
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> bool {
    matches!(targets, [TargetRequirement::Object { predicate }]
        if predicate.zones == [Zone::Battlefield] && predicate.types_none == [CardType::Land])
        && matches!(
            instructions,
            [
                Operation::Exile { target: 0 },
                Operation::DrawFor {
                    amount: 1,
                    recipient: RecipientRef::TargetController { slot: 0 }
                }
            ]
        )
}

pub fn is_creature_exile_body(operation: &Operation) -> bool {
    let Operation::Sequence { body } = operation else {
        return false;
    };
    matches!(body.as_slice(), [
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature},
            then_body, else_body,
        },
    ] if else_body.is_empty() && matches!(then_body.as_slice(), [
        Operation::AddSourceCounters {kind: crate::artifacts::CounterKind::PlusOnePlusOne, count:1},
        Operation::GainLife {amount: 1},
    ]))
}

pub fn graveyard_creature_life_or_draw(operation: &Operation) -> bool {
    let Operation::Sequence { body } = operation else { return false };
    matches!(body.as_slice(), [
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {
                slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
            },
            then_body, else_body,
        },
    ] if then_body == &[Operation::GainLife { amount: 3 }]
        && else_body == &[Operation::Draw { amount: 1 }])
}

pub fn exact_food_token(
    definition: &crate::artifacts::CardDefinition,
    is_exact_ability_token_v6: impl Fn(&crate::artifacts::CardDefinition) -> bool,
) -> bool {
    definition.subtypes == ["food"] && is_exact_ability_token_v6(definition)
}

pub fn admitted_graveyard_creature_token(
    definition: &crate::artifacts::CardDefinition,
    is_exact_ability_token_v6: impl Fn(&crate::artifacts::CardDefinition) -> bool,
) -> bool {
    use crate::artifacts::{AbilityKind, CardType, ManaColor, ObjectPredicate};
    use crate::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};

    if definition.subtypes == ["food"] {
        return exact_food_token(definition, is_exact_ability_token_v6);
    }
    if definition.card_types != [CardType::Creature] {
        return false;
    }
    if definition.abilities.is_empty() {
        return true;
    }
    let [ability] = definition.abilities.as_slice() else { return false };
    if definition.subtypes != ["pest"] || definition.colors != [ManaColor::Black, ManaColor::Green]
        || definition.power != Some(1) || definition.toughness != Some(1)
        || definition.legendary || !definition.keywords.is_empty()
        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
        || ability.has_mode_shape() || ability.costs.is_some()
        || ability.instructions != [Operation::GainLife { amount: 1 }]
    {
        return false;
    }
    let AbilityKind::Triggered { event } = &ability.kind else { return false };
    matches!(event.subscriptions(), [subscription] if
        subscription.source == SourceRoster::Battlefield
        && subscription.cardinality == Cardinality::EachMember
        && subscription.limit.is_none() && subscription.intervening.is_none()
        && matches!(&subscription.timing, Timing::Zone {
            transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
            predicate, token: None, mana_value_at_most: None, equipped: None,
        } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))
}

pub fn graveyard_creature_exile_token(operation: &Operation) -> Option<&str> {
    let Operation::Sequence { body } = operation else {
        return None;
    };
    let [
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {
                slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
            },
            then_body, else_body,
        },
    ] = body.as_slice() else {
        return None;
    };
    match then_body.as_slice() {
        [Operation::CreateToken {
            token, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
        }] if else_body.is_empty() => Some(token.as_str()),
        _ => None,
    }
}

pub fn return_to_hand_draw_condition(
    operation: &Operation,
) -> Option<(u8, &crate::artifacts::instruction_path::ReturnToHandCheck)> {
    let Operation::Sequence { body } = operation else { return None };
    match body.as_slice() {
        [
            Operation::ReturnToHand { target },
            Operation::Conditional {
                condition: EffectCondition::ReturnToHandResult { slot, check },
                then_body,
                else_body,
            },
        ] if slot == target && *slot == 0
            && matches!(then_body.as_slice(), [Operation::Draw { amount: 1 }])
            && else_body.is_empty() => Some((*slot, check)),
        _ => None,
    }
}

pub fn is_departed_name_search(operation: &Operation) -> bool {
    matches!(operation, Operation::Sequence { body } if matches!(body.as_slice(), [
        Operation::Exile { target: 0 }, Operation::SearchDepartedNameAcrossZones { .. },
    ]))
}

pub fn prior_zone_permanent_condition_target(operation: &Operation) -> Option<u8> {
    let Operation::Sequence { body } = operation else {
        return None;
    };
    let [first, second, ..] = body.as_slice() else {
        return None;
    };
    let moved_slot = match first {
        Operation::Exile { target }
        | Operation::Destroy { target }
        | Operation::ReturnToHand { target }
        | Operation::ShuffleTargetIntoOwnerLibrary { target } => *target,
        _ => return None,
    };
    match second {
        Operation::Conditional {
            condition: EffectCondition::PriorZonePermanentCard { slot, .. },
            ..
        } if *slot == moved_slot => Some(moved_slot),
        _ => None,
    }
}

pub fn is_permanent_card_type(card_type: CardType) -> bool {
    // CR 110.4a: permanent types are artifact, battle, creature, enchantment,
    // land, and planeswalker. Kindred, instant, and sorcery are nonpermanent.
    matches!(
        card_type,
        CardType::Land
            | CardType::Creature
            | CardType::Artifact
            | CardType::Enchantment
            | CardType::Planeswalker
            | CardType::Battle
    )
}

pub fn is_bounded_own_graveyard_permanent_target(
    requirement: &TargetRequirement,
    maximum_mana_value: u32,
) -> bool {
    let TargetRequirement::OwnGraveyard {
        predicate,
        maximum_mana_value: Some(max),
    } = requirement
    else {
        return false;
    };
    if *max != maximum_mana_value || predicate.zones.as_slice() != [Zone::Graveyard] {
        return false;
    }
    if !predicate.types_any.is_empty() {
        predicate
            .types_any
            .iter()
            .copied()
            .all(is_permanent_card_type)
    } else if !predicate.types_all.is_empty() {
        predicate
            .types_all
            .iter()
            .copied()
            .all(is_permanent_card_type)
    } else {
        predicate.types_none.contains(&CardType::Instant)
            && predicate.types_none.contains(&CardType::Sorcery)
    }
}

pub fn admits_graveyard_exile_copies(
    ability: &crate::artifacts::AbilityDefinition,
    copies: crate::artifacts::instruction::GraveyardExileCopies,
) -> bool {
    use crate::artifacts::instruction::GraveyardExileCopies;
    use crate::artifacts::trigger::PlayerRelation;
    use crate::artifacts::{AbilityKind, ActivationAccess, ActivationResult};
    use np_game_types::turn::Step;
    use events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    match copies {
        GraveyardExileCopies::OneZombie => matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack),
        GraveyardExileCopies::OptionalDemon => matches!(&ability.kind, AbilityKind::Triggered { event }
            if event.subscriptions() == [
                Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                    timing: Timing::Step { step: Step::BeginningCombat,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false },
                }
            ]) && ability.costs.is_none(),
        GraveyardExileCopies::AnnouncedZombies => matches!(ability.kind, AbilityKind::Spell)
            && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 2),
    }
}

pub fn is_graveyard_clue_trigger(
    event: &crate::artifacts::TriggerEvent,
) -> bool {
    use crate::artifacts::{ObjectPredicate, TriggerEvent};
    use events::{AttackSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let subscription = |timing| Subscription {
        source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    };
    matches!(event, TriggerEvent::Subscriptions(subs) if subs.as_slice() == [
        subscription(Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            token: None, mana_value_at_most: None, equipped: None }),
        subscription(Timing::Attack { subject: AttackSubject::Source }),
    ])
}
