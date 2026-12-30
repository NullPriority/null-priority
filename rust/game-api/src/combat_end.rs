//! CR 511.3 combat cleanup before the next step begins.

use crate::checkpoint_io::{invalid, read_member, read_optional_member};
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
    attacking: Option<&'a str>,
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
    if (boundary.phase.as_str(), boundary.step.as_str()) != ("combat", "end_combat")
        || member::<String>(before, "phase")? != boundary.phase
        || member::<String>(before, "step")? != boundary.step
        || member::<u64>(before, "turn_sequence")? != boundary.turn_sequence
        || member::<Option<String>>(before, "active_player")? != boundary.active_player
        || member::<Vec<String>>(before, "turn_order")? != boundary.turn_order
        || sequence < boundary.event_sequence
    {
        return Err(invalid(
            "The checkpoint is outside its combat exit boundary",
        ));
    }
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
            if trigger.active
                && trigger
                    .condition
                    .get(contract::COMBAT_GRANT)
                    .and_then(Value::as_str)
                    == Some(grant)
            {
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
    let visibility = boundary
        .turn_order
        .iter()
        .cloned()
        .chain(["arbiter".into(), "analyst".into(), "spectator".into()])
        .collect();
    let event = GameEvent {
        id: sequence
            .checked_add(1)
            .ok_or_else(|| invalid("Combat event sequence overflow"))?,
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
}
