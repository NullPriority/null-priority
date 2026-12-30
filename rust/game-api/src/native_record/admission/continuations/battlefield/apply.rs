//! Write-side checkpoint restoration, read-only native `State` parity checks,
//! and cold-reopen round-trip verification for the 18 `battlefield`
//! continuation fields under `next/battlefield/SPEC.md`.
//!
//! Validates all mutations on cloned card objects before writing to
//! `CheckpointDraft` so any failure leaves `draft` untouched
//! (rollback-on-error).

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::state::{AttachmentTarget, Card, State, Zone};
use serde_json::{Map, Value, value::RawValue};

use crate::native_record::admission::characteristics::read::read_characteristics;
use crate::native_record::admission::{is_json_null, read_unique_raw_map};
use crate::native_record_state::{malformed, unsupported};
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{BattlefieldAdmission, ValidatedAttachmentLink, read_battlefield};

/// Restore admitted `battlefield` fields onto `draft` atomically.
///
/// Builds and validates the entire updated `state.cards` map in memory before
/// calling `draft.set("cards", ...)`, guaranteeing rollback-on-error when any
/// card ID is missing, malformed, or violates bidirectional attachment rules.
pub(crate) fn apply_to_draft(
    admitted: &BattlefieldAdmission<'_>,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let Some(raw_cards) = draft.state_member("cards") else {
        // Nothing to apply if the checkpoint carries no cards map and the admission is empty.
        if admitted.attachment_links.is_empty()
            && admitted.control_since.is_empty()
            && admitted.commander_zone_pending.is_empty()
            && admitted.face_down.is_empty()
            && admitted.phased_out.is_empty()
            && admitted.revealed_to.is_empty()
            && admitted.known_to.is_empty()
        {
            return Ok(());
        }
        return Err(malformed("state.cards"));
    };
    if is_json_null(raw_cards) {
        return Err(malformed("state.cards"));
    }
    let raw_map = read_unique_raw_map(raw_cards, "state.cards")?;

    let mut outgoing: BTreeMap<&str, &ValidatedAttachmentLink> = BTreeMap::new();
    let mut incoming: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    for link in &admitted.attachment_links {
        if !raw_map.contains_key(&link.source) || !raw_map.contains_key(&link.target) {
            return Err(malformed(&format!("state.cards.{}.attached_to", link.source)));
        }
        if outgoing.insert(link.source.as_str(), link).is_some() {
            return Err(malformed(&format!("state.cards.{}.attached_to", link.source)));
        }
        incoming
            .entry(link.target.as_str())
            .or_default()
            .push(link.source.as_str());
    }
    for sources in incoming.values_mut() {
        sources.sort_unstable();
    }

    // Verify all admitted object IDs exist before mutating.
    for oid in admitted
        .control_since
        .keys()
        .chain(admitted.commander_zone_pending.keys())
        .chain(admitted.face_down.iter())
        .chain(admitted.phased_out.iter())
        .chain(admitted.revealed_to.keys())
        .chain(admitted.known_to.keys())
    {
        if !raw_map.contains_key(oid) {
            return Err(malformed(&format!("state.cards.{oid}")));
        }
    }

    let mut next_cards = Map::with_capacity(raw_map.len());
    for (oid, raw_card) in raw_map {
        let path = format!("state.cards.{oid}");
        let mut obj: Map<String, Value> =
            serde_json::from_str(raw_card.get()).map_err(|_| malformed(&path))?;

        // 4. commander_zone_choice_logical_id
        match admitted.commander_zone_pending.get(&oid) {
            Some(logical_id) => {
                obj.insert(
                    "commander_zone_choice_logical_id".to_owned(),
                    Value::String(logical_id.clone()),
                );
            }
            None => {
                if obj.contains_key("commander_zone_choice_logical_id") {
                    obj.insert("commander_zone_choice_logical_id".to_owned(), Value::Null);
                }
            }
        }

        // 6. face_down
        obj.insert(
            "face_down".to_owned(),
            Value::Bool(admitted.face_down.contains(&oid)),
        );

        // 10. phased_out
        obj.insert(
            "phased_out".to_owned(),
            Value::Bool(admitted.phased_out.contains(&oid)),
        );

        // 13. attached_to + optional attachment_timestamp
        match outgoing.get(oid.as_str()) {
            Some(link) => {
                obj.insert("attached_to".to_owned(), Value::String(link.target.clone()));
                match link.timestamp {
                    Some(stamp) => {
                        obj.insert("attachment_timestamp".to_owned(), Value::from(stamp));
                    }
                    None => {
                        obj.remove("attachment_timestamp");
                    }
                }
            }
            None => {
                obj.insert("attached_to".to_owned(), Value::Null);
                obj.remove("attachment_timestamp");
            }
        }

        // 14. attachments
        let attached_list = incoming
            .get(oid.as_str())
            .map(|sources| {
                sources
                    .iter()
                    .map(|s| Value::String((*s).to_owned()))
                    .collect::<Vec<_>>()
            })
            .unwrap_or_default();
        obj.insert("attachments".to_owned(), Value::Array(attached_list));

        // 15. acquired_control_turn_count
        let acquired = admitted.control_since.get(&oid).copied().unwrap_or(0);
        obj.insert("acquired_control_turn_count".to_owned(), Value::from(acquired));

        // 16. revealed_to
        let revealed = admitted
            .revealed_to
            .get(&oid)
            .map(|seats| {
                seats
                    .iter()
                    .map(|s| Value::String(s.clone()))
                    .collect::<Vec<_>>()
            })
            .unwrap_or_default();
        obj.insert("revealed_to".to_owned(), Value::Array(revealed));

        // 17. known_to
        let known = admitted
            .known_to
            .get(&oid)
            .map(|seats| {
                seats
                    .iter()
                    .map(|s| Value::String(s.clone()))
                    .collect::<Vec<_>>()
            })
            .unwrap_or_default();
        obj.insert("known_to".to_owned(), Value::Array(known));

        next_cards.insert(oid, Value::Object(obj));
    }

    draft.set("cards", &Value::Object(next_cards))
}

/// Verify read-only parity between a restored native `State` and the admitted
/// `battlefield` payload.
///
/// Note: `game-api` only holds read-only access to `_quorune_rules_native::game::state::State`
/// (`cards`, `players`, `battlefield`); core mutation setters remain inside `rules-runtime`.
pub(crate) fn verify_state_parity(
    state: &State,
    admitted: &BattlefieldAdmission<'_>,
) -> io::Result<()> {
    let mut by_legacy_id: BTreeMap<&str, &Card> = BTreeMap::new();
    for card in state.cards() {
        if let Some(legacy) = card.legacy_identity() {
            by_legacy_id.insert(legacy.object_id.as_str(), card);
        }
        by_legacy_id.entry(card.public_ref.as_str()).or_insert(card);
    }

    let seat_labels: BTreeMap<_, &str> = state
        .players()
        .iter()
        .map(|player| (player.id, player.label.as_str()))
        .collect();

    let mut native_outgoing: BTreeMap<&str, (&str, Option<u64>)> = BTreeMap::new();

    for card in state.cards() {
        let oid = card
            .legacy_identity()
            .map_or(card.public_ref.as_str(), |id| id.object_id.as_str());
        let expected_control_since = admitted.control_since.get(oid).copied().unwrap_or(0);
        if card.control_since != expected_control_since {
            return Err(malformed(&format!(
                "state.cards.{oid}.acquired_control_turn_count"
            )));
        }
        match admitted.commander_zone_pending.get(oid) {
            Some(logical_id) => {
                let expected_logical_id = format!("{oid}@{}", card.reference().incarnation);
                if !card.commander_zone_pending
                    || card.commander.is_none()
                    || !matches!(card.zone, Zone::Graveyard | Zone::Exile)
                    || logical_id != &expected_logical_id
                {
                    return Err(malformed(&format!(
                        "state.cards.{oid}.commander_zone_choice_logical_id"
                    )));
                }
            }
            None => {
                if card.commander_zone_pending {
                    return Err(malformed(&format!(
                        "state.cards.{oid}.commander_zone_choice_logical_id"
                    )));
                }
            }
        }
        if card.face_down != admitted.face_down.contains(oid) {
            return Err(malformed(&format!("state.cards.{oid}.face_down")));
        }
        if card.phased_out != admitted.phased_out.contains(oid) {
            return Err(malformed(&format!("state.cards.{oid}.phased_out")));
        }

        let actual_revealed: BTreeSet<&str> = card
            .revealed_to
            .iter()
            .filter_map(|seat| seat_labels.get(seat).copied())
            .collect();
        let expected_revealed: BTreeSet<&str> = admitted
            .revealed_to
            .get(oid)
            .map(|seats| seats.iter().map(String::as_str).collect())
            .unwrap_or_default();
        if actual_revealed != expected_revealed {
            return Err(malformed(&format!("state.cards.{oid}.revealed_to")));
        }

        let actual_known: BTreeSet<&str> = card
            .known_to
            .iter()
            .filter_map(|seat| seat_labels.get(seat).copied())
            .collect();
        let expected_known: BTreeSet<&str> = admitted
            .known_to
            .get(oid)
            .map(|seats| seats.iter().map(String::as_str).collect())
            .unwrap_or_default();
        if actual_known != expected_known {
            return Err(malformed(&format!("state.cards.{oid}.known_to")));
        }

        if let Some(target) = card.attached_to {
            let AttachmentTarget::Object(target_ref) = target else {
                return Err(unsupported(&format!("state.cards.{oid}.attached_to")));
            };
            let receiver = state
                .object(target_ref)
                .map_err(|_| malformed(&format!("state.cards.{oid}.attached_to")))?;
            if card.zone != Zone::Battlefield
                || receiver.zone != Zone::Battlefield
                || !receiver.attachments.contains(&card.reference())
            {
                return Err(malformed(&format!("state.cards.{oid}.attached_to")));
            }
            let target_oid = receiver
                .legacy_identity()
                .map_or(receiver.public_ref.as_str(), |id| id.object_id.as_str());
            if native_outgoing
                .insert(oid, (target_oid, card.attachment_timestamp))
                .is_some()
            {
                return Err(malformed(&format!("state.cards.{oid}.attached_to")));
            }
        }

        for attached_ref in &card.attachments {
            let attached = state
                .object(*attached_ref)
                .map_err(|_| malformed(&format!("state.cards.{oid}.attachments")))?;
            if card.zone != Zone::Battlefield
                || attached.zone != Zone::Battlefield
                || attached.attached_to != Some(AttachmentTarget::Object(card.reference()))
            {
                return Err(malformed(&format!("state.cards.{oid}.attachments")));
            }
        }
    }

    let mut expected_outgoing: BTreeMap<&str, (&str, Option<u64>)> = BTreeMap::new();
    for link in &admitted.attachment_links {
        let source = by_legacy_id
            .get(link.source.as_str())
            .ok_or_else(|| malformed(&format!("state.cards.{}.attached_to", link.source)))?;
        let target = by_legacy_id
            .get(link.target.as_str())
            .ok_or_else(|| malformed(&format!("state.cards.{}.attached_to", link.target)))?;
        if source.attached_to != Some(AttachmentTarget::Object(target.reference()))
            || !target.attachments.contains(&source.reference())
        {
            return Err(malformed(&format!(
                "state.cards.{}.attached_to",
                link.source
            )));
        }
        if let Some(stamp) = link.timestamp
            && source.attachment_timestamp != Some(stamp)
        {
            return Err(malformed(&format!(
                "state.cards.{}.attachment_timestamp",
                link.source
            )));
        }
        expected_outgoing.insert(link.source.as_str(), (link.target.as_str(), link.timestamp));
    }

    // Converse equality check: reject any extra internally consistent native
    // attachment link not present in the admitted attachment graph.
    for (src, (dst, _)) in &native_outgoing {
        match expected_outgoing.get(src) {
            Some((expected_dst, _)) if expected_dst == dst => {}
            _ => return Err(malformed(&format!("state.cards.{src}.attached_to"))),
        }
    }
    if native_outgoing.len() != expected_outgoing.len() {
        return Err(malformed("state.cards"));
    }

    Ok(())
}

/// Re-decode a cold-reopened checkpoint through [`read_characteristics`] and
/// [`read_battlefield`] and verify exact parity with `admitted`.
pub(crate) fn verify_round_trip(
    admitted: &BattlefieldAdmission<'_>,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let reopened_chars = read_characteristics(reopened, manifest_format)?;
    let reopened_bf = read_battlefield(reopened, &reopened_chars)?;

    if reopened_bf.attachment_links != admitted.attachment_links
        || reopened_bf.control_since != admitted.control_since
        || reopened_bf.commander_zone_pending != admitted.commander_zone_pending
        || reopened_bf.face_down != admitted.face_down
        || reopened_bf.phased_out != admitted.phased_out
        || reopened_bf.revealed_to != admitted.revealed_to
        || reopened_bf.known_to != admitted.known_to
        || reopened_bf.active_continuous_effect_count != admitted.active_continuous_effect_count
    {
        return Err(malformed("state.battlefield"));
    }

    Ok(())
}
