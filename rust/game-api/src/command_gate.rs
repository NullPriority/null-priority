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
        if receipt.game_id != self.game_id || receipt.replayed {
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
        if pilot_seat(principal).is_some() && view.player_in_game == Some(false) {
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
