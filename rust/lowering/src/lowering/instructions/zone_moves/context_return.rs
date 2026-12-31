//! Strict schema_version=2 context-card LKI parser for `"return_graveyard_card_to_owner_hand"`
//! (split verbatim from `w9_gy_exact_ops.rs`).

use serde_json::{Map, Value};

use crate::lowering::context::{LoweringResult, err};
use crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::{
    require_exact_keys, require_schema_version_u64, require_str,
};

/// Strict `schema_version = 2` parser for `"return_graveyard_card_to_owner_hand"` with
/// `$context.card` LKI binding (CR 400.7).
///
/// Validates exact keys `["op", "card", "expected_zone_change_counter", "schema_version"]`
/// and exact values:
/// - `op == "return_graveyard_card_to_owner_hand"`
/// - `schema_version == 2`
/// - `card == "$context.card"`
/// - `expected_zone_change_counter == "$context.card_zone_change_counter"`
///
/// Returns `(require_graveyard, expected_zone_change_counter)` = `(true, true)` for
/// `Operation::ReturnContextCardLkiToOwnerHand`.
pub(crate) fn parse_return_context_card_lki_v2(map: &Map<String, Value>) -> LoweringResult<(bool, bool)> {
    const OP: &str = "return_graveyard_card_to_owner_hand";
    require_exact_keys(
        map,
        &[
            "op",
            "card",
            "expected_zone_change_counter",
            "schema_version",
        ],
        OP,
    )?;
    let op = require_str(map, "op", OP)?;
    if op != OP {
        return Err(err(format!(
            "`{OP}` unexpected `op` value `{op}` (expected `{OP}`)"
        )));
    }
    let sv = require_schema_version_u64(map, OP)?;
    if sv != 2 {
        return Err(err(format!(
            "`{OP}` unsupported schema_version `{sv}` (expected 2 for context-card LKI binding)"
        )));
    }
    let card = require_str(map, "card", OP)?;
    if card != "$context.card" {
        return Err(err(format!(
            "`{OP}` unsupported card binding `{card}` (expected `$context.card`)"
        )));
    }
    let zcc = require_str(map, "expected_zone_change_counter", OP)?;
    if zcc != "$context.card_zone_change_counter" {
        return Err(err(format!(
            "`{OP}` unsupported `expected_zone_change_counter` binding `{zcc}` (expected `$context.card_zone_change_counter`)"
        )));
    }
    Ok((true, true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn parse_return_context_card_lki_v2_validates_strict_schema() {
        let valid = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
        });
        assert_eq!(parse_return_context_card_lki_v2(as_map(&valid)).unwrap(), (true, true));

        let wrong_sv = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 3,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
        });
        assert!(parse_return_context_card_lki_v2(as_map(&wrong_sv)).is_err());

        let wrong_card = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$target.0",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
        });
        assert!(parse_return_context_card_lki_v2(as_map(&wrong_card)).is_err());

        let wrong_zcc = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.other.zone_change_counter",
        });
        assert!(parse_return_context_card_lki_v2(as_map(&wrong_zcc)).is_err());

        let extra_key = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "extra": true,
        });
        assert!(parse_return_context_card_lki_v2(as_map(&extra_key)).is_err());
    }
}
