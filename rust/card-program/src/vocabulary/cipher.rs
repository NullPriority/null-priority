//! Immutable cipher program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardDefinition;
use crate::artifacts::CardType;
use crate::artifacts::Operation;
use crate::artifacts::TriggerEvent;

pub fn cipher_trigger(definition: &CardDefinition) -> Option<&AbilityDefinition> {
    let mut triggers = definition.abilities.iter().filter(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::EncodedCombatDamage
            }
        )
    });
    let ability = triggers.next()?;
    (triggers.next().is_none()
        && matches!(
            ability.instructions.as_slice(),
            [Operation::CastEncodedCopy]
        )
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && ability.costs.is_none()
        && !ability.has_mode_shape())
    .then_some(ability)
}

pub fn valid_definition(card: &CardDefinition, version: u16) -> bool {
    let has_cipher = card.all_face_abilities().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::EncodedCombatDamage
            }
        ) || ability
            .instructions
            .iter()
            .any(|op| matches!(op, Operation::EncodeCipher | Operation::CastEncodedCopy))
    });
    if !has_cipher {
        return true;
    }
    let valid_spell = card.spell_ability().is_some_and(|spell| {
        !spell.has_mode_shape()
            && matches!(spell.instructions.last(), Some(Operation::EncodeCipher))
            && spell
                .instructions
                .iter()
                .filter(|op| matches!(op, Operation::EncodeCipher))
                .count()
                == 1
            && crate::vocabulary::child_cast::supports_declarations(spell)
            && !spell
                .instructions
                .iter()
                .any(|operation| matches!(operation, Operation::CastTargetedGraveyardSpell { .. }))
    });
    version >= 6
        && card.secondary_face.is_none()
        && !card.token
        && valid_spell
        && (card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery))
        && cipher_trigger(card).is_some()
}
