//! Exact resolving spell bodies that consume a separate printed price.

use super::super::instruction_path::EffectCondition;
use super::super::{AbilityKind, ObjectPredicate, Operation, TargetRequirement};
use super::{AbilityDefinition, CardDefinition, CardType};
use crate::game::state::Zone;

pub(super) fn has_mana_kicked_bounce_draw(
    card: &CardDefinition,
    spell: &AbilityDefinition,
) -> bool {
    matches!(
        card.card_types.as_slice(),
        [CardType::Instant | CardType::Sorcery]
    ) && matches!(spell.kind, AbilityKind::Spell)
        && !spell.has_mode_shape()
        && spell.target_groups.is_empty()
        && spell.targets
            == [TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_none: vec![CardType::Land],
                    ..Default::default()
                },
            }]
        && matches!(spell.instructions.as_slice(), [
            Operation::ReturnToHand { target: 0 },
            Operation::Conditional { condition: EffectCondition::PaidKicker, then_body, else_body },
        ] if then_body.as_slice() == [Operation::Draw { amount: 1 }] && else_body.is_empty())
}
