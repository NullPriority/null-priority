//! Targeted damage source admission, lowering, and fail-closed opcode diagnostics.

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_card_program::artifacts::recipient::RecipientRef;

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, err, is_spell_source, req_field,
    require_exact_instruction_fields as require_exact_keys, str_field,
};
use np_lower_costs::costs::sacrifice::lower_paid_damage_w7;
use np_lowering_input::input::AbilityIR;
use np_lower_queries::quantities::lower_amount_with_bindings;

fn require_ability<'a>(ctx: &LoweringContext<'a>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}


fn as_positive_u32(value: &Value) -> Option<u32> {
    value
        .as_i64()
        .filter(|&v| v > 0)
        .and_then(|v| u32::try_from(v).ok())
}

fn has_declared_x(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    ctx.record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}"))
        || ability.has_coverage("announced_x")
}


/// Returns true if the active ability matches `effects/admission.rs::has_targeted_damage_frame`.
///
/// Closes `Summon: Esper Ramuh` (`saga.chapter`, dist=52 solo=41) and any other non-delayed
/// schema-v6 battlefield triggered ability carrying `current_ability_fragment_required` and
/// `damage.source.stack_current_or_lki`.
pub fn is_admitted_targeted_damage_source_w7(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version == 1 {
        return true;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if is_spell_source(ctx) {
        return true;
    }
    if ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 3 && ab.event == "activate" && ab.active_zone == "battlefield" {
        if let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) {
            if ctx.schema_version >= 5
                && ctx.has_capability("activation.selected_zone_change.fixed")
                && costs
                    .get("choices")
                    .and_then(Value::as_array)
                    .is_some_and(|c| c.len() == 1)
            {
                return true;
            }
            let mana_zero = costs
                .get("mana")
                .and_then(Value::as_object)
                .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
            let tap_or_sac = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
                || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true);
            return mana_zero && tap_or_sac;
        }
        return false;
    }
    // Mirrors `effects/admission.rs::has_targeted_damage_frame` lines 2140-2148:
    // schema-v6 admits every non-delayed-boundary triggered ability with a checked source frame.
    if ctx.schema_version >= 6
        && ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
        && ab.event != "resolve"
        && ab.event != "activate"
        && !ab.event.starts_with("delayed.")
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 2
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
    {
        return true;
    }
    false
}


fn hand_activation_reserves_source_free(ab: &AbilityIR) -> bool {
    let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) else {
        return false;
    };
    let mana_zero = costs
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
    let reserves = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
        || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true)
        || costs.get("exile_source").and_then(Value::as_bool) == Some(true);
    mana_zero && reserves
}

/// Schema-v6-gated targeted-damage source admission mirroring
/// `w8_inst_damage_ext::AdmittedDamageSourceEventKind` and
/// `effects/admission.rs::has_targeted_damage_frame`.
///
/// - The 11 battlefield triggered `(event, active_zone)` pairs and `("card.cycled.self", "hand")`
///   match the V6 non-delayed `AbilityKind::Triggered` arm in
///   `effects/admission.rs::has_targeted_damage_frame`, which does not require
///   `current_ability_fragment_required`, `damage.source.stack_current_or_lki`, or
///   `active_zone == "battlefield"`.
/// - `("activate", "hand")` is admitted only when the activation cost is zero-mana and
///   reserves the source (`tap_source || sacrifice_source || exile_source`), matching the
///   V3+ `AbilityKind::Activated` arm of `effects/admission.rs::has_targeted_damage_frame`.
fn is_admitted_w8_targeted_damage_source_v6(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    match (ab.event.as_str(), ab.active_zone.as_str()) {
        ("damage.received", "battlefield")
        | ("combat.damage.received", "battlefield")
        | ("spell.cast", "battlefield")
        | ("creature.dies", "battlefield")
        | ("creature.attacks", "battlefield")
        | ("damage.dealt", "battlefield")
        | ("damage.dealt.self", "battlefield")
        | ("permanent.leave.self", "battlefield")
        | ("counter.put", "battlefield")
        | ("creature.enter", "battlefield")
        | ("object.became_target", "battlefield")
        | ("card.cycled.self", "hand") => true,
        ("activate", "hand") => hand_activation_reserves_source_free(ab),
        _ => false,
    }
}

fn is_w8_extended_damage_target_ref_v6(target_ref: &str) -> bool {
    matches!(
        target_ref,
        "$context.player"
            | "$context.previous_controller"
            | "$target_group.clause_0.0"
            | "$context.target"
            | "$target.current_controller.0"
            | "$context.defending_player"
            | "$context.controller"
            | "$event.entry_object"
            | "$event.permanent_object"
    )
}


/// Lowers `damage` into [`Operation::Damage`] or [`Operation::DamageAmount`] using the widened
/// `is_admitted_targeted_damage_source_w7` check (`Summon: Esper Ramuh`, dist=52 solo=41),
/// the schema-v6 `w8_inst_damage_ext` source pairs admitted by
/// `effects/admission.rs::has_targeted_damage_frame`, and `lower_paid_damage_w7`
/// (`Fling`, dist=4 solo=4).
pub fn lower_targeted_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::DamageLifeHooks,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if req_str(map, "op")? != "damage" {
        return Err(err("expected `damage` opcode"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("damage instruction requires `$source` binding"));
    }
    if ctx.schema_version >= 6 {
        if let Some(target_obj) = map.get("target").and_then(Value::as_object) {
            if target_obj.len() == 3
                && str_field(target_obj, "kind") == Some("target_controller_information")
                && target_obj.get("schema_version").and_then(Value::as_u64) == Some(1)
            {
                if let Some(index) = target_obj.get("index").and_then(Value::as_u64) {
                    if index != 0 || targets.is_empty() {
                        return Err(err(
                            "targeted damage with target_controller_information v1 requires index 0 and at least one target slot",
                        ));
                    }
                    if !is_admitted_targeted_damage_source_w7(ctx)
                        && !is_admitted_w8_targeted_damage_source_v6(ctx)
                    {
                        return Err(err(
                            "targeted damage requires a spell or admitted source ability",
                        ));
                    }
                    let amount_val = req_field(map, "amount")?;
                    if let Some(amount) = as_positive_u32(amount_val) {
                        return Ok(Operation::DamageTo {
                            amount,
                            recipient: RecipientRef::TargetController { slot: 0 },
                        });
                    }
                    return Err(err(
                        "target_controller_information v1 damage requires a positive fixed amount (no DamageToAmount operation exists)",
                    ));
                }
            }
        }
    }
    let target_ref = req_str(map, "target")?;
    if target_ref == "$controller" {
        if ctx.schema_version >= 6 && targets.is_empty() {
            if let Some(ab) = ctx.current_ability {
                let caps: Vec<&str> = ab
                    .capability_dependencies
                    .iter()
                    .map(String::as_str)
                    .collect();
                if let Ok(spec) = {
                    use crate::targeted_damage_damage_ext::{
                        parse_positive_u32_or_object, require_exact_key_set, require_schema_v6,
                        require_source_self,
                    };
                    np_lower_triggers::combat::damage_damage_ext::parse_controller_damage_subscription_v6(
                        ctx.schema_version,
                        ab.event.as_str(),
                        ab.active_zone.as_str(),
                        map,
                        &caps,
                        require_schema_v6,
                        require_exact_key_set,
                        require_source_self,
                        parse_positive_u32_or_object,
                    )
                } {
                    return match spec.amount {
                        crate::targeted_damage_damage_ext::DamageAmountExtSpec::Fixed(amount) => {
                            Ok(Operation::DamageTo {
                                amount,
                                recipient: RecipientRef::Controller,
                            })
                        }
                        crate::targeted_damage_damage_ext::DamageAmountExtSpec::Structured {
                            kind,
                            ..
                        } => Err(err(format!(
                            "controller damage non-self-tap subscription requires a positive fixed amount (dynamic `{kind}` is not yet admitted)"
                        ))),
                    };
                }
            }
        }
        return Err(err(
            "controller damage requires schema version 4+, no targets, and exact committed self-tap subscription (effects/admission.rs::tapped_controller_source)",
        ));
    }
    if ctx.schema_version >= 6 && target_ref == "$context.player" {
        let Some(ab) = ctx.current_ability else {
            return Err(err(
                "targeted damage to `$context.player` requires a triggered source ability",
            ));
        };
        if ab.event == "resolve" || ab.event == "activate" || ab.event.starts_with("delayed.") {
            return Err(err(
                "targeted damage to `$context.player` requires a non-delayed triggered ability (effects/admission.rs::validate_damage)",
            ));
        }
        let amount_val = req_field(map, "amount")?;
        if let Some(amount) = as_positive_u32(amount_val) {
            return Ok(Operation::DamageTo {
                amount,
                recipient: RecipientRef::ContextPlayer,
            });
        }
        return Err(err(
            "`$context.player` damage requires a positive fixed amount (no DamageToAmount operation exists)",
        ));
    }
    if target_ref != "$target.0" || targets.len() != 1 {
        if ctx.schema_version >= 6 && is_w8_extended_damage_target_ref_v6(target_ref) {
            return Err(err(format!(
                "targeted damage requires `$target.0` and one target slot (extended target `{target_ref}` is not yet admitted by effects/admission.rs::validate_damage)"
            )));
        }
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    }
    if !is_admitted_targeted_damage_source_w7(ctx) && !is_admitted_w8_targeted_damage_source_v6(ctx)
    {
        return Err(err(
            "targeted damage requires a spell or admitted source ability",
        ));
    }
    let amount_val = req_field(map, "amount")?;
    if let Some(amount) = as_positive_u32(amount_val) {
        return Ok(Operation::Damage { amount, target: 0 });
    }
    if amount_val.as_object().and_then(|o| str_field(o, "origin"))
        == Some("paid_sacrifice_creature_stat")
    {
        return lower_paid_damage_w7(ctx, map, targets, derivatives);
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        super::validate_targeted_damage_amount(ctx, amount_val, targets, 0, &amount, hooks)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if !is_spell_source(ctx) {
                    return Err(err(
                        "announced X targeted damage requires a resolving spell",
                    ));
                }
                let ab = require_ability(ctx)?;
                if !has_declared_x(ctx, ab) {
                    return Err(err("announced X targeted damage lacks declared X"));
                }
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
            }
            AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot }) => {
                let target = targets.get(usize::from(*slot)).ok_or_else(|| {
                    err("target_player_hand_count slot exceeds declared target count")
                })?;
                if !matches!(
                    target,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                ) {
                    return Err(err(
                        "target_player_hand_count requires a player target slot",
                    ));
                }
            }
            AmountExpr::Fixed(v) if *v <= 0 => {
                return Err(err("targeted damage amount must be positive"));
            }
            _ => {}
        }
        return Ok(Operation::DamageAmount { amount, target: 0 });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}


/// Fail-closed diagnostic helper for unrepresentable Wave 7M opcodes.
pub fn reject_unsupported_damage_opcode_w7(op: &str) -> LoweringError {
    match op {
        "choose_damage_source" => err(
            "unsupported effect instruction opcode `choose_damage_source` (missing Operation::ChooseDamageSource / next_instance shield)",
        ),
        "create_damage_redirection" => err(
            "unsupported effect instruction opcode `create_damage_redirection` (missing Operation::CreateDamageRedirection)",
        ),
        "offer_departure_x_player_damage" => err(
            "unsupported effect instruction opcode `offer_departure_x_player_damage` (missing reflexive departure X payment damage op)",
        ),
        "combat_damage_zone_result" => err(
            "unsupported effect instruction opcode `combat_damage_zone_result` (missing GY artifact cast-grant op)",
        ),
        "grant_target_combat_damage_multiplier" => err(
            "unsupported effect instruction opcode `grant_target_combat_damage_multiplier` (missing dynamic damage multiplier grant op)",
        ),
        other => err(format!(
            "unsupported damage/combat instruction opcode `{other}`"
        )),
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use np_card_program::artifacts::action_targets::TargetRequirement;
    use serde_json::json;

    fn make_ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        ability: &'a AbilityIR,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        let mut ctx = LoweringContext::new(record, program, schema_version);
        ctx.current_ability = Some(ability);
        ctx
    }

    fn base_record(name: &str, mana_cost: Option<&str>) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            name: name.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            ..CardRecord::default()
        };
        let program = CardProgram::default();
        (record, program)
    }

    fn caps(values: &[&str]) -> Vec<String> {
        values.iter().map(|s| (*s).to_string()).collect()
    }

    #[test]
    fn targeted_damage_admits_v6_saga_chapter_and_rejects_delayed_or_missing_cap() {
        let (record, program) = base_record("Summon: Esper Ramuh", Some("{3}{R}"));
        let saga_ab = AbilityIR {
            event: "saga.chapter".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["current_ability_fragment_required".to_string()],
            capability_dependencies: caps(&["damage.source.stack_current_or_lki"]),
            ..AbilityIR::default()
        };
        let ctx = make_ctx(&record, &program, &saga_ab, 6);
        let eff =
            json!({ "op": "damage", "source": "$source", "target": "$target.0", "amount": 2 });
        let op = lower_targeted_damage_w7(
            &ctx,
            eff.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
         &crate::noop_hooks())
        .expect("v6 saga.chapter should admit targeted damage");
        assert_eq!(
            op,
            Operation::Damage {
                amount: 2,
                target: 0
            }
        );

        // Adjacent reject: delayed boundary trigger.
        let delayed_ab = AbilityIR {
            event: "delayed.end_step".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["current_ability_fragment_required".to_string()],
            ..AbilityIR::default()
        };
        let delayed_ctx = make_ctx(&record, &program, &delayed_ab, 6);
        assert!(
            lower_targeted_damage_w7(
                &delayed_ctx,
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .is_err()
        );

        // Adjacent reject: missing capability.
        let (r2, p2) = base_record("Summon: Esper Ramuh", Some("{3}{R}"));
        let saga_ab_no_cap = AbilityIR {
            capability_dependencies: Vec::new(),
            ..saga_ab.clone()
        };
        let no_cap_ctx = make_ctx(&r2, &p2, &saga_ab_no_cap, 6);
        assert!(!is_admitted_targeted_damage_source_w7(&no_cap_ctx));
    }


    #[test]
    fn w8l_targeted_damage_source_pairs_are_v6_gated_and_fail_closed() {
        let (record, program) = base_record("W8 Source Test", Some("{2}{R}"));
        let eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 2
        });

        // V6 battlefield trigger from w8_inst_damage_ext without extra coverage/cap
        // matches effects/admission.rs::has_targeted_damage_frame.
        let recv_ab = AbilityIR {
            event: "damage.received".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap(),
            Operation::Damage {
                amount: 2,
                target: 0,
            }
        );

        // Schema-v5 rejects the same trigger.
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 5),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .is_err()
        );

        // Hand activation admitted only when zero-mana and source-reserving.
        let hand_free = AbilityIR {
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            cost_schema: Some(json!({
                "mana": { "R": 0 },
                "exile_source": true
            })),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &hand_free, 6),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap(),
            Operation::Damage {
                amount: 2,
                target: 0,
            }
        );

        let hand_paid = AbilityIR {
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            cost_schema: Some(json!({
                "mana": { "R": 1 },
                "exile_source": true
            })),
            ..AbilityIR::default()
        };
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &hand_paid, 6),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .is_err()
        );

        // Extended target slots not yet admitted by validate_damage stay fail-closed.
        let prev_ctrl = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.previous_controller",
            "amount": 1
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                prev_ctrl.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap_err()
            .message
            .contains("validate_damage")
        );

        // `$context.player` IS admitted by effects/admission.rs::validate_damage for V6 triggered abilities.
        let ctx_player = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": 1
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                ctx_player.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap(),
            Operation::DamageTo {
                amount: 1,
                recipient: RecipientRef::ContextPlayer,
            }
        );
        // Schema-v5 stays fail-closed.
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 5),
                ctx_player.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .is_err()
        );
        // Non-triggered (resolve / activate / delayed) stays fail-closed.
        for bad_event in ["resolve", "activate", "delayed.end_step"] {
            let bad_ab = AbilityIR {
                event: bad_event.to_string(),
                active_zone: "battlefield".to_string(),
                ..AbilityIR::default()
            };
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &bad_ab, 6),
                    ctx_player.as_object().unwrap(),
                    &[],
                    &mut Vec::new(),
                 &crate::noop_hooks())
                .is_err()
            );
        }
        // Dynamic amount stays fail-closed.
        let ctx_player_dyn = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": { "kind": "x", "increment": 0, "double_from": null }
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                ctx_player_dyn.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap_err()
            .message
            .contains("DamageToAmount")
        );

        let tci = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 1
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                tci.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap(),
            Operation::DamageTo {
                amount: 1,
                recipient: RecipientRef::TargetController { slot: 0 },
            }
        );

        let tci_bad_index = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 1,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 1
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                tci_bad_index.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap_err()
            .message
            .contains("target_controller_information")
        );

        let tci_dynamic = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": {
                "kind": "x",
                "increment": 0,
                "double_from": null
            }
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                tci_dynamic.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap_err()
            .message
            .contains("DamageToAmount")
        );

        let ctrl_ab = AbilityIR {
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: caps(&[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
            ]),
            ..AbilityIR::default()
        };
        let ctrl_eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$controller",
            "amount": 2
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_ab, 6),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap(),
            Operation::DamageTo {
                amount: 2,
                recipient: RecipientRef::Controller,
            }
        );
        // Schema-v5 stays fail-closed.
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_ab, 5),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap_err()
            .message
            .contains("tapped_controller_source")
        );
        // Dynamic amounts stay fail-closed.
        for dynamic_kind in ["scalar_effect_amount", "public_query_effect_amount"] {
            let ctrl_dynamic = json!({
                "op": "damage",
                "source": "$source",
                "target": "$controller",
                "amount": { "kind": dynamic_kind }
            });
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ctrl_ab, 6),
                    ctrl_dynamic.as_object().unwrap(),
                    &[],
                    &mut Vec::new(),
                 &crate::noop_hooks())
                .unwrap_err()
                .message
                .contains("not yet admitted")
            );
        }
        // `permanent.graveyard` on battlefield is also admitted by parse_controller_damage_subscription_v6.
        let ctrl_gy_ab = AbilityIR {
            event: "permanent.graveyard".to_string(),
            ..ctrl_ab.clone()
        };
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_gy_ab, 6),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap(),
            Operation::DamageTo {
                amount: 2,
                recipient: RecipientRef::Controller,
            }
        );
        // Missing capability stays fail-closed.
        let ctrl_no_cap = AbilityIR {
            capability_dependencies: Vec::new(),
            ..ctrl_ab
        };
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_no_cap, 6),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
             &crate::noop_hooks())
            .unwrap_err()
            .message
            .contains("tapped_controller_source")
        );
    }

    #[test]
    fn targeted_damage_admits_v6_cycle_target_and_self_damage_triggers() {
        let (record, program) = base_record("Trigger Damage Test", Some("{2}{R}"));
        let eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 3
        });

        for (event, zone) in [
            ("card.cycled.self", "hand"),
            ("object.became_target", "battlefield"),
            ("damage.dealt.self", "battlefield"),
        ] {
            let ab = AbilityIR {
                event: event.to_string(),
                active_zone: zone.to_string(),
                ..AbilityIR::default()
            };
            assert_eq!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ab, 6),
                    eff.as_object().unwrap(),
                    &[TargetRequirement::Creature],
                    &mut Vec::new(),
                 &crate::noop_hooks())
                .unwrap(),
                Operation::Damage {
                    amount: 3,
                    target: 0,
                }
            );
            // Schema-v5 stays fail-closed.
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ab, 5),
                    eff.as_object().unwrap(),
                    &[TargetRequirement::Creature],
                    &mut Vec::new(),
                 &crate::noop_hooks())
                .is_err()
            );
        }

        // Adjacent mismatched zones stay fail-closed.
        for (event, zone) in [
            ("card.cycled.self", "battlefield"),
            ("object.became_target", "hand"),
            ("damage.dealt.self", "hand"),
        ] {
            let ab = AbilityIR {
                event: event.to_string(),
                active_zone: zone.to_string(),
                ..AbilityIR::default()
            };
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ab, 6),
                    eff.as_object().unwrap(),
                    &[TargetRequirement::Creature],
                    &mut Vec::new(),
                 &crate::noop_hooks())
                .is_err()
            );
        }
    }

    #[test]
    fn targeted_damage_admits_creature_dies_and_fails_closed_on_target_player_hand_count() {
        let (record, program) = base_record("Vicious Shadows", Some("{6}{R}"));
        let dies_ab = AbilityIR {
            event: "creature.dies".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["current_ability_fragment_required".to_string()],
            capability_dependencies: caps(&[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
            ]),
            ..AbilityIR::default()
        };

        // Positive: schema-v6 ("creature.dies", "battlefield") admits fixed targeted damage.
        let fixed_eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 2
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &dies_ab, 6),
                fixed_eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .expect("v6 creature.dies on battlefield should admit fixed targeted damage"),
            Operation::Damage {
                amount: 2,
                target: 0,
            }
        );

        // Negative: schema-v5 rejects ("creature.dies", "battlefield").
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &dies_ab, 5),
                fixed_eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .is_err()
        );

        // Negative: mismatched active zone ("creature.dies", "graveyard") stays fail-closed.
        let gy_dies_ab = AbilityIR {
            active_zone: "graveyard".to_string(),
            ..dies_ab.clone()
        };
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &gy_dies_ab, 6),
                fixed_eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
             &crate::noop_hooks())
            .is_err()
        );

        // Positive: target_player_hand_count v4 lowers to BoundAmountRef::TargetPlayerHandCount for a player target.
        let hand_count_eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "target_player_hand_count",
                "schema_version": 4
            }
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &dies_ab, 6),
                hand_count_eff.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut Vec::new(),
             &crate::noop_hooks())
            .expect("target_player_hand_count should lower for player target"),
            Operation::DamageAmount {
                amount: AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot: 0 }),
                target: 0,
            }
        );

        // Negative: target_player_hand_count rejects non-player and missing target slots.
        let err = lower_targeted_damage_w7(
            &make_ctx(&record, &program, &dies_ab, 6),
            hand_count_eff.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
         &crate::noop_hooks())
        .expect_err("target_player_hand_count must reject non-player target");
        assert!(
            err.message
                .contains("target_player_hand_count requires a player target slot"),
            "unexpected error: {}",
            err.message
        );
        let err = lower_targeted_damage_w7(
            &make_ctx(&record, &program, &dies_ab, 6),
            hand_count_eff.as_object().unwrap(),
            &[],
            &mut Vec::new(),
         &crate::noop_hooks())
        .expect_err("target_player_hand_count must reject missing target slot");
        assert!(
            err.message
                .contains("targeted damage requires `$target.0` and one target slot"),
            "unexpected error: {}",
            err.message
        );
    }
}
