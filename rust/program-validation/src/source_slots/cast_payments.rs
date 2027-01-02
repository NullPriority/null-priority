//! Exact resolving spell bodies that consume a separate printed price.

use np_program_mechanics::artifacts::instruction_path::EffectCondition;
use np_program_mechanics::artifacts::{AbilityKind, ObjectPredicate, Operation, TargetRequirement};
use super::{AbilityDefinition, CardDefinition, CardType};
use np_game_types::object::Zone;

pub(crate) fn has_mana_kicked_bounce_draw(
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

/// A kicker attached to a synthesized permanent spell is payable for this
/// exact cast result. Its target comes from the independently claimed trigger.
pub fn has_kicked_cast_land_exile(
    card: &np_program_mechanics::artifacts::CardDefinition,
) -> bool {
    use np_program_mechanics::artifacts::{AbilityKind, CardLayout, CardType, CostSpec, ObjectPredicate, Operation,
        TargetRequirement, TriggerEvent};
    use np_game_types::object::Zone;

    !card.token && card.layout == CardLayout::Single && card.has_type(CardType::Creature)
        && card.spell_ability().is_some_and(|spell|
            spell.costs.as_ref().is_some_and(|cost| cost.kicker.is_some()
                && *cost == (CostSpec { kicker: cost.kicker, ..Default::default() })))
        && {
            let mut witnesses = card.abilities.iter().filter(|ability|
                matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfKickedSpellCast }));
            witnesses.next().is_some_and(|ability| {
                ability.costs.is_none() && !ability.has_mode_shape() && ability.target_groups.is_empty()
                    && ability.instructions == [Operation::Exile { target: 0 }]
                    && matches!(ability.targets.as_slice(), [TargetRequirement::Object { predicate }]
                        if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Land], ..Default::default() }))
            }) && witnesses.next().is_none()
        }
}
