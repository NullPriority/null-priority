//! Card-local attachment assembly over immutable attachment descriptors.

pub use np_program_targets::attachment::*;

use super::{CardType, ControllerRelation};

/// The Enchant creature ability created by the admitted fixed-mana Bestow route.
pub fn bestow_enchant(card: &super::CardDefinition) -> Option<AuraEnchant> {
    use super::{AbilityKind, CastPermission};

    // This native route supports the single-face permanent spell. Its only
    // additional target binding is the Enchant creature granted by Bestow.
    let spell = card.spell_ability()?;
    if card.secondary_face.is_some()
        || card.layout != super::CardLayout::Single
        || card.card_types.len() != 2
        || !card.has_type(CardType::Creature)
        || !card.has_type(CardType::Enchantment)
        || card.aura_enchant.is_some()
        || card.token
        || !spell.targets.is_empty()
        || !spell.target_groups.is_empty()
        || !spell.modes.is_empty()
        || !spell.instructions.is_empty()
        || spell.costs.is_some()
    {
        return None;
    }
    let mut bestow = card.abilities.iter().filter(|ability| matches!(
        ability.kind,
        AbilityKind::CastPermission { permission: CastPermission::Bestow { .. } }
    ));
    let permission = bestow.next()?;
    bestow.next().is_none().then(|| AuraEnchant {
        ability: permission.id.clone(),
        predicate: Some(creature_predicate(ControllerRelation::Any, false)),
        player: None,
    })
}
