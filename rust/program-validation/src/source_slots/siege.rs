//! Verify the intrinsic Siege trigger and its cast-only reverse spell together.

use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardLayout, CardType, CounterKind, EntryRule,
    entry::IntrinsicCounterType,
};
use np_program_mechanics::vocabulary::siege as siege_defeat;

pub fn source_members<'a>(
    card: &'a CardDefinition,
    primary_face: &str,
    version: u16,
) -> Option<(&'a AbilityDefinition, &'a AbilityDefinition, &'a AbilityDefinition, u32)> {
    if version != 6 || card.layout != CardLayout::Transform || card.token
        || card.card_types != [CardType::Battle] || card.subtypes != ["siege"]
        || card.mana_cost.is_none()
        || super::primary_slot_face(card, version).ok()? != primary_face
    {
        return None;
    }
    let reverse = card.secondary_face.as_ref()?;
    if reverse.face_id == primary_face || reverse.card_types.is_empty() {
        return None;
    }
    let spell = siege_defeat::back_spell(card)?;
    let trigger = siege_defeat::defeat_program(card)?;
    if spell.id != format!("{}:spell:{}", card.id, reverse.face_id)
        || trigger.id != format!("{}:trigger:{primary_face}:intrinsic-siege-defeat", card.id)
        || !super::empty_x_body(spell)
    {
        return None;
    }
    let mut defense_entries = card.abilities.iter().filter_map(|ability| {
        let AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
            counter: CounterKind::Defense, amount,
            required_type: Some(IntrinsicCounterType::Battle),
        }} = &ability.kind else { return None; };
        Some((ability, *amount))
    });
    let (defense, printed_defense) = defense_entries.next()?;
    (defense_entries.next().is_none()
        && defense.id == format!("{}:static:{primary_face}:intrinsic-entry-defense", card.id)
        && printed_defense > 0 && defense.costs.is_none() && super::empty_x_body(defense))
        .then_some((defense, trigger, spell, printed_defense))
}
