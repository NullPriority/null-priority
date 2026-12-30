//! Browser v3 readout for the resident, empty-table priority profile.

use crate::checkpoint_io::{
    hex_encode, invalid, is_json_object, pilot_principal, read_member_with, read_optional_member,
    unsupported,
};
use crate::{
    GameEvent, NativePriorityGame, NativePriorityRules, PriorityGrant, VerifiedCheckpoint,
};
use _quorune_rules_native::projection_delta::{self, DiffTree, Shape, Slot, Tree};
use ring::digest::{SHA256, digest};
use serde::Deserialize;
use serde_json::{Map, Value, json};
use std::{
    collections::HashMap,
    io::{self, BufRead},
    sync::Arc,
};

#[derive(Default)]
pub struct ResidentBrowserView {
    retained_events: Option<Vec<ObservationEvent>>,
    cursors: HashMap<String, Cursor>,
    snapshot_revision: Option<u64>,
    snapshots: HashMap<Option<String>, Snapshot>,
}

#[derive(Clone)]
struct Snapshot {
    state: Arc<Value>,
    hash: String,
    seat: Option<String>,
}

#[derive(Deserialize)]
pub(crate) struct ObservationEvent {
    id: u64,
    revision: u64,
    actor: Option<String>,
    code: String,
    summary: Option<String>,
    visibility: Vec<String>,
    importance: i64,
    changed_objects: Vec<String>,
}

impl From<&GameEvent> for ObservationEvent {
    fn from(event: &GameEvent) -> Self {
        Self {
            id: event.id,
            revision: event.revision,
            actor: event.actor.clone(),
            code: event.code.clone(),
            summary: Some(event.summary.clone()),
            visibility: event.visibility.clone(),
            importance: event.importance,
            changed_objects: event.changed_objects.clone(),
        }
    }
}

struct Cursor {
    principal: String,
    number: u64,
    last_event: u64,
    hash: String,
    state: Arc<Value>,
}

impl ResidentBrowserView {
    pub fn observe<R: NativePriorityRules>(
        &mut self,
        game: &NativePriorityGame<R>,
        seat: Option<&str>,
        cursor_key: &str,
        full: bool,
    ) -> io::Result<Value> {
        let checkpoint = game.projection_checkpoint();
        if !game.is_active() {
            return Err(unsupported(
                "Browser projection requires the active quiet profile",
            ));
        }
        let current = self.snapshot(checkpoint, seat)?;
        let state = current.state.as_ref();
        let seat = current.seat.as_deref();
        let principal = seat.map_or_else(|| "spectator".to_owned(), pilot_principal);
        let grant = game.priority_grant(&principal).map(decision).transpose()?;
        if self.retained_events.is_none() {
            self.retained_events = Some(read_retained_events(game)?);
        }
        let events = self.retained_events.as_deref().unwrap_or_default();
        let (_, live) = game.projection_event_history();

        let previous = self
            .cursors
            .get(cursor_key)
            .filter(|cursor| cursor.principal == principal);
        let hash = current.hash;
        let number = previous.map_or(1, |cursor| cursor.number.saturating_add(1));
        let edits = previous.filter(|_| !full).and_then(|cursor| {
            if Arc::ptr_eq(&cursor.state, &current.state) {
                Some(Vec::new())
            } else {
                diff(&cursor.state, state)
            }
        });
        let mut packet = match (previous, edits) {
            (Some(cursor), Some(patch)) => json!({
                "mode": "delta", "base": cursor.hash, "rev": state["rev"], "event": state["event"], "patch": patch,
            }),
            _ => json!({"mode": "full", "base": null, "state": state}),
        };
        packet["v"] = json!("3.0");
        packet["principal"] = json!(principal);
        packet["pkt"] = json!(number);
        packet["view"] = json!(hash);
        packet["view_revision"] = state["rev"].clone();
        packet["decision"] = grant.unwrap_or(Value::Null);
        let rows = project_events(
            events.iter().chain(live).rev(),
            state,
            seat,
            &principal,
            previous.map_or(0, |cursor| cursor.last_event),
        )?;
        if !rows.is_empty() {
            packet["events"] = json!(rows);
        }
        let (commands, decisions) = game.journal_counts();
        let priority = state["turn"]["priority"].as_str();
        let pending = priority
            .map(pilot_principal)
            .filter(|principal| game.priority_grant(principal).is_some());
        let lifecycle = json!({
            "game_id": state["game"]["id"], "status": "active", "state_revision": state["rev"],
            "turn_sequence": state["turn"]["seq"], "active_player": state["turn"]["active"],
            "phase": state["turn"]["phase"], "step": state["turn"]["step"],
            "pending_principals": pending.into_iter().collect::<Vec<_>>(),
            "game_over": false, "winner": null, "draw": false, "pause_reason": null,
            "commands": commands, "decisions": decisions, "events": events.len() + live.len(),
            "loop_version": 0, "loop_pending": false, "loop_holds": [], "loop_result": null,
            "persistence": {"pending": false, "pending_seconds": null, "last_total_seconds": null,
                "last_authoritative_seconds": null, "last_derived_review_seconds": null},
        });
        self.cursors.insert(
            cursor_key.into(),
            Cursor {
                principal,
                number,
                hash,
                last_event: state["event"].as_u64().unwrap_or_default(),
                state: current.state,
            },
        );
        Ok(json!({"packet": packet, "lifecycle": lifecycle}))
    }

    pub fn drop_cursor(&mut self, key: &str) {
        self.cursors.remove(key);
    }

    fn snapshot(
        &mut self,
        checkpoint: &VerifiedCheckpoint,
        seat: Option<&str>,
    ) -> io::Result<Snapshot> {
        if self.snapshot_revision != Some(checkpoint.revision()) {
            self.snapshots.clear();
            self.snapshot_revision = Some(checkpoint.revision());
        }
        let key = seat.map(str::to_owned);
        if let Some(snapshot) = self.snapshots.get(&key) {
            return Ok(snapshot.clone());
        }
        let (state, seat) = snapshot(checkpoint, seat)?;
        let hash = hex_encode(
            &digest(
                &SHA256,
                &serde_json::to_vec(&state).map_err(io::Error::other)?,
            )
            .as_ref()[..10],
        );
        let snapshot = Snapshot {
            state: Arc::new(state),
            hash,
            seat: seat.map(str::to_owned),
        };
        self.snapshots.insert(key, snapshot.clone());
        Ok(snapshot)
    }
}

fn read_retained_events<R: NativePriorityRules>(
    game: &NativePriorityGame<R>,
) -> io::Result<Vec<ObservationEvent>> {
    let (opened_at, _) = game.projection_event_history();
    let mut history: Vec<ObservationEvent> = Vec::new();
    if let Some(journal) = game.projection_events()? {
        for line in journal.lines() {
            let line = line?;
            if line.trim().is_empty() {
                continue;
            }
            if !is_json_object(&line) {
                return Err(invalid("Invalid event journal row"));
            }
            // Rows committed since this owner opened come from its live history.
            let event: ObservationEvent = serde_json::from_str(&line).map_err(io::Error::other)?;
            if event.id > opened_at {
                break;
            }
            if history.last().is_some_and(|prior| event.id <= prior.id)
                || event.revision > game.revision()
            {
                return Err(unsupported(
                    "The event journal is outside the resident revision",
                ));
            }
            history.push(event);
        }
    }
    Ok(history)
}

fn project_events<'a>(
    timeline: impl Iterator<Item = &'a ObservationEvent>,
    state: &Value,
    seat: Option<&str>,
    principal: &str,
    after: u64,
) -> io::Result<Vec<Value>> {
    let players = state["players"]
        .as_object()
        .expect("projected players are an object");
    let mut rows = Vec::new();
    for event in timeline.take_while(|event| event.id > after) {
        let is_public = event.code != "card.draw.private"
            && (event.visibility.is_empty()
                || event.visibility.iter().any(|entry| entry == "spectator")
                || (!players.is_empty()
                    && players.keys().all(|key| event.visibility.contains(key))));
        let visible = seat.map_or(is_public, |seat| {
            if event.code == "card.draw.private" && event.visibility.is_empty() {
                return false;
            }
            event.visibility.is_empty()
                || event
                    .visibility
                    .iter()
                    .any(|entry| entry == seat || entry == principal)
        });
        if !visible || (event.importance <= 0 && event.code != "decision.response") {
            continue;
        }
        if !matches!(
            event.code.as_str(),
            "priority.pass" | "decision.response" | "step.begin" | "mana.empty"
        ) || event.importance >= 3
            || !event.changed_objects.is_empty()
        {
            return Err(unsupported("The event requires the full browser projector"));
        }
        let summary = event
            .summary
            .as_deref()
            .ok_or_else(|| unsupported("The event needs a summary derived from the full rules"))?;
        let mut row = json!({"id": event.id, "c": event.code, "a": event.actor, "s": summary});
        if is_public {
            row["pub"] = json!(true);
        }
        rows.push(row);
        if rows.len() == 24 {
            break;
        }
    }
    rows.reverse();
    Ok(rows)
}

fn snapshot<'a>(
    checkpoint: &VerifiedCheckpoint,
    seat: Option<&'a str>,
) -> io::Result<(Value, Option<&'a str>)> {
    let cards = member(checkpoint, "cards")?;
    let stack = member(checkpoint, "stack")?;
    let phase = member(checkpoint, "phase")?;
    let step = member(checkpoint, "step")?;
    if !cards.as_object().is_some_and(Map::is_empty)
        || !stack.as_array().is_some_and(Vec::is_empty)
        || !matches!(
            (phase.as_str(), step.as_str()),
            (Some("precombat_main"), Some("main")) | (Some("combat"), Some("beginning_combat"))
        )
    {
        return Err(unsupported(
            "This board requires the full browser projector",
        ));
    }

    if read_optional_member::<bool>(checkpoint, "game_over")? == Some(true)
        || read_optional_member::<Value>(checkpoint, "winner")?.is_some_and(|value| !value.is_null())
    {
        return Err(unsupported(
            "This board requires the full browser projector",
        ));
    }
    let seats = member(checkpoint, "players")?;
    let seats = seats
        .as_object()
        .ok_or_else(|| unsupported("Missing resident players"))?;
    let seat = if let Some(seat) = seat {
        let player = seats.get(seat).ok_or_else(|| {
            unsupported("The authenticated seat is absent from the resident board")
        })?;
        is_in_game(player)?.then_some(seat)
    } else {
        None
    };
    let active = member(checkpoint, "active_player")?;
    let active_player = active.as_str().and_then(|name| seats.get(name));
    let mut players = Map::new();
    for (name, player) in seats {
        if !player.is_object() {
            return Err(unsupported("Malformed resident player"));
        }
        let in_game = is_in_game(player)?;
        // This profile has neither continuous effects nor card zones. Decline
        // state that needs additional player projection rules.
        let complex = [
            "counters",
            "commander_damage_received",
            "dungeon_journey",
            "attachments",
        ];
        if complex.into_iter().any(|key| !empty(&player[key]))
            || ["restricted_mana", "sticker_access", "citys_blessing"]
                .into_iter()
                .any(|key| !empty(&player["stats"][key]))
            || match &player["zones"] {
                Value::Null => false,
                Value::Object(zones) => zones.values().any(|zone| !empty(zone)),
                _ => true,
            }
        {
            return Err(unsupported(
                "This player state requires the full browser projector",
            ));
        }
        let mana = player["mana_pool"]
            .as_object()
            .into_iter()
            .flatten()
            .filter(|(_, value)| value.as_i64().is_some_and(|amount| amount != 0))
            .map(|(name, value)| (name.clone(), value.clone()))
            .collect::<Map<_, _>>();
        let mut projected = json!({
            "life": player["life"].as_i64().unwrap_or(40), "poison": player["poison"].as_i64().unwrap_or_default(),
            "energy": player["energy"].as_i64().unwrap_or_default(), "in": u8::from(in_game),
            "turns_begun": player["turns_begun"].as_u64().unwrap_or_default(), "hand_n": 0, "lib_n": 0,
            "mana": mana, "lands": player["land_plays_remaining"].as_u64().unwrap_or(1),
            "bf": [], "gy": [], "ex": [], "cmd": [],
        });
        if seat == Some(name) {
            projected["hand"] = json!([]);
        }
        players.insert(name.clone(), projected);
    }
    let combat = member(checkpoint, "combat")?;
    let mut game = json!({
        "id": member(checkpoint, "game_id")?, "over": false, "winner": null, "monarch": null,
    });
    if let Some(time) = read_optional_member::<Value>(checkpoint, "day_night")?
        && !time.is_null()
    {
        game["day_night"] = time;
    }
    Ok((
        json!({
            "rev": checkpoint.revision(), "event": member(checkpoint, "event_sequence")?, "game": game,
            "turn": {
                "seq": member(checkpoint, "turn_sequence")?, "active": active,
                "number": active_player.and_then(|player| player["turns_begun"].as_u64()).unwrap_or_default(),
                "phase": phase, "step": step, "priority": member(checkpoint, "priority_player")?,
                "passes": member(checkpoint, "priority_passes")?, "graveyard_activity": 0, "extra_q": [],
            },
            "players": players, "stack": [],
            "combat": {"atk": {}, "blk": {}, "damage_step": 0,
                "first_strike_step": u8::from(combat["first_strike_step"].as_bool().unwrap_or(false))},
        }),
        seat,
    ))
}

fn decision(grant: PriorityGrant<'_>) -> io::Result<Value> {
    if grant.legal_action_ids != ["pass"] {
        return Err(unsupported(
            "This decision requires the full browser action catalog",
        ));
    }
    let option = json!({"id":"pass", "action":"pass", "label":"Pass priority"});
    let mut visible = option.clone();
    visible["form"] = json!({"v": 1, "submit_label": "Pass priority", "fields": [
        {"name": "pass_turn_sequence", "label": "Current turn", "control": "turn_pass_scope", "required": false},
        {"name": "ignored_activation_ids", "label": "Ignored activation stops", "control": "turn_pass_ignored_activations", "required": false}
    ]});
    Ok(json!({
        "cap": grant.token, "id": grant.decision_id, "kind": "priority", "actor": grant.actor,
        "allow": ["pass"], "legal_actions": [visible], "sim": 0,
        "ctx": {"stack": [], "legal": {"actions": [option], "cast": [], "lands": [], "abilities": [],
            "mana_abilities": [], "special_actions": [], "diagnostic": {"unpayable": [], "unresolved_cost_semantics": []}},
            "yield_modes": ["none"]}
    }))
}

fn member(checkpoint: &VerifiedCheckpoint, name: &'static str) -> io::Result<Value> {
    read_member_with(checkpoint, name, || {
        unsupported("Missing resident projection field")
    })
}

fn is_in_game(player: &Value) -> io::Result<bool> {
    match player.get("in_game") {
        None => Ok(true),
        Some(Value::Bool(flag)) => Ok(*flag),
        Some(_) => Err(unsupported("Malformed player in_game flag")),
    }
}

fn empty(value: &Value) -> bool {
    value.is_null()
        || value == &Value::Bool(false)
        || value.as_array().is_some_and(Vec::is_empty)
        || value.as_object().is_some_and(Map::is_empty)
}

struct JsonTree;

impl Tree for JsonTree {
    type Value = Value;

    fn shape(&self, value: &Value) -> Option<Shape> {
        Some(match value {
            Value::Array(rows) => Shape::Array(rows.len()),
            Value::Object(_) => Shape::Object,
            _ => Shape::Scalar,
        })
    }

    fn child(&self, value: &Value, slot: Slot<'_>) -> Option<Value> {
        match slot {
            Slot::Index(index) => value.get(index).cloned(),
            Slot::Key(key) => value.get(key).cloned(),
        }
    }
}

impl DiffTree for JsonTree {
    fn keys(&self, value: &Value) -> Option<Vec<String>> {
        Some(value.as_object()?.keys().cloned().collect())
    }
    fn identical(&self, old: &Value, new: &Value) -> bool {
        std::ptr::eq(old, new)
    }
    fn scalar_equal(&self, old: &Value, new: &Value) -> Option<bool> {
        Some(old == new)
    }
    fn identity(&self, value: &Value) -> Option<Option<String>> {
        Some(value.get("id").and_then(Value::as_str).map(str::to_owned))
    }
    fn container_equal(&self, old: &Value, new: &Value) -> Option<bool> {
        Some(old == new)
    }
}

fn diff(old: &Value, new: &Value) -> Option<Vec<Value>> {
    projection_delta::diff(&JsonTree, old, new.clone(), "").map(|edits| {
        edits
            .into_iter()
            .map(|edit| {
                let mut row = json!({"op": edit.operation.name(), "path": edit.path});
                if let Some(value) = edit.value {
                    row["value"] = value;
                }
                row
            })
            .collect()
    })
}
