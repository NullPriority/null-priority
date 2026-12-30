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

fn is_private_event_code(code: &str) -> bool {
    matches!(
        code,
        "card.draw.private"
            | "decision.response"
            | "library.scry"
            | "library.surveil"
            | "library.explore"
            | "library.search"
            | "hand.inspect"
    )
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
        let private = is_private_event_code(&event.code);
        let is_public = !private
            && (event.visibility.is_empty()
                || event.visibility.iter().any(|entry| entry == "spectator")
                || (!players.is_empty()
                    && players.keys().all(|key| event.visibility.contains(key))));
        let visible = seat.map_or(is_public, |seat| {
            if private && event.visibility.is_empty() {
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

#[cfg(feature = "native-game")]
#[allow(dead_code)]
pub(crate) mod projection {
    use crate::checkpoint_io::pilot_seat;
    use crate::decision::domains::{
        ChooseCardsApnapOp, LibraryPartitionKind, PromptFamily, card_type_label,
        classify_prompt_family, is_copy_object_kind, parse_attack_aim_id, parse_cost_slot_index,
    };
    use crate::decision::is_concede_action;
    use _quorune_rules_native::game::artifacts::{CardType, Keyword};
    use serde_json::{Map, Value, json};
    use std::collections::{BTreeMap, BTreeSet, HashMap};

    const PUBLIC_FACE_DOWN_KEYS: [&str; 18] = [
        "id",
        "owner",
        "ctl",
        "tap",
        "fd",
        "face_down",
        "phased_out",
        "protect",
        "t",
        "k",
        "p",
        "q",
        "ctr",
        "dmg",
        "at",
        "paired_with",
        "foretold",
        "tok",
    ];

    const FORETOLD_PUBLIC_KEYS: [&str; 7] = [
        "id",
        "owner",
        "ctl",
        "fd",
        "face_down",
        "phased_out",
        "foretold",
    ];

    fn is_face_down_flag(card: &Map<String, Value>) -> bool {
        card.get("fd")
            .is_some_and(|v| v.as_i64() == Some(1) || v.as_bool() == Some(true))
            || card.get("face_down").and_then(Value::as_bool) == Some(true)
    }

    fn is_foretold_card(card: &Map<String, Value>) -> bool {
        card.get("foretold").and_then(Value::as_bool) == Some(true)
    }

    fn has_visible_name(card: &Map<String, Value>) -> bool {
        let valid = |value: Option<&Value>| {
            value
                .and_then(Value::as_str)
                .map(str::trim)
                .is_some_and(|s| !s.is_empty() && s != "?")
        };
        valid(card.get("n")) || valid(card.get("name"))
    }

    pub(crate) fn is_unauthorized_face_down(card: &Value, principal: &str) -> bool {
        let Some(obj) = card.as_object() else {
            return false;
        };
        if !is_face_down_flag(obj) {
            return false;
        }
        if principal == "spectator" || !has_visible_name(obj) {
            return true;
        }
        let Some(viewer_seat) = pilot_seat(principal) else {
            return true;
        };
        if is_foretold_card(obj) {
            return obj.get("owner").and_then(Value::as_str) != Some(viewer_seat);
        }
        let owns = obj.get("owner").and_then(Value::as_str) == Some(viewer_seat);
        let controls = obj.get("ctl").and_then(Value::as_str) == Some(viewer_seat);
        !(owns || controls)
    }

    pub(crate) fn face_down_placeholder(card: &Value) -> &'static str {
        if card
            .as_object()
            .is_some_and(is_foretold_card)
        {
            "Foretold card"
        } else {
            "Face-down card"
        }
    }

    pub(crate) fn sanitize_face_down_card(card: &Value, principal: &str) -> Value {
        if !is_unauthorized_face_down(card, principal) {
            return card.clone();
        }
        let Some(obj) = card.as_object() else {
            return card.clone();
        };
        let allowlist: &[&str] = if is_foretold_card(obj) {
            &FORETOLD_PUBLIC_KEYS
        } else {
            &PUBLIC_FACE_DOWN_KEYS
        };
        let mut safe = Map::new();
        safe.insert("n".into(), json!("?"));
        for &key in allowlist {
            if let Some(value) = obj.get(key) {
                safe.insert(key.into(), value.clone());
            }
        }
        Value::Object(safe)
    }

    pub(crate) fn redact_player_view(
        player_seat: &str,
        player: &Value,
        viewer_principal: &str,
    ) -> Value {
        let Some(obj) = player.as_object() else {
            return player.clone();
        };
        let is_self = pilot_seat(viewer_principal) == Some(player_seat);
        let mut out = Map::new();
        for (key, value) in obj {
            match key.as_str() {
                "hand" if !is_self => continue,
                "bf" | "gy" | "ex" | "cmd" | "hand" | "known_hand" | "known_top" => {
                    if let Some(cards) = value.as_array() {
                        let redacted: Vec<Value> = cards
                            .iter()
                            .map(|card| sanitize_face_down_card(card, viewer_principal))
                            .collect();
                        out.insert(key.clone(), Value::Array(redacted));
                    } else {
                        out.insert(key.clone(), value.clone());
                    }
                }
                _ => {
                    out.insert(key.clone(), value.clone());
                }
            }
        }
        Value::Object(out)
    }

    pub(crate) fn format_attack_aim_label(value: &str, base_label: Option<&str>) -> Option<String> {
        let parsed = parse_attack_aim_id(value)?;
        let role_label = parsed.role.display_label();
        let cleaned = base_label.map(str::trim).unwrap_or_default();
        if cleaned.is_empty() || cleaned == value || parse_attack_aim_id(cleaned).is_some() {
            return Some(format!("Attack as {role_label}"));
        }
        let suffix = format!("({role_label})");
        if cleaned
            .to_ascii_lowercase()
            .ends_with(&suffix.to_ascii_lowercase())
        {
            Some(cleaned.to_owned())
        } else {
            Some(format!("{cleaned} {suffix}"))
        }
    }

    pub(crate) fn safe_projected_label(
        card: Option<&Value>,
        projected_label: Option<&str>,
        principal: &str,
        option_ref: &str,
    ) -> String {
        if let Some(card) = card
            && is_unauthorized_face_down(card, principal)
        {
            let placeholder = face_down_placeholder(card);
            return format_attack_aim_label(option_ref, Some(placeholder))
                .unwrap_or_else(|| placeholder.to_owned());
        }
        if let Some(aim_label) = format_attack_aim_label(option_ref, projected_label) {
            return aim_label;
        }
        projected_label
            .unwrap_or("Unavailable object")
            .to_owned()
    }

    pub(crate) fn is_battle_protector_decision(kind: &str, ctx: &Value) -> bool {
        matches!(
            kind,
            "battle_protector" | "state.battle_protector" | "battle.enter_protector"
        ) || ctx.get("operation").and_then(Value::as_str) == Some("battle_protector")
    }

    pub(crate) fn native_decision_detail(kind: &str, ctx: &Value) -> String {
        if let Some(instruction) = ctx
            .get("instruction")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
        {
            return instruction.to_owned();
        }
        if is_battle_protector_decision(kind, ctx) {
            return "Choose an eligible player to protect this battle.".into();
        }
        if let Some(prompt) = ctx
            .get("prompt")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
        {
            return prompt.to_owned();
        }
        match classify_prompt_family(kind) {
            Ok(PromptFamily::MulliganDeclare) => {
                "Choose whether to keep this hand or mulligan.".into()
            }
            Ok(PromptFamily::MadnessCastChoice) => {
                "Choose whether to cast this card for its madness cost.".into()
            }
            Ok(PromptFamily::ControlledAttachmentSet) => {
                "Choose controlled attachments to apply.".into()
            }
            Ok(PromptFamily::AttackTax) => {
                "Pay the required mana to attack with the declared creatures.".into()
            }
            Ok(PromptFamily::OptionalEffect) => "Choose whether to apply this effect.".into(),
            Ok(PromptFamily::ReplacementOrder(_)) => {
                "Choose the order in which to apply replacement effects.".into()
            }
            _ => String::new(),
        }
    }

    fn is_generic_slot_label(label: &str, name: &str) -> bool {
        let trimmed = label.trim();
        if trimmed.is_empty() || trimmed == name {
            return true;
        }
        trimmed
            .strip_prefix("Choice ")
            .or_else(|| trimmed.strip_prefix("choice "))
            .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
    }

    pub(crate) fn normalize_choice_form(
        form: &Value,
        principal: &str,
        cards: &HashMap<String, Value>,
        is_escape: bool,
    ) -> Value {
        let Some(form_obj) = form.as_object() else {
            return form.clone();
        };
        let Some(fields) = form_obj.get("fields").and_then(Value::as_array) else {
            return form.clone();
        };
        let field_names: BTreeSet<&str> = fields
            .iter()
            .filter_map(|f| f.get("name").and_then(Value::as_str))
            .collect();
        let mut partition_meta: HashMap<&str, (&'static str, bool)> = HashMap::new();
        for kind in [
            LibraryPartitionKind::Scry,
            LibraryPartitionKind::Surveil,
            LibraryPartitionKind::Explore,
        ] {
            let (slot_a, slot_b) = kind.slot_pair();
            if field_names.contains(slot_a) && field_names.contains(slot_b) {
                let (label_a, label_b) = match kind {
                    LibraryPartitionKind::Scry => (
                        "Scry — Keep on top of library",
                        "Scry — Put on bottom of library",
                    ),
                    LibraryPartitionKind::Surveil => (
                        "Surveil — Keep on top of library",
                        "Surveil — Put into graveyard",
                    ),
                    LibraryPartitionKind::Explore => (
                        "Explore — Keep on top of library",
                        "Explore — Put into graveyard",
                    ),
                };
                partition_meta.insert(slot_a, (label_a, true));
                partition_meta.insert(slot_b, (label_b, kind == LibraryPartitionKind::Scry));
            }
        }
        let mut out_fields = Vec::with_capacity(fields.len());
        for field in fields {
            let Some(mut field_obj) = field.as_object().cloned() else {
                out_fields.push(field.clone());
                continue;
            };
            let name = field_obj
                .get("name")
                .and_then(Value::as_str)
                .unwrap_or_default()
                .to_owned();
            let current_label = field_obj
                .get("label")
                .and_then(Value::as_str)
                .unwrap_or_default()
                .to_owned();
            if let Some(&(label, ordered)) = partition_meta.get(name.as_str()) {
                if is_generic_slot_label(&current_label, &name) {
                    field_obj.insert("label".into(), json!(label));
                }
                if ordered {
                    field_obj.insert("ordered".into(), json!(true));
                }
            } else if let Some(cost_idx) = parse_cost_slot_index(&name) {
                if is_generic_slot_label(&current_label, &name) {
                    let prefix = if is_escape {
                        "Escape exile card"
                    } else {
                        "Additional cost card"
                    };
                    field_obj.insert("label".into(), json!(format!("{prefix} {}", cost_idx + 1)));
                }
                field_obj
                    .entry("native_payment_role".to_owned())
                    .or_insert_with(|| json!("extension"));
            } else if name == "battle_protector" && is_generic_slot_label(&current_label, &name) {
                field_obj.insert("label".into(), json!("Battle protector"));
            }
            if field_obj.get("control").and_then(Value::as_str) == Some("targets")
                && let Some(schema) = field_obj.get_mut("schema").and_then(Value::as_object_mut)
                && let Some(mode_count) = schema.get("mode_count").and_then(Value::as_u64)
                && mode_count > 1
            {
                schema
                    .entry("min_modes".to_owned())
                    .or_insert_with(|| json!(mode_count));
                schema
                    .entry("max_modes".to_owned())
                    .or_insert_with(|| json!(mode_count));
            }
            if let Some(options) = field_obj.get_mut("options").and_then(Value::as_array_mut) {
                for option in options {
                    let Some(opt_obj) = option.as_object_mut() else {
                        continue;
                    };
                    let raw_value = opt_obj
                        .get("value")
                        .and_then(Value::as_str)
                        .unwrap_or_default()
                        .to_owned();
                    let raw_label = opt_obj
                        .get("label")
                        .and_then(Value::as_str)
                        .map(str::to_owned);
                    let card_ref = parse_attack_aim_id(&raw_value)
                        .map(|aim| aim.object_id)
                        .unwrap_or_else(|| raw_value.clone());
                    let card = cards.get(&card_ref);
                    if let Some(card) = card
                        && is_unauthorized_face_down(card, principal)
                    {
                        let safe_label =
                            safe_projected_label(Some(card), raw_label.as_deref(), principal, &raw_value);
                        opt_obj.insert("label".into(), json!(safe_label));
                    } else if let Some(formatted) =
                        format_attack_aim_label(&raw_value, raw_label.as_deref())
                    {
                        opt_obj.insert("label".into(), json!(formatted));
                    } else if let Some(lbl) = raw_label.as_deref()
                        && let Some(formatted) = format_attack_aim_label(lbl, None)
                    {
                        opt_obj.insert("label".into(), json!(formatted));
                    }
                }
            }
            out_fields.push(Value::Object(field_obj));
        }
        let mut out = form_obj.clone();
        out.insert("fields".into(), Value::Array(out_fields));
        Value::Object(out)
    }

    pub(crate) fn sanitize_decision_payload(
        decision: &Value,
        viewer_principal: &str,
        cards: &HashMap<String, Value>,
    ) -> Value {
        let Some(mut obj) = decision.as_object().cloned() else {
            return decision.clone();
        };
        let actor = obj
            .get("actor")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_owned();
        let is_actor = !actor.is_empty() && pilot_seat(viewer_principal) == Some(actor.as_str());
        if !is_actor {
            if let Some(allow) = obj.get_mut("allow").and_then(Value::as_array_mut) {
                allow.retain(|entry| entry.as_str().is_none_or(|name| !is_concede_action(name)));
            }
            if let Some(ctx) = obj.get_mut("ctx").and_then(Value::as_object_mut)
                && let Some(previews) = ctx.get("preview_cards").and_then(Value::as_array)
            {
                let count = previews.len();
                ctx.insert("preview_cards".into(), json!([]));
                ctx.insert("redacted_preview_count".into(), json!(count));
            }
        } else if let Some(ctx) = obj.get_mut("ctx").and_then(Value::as_object_mut)
            && let Some(previews) = ctx.get_mut("preview_cards").and_then(Value::as_array_mut)
        {
            for preview in previews {
                *preview = sanitize_face_down_card(preview, viewer_principal);
            }
        }
        if let Some(actions) = obj.get_mut("legal_actions").and_then(Value::as_array_mut) {
            if !is_actor {
                actions.retain(|row| {
                    row.get("action")
                        .and_then(Value::as_str)
                        .is_none_or(|name| !is_concede_action(name))
                });
            }
            for row in actions {
                let Some(row_obj) = row.as_object_mut() else {
                    continue;
                };
                let is_escape = row_obj
                    .get("label")
                    .and_then(Value::as_str)
                    .is_some_and(|l| l.to_ascii_lowercase().contains("escape"));
                if let Some(form) = row_obj.get("form") {
                    let normalized =
                        normalize_choice_form(form, viewer_principal, cards, is_escape);
                    row_obj.insert("form".into(), normalized);
                }
            }
        }
        Value::Object(obj)
    }

    pub(crate) fn project_choose_cards_apnap(
        op: ChooseCardsApnapOp,
        actor: &str,
        viewer_principal: &str,
        cards: &[Value],
        min: usize,
        max: usize,
    ) -> Value {
        let operation = match op {
            ChooseCardsApnapOp::Discard => "discard",
            ChooseCardsApnapOp::Sacrifice => "sacrifice",
            ChooseCardsApnapOp::HandInspect => "hand_inspect",
        };
        let is_actor = pilot_seat(viewer_principal) == Some(actor);
        if op == ChooseCardsApnapOp::HandInspect && !is_actor {
            return json!({
                "operation": operation,
                "actor": actor,
                "min": min,
                "max": max,
                "preview_cards": [],
                "redacted_preview_count": cards.len(),
            });
        }
        let preview_cards: Vec<Value> = cards
            .iter()
            .map(|card| sanitize_face_down_card(card, viewer_principal))
            .collect();
        json!({
            "operation": operation,
            "actor": actor,
            "min": min,
            "max": max,
            "preview_cards": preview_cards,
        })
    }

    pub(crate) fn project_allocated_amounts(
        kind: &str,
        allocations: &BTreeMap<String, u64>,
        min_per_target: u64,
        min_total: u64,
        max_total: u64,
    ) -> Value {
        json!({
            "kind": kind,
            "allocations": allocations,
            "min_per_target": min_per_target,
            "min_total": min_total,
            "max_total": max_total,
        })
    }

    pub(crate) fn project_optional_payment(
        kind: &str,
        accept_id: &str,
        decline_id: &str,
        generic: u64,
        colored: &[(&str, u64)],
    ) -> Value {
        let mut cost = Map::new();
        if generic > 0 {
            cost.insert("generic".into(), json!(generic));
        }
        for &(symbol, amount) in colored {
            if amount > 0 {
                cost.insert(symbol.into(), json!(amount));
            }
        }
        json!({
            "kind": kind,
            "accept_id": accept_id,
            "decline_id": decline_id,
            "cost": cost,
        })
    }

    pub(crate) fn project_attack_tax(
        attackers: &[String],
        flat_generic: u64,
        per_attacker_generic: u64,
    ) -> Value {
        json!({
            "kind": "attack_tax",
            "attackers": attackers,
            "flat_generic": flat_generic,
            "per_attacker_generic": per_attacker_generic,
        })
    }

    pub(crate) fn project_equip_grant(
        source_id: &str,
        target_id: &str,
        cards: &HashMap<String, Value>,
        viewer_principal: &str,
    ) -> Value {
        json!({
            "kind": "equip_grant",
            "source": source_id,
            "source_label": safe_projected_label(cards.get(source_id), None, viewer_principal, source_id),
            "target": target_id,
            "target_label": safe_projected_label(cards.get(target_id), None, viewer_principal, target_id),
        })
    }

    pub(crate) fn project_block_only(
        allowed_attackers_by_blocker: &BTreeMap<String, BTreeSet<String>>,
    ) -> Value {
        json!({
            "kind": "block_only",
            "restrictions": allowed_attackers_by_blocker,
        })
    }

    pub(crate) fn project_replacement_order(ids: &[String], labels: &[String]) -> Value {
        let options: Vec<Value> = ids
            .iter()
            .zip(labels.iter())
            .map(|(id, label)| json!({"value": id, "label": label}))
            .collect();
        json!({
            "kind": "replacement_order",
            "ordered": true,
            "options": options,
        })
    }

    /// Format typed card types via the canonical `CardType` mapping (including `Battle` and `Kindred`).
    pub(crate) fn project_card_type_labels(types: &[CardType]) -> Vec<&'static str> {
        types.iter().copied().map(card_type_label).collect()
    }

    /// Format typed keywords via `Keyword::label()` across all 56 variants (including all 40 S01 keywords).
    pub(crate) fn project_card_keywords(keywords: &[Keyword]) -> Vec<&'static str> {
        keywords.iter().copied().map(Keyword::label).collect()
    }

    /// Public badge label for non-card objects (`token`, `spell_copy`, `card_copy`, `copy`, `emblem`, `dungeon`).
    pub(crate) fn project_object_kind_badge(object_kind: &str) -> Option<&'static str> {
        if is_copy_object_kind(object_kind) {
            return Some(match object_kind {
                "spell_copy" => "Spell copy",
                "card_copy" => "Card copy",
                _ => "Copy",
            });
        }
        match object_kind {
            "token" => Some("Token"),
            "emblem" => Some("Emblem"),
            "dungeon" => Some("Dungeon"),
            _ => None,
        }
    }

    /// Project World/Saga/Battle public metadata while failing closed for unauthorized face-down cards.
    pub(crate) fn project_world_saga_battle_badges(
        card: &Value,
        viewer_principal: &str,
    ) -> Value {
        if is_unauthorized_face_down(card, viewer_principal) {
            return json!({
                "redacted": true,
                "is_world": false,
                "is_saga": false,
                "is_battle": false,
            });
        }
        let Some(obj) = card.as_object() else {
            return json!({
                "is_world": false,
                "is_saga": false,
                "is_battle": false,
            });
        };
        let has_token = |key: &str, needle: &str| {
            obj.get(key)
                .and_then(Value::as_array)
                .is_some_and(|arr| {
                    arr.iter().any(|entry| {
                        entry
                            .as_str()
                            .is_some_and(|s| s.eq_ignore_ascii_case(needle))
                    })
                })
        };
        let is_world = has_token("supertypes", "world");
        let is_saga = has_token("subtypes", "saga");
        let is_battle = has_token("types", "battle")
            || obj
                .get("t")
                .and_then(Value::as_str)
                .is_some_and(|s| s.to_ascii_lowercase().contains("battle"));
        let mut out = Map::new();
        out.insert("is_world".into(), json!(is_world));
        out.insert("is_saga".into(), json!(is_saga));
        out.insert("is_battle".into(), json!(is_battle));
        if is_saga
            && let Some(lore) = obj.get("ctr").and_then(|c| c.get("lore"))
        {
            out.insert("lore".into(), lore.clone());
        }
        if is_battle {
            if let Some(defense) = obj.get("ctr").and_then(|c| c.get("defense")) {
                out.insert("defense".into(), defense.clone());
            }
            if let Some(protector) = obj.get("battle_protector") {
                out.insert("battle_protector".into(), protector.clone());
            }
        }
        Value::Object(out)
    }

    /// Redact stack entries for `viewer_principal`: hides face-down card identities
    /// and strips private `notes` for viewers other than the stack item's controller.
    pub(crate) fn redact_stack_entries(stack: &[Value], viewer_principal: &str) -> Vec<Value> {
        let viewer_seat = pilot_seat(viewer_principal);
        stack
            .iter()
            .map(|entry| {
                let Some(obj) = entry.as_object() else {
                    return entry.clone();
                };
                let mut safe = sanitize_face_down_card(entry, viewer_principal);
                if let Some(safe_obj) = safe.as_object_mut() {
                    let is_controller = viewer_seat.is_some()
                        && obj.get("ctl").or_else(|| obj.get("controller")).and_then(Value::as_str)
                            == viewer_seat;
                    if !is_controller {
                        safe_obj.remove("notes");
                    }
                }
                safe
            })
            .collect()
    }
}

#[cfg(all(test, feature = "native-game"))]
mod tests {
    use super::projection::*;
    use super::*;
    use crate::decision::domains::ChooseCardsApnapOp;
    use std::collections::{BTreeMap, BTreeSet};

    #[test]
    fn private_events_never_leak_to_spectators_or_other_seats() {
        let state = json!({"players": {"A": {}, "B": {}}});
        let events = [
            ObservationEvent {
                id: 1,
                revision: 1,
                actor: Some("A".into()),
                code: "decision.response".into(),
                summary: Some("A passed".into()),
                visibility: Vec::new(),
                importance: 1,
                changed_objects: Vec::new(),
            },
            ObservationEvent {
                id: 2,
                revision: 1,
                actor: Some("A".into()),
                code: "card.draw.private".into(),
                summary: Some("A drew Secret".into()),
                visibility: vec!["A".into()],
                importance: 1,
                changed_objects: Vec::new(),
            },
            ObservationEvent {
                id: 3,
                revision: 1,
                actor: Some("A".into()),
                code: "priority.pass".into(),
                summary: Some("A passed priority.".into()),
                visibility: vec!["A".into(), "B".into(), "spectator".into()],
                importance: 1,
                changed_objects: Vec::new(),
            },
        ];
        // Spectator and other seats see only priority.pass; card.draw.private is hidden from them.
        let spec_rows = project_events(events.iter().rev(), &state, None, "spectator", 0).unwrap();
        assert_eq!(spec_rows.len(), 1);
        assert_eq!(spec_rows[0]["c"], "priority.pass");
        let b_rows = project_events(events.iter().rev(), &state, Some("B"), "pilot:B", 0).unwrap();
        assert_eq!(b_rows.len(), 1);
        assert_eq!(b_rows[0]["c"], "priority.pass");
        // Fast-path projector defers visible card.draw.private to the full browser projector.
        assert_eq!(
            project_events(events.iter().rev(), &state, Some("A"), "pilot:A", 0)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
        // Empty-visibility private event is hidden even from seat A, while scoped
        // decision.response (supported by the fast path) is visible only to seat A.
        let fast_path_events = [
            ObservationEvent {
                id: 1,
                revision: 1,
                actor: Some("A".into()),
                code: "decision.response".into(),
                summary: Some("A passed".into()),
                visibility: Vec::new(),
                importance: 1,
                changed_objects: Vec::new(),
            },
            ObservationEvent {
                id: 2,
                revision: 1,
                actor: Some("A".into()),
                code: "decision.response".into(),
                summary: Some("A acted".into()),
                visibility: vec!["A".into()],
                importance: 1,
                changed_objects: Vec::new(),
            },
            ObservationEvent {
                id: 3,
                revision: 1,
                actor: Some("A".into()),
                code: "priority.pass".into(),
                summary: Some("A passed priority.".into()),
                visibility: vec!["A".into(), "B".into(), "spectator".into()],
                importance: 1,
                changed_objects: Vec::new(),
            },
        ];
        assert_eq!(
            project_events(fast_path_events.iter().rev(), &state, None, "spectator", 0)
                .unwrap()
                .len(),
            1
        );
        assert_eq!(
            project_events(fast_path_events.iter().rev(), &state, Some("B"), "pilot:B", 0)
                .unwrap()
                .len(),
            1
        );
        let a_rows =
            project_events(fast_path_events.iter().rev(), &state, Some("A"), "pilot:A", 0).unwrap();
        assert_eq!(a_rows.len(), 2);
        assert!(a_rows.iter().all(|row| row["id"] != 1));
    }

    #[test]
    fn face_down_and_foretold_cards_strip_all_hidden_fields() {
        let morph = json!({
            "id": "m1", "owner": "A", "ctl": "A", "tap": 0, "fd": 1,
            "n": "Akroma, Angel of Fury", "cid": "secret-cid", "printing": "p1",
            "t": "Creature", "p": 2, "q": 2, "morph_cost": "{3}{R}{R}", "ward_cost": "{2}",
        });
        let spec_morph = sanitize_face_down_card(&morph, "spectator");
        assert_eq!(spec_morph["n"], "?");
        assert!(spec_morph.get("cid").is_none());
        assert!(spec_morph.get("printing").is_none());
        assert!(spec_morph.get("morph_cost").is_none());
        assert!(spec_morph.get("ward_cost").is_none());
        assert_eq!(spec_morph["p"], 2);
        let owner_morph = sanitize_face_down_card(&morph, "pilot:A");
        assert_eq!(owner_morph["n"], "Akroma, Angel of Fury");

        let foretold = json!({
            "id": "f1", "owner": "A", "ctl": "A", "fd": 1, "foretold": true,
            "n": "Doomskar", "cid": "secret-doom", "t": "Sorcery", "mana_cost": "{3}{W}{W}",
        });
        let opp_foretold = sanitize_face_down_card(&foretold, "pilot:B");
        assert_eq!(opp_foretold["n"], "?");
        assert!(opp_foretold.get("cid").is_none());
        assert!(opp_foretold.get("t").is_none());
        assert!(opp_foretold.get("mana_cost").is_none());
        assert_eq!(face_down_placeholder(&foretold), "Foretold card");
    }

    #[test]
    fn player_redaction_and_decision_sanitization_isolate_seats() {
        let player = json!({
            "life": 40, "hand_n": 2,
            "hand": [{"id": "h1", "n": "Secret Card"}],
            "bf": [{"id": "m1", "owner": "A", "ctl": "A", "fd": 1, "n": "Hidden Morph"}],
        });
        let opp = redact_player_view("A", &player, "pilot:B");
        assert!(opp.get("hand").is_none());
        assert_eq!(opp["bf"][0]["n"], "?");

        let mut cards = HashMap::new();
        cards.insert(
            "42".into(),
            json!({"id": "42", "owner": "A", "ctl": "A", "fd": 1, "n": "Secret PW"}),
        );
        let decision = json!({
            "actor": "A",
            "allow": ["pass", "concede", "concede_self"],
            "ctx": {"preview_cards": [{"id": "p1", "n": "Scry Top Secret"}]},
            "legal_actions": [
                {
                    "id": "pass", "action": "pass", "label": "Escape cast",
                    "form": {"v": 1, "fields": [
                        {"name": "surveil_top", "label": "Choice 1", "control": "refs"},
                        {"name": "surveil_graveyard", "label": "Choice 2", "control": "refs"},
                        {"name": "cost_0", "label": "Choice 3", "control": "refs"},
                        {"name": "battle_protector", "label": "Choice 4", "control": "refs"},
                        {"name": "t", "control": "targets", "schema": {"mode_count": 2}},
                        {"name": "aims", "control": "refs", "options": [
                            {"value": "aim:42:3:planeswalker", "label": "Secret PW"}
                        ]},
                    ]},
                },
                {"id": "concede", "action": "concede"},
                {"id": "concede_self", "action": "concede_self"},
            ],
        });
        let opp_dec = sanitize_decision_payload(&decision, "pilot:B", &cards);
        assert_eq!(opp_dec["allow"], json!(["pass"]));
        assert_eq!(opp_dec["legal_actions"].as_array().unwrap().len(), 1);
        assert_eq!(opp_dec["ctx"]["preview_cards"], json!([]));
        assert_eq!(opp_dec["ctx"]["redacted_preview_count"], 1);
        let fields = opp_dec["legal_actions"][0]["form"]["fields"].as_array().unwrap();
        assert_eq!(fields[0]["label"], "Surveil — Keep on top of library");
        assert_eq!(fields[0]["ordered"], true);
        assert_eq!(fields[2]["label"], "Escape exile card 1");
        assert_eq!(fields[3]["label"], "Battle protector");
        assert_eq!(fields[4]["schema"]["min_modes"], 2);
        assert_eq!(fields[4]["schema"]["max_modes"], 2);
        assert_eq!(fields[5]["options"][0]["label"], "Face-down card (Planeswalker)");
    }

    #[test]
    fn domain_projectors_emit_expected_shapes() {
        let apnap = project_choose_cards_apnap(
            ChooseCardsApnapOp::HandInspect,
            "A",
            "spectator",
            &[json!({"id": "c1", "n": "Hidden"})],
            1,
            1,
        );
        assert_eq!(apnap["preview_cards"], json!([]));
        assert_eq!(apnap["redacted_preview_count"], 1);

        let alloc = project_allocated_amounts("damage", &BTreeMap::from([("t1".into(), 3)]), 1, 3, 3);
        assert_eq!(alloc["allocations"]["t1"], 3);

        let ward = project_optional_payment("ward", "apply", "decline", 2, &[("U", 1)]);
        assert_eq!(ward["cost"], json!({"generic": 2, "U": 1}));

        let tax = project_attack_tax(&["a1".into()], 1, 2);
        assert_eq!(tax["per_attacker_generic"], 2);

        let equip = project_equip_grant("eq1", "cr1", &HashMap::new(), "pilot:A");
        assert_eq!(equip["kind"], "equip_grant");

        let block = project_block_only(&BTreeMap::from([("b1".into(), BTreeSet::from(["a1".into()]))]));
        assert_eq!(block["kind"], "block_only");

        let repl = project_replacement_order(&["replacement:0".into()], &["First".into()]);
        assert_eq!(repl["ordered"], true);
        assert!(is_battle_protector_decision("state.battle_protector", &json!({})));
        assert!(is_battle_protector_decision("battle_protector", &json!({})));
        assert_eq!(
            native_decision_detail("state.battle_protector", &json!({})),
            "Choose an eligible player to protect this battle."
        );
        assert_eq!(
            native_decision_detail("mulligan.declare", &json!({})),
            "Choose whether to keep this hand or mulligan."
        );
    }

    #[test]
    fn sweep2_badges_keywords_and_stack_redaction_protect_hidden_info() {
        use _quorune_rules_native::game::artifacts::{CardType, Keyword};

        assert_eq!(
            project_card_type_labels(&[CardType::Kindred, CardType::Battle]),
            vec!["Kindred", "Battle"]
        );
        assert_eq!(
            project_card_keywords(&[Keyword::BattleCry, Keyword::SplitSecond, Keyword::Ward]),
            vec!["Battle cry", "Split second", "Ward"]
        );
        assert_eq!(project_object_kind_badge("spell_copy"), Some("Spell copy"));
        assert_eq!(project_object_kind_badge("card_copy"), Some("Card copy"));
        assert_eq!(project_object_kind_badge("copy"), Some("Copy"));
        assert_eq!(project_object_kind_badge("card"), None);

        let hidden_battle = json!({
            "id": "b1", "owner": "A", "ctl": "A", "fd": 1, "n": "Invasion Secret",
            "types": ["battle"], "subtypes": ["saga"], "supertypes": ["world"],
            "ctr": {"defense": 5, "lore": 2}, "battle_protector": "B",
        });
        let spec_badges = project_world_saga_battle_badges(&hidden_battle, "spectator");
        assert_eq!(spec_badges["redacted"], true);
        assert_eq!(spec_badges["is_world"], false);
        assert_eq!(spec_badges["is_saga"], false);
        assert_eq!(spec_badges["is_battle"], false);
        assert!(spec_badges.get("defense").is_none());
        assert!(spec_badges.get("battle_protector").is_none());
        let owner_badges = project_world_saga_battle_badges(&hidden_battle, "pilot:A");
        assert_eq!(owner_badges["is_world"], true);
        assert_eq!(owner_badges["is_saga"], true);
        assert_eq!(owner_badges["is_battle"], true);
        assert_eq!(owner_badges["defense"], 5);
        assert_eq!(owner_badges["lore"], 2);
        assert_eq!(owner_badges["battle_protector"], "B");

        let stack = [json!({
            "id": "s1", "owner": "A", "ctl": "A", "fd": 1,
            "n": "Hidden Morph Spell", "notes": "secret-target-plan",
        })];
        let opp_stack = redact_stack_entries(&stack, "pilot:B");
        assert_eq!(opp_stack[0]["n"], "?");
        assert!(opp_stack[0].get("notes").is_none());
        let owner_stack = redact_stack_entries(&stack, "pilot:A");
        assert_eq!(owner_stack[0]["n"], "Hidden Morph Spell");
        assert_eq!(owner_stack[0]["notes"], "secret-target-plan");
    }
}
