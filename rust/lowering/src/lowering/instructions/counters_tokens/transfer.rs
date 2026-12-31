//! Lowering for counter removal, movement, and doubling opcodes:
//! `remove_counters`, `move_counters` / `move_fixed_counter`, and
//! `double_counters` / `double_counters_on_targets`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, as_u16, err, require_v6, str_field,
};
use crate::lowering::quantities::lower_counter_kind;

use super::support::{
    as_positive_u32, is_permanent_target_req, parse_permanent_ref_slot, req_field, req_str,
    require_allowed_keys, require_exact_keys,
};

/// Fail-closed handler for `remove_counters` (41 corpus hits, 17 unique shapes).
///
/// Existing `Operation::RemoveAllCounters` removes *all* counters matching a predicate,
/// Lower `remove_counters` into [`Operation::RemoveCounters`].
///
/// Covers 37/41 corpus hits with exact keys `["op", "source", "card", "counter", "amount"]`:
/// - 32 hits on `$source.zone_object` (or `$source`) → `target: None`
/// - 5 hits on `$target.0` → `target: Some(0)` (requires a permanent target slot at index 0)
///
/// Fails closed on schema versions below 6 and on specialized trigger/followup flag variants:
/// - `suspended_time_removal` (2 hits: `Deep-Sea Kraken`, `Nihilith`)
/// - `first_main_charge_removal_mana_version` (1 hit: `Coalition Relic`)
/// - `upkeep_source_power_counter_balance` (1 hit: `Lily Bowen, Raging Grandma`)
pub(crate) fn lower_remove_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "remove_counters")?;
    for (flag, reason) in [
        (
            "suspended_time_removal",
            "requires suspended-exile trigger envelope",
        ),
        (
            "first_main_charge_removal_mana_version",
            "requires first-main charge-removal-to-mana followup",
        ),
        (
            "upkeep_source_power_counter_balance",
            "requires upkeep source-power counter-balance operation",
        ),
    ] {
        if map.contains_key(flag) {
            let counter = map
                .get("counter")
                .and_then(Value::as_str)
                .unwrap_or("<unknown>");
            return Err(err(format!(
                "remove_counters (counter=`{counter}`, `{flag}`) is unrepresented: {reason}"
            )));
        }
    }

    require_exact_keys(map, &["op", "source", "card", "counter", "amount"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("remove_counters requires `source: \"$source\"`"));
    }

    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let count = as_positive_u32(req_field(map, "amount")?)
        .ok_or_else(|| err("remove_counters `amount` must be a positive integer"))?;
    let card_ref = req_str(map, "card")?;
    let target = parse_permanent_ref_slot("remove_counters", card_ref, targets)?;

    Ok(Operation::RemoveCounters {
        target,
        kind,
        count,
    })
}

/// Lower non-optional `move_counters` / `move_fixed_counter` into [`Operation::MoveCounters`].
///
/// Always emits `optional: false`; `optional: true` and `optional_*` forms fail closed
/// until runtime optional choice continuation support lands.
///
/// Supported `move_fixed_counter` forms:
/// - `source_one_to_creature`: moves 1 counter from `$source` (`from: None`) to `$target.0` (`to: Some(0)`)
/// - `two_distinct_targets`: moves counters from `$target.i` to `$target.j` (`i != j`)
/// - `controlled_target_to_source`: moves counters from `$target.i` to `$source` (`to: None`)
///
/// Also accepts generic `move_counters` with `from_ref` / `to_ref` (or `from` / `to`),
/// optional `counter`, optional positive integer `amount`, and `optional` absent or `false`.
pub(crate) fn lower_move_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("move_fixed_counter");
    require_v6(ctx, op)?;

    if map.get("optional") == Some(&Value::Bool(true)) {
        return Err(err(
            "move_counters/move_fixed_counter with `optional: true` is unrepresented: \
             requires an optional choice continuation",
        ));
    }

    match op {
        "move_fixed_counter" => {
            let form = req_str(map, "form")?;
            if form.starts_with("optional_") {
                return Err(err(format!(
                    "move_fixed_counter (form=`{form}`) is unrepresented: \
                     optional MoveCounters requires an optional choice continuation"
                )));
            }
            if let Some(player) = map.get("player")
                && player.as_str() != Some("$controller")
            {
                return Err(err(
                    "move_fixed_counter requires `player: \"$controller\"`",
                ));
            }
            let from_ref = req_str(map, "from_ref")?;
            let to_ref = req_str(map, "to_ref")?;
            let (from, to, count) = match form {
                "source_one_to_creature" => {
                    require_allowed_keys(
                        map,
                        &[
                            "op",
                            "form",
                            "from_ref",
                            "to_ref",
                            "player",
                            "schema_version",
                            "counter",
                        ],
                    )?;
                    let from = parse_permanent_ref_slot("move_fixed_counter", from_ref, targets)?;
                    if from.is_some() {
                        return Err(err(
                            "move_fixed_counter `source_one_to_creature` requires `from_ref: \"$source\"`",
                        ));
                    }
                    let to = parse_permanent_ref_slot("move_fixed_counter", to_ref, targets)?;
                    if to.is_none() {
                        return Err(err(
                            "move_fixed_counter `source_one_to_creature` requires a permanent target `to_ref`",
                        ));
                    }
                    (from, to, Some(1))
                }
                "two_distinct_targets" => {
                    require_allowed_keys(
                        map,
                        &[
                            "op",
                            "form",
                            "from_ref",
                            "to_ref",
                            "player",
                            "schema_version",
                            "counter",
                            "amount",
                        ],
                    )?;
                    let from = parse_permanent_ref_slot("move_fixed_counter", from_ref, targets)?;
                    let to = parse_permanent_ref_slot("move_fixed_counter", to_ref, targets)?;
                    if from.is_none() || to.is_none() {
                        return Err(err(
                            "move_fixed_counter `two_distinct_targets` requires two target slots",
                        ));
                    }
                    let count = match map.get("amount") {
                        Some(val) => Some(as_positive_u32(val).ok_or_else(|| {
                            err("move_fixed_counter `amount` must be a positive integer")
                        })?),
                        None => None,
                    };
                    (from, to, count)
                }
                "controlled_target_to_source" => {
                    require_allowed_keys(
                        map,
                        &[
                            "op",
                            "form",
                            "from_ref",
                            "to_ref",
                            "player",
                            "schema_version",
                            "counter",
                            "amount",
                        ],
                    )?;
                    let from = parse_permanent_ref_slot("move_fixed_counter", from_ref, targets)?;
                    if from.is_none() {
                        return Err(err(
                            "move_fixed_counter `controlled_target_to_source` requires a permanent target `from_ref`",
                        ));
                    }
                    let to = parse_permanent_ref_slot("move_fixed_counter", to_ref, targets)?;
                    if to.is_some() {
                        return Err(err(
                            "move_fixed_counter `controlled_target_to_source` requires `to_ref: \"$source\"`",
                        ));
                    }
                    let count = match map.get("amount") {
                        Some(val) => Some(as_positive_u32(val).ok_or_else(|| {
                            err("move_fixed_counter `amount` must be a positive integer")
                        })?),
                        None => None,
                    };
                    (from, to, count)
                }
                other => {
                    return Err(err(format!(
                        "move_fixed_counter (form=`{other}`, from_ref=`{from_ref}`, to_ref=`{to_ref}`) \
                         is unrepresented on non-optional `Operation::MoveCounters`"
                    )));
                }
            };
            if from == to {
                return Err(err(
                    "move_fixed_counter requires distinct source and destination",
                ));
            }
            let kind = match map.get("counter") {
                Some(val) => {
                    let name = val
                        .as_str()
                        .ok_or_else(|| err("move_fixed_counter `counter` must be a string"))?;
                    Some(lower_counter_kind(name, ctx.schema_version)?)
                }
                None => None,
            };
            Ok(Operation::MoveCounters {
                from,
                to,
                kind,
                count,
                optional: false,
            })
        }
        "move_counters" => {
            require_allowed_keys(
                map,
                &[
                    "op",
                    "from",
                    "to",
                    "from_ref",
                    "to_ref",
                    "counter",
                    "amount",
                    "optional",
                    "source",
                    "player",
                    "schema_version",
                ],
            )?;
            if let Some(opt_val) = map.get("optional")
                && opt_val != &Value::Bool(false)
            {
                return Err(err(
                    "move_counters `optional` must be false (optional: true is unrepresented)",
                ));
            }
            let from_ref = map
                .get("from_ref")
                .or_else(|| map.get("from"))
                .and_then(Value::as_str)
                .ok_or_else(|| err("move_counters requires `from_ref` or `from` string"))?;
            let to_ref = map
                .get("to_ref")
                .or_else(|| map.get("to"))
                .and_then(Value::as_str)
                .ok_or_else(|| err("move_counters requires `to_ref` or `to` string"))?;
            let from = parse_permanent_ref_slot("move_counters", from_ref, targets)?;
            let to = parse_permanent_ref_slot("move_counters", to_ref, targets)?;
            if from == to {
                return Err(err(
                    "move_counters requires distinct source and destination",
                ));
            }
            let kind = match map.get("counter") {
                Some(val) => {
                    let name = val
                        .as_str()
                        .ok_or_else(|| err("move_counters `counter` must be a string"))?;
                    Some(lower_counter_kind(name, ctx.schema_version)?)
                }
                None => None,
            };
            let count = match map.get("amount") {
                Some(val) => Some(
                    as_positive_u32(val)
                        .ok_or_else(|| err("move_counters `amount` must be a positive integer"))?,
                ),
                None => None,
            };
            Ok(Operation::MoveCounters {
                from,
                to,
                kind,
                count,
                optional: false,
            })
        }
        other => Err(err(format!("unexpected move_counters opcode `{other}`"))),
    }
}

/// Lower `double_counters` / `double_counters_on_targets` (13 corpus hits, 3 shapes)
/// into [`Operation::DoubleCountersOnTargets`].
///
/// Corpus shapes (`cards: "$targets"`, `source: "$source"`, `schema_version: 1`):
/// - `maximum_targets: 1` (10 hits, e.g. `Aetheric Amplifier`) → `targets: vec![0]`, `announced_target_count: false`
/// - `maximum_targets: 2` (1 hit, `Zimone, Paradox Sculptor`) → `targets: vec![0, 1]`, `announced_target_count: false`
/// - `maximum_targets: { "kind": "selected_target_count", "schema_version": 1 }` with
///   `announced_target_count: true` (2 hits, e.g. `The Thing`) → `targets: vec![]`, `announced_target_count: true`
pub(crate) fn lower_double_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("double_counters_on_targets");
    require_v6(ctx, op)?;
    if !matches!(op, "double_counters_on_targets" | "double_counters") {
        return Err(err(format!("unexpected double_counters opcode `{op}`")));
    }

    require_allowed_keys(
        map,
        &[
            "op",
            "source",
            "cards",
            "maximum_targets",
            "announced_target_count",
            "schema_version",
            "counter",
        ],
    )?;
    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "double_counters_on_targets requires `source: \"$source\"`",
        ));
    }
    if str_field(map, "cards") != Some("$targets") {
        return Err(err(
            "double_counters_on_targets requires `cards: \"$targets\"`",
        ));
    }
    if as_u16(req_field(map, "schema_version")?) != Some(1) {
        return Err(err(
            "double_counters_on_targets requires `schema_version: 1`",
        ));
    }

    let announced = match map.get("announced_target_count") {
        None => false,
        Some(Value::Bool(b)) => *b,
        Some(_) => {
            return Err(err(
                "double_counters_on_targets `announced_target_count` must be a boolean",
            ));
        }
    };

    let kind = match map.get("counter") {
        Some(val) => {
            let name = val
                .as_str()
                .ok_or_else(|| err("double_counters_on_targets `counter` must be a string"))?;
            Some(lower_counter_kind(name, ctx.schema_version)?)
        }
        None => None,
    };

    let max_val = req_field(map, "maximum_targets")?;
    let (target_slots, announced_target_count) = if let Some(obj) = max_val.as_object() {
        require_exact_keys(obj, &["kind", "schema_version"])?;
        if req_str(obj, "kind")? != "selected_target_count"
            || as_u16(&obj["schema_version"]) != Some(1)
        {
            return Err(err(
                "double_counters_on_targets object `maximum_targets` must be \
                 `{ kind: \"selected_target_count\", schema_version: 1 }`",
            ));
        }
        if !announced {
            return Err(err(
                "double_counters_on_targets `selected_target_count` requires `announced_target_count: true`",
            ));
        }
        for (idx, req) in targets.iter().enumerate() {
            if !is_permanent_target_req(req) {
                return Err(err(format!(
                    "double_counters_on_targets target slot {idx} must be a permanent target"
                )));
            }
        }
        (Vec::new(), true)
    } else if let Some(raw_max) = max_val.as_u64() {
        let count = u8::try_from(raw_max)
            .ok()
            .filter(|n| *n > 0)
            .ok_or_else(|| {
                err("double_counters_on_targets `maximum_targets` must be a positive integer")
            })?;
        if targets.len() < usize::from(count) {
            return Err(err(format!(
                "double_counters_on_targets requires at least {count} permanent target slot(s), got {}",
                targets.len()
            )));
        }
        for (idx, req) in targets.iter().take(usize::from(count)).enumerate() {
            if !is_permanent_target_req(req) {
                return Err(err(format!(
                    "double_counters_on_targets target slot {idx} must be a permanent target"
                )));
            }
        }
        ((0..count).collect(), announced)
    } else {
        return Err(err(
            "double_counters_on_targets `maximum_targets` must be a positive integer or `selected_target_count` object",
        ));
    };

    Ok(Operation::DoubleCountersOnTargets {
        targets: target_slots,
        kind,
        announced_target_count,
    })
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use super::*;
    use super::super::support::{as_map, make_ctx_data};
    use serde_json::json;

    #[test]
    fn remove_move_double_counters_require_v6_and_lower_faithfully() {
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![]);
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let one_creature = [TargetRequirement::Creature];
        let two_creatures = [TargetRequirement::Creature, TargetRequirement::Creature];

        // Schema v6 gating
        let rem_src = json!({ "op": "remove_counters", "card": "$source.zone_object", "counter": "depletion", "amount": 1, "source": "$source" });
        let mov_src = json!({ "op": "move_fixed_counter", "form": "source_one_to_creature", "from_ref": "$source", "to_ref": "$target.0", "player": "$controller", "schema_version": 7 });
        let dbl_one = json!({ "op": "double_counters_on_targets", "cards": "$targets", "maximum_targets": 1, "schema_version": 1, "source": "$source" });
        for res in [
            lower_remove_counters(&ctx_v5, as_map(&rem_src), &[], &mut derivs),
            lower_move_counters(&ctx_v5, as_map(&mov_src), &one_creature, &mut derivs),
            lower_double_counters(&ctx_v5, as_map(&dbl_one), &one_creature, &mut derivs),
        ] {
            assert!(res.unwrap_err().message.contains("schema version 6+"));
        }

        // remove_counters: source & target forms including new CounterKinds (point, -2/-2)
        assert_eq!(
            lower_remove_counters(&ctx_v6, as_map(&rem_src), &[], &mut derivs).unwrap(),
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Depletion,
                count: 1,
            }
        );

        let rem_point = json!({ "op": "remove_counters", "card": "$source.zone_object", "counter": "point", "amount": 1, "source": "$source" });
        assert_eq!(
            lower_remove_counters(&ctx_v6, as_map(&rem_point), &[], &mut derivs).unwrap(),
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Point,
                count: 1,
            }
        );

        let rem_m2 = json!({ "op": "remove_counters", "card": "$source.zone_object", "counter": "-2/-2", "amount": 2, "source": "$source" });
        assert_eq!(
            lower_remove_counters(&ctx_v6, as_map(&rem_m2), &[], &mut derivs).unwrap(),
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::MinusTwoMinusTwo,
                count: 2,
            }
        );

        let rem_tgt = json!({ "op": "remove_counters", "card": "$target.0", "counter": "lore", "amount": 1, "source": "$source" });
        assert_eq!(
            lower_remove_counters(&ctx_v6, as_map(&rem_tgt), &one_creature, &mut derivs).unwrap(),
            Operation::RemoveCounters {
                target: Some(0),
                kind: CounterKind::Lore,
                count: 1,
            }
        );
        // Missing or non-permanent target slot rejects
        assert!(lower_remove_counters(&ctx_v6, as_map(&rem_tgt), &[], &mut derivs).is_err());
        assert!(
            lower_remove_counters(
                &ctx_v6,
                as_map(&rem_tgt),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );

        // Specialized remove_counters flags remain fail-closed
        let rem_susp = json!({ "op": "remove_counters", "amount": 1, "counter": "time", "event": "spell.cast", "suspended_time_removal": 1 });
        assert!(
            lower_remove_counters(&ctx_v6, as_map(&rem_susp), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("suspended_time_removal")
        );

        let rem_relic = json!({ "op": "remove_counters", "amount": 1, "card": "$source.zone_object", "counter": "charge", "first_main_charge_removal_mana_version": 1, "source": "$source" });
        assert!(
            lower_remove_counters(&ctx_v6, as_map(&rem_relic), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("first_main_charge_removal_mana_version")
        );

        let rem_lily = json!({ "op": "remove_counters", "amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "source": "$source", "upkeep_source_power_counter_balance": 1 });
        assert!(
            lower_remove_counters(&ctx_v6, as_map(&rem_lily), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("upkeep_source_power_counter_balance")
        );

        // move_fixed_counter: supported non-optional forms
        assert_eq!(
            lower_move_counters(&ctx_v6, as_map(&mov_src), &one_creature, &mut derivs).unwrap(),
            Operation::MoveCounters {
                from: None,
                to: Some(0),
                kind: None,
                count: Some(1),
                optional: false,
            }
        );

        let mov_two = json!({ "op": "move_fixed_counter", "form": "two_distinct_targets", "from_ref": "$target.0", "to_ref": "$target.1", "player": "$controller", "schema_version": 7 });
        assert_eq!(
            lower_move_counters(&ctx_v6, as_map(&mov_two), &two_creatures, &mut derivs).unwrap(),
            Operation::MoveCounters {
                from: Some(0),
                to: Some(1),
                kind: None,
                count: None,
                optional: false,
            }
        );

        let mov_to_src = json!({ "op": "move_fixed_counter", "form": "controlled_target_to_source", "from_ref": "$target.0", "to_ref": "$source", "player": "$controller", "schema_version": 7 });
        assert_eq!(
            lower_move_counters(&ctx_v6, as_map(&mov_to_src), &one_creature, &mut derivs).unwrap(),
            Operation::MoveCounters {
                from: Some(0),
                to: None,
                kind: None,
                count: None,
                optional: false,
            }
        );

        // Generic move_counters non-optional
        let mov_gen = json!({ "op": "move_counters", "from_ref": "$target.0", "to_ref": "$target.1", "counter": "+1/+1", "amount": 2, "optional": false });
        assert_eq!(
            lower_move_counters(&ctx_v6, as_map(&mov_gen), &two_creatures, &mut derivs).unwrap(),
            Operation::MoveCounters {
                from: Some(0),
                to: Some(1),
                kind: Some(CounterKind::PlusOnePlusOne),
                count: Some(2),
                optional: false,
            }
        );

        // move_counters / move_fixed_counter: optional and same-endpoint fail closed
        let mov_opt_form = json!({ "op": "move_fixed_counter", "form": "optional_all_source_to_creature", "from_ref": "$source", "to_ref": "$target.0", "player": "$controller", "schema_version": 7 });
        assert!(
            lower_move_counters(&ctx_v6, as_map(&mov_opt_form), &one_creature, &mut derivs)
                .unwrap_err()
                .message
                .contains("optional")
        );

        let mov_opt_flag = json!({ "op": "move_counters", "from_ref": "$source", "to_ref": "$target.0", "optional": true });
        assert!(
            lower_move_counters(&ctx_v6, as_map(&mov_opt_flag), &one_creature, &mut derivs)
                .unwrap_err()
                .message
                .contains("optional")
        );

        let mov_same = json!({ "op": "move_fixed_counter", "form": "two_distinct_targets", "from_ref": "$target.0", "to_ref": "$target.0", "player": "$controller", "schema_version": 7 });
        assert!(lower_move_counters(&ctx_v6, as_map(&mov_same), &two_creatures, &mut derivs).is_err());

        let mov_unrep = json!({ "op": "move_fixed_counter", "form": "source_gives_counters_then_draw", "from_ref": "$source", "to_ref": "$target.0", "player": "$controller", "schema_version": 7 });
        assert!(lower_move_counters(&ctx_v6, as_map(&mov_unrep), &one_creature, &mut derivs).is_err());

        // double_counters_on_targets: all 3 corpus shapes
        assert_eq!(
            lower_double_counters(&ctx_v6, as_map(&dbl_one), &one_creature, &mut derivs).unwrap(),
            Operation::DoubleCountersOnTargets {
                targets: vec![0],
                kind: None,
                announced_target_count: false,
            }
        );

        let dbl_two = json!({ "op": "double_counters_on_targets", "cards": "$targets", "maximum_targets": 2, "schema_version": 1, "source": "$source" });
        assert_eq!(
            lower_double_counters(&ctx_v6, as_map(&dbl_two), &two_creatures, &mut derivs).unwrap(),
            Operation::DoubleCountersOnTargets {
                targets: vec![0, 1],
                kind: None,
                announced_target_count: false,
            }
        );
        // Rejects fewer target slots than maximum_targets
        assert!(lower_double_counters(&ctx_v6, as_map(&dbl_two), &one_creature, &mut derivs).is_err());

        let dbl_sel = json!({ "op": "double_counters_on_targets", "announced_target_count": true, "cards": "$targets", "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 }, "schema_version": 1, "source": "$source" });
        assert_eq!(
            lower_double_counters(&ctx_v6, as_map(&dbl_sel), &[], &mut derivs).unwrap(),
            Operation::DoubleCountersOnTargets {
                targets: vec![],
                kind: None,
                announced_target_count: true,
            }
        );

        let dbl_sel_no_flag = json!({ "op": "double_counters_on_targets", "cards": "$targets", "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 }, "schema_version": 1, "source": "$source" });
        assert!(lower_double_counters(&ctx_v6, as_map(&dbl_sel_no_flag), &[], &mut derivs).is_err());
    }
}
