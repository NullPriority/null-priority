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
            let (Some(principal), Some(command_id), Some(fingerprint), Some(receipt)) = (
                text_field(row.principal),
                text_field(row.client_command_id),
                text_field(row.client_request_fingerprint),
                row.client_receipt
                    .filter(|value| is_json_object(value.get())),
            ) else {
                // Older commands can lack client idempotency metadata.
                continue;
            };
            let fingerprint = RequestFingerprint::from_hex(&fingerprint)
                .ok_or_else(|| fail(JournalReceiptFailure::InvalidFingerprint))?;
            let receipt = serde_json::from_str::<CommandReceipt>(receipt.get())
                .map_err(|_| fail(JournalReceiptFailure::InvalidReceipt))?;
            if receipt.command_id != command_id {
                return Err(fail(JournalReceiptFailure::InconsistentReceipt));
            }
            gate.remember(&principal, fingerprint, receipt)
                .map_err(|_| fail(JournalReceiptFailure::InconsistentReceipt))?;
        }
    }
}

fn text_field(raw: Option<&RawValue>) -> Option<String> {
    serde_json::from_str(raw?.get()).ok()
}
