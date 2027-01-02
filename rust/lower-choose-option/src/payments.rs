//! Strict lowering for non-mana `offer_optional_payment` /
//! `offer_optional_mana_payment` with `source` / `decline` / `reflexive_program`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use np_card_program::artifacts::instruction_path::InstructionBranch;
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_game_types::object::Zone;

use crate::ChooseOptionHooks;
use crate::apnap::{as_positive_u16, is_source_ref};
use crate::modes::missing_variant;
use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::lower_counter_kind;
use np_lower_triggers::reflexive::parse_reflexive_program_v4;

const OPTIONAL_PAYMENT_W7_ALLOWED_KEYS: &[&str] = &[
    "op",
    "player",
    "payment",
    "cost",
    "source",
    "decline",
    "effects",
    "then_body",
    "else_body",
    "else_effects",
    "declined_effects",
    "reflexive_program",
    "schema_version",
    "kind",
    "reason",
    "role",
];

fn source_battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        is_source: true,
        ..ObjectPredicate::default()
    }
}

fn parse_optional_payment_cost_w7(
    payment_map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<OptionalPaymentCost> {
    let kind = str_field(payment_map, "kind")
        .ok_or_else(|| err("offer_optional_payment `payment.kind` must be a string"))?;
    if kind == "mana" {
        return Err(err(
            "offer_optional_payment does not accept `kind: \"mana\"`",
        ));
    }
    if let Some(reqs) = payment_map.get("requirements") {
        if !reqs.is_null() {
            return Err(err(
                "offer_optional_payment non-mana `payment.requirements` must be null",
            ));
        }
    }
    match kind {
        "sacrifice_source" | "source_sacrifice" => {
            // A granting Equipment is a different incarnation from its
            // attacking recipient. Never substitute the creature as the cost.
            if payment_map.get("source_ref").is_some_and(|value|
                !matches!(value.as_str(), Some("$source" | "$source.zone_object")))
                || payment_map.get("amount").is_some_and(|amount| amount.as_u64() != Some(1))
                || payment_map.get("predicate").is_some_and(|predicate| !predicate.is_null())
                || !payment_map.keys().all(|key| matches!(key.as_str(),
                    "kind" | "source_ref" | "amount" | "predicate" | "requirements" | "schema_version"))
            {
                return Err(err("optional sacrifice requires the exact resolving source"));
            }
            Ok(OptionalPaymentCost::SacrificeSource)
        }
        "pay_life" | "life" => {
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("offer_optional_payment life `amount` must be positive u16"))?;
            Ok(OptionalPaymentCost::PayLife { amount })
        }
        "energy" | "pay_energy" => {
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| {
                    err("offer_optional_payment energy `amount` must be positive u16")
                })?;
            Ok(OptionalPaymentCost::PayEnergy { amount })
        }
        "remove_source_counter" => {
            let name = str_field(payment_map, "counter")
                .or_else(|| str_field(payment_map, "counter_name"))
                .ok_or_else(|| err("remove_source_counter requires string `counter`"))?;
            let counter = lower_counter_kind(name, schema_version)?;
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("remove_source_counter `amount` must be positive u16"))?;
            Ok(OptionalPaymentCost::RemoveSourceCounter { counter, amount })
        }
        "discard"
        | "sacrifice"
        | "exile_from_graveyard"
        | "exile"
        | "tap"
        | "blight"
        | "return_to_owner_hand"
        | "return_owner_hand" => {
            let amount = payment_map
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("offer_optional_payment `amount` must be positive u16"))?;
            let raw_pred = payment_map
                .get("predicate")
                .ok_or_else(|| err("offer_optional_payment requires `predicate`"))?;
            let zones = if matches!(kind, "exile" | "exile_from_graveyard") {
                let z = raw_pred
                    .as_object()
                    .and_then(|p| p.get("zones"))
                    .and_then(Value::as_array);
                let is_gy = z
                    .map(|arr| arr.len() == 1 && arr[0].as_str() == Some("graveyard"))
                    .unwrap_or(false);
                if !is_gy {
                    return Err(err(
                        "offer_optional_payment `exile` requires predicate.zones == [\"graveyard\"]",
                    ));
                }
                Some(&[Zone::Graveyard][..])
            } else {
                None
            };
            let predicate = lower_object_predicate_ext(
                raw_pred,
                zones,
                None,
                None,
                schema_version,
                true,
                true,
                true,
            )?;
            let cost = match kind {
                "discard" => OptionalPaymentCost::Discard { predicate, amount },
                "sacrifice" => OptionalPaymentCost::Sacrifice { predicate, amount },
                "exile" | "exile_from_graveyard" => {
                    OptionalPaymentCost::ExileFromGraveyard { predicate, amount }
                }
                "tap" => OptionalPaymentCost::Tap { predicate, amount },
                "blight" => OptionalPaymentCost::Blight { predicate, amount },
                "return_to_owner_hand" | "return_owner_hand" => {
                    OptionalPaymentCost::ReturnToOwnerHand { predicate, amount }
                }
                _ => unreachable!(),
            };
            Ok(cost)
        }
        other => Err(err(format!(
            "offer_optional_payment has unsupported payment kind `{other}`"
        ))),
    }
}

fn lower_source_tap_maintenance(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;

    let invalid = || err("source maintenance requires the exact untargeted upkeep life payment");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let payment = map.get("payment").and_then(Value::as_object).ok_or_else(invalid)?;
    let amount = payment.get("amount").and_then(as_positive_u16).ok_or_else(invalid)?;
    let expected_payment = json!({
        "kind": "life", "schema_version": 2, "amount": amount,
        "predicate": null, "requirements": null
    });
    if !targets.is_empty()
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || !ctx.has_capability("trigger.source.fixed_maintenance")
        || !ctx.has_capability("effect.choice.source_tap_fixed_life_decline")
        || !ctx.has_capability("casting.additional_cost.fixed_life_payment")
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}))
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || map.len() != 6
        || str_field(map, "op") != Some("offer_optional_mana_payment")
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "decline") != Some("tap")
        || map.get("schema_version").and_then(Value::as_u64) != Some(3)
        || map.get("payment") != Some(&expected_payment)
    {
        return Err(invalid());
    }

    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::PayLife { amount },
        mandatory: false,
        then_body: Vec::new(),
        else_body: vec![Operation::SetPublicTapState {
            predicate: source_battlefield_predicate(),
            tapped: true,
            exclude_source: false,
            target_player: None,
        }],
    })
}

/// Lower non-mana `offer_optional_payment` / `offer_optional_mana_payment`
/// extended with `source: "$source.zone_object"` and `decline: "sacrifice" | "tap"`.
///
/// Fails closed when:
/// - `reflexive_program` is malformed, has unknown fields, or carries unsupported target schemas.
/// - `then_body` would be empty without a `reflexive_program` (current
///   `Operation::OfferOptionalPayment::validate()` forbids empty `then_body`,
///   e.g. `Rotting Giant` / `Sangrophage` maintenance).
pub fn lower_offer_optional_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ChooseOptionHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("offer_optional_payment requires schema version 6+"));
    }
    for key in map.keys() {
        if !OPTIONAL_PAYMENT_W7_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "offer_optional_payment has unsupported field `{key}`"
            )));
        }
    }

    let payer = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.current_controller.0") if targets.len() == 1 => {
            RecipientRef::TargetController { slot: 0 }
        }
        Some("$target.0") if targets.len() == 1 => RecipientRef::AnnouncedTarget { slot: 0 },
        other => {
            return Err(err(format!(
                "offer_optional_payment has unsupported player {other:?}"
            )));
        }
    };

    if let Some(source_val) = map.get("source") {
        if !source_val.as_str().is_some_and(is_source_ref) {
            return Err(err(
                "offer_optional_payment `source` must be `$source` or `$source.zone_object`",
            ));
        }
    }

    let payment_obj = map
        .get("payment")
        .or_else(|| map.get("cost"))
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_optional_payment requires a `payment` or `cost` object"))?;
    if map.contains_key("payment") && map.contains_key("cost") {
        return Err(err(
            "offer_optional_payment accepts at most one of `payment` or `cost`",
        ));
    }
    let cost = parse_optional_payment_cost_w7(payment_obj, ctx.schema_version)?;
    cost.validate()
        .map_err(|e| err(format!("invalid optional payment cost: {}", e.detail)))?;

    let reflexive_op = if let Some(reflexive_val) = map.get("reflexive_program") {
        let reflexive_map = reflexive_val
            .as_object()
            .ok_or_else(|| err("offer_optional_payment `reflexive_program` must be an object"))?;
        Some(parse_reflexive_program_v4(
            ctx,
            reflexive_map,
            targets,
            derivatives,
            hooks.lower_targets,
            np_lower_attachments::linked_exile::is_paired_source_departure_return,
            hooks.lower_instruction_with_groups,
        )?)
    } else {
        None
    };

    let mut then_body = match (map.get("effects"), map.get("then_body")) {
        (Some(a), None) | (None, Some(a)) => {
            let then_items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_payment body must be an array"))?;
            if then_items.is_empty() && reflexive_op.is_none() {
                return missing_variant(
                    "offer_optional_payment with empty then_body",
                    "Operation::OfferOptionalPayment allowing empty then_body",
                );
            }
            let mut body =
                Vec::with_capacity(then_items.len() + usize::from(reflexive_op.is_some()));
            for (idx, item) in then_items.iter().enumerate() {
                let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
                body.push((hooks.lower_instruction_with_derivatives)(
                    &child_ctx,
                    item,
                    targets,
                    derivatives,
                )?);
            }
            body
        }
        (None, None) if reflexive_op.is_some() => Vec::with_capacity(1),
        (None, None) if map.contains_key("source") => {
            return lower_source_tap_maintenance(ctx, map, targets);
        }
        _ => {
            return Err(err(
                "offer_optional_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    if let Some(op) = reflexive_op {
        then_body.push(op);
    }

    let explicit_else_count = usize::from(map.contains_key("decline"))
        + usize::from(map.contains_key("else_body"))
        + usize::from(map.contains_key("else_effects"))
        + usize::from(map.contains_key("declined_effects"));
    if explicit_else_count > 1 {
        return Err(err(
            "offer_optional_payment accepts at most one decline/else clause",
        ));
    }

    let else_body = if let Some(decline_val) = map.get("decline") {
        if !map
            .get("source")
            .and_then(Value::as_str)
            .is_some_and(is_source_ref)
        {
            return Err(err(
                "offer_optional_payment `decline` requires `source: \"$source.zone_object\"`",
            ));
        }
        match decline_val.as_str() {
            Some("sacrifice") => vec![Operation::SacrificeSource],
            Some("tap") => vec![Operation::SetPublicTapState {
                predicate: source_battlefield_predicate(),
                tapped: true,
                exclude_source: false,
                target_player: None,
            }],
            other => {
                return Err(err(format!(
                    "offer_optional_payment has unsupported `decline` action {other:?}"
                )));
            }
        }
    } else if let Some(else_val) = map
        .get("else_body")
        .or_else(|| map.get("else_effects"))
        .or_else(|| map.get("declined_effects"))
    {
        let items = else_val
            .as_array()
            .ok_or_else(|| err("offer_optional_payment else body must be an array"))?;
        let mut body = Vec::with_capacity(items.len());
        for (idx, item) in items.iter().enumerate() {
            let child_ctx = ctx.with_instruction_child(InstructionBranch::Else, idx);
            body.push((hooks.lower_instruction_with_derivatives)(
                &child_ctx,
                item,
                targets,
                derivatives,
            )?);
        }
        body
    } else {
        Vec::new()
    };

    let op = Operation::OfferOptionalPayment {
        payer,
        cost,
        mandatory: false,
        then_body,
        else_body,
    };
    op.validate()
        .map_err(|_| err("offer_optional_payment failed Operation::validate"))?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
    fn source_sacrifice_never_substitutes_the_granted_trigger_host() {
        let mut cost = json!({"kind":"source_sacrifice", "amount":1,
            "requirements":null, "predicate":null, "schema_version":7,
            "source_ref":"$source.zone_object"});
        assert_eq!(parse_optional_payment_cost_w7(as_map(&cost), 6).unwrap(),
            OptionalPaymentCost::SacrificeSource);
        cost["source_ref"] = json!("$granting_attachment.zone_object");
        assert!(parse_optional_payment_cost_w7(as_map(&cost), 6).is_err());
        cost["source_ref"] = json!("$source.zone_object");
        cost["amount"] = json!(2);
        assert!(parse_optional_payment_cost_w7(as_map(&cost), 6).is_err());
    }

    #[test]
    #[ignore = "requires np-lowering hook: lower_instruction_with_derivatives"]
    fn lowers_optional_payment_with_source_decline_and_rejects_empty_then_or_reflexive() {
        let (record, program) = make_ctx_data("upkeep", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let accept_sac = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "sacrifice",
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "schema_version": 3
        });
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&accept_sac), &[], &mut derivatives, &crate::noop_hooks())
                .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![Operation::SacrificeSource],
            }
        );

        let accept_tap = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "tap",
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "schema_version": 3
        });
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&accept_tap), &[], &mut derivatives, &crate::noop_hooks())
                .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![Operation::SetPublicTapState {
                    predicate: source_battlefield_predicate(),
                    tapped: true,
                    exclude_source: false,
                    target_player: None,
                }],
            }
        );

        // Empty then_body (Rotting Giant / Sangrophage) fails closed cleanly.
        let empty_then = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "tap",
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "schema_version": 3
        });
        assert!(
            lower_offer_optional_payment_w7(&ctx, as_map(&empty_then), &[], &mut derivatives, &crate::noop_hooks())
                .is_err()
        );

        // Empty reflexive_program fails closed cleanly.
        let reflexive = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "payment": { "kind": "life", "amount": 2 },
            "reflexive_program": { "kind": "reflexive_trigger_program", "effects": [] }
        });
        let msg = lower_offer_optional_payment_w7(&ctx, as_map(&reflexive), &[], &mut derivatives, &crate::noop_hooks())
            .unwrap_err()
            .message;
        assert!(msg.contains("reflexive_program"), "got {msg}");
    }

    #[test]
    fn source_upkeep_life_payment_has_an_empty_paid_branch_and_taps_on_decline() {
        let raw = json!({
            "op":"offer_optional_mana_payment","player":"$controller",
            "source":"$source.zone_object","decline":"tap","schema_version":3,
            "payment":{"kind":"life","amount":2,"predicate":null,"requirements":null,"schema_version":2}
        });
        let (record, mut program) = make_ctx_data("step.begin", "battlefield", vec![
            "trigger.source.fixed_maintenance",
            "effect.choice.source_tap_fixed_life_decline",
            "casting.additional_cost.fixed_life_payment",
        ]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}));
        program.abilities[0].effects = vec![raw.clone()];
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&raw), &[], &mut Vec::new(), &crate::noop_hooks()).unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: Vec::new(),
                else_body: vec![Operation::SetPublicTapState {
                    predicate: source_battlefield_predicate(),
                    tapped: true,
                    exclude_source: false,
                    target_player: None,
                }],
            }
        );
        assert!(lower_offer_optional_payment_w7(&ctx, as_map(&raw), &[TargetRequirement::Player], &mut Vec::new(), &crate::noop_hooks()).is_err());
        let mut malformed = raw;
        malformed["payment"]["predicate"] = json!({});
        assert!(lower_offer_optional_payment_w7(&ctx, as_map(&malformed), &[], &mut Vec::new(), &crate::noop_hooks()).is_err());
    }

    #[test]
    #[ignore = "requires np-lowering hook: lower_instruction_with_groups"]
    fn lowers_offer_optional_payment_reflexive_program_and_fails_closed() {
        let (record, program) = make_ctx_data("creature.enter", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Valid reflexive_program alone emits Operation::ReflexiveTrigger in then_body; else_body stays empty.
        let reflexive_only = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": { "kind": "life", "amount": 2 },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "payment_kind": "life",
                "controller": "$controller",
                "paid_x_binding": false,
                "mechanic_ids": ["reflexive_trigger"],
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        assert_eq!(
            lower_offer_optional_payment_w7(&ctx, as_map(&reflexive_only), &[], &mut derivatives, &crate::noop_hooks())
                .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body: vec![Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller,
                    target_schema_present: false,
                    targets: vec![],
                    target_groups: vec![],
                    body: vec![Operation::Draw { amount: 1 }],
                    paid_x_binding: false,
                    mechanic_ids: vec!["reflexive_trigger".to_string()],
                }],
                else_body: vec![],
            }
        );

        // Valid reflexive_program alongside effects & decline appends ReflexiveTrigger inside then_body only.
        let reflexive_with_effects = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "source": "$source.zone_object",
            "decline": "sacrifice",
            "payment": { "kind": "life", "amount": 1 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "payment_kind": "life",
                "controller": "$controller",
                "paid_x_binding": true,
                "effects": [{ "op": "draw", "player": "$controller", "count": 2, "private": true }]
            }
        });
        assert_eq!(
            lower_offer_optional_payment_w7(
                &ctx,
                as_map(&reflexive_with_effects),
                &[],
                &mut derivatives, &crate::noop_hooks()
            )
            .unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 1 },
                mandatory: false,
                then_body: vec![
                    Operation::Draw { amount: 1 },
                    Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: false,
                        targets: vec![],
                        target_groups: vec![],
                        body: vec![Operation::Draw { amount: 2 }],
                        paid_x_binding: true,
                        mechanic_ids: vec![],
                    },
                ],
                else_body: vec![Operation::SacrificeSource],
            }
        );

        // Pre-v6 context is rejected.
        let ctx_v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_offer_optional_payment_w7(
                &ctx_v5,
                as_map(&reflexive_only),
                &[],
                &mut derivatives, &crate::noop_hooks()
            )
            .is_err()
        );

        // Malformed reflexive_program payloads fail closed.
        for bad in [
            json!({
                "op": "offer_optional_payment",
                "player": "$controller",
                "payment": { "kind": "life", "amount": 2 },
                "reflexive_program": "not_an_object"
            }),
            json!({
                "op": "offer_optional_payment",
                "player": "$controller",
                "payment": { "kind": "life", "amount": 2 },
                "reflexive_program": {
                    "kind": "reflexive_trigger_program",
                    "unknown_field": 1,
                    "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
                }
            }),
            json!({
                "op": "offer_optional_payment",
                "player": "$controller",
                "payment": { "kind": "life", "amount": 2 },
                "reflexive_program": {
                    "kind": "reflexive_trigger_program",
                    "target_schema": { "slot": 0 },
                    "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
                }
            }),
        ] {
            assert!(
                lower_offer_optional_payment_w7(&ctx, as_map(&bad), &[], &mut derivatives, &crate::noop_hooks()).is_err()
            );
        }
    }
}
