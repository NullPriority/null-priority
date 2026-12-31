//! Linked Saga library-phase op specs (`linked_saga_library_phase`) and validation.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_str, exact_u32, has_exact_keys,
};
use crate::lowering::saga::chapters::MIN_SAGA_EXT_SCHEMA_VERSION;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const OP_SEARCH: &str = "search";
pub(crate) const OP_RETURN_LINKED_EXILED_OBJECTS: &str = "return_linked_exiled_objects";

const LINKED_SEARCH_KEYS: &[&str] = &[
    "count",
    "destination",
    "linked_saga_library_phase",
    "op",
    "reveal",
    "schema_version",
    "selector",
    "shuffle_after",
    "zone",
];
const LINKED_RETURN_KEYS: &[&str] = &["linked_saga_library_phase", "op", "schema_version"];
const LINKED_COUNT_KEYS: &[&str] = &["maximum", "minimum"];

// ---------------------------------------------------------------------------
// Linked Saga library-phase op spec (`linked_saga_library_phase`)
// ---------------------------------------------------------------------------

/// Exact closed phase enum for multi-chapter library-to-exile linked Saga chains.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum LinkedSagaLibraryPhase {
    Search,
    RevealAndLoseLife,
    EnterPermanents,
    OwnerHands,
}

impl LinkedSagaLibraryPhase {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "search" => Ok(Self::Search),
            "reveal_and_lose_life" => Ok(Self::RevealAndLoseLife),
            "enter_permanents" => Ok(Self::EnterPermanents),
            "owner_hands" => Ok(Self::OwnerHands),
            other => Err(LoweringError::native(format!(
                "unsupported linked_saga_library_phase `{other}`"
            ))),
        }
    }
}

/// Validated instruction spec for `linked_saga_library_phase` chapter ops.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum LinkedSagaLibraryOpSpec {
    SearchToExile {
        min_count: u32,
        max_count: u32,
        zone: String,
        destination: String,
        reveal: bool,
        shuffle_after: bool,
        op_schema_version: u32,
    },
    LinkedExileFollowup {
        phase: LinkedSagaLibraryPhase,
        op_schema_version: u32,
    },
}

/// Strictly validate a `linked_saga_library_phase` instruction node.
pub(crate) fn parse_linked_saga_library_op(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<LinkedSagaLibraryOpSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "linked_saga_library_phase requires schema-v6",
        ));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("linked_saga_library_phase instruction must be a JSON object")
    })?;
    let op = exact_str(
        obj.get("op")
            .ok_or_else(|| LoweringError::native("missing op"))?,
        "linked_saga_library_phase.op",
    )?;
    match op {
        OP_SEARCH => {
            let map = has_exact_keys(
                value,
                LINKED_SEARCH_KEYS,
                "linked_saga_library_phase.search",
            )?;
            let phase = LinkedSagaLibraryPhase::parse(exact_str(
                &map["linked_saga_library_phase"],
                "linked_saga_library_phase",
            )?)?;
            if phase != LinkedSagaLibraryPhase::Search {
                return Err(LoweringError::native(
                    "search op requires linked_saga_library_phase == \"search\"",
                ));
            }
            let op_schema_version = exact_u32(&map["schema_version"], "search.schema_version")?;
            if op_schema_version != 64 {
                return Err(LoweringError::native(format!(
                    "linked saga search requires op schema_version 64, got {op_schema_version}"
                )));
            }
            let count = has_exact_keys(&map["count"], LINKED_COUNT_KEYS, "search.count")?;
            let min_count = exact_u32(&count["minimum"], "search.count.minimum")?;
            let max_count = exact_u32(&count["maximum"], "search.count.maximum")?;
            if min_count == 0 || max_count < min_count {
                return Err(LoweringError::native(
                    "linked saga search count requires 1 <= minimum <= maximum",
                ));
            }
            let selector = map["selector"].as_object().ok_or_else(|| {
                LoweringError::native("linked saga search selector must be a JSON object")
            })?;
            if !selector.is_empty() {
                return Err(LoweringError::native(
                    "linked saga search selector carries unsupported filter keys",
                ));
            }
            let zone = exact_str(&map["zone"], "search.zone")?;
            let destination = exact_str(&map["destination"], "search.destination")?;
            if zone != "library" || destination != "exile" {
                return Err(LoweringError::native(
                    "linked saga search requires zone \"library\" and destination \"exile\"",
                ));
            }
            let reveal = exact_bool(&map["reveal"], "search.reveal")?;
            let shuffle_after = exact_bool(&map["shuffle_after"], "search.shuffle_after")?;
            Ok(LinkedSagaLibraryOpSpec::SearchToExile {
                min_count,
                max_count,
                zone: zone.to_string(),
                destination: destination.to_string(),
                reveal,
                shuffle_after,
                op_schema_version,
            })
        }
        OP_RETURN_LINKED_EXILED_OBJECTS => {
            let map = has_exact_keys(
                value,
                LINKED_RETURN_KEYS,
                "linked_saga_library_phase.return_linked_exiled_objects",
            )?;
            let phase = LinkedSagaLibraryPhase::parse(exact_str(
                &map["linked_saga_library_phase"],
                "linked_saga_library_phase",
            )?)?;
            if phase == LinkedSagaLibraryPhase::Search {
                return Err(LoweringError::native(
                    "return_linked_exiled_objects cannot use phase \"search\"",
                ));
            }
            let op_schema_version = exact_u32(
                &map["schema_version"],
                "return_linked_exiled_objects.schema_version",
            )?;
            if op_schema_version != 1 {
                return Err(LoweringError::native(format!(
                    "linked saga return phase requires op schema_version 1, got {op_schema_version}"
                )));
            }
            Ok(LinkedSagaLibraryOpSpec::LinkedExileFollowup {
                phase,
                op_schema_version,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported linked_saga_library_phase op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn linked_saga_library_phases_validate_exact_shapes_and_schema_gate() {
        let search = json!({
            "count": {"maximum": 1, "minimum": 1},
            "destination": "exile",
            "linked_saga_library_phase": "search",
            "op": "search",
            "reveal": false,
            "schema_version": 64,
            "selector": {},
            "shuffle_after": true,
            "zone": "library"
        });
        assert_eq!(
            parse_linked_saga_library_op(&search, 6).expect("valid search"),
            LinkedSagaLibraryOpSpec::SearchToExile {
                min_count: 1,
                max_count: 1,
                zone: "library".to_string(),
                destination: "exile".to_string(),
                reveal: false,
                shuffle_after: true,
                op_schema_version: 64,
            }
        );

        for (raw, expected) in [
            (
                "reveal_and_lose_life",
                LinkedSagaLibraryPhase::RevealAndLoseLife,
            ),
            ("enter_permanents", LinkedSagaLibraryPhase::EnterPermanents),
            ("owner_hands", LinkedSagaLibraryPhase::OwnerHands),
        ] {
            let followup = json!({
                "linked_saga_library_phase": raw,
                "op": "return_linked_exiled_objects",
                "schema_version": 1
            });
            assert_eq!(
                parse_linked_saga_library_op(&followup, 6).expect("valid followup"),
                LinkedSagaLibraryOpSpec::LinkedExileFollowup {
                    phase: expected,
                    op_schema_version: 1,
                }
            );
        }

        assert!(parse_linked_saga_library_op(&search, 5).is_err());
        let bad_followup = json!({
            "linked_saga_library_phase": "search",
            "op": "return_linked_exiled_objects",
            "schema_version": 1
        });
        assert!(parse_linked_saga_library_op(&bad_followup, 6).is_err());
    }
}
