//! Strict read-side admission validator for the 18 `battlefield` continuation
//! fields under `next/battlefield/SPEC.md`:
//! - `GameState.soulbond_pairs` (core gap -> reject non-empty/non-null as `Unsupported`)
//! - `GameState.continuous_effects` (partial -> reject non-empty as `Unsupported`)
//! - `GameState.influence_snapshot` (core gap -> reject non-null as `Unsupported`)
//! - `CardInstance.commander_zone_choice_logical_id` (grav/exile pending CR 903.9a choice)
//! - `CardInstance.world_supertype_timestamp` (core gap -> reject non-null as `Unsupported`)
//! - `CardInstance.face_down` (reuses `CharacteristicsAdmission` concealment validators)
//! - `CardInstance.active_face` (core gap -> reject non-null as `Unsupported`)
//! - `CardInstance.shared_type_doors` (core gap -> reject non-null as `Unsupported`)
//! - `CardInstance.transform_count` (core gap -> reject `> 0` as `Unsupported`)
//! - `CardInstance.phased_out` (flag admitted)
//! - `CardInstance.phasing_record` (core gap -> reject non-null as `Unsupported`)
//! - `CardInstance.source_continuity` (core gap -> reject non-null as `Unsupported`)
//! - `CardInstance.attached_to` (bidirectional battlefield object links; player links `Unsupported`)
//! - `CardInstance.attachments` (bidirectional battlefield incoming links)
//! - `CardInstance.acquired_control_turn_count` (maps to `Card.control_since`)
//! - `CardInstance.revealed_to` (unique valid player seats)
//! - `CardInstance.known_to` (unique valid player seats)
//! - `CardInstance.permanent_composition` (core gap -> reject non-null as `Unsupported`)
//!
//! Reuses `admission/mod.rs` exact literal parsers and
//! `admission/characteristics/read.rs::CharacteristicsAdmission` without
//! duplicating `phasing_record`, `shared_type_doors`, or face-down parsing.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::characteristics::read::CharacteristicsAdmission;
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

/// Strictly validate all 18 `battlefield` continuation fields against
/// `verified` and the already-admitted [`CharacteristicsAdmission`].
///
/// Rejects missing core owners with `io::ErrorKind::Unsupported` and
/// malformed/inconsistent wire payloads with `io::ErrorKind::InvalidData`.
pub(crate) fn read_battlefield<'a>(
    verified: &VerifiedCheckpoint,
    chars: &'a CharacteristicsAdmission,
) -> io::Result<BattlefieldAdmission<'a>> {
    // 1. GameState.soulbond_pairs (core gap)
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

    // Optional turn_sequence bound for acquired_control_turn_count.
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
                if logical_id.is_empty() || logical_id.trim() != logical_id {
                    return Err(malformed(&field_path));
                }
                if !matches!(zone.as_str(), "graveyard" | "exile") {
                    return Err(malformed(&field_path));
                }
                commander_zone_pending.insert(object_id.clone(), logical_id);
            }

            // 5. CardInstance.world_supertype_timestamp (core gap)
            if let Some(raw) = card_map.get("world_supertype_timestamp").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.world_supertype_timestamp");
                let stamp = parse_exact_u64(raw, &field_path)?;
                if stamp == 0 {
                    return Err(malformed(&field_path));
                }
                return Err(unsupported(&field_path));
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

            // 10. CardInstance.phased_out
            let is_phased_out = match card_map.get("phased_out").map(Box::as_ref) {
                None => false,
                Some(raw) => parse_exact_bool(raw, &format!("{path}.phased_out"))?,
            };
            if is_phased_out {
                phased_out.insert(object_id.clone());
            }

            // 12. CardInstance.source_continuity (core gap)
            if let Some(raw) = card_map.get("source_continuity").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.source_continuity");
                let _ = read_unique_raw_map(raw, &field_path)?;
                return Err(unsupported(&field_path));
            }

            // 13. CardInstance.attached_to (+ optional attachment_timestamp)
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
            match card_map.get("attached_to").map(Box::as_ref) {
                None => {
                    if attach_stamp.is_some() {
                        return Err(malformed(&format!("{path}.attachment_timestamp")));
                    }
                }
                Some(raw) if is_json_null(raw) => {
                    if attach_stamp.is_some() {
                        return Err(malformed(&format!("{path}.attachment_timestamp")));
                    }
                }
                Some(raw) => {
                    let attach_path = format!("{path}.attached_to");
                    let target = parse_exact_string(raw, &attach_path)?;
                    if target.is_empty() || target.trim() != target {
                        return Err(malformed(&attach_path));
                    }
                    if chars.player_seats.contains(&target) {
                        return Err(unsupported(&attach_path));
                    }
                    if zone != "battlefield" {
                        return Err(malformed(&attach_path));
                    }
                    outgoing.insert(object_id.clone(), (target, attach_stamp));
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

            // 18. CardInstance.permanent_composition (core gap)
            if let Some(raw) = card_map.get("permanent_composition").map(Box::as_ref)
                && !is_json_null(raw)
            {
                let field_path = format!("{path}.permanent_composition");
                let _ = read_unique_raw_map(raw, &field_path)?;
                return Err(unsupported(&field_path));
            }
        }
    }

    // Reject non-empty player.attachments (core gap in state/links.rs:175).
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
                    return Err(unsupported(&list_path));
                }
            }
        }
    }

    // Validate bidirectional attachment reciprocity and acyclicity.
    let attachment_links = validate_attachment_graph(&card_zones, &outgoing, &incoming)?;

    Ok(BattlefieldAdmission {
        characteristics: chars,
        attachment_links,
        control_since,
        commander_zone_pending,
        face_down,
        phased_out,
        revealed_to,
        known_to,
        active_continuous_effect_count,
    })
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

fn read_unique_string_list(raw: &RawValue, path: &str) -> io::Result<BTreeSet<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = BTreeSet::new();
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let value = parse_exact_string(item, &item_path)?;
        if value.is_empty() || value.trim() != value || !out.insert(value) {
            return Err(malformed(&item_path));
        }
    }
    Ok(out)
}

fn read_unique_seat_list(
    raw: &RawValue,
    path: &str,
    player_seats: &BTreeSet<String>,
) -> io::Result<BTreeSet<String>> {
    let seats = read_unique_string_list(raw, path)?;
    for seat in &seats {
        if !player_seats.contains(seat) {
            return Err(malformed(path));
        }
    }
    Ok(seats)
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}
