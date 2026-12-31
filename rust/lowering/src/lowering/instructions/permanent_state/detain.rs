//! Detain opcode lowerer (CR 701.29 -> Operation::Detain).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::targets::is_permanent_target_list;

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

/// Lower plain `detain` / `detain_permanents` (CR 701.29) into
/// [`Operation::Detain`] (single) or [`Operation::Sequence`] of
/// [`Operation::Detain`] (multi).
///
/// Admits schema v6+ with either:
/// - `{"op": "detain" | "detain_permanents", "card": "$target.0"}` (single
///   permanent target), or
/// - `{"op": "detain_permanents", "cards": "$targets", "schema_version": 1}`
///   (1..=u8::MAX battlefield permanent targets — matches 10/11 corpus shapes).
/// Keeps `maximum_mana_value` and non-plain shapes failing closed.
pub(crate) fn lower_detain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("maximum_mana_value") {
        return Err(err(
            "detain_permanents with `maximum_mana_value` is outside the closed Operation::Detain contract (CR 701.29)",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("detain requires schema version 6+"));
    }
    if exact_keys(map, &["op", "cards", "schema_version"]) {
        if map.get("schema_version").and_then(Value::as_u64) != Some(1) {
            return Err(err("detain_permanents requires `schema_version: 1`"));
        }
        if str_field(map, "cards") != Some("$targets") {
            return Err(err("detain_permanents requires `cards: \"$targets\"`"));
        }
        if targets.is_empty() || targets.len() > usize::from(u8::MAX) {
            return Err(err(format!(
                "detain_permanents target count {} is outside 1..={}",
                targets.len(),
                u8::MAX
            )));
        }
        if !targets.iter().all(TargetRequirement::is_battlefield_object) {
            return Err(err(
                "detain_permanents requires battlefield permanent target requirements only",
            ));
        }
        if targets.len() == 1 {
            return Ok(Operation::Detain { target: 0 });
        }
        let body = (0..targets.len() as u8)
            .map(|slot| Operation::Detain { target: slot })
            .collect();
        return Ok(Operation::Sequence { body });
    }
    require_exact_keys("detain", map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("detain requires `card: \"$target.0\"`"));
    }
    if !is_permanent_target_list(targets) {
        return Err(err(
            "detain requires exactly 1 permanent target requirement",
        ));
    }
    Ok(Operation::Detain { target: 0 })
}
