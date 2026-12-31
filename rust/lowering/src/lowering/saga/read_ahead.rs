//! Slice B Read Ahead entry-choice spec (CR 702.155 / CR 714.3b).

#![allow(dead_code)]

use _np_rules_native::game::artifacts::entry::EntryRule;
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::saga::chapters::MIN_SAGA_EXT_SCHEMA_VERSION;
use crate::lowering::saga::{
    READ_AHEAD_HANDLER_ID, READ_AHEAD_RULE_ID, SAGA_LORE_COUNTER, parse_read_ahead_handler,
};

// ---------------------------------------------------------------------------
// Slice B Read Ahead entry-choice spec (CR 702.155 / CR 714.3b)
// ---------------------------------------------------------------------------

/// Validated Slice B entry-choice spec parsed from `replacement.entry.read-ahead.v1`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct ReadAheadEntrySpec {
    pub(crate) handler_id: String,
    pub(crate) rule_id: String,
    pub(crate) counter_name: String,
    pub(crate) chapter_numbers: Vec<u8>,
}

impl ReadAheadEntrySpec {
    /// Minimum selectable initial lore counter count (always `1` per CR 714.3b).
    pub(crate) fn min_initial_counters(&self) -> u8 {
        self.chapter_numbers[0]
    }

    /// Maximum selectable initial lore counter count (the Saga's final chapter).
    pub(crate) fn max_initial_counters(&self) -> u8 {
        *self.chapter_numbers.last().unwrap_or(&1)
    }

    /// True when choosing `chosen` as the initial lore count is legal for this Saga.
    pub(crate) fn allows_initial_chapter(&self, chosen: u8) -> bool {
        self.chapter_numbers.binary_search(&chosen).is_ok()
    }

    /// Convert this validated Read Ahead spec into the runtime `EntryRule::ReadAhead`
    /// artifact, verifying the CR 702.155 / CR 714.3b chapter invariant.
    pub(crate) fn to_entry_rule(&self) -> LoweringResult<EntryRule> {
        let rule = EntryRule::ReadAhead {
            chapters: self.chapter_numbers.clone(),
        };
        rule.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        Ok(rule)
    }
}

/// Strictly validate a `replacement.entry.read-ahead.v1` handler object and lower it
/// directly into `EntryRule::ReadAhead { chapters }`.
pub(crate) fn lower_read_ahead_entry_rule(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<EntryRule> {
    parse_read_ahead_entry_spec(handler, schema_version)?.to_entry_rule()
}

/// Strictly validate a `replacement.entry.read-ahead.v1` handler object by reusing
/// `lowering::saga::parse_read_ahead_handler`.
pub(crate) fn parse_read_ahead_entry_spec(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<ReadAheadEntrySpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "Read Ahead entry spec requires schema-v6",
        ));
    }
    let chapter_numbers = parse_read_ahead_handler(handler)?;
    Ok(ReadAheadEntrySpec {
        handler_id: READ_AHEAD_HANDLER_ID.to_string(),
        rule_id: READ_AHEAD_RULE_ID.to_string(),
        counter_name: SAGA_LORE_COUNTER.to_string(),
        chapter_numbers,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn read_ahead_entry_spec_validates_and_rejects_bad_envelopes() {
        let handler = json!({
            "chapter_numbers": [1, 2, 3],
            "counter_name": "lore",
            "event": "zone.change",
            "handler_id": "replacement.entry.read-ahead.v1",
            "rule_id": "714.3b",
            "schema_version": 1
        });
        let spec = parse_read_ahead_entry_spec(&handler, 6).expect("valid read ahead");
        assert_eq!(spec.chapter_numbers, vec![1, 2, 3]);
        assert_eq!(spec.min_initial_counters(), 1);
        assert_eq!(spec.max_initial_counters(), 3);
        assert!(spec.allows_initial_chapter(2));
        assert!(!spec.allows_initial_chapter(4));
        assert_eq!(
            spec.to_entry_rule().expect("valid entry rule"),
            EntryRule::ReadAhead {
                chapters: vec![1, 2, 3],
            }
        );
        assert_eq!(
            lower_read_ahead_entry_rule(&handler, 6).expect("lowered entry rule"),
            EntryRule::ReadAhead {
                chapters: vec![1, 2, 3],
            }
        );

        assert!(parse_read_ahead_entry_spec(&handler, 5).is_err());
        assert!(lower_read_ahead_entry_rule(&handler, 5).is_err());

        let mut bad = handler.clone();
        bad["counter_name"] = json!("loyalty");
        assert!(parse_read_ahead_entry_spec(&bad, 6).is_err());
        assert!(lower_read_ahead_entry_rule(&bad, 6).is_err());
    }
}
