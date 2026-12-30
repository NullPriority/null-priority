//! Write-side checkpoint projection and rollback-safe draft application for
//! the 20 `conditions` continuation fields (Unit 9).
//!
//! Validates the entire projection before mutating `draft` so any error leaves
//! the caller's `CheckpointDraft` completely untouched. Does not introduce a
//! second game state model or silently drop/coerce unknown active data.

use std::collections::BTreeMap;
use std::io;

use _quorune_rules_native::game::artifacts::ManaColor;
use serde_json::{Map, Value};

use crate::native_record::admission::characteristics::read::ValidatedCounterTimestamps;
use crate::native_record::admission::read_unique_raw_map;
use crate::native_record_state::malformed;
use crate::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    ConditionsAdmission, ValidatedConditionCardFacts, read_condition_card_facts, read_conditions,
};

/// Immutable, validated checkpoint projection of the 20 `conditions` fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ConditionsProjection {
    pub(crate) admission: ConditionsAdmission,
}

/// Build a `ConditionsProjection` from an already-validated
/// `ConditionsAdmission`.
pub(crate) fn from_verified(admission: ConditionsAdmission) -> ConditionsProjection {
    ConditionsProjection { admission }
}

/// Apply all 20 `conditions` fields onto a transient `CheckpointDraft`,
/// restoring dropped or mutated supported values while keeping the draft
/// unchanged on any error.
pub(crate) fn apply_to_draft(
    projection: &ConditionsProjection,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    project_conditions(draft, &projection.admission)
}

/// Project validated `ConditionsAdmission` state back onto `draft`.
///
/// Builds all updated top-level values (`players`, `cards`, shields,
/// redirections, gated null/empty markers) in memory before calling
/// `draft.set(...)`, ensuring rollback-on-error if any player/card member is
/// missing or malformed.
pub(crate) fn project_conditions(
    draft: &mut CheckpointDraft<'_>,
    admitted: &ConditionsAdmission,
) -> io::Result<()> {
    // 1. Validate & stage `players` updates (`dungeon_journey: null` restoration).
    let players_raw = draft
        .state_member("players")
        .ok_or_else(|| malformed("state.players"))?;
    let mut players_out: BTreeMap<String, Value> =
        serde_json::from_str(players_raw.get()).map_err(|_| malformed("state.players"))?;
    for seat in &admitted.dungeon_journey_null_players {
        let player_val = players_out
            .get_mut(seat)
            .ok_or_else(|| malformed(&format!("state.players.{seat}")))?;
        let obj = player_val
            .as_object_mut()
            .ok_or_else(|| malformed(&format!("state.players.{seat}")))?;
        obj.insert("dungeon_journey".to_owned(), Value::Null);
    }

    // 2. Validate & stage `cards` updates (`counters`, `temporary_keywords`,
    //    `annotations`, and explicit empty/null/false gated defaults).
    let cards_raw = draft
        .state_member("cards")
        .ok_or_else(|| malformed("state.cards"))?;
    let cards_map = read_unique_raw_map(cards_raw, "state.cards")?;
    for card_id in admitted.counters.keys() {
        if !cards_map.contains_key(card_id) {
            return Err(malformed(&format!("state.cards.{card_id}")));
        }
    }
    for card_id in admitted.last_activation_turns.keys() {
        if !cards_map.contains_key(card_id) {
            return Err(malformed(&format!("state.cards.{card_id}")));
        }
    }
    for card_id in admitted.chosen_colors.keys() {
        if !cards_map.contains_key(card_id) {
            return Err(malformed(&format!("state.cards.{card_id}")));
        }
    }
    for kw in &admitted.temporary_keywords {
        if !cards_map.contains_key(&kw.object_id) {
            return Err(malformed(&format!("state.cards.{}", kw.object_id)));
        }
    }
    let mut cards_out: BTreeMap<String, Value> = BTreeMap::new();

    for (card_id, raw_card) in cards_map {
        let mut val: Value = serde_json::from_str(raw_card.get())
            .map_err(|_| malformed(&format!("state.cards.{card_id}")))?;
        if admitted.card_ids.contains(&card_id) {
            let obj = val
                .as_object_mut()
                .ok_or_else(|| malformed(&format!("state.cards.{card_id}")))?;

            // Counters
            if let Some(card_counters) = admitted.counters.get(&card_id) {
                let mut map = Map::new();
                for (name, count) in card_counters {
                    map.insert(name.clone(), Value::from(*count));
                }
                obj.insert("counters".to_owned(), Value::Object(map));
            } else {
                obj.insert("counters".to_owned(), Value::Object(Map::new()));
            }

            // Temporary keywords
            let kw_values: Vec<Value> = admitted
                .temporary_keywords
                .iter()
                .filter(|kw| kw.object_id == card_id)
                .map(|kw| Value::String(kw.wire_name.clone()))
                .collect();
            obj.insert("temporary_keywords".to_owned(), Value::Array(kw_values));

            // Supported 2-key `annotations` subset
            let mut annotations = Map::new();
            if let Some(turn) = admitted.last_activation_turns.get(&card_id) {
                annotations.insert("last_activation_turn".to_owned(), Value::from(*turn));
            }
            if let Some(color) = admitted.chosen_colors.get(&card_id) {
                annotations.insert(
                    "chosen_color".to_owned(),
                    Value::String(mana_color_wire(*color).to_owned()),
                );
            }
            obj.insert("annotations".to_owned(), Value::Object(annotations));
        }
        cards_out.insert(card_id, val);
    }

    // 3. Stage shield & redirection arrays.
    let shields_value: Vec<Value> = admitted
        .damage_prevention_shields
        .iter()
        .map(|s| s.raw.clone())
        .collect();
    let redirections_value: Vec<Value> = admitted
        .damage_redirections
        .iter()
        .map(|r| r.raw.clone())
        .collect();

    // 4. Commit all staged edits now that every precondition succeeded.
    draft.set("players", &players_out)?;
    draft.set("cards", &cards_out)?;
    if !shields_value.is_empty() || draft.state_member("damage_prevention_shields").is_some() {
        draft.set("damage_prevention_shields", &shields_value)?;
    }
    if !redirections_value.is_empty() || draft.state_member("damage_redirections").is_some() {
        draft.set("damage_redirections", &redirections_value)?;
    }
    if admitted.monarch_present_as_null {
        draft.set("monarch", &Value::Null)?;
    }
    if admitted.has_monarch_exiles_key {
        draft.set("monarch_exiles", &Vec::<Value>::new())?;
    }
    if admitted.initiative_present_as_null {
        draft.set("initiative", &Value::Null)?;
    }
    if admitted.day_night_present_as_null {
        draft.set("day_night", &Value::Null)?;
    }
    if admitted.has_annotations_key {
        draft.set("annotations", &Vec::<Value>::new())?;
    }
    if admitted.planar_table_present_as_null {
        draft.set("planar_table", &Value::Null)?;
    }

    Ok(())
}

/// Re-read a checkpoint through `read_conditions` after round-trip encoding.
pub(crate) fn round_trip_verify(
    verified: &VerifiedCheckpoint,
    counter_timestamps: &ValidatedCounterTimestamps,
) -> io::Result<ConditionsAdmission> {
    read_conditions(verified, counter_timestamps)
}

/// Restore validated condition-relevant card attributes (`is_commander`,
/// `mana_value`, `attached_to`, `attachments`) onto `draft` atomically.
/// Validates all attachment links before mutating `draft` so any error leaves
/// `draft` completely untouched.
pub(crate) fn apply_condition_card_facts_to_draft(
    facts: &BTreeMap<String, ValidatedConditionCardFacts>,
    draft: &mut CheckpointDraft<'_>,
) -> io::Result<()> {
    let cards_raw = draft
        .state_member("cards")
        .ok_or_else(|| malformed("state.cards"))?;
    let cards_map = read_unique_raw_map(cards_raw, "state.cards")?;

    // Validate all cards and attachment links before staging mutation.
    for (card_id, card_facts) in facts {
        if !cards_map.contains_key(card_id) {
            return Err(malformed(&format!("state.cards.{card_id}")));
        }
        if let Some(target_id) = card_facts.attached_to.as_deref() {
            let target = facts
                .get(target_id)
                .ok_or_else(|| malformed(&format!("state.cards.{card_id}.attached_to")))?;
            if target_id == card_id || target.zone != "battlefield" || target.phased_out {
                return Err(malformed(&format!("state.cards.{card_id}.attached_to")));
            }
        }
        for att_id in &card_facts.attachments {
            let att = facts
                .get(att_id)
                .ok_or_else(|| malformed(&format!("state.cards.{card_id}.attachments")))?;
            if att_id == card_id || att.zone != "battlefield" || att.phased_out {
                return Err(malformed(&format!("state.cards.{card_id}.attachments")));
            }
        }
    }

    let mut cards_out: BTreeMap<String, Value> = BTreeMap::new();
    for (card_id, raw_card) in cards_map {
        let mut val: Value = serde_json::from_str(raw_card.get())
            .map_err(|_| malformed(&format!("state.cards.{card_id}")))?;
        if let Some(card_facts) = facts.get(&card_id) {
            let obj = val
                .as_object_mut()
                .ok_or_else(|| malformed(&format!("state.cards.{card_id}")))?;
            obj.insert("is_commander".to_owned(), Value::Bool(card_facts.is_commander));
            if let Some(mv) = card_facts.mana_value {
                obj.insert("mana_value".to_owned(), Value::from(mv));
            }
            obj.insert(
                "attached_to".to_owned(),
                match &card_facts.attached_to {
                    Some(target) => Value::String(target.clone()),
                    None => Value::Null,
                },
            );
            let att_values: Vec<Value> = card_facts
                .attachments
                .iter()
                .map(|id| Value::String(id.clone()))
                .collect();
            obj.insert("attachments".to_owned(), Value::Array(att_values));
        }
        cards_out.insert(card_id, val);
    }

    draft.set("cards", &cards_out)
}

/// Verify condition-relevant card attributes round-tripped identically after
/// cold reopen.
pub(crate) fn verify_restored_condition_facts(
    reopened: &VerifiedCheckpoint,
    expected: &BTreeMap<String, ValidatedConditionCardFacts>,
) -> io::Result<()> {
    let actual = read_condition_card_facts(reopened)?;
    for (card_id, exp) in expected {
        let got = actual
            .get(card_id)
            .ok_or_else(|| malformed(&format!("state.cards.{card_id}")))?;
        if got.is_commander != exp.is_commander
            || got.mana_value != exp.mana_value
            || got.attached_to != exp.attached_to
            || got.attachments != exp.attachments
        {
            return Err(malformed(&format!("state.cards.{card_id}")));
        }
    }
    Ok(())
}

fn mana_color_wire(color: ManaColor) -> &'static str {
    match color {
        ManaColor::White => "white",
        ManaColor::Blue => "blue",
        ManaColor::Black => "black",
        ManaColor::Red => "red",
        ManaColor::Green => "green",
        ManaColor::Colorless => "colorless",
    }
}
