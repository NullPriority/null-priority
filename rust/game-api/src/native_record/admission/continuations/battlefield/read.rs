//! Strict read-side admission validator for the 18 `battlefield` continuation
//! fields under `next/battlefield/SPEC.md`, plus full extended admission for:
//! - All 5 `FaceDownForm` variants (`Morph`, `Disguise`, `Cloak`, `Manifest`, `Generic`)
//!   (noting `rules-runtime` has `Megamorph` in place of `Generic`)
//! - `ExileDesignation` (`Madness`, `Foretell`, `Plot`)
//! - Attachments (`Aura`, `Equipment`, `Reconfigure`, `JobSelect`, `LivingWeapon`)
//! - `Soulbond` pairs (CR 702.95)
//! - `Phasing` records and CR 702.26b invariants
//! - Counters (`shield`, `finality`, `stun`, `loyalty`, `defense`, `lore`, keyword)
//! - Designations (`chosen_color`, `chosen_creature_type`, `chosen_siege_mode`)
//!
//! `read_battlefield` preserves the exact `BattlefieldAdmission<'a>` shape and
//! legacy core-gap `Unsupported` gates required by `admission/mod.rs` and
//! existing tests. `read_battlefield_extended` strictly decodes and validates
//! all extended battlefield continuation records using the shared helpers in
//! `continuations::attack::read`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::artifacts::{CounterKind, ManaColor};
use _quorune_rules_native::game::state::{FaceDownForm, SiegeMode};
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::characteristics::read::{
    CharacteristicsAdmission, FaceDownMethodKind, PhasingRecordInput,
};
use crate::native_record::admission::continuations::attack::read::{
    parse_nonempty_string, parse_wire_mana_color, parse_wire_siege_mode, read_raw_array,
    read_unique_seat_list, read_unique_string_list, require_allowed_keys, require_exact_keys,
    validate_object_id, validate_seat_id,
};
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

/// Validated reciprocal object-to-object attachment link on the battlefield.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedAttachmentLink {
    pub(crate) source: String,
    pub(crate) target: String,
    pub(crate) timestamp: Option<u64>,
}

/// Complete validated read-side admission payload for the 18 `battlefield`
/// continuation fields. Borrows the already-parsed [`CharacteristicsAdmission`]
/// rather than re-parsing shared fields.
///
/// NOTE: Field layout is pinned for compatibility with
/// `admission/mod.rs::AdmittedBattlefield`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct BattlefieldAdmission<'a> {
    pub(crate) characteristics: &'a CharacteristicsAdmission,
    pub(crate) attachment_links: Vec<ValidatedAttachmentLink>,
    pub(crate) control_since: BTreeMap<String, u64>,
    pub(crate) commander_zone_pending: BTreeMap<String, String>,
    pub(crate) face_down: BTreeSet<String>,
    pub(crate) phased_out: BTreeSet<String>,
    pub(crate) revealed_to: BTreeMap<String, BTreeSet<String>>,
    pub(crate) known_to: BTreeMap<String, BTreeSet<String>>,
    pub(crate) active_continuous_effect_count: usize,
}

impl<'a> BattlefieldAdmission<'a> {
    /// Delegates to `CharacteristicsAdmission::is_face_down_concealed`.
    pub(crate) fn is_face_down_concealed(&self, object_id: &str) -> bool {
        self.characteristics.is_face_down_concealed(object_id)
    }

    /// Delegates to `CharacteristicsAdmission::allows_public_face_projection`.
    pub(crate) fn allows_public_face_projection(&self, object_id: &str) -> bool {
        self.characteristics.allows_public_face_projection(object_id)
    }

    /// Returns `true` when `object_id` is visible to `seat` via either
    /// `revealed_to` (public disclosure) or `known_to` (private knowledge).
    pub(crate) fn is_visible_to(&self, object_id: &str, seat: &str) -> bool {
        self.revealed_to
            .get(object_id)
            .is_some_and(|seats| seats.contains(seat))
            || self
                .known_to
                .get(object_id)
                .is_some_and(|seats| seats.contains(seat))
    }

    /// Returns the `attachments` set implied by `attachment_links` for `target`.
    pub(crate) fn incoming_attachments(&self, target: &str) -> Vec<&str> {
        let mut incoming: Vec<&str> = self
            .attachment_links
            .iter()
            .filter(|link| link.target == target)
            .map(|link| link.source.as_str())
            .collect();
        incoming.sort_unstable();
        incoming
    }

    /// Returns the outgoing `attached_to` target for `source`, if any.
    pub(crate) fn outgoing_attachment(&self, source: &str) -> Option<&ValidatedAttachmentLink> {
        self.attachment_links
            .iter()
            .find(|link| link.source == source)
    }
}

/// Wire representation of all 6 face-down forms (`Morph`, `Megamorph`,
/// `Disguise`, `Cloak`, `Manifest`, `Generic`).
///
/// NOTE: `_quorune_rules_native::game::state::FaceDownForm` defines
/// `{Manifest, Morph, Disguise, Cloak, Megamorph}` (no `Generic` variant).
/// `Generic` maps to `None` in [`Self::to_native_form`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum WireFaceDownForm {
    Morph,
    Megamorph,
    Disguise,
    Cloak,
    Manifest,
    Generic,
}

impl WireFaceDownForm {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Morph => "morph",
            Self::Megamorph => "megamorph",
            Self::Disguise => "disguise",
            Self::Cloak => "cloak",
            Self::Manifest => "manifest",
            Self::Generic => "generic",
        }
    }

    pub(crate) fn parse_exact(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "morph" => Ok(Self::Morph),
            "megamorph" => Ok(Self::Megamorph),
            "disguise" => Ok(Self::Disguise),
            "cloak" => Ok(Self::Cloak),
            "manifest" => Ok(Self::Manifest),
            "generic" => Ok(Self::Generic),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) const fn to_native_form(self) -> Option<FaceDownForm> {
        match self {
            Self::Morph => Some(FaceDownForm::Morph),
            Self::Megamorph => Some(FaceDownForm::Megamorph),
            Self::Disguise => Some(FaceDownForm::Disguise),
            Self::Cloak => Some(FaceDownForm::Cloak),
            Self::Manifest => Some(FaceDownForm::Manifest),
            Self::Generic => None,
        }
    }

    pub(crate) const fn from_method_kind(method: FaceDownMethodKind) -> Self {
        match method {
            FaceDownMethodKind::Morph => Self::Morph,
            FaceDownMethodKind::Megamorph => Self::Megamorph,
            FaceDownMethodKind::Disguise => Self::Disguise,
            FaceDownMethodKind::Cloak => Self::Cloak,
            FaceDownMethodKind::Manifest => Self::Manifest,
            FaceDownMethodKind::Effect => Self::Generic,
        }
    }

    /// CR 701.58a / 702.168a: Disguise and cloak grant ward {2} while face down.
    pub(crate) const fn grants_ward_two(self) -> bool {
        matches!(self, Self::Disguise | Self::Cloak)
    }

    /// CR 701.34b / 701.58b: Manifest and cloak use printed mana cost (not keyword cost).
    pub(crate) const fn uses_printed_mana_cost(self) -> bool {
        matches!(self, Self::Manifest | Self::Cloak)
    }

    /// CR 702.37 / 702.168: Morph, megamorph, and disguise allow an explicit turn-face-up keyword cost.
    pub(crate) const fn allows_keyword_turn_face_up_cost(self) -> bool {
        matches!(self, Self::Morph | Self::Megamorph | Self::Disguise)
    }
}

/// Validated face-down record for one battlefield permanent.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct FaceDownCardRecord {
    pub(crate) form: WireFaceDownForm,
    pub(crate) has_turn_face_up_cost: bool,
    pub(crate) concealed: bool,
}

/// Wire mirror of `rules-runtime`'s `ExileDesignationKind` (currently `pub(crate)`
/// inside `rules-runtime`).
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(crate) enum ExileDesignationKindWire {
    Suspend,
    Madness,
    Foretell,
    Plot,
    Warp,
    Rebound,
    Adventure,
}

impl ExileDesignationKindWire {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Suspend => "suspend",
            Self::Madness => "madness",
            Self::Foretell => "foretell",
            Self::Plot => "plot",
            Self::Warp => "warp",
            Self::Rebound => "rebound",
            Self::Adventure => "adventure",
        }
    }

    pub(crate) fn parse_exact(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "suspend" => Ok(Self::Suspend),
            "madness" => Ok(Self::Madness),
            "foretell" => Ok(Self::Foretell),
            "plot" => Ok(Self::Plot),
            "warp" => Ok(Self::Warp),
            "rebound" => Ok(Self::Rebound),
            "adventure" => Ok(Self::Adventure),
            _ => Err(malformed(path)),
        }
    }

    /// CR 702.143: Foretold cards are exiled face down; all other designations are face up.
    pub(crate) const fn expects_face_down(self) -> bool {
        matches!(self, Self::Foretell)
    }
}

/// Validated `ExileDesignation` wire record (`CR 702.35 / 702.143 / 702.170`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ExileDesignationWire {
    pub(crate) actor: String,
    pub(crate) object_id: String,
    pub(crate) kind: ExileDesignationKindWire,
    pub(crate) issued_own_turn: u64,
    pub(crate) issued_turn: u64,
}

/// Closed attachment role taxonomy covering all 5 battlefield attachment kinds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AttachmentKindWire {
    Aura,
    Equipment,
    Reconfigure,
    JobSelect,
    LivingWeapon,
}

impl AttachmentKindWire {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Aura => "aura",
            Self::Equipment => "equipment",
            Self::Reconfigure => "reconfigure",
            Self::JobSelect => "job_select",
            Self::LivingWeapon => "living_weapon",
        }
    }

    pub(crate) fn parse_exact(value: &str, path: &str) -> io::Result<Self> {
        match value {
            "aura" => Ok(Self::Aura),
            "equipment" => Ok(Self::Equipment),
            "reconfigure" => Ok(Self::Reconfigure),
            "job_select" => Ok(Self::JobSelect),
            "living_weapon" => Ok(Self::LivingWeapon),
            _ => Err(malformed(path)),
        }
    }

    /// CR 301.5c / 702.151a: Reconfigure Equipment lose the creature type while attached.
    pub(crate) const fn removes_creature_type_when_attached(self) -> bool {
        matches!(self, Self::Reconfigure)
    }

    /// CR 702.92 / 702.179: Living Weapon creates a Germ; Job Select creates a Hero.
    pub(crate) const fn creates_attached_token(self) -> bool {
        matches!(self, Self::LivingWeapon | Self::JobSelect)
    }

    /// Only Auras may legally attach to a player (CR 303.4 / 702.5).
    pub(crate) const fn allows_player_target(self) -> bool {
        matches!(self, Self::Aura)
    }
}

/// Extended attachment metadata for a single attached card.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AttachmentMetadata {
    pub(crate) kind: AttachmentKindWire,
    pub(crate) remove_creature_type: bool,
    pub(crate) token_id: Option<String>,
}

/// Wire mirror of `rules-runtime::game::layers::SoulbondMember`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SoulbondMemberWire {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: Option<String>,
    pub(crate) control_epoch: u64,
    pub(crate) untap_epoch: u64,
    pub(crate) phase_epoch: u64,
}

/// Wire mirror of `rules-runtime::game::layers::SoulbondPair` (CR 702.95).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SoulbondPairWire {
    pub(crate) id: u64,
    pub(crate) controller: String,
    pub(crate) first: SoulbondMemberWire,
    pub(crate) second: SoulbondMemberWire,
}

/// Validated per-card battlefield designations (`entry_designation.rs` +
/// `chosen_creature_type`).
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct CardDesignations {
    pub(crate) chosen_color: Option<ManaColor>,
    pub(crate) chosen_creature_type: Option<String>,
    pub(crate) chosen_siege_mode: Option<SiegeMode>,
    pub(crate) chosen_player: Option<String>,
    pub(crate) chosen_opponent: Option<String>,
}

impl CardDesignations {
    pub(crate) fn is_empty(&self) -> bool {
        self.chosen_color.is_none()
            && self.chosen_creature_type.is_none()
            && self.chosen_siege_mode.is_none()
            && self.chosen_player.is_none()
            && self.chosen_opponent.is_none()
    }
}

/// Extended battlefield admission payload covering all 5 `FaceDownForm`
/// variants, `ExileDesignation`, attachment kinds, `Soulbond` pairs, `Phasing`
/// records, classified counters, and permanent designations.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct BattlefieldExtendedAdmission<'a> {
    pub(crate) base: BattlefieldAdmission<'a>,
    pub(crate) face_down_records: BTreeMap<String, FaceDownCardRecord>,
    pub(crate) exile_designations: BTreeMap<String, ExileDesignationWire>,
    pub(crate) attachment_metadata: BTreeMap<String, AttachmentMetadata>,
    pub(crate) player_attachments: BTreeMap<String, String>,
    pub(crate) soulbond_pairs: Vec<SoulbondPairWire>,
    pub(crate) phasing_records: BTreeMap<String, PhasingRecordInput>,
    pub(crate) world_supertype_timestamps: BTreeMap<String, u64>,
    pub(crate) counters: BTreeMap<String, BTreeMap<String, u32>>,
    pub(crate) designations: BTreeMap<String, CardDesignations>,
}

impl<'a> BattlefieldExtendedAdmission<'a> {
    /// Returns the classified `CounterKind` for every counter on `object_id`.
    /// Entries whose name is outside `CounterKind::for_name` yield `None`.
    pub(crate) fn classified_counters(&self, object_id: &str) -> Vec<(&str, u32, Option<CounterKind>)> {
        self.counters
            .get(object_id)
            .map(|map| {
                map.iter()
                    .map(|(name, &count)| (name.as_str(), count, CounterKind::for_name(name)))
                    .collect()
            })
            .unwrap_or_default()
    }
}

/// Strictly classify a counter name using `rules-runtime`'s closed `CounterKind`.
pub(crate) fn classify_card_counter(name: &str) -> Option<CounterKind> {
    CounterKind::for_name(name)
}

/// Strictly validate the 18 `battlefield` continuation fields against `verified`
/// and the already-admitted [`CharacteristicsAdmission`].
///
/// Rejects missing core owners with `io::ErrorKind::Unsupported` and
/// malformed/inconsistent wire payloads with `io::ErrorKind::InvalidData`.
pub(crate) fn read_battlefield<'a>(
    verified: &VerifiedCheckpoint,
    chars: &'a CharacteristicsAdmission,
) -> io::Result<BattlefieldAdmission<'a>> {
    // 1. GameState.soulbond_pairs (core gap on stock admission path)
    reject_non_empty_array_or_non_null(verified, "soulbond_pairs", "state.soulbond_pairs")?;

    // 2. GameState.continuous_effects (partial core: reject active journal entries beyond UET)
    let active_continuous_effect_count = read_continuous_effects_gate(verified)?;

    // 3. GameState.influence_snapshot (core gap)
    if let Some(raw) = verified.state_member("influence_snapshot")
        && !is_json_null(raw)
    {
        return Err(unsupported("state.influence_snapshot"));
    }

    // Reuse already-parsed characteristics maps for core-gap rejections.
    // 7. CardInstance.active_face
    if let Some((oid, _)) = chars.active_faces.iter().find(|(_, face)| face.is_some()) {
        return Err(unsupported(&format!("state.cards.{oid}.active_face")));
    }
    // 8. CardInstance.shared_type_doors
    if let Some((oid, _)) = chars.shared_type_doors.iter().next() {
        return Err(unsupported(&format!("state.cards.{oid}.shared_type_doors")));
    }
    // 9. CardInstance.transform_count
    if let Some((oid, _)) = chars.transform_counts.iter().find(|(_, count)| **count > 0) {
        return Err(unsupported(&format!("state.cards.{oid}.transform_count")));
    }
    // 11. CardInstance.phasing_record
    if let Some((oid, _)) = chars.phased_records.iter().next() {
        return Err(unsupported(&format!("state.cards.{oid}.phasing_record")));
    }

    let core = read_battlefield_core_cards(verified, chars, false, active_continuous_effect_count)?;
    Ok(core.base)
}

/// Strictly decode and validate all extended battlefield continuation records
/// (all 5 `FaceDownForm` variants, `ExileDesignation`, attachment kinds including
/// `Reconfigure`/`JobSelect`/`LivingWeapon`, `Soulbond` pairs, `Phasing` records,
/// counters, and `chosen_color`/`chosen_creature_type`/`chosen_siege_mode`).
pub(crate) fn read_battlefield_extended<'a>(
    verified: &VerifiedCheckpoint,
    chars: &'a CharacteristicsAdmission,
) -> io::Result<BattlefieldExtendedAdmission<'a>> {
    let active_continuous_effect_count = read_continuous_effects_gate(verified)?;
    let mut extended =
        read_battlefield_core_cards(verified, chars, true, active_continuous_effect_count)?;

    // Validate `phasing_record` entries already parsed by `CharacteristicsAdmission`.
    let card_zones = collect_card_zones(verified)?;
    for (oid, record) in &chars.phased_records {
        let path = format!("state.cards.{oid}.phasing_record");
        if !extended.base.phased_out.contains(oid) {
            return Err(malformed(&format!("state.cards.{oid}.phased_out")));
        }
        validate_seat_id(&record.return_seat, Some(&chars.player_seats), &format!("{path}.return_seat"))?;
        if record.indirect {
            let Some(host) = &record.attached_object else {
                return Err(malformed(&format!("{path}.attached_object")));
            };
            if record.departed_ready || !card_zones.contains_key(&host.object_id) {
                return Err(malformed(&path));
            }
        }
        if let Some(seat) = &record.attached_player {
            if record.attached_object.is_some() {
                return Err(malformed(&format!("{path}.attached_player")));
            }
            validate_seat_id(seat, Some(&chars.player_seats), &format!("{path}.attached_player"))?;
        }
        if let Some(restriction) = &record.source_control_restriction {
            validate_seat_id(
                &restriction.controller,
                Some(&chars.player_seats),
                &format!("{path}.source_control_restriction.controller"),
            )?;
        }
        extended.phasing_records.insert(oid.clone(), record.clone());
    }

    // Read & validate `soulbond_pairs` (CR 702.95).
    extended.soulbond_pairs = read_soulbond_pairs(
        verified,
        chars,
        &card_zones,
        &extended.base.phased_out,
    )?;

    Ok(extended)
}

fn collect_card_zones(verified: &VerifiedCheckpoint) -> io::Result<BTreeMap<String, String>> {
    let mut zones = BTreeMap::new();
    let Some(raw_cards) = verified.state_member("cards") else {
        return Ok(zones);
    };
    if is_json_null(raw_cards) {
        return Err(malformed("state.cards"));
    }
    let cards_map = read_unique_raw_map(raw_cards, "state.cards")?;
    for (map_key, raw_card) in cards_map {
        let path = format!("state.cards.{map_key}");
        let card_map = read_unique_raw_map(&raw_card, &path)?;
        let zone = match card_map.get("zone").map(Box::as_ref) {
            None => String::new(),
            Some(raw) => {
                let text = parse_exact_string(raw, &format!("{path}.zone"))?;
                if text.is_empty() || text.trim() != text {
                    return Err(malformed(&format!("{path}.zone")));
                }
                text
            }
        };
        zones.insert(map_key, zone);
    }
    Ok(zones)
}

fn read_battlefield_core_cards<'a>(
    verified: &VerifiedCheckpoint,
    chars: &'a CharacteristicsAdmission,
    extended_mode: bool,
    active_continuous_effect_count: usize,
) -> io::Result<BattlefieldExtendedAdmission<'a>> {
    let turn_sequence = match verified.state_member("turn_sequence") {
        None => None,
        Some(raw) if is_json_null(raw) => return Err(malformed("state.turn_sequence")),
        Some(raw) => Some(parse_exact_u64(raw, "state.turn_sequence")?),
    };

    let mut control_since = BTreeMap::new();
    let mut commander_zone_pending = BTreeMap::new();
    let mut face_down = BTreeSet::new();
    let mut phased_out = BTreeSet::new();
    let mut revealed_to = BTreeMap::new();
    let mut known_to = BTreeMap::new();
    let mut face_down_records = BTreeMap::new();
    let mut exile_designations = BTreeMap::new();
    let mut attachment_metadata = BTreeMap::new();
    let mut player_attachments = BTreeMap::new();
    let mut world_supertype_timestamps = BTreeMap::new();
    let mut counters = BTreeMap::new();
    let mut designations = BTreeMap::new();

    // Per-card raw staging for bidirectional attachment graph validation.
    let mut card_zones: BTreeMap<String, String> = BTreeMap::new();
    let mut outgoing: BTreeMap<String, (String, Option<u64>)> = BTreeMap::new();
    let mut incoming: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();

    if let Some(raw_cards) = verified.state_member("cards") {
        if is_json_null(raw_cards) {
            return Err(malformed("state.cards"));
        }
        let cards_map = read_unique_raw_map(raw_cards, "state.cards")?;

        for (map_key, raw_card) in cards_map {
            let path = format!("state.cards.{map_key}");
            let card_map = read_unique_raw_map(&raw_card, &path)?;

            let object_id = match card_map.get("object_id").map(Box::as_ref) {
                None => map_key.clone(),
                Some(raw) => {
                    let id = parse_exact_string(raw, &format!("{path}.object_id"))?;
                    if id.is_empty() || id.trim() != id || id != map_key {
                        return Err(malformed(&format!("{path}.object_id")));
                    }
                    id
                }
            };

            let zone = match card_map.get("zone").map(Box::as_ref) {
                None => String::new(),
                Some(raw) => {
                    let text = parse_exact_string(raw, &format!("{path}.zone"))?;
                    if text.is_empty() || text.trim() != text {
                        return Err(malformed(&format!("{path}.zone")));
                    }
                    text
                }
            };
            card_zones.insert(object_id.clone(), zone.clone());

            // 4. CardInstance.commander_zone_choice_logical_id
            if let Some(raw) = card_map
                .get("commander_zone_choice_logical_id")
                .map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.commander_zone_choice_logical_id");
                let logical_id = parse_exact_string(raw, &field_path)?;
                validate_object_id(&logical_id, &field_path)?;
                if !matches!(zone.as_str(), "graveyard" | "exile") {
                    return Err(malformed(&field_path));
                }
                commander_zone_pending.insert(object_id.clone(), logical_id);
            }

            // 5. CardInstance.world_supertype_timestamp (CR 704.5k; core gap on stock path)
            if let Some(raw) = card_map.get("world_supertype_timestamp").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.world_supertype_timestamp");
                let stamp = parse_exact_u64(raw, &field_path)?;
                if stamp == 0 {
                    return Err(malformed(&field_path));
                }
                if !extended_mode {
                    return Err(unsupported(&field_path));
                }
                if zone != "battlefield"
                    || (chars.timestamp_sequence > 0 && stamp > chars.timestamp_sequence)
                {
                    return Err(malformed(&field_path));
                }
                world_supertype_timestamps.insert(object_id.clone(), stamp);
            }

            // 6. CardInstance.face_down (cross-checked against CharacteristicsAdmission)
            let is_face_down = match card_map.get("face_down").map(Box::as_ref) {
                None => false,
                Some(raw) => parse_exact_bool(raw, &format!("{path}.face_down"))?,
            };
            if is_face_down {
                if !chars.is_face_down_concealed(&object_id) {
                    return Err(malformed(&format!("{path}.face_down")));
                }
                face_down.insert(object_id.clone());
            } else if chars.is_face_down_concealed(&object_id) {
                return Err(malformed(&format!("{path}.face_down")));
            }

            // Extended: parse and validate all 5 FaceDownForm variants.
            if extended_mode {
                if let Some(record) = read_face_down_record(
                    &card_map,
                    &object_id,
                    is_face_down,
                    chars,
                    &path,
                )? {
                    face_down_records.insert(object_id.clone(), record);
                }
            }

            // 10. CardInstance.phased_out
            let is_phased_out = match card_map.get("phased_out").map(Box::as_ref) {
                None => false,
                Some(raw) => parse_exact_bool(raw, &format!("{path}.phased_out"))?,
            };
            if is_phased_out {
                phased_out.insert(object_id.clone());
            }

            // 12. CardInstance.source_continuity (core gap on stock path)
            if let Some(raw) = card_map.get("source_continuity").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.source_continuity");
                let _ = read_unique_raw_map(raw, &field_path)?;
                if !extended_mode {
                    return Err(unsupported(&field_path));
                }
            }

            // 13. CardInstance.attached_to (+ optional attachment_timestamp / attachment_kind)
            let attach_stamp = match card_map.get("attachment_timestamp").map(Box::as_ref) {
                None => None,
                Some(raw) if is_json_null(raw) => None,
                Some(raw) => {
                    let stamp_path = format!("{path}.attachment_timestamp");
                    let stamp = parse_exact_u64(raw, &stamp_path)?;
                    if stamp == 0 || stamp > chars.timestamp_sequence {
                        return Err(malformed(&stamp_path));
                    }
                    Some(stamp)
                }
            };
            let attach_meta = if extended_mode {
                read_attachment_metadata(&card_map, &path)?
            } else {
                None
            };
            match card_map.get("attached_to").map(Box::as_ref) {
                None => {
                    if attach_stamp.is_some() {
                        return Err(malformed(&format!("{path}.attachment_timestamp")));
                    }
                    if attach_meta.is_some() {
                        return Err(malformed(&format!("{path}.attachment_kind")));
                    }
                }
                Some(raw) if is_json_null(raw) => {
                    if attach_stamp.is_some() {
                        return Err(malformed(&format!("{path}.attachment_timestamp")));
                    }
                    if attach_meta.is_some() {
                        return Err(malformed(&format!("{path}.attachment_kind")));
                    }
                }
                Some(raw) => {
                    let attach_path = format!("{path}.attached_to");
                    let target = parse_exact_string(raw, &attach_path)?;
                    validate_object_id(&target, &attach_path)?;
                    if chars.player_seats.contains(&target) {
                        if !extended_mode {
                            return Err(unsupported(&attach_path));
                        }
                        if zone != "battlefield" {
                            return Err(malformed(&attach_path));
                        }
                        if let Some(meta) = &attach_meta
                            && !meta.kind.allows_player_target()
                        {
                            return Err(malformed(&format!("{path}.attachment_kind")));
                        }
                        player_attachments.insert(object_id.clone(), target);
                    } else {
                        if zone != "battlefield" {
                            return Err(malformed(&attach_path));
                        }
                        outgoing.insert(object_id.clone(), (target, attach_stamp));
                    }
                    if let Some(meta) = attach_meta {
                        attachment_metadata.insert(object_id.clone(), meta);
                    }
                }
            }

            // 14. CardInstance.attachments
            if let Some(raw) = card_map.get("attachments").map(Box::as_ref) {
                let list_path = format!("{path}.attachments");
                let items = read_unique_string_list(raw, &list_path)?;
                if !items.is_empty() && zone != "battlefield" {
                    return Err(malformed(&list_path));
                }
                if !items.is_empty() {
                    incoming.insert(object_id.clone(), items);
                }
            }

            // 15. CardInstance.acquired_control_turn_count
            let acquired_turn = match card_map.get("acquired_control_turn_count").map(Box::as_ref) {
                None => 0,
                Some(raw) => {
                    parse_exact_u64(raw, &format!("{path}.acquired_control_turn_count"))?
                }
            };
            if let Some(max_turn) = turn_sequence
                && acquired_turn > max_turn
            {
                return Err(malformed(&format!("{path}.acquired_control_turn_count")));
            }
            if acquired_turn > 0 {
                control_since.insert(object_id.clone(), acquired_turn);
            }

            // 16. CardInstance.revealed_to
            if let Some(raw) = card_map.get("revealed_to").map(Box::as_ref) {
                let list_path = format!("{path}.revealed_to");
                let seats = read_unique_seat_list(raw, &list_path, &chars.player_seats)?;
                if !seats.is_empty() {
                    revealed_to.insert(object_id.clone(), seats);
                }
            }

            // 17. CardInstance.known_to
            if let Some(raw) = card_map.get("known_to").map(Box::as_ref) {
                let list_path = format!("{path}.known_to");
                let seats = read_unique_seat_list(raw, &list_path, &chars.player_seats)?;
                if !seats.is_empty() {
                    known_to.insert(object_id.clone(), seats);
                }
            }

            // 18. CardInstance.permanent_composition (core gap on stock path)
            if let Some(raw) = card_map.get("permanent_composition").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.permanent_composition");
                let _ = read_unique_raw_map(raw, &field_path)?;
                if !extended_mode {
                    return Err(unsupported(&field_path));
                }
            }

            // Extended fields: ExileDesignation, counters, designations.
            if extended_mode {
                if let Some(exile_des) = read_exile_designation(
                    &card_map,
                    &object_id,
                    &zone,
                    is_face_down,
                    turn_sequence,
                    &chars.player_seats,
                    &path,
                )? {
                    exile_designations.insert(object_id.clone(), exile_des);
                }

                let card_counters = read_card_counters_u32(&card_map, &path)?;
                if !card_counters.is_empty() {
                    counters.insert(object_id.clone(), card_counters);
                }

                let card_designations = read_card_designations(
                    &card_map,
                    &zone,
                    is_face_down,
                    &chars.player_seats,
                    &path,
                )?;
                if !card_designations.is_empty() {
                    designations.insert(object_id.clone(), card_designations);
                }
            }
        }
    }

    // Check player.attachments reciprocity / core gap.
    let mut player_incoming: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    if let Some(raw_players) = verified.state_member("players")
        && !is_json_null(raw_players)
    {
        let players_map = read_unique_raw_map(raw_players, "state.players")?;
        for (seat, raw_player) in players_map {
            let player_path = format!("state.players.{seat}");
            let player_map = read_unique_raw_map(&raw_player, &player_path)?;
            if let Some(raw) = player_map.get("attachments").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let list_path = format!("{player_path}.attachments");
                let items = read_unique_string_list(raw, &list_path)?;
                if !items.is_empty() {
                    if !extended_mode {
                        return Err(unsupported(&list_path));
                    }
                    for attached_oid in &items {
                        match player_attachments.get(attached_oid) {
                            Some(target_seat) if target_seat == &seat => {}
                            _ => return Err(malformed(&list_path)),
                        }
                    }
                    player_incoming.insert(seat, items);
                }
            }
        }
    }

    // Validate bidirectional attachment reciprocity and acyclicity.
    let attachment_links = validate_attachment_graph(&card_zones, &outgoing, &incoming)?;

    // Ensure every `player_attachments` source has a reciprocal player.attachments entry.
    if extended_mode {
        for (src, seat) in &player_attachments {
            if !chars.player_seats.contains(seat)
                || !player_incoming
                    .get(seat)
                    .is_some_and(|set| set.contains(src))
            {
                return Err(malformed(&format!("state.cards.{src}.attached_to")));
            }
        }
    }

    Ok(BattlefieldExtendedAdmission {
        base: BattlefieldAdmission {
            characteristics: chars,
            attachment_links,
            control_since,
            commander_zone_pending,
            face_down,
            phased_out,
            revealed_to,
            known_to,
            active_continuous_effect_count,
        },
        face_down_records,
        exile_designations,
        attachment_metadata,
        player_attachments,
        soulbond_pairs: Vec::new(),
        phasing_records: BTreeMap::new(),
        world_supertype_timestamps,
        counters,
        designations,
    })
}

fn read_face_down_record(
    card_map: &BTreeMap<String, Box<RawValue>>,
    object_id: &str,
    is_face_down: bool,
    chars: &CharacteristicsAdmission,
    path: &str,
) -> io::Result<Option<FaceDownCardRecord>> {
    let explicit_form = match card_map.get("face_down_form").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let form_path = format!("{path}.face_down_form");
            let text = parse_nonempty_string(raw, &form_path)?;
            Some(WireFaceDownForm::parse_exact(&text, &form_path)?)
        }
    };
    let has_turn_face_up_cost = card_map
        .get("turn_face_up_cost")
        .is_some_and(|raw| !is_json_null(raw));

    if !is_face_down {
        if explicit_form.is_some() {
            return Err(malformed(&format!("{path}.face_down_form")));
        }
        if has_turn_face_up_cost {
            return Err(malformed(&format!("{path}.turn_face_up_cost")));
        }
        return Ok(None);
    }

    let inferred_form = chars
        .face_down_cards
        .get(object_id)
        .and_then(|card| card.method)
        .map(WireFaceDownForm::from_method_kind);

    let form = match (explicit_form, inferred_form) {
        (Some(explicit), Some(inferred)) if explicit != inferred => {
            return Err(malformed(&format!("{path}.face_down_form")));
        }
        (Some(explicit), _) => explicit,
        (None, Some(inferred)) => inferred,
        (None, None) => WireFaceDownForm::Generic,
    };

    if has_turn_face_up_cost && !form.allows_keyword_turn_face_up_cost() {
        return Err(malformed(&format!("{path}.turn_face_up_cost")));
    }

    Ok(Some(FaceDownCardRecord {
        form,
        has_turn_face_up_cost,
        concealed: true,
    }))
}

fn read_exile_designation(
    card_map: &BTreeMap<String, Box<RawValue>>,
    object_id: &str,
    zone: &str,
    is_face_down: bool,
    turn_sequence: Option<u64>,
    player_seats: &BTreeSet<String>,
    path: &str,
) -> io::Result<Option<ExileDesignationWire>> {
    let Some(raw) = card_map.get("exile_designation").map(Box::as_ref) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let des_path = format!("{path}.exile_designation");
    if zone != "exile" {
        return Err(malformed(&des_path));
    }
    let map = read_unique_raw_map(raw, &des_path)?;
    require_exact_keys(
        &map,
        &["actor", "issued_own_turn", "issued_turn", "kind"],
        &des_path,
    )?;
    let actor = parse_nonempty_string(map["actor"].as_ref(), &format!("{des_path}.actor"))?;
    validate_seat_id(&actor, Some(player_seats), &format!("{des_path}.actor"))?;
    let kind_text = parse_nonempty_string(map["kind"].as_ref(), &format!("{des_path}.kind"))?;
    let kind = ExileDesignationKindWire::parse_exact(&kind_text, &format!("{des_path}.kind"))?;
    let issued_own_turn = parse_exact_u64(
        map["issued_own_turn"].as_ref(),
        &format!("{des_path}.issued_own_turn"),
    )?;
    let issued_turn = parse_exact_u64(
        map["issued_turn"].as_ref(),
        &format!("{des_path}.issued_turn"),
    )?;
    if issued_own_turn > issued_turn {
        return Err(malformed(&format!("{des_path}.issued_own_turn")));
    }
    if let Some(max_turn) = turn_sequence
        && issued_turn > max_turn
    {
        return Err(malformed(&format!("{des_path}.issued_turn")));
    }
    if kind.expects_face_down() != is_face_down {
        return Err(malformed(&format!("{path}.face_down")));
    }
    Ok(Some(ExileDesignationWire {
        actor,
        object_id: object_id.to_owned(),
        kind,
        issued_own_turn,
        issued_turn,
    }))
}

fn read_attachment_metadata(
    card_map: &BTreeMap<String, Box<RawValue>>,
    path: &str,
) -> io::Result<Option<AttachmentMetadata>> {
    let raw_kind = card_map.get("attachment_kind").map(Box::as_ref);
    let raw_effect = card_map.get("attachment_effect").map(Box::as_ref);
    let raw_token = card_map.get("attached_token_id").map(Box::as_ref);

    let kind = match raw_kind {
        None => None,
        Some(r) if is_json_null(r) => None,
        Some(r) => {
            let kind_path = format!("{path}.attachment_kind");
            let text = parse_nonempty_string(r, &kind_path)?;
            Some(AttachmentKindWire::parse_exact(&text, &kind_path)?)
        }
    };
    let remove_creature_type = match raw_effect {
        None => false,
        Some(r) if is_json_null(r) => false,
        Some(r) => {
            let effect_path = format!("{path}.attachment_effect");
            match parse_nonempty_string(r, &effect_path)?.as_str() {
                "remove_creature_type" => true,
                _ => return Err(malformed(&effect_path)),
            }
        }
    };
    let token_id = match raw_token {
        None => None,
        Some(r) if is_json_null(r) => None,
        Some(r) => {
            let token_path = format!("{path}.attached_token_id");
            let id = parse_nonempty_string(r, &token_path)?;
            validate_object_id(&id, &token_path)?;
            Some(id)
        }
    };

    let Some(kind) = kind else {
        if remove_creature_type || token_id.is_some() {
            return Err(malformed(&format!("{path}.attachment_kind")));
        }
        return Ok(None);
    };

    if remove_creature_type && !kind.removes_creature_type_when_attached() {
        return Err(malformed(&format!("{path}.attachment_effect")));
    }
    if token_id.is_some() && !kind.creates_attached_token() {
        return Err(malformed(&format!("{path}.attached_token_id")));
    }

    Ok(Some(AttachmentMetadata {
        kind,
        remove_creature_type,
        token_id,
    }))
}

fn read_soulbond_pairs(
    verified: &VerifiedCheckpoint,
    chars: &CharacteristicsAdmission,
    card_zones: &BTreeMap<String, String>,
    phased_out: &BTreeSet<String>,
) -> io::Result<Vec<SoulbondPairWire>> {
    let Some(raw) = verified.state_member("soulbond_pairs") else {
        return Ok(Vec::new());
    };
    if is_json_null(raw) {
        return Ok(Vec::new());
    }
    let items = read_raw_array(raw, "state.soulbond_pairs")?;
    let mut pairs = Vec::with_capacity(items.len());
    let mut seen_objects = BTreeSet::new();
    let mut prev_id = 0_u64;

    for (idx, item) in items.iter().enumerate() {
        let pair_path = format!("state.soulbond_pairs[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &pair_path)?;
        require_exact_keys(&map, &["controller", "first", "id", "second"], &pair_path)?;

        let id = parse_exact_u64(map["id"].as_ref(), &format!("{pair_path}.id"))?;
        if id == 0 || (idx > 0 && id <= prev_id) {
            return Err(malformed(&format!("{pair_path}.id")));
        }
        if chars.timestamp_sequence > 0 && id > chars.timestamp_sequence {
            return Err(malformed(&format!("{pair_path}.id")));
        }
        prev_id = id;

        let controller =
            parse_nonempty_string(map["controller"].as_ref(), &format!("{pair_path}.controller"))?;
        validate_seat_id(
            &controller,
            Some(&chars.player_seats),
            &format!("{pair_path}.controller"),
        )?;

        let first = read_soulbond_member(
            map["first"].as_ref(),
            &format!("{pair_path}.first"),
            card_zones,
            phased_out,
        )?;
        let second = read_soulbond_member(
            map["second"].as_ref(),
            &format!("{pair_path}.second"),
            card_zones,
            phased_out,
        )?;

        if first.object_id == second.object_id
            || !seen_objects.insert(first.object_id.clone())
            || !seen_objects.insert(second.object_id.clone())
        {
            return Err(malformed(&pair_path));
        }

        pairs.push(SoulbondPairWire {
            id,
            controller,
            first,
            second,
        });
    }

    Ok(pairs)
}

fn read_soulbond_member(
    raw: &RawValue,
    path: &str,
    card_zones: &BTreeMap<String, String>,
    phased_out: &BTreeSet<String>,
) -> io::Result<SoulbondMemberWire> {
    let map = read_unique_raw_map(raw, path)?;
    require_allowed_keys(
        &map,
        &["control_epoch", "object_id", "phase_epoch", "untap_epoch"],
        &["logical_object_id"],
        path,
    )?;
    let object_id = parse_nonempty_string(map["object_id"].as_ref(), &format!("{path}.object_id"))?;
    validate_object_id(&object_id, &format!("{path}.object_id"))?;
    if card_zones.get(&object_id).map(String::as_str) != Some("battlefield") {
        return Err(malformed(&format!("{path}.object_id")));
    }
    // CR 702.26b / object_forms.rs:416: phasing out breaks soulbond membership.
    if phased_out.contains(&object_id) {
        return Err(malformed(&format!("{path}.object_id")));
    }
    let logical_object_id = match map.get("logical_object_id").map(Box::as_ref) {
        None => None,
        Some(r) if is_json_null(r) => None,
        Some(r) => Some(parse_nonempty_string(r, &format!("{path}.logical_object_id"))?),
    };
    let control_epoch =
        parse_exact_u64(map["control_epoch"].as_ref(), &format!("{path}.control_epoch"))?;
    let untap_epoch = parse_exact_u64(map["untap_epoch"].as_ref(), &format!("{path}.untap_epoch"))?;
    let phase_epoch = parse_exact_u64(map["phase_epoch"].as_ref(), &format!("{path}.phase_epoch"))?;

    Ok(SoulbondMemberWire {
        object_id,
        logical_object_id,
        control_epoch,
        untap_epoch,
        phase_epoch,
    })
}

fn read_card_counters_u32(
    card_map: &BTreeMap<String, Box<RawValue>>,
    path: &str,
) -> io::Result<BTreeMap<String, u32>> {
    let Some(raw) = card_map.get("counters").map(Box::as_ref) else {
        return Ok(BTreeMap::new());
    };
    if is_json_null(raw) {
        return Err(malformed(&format!("{path}.counters")));
    }
    let counters_path = format!("{path}.counters");
    let map = read_unique_raw_map(raw, &counters_path)?;
    let mut out = BTreeMap::new();
    for (name, raw_count) in map {
        if name.is_empty() || name.trim() != name {
            return Err(malformed(&counters_path));
        }
        let count_path = format!("{counters_path}.{name}");
        let val = parse_exact_u64(raw_count.as_ref(), &count_path)?;
        let count = u32::try_from(val).map_err(|_| malformed(&count_path))?;
        if count > 0 {
            out.insert(name, count);
        }
    }
    Ok(out)
}

fn read_card_designations(
    card_map: &BTreeMap<String, Box<RawValue>>,
    zone: &str,
    is_face_down: bool,
    player_seats: &BTreeSet<String>,
    path: &str,
) -> io::Result<CardDesignations> {
    let annotations = match card_map.get("annotations").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => return Err(malformed(&format!("{path}.annotations"))),
        Some(raw) => Some(read_unique_raw_map(raw, &format!("{path}.annotations"))?),
    };

    let direct_color = match card_map.get("chosen_color").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_wire_mana_color(raw, &format!("{path}.chosen_color"))?),
    };
    let ann_color = match annotations
        .as_ref()
        .and_then(|m| m.get("chosen_color"))
        .map(Box::as_ref)
    {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_wire_mana_color(
            raw,
            &format!("{path}.annotations.chosen_color"),
        )?),
    };
    let chosen_color = match (direct_color, ann_color) {
        (Some(a), Some(b)) if a != b => return Err(malformed(&format!("{path}.chosen_color"))),
        (a, b) => a.or(b),
    };

    let direct_type = match card_map.get("chosen_creature_type").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let text = parse_nonempty_string(raw, &format!("{path}.chosen_creature_type"))?;
            if text.trim() != text {
                return Err(malformed(&format!("{path}.chosen_creature_type")));
            }
            Some(text)
        }
    };
    let ann_type = match annotations
        .as_ref()
        .and_then(|m| m.get("chosen_creature_type"))
        .map(Box::as_ref)
    {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let text =
                parse_nonempty_string(raw, &format!("{path}.annotations.chosen_creature_type"))?;
            if text.trim() != text {
                return Err(malformed(&format!("{path}.annotations.chosen_creature_type")));
            }
            Some(text)
        }
    };
    let chosen_creature_type = match (direct_type, ann_type) {
        (Some(a), Some(b)) if a != b => {
            return Err(malformed(&format!("{path}.chosen_creature_type")));
        }
        (a, b) => a.or(b),
    };

    let direct_siege = match card_map.get("chosen_siege_mode").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_wire_siege_mode(raw, &format!("{path}.chosen_siege_mode"))?),
    };
    let ann_siege = match annotations
        .as_ref()
        .and_then(|m| m.get("chosen_siege_mode"))
        .map(Box::as_ref)
    {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_wire_siege_mode(
            raw,
            &format!("{path}.annotations.chosen_siege_mode"),
        )?),
    };
    let chosen_siege_mode = match (direct_siege, ann_siege) {
        (Some(a), Some(b)) if a != b => {
            return Err(malformed(&format!("{path}.chosen_siege_mode")));
        }
        (a, b) => a.or(b),
    };

    let direct_player = match card_map.get("chosen_player").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let field_path = format!("{path}.chosen_player");
            let seat = parse_nonempty_string(raw, &field_path)?;
            validate_seat_id(&seat, Some(player_seats), &field_path)?;
            Some(seat)
        }
    };
    let ann_player = match annotations
        .as_ref()
        .and_then(|m| m.get("chosen_player"))
        .map(Box::as_ref)
    {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let field_path = format!("{path}.annotations.chosen_player");
            let seat = parse_nonempty_string(raw, &field_path)?;
            validate_seat_id(&seat, Some(player_seats), &field_path)?;
            Some(seat)
        }
    };
    let chosen_player = match (direct_player, ann_player) {
        (Some(a), Some(b)) if a != b => return Err(malformed(&format!("{path}.chosen_player"))),
        (a, b) => a.or(b),
    };

    let direct_opponent = match card_map.get("chosen_opponent").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let field_path = format!("{path}.chosen_opponent");
            let seat = parse_nonempty_string(raw, &field_path)?;
            validate_seat_id(&seat, Some(player_seats), &field_path)?;
            Some(seat)
        }
    };
    let ann_opponent = match annotations
        .as_ref()
        .and_then(|m| m.get("chosen_opponent"))
        .map(Box::as_ref)
    {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let field_path = format!("{path}.annotations.chosen_opponent");
            let seat = parse_nonempty_string(raw, &field_path)?;
            validate_seat_id(&seat, Some(player_seats), &field_path)?;
            Some(seat)
        }
    };
    let chosen_opponent = match (direct_opponent, ann_opponent) {
        (Some(a), Some(b)) if a != b => return Err(malformed(&format!("{path}.chosen_opponent"))),
        (a, b) => a.or(b),
    };

    let designations = CardDesignations {
        chosen_color,
        chosen_creature_type,
        chosen_siege_mode,
        chosen_player,
        chosen_opponent,
    };

    // Per `entry_designation.rs:88-105`, entry designations require a face-up
    // permanent on the battlefield.
    if !designations.is_empty() && (zone != "battlefield" || is_face_down) {
        return Err(malformed(path));
    }

    Ok(designations)
}

fn reject_non_empty_array_or_non_null(
    verified: &VerifiedCheckpoint,
    key: &str,
    path: &str,
) -> io::Result<()> {
    let Some(raw) = verified.state_member(key) else {
        return Ok(());
    };
    if is_json_null(raw) {
        return Ok(());
    }
    let items = read_raw_array(raw, path)?;
    if !items.is_empty() {
        return Err(unsupported(path));
    }
    Ok(())
}

fn read_continuous_effects_gate(verified: &VerifiedCheckpoint) -> io::Result<usize> {
    let Some(raw) = verified.state_member("continuous_effects") else {
        return Ok(0);
    };
    if is_json_null(raw) {
        return Ok(0);
    }
    let items = read_raw_array(raw, "state.continuous_effects")?;
    if items.is_empty() {
        return Ok(0);
    }
    for (idx, item) in items.iter().enumerate() {
        let entry_path = format!("state.continuous_effects[{idx}]");
        let _ = read_unique_raw_map(item, &entry_path)?;
    }
    // Core `TimedModifier` only covers `Duration::UntilEndOfTurn` with fixed P/T/keywords;
    // full `ContinuousJournalEffect` dependency order / layer 1-7 journals are unsupported.
    Err(unsupported("state.continuous_effects"))
}

fn validate_attachment_graph(
    card_zones: &BTreeMap<String, String>,
    outgoing: &BTreeMap<String, (String, Option<u64>)>,
    incoming: &BTreeMap<String, BTreeSet<String>>,
) -> io::Result<Vec<ValidatedAttachmentLink>> {
    let mut links = Vec::with_capacity(outgoing.len());

    // Every outgoing link must point to a battlefield card with a reciprocal entry.
    for (source, (target, timestamp)) in outgoing {
        let path = format!("state.cards.{source}.attached_to");
        if source == target {
            return Err(malformed(&path));
        }
        let Some(target_zone) = card_zones.get(target) else {
            return Err(malformed(&path));
        };
        if target_zone != "battlefield" {
            return Err(malformed(&path));
        }
        if !incoming
            .get(target)
            .is_some_and(|sources| sources.contains(source))
        {
            return Err(malformed(&path));
        }
        links.push(ValidatedAttachmentLink {
            source: source.clone(),
            target: target.clone(),
            timestamp: *timestamp,
        });
    }

    // Every incoming entry must have a reciprocal outgoing link from a battlefield card.
    for (target, sources) in incoming {
        let path = format!("state.cards.{target}.attachments");
        for source in sources {
            if card_zones.get(source).map(String::as_str) != Some("battlefield") {
                return Err(malformed(&path));
            }
            match outgoing.get(source) {
                Some((actual_target, _)) if actual_target == target => {}
                _ => return Err(malformed(&path)),
            }
        }
    }

    // Detect cycles along outgoing attachment chains.
    for source in outgoing.keys() {
        let mut cursor = source.as_str();
        let mut seen = BTreeSet::new();
        while let Some((next, _)) = outgoing.get(cursor) {
            if next == source || !seen.insert(next.as_str()) {
                return Err(malformed(&format!("state.cards.{source}.attached_to")));
            }
            cursor = next.as_str();
        }
    }

    Ok(links)
}
