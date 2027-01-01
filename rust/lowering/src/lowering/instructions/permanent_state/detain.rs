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
/// A maximum mana value uses the exact untargeted opposing nonland cohort.
pub(crate) fn lower_detain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("detain requires schema version 6+"));
    }
    if map.contains_key("maximum_mana_value") {
        return lower_opponents_nonland_detain(ctx, map, targets);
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

fn lower_opponents_nonland_detain(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let fail = || err("detain maximum_mana_value requires an exact opposing nonland entry trigger");
    require_exact_keys("detain_permanents", map, &["op", "schema_version", "maximum_mana_value"])?;
    let maximum = map["maximum_mana_value"].as_u64()
        .and_then(|value| u16::try_from(value).ok()).ok_or_else(fail)?;
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if !targets.is_empty() || ability.target_schema.is_some() || !ability.modes.is_empty()
        || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || !ability.has_capability("continuous.resolution.detain")
        || !ability.has_capability("trigger.event.normalized_zone_change")
        || !ability.event_condition.as_ref().is_none_or(Value::is_null)
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || map["schema_version"].as_u64() != Some(1) || str_field(map,"op") != Some("detain_permanents")
    {
        return Err(fail());
    }
    let line = ability.source_line().and_then(|line| line.checked_sub(1)).ok_or_else(fail)?;
    let face_text = ctx.face.filter(|face| !face.oracle_text.is_empty())
        .map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
    let (_, body) = face_text.lines().nth(line as usize)
        .and_then(|printed| printed.split_once(", ")).ok_or_else(fail)?;
    let clause = body.split_once(" (").map_or(body, |(head, _)| head);
    if clause != format!("detain each nonland permanent your opponents control with mana value {maximum} or less.") {
        return Err(fail());
    }
    Ok(Operation::DetainOpponentsNonlands { maximum_mana_value: maximum })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    #[test]
    fn bounded_detain_requires_the_exact_printed_untargeted_opponent_cohort() {
        let mut record = CardRecord { oracle_text:
            "When this creature enters, detain each nonland permanent your opponents control with mana value 4 or less.".into(),
            ..Default::default()
        };
        let program = CardProgram::default();
        let node = json!({"op":"detain_permanents","schema_version":1,"maximum_mana_value":4});
        let ability = AbilityIR { event:"permanent.enter.self".into(), active_zone:"battlefield".into(),
            capability_dependencies: vec!["continuous.resolution.detain".into(),
                "trigger.event.normalized_zone_change".into()],
            provenance: json!({"source_span":{"line":1}}), effects:vec![node.clone()],
            ..Default::default()
        };
        let check = |record: &CardRecord, node: &Value| {
            let mut ctx = LoweringContext::new(record, &program, 6);
            ctx.current_ability = Some(&ability);
            lower_detain(&ctx,node.as_object().unwrap(),&[],&mut Vec::new())
        };
        assert_eq!(check(&record,&node).unwrap(), Operation::DetainOpponentsNonlands { maximum_mana_value:4 });
        record.oracle_text = record.oracle_text.replace("your opponents", "you");
        assert!(check(&record,&node).is_err());
    }
}
