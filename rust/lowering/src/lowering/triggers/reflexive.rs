//! Strict parser for v4 `reflexive_program` payloads (CR 603.12)
//! targeting `Operation::ReflexiveTrigger`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::lower_instruction_with_derivatives;

const REFLEXIVE_PROGRAM_V4_ALLOWED_KEYS: &[&str] = &[
    "kind",
    "schema_version",
    "controller",
    "effects",
    "body",
    "target_schema",
    "targets",
    "target_schema_present",
    "paid_x_binding",
    "mechanic_ids",
    "payment_kind",
];

const REFLEXIVE_PAYMENT_KINDS: &[&str] = &[
    "mana",
    "sacrifice",
    "sacrifice_source",
    "source_sacrifice",
    "discard",
    "pay_life",
    "life",
    "energy",
    "pay_energy",
    "tap",
    "exile",
    "exile_from_graveyard",
    "blight",
    "remove_source_counter",
    "return_to_owner_hand",
    "return_owner_hand",
];

/// Strict parser for v4 `reflexive_program` payloads (CR 603.12)
/// targeting `Operation::ReflexiveTrigger`.
pub(crate) fn parse_reflexive_program_v4(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reflexive_program requires schema version 6+"));
    }
    for key in map.keys() {
        if !REFLEXIVE_PROGRAM_V4_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "reflexive_program has unsupported field `{key}`"
            )));
        }
    }
    if let Some(kind_val) = map.get("kind") {
        if kind_val.as_str() != Some("reflexive_trigger_program") {
            return Err(err(
                "reflexive_program `kind` must be `\"reflexive_trigger_program\"`",
            ));
        }
    }
    if let Some(ver_val) = map.get("schema_version") {
        let Some(ver) = ver_val.as_u64() else {
            return Err(err(
                "reflexive_program `schema_version` must be a positive integer",
            ));
        };
        if !(1..=4).contains(&ver) {
            return Err(err(format!(
                "reflexive_program `schema_version` {ver} is unsupported (expected 1..=4)"
            )));
        }
    }
    if let Some(pk_val) = map.get("payment_kind") {
        let Some(pk) = pk_val.as_str() else {
            return Err(err("reflexive_program `payment_kind` must be a string"));
        };
        if !REFLEXIVE_PAYMENT_KINDS.contains(&pk) {
            return Err(err(format!(
                "reflexive_program has unsupported `payment_kind` `{pk}`"
            )));
        }
    }

    let controller = match map.get("controller") {
        None => RecipientRef::Controller,
        Some(v) => match v.as_str() {
            Some("$controller") => RecipientRef::Controller,
            Some("$target.current_controller.0") if targets.len() == 1 => {
                RecipientRef::TargetController { slot: 0 }
            }
            Some("$target.0") if targets.len() == 1 => RecipientRef::AnnouncedTarget { slot: 0 },
            other => {
                return Err(err(format!(
                    "reflexive_program has unsupported `controller` {other:?}"
                )));
            }
        },
    };

    let target_schema_present = match map.get("target_schema_present") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("reflexive_program `target_schema_present` must be a boolean"))?,
    };
    if let Some(ts) = map.get("target_schema") {
        if !ts.is_null() {
            return Err(err(
                "reflexive_program non-null `target_schema` is not yet representable on Operation::ReflexiveTrigger",
            ));
        }
    }
    if let Some(t) = map.get("targets") {
        if !t.is_null() && !t.as_array().is_some_and(Vec::is_empty) {
            return Err(err(
                "reflexive_program non-empty `targets` is not yet representable on Operation::ReflexiveTrigger",
            ));
        }
    }

    let paid_x_binding = match map.get("paid_x_binding") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("reflexive_program `paid_x_binding` must be a boolean"))?,
    };

    let mechanic_ids = match map.get("mechanic_ids") {
        None => Vec::new(),
        Some(v) => {
            let items = v
                .as_array()
                .ok_or_else(|| err("reflexive_program `mechanic_ids` must be an array"))?;
            let mut ids = Vec::with_capacity(items.len());
            for item in items {
                let Some(s) = item.as_str() else {
                    return Err(err(
                        "reflexive_program `mechanic_ids` entries must be strings",
                    ));
                };
                if s.is_empty() || s.trim() != s {
                    return Err(err(
                        "reflexive_program `mechanic_ids` entries must be non-empty and trimmed",
                    ));
                }
                if ids.iter().any(|existing: &String| existing == s) {
                    return Err(err(format!(
                        "reflexive_program `mechanic_ids` contains duplicate `{s}`"
                    )));
                }
                ids.push(s.to_string());
            }
            ids
        }
    };

    let body_items = match (map.get("effects"), map.get("body")) {
        (Some(a), None) | (None, Some(a)) => a
            .as_array()
            .ok_or_else(|| err("reflexive_program body must be an array"))?,
        _ => {
            return Err(err(
                "reflexive_program requires exactly one of `effects` or `body`",
            ));
        }
    };
    if body_items.is_empty() {
        return Err(err("reflexive_program requires a non-empty `effects`/`body`"));
    }

    let mut body = Vec::with_capacity(body_items.len());
    for (idx, item) in body_items.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        body.push(lower_instruction_with_derivatives(
            &child_ctx,
            item,
            targets,
            derivatives,
        )?);
    }

    let op = Operation::ReflexiveTrigger {
        controller,
        target_schema_present,
        body,
        paid_x_binding,
        mechanic_ids,
    };
    op.validate()
        .map_err(|_| err("reflexive_program failed Operation::validate"))?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;


    fn make_ctx_data(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("w7:{event}:front:n1"),
            ability_id: format!("w7:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7-card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7-card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be JSON object")
    }

    #[test]
    fn parses_reflexive_program_v4_corpus_shapes_and_fails_closed() {
        let (record, program) = make_ctx_data("creature.enter", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Corpus shapes: mana, sacrifice, discard.
        for payment_kind in ["mana", "sacrifice", "discard"] {
            let payload = json!({
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "payment_kind": payment_kind,
                "controller": "$controller",
                "paid_x_binding": payment_kind == "mana",
                "mechanic_ids": ["reflexive_trigger"],
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            });
            assert_eq!(
                parse_reflexive_program_v4(&ctx, as_map(&payload), &[], &mut derivatives).unwrap(),
                Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller,
                    target_schema_present: false,
                    body: vec![Operation::Draw { amount: 1 }],
                    paid_x_binding: payment_kind == "mana",
                    mechanic_ids: vec!["reflexive_trigger".to_string()],
                }
            );
        }

        // Empty body fails closed.
        let empty = json!({
            "kind": "reflexive_trigger_program",
            "effects": []
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&empty), &[], &mut derivatives).is_err());

        // Unknown field fails closed.
        let unknown = json!({
            "kind": "reflexive_trigger_program",
            "extra_field": true,
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&unknown), &[], &mut derivatives).is_err());

        // Non-null target_schema fails closed.
        let with_targets = json!({
            "kind": "reflexive_trigger_program",
            "target_schema": { "slot": 0 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(
            parse_reflexive_program_v4(&ctx, as_map(&with_targets), &[], &mut derivatives).is_err()
        );

        // Duplicate mechanic_ids fails closed.
        let dup_mech = json!({
            "kind": "reflexive_trigger_program",
            "mechanic_ids": ["a", "a"],
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&dup_mech), &[], &mut derivatives).is_err());

        // Unsupported controller fails closed.
        let bad_ctrl = json!({
            "kind": "reflexive_trigger_program",
            "controller": "$context.defending_player",
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
        });
        assert!(parse_reflexive_program_v4(&ctx, as_map(&bad_ctrl), &[], &mut derivatives).is_err());
    }
}
