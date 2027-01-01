//! Validate entry results against the costs paid to cast the source spell.

use super::{AbilityDefinition, CardDefinition, CardType, KeywordCastPrice};

pub(super) fn verifies_paid_entry_copy(
    ability: &AbilityDefinition,
    keyword: KeywordCastPrice,
    instance: &str,
) -> bool {
    use super::super::instruction::{CopySpecOrigin, TokenCopyException};
    use super::super::quantity::{AmountExpr, BoundAmountRef};
    use super::super::{AbilityKind, Operation, TriggerEvent};
    use crate::game::events::{Cardinality, SourceRoster, Timing};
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

pub(super) fn has_kicked_destruction_entry(card: &CardDefinition) -> bool {
    use super::super::recipient::{RecipientRef, RegenerationPolicy};
    use super::super::{AbilityKind, ControllerRelation, ObjectPredicate, Operation, TriggerEvent};
    use crate::game::state::Zone;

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

pub(super) fn has_bargained_role_entry(card: &CardDefinition, instance: &str) -> bool {
    use super::super::{
        AbilityKind, ControllerRelation, ObjectPredicate, Operation, TargetRequirement,
        TriggerEvent,
    };
    use crate::game::events::{
        InterveningCondition, SourceRoster, SubjectRelation, Timing, ZoneTiming,
    };
    use crate::game::state::Zone;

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
