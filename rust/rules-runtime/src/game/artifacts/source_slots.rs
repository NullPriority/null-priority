//! Ingress proof that every stock-checked source ability has an admitted representation.

use super::derivative_address::DerivativeFace;
use super::validation::canonical_hex;
use super::{
    AbilityDefinition, ArtifactError, CapabilityProfile, CardDefinition, CardType, Keyword, Pack,
    fingerprint,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SourceSlotReceipt {
    schema_version: u16,
    stock_preflight_schema_version: u16,
    profile: CapabilityProfile,
    cards: Vec<CardSlots>,
    receipt_sha256: String,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct CardSlots {
    oracle_id: String,
    card_program_fingerprint: String,
    stock_preflight_program_fingerprint: String,
    implicit_permanent_spell: bool,
    slots: Vec<SourceSlot>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct SourceSlot {
    key: String,
    face_id: String,
    source_line: Option<u32>,
    representation: SlotRepresentation,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum SlotRepresentation {
    Ability {
        keywords: Vec<Keyword>,
        equip: bool,
        scry: bool,
        cycling: bool,
        wire_sha256: String,
    },
    PrintedKeywords {
        keywords: Vec<Keyword>,
        equip: bool,
    },
    AuraEnchant,
    CastCost {
        ability: String,
        price: super::ManaCost,
    },
    CyclingCatalog {
        ability: String,
    },
}

fn is_admitted_slot_face(face_id: &str, version: u16) -> bool {
    match DerivativeFace::parse(face_id) {
        Some(DerivativeFace::Front) => true,
        Some(_) => version >= 6,
        None => false,
    }
}

fn is_cycling_activation(definition: &AbilityDefinition) -> bool {
    matches!(
        &definition.kind,
        super::AbilityKind::Activated { activation }
            if activation.access == super::ActivationAccess::CyclingHand
    )
}

fn ability_has_scry(
    definition: &AbilityDefinition,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<bool, ArtifactError> {
    let mut matched = false;
    let bodies = std::iter::once(&definition.instructions)
        .chain(definition.modes.iter().map(|mode| &mode.instructions));
    for body in bodies {
        super::instruction_path::visit_instruction_paths(body, |_, operation| {
            matched |= matches!(
                operation,
                super::Operation::Library {
                    instruction: super::library::LibraryInstruction::Scry { count }
                } if *count > 0
            );
        })
        .map_err(invalid)?;
    }
    Ok(matched)
}

fn validate_slot_header<'a>(
    prefix: &str,
    slot: &'a SourceSlot,
    source_keys: &mut BTreeSet<&'a str>,
    version: u16,
) -> bool {
    slot.key
        .strip_prefix(prefix)
        .is_some_and(|key| !key.is_empty())
        && is_admitted_slot_face(&slot.face_id, version)
        && slot.source_line != Some(0)
        && source_keys.insert(slot.key.as_str())
}

impl CardSlots {
    fn verify(&self, card: &CardDefinition, wire: &Value, version: u16) -> Result<(), ArtifactError> {
        let invalid = |reason: &str| ArtifactError::new(format!("{}: {reason}", card.id));
        if self.oracle_id != card.id
            || self.card_program_fingerprint != card.source.card_program_fingerprint
            || !canonical_hex(&self.stock_preflight_program_fingerprint, 64)
        {
            return Err(invalid("source-slot card or checked program differs"));
        }
        let mut represented = BTreeSet::new();
        let mut source_keys = BTreeSet::new();
        let mut keywords = BTreeSet::new();
        let mut enchant = None;
        let mut equip = false;
        let mut kicker = None;
        let mut cycling_catalog = BTreeSet::new();
        let raw_abilities = wire["abilities"]
            .as_array()
            .ok_or_else(|| invalid("missing original native ability wire"))?;
        if wire["id"].as_str() != Some(card.id.as_str())
            || raw_abilities.len() != card.abilities.len()
            || raw_abilities
                .iter()
                .zip(&card.abilities)
                .any(|(raw, ability)| raw["id"].as_str() != Some(ability.id.as_str()))
        {
            return Err(invalid("original wire and typed ability positions differ"));
        }
        let by_id: BTreeMap<_, _> = card
            .abilities
            .iter()
            .zip(raw_abilities)
            .map(|(ability, raw)| (ability.id.as_str(), (ability, raw)))
            .collect();
        let prefix = format!("{}:", card.id);
        for slot in &self.slots {
            if !validate_slot_header(&prefix, slot, &mut source_keys, version) {
                return Err(invalid("invalid or duplicate stock source slot"));
            }
            match &slot.representation {
                SlotRepresentation::Ability {
                    keywords: values,
                    equip: slot_equip,
                    scry,
                    cycling,
                    wire_sha256,
                } => {
                    let (definition, raw) = by_id
                        .get(slot.key.as_str())
                        .ok_or_else(|| invalid("source slot lacks its exact native ability"))?;
                    // The issuer hashes this exact JSON. Typed serde may expand omitted defaults.
                    if fingerprint(raw, "")? != *wire_sha256 || *slot_equip {
                        return Err(invalid(
                            "native ability wire differs from its audited source slot",
                        ));
                    }
                    if *cycling != is_cycling_activation(definition) {
                        return Err(invalid(
                            "printed Cycling source slot differs from its admitted activation",
                        ));
                    }
                    if *scry && !ability_has_scry(definition, &invalid)? {
                        return Err(invalid(
                            "printed Scry source slot lacks its admitted instruction",
                        ));
                    }
                    represented.insert(slot.key.as_str());
                    keywords.extend(values);
                }
                SlotRepresentation::PrintedKeywords {
                    keywords: values,
                    equip: slot_equip,
                } => {
                    if values.is_empty() && !slot_equip {
                        return Err(invalid("empty printed keyword source slot"));
                    }
                    if *slot_equip && std::mem::replace(&mut equip, true) {
                        return Err(invalid("duplicate printed Equip source slot"));
                    }
                    keywords.extend(values);
                }
                SlotRepresentation::AuraEnchant => {
                    if enchant.replace(slot.key.as_str()).is_some() {
                        return Err(invalid("duplicate Enchant source slot"));
                    }
                }
                SlotRepresentation::CastCost { ability, price } => {
                    if kicker.replace(ability.as_str()).is_some()
                        || !by_id.get(ability.as_str()).is_some_and(|(definition, _)| {
                            matches!(definition.kind, super::AbilityKind::Spell)
                                && definition.costs.as_ref().and_then(|cost| cost.kicker)
                                    == Some(*price)
                        })
                    {
                        return Err(invalid("cast cost source lacks its linked resolving spell"));
                    }
                }
                SlotRepresentation::CyclingCatalog { ability } => {
                    if !cycling_catalog.insert(ability.as_str())
                        || !by_id
                            .get(ability.as_str())
                            .is_some_and(|(definition, _)| is_cycling_activation(definition))
                    {
                        return Err(invalid(
                            "Cycling catalog source lacks its linked hand activation",
                        ));
                    }
                }
            }
        }
        let implicit_spell = format!("{}:spell:front", card.id);
        if self.implicit_permanent_spell
            && ([CardType::Instant, CardType::Sorcery, CardType::Land]
                .into_iter()
                .any(|form| card.has_type(form))
                || represented.contains(implicit_spell.as_str())
                || !card.abilities.iter().any(|ability| {
                    ability.id == implicit_spell
                        && matches!(ability.kind, super::AbilityKind::Spell)
                        && ability.instructions.is_empty()
                        && ability.costs.as_ref().is_none_or(|cost| {
                            version >= 5
                                && kicker == Some(implicit_spell.as_str())
                                && cost.objects.is_empty()
                                && cost.x_units == 0
                                && cost.kicker.is_some()
                        })
                        && ability.modes.is_empty()
                }))
        {
            return Err(invalid("invalid synthesized permanent spell source slot"));
        }
        let abilities: BTreeSet<_> = card
            .abilities
            .iter()
            .filter_map(|ability| {
                (!self.implicit_permanent_spell || ability.id != implicit_spell)
                    .then_some(ability.id.as_str())
            })
            .collect();
        let actual_kicker = card
            .abilities
            .iter()
            .find(|definition| {
                definition
                    .costs
                    .as_ref()
                    .is_some_and(|cost| cost.kicker.is_some())
            })
            .map(|definition| definition.id.as_str());
        if abilities != represented
            || keywords != card.keywords.iter().collect()
            || enchant != card.aura_enchant.as_ref().map(|aura| aura.ability.as_str())
            || kicker != actual_kicker
            || equip != card.abilities.iter().any(super::validation::ordinary_equip)
        {
            return Err(invalid(
                "source slots do not cover the exact native abilities, Enchant or printed keywords",
            ));
        }
        Ok(())
    }
}

pub(super) fn verify(
    pack: &Pack,
    profile: CapabilityProfile,
    source_wire: Option<&Value>,
) -> Result<(), ArtifactError> {
    if pack.schema_version < 4 {
        if pack.source_slots.is_some() {
            return Err(ArtifactError::new(
                "Historical packs cannot carry a V4 source-slot receipt",
            ));
        }
        return Ok(());
    }
    let receipt = pack
        .source_slots
        .as_ref()
        .ok_or_else(|| ArtifactError::new("V4 pack lacks the fresh stock source-slot receipt"))?;
    let wire =
        source_wire.ok_or_else(|| ArtifactError::new("Missing verified original V4 wire"))?;
    let raw_cards = wire["cards"]
        .as_array()
        .ok_or_else(|| ArtifactError::new("Missing original V4 card rows"))?;
    if receipt.schema_version != 1
        || receipt.stock_preflight_schema_version != 3
        || receipt.profile != profile
        || receipt.cards.len() != pack.cards.len()
        || raw_cards.len() != pack.cards.len()
        || fingerprint(&wire["source_slots"], "receipt_sha256")? != receipt.receipt_sha256
    {
        return Err(ArtifactError::new(
            "Invalid or profile-mismatched V4 source-slot receipt",
        ));
    }
    for ((slot, card), raw) in receipt.cards.iter().zip(&pack.cards).zip(raw_cards) {
        slot.verify(card, raw, pack.schema_version)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_slot(key: &str, face_id: &str, source_line: Option<u32>) -> SourceSlot {
        SourceSlot {
            key: key.into(),
            face_id: face_id.into(),
            source_line,
            representation: SlotRepresentation::PrintedKeywords {
                keywords: vec![Keyword::Flying],
                equip: false,
            },
        }
    }

    #[test]
    fn slot_face_admission_gates_multiface_on_v6() {
        assert!(is_admitted_slot_face("front", 4));
        assert!(is_admitted_slot_face("front", 6));
        for face in ["back", "transform", "melded", "adventure"] {
            assert!(!is_admitted_slot_face(face, 5));
            assert!(is_admitted_slot_face(face, 6));
        }
        assert!(!is_admitted_slot_face("unknown", 6));
    }

    #[test]
    fn slot_header_rejects_duplicate_zero_line_and_bad_prefix() {
        let mut seen = BTreeSet::new();
        let valid = sample_slot("card:static:back:n1", "back", Some(1));
        assert!(!validate_slot_header("card:", &valid, &mut seen, 5));
        assert!(validate_slot_header("card:", &valid, &mut seen, 6));
        assert!(!validate_slot_header("card:", &valid, &mut seen, 6));

        let zero_line = sample_slot("card:static:front:n2", "front", Some(0));
        assert!(!validate_slot_header("card:", &zero_line, &mut seen, 6));

        let bad_prefix = sample_slot("other:static:front:n1", "front", Some(1));
        assert!(!validate_slot_header("card:", &bad_prefix, &mut seen, 6));
    }
}
