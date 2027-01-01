//! Immutable siege program contracts.

use crate::artifacts::CardDefinition;
use crate::artifacts::CardType;
use crate::artifacts::CounterKind;
use np_game_types::object::Zone;

pub fn is_battle_card(definition: &CardDefinition) -> bool {
    definition.has_type(CardType::Battle)
}

pub fn is_siege_battle_card(definition: &CardDefinition) -> bool {
    is_battle_card(definition)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(SIEGE_SUBTYPE))
}

pub fn defeat_program(definition: &CardDefinition) -> Option<&crate::artifacts::AbilityDefinition> {
    use crate::artifacts::{AbilityKind, Operation, TriggerEvent};
    use crate::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing};

    if !is_siege_battle_card(definition) || definition.layout != crate::artifacts::CardLayout::Transform {
        return None;
    }
    let mut abilities = definition.abilities.iter().filter(|ability| {
        matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
            if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.intervening.is_none() && sub.limit.is_none()
            && matches!(&sub.timing, Timing::CounterRemoved {
                subject: SubjectRelation::Source, predicate, counter: Some(counter),
                last_only: true, exile_source: false,
                owner_only: false,
            } if counter == "defense" && *predicate == crate::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield], ..Default::default()
            }))
            && ability.targets.is_empty()
            && ability.target_groups.is_empty()
            && ability.costs.is_none()
            && !ability.has_mode_shape()
            && matches!(ability.instructions.as_slice(), [Operation::SiegeDefeatCast])
    });
    let first = abilities.next()?;
    abilities.next().is_none().then_some(first)
}

pub fn back_spell(definition: &CardDefinition) -> Option<&crate::artifacts::AbilityDefinition> {
    use crate::artifacts::{AbilityKind, EntryRule, entry::IntrinsicCounterType};

    defeat_program(definition)?;
    if !definition.abilities.iter().any(|ability| matches!(
        &ability.kind, AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
            counter: CounterKind::Defense, amount, required_type: Some(IntrinsicCounterType::Battle),
        }} if *amount > 0
    )) {
        return None;
    }
    let reverse = definition.secondary_face.as_ref()?;
    if reverse.mana_cost.is_some() || reverse.aura_enchant.is_some()
        || reverse.card_types.iter().any(|kind| matches!(
            kind, CardType::Land | CardType::Instant | CardType::Sorcery | CardType::Battle
        ))
    {
        return None;
    }
    let mut spells = reverse.abilities.iter().filter(|ability| matches!(ability.kind, AbilityKind::Spell));
    let spell = spells.next()?;
    (spells.next().is_none()
        && spell.has_empty_body()
        && spell.target_groups.is_empty()
        && spell.targets.is_empty()
        && spell.costs.is_none()
        && !spell.has_mode_shape()).then_some(spell)
}

pub const SIEGE_SUBTYPE: &str = "siege";
