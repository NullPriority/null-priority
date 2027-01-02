use super::{SlotRepresentation, SourceSlot};
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ArtifactError, CardDefinition, CardLayout, CardType,
    CastPermission, fingerprint,
};
use serde_json::Value;
use std::collections::BTreeMap;

fn trigger(ability: &AbilityDefinition) -> Option<u8> {
    let AbilityKind::CastPermission {
        permission: CastPermission::Miracle { x_units, .. },
    } = ability.kind
    else {
        return None;
    };
    (x_units <= 1
        && ability.has_no_extras()
        && !ability.has_mode_shape()
        && ability.target_groups.is_empty()
        && ability.targets.is_empty()
        && ability.instructions.is_empty())
    .then_some(x_units)
}

pub fn members<'a>(
    card: &'a CardDefinition,
    reveal: &str,
    face: &str,
    line: u32,
    version: u16,
) -> Option<(&'a AbilityDefinition, &'a AbilityDefinition)> {
    if version != 6
        || card.token
        || card.layout != CardLayout::Single
        || card.secondary_face.is_some()
        || card.has_type(CardType::Land)
        || face != "front"
        || line == 0
        || reveal != format!("{}:static:{face}:n{line}", card.id)
        || card.abilities.iter().any(|ability| ability.id == reveal)
    {
        return None;
    }
    let mut miracles = card.abilities.iter().filter(|ability| {
        matches!(
            ability.kind,
            AbilityKind::CastPermission {
                permission: CastPermission::Miracle { .. }
            },
        )
    });
    let actual = miracles.next()?;
    let spell = card.spell_ability()?;
    let x_units = trigger(actual)?;
    if miracles.next().is_some()
        || actual.id != format!("{}:trigger:{face}:n{line}", card.id)
        || spell.id != format!("{}:spell:{face}", card.id)
        || !matches!(spell.kind, AbilityKind::Spell)
        || (x_units > 0) != spell.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
    {
        return None;
    }
    Some((actual, spell))
}

pub(crate) fn verify_slot(
    card: &CardDefinition,
    slots: &[SourceSlot],
    slot: &SourceSlot,
    by_id: &BTreeMap<&str, (&AbilityDefinition, &Value)>,
    version: u16,
) -> Result<(), ArtifactError> {
    let fail =
        || ArtifactError::new("Miracle reveal is not paired with its exact same-face paid trigger");
    let SlotRepresentation::MiracleAsDrawnReveal {
        trigger,
        trigger_wire_sha256,
        spell_wire_sha256,
    } = &slot.representation
    else {
        return Err(fail());
    };
    let line = slot.source_line.ok_or_else(fail)?;
    let (expected, spell) =
        members(card, &slot.key, &slot.face_id, line, version).ok_or_else(fail)?;
    let (_, raw_trigger) = by_id.get(expected.id.as_str()).ok_or_else(fail)?;
    let (_, raw_spell) = by_id.get(spell.id.as_str()).ok_or_else(fail)?;
    if *trigger != expected.id
        || fingerprint(raw_trigger, "")? != *trigger_wire_sha256
        || fingerprint(raw_spell, "")? != *spell_wire_sha256
        || !slots.iter().any(|source| {
            source.key == *trigger
                && source.face_id == slot.face_id
                && source.source_line == Some(line)
                && matches!(&source.representation, SlotRepresentation::Ability {
                keywords, equip: false, scry: false, cycling: false, wire_sha256,
            } if keywords.is_empty() && wire_sha256 == trigger_wire_sha256)
        })
    {
        return Err(fail());
    }
    Ok(())
}

pub(crate) fn has_reveal_slot(ability: &AbilityDefinition, slots: &[SourceSlot]) -> bool {
    !matches!(
        ability.kind,
        AbilityKind::CastPermission {
            permission: CastPermission::Miracle { .. }
        }
    ) || slots
        .iter()
        .filter(|slot| {
            matches!(&slot.representation,
                SlotRepresentation::MiracleAsDrawnReveal { trigger, .. } if trigger == &ability.id
            )
        })
        .count()
        == 1
}
