//! Administrative lifecycle transitions through the resident record owner.

use super::{GameLifecycle, NativePriorityGame, NativePriorityRules, member, unavailable};
use crate::HttpFailure;
use chrono::{SecondsFormat, Utc};
use serde_json::{Value, json};
use std::time::SystemTime;

pub enum AdministrativeTransition<'a> {
    Pause { reason: &'a str },
    Resume,
}

impl<R: NativePriorityRules> NativePriorityGame<R> {
    /// The browser index stores this control-plane status beside the state revision.
    pub fn browser_status(&self) -> &'static str {
        if self.controls.game_over {
            return "complete";
        }
        match self.lifecycle() {
            GameLifecycle::Created | GameLifecycle::InProgress => "active",
            GameLifecycle::Paused { .. } => "paused",
            GameLifecycle::Inactive("complete") => "complete",
            GameLifecycle::Inactive("aborted") => "aborted",
            GameLifecycle::Inactive(_) => "corrupt",
        }
    }

    /// Return public lifecycle metadata without deriving a player projection.
    pub fn lifecycle_summary(&self) -> Result<Value, HttpFailure> {
        let pending = if self.browser_status() == "aborted" {
            Vec::new()
        } else {
            let control = self.controls
                .for_actor(self.decisions.pending().map(|decision| decision.actor()))
                .map_err(|_| unavailable())?;
            self.decisions.pending_principals(control)
        };
        let pause = &self.manifest["pause_reason"];
        let pause = if self.browser_status() == "paused" && pause.is_object() {
            let kind = match (pause["kind"].as_str(), pause["source"].as_str()) {
                (Some("administrative_stop"), Some("codex_pilot")) => "codex_pilot",
                (kind, _) => kind.unwrap_or("paused"),
            };
            json!({"kind": kind, "label": pause["label"].as_str().unwrap_or("Game paused")})
        } else {
            Value::Null
        };
        Ok(json!({
            "game_id": self.game_id, "status": self.browser_status(),
            "state_revision": self.revision(),
            "turn_sequence": member::<u64>(&self.checkpoint, "turn_sequence").map_err(|_| unavailable())?,
            "active_player": self.controls.active_player,
            "phase": member::<String>(&self.checkpoint, "phase").map_err(|_| unavailable())?,
            "step": member::<String>(&self.checkpoint, "step").map_err(|_| unavailable())?,
            "pending_principals": pending, "game_over": self.controls.game_over,
            "winner": member::<Option<String>>(&self.checkpoint, "winner").map_err(|_| unavailable())?.flatten(),
            "draw": member::<bool>(&self.checkpoint, "draw").map_err(|_| unavailable())?.unwrap_or_default(),
            "pause_reason": pause, "commands": self.journal.commands, "decisions": self.journal.decisions,
            "events": self.journal.events, "loop_version": 0, "loop_pending": false, "loop_holds": [], "loop_result": null,
            "persistence": {"pending": false, "pending_seconds": null, "last_total_seconds": null,
                "last_authoritative_seconds": null, "last_derived_review_seconds": null},
        }))
    }

    /// Administrative transitions preserve the checkpoint and command replay prefix.
    /// The caller holds the serialized owner and checks transport authorization.
    pub fn change_administrative_state(
        &mut self, transition: AdministrativeTransition<'_>,
    ) -> Result<bool, HttpFailure> {
        let lifecycle = self.lifecycle();
        let administrative = matches!(lifecycle, GameLifecycle::Paused { administrative_stop: true })
            && self.manifest["pause_reason"]["source"].is_null();
        let mut next = self.manifest.clone();
        match transition {
            AdministrativeTransition::Pause { reason } => {
                if self.controls.game_over || matches!(lifecycle, GameLifecycle::Inactive(_)) {
                    return Err(conflict("A finished, aborted, or corrupt game cannot be stopped"));
                }
                if administrative {
                    return Ok(false);
                }
                if !self.is_active() {
                    return Err(conflict("A fidelity or rules pause cannot be replaced by an administrative stop"));
                }
                let reason: String = reason.trim().chars().take(500).collect();
                if reason.is_empty() {
                    return Err(conflict("Stop reason cannot be blank"));
                }
                next["status"] = json!("paused");
                next["pause_reason"] = json!({"kind": "administrative_stop", "label": reason});
            }
            AdministrativeTransition::Resume => {
                if self.controls.game_over || matches!(lifecycle, GameLifecycle::Inactive("complete" | "aborted")) {
                    return Err(conflict("A finished game cannot be resumed"));
                }
                if self.is_active() {
                    return Ok(false);
                }
                if !administrative || requires_annotation_update(self)? {
                    return Err(conflict("This pause cannot be resumed from the browser"));
                }
                next["status"] = json!("in_progress");
                next.as_object_mut().expect("validated manifest is an object").remove("pause_reason");
            }
        }
        next["updated_at"] = json!(DateTimeStamp::now());
        next["review"] = json!({"classification": "unreviewed", "eligible": false});
        self.record.commit_lifecycle_manifest(&self.manifest, &next).map_err(|_| unavailable())?;
        self.manifest = next;
        Ok(true)
    }
}

fn requires_annotation_update<R: NativePriorityRules>(game: &NativePriorityGame<R>) -> Result<bool, HttpFailure> {
    let annotations: Vec<Value> = member(&game.checkpoint, "annotations").map_err(|_| unavailable())?.unwrap_or_default();
    Ok(annotations.iter().any(|entry| entry["kind"] == "semantic_unsupported" && entry["active"] != false))
}

struct DateTimeStamp;

impl DateTimeStamp {
    fn now() -> String {
        chrono::DateTime::<Utc>::from(SystemTime::now()).to_rfc3339_opts(SecondsFormat::Micros, false)
    }
}

fn conflict(detail: &'static str) -> HttpFailure {
    HttpFailure { status: 409, detail: detail.into() }
}
