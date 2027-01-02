//! Binding an immutable fixed alternate price to a printed card and spell.

use super::{AlternativeCastCondition, CastMethod, CastPermission, FixedAlternatePayment};
use crate::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardType};

pub fn bound_fixed_alternate<'a>(
    definition: &'a CardDefinition,
    spell: &AbilityDefinition,
) -> Option<(&'a AlternativeCastCondition, &'a FixedAlternatePayment)> {
    if definition.token
        || definition.secondary_face.is_some()
        || definition.layout != crate::artifacts::CardLayout::Single
        || ![CardType::Instant, CardType::Sorcery]
            .iter()
            .any(|&ty| definition.has_type(ty))
        || !matches!(spell.kind, AbilityKind::Spell)
        || spell.costs.is_some()
        || !definition
            .spell_ability()
            .is_some_and(|printed| printed.id == spell.id)
    {
        return None;
    }
    let mut permissions = definition
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::CastPermission { permission }
                if permission.cast_method() == Some(CastMethod::AlternativeFixedMana) =>
            {
                Some(permission)
            }
            _ => None,
        });
    let CastPermission::AlternativeFixedPayment { condition, payment } = permissions.next()? else {
        return None;
    };
    (permissions.next().is_none() && payment.validate(condition).is_ok())
        .then_some((condition, payment))
}
