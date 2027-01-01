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
pub(crate) struct SourceSlotReceipt {
    schema_version: u16,
    stock_preflight_schema_version: u16,
    profile: CapabilityProfile,
    cards: Vec<CardSlots>,
    receipt_sha256: String,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CardSlots {
    oracle_id: String,
    card_program_fingerprint: String,
    stock_preflight_program_fingerprint: String,
    implicit_permanent_spell: bool,
    slots: Vec<SourceSlot>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SourceSlot {
    pub(crate) key: String,
    pub(crate) face_id: String,
    pub(crate) source_line: Option<u32>,
    pub(crate) representation: SlotRepresentation,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum SlotRepresentation {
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
        None => {
            version >= 6
                && super::registration::is_trimmed_no_control(face_id)
                && !face_id.contains(':')
        }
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

pub(crate) fn is_admitted_face(face_id: &str, schema_version: u16) -> bool {
    is_admitted_slot_face(face_id, schema_version)
}

pub(crate) fn is_cycling(definition: &AbilityDefinition) -> bool {
    is_cycling_activation(definition)
}

pub(crate) fn has_scry(definition: &AbilityDefinition) -> Result<bool, ArtifactError> {
    ability_has_scry(definition, &|reason| ArtifactError::new(reason.to_owned()))
}

pub(crate) fn ordinary_equip_flag(ability: &AbilityDefinition) -> bool {
    super::validation::ordinary_equip(ability)
}

pub(crate) fn build_card_slots(
    card: &CardDefinition,
    stock_preflight_program_fingerprint: String,
    implicit_permanent_spell: bool,
    slots: Vec<SourceSlot>,
    schema_version: u16,
) -> Result<CardSlots, ArtifactError> {
    let candidate = CardSlots {
        oracle_id: card.id.clone(),
        card_program_fingerprint: card.source.card_program_fingerprint.clone(),
        stock_preflight_program_fingerprint,
        implicit_permanent_spell,
        slots,
    };
    let raw_card =
        serde_json::to_value(card).map_err(|err| ArtifactError::new(format!("{}: {err}", card.id)))?;
    candidate.verify(card, &raw_card, schema_version)?;
    Ok(candidate)
}

pub(crate) fn build_receipt(
    profile: CapabilityProfile,
    cards: Vec<CardSlots>,
) -> Result<SourceSlotReceipt, ArtifactError> {
    let mut receipt = SourceSlotReceipt {
        schema_version: 1,
        stock_preflight_schema_version: 3,
        profile,
        cards,
        receipt_sha256: String::new(),
    };
    receipt.receipt_sha256 = fingerprint(&receipt, "receipt_sha256")?;
    Ok(receipt)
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
        for face in [
            "back",
            "transform",
            "melded",
            "adventure",
            "Strength of the Harvest",
            "Dorothea's Retribution",
        ] {
            assert!(!is_admitted_slot_face(face, 5));
            assert!(is_admitted_slot_face(face, 6));
        }
        for invalid in ["", " front", "back ", "a:b", "a\nb"] {
            assert!(!is_admitted_slot_face(invalid, 6));
        }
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

    fn hex64(digit: char) -> String {
        digit.to_string().repeat(64)
    }

    fn sample_provenance(id: &str) -> super::super::CardProvenance {
        super::super::CardProvenance {
            oracle_source_hash: hex64('a'),
            rulings_source_hash: hex64('b'),
            card_program_fingerprint: format!("{id:0>64}"),
            commander_legal: true,
        }
    }

    fn sample_card(
        id: &str,
        card_types: Vec<CardType>,
        keywords: Vec<Keyword>,
        abilities: Vec<AbilityDefinition>,
        aura_enchant: Option<super::super::AuraEnchant>,
    ) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: format!("Test {id}"),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords,
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant,
            abilities,
            source: sample_provenance(&"c".repeat(64)),
            saga_final_chapter: None,
        }
    }

    fn ability_wire_sha256(ability: &AbilityDefinition) -> String {
        fingerprint(&serde_json::to_value(ability).unwrap(), "").unwrap()
    }

    fn sample_pack(cards: Vec<CardDefinition>, receipt: SourceSlotReceipt) -> Pack {
        let profile = receipt.profile;
        Pack {
            schema_version: super::super::PACK_SCHEMA_VERSION,
            fingerprint: hex64('0'),
            provenance: super::super::PackProvenance {
                source_revision: "1".repeat(40),
                compiler_version: "oracle-ir-v1301".into(),
                card_program_schema_version: 2,
                profile: profile.name().into(),
                rules_source_sha256: hex64('2'),
                oracle_source_sha256: hex64('3'),
                rulings_source_sha256: hex64('4'),
                capability_registry_fingerprint: hex64('5'),
                capability_evidence_fingerprint: hex64('6'),
                authoring_inputs_sha256: Some(hex64('7')),
                producer_extension_sha256: Some(hex64('8')),
                profile_receipt: None,
            },
            cards,
            decks: Vec::new(),
            token_definitions: Vec::new(),
            emblems: Vec::new(),
            source_slots: Some(receipt),
            registered_decks: Vec::new(),
        }
    }

    fn scry_spell(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: super::super::AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![super::super::Operation::Library {
                instruction: super::super::library::LibraryInstruction::Scry { count: 1 },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn cycling_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: super::super::AbilityKind::Activated {
                activation: super::super::ActivationSpec {
                    access: super::super::ActivationAccess::CyclingHand,
                    timing: super::super::ActivationTiming::Priority,
                    cost: super::super::ActivationCost {
                        mana: super::super::ManaCost {
                            generic: 2,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: super::super::ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: super::super::ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn ordinary_equip_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: id.into(),
            kind: super::super::AbilityKind::Activated {
                activation: super::super::ActivationSpec {
                    access: super::super::ActivationAccess::BattlefieldController,
                    timing: super::super::ActivationTiming::Sorcery,
                    cost: super::super::ActivationCost {
                        mana: super::super::ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: super::super::ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: super::super::ActivationRequirements::default(),
                },
            },
            targets: vec![super::super::TargetRequirement::Object {
                predicate: super::super::ObjectPredicate {
                    zones: vec![crate::game::state::Zone::Battlefield],
                    controller: super::super::ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..super::super::ObjectPredicate::default()
                },
            }],
            instructions: vec![super::super::Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn build_receipt_and_verify_round_trip_vanilla_and_scry_and_cycling() {
        let vanilla = sample_card(
            "00000000-0000-0000-0000-000000000001",
            vec![CardType::Creature],
            vec![Keyword::Flying],
            Vec::new(),
            None,
        );
        let vanilla_slots = build_card_slots(
            &vanilla,
            hex64('d'),
            false,
            vec![SourceSlot {
                key: format!("{}:static:front:n1", vanilla.id),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::PrintedKeywords {
                    keywords: vec![Keyword::Flying],
                    equip: false,
                },
            }],
            super::super::PACK_SCHEMA_VERSION,
        )
        .unwrap();

        let scry_id = "00000000-0000-0000-0000-000000000002:spell:front";
        let scry_ab = scry_spell(scry_id);
        assert!(has_scry(&scry_ab).unwrap());
        let scry_card = sample_card(
            "00000000-0000-0000-0000-000000000002",
            vec![CardType::Sorcery],
            Vec::new(),
            vec![scry_ab.clone()],
            None,
        );
        let scry_slots = build_card_slots(
            &scry_card,
            hex64('e'),
            false,
            vec![SourceSlot {
                key: scry_id.into(),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::Ability {
                    keywords: Vec::new(),
                    equip: false,
                    scry: true,
                    cycling: false,
                    wire_sha256: ability_wire_sha256(&scry_ab),
                },
            }],
            super::super::PACK_SCHEMA_VERSION,
        )
        .unwrap();

        let cyc_id = "00000000-0000-0000-0000-000000000003:activated:front:n1";
        let cyc_ab = cycling_ability(cyc_id);
        assert!(is_cycling(&cyc_ab));
        let cyc_card = sample_card(
            "00000000-0000-0000-0000-000000000003",
            vec![CardType::Instant],
            Vec::new(),
            vec![cyc_ab.clone()],
            None,
        );
        let cyc_slots = build_card_slots(
            &cyc_card,
            hex64('f'),
            false,
            vec![SourceSlot {
                key: cyc_id.into(),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::Ability {
                    keywords: Vec::new(),
                    equip: false,
                    scry: false,
                    cycling: true,
                    wire_sha256: ability_wire_sha256(&cyc_ab),
                },
            }],
            super::super::PACK_SCHEMA_VERSION,
        )
        .unwrap();

        let cards = vec![vanilla, scry_card, cyc_card];
        let receipt = build_receipt(
            CapabilityProfile::CommanderReview,
            vec![vanilla_slots, scry_slots, cyc_slots],
        )
        .unwrap();
        let pack = sample_pack(cards, receipt);
        let wire = serde_json::to_value(&pack).unwrap();
        verify(&pack, CapabilityProfile::CommanderReview, Some(&wire)).unwrap();
    }

    #[test]
    fn build_card_slots_rejects_zero_source_line_bad_face_and_keyword_mismatch() {
        let card = sample_card(
            "00000000-0000-0000-0000-000000000010",
            vec![CardType::Creature],
            vec![Keyword::Flying],
            Vec::new(),
            None,
        );
        let zero_line = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![sample_slot(
                &format!("{}:static:front:n1", card.id),
                "front",
                Some(0),
            )],
            super::super::PACK_SCHEMA_VERSION,
        );
        assert!(zero_line.is_err());

        let bad_face_v5 = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![sample_slot(
                &format!("{}:static:front:n1", card.id),
                "unknown",
                Some(1),
            )],
            5,
        );
        assert!(bad_face_v5.is_err());

        let bad_face_v6 = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![sample_slot(
                &format!("{}:static:front:n1", card.id),
                "bad:face",
                Some(1),
            )],
            super::super::PACK_SCHEMA_VERSION,
        );
        assert!(bad_face_v6.is_err());

        let kw_mismatch = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![SourceSlot {
                key: format!("{}:static:front:n1", card.id),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::PrintedKeywords {
                    keywords: vec![Keyword::Trample],
                    equip: false,
                },
            }],
            super::super::PACK_SCHEMA_VERSION,
        );
        assert!(kw_mismatch.is_err());
    }

    #[test]
    fn build_card_slots_rejects_missing_or_foreign_ability_wire_sha256() {
        let id = "00000000-0000-0000-0000-000000000020";
        let ab_id = format!("{id}:spell:front");
        let ab = scry_spell(&ab_id);
        let card = sample_card(id, vec![CardType::Sorcery], Vec::new(), vec![ab], None);

        let missing = build_card_slots(
            &card,
            hex64('d'),
            false,
            Vec::new(),
            super::super::PACK_SCHEMA_VERSION,
        );
        assert!(missing.is_err());

        let foreign_sha = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![SourceSlot {
                key: ab_id,
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::Ability {
                    keywords: Vec::new(),
                    equip: false,
                    scry: true,
                    cycling: false,
                    wire_sha256: hex64('9'),
                },
            }],
            super::super::PACK_SCHEMA_VERSION,
        );
        assert!(foreign_sha.is_err());
    }

    #[test]
    fn build_card_slots_accepts_implicit_permanent_spell_and_aura_enchant() {
        let id = "00000000-0000-0000-0000-000000000030";
        let implicit_spell = AbilityDefinition {
            id: format!("{id}:spell:front"),
            kind: super::super::AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let enchant_key = format!("{id}:static:front:n1");
        let card = sample_card(
            id,
            vec![CardType::Enchantment],
            Vec::new(),
            vec![implicit_spell],
            Some(super::super::AuraEnchant {
                ability: enchant_key.clone(),
                predicate: None,
                player: Some(super::super::attachment::PlayerEnchant::Any),
            }),
        );
        let slots = build_card_slots(
            &card,
            hex64('d'),
            true,
            vec![SourceSlot {
                key: enchant_key,
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::AuraEnchant,
            }],
            super::super::PACK_SCHEMA_VERSION,
        )
        .unwrap();
        assert!(slots.implicit_permanent_spell);
    }

    #[test]
    fn build_card_slots_accepts_ordinary_equip_keyword_slot() {
        let id = "00000000-0000-0000-0000-000000000040";
        let ab_id = format!("{id}:activated:front:n1");
        let equip_ab = ordinary_equip_ability(&ab_id);
        assert!(ordinary_equip_flag(&equip_ab));
        let card = sample_card(
            id,
            vec![CardType::Artifact],
            Vec::new(),
            vec![equip_ab.clone()],
            None,
        );
        let slots = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![
                SourceSlot {
                    key: ab_id,
                    face_id: "front".into(),
                    source_line: Some(1),
                    representation: SlotRepresentation::Ability {
                        keywords: Vec::new(),
                        equip: false,
                        scry: false,
                        cycling: false,
                        wire_sha256: ability_wire_sha256(&equip_ab),
                    },
                },
                SourceSlot {
                    key: format!("{id}:static:front:n2"),
                    face_id: "front".into(),
                    source_line: Some(2),
                    representation: SlotRepresentation::PrintedKeywords {
                        keywords: Vec::new(),
                        equip: true,
                    },
                },
            ],
            super::super::PACK_SCHEMA_VERSION,
        )
        .unwrap();
        assert_eq!(slots.slots.len(), 2);
    }
}
