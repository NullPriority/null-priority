#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{LoweringResult, exact_bool, exact_str, exact_u64, err};
use crate::lowering::instructions::control_stack_turns::counterspell::{
    CONTEXT_CARD_BINDING, CONTEXT_CARD_ZCC_BINDING, check_map_exact_keys, require_schema_v6,
};

const RETURN_GY_LKI_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "card",
    "expected_zone_change_counter",
];
const REANIMATE_LKI_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "card",
    "expected_zone_change_counter",
    "controller",
    "entry_counter",
    "source",
    "tapped",
];

// ---------------------------------------------------------------------------
// 2. expected_zone_change_counter LKI bindings
// ---------------------------------------------------------------------------

/// Opcode carrying `expected_zone_change_counter` LKI verification.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ZoneChangeCounterOp {
    ReturnGraveyardCardToOwnerHand,
    Reanimate,
}

/// Strictly typed specification for context-card LKI zone-change-counter instructions.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ZoneChangeCounterSpec {
    pub(crate) op: ZoneChangeCounterOp,
    pub(crate) inner_schema_version: u64,
    pub(crate) card_binding: String,
    pub(crate) expected_zcc_binding: String,
    pub(crate) controller: Option<String>,
    pub(crate) source: Option<String>,
    pub(crate) tapped: Option<bool>,
}

/// Validates and lowers `return_graveyard_card_to_owner_hand` or `reanimate` instructions
/// carrying `expected_zone_change_counter` (`schema_version >= 6`).
pub(crate) fn lower_expected_zone_change_counter_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<ZoneChangeCounterSpec> {
    require_schema_v6(schema_version, "expected_zone_change_counter instruction")?;
    let op_str = map
        .get("op")
        .ok_or_else(|| err("missing `op` on LKI instruction"))?;
    let op_str = exact_str(op_str, "lki.op")?;
    match op_str {
        "return_graveyard_card_to_owner_hand" => {
            check_map_exact_keys(map, RETURN_GY_LKI_KEYS, op_str)?;
            let inner_sv = exact_u64(&map["schema_version"], "lki.schema_version")?;
            if inner_sv != 2 {
                return Err(err(format!(
                    "{op_str} with expected_zone_change_counter requires inner schema_version == 2"
                )));
            }
            let card = exact_str(&map["card"], "lki.card")?;
            let zcc = exact_str(
                &map["expected_zone_change_counter"],
                "lki.expected_zone_change_counter",
            )?;
            if card != CONTEXT_CARD_BINDING || zcc != CONTEXT_CARD_ZCC_BINDING {
                return Err(err(
                    "LKI return_graveyard_card_to_owner_hand requires `$context.card` and `$context.card_zone_change_counter`",
                ));
            }
            Ok(ZoneChangeCounterSpec {
                op: ZoneChangeCounterOp::ReturnGraveyardCardToOwnerHand,
                inner_schema_version: inner_sv,
                card_binding: card.to_string(),
                expected_zcc_binding: zcc.to_string(),
                controller: None,
                source: None,
                tapped: None,
            })
        }
        "reanimate" => {
            check_map_exact_keys(map, REANIMATE_LKI_KEYS, op_str)?;
            let inner_sv = exact_u64(&map["schema_version"], "reanimate.schema_version")?;
            if inner_sv != 2 {
                return Err(err(
                    "reanimate with expected_zone_change_counter requires inner schema_version == 2",
                ));
            }
            let card = exact_str(&map["card"], "reanimate.card")?;
            let zcc = exact_str(
                &map["expected_zone_change_counter"],
                "reanimate.expected_zone_change_counter",
            )?;
            if card != CONTEXT_CARD_BINDING || zcc != CONTEXT_CARD_ZCC_BINDING {
                return Err(err(
                    "LKI reanimate requires `$context.card` and `$context.card_zone_change_counter`",
                ));
            }
            if !map["entry_counter"].is_null() {
                return Err(err(
                    "LKI reanimate currently admits only null entry_counter",
                ));
            }
            let controller = exact_str(&map["controller"], "reanimate.controller")?;
            let source = exact_str(&map["source"], "reanimate.source")?;
            let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;
            Ok(ZoneChangeCounterSpec {
                op: ZoneChangeCounterOp::Reanimate,
                inner_schema_version: inner_sv,
                card_binding: card.to_string(),
                expected_zcc_binding: zcc.to_string(),
                controller: Some(controller.to_string()),
                source: Some(source.to_string()),
                tapped: Some(tapped),
            })
        }
        other => Err(err(format!(
            "unsupported expected_zone_change_counter op `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_expected_zone_change_counter_return_and_reanimate() {
        let ret = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter"
        });
        let spec = lower_expected_zone_change_counter_ext(6, ret.as_object().unwrap()).unwrap();
        assert_eq!(spec.op, ZoneChangeCounterOp::ReturnGraveyardCardToOwnerHand);
        assert_eq!(spec.inner_schema_version, 2);

        let rean = json!({
            "op": "reanimate",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "controller": "$controller",
            "entry_counter": null,
            "source": "$stack",
            "tapped": false
        });
        let rspec = lower_expected_zone_change_counter_ext(6, rean.as_object().unwrap()).unwrap();
        assert_eq!(rspec.op, ZoneChangeCounterOp::Reanimate);
        assert_eq!(rspec.tapped, Some(false));
        assert!(lower_expected_zone_change_counter_ext(5, ret.as_object().unwrap()).is_err());
    }
}
