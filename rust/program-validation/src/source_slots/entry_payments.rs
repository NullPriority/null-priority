//! Validate entry results against the costs paid to cast the source spell.

use super::{AbilityDefinition, CardDefinition, CardType, KeywordCastPrice};

pub(crate) fn verifies_paid_entry_copy(
    ability: &AbilityDefinition,
    keyword: KeywordCastPrice,
    instance: &str,
) -> bool {
    use np_program_mechanics::artifacts::instruction::{CopySpecOrigin, TokenCopyException};
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use np_program_mechanics::artifacts::{AbilityKind, Operation, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing};
    matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(&sub.timing, Timing::PaidEntryCopyEntry { instance_id } if instance_id == instance))
        && !ability.has_mode_shape()
        && ability.costs.is_none()
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [Operation::CreateTokenCopy {
            target: 0, amount, recipient: None, tapped: false, attacking: false, cleanup: None,
            origin: CopySpecOrigin::Source, copy_exception, temporary_keywords, keyword_duration: None,
        }] if temporary_keywords.is_empty() && match keyword {
            KeywordCastPrice::Squad => *amount == AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount)
                && copy_exception.is_none(),
            KeywordCastPrice::Offspring => *amount == AmountExpr::Fixed(1)
                && copy_exception.as_ref() == Some(&TokenCopyException {
                    power: Some(1), toughness: Some(1), ..Default::default()
                }),
            KeywordCastPrice::Replicate => false,
        })
}

pub(crate) fn has_kicked_destruction_entry(card: &CardDefinition) -> bool {
    use np_program_mechanics::artifacts::recipient::{RecipientRef, RegenerationPolicy};
    use np_program_mechanics::artifacts::{AbilityKind, ControllerRelation, ObjectPredicate, Operation, TriggerEvent};
    use np_game_types::object::Zone;

    card.abilities.iter().any(|entry| {
        matches!(entry.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
            && entry.targets.is_empty() && entry.target_groups.is_empty()
            && entry.costs.is_none() && !entry.has_mode_shape()
            && matches!(entry.instructions.as_slice(), [Operation::DestructionBatch { batch }]
                if batch.regeneration == RegenerationPolicy::Allowed
                    && matches!(&batch.recipients, RecipientRef::BattlefieldExpandIfKicked { predicate }
                        if [(CardType::Land, false), (CardType::Creature, true)].into_iter().any(|(kind, exclude_source)|
                            *predicate == (ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![kind],
                                controller: ControllerRelation::ContextController,
                                exclude_source,
                                ..Default::default()
                            }))))
    })
}

pub(crate) fn has_bargained_role_entry(card: &CardDefinition, instance: &str) -> bool {
    use np_program_mechanics::artifacts::{
        AbilityKind, ControllerRelation, ObjectPredicate, Operation, TargetRequirement,
        TriggerEvent,
    };
    use np_program_mechanics::event_spec::{
        InterveningCondition, SourceRoster, SubjectRelation, Timing, ZoneTiming,
    };
    use np_game_types::object::Zone;

    card.abilities.iter().any(|entry| {
        matches!(&entry.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
            if subscription.source == SourceRoster::Battlefield
                && matches!(&subscription.timing, Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                })
                && matches!(&subscription.intervening,
                    Some(InterveningCondition::SourceEntryDeclaredCastCost { instance_ids })
                        if instance_ids.len() == 1 && instance_ids[0] == instance))
            && matches!(entry.targets.as_slice(), [TargetRequirement::Object { predicate }]
                if *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent, types_any: vec![CardType::Creature],
                    ..Default::default()
                }))
            && entry.target_groups.is_empty() && entry.costs.is_none() && !entry.has_mode_shape()
            && matches!(entry.instructions.as_slice(), [Operation::CreateAttachedRoleToken { target: 0, .. }])
    })
}

/// Kicker has two closed targeted arrival results whose source must be
/// represented by its own triggered-ability slot beside the payment.
pub fn is_kicked_targeted_entry_result(ability: &AbilityDefinition) -> bool {
    use np_program_mechanics::artifacts::entry::BasicLandType;
    use np_program_mechanics::artifacts::instruction::{
        ReanimateDelayedDeparture, ReanimateDeparture, ReanimateEndStep, ReanimateFollowup,
        ReanimateHasteDuration,
    };
    use np_program_mechanics::artifacts::{AbilityKind, ObjectPredicate, Operation, TargetRequirement, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    use np_program_mechanics::layer_spec::Duration;
    use np_game_types::object::Zone;

    if ability.costs.is_some() || ability.has_mode_shape() || !ability.target_groups.is_empty()
        || !matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::KickedEntry,
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        })
    {
        return false;
    }
    match (ability.targets.as_slice(), ability.instructions.as_slice()) {
        ([TargetRequirement::Object { predicate }], [Operation::SetTargetBasicLandType {
            target: 0, basic: BasicLandType::Island, duration: Duration::UntilSourceLeaves,
        }]) => *predicate == (ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
        }),
        ([TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(3) }],
            [Operation::ReanimateWithFollowup { target: 0, tapped: false, entry_counter: None, followup }]
        ) => *predicate == (ObjectPredicate {
            zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature], ..Default::default()
        }) && **followup == (ReanimateFollowup {
            delayed_departure: Some(ReanimateDelayedDeparture {
                departure: ReanimateDeparture::Sacrifice, end_step: ReanimateEndStep::Next,
                exile_on_leave: false,
            }),
            haste_duration: Some(ReanimateHasteDuration::ZoneObject),
            ..Default::default()
        }),
        _ => false,
    }
}
