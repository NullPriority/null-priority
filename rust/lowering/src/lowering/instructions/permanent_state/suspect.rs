//! Suspect opcode lowerer (CR 701.60 -> Operation::Suspect* / ClearSuspected).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::targets::{is_creature_target_list};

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

/// Lower `suspect` / `suspect_permanent` (CR 701.60) into:
/// - [`Operation::Suspect`] (single) or [`Operation::Sequence`] of
///   [`Operation::Suspect`] (multi) for `card: "$target.0"` or
///   `cards: "$targets"` (1..=u8::MAX creature targets),
/// - [`Operation::SuspectSource`] for `card: "$source.zone_object"` (untargeted),
/// - [`Operation::SuspectSourceAttachment`] for `card: { kind:
///   "source_attachment", relation: "enchanted_object", required_card_type:
///   "creature", schema_version: 1 }` (untargeted), or
/// - [`Operation::ClearSuspected`] (battlefield creature predicate) for
///   `clear: "suspected_creatures"` (untargeted).
///
/// Admits schema v6+. Keeps `$target_group.*`, unknown `clear` values, extra
/// fields, and non-matching target shapes failing closed.
pub(crate) fn lower_suspect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("suspect requires schema version 6+"));
    }
    if map.contains_key("clear") {
        require_exact_keys("suspect_permanent", map, &["op", "clear"])?;
        if str_field(map, "op") != Some("suspect_permanent") {
            return Err(err(
                "suspect `clear` requires `op: \"suspect_permanent\"`",
            ));
        }
        if str_field(map, "clear") != Some("suspected_creatures") {
            return Err(err(
                "suspect_permanent `clear` requires `\"suspected_creatures\"`",
            ));
        }
        if !targets.is_empty() {
            return Err(err("suspect_permanent `clear` must be untargeted"));
        }
        return Ok(Operation::ClearSuspected {
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
        });
    }
    if exact_keys(map, &["op", "cards"]) {
        if str_field(map, "cards") != Some("$targets") {
            return Err(err("suspect_permanent requires `cards: \"$targets\"`"));
        }
        if targets.is_empty() || targets.len() > usize::from(u8::MAX) {
            return Err(err(format!(
                "suspect_permanent target count {} is outside 1..={}",
                targets.len(),
                u8::MAX
            )));
        }
        if !targets
            .iter()
            .all(|t| is_creature_target_list(std::slice::from_ref(t)))
        {
            return Err(err(
                "suspect_permanent requires creature target requirements only",
            ));
        }
        if targets.len() == 1 {
            return Ok(Operation::Suspect { target: 0 });
        }
        let body = (0..targets.len() as u8)
            .map(|slot| Operation::Suspect { target: slot })
            .collect();
        return Ok(Operation::Sequence { body });
    }
    require_exact_keys("suspect", map, &["op", "card"])?;
    match map.get("card") {
        Some(Value::String(card)) if card == "$target.0" => {
            if !is_creature_target_list(targets) {
                return Err(err(
                    "suspect requires exactly 1 creature target requirement",
                ));
            }
            Ok(Operation::Suspect { target: 0 })
        }
        Some(Value::String(card)) if card == "$source.zone_object" => {
            if !targets.is_empty() {
                return Err(err(
                    "suspect with `card: \"$source.zone_object\"` must be untargeted",
                ));
            }
            Ok(Operation::SuspectSource)
        }
        Some(Value::Object(card_map)) => {
            require_exact_keys(
                "suspect card",
                card_map,
                &["kind", "relation", "required_card_type", "schema_version"],
            )?;
            if str_field(card_map, "kind") != Some("source_attachment")
                || str_field(card_map, "relation") != Some("enchanted_object")
                || str_field(card_map, "required_card_type") != Some("creature")
                || card_map.get("schema_version").and_then(Value::as_u64) != Some(1)
            {
                return Err(err(
                    "suspect source_attachment card requires kind=\"source_attachment\", relation=\"enchanted_object\", required_card_type=\"creature\", schema_version=1",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "suspect with `source_attachment` card must be untargeted",
                ));
            }
            Ok(Operation::SuspectSourceAttachment)
        }
        _ => Err(err(
            "suspect requires `card: \"$target.0\"`, `\"$source.zone_object\"`, or a source_attachment object",
        )),
    }
}
