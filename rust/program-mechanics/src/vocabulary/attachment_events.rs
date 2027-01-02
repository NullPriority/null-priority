//! Immutable attachment events program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::TriggerEvent;
use crate::event_spec::subscriptions::AttackSubject;
use crate::event_spec::subscriptions::PlayerAttackedAttacker;
use crate::event_spec::subscriptions::PlayerAttackedDefender;
use np_game_types::object::Zone;

pub fn attached_player_attacked(sub: &crate::event_spec::Subscription) -> bool {
    sub.source == crate::event_spec::SourceRoster::Battlefield
        && sub.cardinality == crate::event_spec::Cardinality::EachMember
        && sub.intervening.is_none() && sub.limit.is_none()
        && matches!(sub.timing, crate::event_spec::Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                attacker: PlayerAttackedAttacker::Any,
                defender: PlayerAttackedDefender::AttachedPlayer,
                min_attackers: 1,
                per_player: true,
            },
        })
}

pub fn attached_player_attack_reward(
    ability: &AbilityDefinition,
) -> Option<AttachedPlayerAttackReward> {
    use crate::artifacts::{ObjectPredicate, Operation, RecipientRef};
    if !matches!(&ability.kind, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub),
    } if attached_player_attacked(sub))
        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
        || ability.has_mode_shape() || ability.costs.is_some()
    {
        return None;
    }
    match ability.instructions.as_slice() {
        [Operation::Draw { amount: 1 },
            Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }] =>
            Some(AttachedPlayerAttackReward::Draw),
        [Operation::OfferOptionalPayment {
            payer: RecipientRef::AttackingPlayer,
            cost: crate::artifacts::instruction::OptionalPaymentCost::Discard { predicate, amount: 1 },
            mandatory: false,
            then_body,
            else_body,
        }] if *predicate == ObjectPredicate {
                zones: vec![Zone::Hand],
                known_to_actor: Some(true),
                ..ObjectPredicate::default()
            }
            && then_body.as_slice() == [Operation::DrawFor { amount: 1, recipient: RecipientRef::AttackingPlayer }]
            && else_body.is_empty() => Some(AttachedPlayerAttackReward::OptionalDiscardDraw),
        body if body == Operation::attached_player_attack_untap_body() =>
            Some(AttachedPlayerAttackReward::UntapNonland),
        _ => None,
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttachedPlayerAttackReward {
    Draw,
    UntapNonland,
    OptionalDiscardDraw,
}
