//! Tap subscription scope and exact authored shape predicates.

use super::Timing;
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TapManaScope {
    AnyTap,
    PaidForMana,
    PositivePaidMana,
    ExceptAttackDeclaration,
    CrewPayment,
    CrewOrSaddlePaymentInOwnMain,
}

pub fn is_exact_attachment_damage_subscription(sub: &super::Subscription) -> bool {
    use super::{Cardinality, SourceRoster, SubjectRelation};
    use crate::{CardType, ObjectPredicate};
    sub.source == SourceRoster::Battlefield
        && sub.cardinality == Cardinality::EachMember
        && sub.limit.is_none()
        && sub.intervening.is_none()
        && matches!(&sub.timing, Timing::Tap { subject: SubjectRelation::Any, predicate,
            becomes_tapped: true, mana_scope: TapManaScope::AnyTap,
        } if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            is_source_attached_object: Some(true), ..Default::default() }))
}
