//! CR 511.3 combat cleanup before the next step begins.

use crate::checkpoint_io::{invalid, read_draft_optional, read_member, read_optional_member};
use crate::combat_end_contract as contract;
use crate::{CheckpointDraft, GameEvent, StepManaBoundary, VerifiedCheckpoint};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{
    Map, Value, json,
    value::{RawValue, to_raw_value},
};
use std::{
    collections::{BTreeMap, BTreeSet},
    io,
};

const OVERENCUMBERED_NO_ATTACKS_STAT: &str = "p2_b1_16_overencumbered_no_attacks";

#[derive(Serialize)]
pub struct PreparedCombatEnd {
    pub card_updates: BTreeMap<String, Box<RawValue>>,
    pub combat: Value,
    pub delayed_trigger_updates: BTreeMap<usize, Box<RawValue>>,
    pub event: GameEvent,
    #[serde(skip)]
    cleared_overencumbered_players: BTreeSet<String>,
    #[serde(skip)]
    checkpoint_hash: String,
}

#[derive(Deserialize)]
struct CombatReport {
    attackers: BTreeMap<String, String>,
    blockers: BTreeMap<String, Vec<String>>,
    defending_players: Vec<String>,
}

#[derive(Deserialize)]
struct CardRole<'a> {
    object_id: &'a str,
    #[serde(rename = "ref")]
    reference: &'a str,
    #[serde(default)]
    attacking: Option<&'a str>,
    #[serde(default)]
    blocking: Option<&'a str>,
}

#[derive(Deserialize)]
struct TriggerGrant {
    active: bool,
    condition: Map<String, Value>,
}

#[derive(Deserialize)]
struct ActiveCombatGrant {
    engaged: bool,
    combat_grant: Option<String>,
}

/// Stage combat cleanup and the completed grant's delayed-trigger expiry.
/// Mana-loss events have already advanced the event cursor at this point.
pub fn prepare_combat_end(
    before: &VerifiedCheckpoint,
    boundary: &StepManaBoundary,
    sequence: u64,
    expiring_grant: Option<&str>,
) -> io::Result<PreparedCombatEnd> {
    validate_combat_boundary(before, boundary, sequence)?;
    let scheduled: Option<ActiveCombatGrant> =
        read_optional_member(before, "main_phase_extra_combats")?;
    let scheduled = scheduled
        .as_ref()
        .filter(|grant| grant.engaged)
        .and_then(|grant| grant.combat_grant.as_deref());
    if scheduled != expiring_grant {
        return Err(invalid(
            "Combat trigger expiry does not match the active grant",
        ));
    }
    let cards: BTreeMap<String, &RawValue> = raw_cards(before)?;
    let mut changed = Vec::new();
    let mut card_updates = BTreeMap::new();
    let clear: &RawValue = serde_json::from_str("null").expect("valid JSON");
    for (id, raw) in &cards {
        let role: CardRole = serde_json::from_str(raw.get()).map_err(io::Error::other)?;
        if role.object_id != id {
            return Err(invalid(
                "Combat card object identity disagrees with its record key",
            ));
        }
        if role.attacking.is_none() && role.blocking.is_none() {
            continue;
        }
        let mut fields: BTreeMap<String, &RawValue> =
            serde_json::from_str(raw.get()).map_err(io::Error::other)?;
        fields.insert("attacking".into(), clear);
        fields.insert("blocking".into(), clear);
        card_updates.insert(id.clone(), to_raw_value(&fields).map_err(io::Error::other)?);
        changed.push((role.reference, role.object_id));
    }
    changed.sort_unstable();
    let raw = state_member(before, "combat")?;
    let report: CombatReport = serde_json::from_str(raw.get()).map_err(io::Error::other)?;
    let combat = fresh_combat(raw, None, Vec::new())?;
    let mut delayed_trigger_updates = BTreeMap::new();
    if let Some(grant) = expiring_grant {
        let rows: Vec<&RawValue> = raw_delays(before)?;
        let inactive: &RawValue = serde_json::from_str("false").expect("valid JSON");
        for (index, row) in rows.into_iter().enumerate() {
            let trigger: TriggerGrant =
                serde_json::from_str(row.get()).map_err(io::Error::other)?;
            if trigger.active && combat_grant_matches(&trigger.condition, grant) {
                let mut fields: BTreeMap<String, &RawValue> =
                    serde_json::from_str(row.get()).map_err(io::Error::other)?;
                fields.insert("active".into(), inactive);
                delayed_trigger_updates
                    .insert(index, to_raw_value(&fields).map_err(io::Error::other)?);
            }
        }
    }
    let mut cleared_overencumbered_players = BTreeSet::new();
    if let Some(raw_players) = before.state_member("players") {
        if raw_players.get().trim() != "null" {
            let players: BTreeMap<String, &RawValue> =
                serde_json::from_str(raw_players.get()).map_err(io::Error::other)?;
            for (seat, raw_player) in players {
                if has_overencumbered_stat(raw_player)? {
                    cleared_overencumbered_players.insert(seat);
                }
            }
        }
    }
    let visibility = event_visibility(&boundary.turn_order);
    let event = GameEvent {
        id: next_event_id(sequence, "Combat event sequence overflow")?,
        revision: boundary.revision,
        turn: boundary.turn_sequence,
        active_player: boundary.active_player.clone(),
        phase: boundary.phase.clone(),
        step: boundary.step.clone(),
        actor: None,
        code: "combat.end".into(),
        summary: "The combat phase ended and all objects were removed from combat.".into(),
        details: Map::from_iter([
            ("attackers".into(), json!(report.attackers.len())),
            (
                "blockers".into(),
                json!(report.blockers.values().map(Vec::len).sum::<usize>()),
            ),
            ("defending_players".into(), json!(report.defending_players)),
        ]),
        visibility,
        importance: 0,
        changed_objects: changed.into_iter().map(|(_, id)| id.to_owned()).collect(),
        changed_players: Vec::new(),
    };
    Ok(PreparedCombatEnd {
        card_updates,
        combat,
        delayed_trigger_updates,
        event,
        cleared_overencumbered_players,
        checkpoint_hash: before.state_hash().into(),
    })
}

pub(crate) fn event_visibility(turn_order: &[String]) -> Vec<String> {
    turn_order
        .iter()
        .cloned()
        .chain(["arbiter".into(), "analyst".into(), "spectator".into()])
        .collect()
}

pub(crate) fn next_event_id(sequence: u64, context: &'static str) -> io::Result<u64> {
    sequence.checked_add(1).ok_or_else(|| invalid(context))
}

pub(crate) fn combat_grant_matches(condition: &Map<String, Value>, grant: &str) -> bool {
    condition
        .get(contract::COMBAT_GRANT)
        .and_then(Value::as_str)
        == Some(grant)
}

pub(crate) fn cancel_combat_grant_triggers(
    draft: &mut CheckpointDraft<'_>,
    grant: &str,
) -> io::Result<()> {
    let mut rows: Vec<Value> = read_draft_optional(draft, "delayed_triggers")?.unwrap_or_default();
    let mut changed = false;
    for row in &mut rows {
        if row["active"] == true
            && row["condition"][contract::COMBAT_GRANT].as_str() == Some(grant)
        {
            row["active"] = json!(false);
            changed = true;
        }
    }
    if changed {
        draft.set("delayed_triggers", &rows)?;
    }
    Ok(())
}

fn validate_combat_boundary(
    before: &VerifiedCheckpoint,
    boundary: &StepManaBoundary,
    sequence: u64,
) -> io::Result<()> {
    if (boundary.phase.as_str(), boundary.step.as_str()) != ("combat", "end_combat")
        || member::<String>(before, "phase")? != boundary.phase
        || member::<String>(before, "step")? != boundary.step
        || member::<u64>(before, "turn_sequence")? != boundary.turn_sequence
        || member::<u64>(before, "revision")? > boundary.revision
        || member::<Option<String>>(before, "active_player")? != boundary.active_player
        || member::<Vec<String>>(before, "turn_order")? != boundary.turn_order
        || sequence < boundary.event_sequence
    {
        return Err(invalid(
            "The checkpoint is outside its combat exit boundary",
        ));
    }
    Ok(())
}

pub(crate) fn fresh_combat(
    raw: &RawValue,
    sequence_id: Option<String>,
    defending_players: Vec<String>,
) -> io::Result<Value> {
    let previous: BTreeMap<String, &RawValue> =
        serde_json::from_str(raw.get()).map_err(io::Error::other)?;
    let mut combat: Value =
        serde_json::from_str(contract::RESET_COMBAT).expect("generated fresh combat JSON");
    if let Some(marker) = previous.get("detached_blocker_ids") {
        let recorded: Vec<String> = serde_json::from_str(marker.get()).map_err(io::Error::other)?;
        if recorded.iter().any(String::is_empty)
            || recorded.windows(2).any(|pair| pair[0] >= pair[1])
        {
            return Err(invalid(
                "Detached blocker identities are not in canonical order",
            ));
        }
        combat["detached_blocker_ids"] = json!([]);
    }
    if let Some(sequence_id) = sequence_id {
        combat["damage_sequence_id"] = json!(sequence_id);
    }
    combat["defending_players"] = json!(defending_players);
    Ok(combat)
}

impl PreparedCombatEnd {
    /// Apply to the original command checkpoint draft before step entry.
    pub fn apply(
        &self,
        before: &VerifiedCheckpoint,
        draft: &mut CheckpointDraft<'_>,
    ) -> io::Result<()> {
        if self.checkpoint_hash != before.state_hash()
            || self.checkpoint_hash != draft.base_state_hash()
        {
            return Err(invalid(
                "Combat cleanup belongs to a different command checkpoint",
            ));
        }
        if !self.card_updates.is_empty() {
            let mut cards = raw_cards(before)?;
            for (key, replacement) in &self.card_updates {
                let card = cards
                    .get_mut(key)
                    .ok_or_else(|| invalid("Staged combat card is missing"))?;
                *card = replacement.as_ref();
            }
            draft.set("cards", &cards)?;
        }
        draft.set("combat", &self.combat)?;
        if !self.delayed_trigger_updates.is_empty() {
            let mut delays = raw_delays(before)?;
            for (&index, replacement) in &self.delayed_trigger_updates {
                let trigger = delays
                    .get_mut(index)
                    .ok_or_else(|| invalid("Staged combat trigger is missing"))?;
                *trigger = replacement.as_ref();
            }
            draft.set("delayed_triggers", &delays)?;
        }
        if !self.cleared_overencumbered_players.is_empty() {
            // Read players from draft so earlier step-boundary edits (such as
            // mana emptying) are preserved when clearing the combat-scoped lock.
            let mut players: BTreeMap<String, Box<RawValue>> = {
                let raw_players = draft
                    .state_member("players")
                    .ok_or_else(|| invalid("Staged players field is missing"))?;
                serde_json::from_str(raw_players.get()).map_err(io::Error::other)?
            };
            let mut mutated = false;
            for seat in &self.cleared_overencumbered_players {
                let Some(raw_player) = players.get_mut(seat) else {
                    return Err(invalid("Staged Overencumbered player is missing"));
                };
                if let Some(updated_player) = remove_overencumbered_stat(raw_player.as_ref())? {
                    *raw_player = updated_player;
                    mutated = true;
                }
            }
            if mutated {
                draft.set("players", &players)?;
            }
        }
        draft.set("event_sequence", &self.event.id)
    }
}

fn raw_cards(before: &VerifiedCheckpoint) -> io::Result<BTreeMap<String, &RawValue>> {
    serde_json::from_str(state_member(before, "cards")?.get()).map_err(io::Error::other)
}

fn raw_delays(before: &VerifiedCheckpoint) -> io::Result<Vec<&RawValue>> {
    serde_json::from_str(state_member(before, "delayed_triggers")?.get()).map_err(io::Error::other)
}

fn state_member<'a>(before: &'a VerifiedCheckpoint, key: &str) -> io::Result<&'a RawValue> {
    before
        .state_member(key)
        .ok_or_else(|| invalid("Required combat checkpoint field is missing"))
}

fn member<T: DeserializeOwned>(before: &VerifiedCheckpoint, key: &str) -> io::Result<T> {
    read_member(before, key, "Required combat checkpoint field is missing")
}

fn has_overencumbered_stat(raw_player: &RawValue) -> io::Result<bool> {
    let fields: BTreeMap<String, &RawValue> =
        serde_json::from_str(raw_player.get()).map_err(io::Error::other)?;
    let Some(raw_stats) = fields.get("stats") else {
        return Ok(false);
    };
    if raw_stats.get().trim() == "null" {
        return Ok(false);
    }
    let stats: BTreeMap<String, &RawValue> =
        serde_json::from_str(raw_stats.get()).map_err(io::Error::other)?;
    Ok(stats.contains_key(OVERENCUMBERED_NO_ATTACKS_STAT))
}

fn remove_overencumbered_stat(raw_player: &RawValue) -> io::Result<Option<Box<RawValue>>> {
    let mut fields: BTreeMap<String, Box<RawValue>> =
        serde_json::from_str(raw_player.get()).map_err(io::Error::other)?;
    let Some(raw_stats) = fields.get("stats") else {
        return Ok(None);
    };
    if raw_stats.get().trim() == "null" {
        return Ok(None);
    }
    let mut stats: BTreeMap<String, Box<RawValue>> =
        serde_json::from_str(raw_stats.get()).map_err(io::Error::other)?;
    if stats.remove(OVERENCUMBERED_NO_ATTACKS_STAT).is_none() {
        return Ok(None);
    }
    fields.insert(
        "stats".into(),
        to_raw_value(&stats).map_err(io::Error::other)?,
    );
    Ok(Some(to_raw_value(&fields).map_err(io::Error::other)?))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::GameRecordDirectory;
    use crate::checkpoint_io::sha256_hex;
    use std::fs;

    fn load_checkpoint(state: &Value) -> VerifiedCheckpoint {
        let root = tempfile::tempdir().unwrap();
        let game_id = state["game_id"].as_str().unwrap();
        let directory = root.path().join(game_id);
        fs::create_dir_all(&directory).unwrap();
        let hash = sha256_hex(&serde_json::to_vec(state).unwrap());
        fs::write(
            directory.join("manifest.json"),
            json!({
                "schema_version": 3,
                "game_id": game_id,
                "final_state_hash": hash
            })
            .to_string(),
        )
        .unwrap();
        fs::write(
            directory.join("checkpoint.json"),
            json!({
                "schema_version": 3,
                "kind": "authoritative-checkpoint",
                "state_hash": hash,
                "state": state
            })
            .to_string(),
        )
        .unwrap();
        GameRecordDirectory::open(root.path(), game_id)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap()
    }

    fn base_combat_state() -> Value {
        json!({
            "game_id": "combat-unit-test",
            "phase": "combat",
            "step": "end_combat",
            "turn_sequence": 5,
            "revision": 12,
            "event_sequence": 30,
            "active_player": "A",
            "turn_order": ["A", "B", "C"],
            "eliminated_players": ["C"],
            "players": {
                "A": { "in_game": true, "mana_pool": { "R": 2 }, "stats": { "p2_b1_16_overencumbered_no_attacks": { "turn_sequence": 5 }, "keep": 1 } },
                "B": { "in_game": true, "mana_pool": {}, "stats": {} },
                "C": { "in_game": false, "mana_pool": {}, "stats": { "p2_b1_16_overencumbered_no_attacks": { "turn_sequence": 5 } } }
            },
            "cards": {
                "atk": { "object_id": "atk", "ref": "p1", "attacking": "B", "blocking": null, "damage": 2, "tapped": true },
                "blk": { "object_id": "blk", "ref": "p2", "attacking": null, "blocking": "atk", "damage": 1 },
                "pw": { "object_id": "pw", "ref": "p3", "attacking": null, "blocking": null, "loyalty": 3 },
                "battle": { "object_id": "battle", "ref": "p4", "attacking": null, "blocking": null, "defense": 4 },
                "saga": { "object_id": "saga", "ref": "p6", "subtypes": ["saga"], "lore": 2 },
                "world": { "object_id": "world", "ref": "p7", "supertypes": ["world"] },
                "kindred_copy": { "object_id": "kindred_copy", "ref": "p8", "object_kind": "card_copy", "types": ["kindred", "creature"] },
                "dead_atk": { "object_id": "dead_atk", "ref": "p5", "attacking": "C", "blocking": null }
            },
            "combat": {
                "attackers": { "atk": "B", "dead_atk": "C" },
                "blockers": { "atk": ["blk"] },
                "defending_players": ["B", "C"],
                "detached_blocker_ids": ["b1", "b2"],
                "damage_sequence_id": "CD1",
                "first_strike_step": true,
                "damage_step_index": 1
            },
            "main_phase_extra_combats": {
                "schema_version": 1,
                "after_phase": "precombat_main",
                "turn_sequence": 5,
                "pending": [],
                "engaged": true,
                "combat_grant": "G1"
            },
            "delayed_triggers": [
                { "active": true, "condition": { "main_phase_combat_grant": "G1" }, "tag": "expire" },
                { "active": true, "condition": { "main_phase_combat_grant": "G2" }, "tag": "other" },
                { "active": false, "condition": { "main_phase_combat_grant": "G1" }, "tag": "inactive" }
            ],
            "events": [],
            "capabilities": {}
        })
    }

    fn combat_boundary(revision: u64, event_sequence: u64) -> StepManaBoundary {
        StepManaBoundary {
            phase: "combat".into(),
            step: "end_combat".into(),
            turn_sequence: 5,
            revision,
            event_sequence,
            active_player: Some("A".into()),
            turn_order: vec!["A".into(), "B".into(), "C".into()],
            reason: "step or phase ended".into(),
        }
    }

    #[test]
    fn overencumbered_stat_clearing_is_targeted_and_idempotent() {
        let with_lock = to_raw_value(&json!({
            "life": 40,
            "stats": {
                "p2_b1_16_overencumbered_no_attacks": {
                    "combat_active": true,
                    "turn_sequence": 3
                },
                "untouched_stat": 7
            }
        }))
        .unwrap();
        assert!(has_overencumbered_stat(&with_lock).unwrap());
        let cleared = remove_overencumbered_stat(&with_lock).unwrap().unwrap();
        assert!(!has_overencumbered_stat(&cleared).unwrap());
        let parsed: Value = serde_json::from_str(cleared.get()).unwrap();
        assert_eq!(parsed["life"], 40);
        assert_eq!(parsed["stats"], json!({ "untouched_stat": 7 }));
        assert!(remove_overencumbered_stat(&cleared).unwrap().is_none());

        let no_stats = to_raw_value(&json!({ "life": 40 })).unwrap();
        assert!(!has_overencumbered_stat(&no_stats).unwrap());
        assert!(remove_overencumbered_stat(&no_stats).unwrap().is_none());

        let null_stats = to_raw_value(&json!({ "life": 40, "stats": null })).unwrap();
        assert!(!has_overencumbered_stat(&null_stats).unwrap());
        assert!(remove_overencumbered_stat(&null_stats).unwrap().is_none());
    }

    #[test]
    fn event_visibility_and_next_event_id_enforce_contract() {
        let seats = vec!["A".into(), "B".into()];
        assert_eq!(
            event_visibility(&seats),
            vec!["A", "B", "arbiter", "analyst", "spectator"]
        );
        assert_eq!(next_event_id(41, "overflow").unwrap(), 42);
        assert!(next_event_id(u64::MAX, "overflow").is_err());
    }

    #[test]
    fn fresh_combat_validates_detached_blockers_and_preserves_legacy_shape() {
        let legacy = to_raw_value(&json!({ "attackers": {} })).unwrap();
        let reset = fresh_combat(&legacy, Some("CD9".into()), vec!["B".into()]).unwrap();
        assert!(reset.get("detached_blocker_ids").is_none());
        assert_eq!(reset["damage_sequence_id"], "CD9");
        assert_eq!(reset["defending_players"], json!(["B"]));

        let modern = to_raw_value(&json!({ "detached_blocker_ids": ["a", "b"] })).unwrap();
        let reset_modern = fresh_combat(&modern, None, Vec::new()).unwrap();
        assert_eq!(reset_modern["detached_blocker_ids"], json!([]));

        for bad in [
            json!(["b", "a"]),
            json!(["a", "a"]),
            json!([""]),
        ] {
            let raw = to_raw_value(&json!({ "detached_blocker_ids": bad })).unwrap();
            assert!(fresh_combat(&raw, None, Vec::new()).is_err());
        }
    }

    #[test]
    fn combat_end_cleans_roles_triggers_and_eliminated_seat_stats_preserving_draft_edits() {
        let state = base_combat_state();
        let before = load_checkpoint(&state);
        let boundary = combat_boundary(13, 30);
        let prepared = prepare_combat_end(&before, &boundary, 31, Some("G1")).unwrap();
        assert_eq!(prepared.event.id, 32);
        assert_eq!(prepared.event.changed_objects, vec!["atk", "blk", "dead_atk"]);
        assert_eq!(prepared.delayed_trigger_updates.len(), 1);
        assert!(prepared.delayed_trigger_updates.contains_key(&0));

        // Simulate an earlier mana drain on the same draft before applying combat_end.
        let mut draft = before.draft();
        let mut players_after_mana = state["players"].clone();
        players_after_mana["A"]["mana_pool"] = json!({});
        draft.set("players", &players_after_mana).unwrap();
        prepared.apply(&before, &mut draft).unwrap();

        let encoded: Value = serde_json::from_slice(&draft.encode().unwrap().bytes).unwrap();
        let after = &encoded["state"];
        assert_eq!(after["players"]["A"]["mana_pool"], json!({}));
        assert_eq!(after["players"]["A"]["stats"], json!({ "keep": 1 }));
        assert_eq!(after["players"]["C"]["stats"], json!({}));
        assert_eq!(after["cards"]["atk"]["attacking"], Value::Null);
        assert_eq!(after["cards"]["atk"]["damage"], 2);
        assert_eq!(after["cards"]["blk"]["blocking"], Value::Null);
        assert_eq!(after["cards"]["pw"]["loyalty"], 3);
        assert_eq!(after["cards"]["battle"]["defense"], 4);
        assert_eq!(after["cards"]["dead_atk"]["attacking"], Value::Null);
        assert_eq!(after["delayed_triggers"][0]["active"], false);
        assert_eq!(after["delayed_triggers"][1]["active"], true);
        assert_eq!(after["delayed_triggers"][2]["active"], false);
        assert_eq!(after["combat"]["detached_blocker_ids"], json!([]));
        assert_eq!(after["combat"]["attackers"], json!({}));
        assert_eq!(after["event_sequence"], 32);

        // Regressed revision, wrong expiring grant, and backward event cursor all fail closed.
        assert!(prepare_combat_end(&before, &combat_boundary(11, 30), 31, Some("G1")).is_err());
        assert!(prepare_combat_end(&before, &boundary, 29, Some("G1")).is_err());
        assert!(prepare_combat_end(&before, &boundary, 31, Some("WRONG")).is_err());
        assert!(combat_grant_matches(
            json!({ "main_phase_combat_grant": "G1" }).as_object().unwrap(),
            "G1"
        ));
        assert!(!combat_grant_matches(
            json!({ "other": "G1" }).as_object().unwrap(),
            "G1"
        ));
    }
}
