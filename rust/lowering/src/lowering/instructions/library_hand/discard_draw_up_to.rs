//! Lowering for `discard_draw_up_to` schema v2 (fixed subset) and schema v3 (variable subset).
//!
//! Matches `quorune/discard_result_model.py`:
//! - Schema v2: exact keys `{"op", "schema_version", "maximum"}`,
//!   `schema_version == 2`, positive integer `maximum` (`u32`).
//!   Lowers to `Operation::DiscardDrawUpTo { maximum: Some(maximum), draw_offset: 0 }`.
//! - Schema v3: exact keys `{"op", "schema_version", "maximum", "draw_offset"}`,
//!   `schema_version == 3`, `maximum == "hand_size"`, `draw_offset` in `{0, 1}`.
//!   Lowers to `Operation::DiscardDrawUpTo { maximum: None, draw_offset }`.
//!
//! Variants carrying `retain_discard_mana` (e.g. Neheb, Dreadhorde Champion) or any
//! unexpected fields fail closed so no effect clause is ever dropped.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// Lower schema-v2 or schema-v3 `discard_draw_up_to` into `Operation::DiscardDrawUpTo`.
pub(crate) fn lower_discard_draw_up_to(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("discard_draw_up_to requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("discard_draw_up_to requires no targets"));
    }
    if map.contains_key("retain_discard_mana") {
        return Err(err(
            "discard_draw_up_to with retain_discard_mana is not yet represented natively",
        ));
    }
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| err("discard_draw_up_to requires string `op`"))?;
    if op != "discard_draw_up_to" {
        return Err(err(format!("unexpected opcode `{op}` for discard_draw_up_to")));
    }
    let version = map
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("discard_draw_up_to requires integer `schema_version`"))?;
    match version {
        2 => {
            if map.len() != 3 || !map.contains_key("maximum") {
                return Err(err(
                    "schema-2 discard_draw_up_to requires exact keys {op, schema_version, maximum}",
                ));
            }
            let max_u64 = map
                .get("maximum")
                .and_then(Value::as_u64)
                .ok_or_else(|| err("schema-2 discard_draw_up_to requires positive integer `maximum`"))?;
            let maximum = u32::try_from(max_u64)
                .ok()
                .filter(|value| *value > 0)
                .ok_or_else(|| err("schema-2 discard_draw_up_to `maximum` must be a positive u32"))?;
            Ok(Operation::DiscardDrawUpTo {
                maximum: Some(maximum),
                draw_offset: 0,
            })
        }
        3 => {
            if map.len() != 4 || !map.contains_key("maximum") || !map.contains_key("draw_offset") {
                return Err(err(
                    "schema-3 discard_draw_up_to requires exact keys {op, schema_version, maximum, draw_offset}",
                ));
            }
            if map.get("maximum").and_then(Value::as_str) != Some("hand_size") {
                return Err(err(
                    "schema-3 discard_draw_up_to requires `maximum: \"hand_size\"`",
                ));
            }
            let offset_u64 = map
                .get("draw_offset")
                .and_then(Value::as_u64)
                .ok_or_else(|| err("schema-3 discard_draw_up_to requires integer `draw_offset`"))?;
            if offset_u64 > 1 {
                return Err(err(
                    "schema-3 discard_draw_up_to `draw_offset` must be 0 or 1",
                ));
            }
            Ok(Operation::DiscardDrawUpTo {
                maximum: None,
                draw_offset: offset_u64 as u8,
            })
        }
        other => Err(err(format!(
            "unsupported discard_draw_up_to schema_version `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_record() -> CardRecord {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Card",
            "layout": "normal",
            "mana_cost": "{1}{R}",
            "type_line": "Creature",
            "colors": ["R"],
            "color_identity": ["R"],
            "keywords": [],
            "faces": []
        }))
        .expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [{
                "face_id": "front",
                "name": "Test Card",
                "type_line": "Creature",
                "mana_cost": "{1}{R}"
            }],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn with_ctx(schema_version: u16, f: impl FnOnce(&LoweringContext<'_>)) {
        let record = test_record();
        let program = test_program();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        f(&ctx);
    }

    #[test]
    fn lowers_fixed_subset_v2() {
        with_ctx(6, |ctx| {
            let payload = json!({
                "op": "discard_draw_up_to",
                "schema_version": 2,
                "maximum": 2
            });
            let mut derivs = Vec::new();
            let op = lower_discard_draw_up_to(ctx, payload.as_object().unwrap(), &[], &mut derivs)
                .unwrap();
            assert_eq!(
                op,
                Operation::DiscardDrawUpTo {
                    maximum: Some(2),
                    draw_offset: 0,
                }
            );
        });
    }

    #[test]
    fn lowers_variable_subset_v3_offsets() {
        with_ctx(6, |ctx| {
            for offset in [0u8, 1u8] {
                let payload = json!({
                    "op": "discard_draw_up_to",
                    "schema_version": 3,
                    "maximum": "hand_size",
                    "draw_offset": offset
                });
                let mut derivs = Vec::new();
                let op =
                    lower_discard_draw_up_to(ctx, payload.as_object().unwrap(), &[], &mut derivs)
                        .unwrap();
                assert_eq!(
                    op,
                    Operation::DiscardDrawUpTo {
                        maximum: None,
                        draw_offset: offset,
                    }
                );
            }
        });
    }

    #[test]
    fn rejects_retain_discard_mana_and_invalid_shapes() {
        with_ctx(6, |ctx| {
            let mut derivs = Vec::new();
            let neheb = json!({
                "op": "discard_draw_up_to",
                "schema_version": 3,
                "maximum": "hand_size",
                "draw_offset": 0,
                "retain_discard_mana": "R"
            });
            assert!(
                lower_discard_draw_up_to(ctx, neheb.as_object().unwrap(), &[], &mut derivs)
                    .is_err()
            );

            let zero_max = json!({
                "op": "discard_draw_up_to",
                "schema_version": 2,
                "maximum": 0
            });
            assert!(
                lower_discard_draw_up_to(ctx, zero_max.as_object().unwrap(), &[], &mut derivs)
                    .is_err()
            );

            let bad_offset = json!({
                "op": "discard_draw_up_to",
                "schema_version": 3,
                "maximum": "hand_size",
                "draw_offset": 2
            });
            assert!(
                lower_discard_draw_up_to(ctx, bad_offset.as_object().unwrap(), &[], &mut derivs)
                    .is_err()
            );
        });
    }
}
