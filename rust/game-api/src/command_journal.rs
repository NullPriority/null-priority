//! Restore the per-game idempotency index from a verified command journal.

use crate::checkpoint_io::is_json_object;
use crate::{CommandGate, CommandReceipt, RequestFingerprint};
use serde::Deserialize;
use serde_json::value::RawValue;
use std::{fmt, io::BufRead};

#[derive(Debug, PartialEq, Eq)]
pub struct JournalReceiptError {
    pub line: usize,
    pub failure: JournalReceiptFailure,
}

#[derive(Debug, PartialEq, Eq)]
pub enum JournalReceiptFailure {
    Read,
    InvalidCommand,
    InvalidFingerprint,
    InvalidReceipt,
    InconsistentReceipt,
}

impl fmt::Display for JournalReceiptError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        let detail = match self.failure {
            JournalReceiptFailure::Read => "could not read the command journal",
            JournalReceiptFailure::InvalidCommand => "expected a JSON command object",
            JournalReceiptFailure::InvalidFingerprint => "invalid client request fingerprint",
            JournalReceiptFailure::InvalidReceipt => "invalid client command receipt",
            JournalReceiptFailure::InconsistentReceipt => {
                "receipt conflicts with its game or command identity"
            }
        };
        write!(out, "Command journal line {}: {detail}", self.line)
    }
}

impl std::error::Error for JournalReceiptError {}

#[derive(Deserialize)]
struct JournalRow<'a> {
    #[serde(borrow)]
    principal: Option<&'a RawValue>,
    #[serde(borrow)]
    client_command_id: Option<&'a RawValue>,
    #[serde(borrow)]
    client_request_fingerprint: Option<&'a RawValue>,
    #[serde(borrow)]
    client_receipt: Option<&'a RawValue>,
}

impl CommandGate {
    /// Recover receipts after the record owner has verified the journal against
    /// its manifest. The returned index is complete or this operation fails.
    pub fn from_verified_journal(
        game_id: String,
        mut journal: impl BufRead,
    ) -> Result<Self, JournalReceiptError> {
        let mut gate = Self::new(game_id);
        let mut line = 0;
        let mut bytes = Vec::new();
        loop {
            bytes.clear();
            line += 1;
            let fail = |failure| JournalReceiptError { line, failure };
            if journal
                .read_until(b'\n', &mut bytes)
                .map_err(|_| fail(JournalReceiptFailure::Read))?
                == 0
            {
                return Ok(gate);
            }
            let Some(first) = bytes.iter().find(|byte| !byte.is_ascii_whitespace()) else {
                continue;
            };
            // The serde struct representation also accepts arrays. Game
            // Record JSONL rows are objects.
            if *first != b'{' {
                return Err(fail(JournalReceiptFailure::InvalidCommand));
            }
            let row = serde_json::from_slice::<JournalRow>(&bytes)
                .map_err(|_| fail(JournalReceiptFailure::InvalidCommand))?;
            if is_absent_or_null(row.client_command_id)
                && is_absent_or_null(row.client_request_fingerprint)
                && is_absent_or_null(row.client_receipt)
            {
                // Older commands can lack client idempotency metadata.
                continue;
            }
            let principal = text_field(row.principal)
                .filter(|value| !value.is_empty())
                .ok_or_else(|| fail(JournalReceiptFailure::InvalidCommand))?;
            let command_id = text_field(row.client_command_id)
                .filter(|value| !value.is_empty())
                .ok_or_else(|| fail(JournalReceiptFailure::InvalidCommand))?;
            let fingerprint = text_field(row.client_request_fingerprint)
                .and_then(|value| RequestFingerprint::from_hex(&value))
                .ok_or_else(|| fail(JournalReceiptFailure::InvalidFingerprint))?;
            let receipt = row
                .client_receipt
                .filter(|value| is_json_object(value.get()))
                .ok_or_else(|| fail(JournalReceiptFailure::InvalidReceipt))?;
            let receipt = serde_json::from_str::<CommandReceipt>(receipt.get())
                .map_err(|_| fail(JournalReceiptFailure::InvalidReceipt))?;
            if receipt.command_id != command_id || receipt.replayed {
                return Err(fail(JournalReceiptFailure::InconsistentReceipt));
            }
            gate.remember(&principal, fingerprint, receipt)
                .map_err(|_| fail(JournalReceiptFailure::InconsistentReceipt))?;
        }
    }
}

fn is_absent_or_null(raw: Option<&RawValue>) -> bool {
    match raw {
        None => true,
        Some(value) => value.get().trim() == "null",
    }
}

fn text_field(raw: Option<&RawValue>) -> Option<String> {
    serde_json::from_str(raw?.get()).ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_receipt(game_id: &str, command_id: &str, replayed: bool) -> CommandReceipt {
        CommandReceipt {
            ok: true,
            code: "accepted".into(),
            summary: "ok".into(),
            game_id: game_id.into(),
            command_id: command_id.into(),
            decision_id: Some("D1".into()),
            state_revision: 1,
            state_changed: true,
            event_ids: vec![1],
            replayed,
        }
    }

    #[test]
    fn skips_legacy_rows_and_deduplicates_identical_receipts() {
        let fp = "a".repeat(64);
        let receipt = sample_receipt("g1", "cmd-1", false);
        let row = json!({
            "principal": "pilot:A",
            "client_command_id": "cmd-1",
            "client_request_fingerprint": fp,
            "client_receipt": receipt,
        });
        let legacy_null = json!({
            "principal": "pilot:A",
            "client_command_id": null,
            "client_request_fingerprint": null,
            "client_receipt": null,
        });
        let data = format!("{{}}\n{legacy_null}\n\n{row}\n{row}\n");
        let gate = CommandGate::from_verified_journal("g1".into(), data.as_bytes()).unwrap();
        assert_eq!(gate.committed_receipts().count(), 1);
    }

    #[test]
    fn rejects_partial_corrupt_or_inconsistent_rows() {
        let fp = "b".repeat(64);
        let receipt = sample_receipt("g1", "cmd-1", false);
        let cases = [
            ("[]\n".to_owned(), JournalReceiptFailure::InvalidCommand),
            (
                format!("{}\n", json!({"principal": "pilot:A", "client_command_id": "cmd-1"})),
                JournalReceiptFailure::InvalidFingerprint,
            ),
            (
                format!(
                    "{}\n",
                    json!({
                        "principal": "pilot:A",
                        "client_command_id": "cmd-1",
                        "client_request_fingerprint": "not-hex",
                        "client_receipt": receipt,
                    })
                ),
                JournalReceiptFailure::InvalidFingerprint,
            ),
            (
                format!(
                    "{}\n",
                    json!({
                        "principal": "pilot:A",
                        "client_command_id": "cmd-1",
                        "client_request_fingerprint": fp,
                        "client_receipt": "not-an-object",
                    })
                ),
                JournalReceiptFailure::InvalidReceipt,
            ),
            (
                format!(
                    "{}\n",
                    json!({
                        "principal": "pilot:A",
                        "client_command_id": "cmd-2",
                        "client_request_fingerprint": fp,
                        "client_receipt": receipt,
                    })
                ),
                JournalReceiptFailure::InconsistentReceipt,
            ),
            (
                format!(
                    "{}\n",
                    json!({
                        "principal": "pilot:A",
                        "client_command_id": "cmd-1",
                        "client_request_fingerprint": fp,
                        "client_receipt": sample_receipt("other-game", "cmd-1", false),
                    })
                ),
                JournalReceiptFailure::InconsistentReceipt,
            ),
            (
                format!(
                    "{}\n",
                    json!({
                        "principal": "pilot:A",
                        "client_command_id": "cmd-1",
                        "client_request_fingerprint": fp,
                        "client_receipt": sample_receipt("g1", "cmd-1", true),
                    })
                ),
                JournalReceiptFailure::InconsistentReceipt,
            ),
            (
                format!(
                    "{}\n",
                    json!({
                        "principal": "",
                        "client_command_id": "cmd-1",
                        "client_request_fingerprint": fp,
                        "client_receipt": receipt,
                    })
                ),
                JournalReceiptFailure::InvalidCommand,
            ),
        ];
        for (input, expected) in cases {
            let err = CommandGate::from_verified_journal("g1".into(), input.as_bytes())
                .err()
                .expect("malformed journal row must fail");
            assert_eq!(err.line, 1, "input: {input}");
            assert_eq!(err.failure, expected, "input: {input}");
        }
    }
}
