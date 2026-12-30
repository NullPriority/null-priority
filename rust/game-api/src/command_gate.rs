//! Ordered command admission for the serialized Rust game owner.

use crate::checkpoint_io::pilot_seat;
use crate::{CommandEnvelope, CommandReceipt, RequestFingerprint};
use _quorune_rules_native::command::VERSION;
use std::collections::HashMap;
use subtle::ConstantTimeEq;

pub enum GameLifecycle<'a> {
    Created,
    InProgress,
    Paused { administrative_stop: bool },
    Inactive(&'a str),
}

pub struct CommandView<'a> {
    pub revision: u64,
    pub lifecycle: GameLifecycle<'a>,
    pub player_in_game: Option<bool>,
    pub pending_decision_id: Option<&'a str>,
    pub capability: Option<&'a str>,
    pub legal_action_ids: &'a [&'a str],
}

pub enum CommandAdmission {
    /// The game owner still validates delegated choices and executes the rules.
    Execute {
        fingerprint: RequestFingerprint,
        action_position: usize,
    },
    Replay(CommandReceipt),
    Reject {
        receipt: CommandReceipt,
        fingerprint: Option<RequestFingerprint>,
    },
}

#[derive(Debug, PartialEq, Eq)]
pub struct ReceiptConflict;

#[derive(PartialEq, Eq)]
struct StoredReceipt {
    fingerprint: RequestFingerprint,
    receipt: CommandReceipt,
}

/// The game owner holds one gate per game. Rehydrate receipts from the durable
/// journal and insert new receipts after the corresponding commit succeeds.
pub struct CommandGate {
    game_id: String,
    receipts: HashMap<String, HashMap<String, StoredReceipt>>,
}

impl CommandGate {
    pub fn new(game_id: String) -> Self {
        Self {
            game_id,
            receipts: HashMap::new(),
        }
    }

    pub fn remember(
        &mut self,
        principal: &str,
        fingerprint: RequestFingerprint,
        receipt: CommandReceipt,
    ) -> Result<(), ReceiptConflict> {
        if principal.is_empty()
            || receipt.command_id.is_empty()
            || receipt.game_id != self.game_id
            || receipt.replayed
        {
            return Err(ReceiptConflict);
        }
        let records = self.receipts.entry(principal.to_owned()).or_default();
        let key = receipt.command_id.clone();
        let record = StoredReceipt {
            fingerprint,
            receipt,
        };
        match records.entry(key) {
            std::collections::hash_map::Entry::Occupied(existing) if existing.get() == &record => {
                Ok(())
            }
            std::collections::hash_map::Entry::Occupied(_) => Err(ReceiptConflict),
            std::collections::hash_map::Entry::Vacant(entry) => {
                entry.insert(record);
                Ok(())
            }
        }
    }

    pub fn committed_receipts(
        &self,
    ) -> impl Iterator<Item = (&str, &str, &RequestFingerprint, &CommandReceipt)> {
        self.receipts.iter().flat_map(|(principal, records)| {
            records.iter().map(move |(command_id, record)| {
                (
                    principal.as_str(),
                    command_id.as_str(),
                    &record.fingerprint,
                    &record.receipt,
                )
            })
        })
    }

    pub fn admit(
        &self,
        principal: &str,
        envelope: &CommandEnvelope,
        view: &CommandView<'_>,
    ) -> CommandAdmission {
        let reject = |code: &str, summary: &str, fingerprint| CommandAdmission::Reject {
            receipt: CommandReceipt {
                ok: false,
                code: code.into(),
                summary: summary.into(),
                game_id: self.game_id.clone(),
                command_id: envelope.command_id.clone(),
                decision_id: Some(envelope.decision_id.clone()),
                state_revision: view.revision,
                state_changed: false,
                event_ids: Vec::new(),
                replayed: false,
            },
            fingerprint,
        };
        if envelope.protocol_version != VERSION {
            return reject(
                "unsupported_protocol",
                "Unsupported client protocol version",
                None,
            );
        }
        if envelope.game_id != self.game_id {
            return reject("wrong_game", "Command belongs to a different game", None);
        }
        if envelope.command_id.is_empty()
            || envelope.decision_id.is_empty()
            || envelope.action_id.is_empty()
        {
            return reject(
                "invalid_envelope",
                "Command envelope identifiers must be nonempty",
                None,
            );
        }
        let Ok(fingerprint) = envelope.request_fingerprint() else {
            return reject(
                "invalid_envelope",
                "Command data must be valid UTF-8 JSON with finite numbers",
                None,
            );
        };
        if let Some(prior) = self
            .receipts
            .get(principal)
            .and_then(|rows| rows.get(&envelope.command_id))
        {
            if prior.fingerprint != fingerprint {
                return reject(
                    "idempotency_conflict",
                    "command_id was already used for a different request",
                    None,
                );
            }
            let mut receipt = prior.receipt.clone();
            receipt.replayed = true;
            return CommandAdmission::Replay(receipt);
        }

        let reject = |code: &str, summary: &str| reject(code, summary, Some(fingerprint));
        match view.lifecycle {
            GameLifecycle::Paused {
                administrative_stop: true,
            } => {
                return reject(
                    "game_paused",
                    "Game is administratively stopped; resume it before submitting a new command",
                );
            }
            GameLifecycle::Paused {
                administrative_stop: false,
            } => {
                return reject(
                    "game_paused",
                    "Game is paused at a rules or fidelity boundary and cannot accept new commands",
                );
            }
            GameLifecycle::Inactive(status) => {
                return reject(
                    "game_not_active",
                    &format!("Game is {status} and cannot accept new commands"),
                );
            }
            GameLifecycle::Created | GameLifecycle::InProgress => {}
        }
        if pilot_seat(principal).is_some_and(|seat| seat.is_empty() || view.player_in_game == Some(false)) {
            return reject(
                "player_not_active",
                "You are observing this game after leaving it",
            );
        }
        if view.pending_decision_id != Some(envelope.decision_id.as_str()) {
            return reject("stale_decision", "Decision is no longer current");
        }
        if envelope.expected_view_revision.as_u64() != Some(view.revision) {
            return reject(
                "stale_view",
                "Projected view revision is stale; resynchronize",
            );
        }
        if !view.capability.is_some_and(|token| {
            !token.is_empty() && bool::from(token.as_bytes().ct_eq(envelope.capability.as_bytes()))
        }) {
            return reject(
                "unauthorized_capability",
                "Capability is unknown, stale, or unauthorized",
            );
        }
        let Some(action_position) = view
            .legal_action_ids
            .iter()
            .position(|id| *id == envelope.action_id)
        else {
            return reject(
                "stale_action",
                "Action is not in the current server-issued catalog",
            );
        };
        CommandAdmission::Execute {
            fingerprint,
            action_position,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::value::RawValue;

    fn envelope(command_id: &str, decision_id: &str, action_id: &str, cap: &str, rev: u64, choices: &str) -> CommandEnvelope {
        CommandEnvelope {
            protocol_version: VERSION.into(),
            game_id: "game-1".into(),
            command_id: command_id.into(),
            decision_id: decision_id.into(),
            action_id: action_id.into(),
            capability: cap.into(),
            expected_view_revision: serde_json::Number::from(rev),
            choices: RawValue::from_string(choices.into()).unwrap(),
        }
    }

    fn active_view<'a>(actions: &'a [&'a str]) -> CommandView<'a> {
        CommandView {
            revision: 3,
            lifecycle: GameLifecycle::InProgress,
            player_in_game: Some(true),
            pending_decision_id: Some("D4"),
            capability: Some("c_valid"),
            legal_action_ids: actions,
        }
    }

    fn committed_receipt(command_id: &str, rev: u64) -> CommandReceipt {
        CommandReceipt {
            ok: true,
            code: "accepted".into(),
            summary: "Accepted".into(),
            game_id: "game-1".into(),
            command_id: command_id.into(),
            decision_id: Some("D4".into()),
            state_revision: rev,
            state_changed: true,
            event_ids: vec![1, 2],
            replayed: false,
        }
    }

    #[test]
    fn rejects_eliminated_seat_including_concede_and_empty_pilot_seat() {
        let gate = CommandGate::new("game-1".into());
        let env = envelope("cmd-1", "D4", "concede", "c_valid", 3, "{}");
        let view = CommandView {
            player_in_game: Some(false),
            ..active_view(&["pass", "concede"])
        };
        match gate.admit("pilot:A", &env, &view) {
            CommandAdmission::Reject { receipt, fingerprint } => {
                assert_eq!(receipt.code, "player_not_active");
                assert!(fingerprint.is_some());
            }
            _ => panic!("eliminated seat must be rejected"),
        }
        match gate.admit("pilot:", &env, &active_view(&["pass", "concede"])) {
            CommandAdmission::Reject { receipt, .. } => {
                assert_eq!(receipt.code, "player_not_active");
            }
            _ => panic!("empty pilot seat must be rejected"),
        }
    }

    #[test]
    fn rejects_stale_decision_revision_capability_and_action() {
        let gate = CommandGate::new("game-1".into());
        let view = active_view(&["pass"]);

        let cases = [
            (envelope("c1", "D3", "pass", "c_valid", 3, "{}"), "stale_decision"),
            (envelope("c2", "D4", "pass", "c_valid", 2, "{}"), "stale_view"),
            (envelope("c3", "D4", "pass", "c_valid", 4, "{}"), "stale_view"),
            (envelope("c4", "D4", "pass", "c_wrong", 3, "{}"), "unauthorized_capability"),
            (envelope("c5", "D4", "pass", "", 3, "{}"), "unauthorized_capability"),
            (envelope("c6", "D4", "concede", "c_valid", 3, "{}"), "stale_action"),
        ];
        for (env, expected_code) in cases {
            match gate.admit("pilot:A", &env, &view) {
                CommandAdmission::Reject { receipt, .. } => {
                    assert_eq!(receipt.code, expected_code, "cmd={}", env.command_id);
                    assert!(!receipt.ok);
                    assert!(!receipt.state_changed);
                }
                _ => panic!("expected rejection {expected_code}"),
            }
        }
    }

    #[test]
    fn replays_idempotently_and_isolates_principals_and_conflicts() {
        let mut gate = CommandGate::new("game-1".into());
        let env = envelope("cmd-7", "D4", "pass", "c_valid", 3, "{}");
        let fp = match gate.admit("pilot:A", &env, &active_view(&["pass"])) {
            CommandAdmission::Execute { fingerprint, action_position } => {
                assert_eq!(action_position, 0);
                fingerprint
            }
            _ => panic!("expected execute"),
        };
        gate.remember("pilot:A", fp, committed_receipt("cmd-7", 4)).unwrap();

        // Replay succeeds even after game finishes and decision advances.
        let finished = CommandView {
            revision: 99,
            lifecycle: GameLifecycle::Inactive("complete"),
            player_in_game: Some(false),
            pending_decision_id: None,
            capability: None,
            legal_action_ids: &[],
        };
        match gate.admit("pilot:A", &env, &finished) {
            CommandAdmission::Replay(receipt) => {
                assert!(receipt.replayed);
                assert_eq!(receipt.state_revision, 4);
            }
            _ => panic!("replay must succeed for same principal and fingerprint"),
        }

        // Same command_id with mutated payload conflicts.
        let changed = envelope("cmd-7", "D4", "pass", "c_valid", 3, r#"{"yield":"none"}"#);
        match gate.admit("pilot:A", &changed, &finished) {
            CommandAdmission::Reject { receipt, fingerprint } => {
                assert_eq!(receipt.code, "idempotency_conflict");
                assert!(fingerprint.is_none());
            }
            _ => panic!("conflicting reuse must reject"),
        }

        // Another principal does not receive pilot:A's receipt.
        match gate.admit("pilot:B", &env, &active_view(&["pass"])) {
            CommandAdmission::Execute { .. } => {}
            _ => panic!("receipts must be isolated per principal"),
        }
    }

    #[test]
    fn rejects_malformed_envelopes_and_invalid_remember_calls() {
        let mut gate = CommandGate::new("game-1".into());
        let view = active_view(&["pass"]);

        let mut bad_proto = envelope("c1", "D4", "pass", "c_valid", 3, "{}");
        bad_proto.protocol_version = "0.0".into();
        let mut wrong_game = envelope("c1", "D4", "pass", "c_valid", 3, "{}");
        wrong_game.game_id = "other".into();
        let empty_cmd = envelope("", "D4", "pass", "c_valid", 3, "{}");
        let bad_number = envelope("c1", "D4", "pass", "c_valid", 3, r#"{"x":1e999}"#);

        for (env, code) in [
            (bad_proto, "unsupported_protocol"),
            (wrong_game, "wrong_game"),
            (empty_cmd, "invalid_envelope"),
            (bad_number, "invalid_envelope"),
        ] {
            match gate.admit("pilot:A", &env, &view) {
                CommandAdmission::Reject { receipt, fingerprint } => {
                    assert_eq!(receipt.code, code);
                    assert!(fingerprint.is_none());
                }
                _ => panic!("expected {code}"),
            }
        }

        let fp = envelope("c1", "D4", "pass", "c_valid", 3, "{}")
            .request_fingerprint()
            .unwrap();
        assert_eq!(
            gate.remember("", fp, committed_receipt("c1", 1)),
            Err(ReceiptConflict)
        );
        assert_eq!(
            gate.remember("pilot:A", fp, committed_receipt("", 1)),
            Err(ReceiptConflict)
        );
        let mut replayed = committed_receipt("c1", 1);
        replayed.replayed = true;
        assert_eq!(gate.remember("pilot:A", fp, replayed), Err(ReceiptConflict));
    }

    #[test]
    fn rejects_paused_and_inactive_lifecycles() {
        let gate = CommandGate::new("game-1".into());
        let env = envelope("c1", "D4", "pass", "c_valid", 3, "{}");
        for (lifecycle, code) in [
            (GameLifecycle::Paused { administrative_stop: true }, "game_paused"),
            (GameLifecycle::Paused { administrative_stop: false }, "game_paused"),
            (GameLifecycle::Inactive("aborted"), "game_not_active"),
        ] {
            let view = CommandView { lifecycle, ..active_view(&["pass"]) };
            match gate.admit("pilot:A", &env, &view) {
                CommandAdmission::Reject { receipt, .. } => assert_eq!(receipt.code, code),
                _ => panic!("expected {code}"),
            }
        }
    }
}
