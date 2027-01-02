//! Write-side checkpoint restoration, read-only native `State` parity checks,
//! and cold-reopen round-trip verification for the `battlefield` continuation
//! fields (both base 18-field API and extended API covering all 5
//! `FaceDownForm` variants, `ExileDesignation`, attachment kinds including
//! `Reconfigure`/`JobSelect`/`LivingWeapon`, `Soulbond` pairs, `Phasing`
//! records, classified counters, and `chosen_color`/`chosen_creature_type`/
//! `chosen_siege_mode`).
//!
//! Validates all mutations on cloned card/player objects before writing to
//! `CheckpointDraft` so any failure leaves `draft` untouched
//! (rollback-on-error).

#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateLinksExt, StatePureExt, StateLinksPureExt };
use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::state::{AttachmentEffect, AttachmentTarget, Card, State, Zone};
use serde_json::{Map, Value, value::RawValue};

use null_priority_record_cohort1::characteristics::read::{
    PhasingRecordInput, read_characteristics,
};
use crate::attack::read::{
    card_wire_id, copy_raw_object_to_value_map, mana_color_wire_str, siege_mode_wire_str,
};
use null_priority_record_codec::native_record::admission::{is_json_null, read_unique_raw_map};
use null_priority_record_codec::{malformed, unsupported};
use null_priority_record_codec::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AttachmentMetadata, BattlefieldAdmission, BattlefieldExtendedAdmission, CardDesignations,
    FaceDownCardRecord, SoulbondPairWire, ValidatedAttachmentLink, read_battlefield,
    read_battlefield_extended,
};

/// Restore admitted `battlefield` fields onto `draft` atomically.
///
/// Builds and validates the entire updated `state.cards` map in memory before
/// calling `draft.set("cards", ...)`, guaranteeing rollback-on-error when any
/// card ID is missing, malformed, or violates bidirectional attachment rules.
pub fn apply_to_draft(
    admitted: &BattlefieldAdmission<'_>,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let next_cards = build_base_cards_value(admitted, draft)?;
    if let Some(cards) = next_cards {
        draft.set("cards", &cards)?;
    }
    Ok(())
}

/// Restore all extended battlefield fields (base 18 fields + `face_down_form`,
/// `exile_designation`, attachment kinds/effects/tokens, `soulbond_pairs`,
/// `players.<seat>.attachments`, `counters`, and entry designations)
/// atomically with rollback-on-error.
pub fn apply_extended_to_draft(
    admitted: &BattlefieldExtendedAdmission<'_>,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let Some(mut cards_value) = build_base_cards_value(&admitted.base, draft)? else {
        if admitted.face_down_records.is_empty()
            && admitted.exile_designations.is_empty()
            && admitted.attachment_metadata.is_empty()
            && admitted.player_attachments.is_empty()
            && admitted.soulbond_pairs.is_empty()
            && admitted.world_supertype_timestamps.is_empty()
            && admitted.counters.is_empty()
            && admitted.designations.is_empty()
        {
            return Ok(());
        }
        return Err(malformed("state.cards"));
    };

    let cards_obj = cards_value
        .as_object_mut()
        .ok_or_else(|| malformed("state.cards"))?;

    // Preflight all extended card IDs before committing anything to draft.
    for oid in admitted
        .face_down_records
        .keys()
        .chain(admitted.exile_designations.keys())
        .chain(admitted.attachment_metadata.keys())
        .chain(admitted.player_attachments.keys())
        .chain(admitted.world_supertype_timestamps.keys())
        .chain(admitted.counters.keys())
        .chain(admitted.designations.keys())
    {
        if !cards_obj.contains_key(oid) {
            return Err(malformed(&format!("state.cards.{oid}")));
        }
    }
    for pair in &admitted.soulbond_pairs {
        if !cards_obj.contains_key(&pair.first.object_id)
            || !cards_obj.contains_key(&pair.second.object_id)
        {
            return Err(malformed("state.soulbond_pairs"));
        }
    }

    // Build updated `players` map if present or player_attachments exist.
    let updated_players = match draft.state_member("players") {
        None => {
            if !admitted.player_attachments.is_empty() {
                return Err(malformed("state.players"));
            }
            None
        }
        Some(raw_players) if is_json_null(raw_players) => {
            if !admitted.player_attachments.is_empty() {
                return Err(malformed("state.players"));
            }
            None
        }
        Some(raw_players) => {
            let players_map = read_unique_raw_map(raw_players, "state.players")?;
            for seat in admitted.player_attachments.values() {
                if !players_map.contains_key(seat) {
                    return Err(malformed(&format!("state.players.{seat}")));
                }
            }
            let mut by_seat: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
            for (src, seat) in &admitted.player_attachments {
                by_seat
                    .entry(seat.as_str())
                    .or_default()
                    .push(src.as_str());
            }
            for list in by_seat.values_mut() {
                list.sort_unstable();
            }
            let mut next_players = Map::with_capacity(players_map.len());
            for (seat, raw_player) in players_map {
                let mut p_obj = copy_raw_object_to_value_map(
                    raw_player.as_ref(),
                    &format!("state.players.{seat}"),
                )?;
                let attached: Vec<Value> = by_seat
                    .get(seat.as_str())
                    .map(|list| list.iter().map(|s| Value::String((*s).to_owned())).collect())
                    .unwrap_or_default();
                p_obj.insert("attachments".to_owned(), Value::Array(attached));
                next_players.insert(seat, Value::Object(p_obj));
            }
            Some(Value::Object(next_players))
        }
    };

    // Mutate staged `cards_obj` entries.
    for (oid, card_val) in cards_obj.iter_mut() {
        let obj = card_val
            .as_object_mut()
            .ok_or_else(|| malformed(&format!("state.cards.{oid}")))?;

        // face_down_form
        match admitted.face_down_records.get(oid) {
            Some(record) => {
                obj.insert(
                    "face_down_form".to_owned(),
                    Value::String(record.form.as_str().to_owned()),
                );
            }
            None => {
                obj.remove("face_down_form");
            }
        }

        // Player attachment override for Aura attached to a seat
        if let Some(seat) = admitted.player_attachments.get(oid) {
            obj.insert("attached_to".to_owned(), Value::String(seat.clone()));
        }

        // attachment_kind / attachment_effect / attached_token_id
        match admitted.attachment_metadata.get(oid) {
            Some(meta) => {
                obj.insert(
                    "attachment_kind".to_owned(),
                    Value::String(meta.kind.as_str().to_owned()),
                );
                if meta.remove_creature_type {
                    obj.insert(
                        "attachment_effect".to_owned(),
                        Value::String("remove_creature_type".to_owned()),
                    );
                } else {
                    obj.remove("attachment_effect");
                }
                match &meta.token_id {
                    Some(token_id) => {
                        obj.insert(
                            "attached_token_id".to_owned(),
                            Value::String(token_id.clone()),
                        );
                    }
                    None => {
                        obj.remove("attached_token_id");
                    }
                }
            }
            None => {
                obj.remove("attachment_kind");
                obj.remove("attachment_effect");
                obj.remove("attached_token_id");
            }
        }

        // exile_designation
        match admitted.exile_designations.get(oid) {
            Some(des) => {
                let mut d = Map::new();
                d.insert("actor".to_owned(), Value::String(des.actor.clone()));
                d.insert("kind".to_owned(), Value::String(des.kind.as_str().to_owned()));
                d.insert("issued_own_turn".to_owned(), Value::from(des.issued_own_turn));
                d.insert("issued_turn".to_owned(), Value::from(des.issued_turn));
                obj.insert("exile_designation".to_owned(), Value::Object(d));
            }
            None => {
                obj.remove("exile_designation");
            }
        }

        // world_supertype_timestamp (CR 704.5k)
        match admitted.world_supertype_timestamps.get(oid) {
            Some(&stamp) => {
                obj.insert("world_supertype_timestamp".to_owned(), Value::from(stamp));
            }
            None => {
                obj.remove("world_supertype_timestamp");
            }
        }

        // counters
        match admitted.counters.get(oid) {
            Some(map) if !map.is_empty() => {
                let mut c = Map::new();
                for (name, &count) in map {
                    c.insert(name.clone(), Value::from(count));
                }
                obj.insert("counters".to_owned(), Value::Object(c));
            }
            _ => {
                obj.remove("counters");
            }
        }

        // designations (chosen_color / chosen_creature_type / chosen_siege_mode / chosen_player / chosen_opponent)
        match admitted.designations.get(oid) {
            Some(des) => {
                match des.chosen_color {
                    Some(color) => {
                        obj.insert(
                            "chosen_color".to_owned(),
                            Value::String(mana_color_wire_str(color).to_owned()),
                        );
                    }
                    None => {
                        obj.remove("chosen_color");
                    }
                }
                match &des.chosen_creature_type {
                    Some(ct) => {
                        obj.insert(
                            "chosen_creature_type".to_owned(),
                            Value::String(ct.clone()),
                        );
                    }
                    None => {
                        obj.remove("chosen_creature_type");
                    }
                }
                match des.chosen_siege_mode {
                    Some(mode) => {
                        obj.insert(
                            "chosen_siege_mode".to_owned(),
                            Value::String(siege_mode_wire_str(mode).to_owned()),
                        );
                    }
                    None => {
                        obj.remove("chosen_siege_mode");
                    }
                }
                match &des.chosen_player {
                    Some(player) => {
                        obj.insert("chosen_player".to_owned(), Value::String(player.clone()));
                    }
                    None => {
                        obj.remove("chosen_player");
                    }
                }
                match &des.chosen_opponent {
                    Some(opponent) => {
                        obj.insert(
                            "chosen_opponent".to_owned(),
                            Value::String(opponent.clone()),
                        );
                    }
                    None => {
                        obj.remove("chosen_opponent");
                    }
                }
            }
            None => {
                obj.remove("chosen_color");
                obj.remove("chosen_creature_type");
                obj.remove("chosen_siege_mode");
                obj.remove("chosen_player");
                obj.remove("chosen_opponent");
            }
        }
    }

    // Build `soulbond_pairs` array.
    let soulbond_value = if admitted.soulbond_pairs.is_empty() {
        None
    } else {
        let items: Vec<Value> = admitted
            .soulbond_pairs
            .iter()
            .map(|pair| {
                let mut p = Map::new();
                p.insert("id".to_owned(), Value::from(pair.id));
                p.insert("controller".to_owned(), Value::String(pair.controller.clone()));
                p.insert("first".to_owned(), soulbond_member_to_value(&pair.first));
                p.insert("second".to_owned(), soulbond_member_to_value(&pair.second));
                Value::Object(p)
            })
            .collect();
        Some(Value::Array(items))
    };

    // Commit atomically after all staging succeeded.
    draft.set("cards", &cards_value)?;
    if let Some(players_val) = updated_players {
        draft.set("players", &players_val)?;
    }
    match soulbond_value {
        Some(val) => draft.set("soulbond_pairs", &val)?,
        None => draft.remove("soulbond_pairs")?,
    }
    Ok(())
}

fn soulbond_member_to_value(member: &super::read::SoulbondMemberWire) -> Value {
    let mut m = Map::new();
    m.insert("object_id".to_owned(), Value::String(member.object_id.clone()));
    if let Some(logical_id) = &member.logical_object_id {
        m.insert(
            "logical_object_id".to_owned(),
            Value::String(logical_id.clone()),
        );
    }
    m.insert("control_epoch".to_owned(), Value::from(member.control_epoch));
    m.insert("untap_epoch".to_owned(), Value::from(member.untap_epoch));
    m.insert("phase_epoch".to_owned(), Value::from(member.phase_epoch));
    Value::Object(m)
}

fn build_base_cards_value(
    admitted: &BattlefieldAdmission<'_>,
    draft: &CheckpointDraft<'_>,
) -> io::Result<Option<Value>> {
    let Some(raw_cards) = draft.state_member("cards") else {
        if admitted.attachment_links.is_empty()
            && admitted.control_since.is_empty()
            && admitted.commander_zone_pending.is_empty()
            && admitted.face_down.is_empty()
            && admitted.phased_out.is_empty()
            && admitted.revealed_to.is_empty()
            && admitted.known_to.is_empty()
        {
            return Ok(None);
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
        let mut obj = copy_raw_object_to_value_map(raw_card.as_ref(), &path)?;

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
        obj.insert(
            "acquired_control_turn_count".to_owned(),
            Value::from(acquired),
        );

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

    Ok(Some(Value::Object(next_cards)))
}

/// Verify read-only parity between a restored native `State` and the admitted
/// `battlefield` payload.
pub fn verify_state_parity(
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
        let oid = card_wire_id(card);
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
            let target_oid = card_wire_id(receiver);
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

/// Read-only parity check for extended battlefield records against live `State`.
pub fn verify_extended_state_parity(
    state: &State,
    admitted: &BattlefieldExtendedAdmission<'_>,
) -> io::Result<()> {
    verify_state_parity(state, &admitted.base)?;

    for card in state.cards() {
        let oid = card_wire_id(card);
        if let Some(record) = admitted.face_down_records.get(oid) {
            verify_face_down_state_parity(state, card, record)?;
        }
        if let Some(meta) = admitted.attachment_metadata.get(oid) {
            verify_attachment_effect_state_parity(card, meta)?;
        }
        if let Some(phasing) = admitted.phasing_records.get(oid) {
            verify_phasing_state_parity(state, card, Some(phasing))?;
        }
        verify_world_supertype_state_parity(
            card,
            admitted.world_supertype_timestamps.get(oid).copied(),
        )?;
        if let Some(counters) = admitted.counters.get(oid) {
            verify_counters_state_parity(card, counters)?;
        }
        if let Some(designations) = admitted.designations.get(oid) {
            verify_designations_state_parity(state, card, designations)?;
        }
    }

    verify_soulbond_state_parity(state, &admitted.soulbond_pairs)?;
    Ok(())
}

pub fn verify_face_down_state_parity(
    state: &State,
    card: &Card,
    record: &FaceDownCardRecord,
) -> io::Result<()> {
    let oid = card_wire_id(card);
    if !card.face_down {
        return Err(malformed(&format!("state.cards.{oid}.face_down")));
    }
    let Some(expected_native) = record.form.to_native_form() else {
        return Err(unsupported(&format!("state.cards.{oid}.face_down_form")));
    };
    if state.face_down_form(card.reference()) != Some(expected_native) {
        return Err(malformed(&format!("state.cards.{oid}.face_down_form")));
    }
    Ok(())
}

pub fn verify_attachment_effect_state_parity(
    card: &Card,
    meta: &AttachmentMetadata,
) -> io::Result<()> {
    let oid = card_wire_id(card);
    let expected = meta
        .remove_creature_type
        .then_some(AttachmentEffect::RemoveCreatureType);
    if card.attachment_effect != expected {
        return Err(malformed(&format!("state.cards.{oid}.attachment_effect")));
    }
    Ok(())
}

pub fn verify_soulbond_state_parity(
    state: &State,
    expected_pairs: &[SoulbondPairWire],
) -> io::Result<()> {
    let seat_labels: BTreeMap<_, &str> = state
        .players()
        .iter()
        .map(|player| (player.id, player.label.as_str()))
        .collect();
    let live_pairs = state.soulbond_pairs();
    if live_pairs.len() != expected_pairs.len() {
        return Err(malformed("state.soulbond_pairs"));
    }
    for (live, expected) in live_pairs.iter().zip(expected_pairs.iter()) {
        if live.id != expected.id
            || seat_labels.get(&live.controller).copied() != Some(expected.controller.as_str())
        {
            return Err(malformed("state.soulbond_pairs"));
        }
        let first_card = state
            .object(live.first.object)
            .map_err(|_| malformed("state.soulbond_pairs"))?;
        let second_card = state
            .object(live.second.object)
            .map_err(|_| malformed("state.soulbond_pairs"))?;
        if card_wire_id(first_card) != expected.first.object_id
            || live.first.history.control_epoch != expected.first.control_epoch
            || live.first.history.untap_epoch != expected.first.untap_epoch
            || live.first.history.phase_epoch != expected.first.phase_epoch
            || card_wire_id(second_card) != expected.second.object_id
            || live.second.history.control_epoch != expected.second.control_epoch
            || live.second.history.untap_epoch != expected.second.untap_epoch
            || live.second.history.phase_epoch != expected.second.phase_epoch
        {
            return Err(malformed("state.soulbond_pairs"));
        }
    }
    Ok(())
}

pub fn verify_phasing_state_parity(
    state: &State,
    card: &Card,
    expected: Option<&PhasingRecordInput>,
) -> io::Result<()> {
    let oid = card_wire_id(card);
    match (card.phasing_record, expected) {
        (None, None) => Ok(()),
        (Some(live), Some(exp)) => {
            let return_label = state
                .player(live.return_seat)
                .map(|p| p.label.as_str())
                .map_err(|_| malformed(&format!("state.cards.{oid}.phasing_record")))?;
            if return_label != exp.return_seat || live.departed_ready != exp.departed_ready {
                return Err(malformed(&format!("state.cards.{oid}.phasing_record")));
            }
            Ok(())
        }
        _ => Err(malformed(&format!("state.cards.{oid}.phasing_record"))),
    }
}

pub fn verify_world_supertype_state_parity(
    card: &Card,
    expected: Option<u64>,
) -> io::Result<()> {
    let oid = card_wire_id(card);
    if card.world_supertype_timestamp() != expected {
        return Err(malformed(&format!(
            "state.cards.{oid}.world_supertype_timestamp"
        )));
    }
    Ok(())
}

pub fn verify_counters_state_parity(
    card: &Card,
    expected: &BTreeMap<String, u32>,
) -> io::Result<()> {
    let oid = card_wire_id(card);
    if &card.counters != expected {
        return Err(malformed(&format!("state.cards.{oid}.counters")));
    }
    Ok(())
}

pub fn verify_designations_state_parity(
    state: &State,
    card: &Card,
    expected: &CardDesignations,
) -> io::Result<()> {
    let oid = card_wire_id(card);
    if state.chosen_color(card.reference()) != expected.chosen_color {
        return Err(malformed(&format!("state.cards.{oid}.chosen_color")));
    }
    if state.chosen_siege_mode(card.reference()) != expected.chosen_siege_mode {
        return Err(malformed(&format!("state.cards.{oid}.chosen_siege_mode")));
    }
    let actual_chosen_player = match state.chosen_player(card.reference()) {
        Some(seat) => Some(
            state
                .player(seat)
                .map(|p| p.label.as_str())
                .map_err(|_| malformed(&format!("state.cards.{oid}.chosen_player")))?,
        ),
        None => None,
    };
    if actual_chosen_player != expected.chosen_player.as_deref() {
        return Err(malformed(&format!("state.cards.{oid}.chosen_player")));
    }
    let actual_chosen_opponent = match state.chosen_opponent(card.reference()) {
        Some(seat) => Some(
            state
                .player(seat)
                .map(|p| p.label.as_str())
                .map_err(|_| malformed(&format!("state.cards.{oid}.chosen_opponent")))?,
        ),
        None => None,
    };
    if actual_chosen_opponent != expected.chosen_opponent.as_deref() {
        return Err(malformed(&format!("state.cards.{oid}.chosen_opponent")));
    }
    if expected.chosen_creature_type.is_some() {
        return Err(unsupported(&format!(
            "state.cards.{oid}.chosen_creature_type"
        )));
    }
    Ok(())
}

/// Re-decode a cold-reopened checkpoint through [`read_characteristics`] and
/// [`read_battlefield`] and verify exact parity with `admitted`.
pub fn verify_round_trip(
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

/// Re-decode a cold-reopened checkpoint through [`read_characteristics`] and
/// [`read_battlefield_extended`] and verify exact parity across all extended
/// battlefield fields.
pub fn verify_extended_round_trip(
    admitted: &BattlefieldExtendedAdmission<'_>,
    reopened: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<()> {
    let reopened_chars = read_characteristics(reopened, manifest_format)?;
    let reopened_ext = read_battlefield_extended(reopened, &reopened_chars)?;

    if reopened_ext.base.attachment_links != admitted.base.attachment_links
        || reopened_ext.base.control_since != admitted.base.control_since
        || reopened_ext.base.commander_zone_pending != admitted.base.commander_zone_pending
        || reopened_ext.base.face_down != admitted.base.face_down
        || reopened_ext.base.phased_out != admitted.base.phased_out
        || reopened_ext.base.revealed_to != admitted.base.revealed_to
        || reopened_ext.base.known_to != admitted.base.known_to
        || reopened_ext.base.active_continuous_effect_count
            != admitted.base.active_continuous_effect_count
        || reopened_ext.face_down_records != admitted.face_down_records
        || reopened_ext.exile_designations != admitted.exile_designations
        || reopened_ext.attachment_metadata != admitted.attachment_metadata
        || reopened_ext.player_attachments != admitted.player_attachments
        || reopened_ext.soulbond_pairs != admitted.soulbond_pairs
        || reopened_ext.phasing_records != admitted.phasing_records
        || reopened_ext.world_supertype_timestamps != admitted.world_supertype_timestamps
        || reopened_ext.counters != admitted.counters
        || reopened_ext.designations != admitted.designations
    {
        return Err(malformed("state.battlefield"));
    }

    Ok(())
}
