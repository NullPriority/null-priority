//! Targeted damage lowering (`damage`) extracted from `w9_damage_modifiers`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{DeathExileScope, Operation};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::recipient::RecipientRef;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    err, is_spell_source, req_field, require_exact_instruction_fields as require_exact_keys,
    str_field, LoweringContext, LoweringResult,
};
use crate::lowering::instructions::modifiers_keywords::stat_changes::{req_str, require_ability};
use crate::lowering::quantities::lower_amount_with_bindings;

pub(crate) fn as_positive_u32(value: &Value) -> Option<u32> {
    value
        .as_i64()
        .filter(|&v| v > 0)
        .and_then(|v| u32::try_from(v).ok())
}

pub(crate) fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}

pub(crate) fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    let ab = require_ability(ctx)?;
    if !crate::lowering::context::is_spell_source(ctx) {
        return Err(err(
            "announced X operand on non-spell ability requires activated X runtime support",
        ));
    }
    if ab.has_coverage("announced_x")
        || ctx.has_capability("quantity_expression.declared_effect_amount")
    {
        Ok(())
    } else {
        Err(err(
            "announced X operand lacks declared effect amount capability",
        ))
    }
}

fn is_admitted_targeted_damage_source_w9(ctx: &LoweringContext<'_>) -> bool {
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
    if ctx.schema_version >= 6
        && ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
        && matches!(
            ab.event.as_str(),
            "permanent.enter.self"
                | "creature.attacks"
                | "spell.cast"
                | "step.begin"
                | "creature.dies"
                | "creature.dies.self"
                | "permanent.enter"
                | "creature.enter"
                | "land.enter"
                | "artifact.enter"
                | "damage.received"
                | "combat.damage.received"
                | "damage.dealt"
                | "permanent.sacrificed"
                | "permanent.turned_face_up"
                | "permanent.leave.self"
                | "permanent.graveyard.self"
                | "card.drawn"
                | "card.second_draw"
                | "life.gained"
                | "permanent.tap"
        )
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    false
}

fn lower_death_exile_scope(
    scope: crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileScope,
) -> DeathExileScope {
    match scope {
        crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileScope::TargetIncarnation => {
            DeathExileScope::TargetIncarnation
        }
        crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation => {
            DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation
        }
        crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileScope::DealtCreatureIncarnations => {
            DeathExileScope::DealtCreatureIncarnations
        }
        crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileScope::DealtPermanentIncarnations => {
            DeathExileScope::DealtPermanentIncarnations
        }
    }
}

/// Lower `damage` into [`Operation::Damage`], [`Operation::DamageAmount`], [`Operation::DamageTo`],
/// or (on V6+) [`Operation::DamageWithDeathExile`], failing closed on `death_exile_scope` for
/// schema version < 6, `$context.player`, `$target.current_controller.0`, and unadmitted source
/// frames.
pub(crate) fn lower_damage_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("death_exile_scope") {
        if ctx.schema_version < 6 {
            let scope = str_field(map, "death_exile_scope").unwrap_or("unknown");
            return Err(err(format!(
                "damage with `death_exile_scope` (`{scope}`) requires schema version 6+"
            )));
        }
        let spec =
            crate::lowering::instructions::damage_life::creature_power_power_damage_ext::parse_death_exile_damage_v6(ctx.schema_version, map)?;
        let crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileDamageSpec::Damage {
            source: _,
            target: _,
            amount,
            death_exile_scope,
        } = spec
        else {
            return Err(err(
                "damage with `death_exile_scope` expected single-target `damage` spec",
            ));
        };
        if targets.len() != 1 {
            return Err(err(
                "targeted damage with `death_exile_scope` requires `$target.0` and one target slot",
            ));
        }
        if !is_admitted_targeted_damage_source_w9(ctx) {
            return Err(err(
                "targeted damage requires a spell or admitted source ability",
            ));
        }
        let amount_expr = match amount {
            crate::lowering::instructions::damage_life::creature_power_power_damage_ext::DeathExileAmountSpec::Fixed { value } => {
                let value = i32::try_from(value)
                    .map_err(|_| err("death_exile damage fixed amount overflows i32"))?;
                AmountExpr::Fixed(value)
            }
            _ => {
                let amount_val = req_field(map, "amount")?;
                let lowered =
                    lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
                match &lowered {
                    AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                        if !is_spell_source(ctx) {
                            return Err(err(
                                "announced X targeted damage requires a resolving spell",
                            ));
                        }
                        require_announced_x(ctx)?;
                    }
                    AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                        return Err(err(
                            "targeted damage does not admit committed cast mana value operand",
                        ));
                    }
                    AmountExpr::Fixed(v) if *v <= 0 => {
                        return Err(err("targeted damage amount must be positive"));
                    }
                    _ => {}
                }
                lowered
            }
        };
        let op = Operation::DamageWithDeathExile {
            amount: amount_expr,
            target: 0,
            scope: lower_death_exile_scope(death_exile_scope),
        };
        op.validate().map_err(|e| err(e.detail))?;
        return Ok(op);
    }
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if req_str(map, "source")? != "$source" {
        return Err(err("damage requires `source: \"$source\"`"));
    }
    let target_ref = req_str(map, "target")?;
    let amount_val = req_field(map, "amount")?;

    if target_ref == "$controller" {
        if !targets.is_empty() {
            return Err(err("controller damage cannot carry targets"));
        }
        let ability = require_ability(ctx)?;
        if ability.event != "permanent.tap"
            || ability.target_schema.is_some()
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                ],
            )
        {
            return Err(err(
                "controller damage needs the exact committed self-tap subscription",
            ));
        }
        let amount = as_positive_u32(amount_val)
            .ok_or_else(|| err("controller damage amount must be a positive integer"))?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        });
    }

    if target_ref == "$context.player" {
        return Err(err(
            "damage targeting `$context.player` requires an occurrence-player RecipientRef on Operation::DamageTo",
        ));
    }
    if target_ref == "$context.previous_controller" {
        return Err(err(
            "damage targeting `$context.previous_controller` requires a previous-controller RecipientRef on Operation::DamageTo",
        ));
    }
    if target_ref == "$context.defending_player" {
        return Err(err(
            "damage targeting `$context.defending_player` requires `declared_attacker_recipient_damage` / RecipientRef::DeclaredAttack",
        ));
    }
    if target_ref.starts_with("$target_group.") {
        return Err(err(format!(
            "damage targeting `{target_ref}` requires target-group slot resolution on Operation::Damage"
        )));
    }
    if target_ref == "$target.current_controller.0" {
        return Err(err(
            "damage targeting `$target.current_controller.0` requires RecipientRef::TargetController admission in effects/admission.rs and effect_operands.rs",
        ));
    }

    if target_ref != "$target.0" || targets.len() != 1 {
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    }
    if !is_admitted_targeted_damage_source_w9(ctx) {
        return Err(err(
            "targeted damage requires a spell or admitted source ability",
        ));
    }
    if let Some(amount) = as_positive_u32(amount_val) {
        return Ok(Operation::Damage { amount, target: 0 });
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if !is_spell_source(ctx) {
                    return Err(err(
                        "announced X targeted damage requires a resolving spell",
                    ));
                }
                require_announced_x(ctx)?;
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn ability_with(event: &str, zone: &str, caps: &[&str], coverage: &[&str]) -> AbilityIR {
        let mut ab = AbilityIR {
            event: event.into(),
            active_zone: zone.into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        };
        if !coverage.is_empty() {
            ab.coverage = coverage.iter().map(|s| (*s).to_owned()).collect();
        }
        ab
    }

    fn run(
        schema_version: u16,
        ab: &AbilityIR,
        value: Value,
        targets: &[TargetRequirement],
        handler: fn(
            &LoweringContext<'_>,
            &Map<String, Value>,
            &[TargetRequirement],
            &mut Vec<TokenDefinition>,
        ) -> LoweringResult<Operation>,
    ) -> LoweringResult<Operation> {
        let record = CardRecord {
            oracle_id: "oracle-w9".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base_ctx = LoweringContext::new(&record, &program, schema_version);
        let ctx = base_ctx.for_ability(ab)?;
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn rejects_unadmitted_damage_recipient_refs_with_exact_gaps() {
        let ab_trig = ability_with(
            "creature.dies",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let prev_err = run(
            6,
            &ab_trig,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$context.previous_controller",
                "amount": 1
            }),
            &[],
            lower_damage_w9,
        )
        .expect_err("previous_controller must fail closed");
        assert!(prev_err.message.contains("previous_controller"));

        let ab_spell = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let grp_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target_group.clause_0.0",
                "amount": 4
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("target_group must fail closed");
        assert!(grp_err.message.contains("target_group"));
    }

    #[test]
    fn admits_v6_battlefield_damage_events_and_rejects_missing_cap_or_unadmitted_event() {
        let ab_dmg_rx = ability_with(
            "damage.received",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &["current_ability_fragment_required"],
        );
        let op = run(
            6,
            &ab_dmg_rx,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 5
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect("V6 damage.received trigger should admit targeted damage");
        match op {
            Operation::Damage {
                amount: 5,
                target: 0,
            } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent reject: missing damage.source.stack_current_or_lki capability.
        let ab_no_cap = ability_with(
            "damage.received",
            "battlefield",
            &[],
            &["current_ability_fragment_required"],
        );
        let err_no_cap = run(
            6,
            &ab_no_cap,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 5
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("missing capability must fail closed");
        assert!(err_no_cap.message.contains("admitted source ability"));

        // Adjacent reject: schema version < 6.
        let err_v5 = run(
            5,
            &ab_dmg_rx,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 5
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("V5 damage.received must fail closed");
        assert!(err_v5.message.contains("admitted source ability"));
    }

}
