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
    /// One authored cast-X entry rule and its unprinted front spell shell.
    PrintedXEntry {
        printed_mana: super::ManaCost,
        x_units: u16,
        wire_sha256: String,
        spell_wire_sha256: String,
    },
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
    /// A printed trigger that executes on the sole token created by the parent.
    TokenGrantedTrigger {
        parent: String,
        token: String,
        amount: i32,
        wire_sha256: String,
    },
    SpellGrantedTrigger {
        parent: String,
        wire_sha256: String,
    },
    CastCost {
        ability: String,
        price: super::ManaCost,
    },
    DerivedStat {
        power_sha256: Option<String>,
        toughness_sha256: Option<String>,
    },
    TappedColorEntry {
        tapped_sha256: String,
        color_sha256: String,
        excluded: Option<super::ManaColor>,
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

/// Mirror the validated printed order, never the order of findings or native keys.
/// Named faces retain their exact source IDs. Legacy positional IDs form a
/// separate pair and cannot be mixed with a named secondary identity.
pub(crate) fn primary_slot_face(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<&str, ArtifactError> {
    let invalid = || ArtifactError::new(format!("{}: inconsistent source-slot faces", card.id));
    let Some(secondary) = card.secondary_face.as_ref() else {
        return if card.layout == super::CardLayout::Single {
            Ok("front")
        } else {
            Err(invalid())
        };
    };
    if schema_version < 6 || card.layout == super::CardLayout::Single {
        return Err(invalid());
    }
    if secondary.face_id == "back" {
        // Legacy definitions may store the primary name alone.
        if !super::registration::is_trimmed_no_control(&secondary.name)
            || card.name.split_once(" // ").is_some_and(|(front, back)| {
                front.is_empty() || front == back || back != secondary.name || back.contains(" // ")
            })
        {
            return Err(invalid());
        }
        return Ok("front");
    }
    let (front, back) = card.name.split_once(" // ").ok_or_else(invalid)?;
    if front == back
        || back.contains(" // ")
        || secondary.face_id != back
        || secondary.name != back
        || !is_admitted_slot_face(front, schema_version)
        || !is_admitted_slot_face(back, schema_version)
        || DerivativeFace::parse(front).is_some()
        || DerivativeFace::parse(back).is_some()
    {
        return Err(invalid());
    }
    // Named spell faces use the face ID as the whole spell suffix. The
    // projected finding and its wire could otherwise agree on a swapped ID.
    if matches!(card.layout, super::CardLayout::Adventure | super::CardLayout::Split) {
        for (face, types, abilities) in [
            (front, &card.card_types, &card.abilities),
            (back, &secondary.card_types, &secondary.abilities),
        ] {
            let spell_form = types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
            if spell_form != (face == back || card.layout == super::CardLayout::Split) {
                return Err(invalid());
            }
            let mut spells = abilities.iter().filter(|ability| {
                matches!(ability.kind, super::AbilityKind::Spell)
            });
            let spell = spells.next().ok_or_else(invalid)?;
            if spells.next().is_some()
                || spell.id != format!("{}:spell:{face}", card.id)
                || spell.has_empty_body() == spell_form
            {
                return Err(invalid());
            }
        }
    }
    Ok(front)
}

/// Only the primary permanent's ordinary empty spell may be implicit.
/// CardSlots::verify checks its body, kind, costs and exact coverage.
pub(crate) fn implicit_spell_id(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<String, ArtifactError> {
    let face = primary_slot_face(card, schema_version)?;
    Ok(format!("{}:spell:{face}", card.id))
}

/// Only the two reviewed flat scheduled spell forms synthesize a native
/// sibling. The generated key is checked against the actual instruction
/// position, and both independent wire hashes remain mandatory.
fn verify_scheduled_spell(
    spell: &AbilityDefinition,
    companion: &AbilityDefinition,
) -> bool {
    use super::instruction::{
        CastPermissionGrant, DelayedScheduleTiming, NextCastSpellScope, StackCopySource,
        StackCopyTargetMode, TemporaryCastTimingScope,
    };
    use super::{AbilityKind, Operation, TriggerEvent};
    let [prelude, Operation::ScheduleDelayedTrigger {
        timing, ability_id, bind_source: false, object_binding: None,
    }] = spell.instructions.as_slice() else { return false };
    if !matches!(spell.kind, AbilityKind::Spell) || spell.has_mode_shape()
        || ability_id != &companion.id || *ability_id != format!("{}:delayed:1", spell.id)
        || !matches!(companion.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        || companion.costs.is_some() || companion.has_mode_shape()
        || !companion.targets.is_empty() || !companion.target_groups.is_empty()
    {
        return false;
    }
    match (prelude, timing) {
        (Operation::ModifyTargetDynamic { target: 0, .. }, DelayedScheduleTiming::NextAnyUpkeep) =>
            matches!(companion.instructions.as_slice(), [Operation::Draw { amount: 1 }]),
        (Operation::GrantCastPermission { grant: CastPermissionGrant::TemporaryTiming {
            scope: TemporaryCastTimingScope::SorcerySpells, until_controller_next_turn: false,
        } }, DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
        }) => companion.instructions.len() == 2 && companion.instructions.iter().all(|op| matches!(
            op, Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
            }
        )),
        _ => false,
    }
}

fn granted_spell_trigger(spell: &AbilityDefinition) -> Option<&super::GrantedAbility> {
    use super::{AbilityKind, GrantedAbility, LibraryInstruction, Operation, TriggerEvent};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let [Operation::ModifyTarget { target: 0, modifier, condition: None }] =
        spell.instructions.as_slice() else { return None };
    let [grant @ GrantedAbility::Triggered { ability_id, event, body: Some(body), .. }] =
        modifier.granted_abilities.as_slice() else { return None };
    (matches!(spell.kind, AbilityKind::Spell)
        && !spell.has_mode_shape() && spell.targets.len() == 1
        && event == "creature.dies.self" && body.id == *ability_id
        && ability_id.starts_with("trigger:front:") && ability_id.ends_with(":granted")
        && body.targets.is_empty() && body.target_groups.is_empty()
        && !body.has_mode_shape() && body.costs.is_none()
        && matches!(&body.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone { transition: ZoneTiming::Dies, subject: SubjectRelation::Source, .. },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            })
        })
        && matches!(body.instructions.as_slice(), [Operation::Library {
            instruction: LibraryInstruction::RevealUntil {
                selection: super::RevealUntilSelection::Matching, stop_count: 1, stop_count_expr: None,
                selected_destination: super::RevealUntilSelectedDestination::Battlefield,
                entry_tapped: false, remainder_destination: super::LibraryRestDestination::Bottom,
                remainder_order: super::RemainderOrder::Random, ..
            }
        }])
    ).then_some(grant)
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

/// Bind the printed Equip marker to the same face as its sole native owner.
/// Catalog activations carry their one-based line in the canonical key, while
/// older explicit activated slots may use a separate source line.
fn equip_slot_matches(
    card: &CardDefinition, slots: &[SourceSlot], printed: &SourceSlot,
) -> bool {
    let mut owners = card.abilities.iter().filter(|ab| super::validation::ordinary_equip(ab));
    let Some(owner) = owners.next() else { return false };
    if owners.next().is_some() || !card.has_type(CardType::Artifact) {
        return false;
    }
    let Some(native) = slots.iter().find(|slot| slot.key == owner.id) else { return false };
    if native.face_id != printed.face_id
        || !matches!(native.representation, SlotRepresentation::Ability { equip: false, .. })
    {
        return false;
    }
    if owner.id.starts_with(&format!("{}:catalog:", card.id)) {
        let Some(line) = printed.source_line else { return false };
        return printed.face_id == "front"
            && printed.key == format!("{}:static:front:n{line}", card.id)
            && owner.id == format!("{}:catalog:front:ability:ab{line}", card.id)
            && native.source_line.is_none()
            && card.subtypes.iter().any(|ty| ty.eq_ignore_ascii_case("equipment"))
            && owner.costs.is_none() && owner.target_groups.is_empty() && !owner.has_mode_shape();
    }
    true
}

fn validate_slot_header<'a>(
    prefix: &str,
    slot: &'a SourceSlot,
    source_keys: &mut BTreeSet<&'a str>,
    version: u16,
) -> bool {
    slot.key
        .strip_prefix(prefix)
        .is_some_and(|key| {
            if let Some(activation) = key.strip_prefix("ability:")
                && let Some((local, owner)) = activation.split_once(":face:")
            {
                // Only a colliding catalog suffix is qualified. A bare abN
                // may belong to either face, so its owner comes from the
                // face-local native inventory, never from slot order.
                return version == 6 && owner == slot.face_id
                    && local.strip_prefix("ab").is_some_and(|digits| {
                        !digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit())
                    })
                    && matches!(&slot.representation, SlotRepresentation::Ability { .. });
            }
            !key.is_empty()
        })
        && is_admitted_slot_face(&slot.face_id, version)
        && slot.source_line != Some(0)
        && source_keys.insert(slot.key.as_str())
}

fn empty_x_body(ability: &AbilityDefinition) -> bool {
    ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && ability.instructions.is_empty()
        && ability.modes.is_empty()
        && ability.mode_count.is_none()
        && ability.min_modes.is_none()
        && ability.max_modes.is_none()
        && !ability.allow_repeat_modes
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
        let mut printed_x = None;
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
        let primary_face = primary_slot_face(card, version)?;
        let secondary = card.secondary_face.as_ref();
        let mut secondary_keywords = BTreeSet::new();
        let mut secondary_by_id = BTreeMap::new();
        if by_id.len() != card.abilities.len() {
            return Err(invalid("duplicate native primary ability id"));
        }
        if let Some(face) = secondary {
            let raw_face = &wire["secondary_face"];
            let raw = raw_face["abilities"].as_array()
                .ok_or_else(|| invalid("missing original secondary ability wire"))?;
            if version < 6 || raw_face["face_id"].as_str() != Some(face.face_id.as_str())
                || raw_face["name"].as_str() != Some(face.name.as_str())
                || raw.len() != face.abilities.len()
            {
                return Err(invalid("original secondary face differs from its typed definition"));
            }
            for (ability, wire_ability) in face.abilities.iter().zip(raw) {
                let id = ability.id.as_str();
                if wire_ability["id"].as_str() != Some(id) || by_id.contains_key(id)
                    || secondary_by_id.insert(id, (ability, wire_ability)).is_some()
                {
                    return Err(invalid("secondary ability id is misplaced or duplicated"));
                }
            }
        } else if !wire["secondary_face"].is_null() {
            return Err(invalid("unexpected secondary face wire"));
        }
        let prefix = format!("{}:", card.id);
        for slot in self.slots.iter().filter(|slot| slot.key.ends_with(":attached-goad")) {
            if !valid_attached_goad_pair(card, &self.slots, slot, version) {
                return Err(invalid("attached goad differs from its source modifier"));
            }
        }
        for slot in &self.slots {
            if !validate_slot_header(&prefix, slot, &mut source_keys, version) {
                return Err(invalid("invalid or duplicate stock source slot"));
            }
            let on_secondary = secondary.is_some_and(|face| slot.face_id == face.face_id);
            if !on_secondary && slot.face_id != primary_face {
                return Err(invalid("source slot names a foreign face"));
            }
            if on_secondary && !matches!(&slot.representation,
                SlotRepresentation::Ability { .. }
                    | SlotRepresentation::TokenGrantedTrigger { .. }
                    | SlotRepresentation::PrintedKeywords { equip: false, .. })
            {
                return Err(invalid("unsupported secondary source representation"));
            }
            let keywords = if on_secondary { &mut secondary_keywords } else { &mut keywords };
            match &slot.representation {
                SlotRepresentation::PrintedXEntry {
                    printed_mana, x_units, wire_sha256, spell_wire_sha256,
                } => {
                    use super::quantity::{AmountExpr, BoundAmountRef};
                    let line = slot.source_line.ok_or_else(|| invalid("printed X entry lacks a source line"))?;
                    let spell_id = format!("{}:spell:front", card.id);
                    let (entry, raw_entry) = by_id.get(slot.key.as_str())
                        .ok_or_else(|| invalid("printed X entry lacks its exact ability"))?;
                    let (spell, raw_spell) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("printed X entry lacks its synthesized spell"))?;
                    if version < 6 || !self.implicit_permanent_spell || printed_x.is_some()
                        || card.token || card.layout != super::CardLayout::Single
                        || card.secondary_face.is_some() || card.aura_enchant.is_some()
                        || slot.face_id != "front" || slot.key != format!("{}:static:front:n{line}", card.id)
                        || card.mana_cost != Some(*printed_mana) || *x_units == 0
                        || !matches!(&entry.kind, super::AbilityKind::Entry {
                            rule: super::EntryRule::DynamicCounters {
                                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                                coefficient: 1, offset: 0, ..
                            }
                        })
                        || entry.costs.is_some() || !empty_x_body(entry)
                        || !matches!(&spell.kind, super::AbilityKind::Spell) || !empty_x_body(spell)
                        || spell.costs.as_ref() != Some(&super::CostSpec {
                            x_units: *x_units,
                            ..super::CostSpec::default()
                        })
                        || fingerprint(raw_entry, "")? != *wire_sha256
                        || fingerprint(raw_spell, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("printed X entry or synthesized spell differs from source"));
                    }
                    printed_x = Some(*x_units);
                    represented.insert(slot.key.as_str());
                }
                SlotRepresentation::Ability {
                    keywords: values,
                    equip: slot_equip,
                    scry,
                    cycling,
                    wire_sha256,
                } => {
                    let owned = if on_secondary { &secondary_by_id } else { &by_id };
                    let (definition, raw) = owned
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
                    if secondary.is_some() && !slot.key.starts_with(
                        &format!("{}:static:{}:", card.id, slot.face_id))
                    {
                        return Err(invalid("printed keywords lost their owning face"));
                    }
                    if values.is_empty() && !slot_equip {
                        return Err(invalid("empty printed keyword source slot"));
                    }
                    if *slot_equip && !equip_slot_matches(card, &self.slots, slot) {
                        return Err(invalid("printed Equip slot differs from its native activation"));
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
                SlotRepresentation::TokenGrantedTrigger { parent, token, amount, wire_sha256 } => {
                    let Some(line) = slot.source_line else {
                        return Err(invalid("token trigger lacks its creator's source line"));
                    };
                    let Some((creator, _)) = secondary_by_id.get(parent.as_str()) else {
                        return Err(invalid("token trigger lacks its face-local creator"));
                    };
                    if version != 6 || !on_secondary || card.token
                        || slot.key != format!("{}:trigger:{}:n{line}:granted:token:1", card.id, slot.face_id)
                        || by_id.contains_key(slot.key.as_str()) || secondary_by_id.contains_key(slot.key.as_str())
                        || !matches!(amount, 1 | 2 | 4) || !canonical_hex(wire_sha256, 64)
                        || !matches!(creator.kind, super::AbilityKind::Activated { .. })
                        || !matches!(creator.instructions.as_slice(),
                            [super::Operation::CreateToken { token: id, count: 1, .. }] if id == token)
                        || !self.slots.iter().any(|other| other.key == *parent
                            && other.face_id == slot.face_id && other.source_line == slot.source_line
                            && matches!(other.representation, SlotRepresentation::Ability { .. }))
                    {
                        return Err(invalid("token trigger differs from its exact activation source"));
                    }
                }
                SlotRepresentation::SpellGrantedTrigger { parent, wire_sha256 } => {
                    let (spell, raw) = by_id.get(parent.as_str())
                        .ok_or_else(|| invalid("granted trigger lacks its parent spell"))?;
                    let Some(super::GrantedAbility::Triggered { ability_id, .. }) =
                        granted_spell_trigger(spell) else {
                        return Err(invalid("granted trigger lacks its embedded executable body"));
                    };
                    let fragment = raw.pointer("/instructions/0/modifier/granted_abilities/0")
                        .ok_or_else(|| invalid("missing original granted trigger wire"))?;
                    if version != 6 || slot.face_id != "front" || slot.source_line.is_none()
                        || *parent != format!("{}:spell:front", card.id)
                        || slot.key != format!("{}:{ability_id}", card.id)
                        || by_id.contains_key(slot.key.as_str())
                        || !self.slots.iter().any(|s| s.key == *parent && s.face_id == slot.face_id
                            && s.source_line == slot.source_line
                            && matches!(s.representation, SlotRepresentation::Ability { .. }))
                        || fingerprint(fragment, "")? != *wire_sha256
                    {
                        return Err(invalid("granted source differs from its exact spell fragment"));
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
                SlotRepresentation::DerivedStat { .. }
                | SlotRepresentation::TappedColorEntry { .. } => {
                    use super::{AbilityKind, EffectiveStat};
                    use super::entry::EntryRule;
                    let line = slot.source_line.ok_or_else(|| invalid("missing derived source line"))?;
                    if version != 6 || card.token || slot.face_id != "front"
                        || slot.key != format!("{prefix}static:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                    {
                        return Err(invalid("invalid derived static source identity"));
                    }
                    // The parent is one stock source. Each suffixed child must be present
                    // exactly once and carry the digest of its original, unexpanded wire.
                    let mut claim = |suffix: &str, hash: &str| -> Result<&AbilityDefinition, ArtifactError> {
                        let key = format!("{}:{suffix}", slot.key);
                        let (ab, raw) = *by_id.get(key.as_str())
                            .ok_or_else(|| invalid("missing derived ability"))?;
                        if self.slots.iter().any(|other| other.key == key)
                            || !represented.insert(ab.id.as_str())
                            || fingerprint(raw, "")? != hash
                            || ab.costs.is_some() || ab.has_mode_shape()
                            || !ab.instructions.is_empty() || !ab.targets.is_empty()
                            || !ab.target_groups.is_empty()
                        {
                            return Err(invalid("derived ability changed, duplicated or independently claimed"));
                        }
                        Ok(ab)
                    };
                    match &slot.representation {
                        SlotRepresentation::DerivedStat { power_sha256, toughness_sha256 } => {
                            if power_sha256.is_none() && toughness_sha256.is_none() {
                                return Err(invalid("empty defined stat source"));
                            }
                            for (suffix, axis, digest) in [
                                ("power", EffectiveStat::Power, power_sha256),
                                ("toughness", EffectiveStat::Toughness, toughness_sha256),
                            ] {
                                if let Some(hash) = digest {
                                    if !matches!(&claim(suffix, hash)?.kind,
                                        AbilityKind::StatDefinition { definition }
                                            if definition.characteristic == axis && definition.validate().is_ok())
                                    {
                                        return Err(invalid("stat source axis differs from its definition"));
                                    }
                                } else if by_id.contains_key(format!("{}:{suffix}", slot.key).as_str()) {
                                    return Err(invalid("omitted derived stat axis"));
                                }
                            }
                        }
                        SlotRepresentation::TappedColorEntry { tapped_sha256, color_sha256, excluded } => {
                            let expected = match excluded {
                                None => EntryRule::ChooseColor,
                                Some(excluded) => EntryRule::ChooseColorExcluding { excluded: *excluded },
                            };
                            if !matches!(&claim("tapped", tapped_sha256)?.kind,
                                AbilityKind::Entry { rule: EntryRule::Tapped })
                                || !matches!(&claim("entry", color_sha256)?.kind,
                                    AbilityKind::Entry { rule } if *rule == expected)
                            {
                                return Err(invalid("tapped entry lost its exact color designation"));
                            }
                        }
                        _ => unreachable!(),
                    }
                }
                SlotRepresentation::CyclingCatalog { ability } => {
                    if version == 6 {
                        let index = ability.strip_prefix(&format!("{prefix}ability:ab"))
                            .and_then(|n| n.parse::<u32>().ok()).filter(|n| *n > 0)
                            .ok_or_else(|| invalid("invalid cycling catalog ability id"))?;
                        if card.token || slot.face_id != "front" || slot.source_line.is_some()
                            || slot.key != format!("{prefix}catalog:front:ability:ab{index}")
                            || *ability != format!("{prefix}ability:ab{index}")
                            || !self.slots.iter().any(|source|
                                source.key == *ability && source.face_id == slot.face_id
                                    && source.source_line == Some(index)
                                    && matches!(&source.representation, SlotRepresentation::Ability {
                                        cycling: true, equip: false, scry: false, keywords, ..
                                    } if keywords.is_empty()))
                        {
                            return Err(invalid("cycling catalog source differs from its printed activation"));
                        }
                    }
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
        for ability in &card.abilities {
            if let Some(super::GrantedAbility::Triggered { .. }) = granted_spell_trigger(ability)
                && !self.slots.iter().any(|s| matches!(&s.representation,
                    SlotRepresentation::SpellGrantedTrigger { parent, .. } if *parent == ability.id))
            {
                return Err(invalid("missing embedded granted trigger receipt"));
            }
            if let Some(parent) = ability.id.strip_suffix(":delayed:1")
                && parent == format!("{}:spell:front", card.id)
            {
                let Some((spell, _)) = by_id.get(parent) else {
                    return Err(invalid("orphan delayed spell companion"));
                };
                let owner = self.slots.iter().find(|s| s.key == parent);
                let child = self.slots.iter().find(|s| s.key == ability.id);
                if version != 6 || !verify_scheduled_spell(spell, ability)
                    || !matches!((owner, child), (Some(a), Some(b))
                        if a.face_id == "front" && a.face_id == b.face_id
                        && a.source_line.is_some() && a.source_line == b.source_line
                        && matches!(a.representation, SlotRepresentation::Ability { .. })
                        && matches!(&b.representation, SlotRepresentation::Ability {
                            keywords, equip: false, scry: false, cycling: false, ..
                        } if keywords.is_empty()))
                {
                    return Err(invalid("delayed companion differs from its scheduling source"));
                }
            }
        }
        let implicit_spell = implicit_spell_id(card, version)?;
        if let Some(face) = secondary {
            if secondary_keywords != face.keywords.iter().collect()
                || face.aura_enchant.is_some()
                || face.abilities.iter().any(|ab| super::validation::ordinary_equip(ab)
                    || ab.costs.as_ref().is_some_and(|cost| cost.kicker.is_some()))
            {
                return Err(invalid("secondary keywords or auxiliary source slots do not match"));
            }
        }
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
                            (version >= 5
                                && kicker == Some(implicit_spell.as_str())
                                && cost.objects.is_empty()
                                && cost.x_units == 0
                                && cost.kicker.is_some())
                                || (printed_x == Some(cost.x_units)
                                    && implicit_spell == format!("{}:spell:front", card.id))
                        })
                        && ability.modes.is_empty()
                }))
        {
            return Err(invalid("invalid synthesized permanent spell source slot"));
        }
        let abilities: BTreeSet<_> = card
            .abilities
            .iter()
            .chain(secondary.into_iter().flat_map(|face| &face.abilities))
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

fn valid_attached_goad_pair(card: &CardDefinition, slots: &[SourceSlot], child: &SourceSlot, version: u16) -> bool {
    use super::{AbilityKind, AttachedGoadSubtype, RecipientBinding};
    let Some(line @ 1..) = child.source_line else { return false };
    let key = format!("{}:static:front:n{line}", card.id);
    let plain = |slot: &SourceSlot| matches!(&slot.representation, SlotRepresentation::Ability {
        keywords, equip: false, scry: false, cycling: false, ..
    } if keywords.is_empty());
    if version != 6 || card.token || child.face_id != "front" || !plain(child)
        || child.key != format!("{key}:attached-goad")
        || !slots.iter().any(|s| s.key == key && s.face_id == child.face_id
            && s.source_line == child.source_line && plain(s))
    {
        return false;
    }
    let Some(pair) = card.abilities.windows(2).find(|pair| pair[0].id == key && pair[1].id == child.key)
        else { return false };
    if pair.iter().any(|a| !a.has_no_extras() || a.has_mode_shape() || !a.target_groups.is_empty()) {
        return false;
    }
    let attached = |binding: &RecipientBinding| matches!(binding, RecipientBinding::AttachedObject { .. });
    let primary = match &pair[0].kind {
        AbilityKind::Continuous { modifier } => attached(&modifier.recipients),
        AbilityKind::QualifiedContinuous { modifier } => attached(&modifier.base.recipients),
        AbilityKind::QualifiedContinuousGroup { modifiers } =>
            modifiers.len() == 2 && modifiers.iter().all(|m| attached(&m.base.recipients)),
        _ => false,
    };
    let source = match pair[1].kind {
        AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Equipment } =>
            card.has_type(CardType::Artifact) && card.subtypes.iter().any(|s| s == "equipment")
                && card.aura_enchant.is_none(),
        AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Aura } =>
            card.has_type(CardType::Enchantment) && card.subtypes.iter().any(|s| s == "aura")
                && card.aura_enchant.as_ref().is_some_and(|a| a.predicate.is_some() && a.player.is_none()),
        _ => false,
    };
    primary && source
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

fn token_trigger_amount(ability: &AbilityDefinition) -> Option<i32> {
    use super::{AbilityKind, ManaColor, ManaRetention, Operation, TriggerEvent, quantity::AmountExpr};
    let [Operation::AddMana {
        color: ManaColor::Red, amount: AmountExpr::Fixed(n @ (1 | 2 | 4)),
        retain_until: ManaRetention::EndOfCombat, spend_restriction: None, recipient: None,
    }] = ability.instructions.as_slice() else { return None };
    (matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked })
        && ability.costs.is_none() && !ability.has_mode_shape() && ability.targets.is_empty()
        && ability.target_groups.is_empty()).then_some(*n)
}

// A derivative is outside the parent card wire. Check its own original bytes
// at pack verification, before the ordinary token address and digest checks.
fn verify_token_trigger_slots(
    slots: &CardSlots, card: &CardDefinition, tokens: &[super::TokenDefinition], wire: &Value,
) -> Result<(), ArtifactError> {
    let invalid = || ArtifactError::new(format!("{}: unbound granted token trigger", card.id));
    let mut required = std::collections::BTreeSet::new();
    if let Some(face) = &card.secondary_face {
        for creator in &face.abilities {
            if !matches!(creator.kind, super::AbilityKind::Activated { .. }) { continue; }
            let [super::Operation::CreateToken { token: id, count: 1, .. }] = creator.instructions.as_slice()
                else { continue };
            let Some(derived) = tokens.iter().find(|t| t.id == *id) else { return Err(invalid()) };
            if let [child] = derived.abilities.as_slice()
                && token_trigger_amount(child).is_some()
            {
                required.insert(creator.id.as_str());
            }
        }
    }
    for slot in &slots.slots {
        let SlotRepresentation::TokenGrantedTrigger { parent, token, amount, wire_sha256 } =
            &slot.representation else { continue };
        let (index, derived) = tokens.iter().enumerate()
            .find(|(_, t)| t.id == *token).ok_or_else(invalid)?;
        let [child] = derived.abilities.as_slice() else { return Err(invalid()) };
        let original = &wire["token_definitions"][index];
        let raw = &original["abilities"][0];
        if !required.remove(parent.as_str()) || derived.parent_card != card.id
            || derived.parent_ability != *parent || child.id != format!("{token}:triggered:0")
            || token_trigger_amount(child) != Some(*amount)
            || original["id"].as_str() != Some(token.as_str())
            || original["parent_card"].as_str() != Some(card.id.as_str())
            || original["parent_ability"].as_str() != Some(parent.as_str())
            || raw["id"].as_str() != Some(child.id.as_str()) || fingerprint(raw, "")? != *wire_sha256
        {
            return Err(invalid());
        }
    }
    if !required.is_empty() { return Err(invalid()); }
    Ok(())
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
        verify_token_trigger_slots(slot, card, &pack.token_definitions, wire)?;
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
    fn qualified_activation_requires_the_exact_named_face() {
        let check = |key: &str, face: &str, version| {
            let mut slot = sample_slot(key, face, Some(2));
            slot.representation = SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: false,
                wire_sha256: "a".repeat(64),
            };
            let valid = validate_slot_header("card:", &slot, &mut BTreeSet::new(), version);
            valid
        };
        assert!(check("card:ability:ab2:face:Moon", "Moon", 6));
        assert!(check("card:ability:ab2", "Moon", 6));
        assert!(!check("card:ability:ab2:face:Sun", "Moon", 6));
        assert!(!check("card:ability:ab2:face:Moon:face:Sun", "Sun", 6));
        assert!(!check("card:ability:ab:face:Moon", "Moon", 6));
        assert!(!check("card:ability:ab2:face:back", "back", 5));
        let wrong_kind = sample_slot("card:ability:ab2:face:Moon", "Moon", Some(2));
        assert!(!validate_slot_header("card:", &wrong_kind, &mut BTreeSet::new(), 6));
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
    fn derived_entry_receipt_rejects_transposed_hashes_and_changed_designation() {
        use super::super::{AbilityKind, ManaColor, entry::EntryRule};
        let id = "69fc70b8-b143-4662-ac95-e2743037239d";
        let key = format!("{id}:static:front:n1");
        let entry = |suffix: &str, rule| {
            let mut ab = scry_spell(&format!("{key}:{suffix}"));
            ab.kind = AbilityKind::Entry { rule };
            ab.instructions.clear();
            ab
        };
        let tapped = entry("tapped", EntryRule::Tapped);
        for excluded in [None, Some(ManaColor::Blue)] {
            let color = entry("entry", excluded.map_or(EntryRule::ChooseColor,
                |excluded| EntryRule::ChooseColorExcluding { excluded }));
            let card = sample_card(id, vec![CardType::Land], vec![], vec![tapped.clone(), color.clone()], None);
            let source = SourceSlot {
                key: key.clone(), face_id: "front".into(), source_line: Some(1),
                representation: SlotRepresentation::TappedColorEntry {
                    tapped_sha256: ability_wire_sha256(&tapped),
                    color_sha256: ability_wire_sha256(&color), excluded,
                },
            };
            let check = |slots| build_card_slots(&card, hex64('d'), false, slots, 6);
            check(vec![source.clone()]).unwrap();
            let mut bad = source.clone();
            if let SlotRepresentation::TappedColorEntry { tapped_sha256, color_sha256, .. } = &mut bad.representation {
                std::mem::swap(tapped_sha256, color_sha256);
            }
            assert!(check(vec![bad]).is_err());
            let mut bad = source.clone();
            if let SlotRepresentation::TappedColorEntry { excluded, .. } = &mut bad.representation {
                *excluded = Some(ManaColor::Black);
            }
            assert!(check(vec![bad]).is_err());
            let mut bad = source.clone();
            bad.source_line = Some(2);
            assert!(check(vec![bad]).is_err());
            assert!(check(vec![source.clone(), source]).is_err());
        }
    }

    #[test]
    fn cycling_catalog_cannot_borrow_another_printed_activation() {
        let id = "87050537-99c9-4993-a770-4329b2e749e4";
        let key = format!("{id}:ability:ab3");
        let host = cycling_ability(&key);
        let card = sample_card(id, vec![CardType::Creature], vec![], vec![host.clone()], None);
        let printed = SourceSlot {
            key: key.clone(), face_id: "front".into(), source_line: Some(3),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: true,
                wire_sha256: ability_wire_sha256(&host),
            },
        };
        let catalog = SourceSlot {
            key: format!("{id}:catalog:front:ability:ab3"), face_id: "front".into(), source_line: None,
            representation: SlotRepresentation::CyclingCatalog { ability: key },
        };
        let check = |slots| build_card_slots(&card, hex64('d'), false, slots, 6);
        check(vec![catalog.clone(), printed.clone()]).unwrap();
        let mut bad = catalog.clone();
        bad.key = format!("{id}:catalog:front:ability:ab2");
        assert!(check(vec![printed.clone(), bad]).is_err());
        let mut bad = catalog.clone();
        bad.face_id = "back".into();
        assert!(check(vec![printed.clone(), bad]).is_err());
        let mut bad = printed;
        bad.source_line = Some(2);
        assert!(check(vec![bad, catalog.clone()]).is_err());
        assert!(check(vec![catalog]).is_err());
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
    fn secondary_source_slots_require_exact_body_owner_and_keyword_inventory() {
        use super::super::{AbilityKind, CardFaceDefinition, CardLayout, TriggerEvent};
        let id = "30000000-0000-0000-0000-000000000052";
        let mut implicit = scry_spell(&format!("{id}:spell:Chronicle"));
        implicit.instructions.clear();
        let mut card = sample_card(id, vec![CardType::Enchantment], vec![], vec![implicit], None);
        card.layout = CardLayout::Transform;
        card.name = "Chronicle // Witness".into();
        let mut trigger = scry_spell(&format!("{id}:trigger:Witness:n2"));
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let slot = SourceSlot {
            key: trigger.id.clone(), face_id: "Witness".into(), source_line: Some(2),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: true, cycling: false,
                wire_sha256: ability_wire_sha256(&trigger),
            },
        };
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Witness".into(), name: "Witness".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(2), toughness: Some(2), loyalty: None, defense: None,
            keywords: vec![Keyword::Flying], colors: vec![], mana_cost: None,
            aura_enchant: None, saga_final_chapter: None, abilities: vec![trigger],
        });
        let keys = vec![sample_slot(&format!("{id}:static:Witness:n1"), "Witness", Some(1)), slot];
        let valid = build_card_slots(&card, hex64('d'), true, keys.clone(), 6).unwrap();
        let wire = serde_json::to_value(&card).unwrap();
        assert!(valid.verify(&card, &wire, 5).is_err());
        let mut wrong = valid.clone();
        wrong.slots[1].face_id = "Chronicle".into();
        assert!(wrong.verify(&card, &wire, 6).is_err());
        let mut changed = wire.clone();
        changed["secondary_face"]["abilities"][0]["instructions"] = serde_json::json!([]);
        assert!(valid.verify(&card, &changed, 6).is_err());
        let mut missing = wire.clone();
        missing["secondary_face"]["abilities"] = serde_json::json!([]);
        assert!(valid.verify(&card, &missing, 6).is_err());
        let mut duplicate = card.clone();
        duplicate.secondary_face.as_mut().unwrap().abilities.push(card.abilities[0].clone());
        assert!(build_card_slots(&duplicate, hex64('d'), true, keys, 6).is_err());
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
    fn catalog_equip_slot_rejects_mismatched_face_and_line() {
        let id = "00000000-0000-0000-0000-000000000040";
        let key = format!("{id}:catalog:front:ability:ab3");
        let ability = ordinary_equip_ability(&key);
        let mut card = sample_card(id, vec![CardType::Artifact], vec![], vec![ability.clone()], None);
        card.subtypes.push("equipment".into());
        let original = vec![
            SourceSlot {
                key, face_id: "front".into(), source_line: None,
                representation: SlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false,
                    wire_sha256: ability_wire_sha256(&ability),
                },
            },
            SourceSlot {
                key: format!("{id}:static:front:n3"), face_id: "front".into(), source_line: Some(3),
                representation: SlotRepresentation::PrintedKeywords { keywords: vec![], equip: true },
            },
        ];
        let check = |slots| build_card_slots(&card, hex64('d'), false, slots, 6);
        assert!(check(original.clone()).is_ok());
        for change in 0..4 {
            let mut slots = original.clone();
            match change {
                0 => slots[0].face_id = "back".into(),
                1 => slots[1].source_line = Some(2),
                2 => slots[1].key = format!("{id}:static:front:n2"),
                _ => slots[1].source_line = None,
            }
            assert!(check(slots).is_err());
        }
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
