//! Targeted damage lowering (`damage`) extracted from `w9_damage_modifiers`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{DeathExileScope, Operation};
use _np_rules_native::game::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, QueryDomain, QueryQuantity, QueryReduction,
};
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

pub(super) fn lower_context_player_damage_amount(
    ctx: &LoweringContext<'_>,
    amount_val: &Value,
) -> LoweringResult<AmountExpr> {
    let map = amount_val.as_object().ok_or_else(|| {
        err("context player damage amount must be a positive integer or supported dynamic object")
    })?;
    match map.get("kind").and_then(Value::as_str) {
        Some("scalar_effect_amount") => {
            if map.get("origin").and_then(Value::as_str)
                != Some("upkeep_participant_hand_difference")
            {
                return Err(err(
                    "unsupported scalar_effect_amount origin for context player damage",
                ));
            }
            require_exact_keys(
                map,
                &[
                    "binding_id",
                    "characteristic",
                    "coefficient",
                    "hand_difference",
                    "history_fact",
                    "kind",
                    "origin",
                    "schema_version",
                ],
            )?;
            if require_ability(ctx)?.event != "step.begin" {
                return Err(err(
                    "upkeep_participant_hand_difference requires a step.begin trigger",
                ));
            }
            if !map["binding_id"].is_null()
                || !map["characteristic"].is_null()
                || !map["history_fact"].is_null()
            {
                return Err(err(
                    "upkeep_participant_hand_difference requires null binding_id, characteristic, and history_fact",
                ));
            }
            if map["coefficient"].as_i64() != Some(1) {
                return Err(err(
                    "upkeep_participant_hand_difference requires coefficient 1",
                ));
            }
            let sv = map["schema_version"].as_i64().unwrap_or(0);
            if sv != 14 {
                return Err(err(format!(
                    "unsupported upkeep_participant_hand_difference schema_version {sv}"
                )));
            }
            let hd = map["hand_difference"].as_object().ok_or_else(|| {
                err("upkeep_participant_hand_difference requires hand_difference object")
            })?;
            require_exact_keys(hd, &["constant", "direction", "schema_version"])?;
            let hd_sv = hd["schema_version"].as_i64().unwrap_or(0);
            if hd_sv == 2 {
                let ability = require_ability(ctx)?;
                let atom = |field, op, value| serde_json::json!({"field":field,"op":op,"value":value});
                let upkeep = atom("step", "eq", "upkeep");
                let opponent = atom("player", "ne", "$source.controller");
                if hd["constant"].as_i64() != Some(0)
                    || hd["direction"].as_str() != Some("hand_minus_constant")
                    || !has_all_caps(ctx, &[
                        "quantity_expression.upkeep_hand_difference",
                        "trigger.event.scheduled_player_result",
                    ])
                    || ![serde_json::json!({"all":[&upkeep,&opponent]}),
                        serde_json::json!({"all":[&opponent,&upkeep]})].iter()
                        .any(|condition| ability.event_condition.as_ref() == Some(condition))
                {
                    return Err(err("hand count damage requires the exact opponent upkeep receipt"));
                }
                return Ok(AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount));
            }
            if !matches!(hd_sv, 1 | 3) {
                return Err(err(format!(
                    "unsupported hand_difference schema_version {hd_sv}"
                )));
            }
            let constant = hd["constant"]
                .as_i64()
                .and_then(|v| i32::try_from(v).ok())
                .filter(|&v| v > 0)
                .ok_or_else(|| err("hand_difference constant must be a positive i32"))?;
            let arithmetic = match req_str(hd, "direction")? {
                "hand_minus_constant" => AmountArithmetic {
                    multiplier: 1,
                    offset: -constant,
                    divisor: None,
                    rounding: None,
                },
                "constant_minus_hand" => AmountArithmetic {
                    multiplier: -1,
                    offset: constant,
                    divisor: None,
                    rounding: None,
                },
                other => {
                    return Err(err(format!(
                        "unsupported hand_difference direction `{other}`"
                    )));
                }
            };
            Ok(AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::Captured(
                    BoundAmountRef::ContextPlayerHandCount,
                )),
                arithmetic,
            })
        }
        Some("public_query_effect_amount") => {
            let lowered = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
            match lowered {
                AmountExpr::PublicQuery {
                    quantity:
                        QueryQuantity {
                            domain: QueryDomain::Battlefield,
                            predicate,
                            reduction: QueryReduction::Count,
                        },
                    read: _,
                } => Ok(AmountExpr::ContextPlayerQuery { predicate }),
                other => Err(err(format!(
                    "unsupported public_query_effect_amount shape for context player damage: {other:?}"
                ))),
            }
        }
        Some("event_caster_noncreature_count") => {
            require_exact_keys(map, &["kind", "schema_version"])?;
            if map["schema_version"].as_i64() != Some(1) {
                return Err(err(
                    "event_caster_noncreature_count requires schema_version 1",
                ));
            }
            let ability = require_ability(ctx)?;
            if ability.event != "spell.cast" {
                return Err(err(
                    "event_caster_noncreature_count requires a spell.cast trigger",
                ));
            }
            Ok(AmountExpr::Captured(
                BoundAmountRef::ContextPlayerNoncreatureSpellsCastThisTurn,
            ))
        }
        Some("end_step_nonattacking_creatures") => {
            require_exact_keys(map, &["kind", "schema_version"])?;
            if map["schema_version"].as_i64() != Some(1) {
                return Err(err(
                    "end_step_nonattacking_creatures requires schema_version 1",
                ));
            }
            let ability = require_ability(ctx)?;
            if ability.event != "step.begin" {
                return Err(err(
                    "end_step_nonattacking_creatures requires a step.begin trigger",
                ));
            }
            Ok(AmountExpr::Captured(
                BoundAmountRef::ContextPlayerNonattackingCreatures,
            ))
        }
        other => Err(err(format!(
            "unsupported context player damage amount kind: {other:?}"
        ))),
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
                | "counter.put"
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
    let target_val = req_field(map, "target")?;
    if let Some(target_obj) = target_val.as_object() {
        if ctx.schema_version >= 6
            && str_field(target_obj, "kind") == Some("occurrence_controller_information")
            && target_obj.get("schema_version").and_then(Value::as_u64) == Some(1)
            && target_obj.len() == 2
        {
            if !targets.is_empty() {
                return Err(err(
                    "occurrence_controller_information damage cannot carry targets",
                ));
            }
            let ability = require_ability(ctx)?;
            if ability.event == "damage.received"
                && ability.target_schema.is_none()
                && has_all_caps(ctx, &[
                    "damage.amount.positive", "damage.result.player_life",
                    "damage.source.stack_current_or_lki", "quantity_expression.declared_effect_amount",
                    "resolution.event_player.fixed_damage", "resolution.target_controller_information",
                ])
                && crate::lowering::triggers::combat::damage::is_exact_attached_creature_damage_received(ctx, ability)?
            {
                let amount = lower_amount_with_bindings(req_field(map, "amount")?, None, None, ctx.schema_version)?;
                if amount != AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) {
                    return Err(err("attached damage requires the exact committed amount"));
                }
                return Ok(Operation::DamageToAmount {
                    amount, recipient: RecipientRef::OccurrenceController,
                });
            }
            if ability.event != "permanent.tap"
                || ability.active_zone != "battlefield"
                || ability.target_schema.is_some()
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.amount.positive",
                        "damage.result.player_life",
                        "resolution.target_controller_information",
                    ],
                )
            {
                return Err(err(
                    "occurrence_controller_information damage requires a V6 battlefield `permanent.tap` trigger with controller-information capability",
                ));
            }
            let amount_val = req_field(map, "amount")?;
            let amount = as_positive_u32(amount_val).ok_or_else(|| {
                err("occurrence_controller_information damage amount must be a positive integer")
            })?;
            return Ok(Operation::DamageTo {
                amount,
                recipient: RecipientRef::OccurrenceController,
            });
        }
        return Err(err(
            "damage with object `target` requires an admitted occurrence-controller or source-attachment recipient",
        ));
    }
    let target_ref = target_val
        .as_str()
        .ok_or_else(|| err("field `target` must be a string"))?;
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

    if target_ref == "$context.player"
        && ctx.current_ability.is_some_and(|ability| ability.event == "ability.nonmana.activated")
    {
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !targets.is_empty() || ability.active_zone != "battlefield"
            || !has_all_caps(ctx, &[
                "trigger.event.opponent_public_permanent_nonmana_activation_damage",
                "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
            ])
        {
            return Err(err("activation damage requires its battlefield observer"));
        }
        return Ok(Operation::DamageTo {
            amount: as_positive_u32(amount_val).filter(|&n| n <= 2)
                .ok_or_else(|| err("unsupported activation damage amount"))?,
            recipient: RecipientRef::ContextPlayer,
        });
    }
    if target_ref == "$context.player" {
        if ctx.schema_version < 6 || !targets.is_empty() {
            return Err(err(
                "context player damage requires schema version 6+ and no targets",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.event == "land.tapped_for_mana" {
            // TapChanged carries the pre-tap controller, even if the land leaves play.
            if ability.active_zone != "battlefield"
                || !ability.has_coverage("current_ability_fragment_required")
                || ability.target_schema.as_ref().is_some_and(|v| !v.is_null())
                || !has_all_caps(ctx, &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                    "resolution.event_player.fixed_damage",
                    "resolution.event_player.fixed_result",
                ])
            {
                return Err(err("land mana damage requires fixed event-player damage capabilities"));
            }
            let amount = as_positive_u32(amount_val)
                .ok_or_else(|| err("land mana damage requires a positive fixed amount"))?;
            return Ok(Operation::DamageTo { amount, recipient: RecipientRef::ContextPlayer });
        }
        if !matches!(
            ability.event.as_str(),
            "step.begin" | "spell.cast" | "card.drawn"
        ) || ability.active_zone != "battlefield"
        {
            return Err(err(
                "context player damage requires a battlefield step/spell/draw trigger",
            ));
        }
        if let Some(amount) = as_positive_u32(amount_val) {
            return Ok(Operation::DamageTo {
                amount,
                recipient: RecipientRef::ContextPlayer,
            });
        }
        let amount = lower_context_player_damage_amount(ctx, amount_val)?;
        let op = Operation::DamageToAmount {
            amount,
            recipient: RecipientRef::ContextPlayer,
        };
        op.validate().map_err(|e| err(e.detail))?;
        return Ok(op);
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
    // A paid hand discard leaves the activated source in a different zone.
    // The channel catalog verifies the full cost and the stack preserves source LKI.
    if ctx.schema_version >= 6
        && matches!(targets, [TargetRequirement::Creature])
        && !ctx.has_capability("state_query.permanent.public_state_predicate")
        && has_all_caps(ctx, &[
            "activation.source_zone_change.fixed",
            "damage.source.stack_current_or_lki",
            "target.revalidate_resolution",
            "damage.amount.positive",
        ])
        && let Some(ab) = ctx.current_ability
        && ab.event == "activate"
        && ab.active_zone == "hand"
        && ab.cost_schema.as_ref().and_then(|cost| cost.get("discard_source"))
            .and_then(Value::as_bool) == Some(true)
        && let Some(amount) = as_positive_u32(amount_val)
    {
        return Ok(Operation::Damage { amount, target: 0 });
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
        super::validate_targeted_damage_amount(ctx, amount_val, targets, 0, &amount)?;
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
    fn hand_discard_damage_requires_payment_and_lki() {
        let mut ability = ability_with("activate", "hand", &[
            "activation.source_zone_change.fixed", "damage.source.stack_current_or_lki",
            "target.revalidate_resolution", "damage.amount.positive",
        ], &[]);
        ability.cost_schema = Some(json!({"discard_source": true}));
        let lower = |ab: &AbilityIR, version, target| run(
            version, ab, json!({
                "op": "damage", "source": "$source", "target": "$target.0", "amount": 2
            }), &[target], lower_damage_w9,
        );
        let op = lower(&ability, 6, TargetRequirement::Creature).unwrap();
        assert_eq!(op, Operation::Damage { amount: 2, target: 0 });
        assert_eq!(serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(), op);
        assert!(lower(&ability, 5, TargetRequirement::Creature).is_err());
        assert!(lower(&ability, 6, TargetRequirement::Player).is_err());
        ability.cost_schema = Some(json!({"discard_source": false}));
        assert!(lower(&ability, 6, TargetRequirement::Creature).is_err());
        ability.cost_schema = Some(json!({"discard_source": true}));
        ability.capability_dependencies.retain(|cap| cap != "damage.source.stack_current_or_lki");
        assert!(lower(&ability, 6, TargetRequirement::Creature).is_err());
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

    #[test]
    fn mana_land_damage_requires_fixed_amount_and_event_player_capabilities() {
        let caps = [
            "damage.amount.positive",
            "damage.result.player_life",
            "damage.source.stack_current_or_lki",
            "resolution.event_player.fixed_damage",
            "resolution.event_player.fixed_result",
        ];
        let make = |caps: &[&str]| ability_with(
            "land.tapped_for_mana", "battlefield", caps, &["current_ability_fragment_required"]
        );
        let ability = make(&caps);
        let mut damage = json!({"op":"damage","target":"$context.player","amount":1,"source":"$source"});
        assert!(matches!(run(6, &ability, damage.clone(), &[], lower_damage_w9),
            Ok(Operation::DamageTo { amount: 1, recipient: RecipientRef::ContextPlayer })));
        assert!(run(6, &make(&caps[..4]), damage.clone(), &[], lower_damage_w9).is_err());
        damage["amount"] = json!(true);
        assert!(run(6, &ability, damage, &[], lower_damage_w9).is_err());
    }

    #[test]
    fn lowers_v6_context_player_dynamic_damage_and_rejects_unsupported_shapes() {
        let ab_step = ability_with(
            "step.begin",
            "battlefield",
            &["damage.amount.positive", "damage.result.player_life"],
            &[],
        );
        let upkeep_damage = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "hand_difference": {
                    "constant": 4,
                    "direction": "hand_minus_constant",
                    "schema_version": 1
                },
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "upkeep_participant_hand_difference",
                "schema_version": 14
            }
        });
        let op = run(6, &ab_step, upkeep_damage.clone(), &[], lower_damage_w9)
            .expect("upkeep hand difference should lower");
        match op {
            Operation::DamageToAmount {
                recipient: RecipientRef::ContextPlayer,
                amount:
                    AmountExpr::Adjusted {
                        arithmetic,
                        ..
                    },
            } => {
                assert_eq!(arithmetic.multiplier, 1);
                assert_eq!(arithmetic.offset, -4);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let ab_cast = ability_with(
            "spell.cast",
            "battlefield",
            &["damage.amount.positive", "damage.result.player_life"],
            &[],
        );
        assert!(run(6, &ab_cast, upkeep_damage, &[], lower_damage_w9).is_err());
        let op_cast = run(
            6,
            &ab_cast,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$context.player",
                "amount": {
                    "kind": "event_caster_noncreature_count",
                    "schema_version": 1
                }
            }),
            &[],
            lower_damage_w9,
        )
        .expect("event_caster_noncreature_count should lower");
        assert!(matches!(
            op_cast,
            Operation::DamageToAmount {
                amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerNoncreatureSpellsCastThisTurn),
                recipient: RecipientRef::ContextPlayer,
            }
        ));

        // Fail closed on V5 and on wrong event.
        assert!(run(
            5,
            &ab_cast,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$context.player",
                "amount": {
                    "kind": "event_caster_noncreature_count",
                    "schema_version": 1
                }
            }),
            &[],
            lower_damage_w9,
        )
        .is_err());
        assert!(run(
            6,
            &ab_step,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$context.player",
                "amount": {
                    "kind": "event_caster_noncreature_count",
                    "schema_version": 1
                }
            }),
            &[],
            lower_damage_w9,
        )
        .is_err());
    }

    #[test]
    fn lowers_v6_permanent_tap_occurrence_controller_damage_and_rejects_invalid_shapes() {
        let ab_tap = ability_with(
            "permanent.tap",
            "battlefield",
            &[
                "damage.amount.positive",
                "damage.result.player_life",
                "resolution.target_controller_information",
            ],
            &["current_ability_fragment_required"],
        );
        let ok_payload = json!({
            "op": "damage",
            "source": "$source",
            "target": {"kind": "occurrence_controller_information", "schema_version": 1},
            "amount": 3
        });
        let op = run(6, &ab_tap, ok_payload.clone(), &[], lower_damage_w9)
            .expect("V6 permanent.tap occurrence_controller_information should lower");
        match op {
            Operation::DamageTo {
                amount: 3,
                recipient: RecipientRef::OccurrenceController,
            } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent reject: schema version < 6.
        assert!(run(5, &ab_tap, ok_payload.clone(), &[], lower_damage_w9).is_err());

        // Adjacent reject: event without runtime TriggerContext player binding.
        let ab_entry = ability_with(
            "land.enter",
            "battlefield",
            &[
                "damage.amount.positive",
                "damage.result.player_life",
                "resolution.target_controller_information",
            ],
            &["current_ability_fragment_required"],
        );
        assert!(run(6, &ab_entry, ok_payload.clone(), &[], lower_damage_w9).is_err());

        // Adjacent reject: missing resolution.target_controller_information capability.
        let ab_no_cap = ability_with(
            "permanent.tap",
            "battlefield",
            &["damage.amount.positive", "damage.result.player_life"],
            &["current_ability_fragment_required"],
        );
        assert!(run(6, &ab_no_cap, ok_payload.clone(), &[], lower_damage_w9).is_err());

        // Adjacent reject: unexpected key on target descriptor.
        let bad_target = json!({
            "op": "damage",
            "source": "$source",
            "target": {"kind": "occurrence_controller_information", "schema_version": 1, "extra": true},
            "amount": 3
        });
        assert!(run(6, &ab_tap, bad_target, &[], lower_damage_w9).is_err());

        // Adjacent reject: non-empty target list.
        assert!(run(6, &ab_tap, ok_payload, &[TargetRequirement::Creature], lower_damage_w9).is_err());

        // Adjacent reject: source_attachment object target remains unsupported.
        let att_target = json!({
            "op": "damage",
            "source": "$source",
            "target": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 2},
            "amount": 2
        });
        assert!(run(6, &ab_tap, att_target, &[], lower_damage_w9).is_err());
    }

}

/// Preserve the distinction between excess on the announced creature and excess
/// on any permanent actually dealt damage, including after redirection.
pub(crate) fn lower_excess_treasure(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let ability = require_ability(ctx)?;
    let invalid = || err("excess treasure needs its exact resolving spell, target, and amount");
    let creature = map.contains_key("excess_damage_treasure");
    let rider = if creature { "excess_damage_treasure" } else { "committed_permanent_excess_tapped_treasures_version" };
    require_exact_keys(map, &["op","source","target","amount",rider])?;
    if ctx.schema_version < 6 || ability.event != "resolve" || ability.active_zone != "stack"
        || str_field(map,"op") != Some("damage") || str_field(map,"source") != Some("$source")
        || str_field(map,"target") != Some("$target.0")
        || !matches!(ability.effects.as_slice(), [raw] if raw.as_object() == Some(map))
        || !has_all_caps(ctx,&["damage.amount.positive","damage.result.multitype_permanent",
            "damage.source.stack_current_or_lki","mana.activated.fixed_output","token.creation.fixed_definition"])
    {
        return Err(invalid());
    }
    let expected_token=json!({"op":"create_token","controller":"$controller","name":"Treasure Token","quantity":1,
        "tapped":true,"characteristics":{"type_line":"Token Artifact — Treasure","literal_token_name_version":1,
            "activated_ability_profile":"tap_sac_any_color_mana_v1",
            "display_text":"{T}, Sacrifice this token: Add one mana of any color."}});
    let amount=if creature {
        if !crate::lowering::targets::is_creature_target_list(targets)
            || !has_all_caps(ctx,&["damage.target.excess_tapped_treasures","target.revalidate_resolution",
                "quantity_expression.declared_effect_amount"])
            || map["amount"] != json!({"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1})
            || map[rider] != json!({"schema_version":1,"token":expected_token})
        {
            return Err(invalid());
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX)
    } else {
        if targets != [TargetRequirement::AnyTarget] || map[rider] != json!(1) || map["amount"] != json!(5)
            || !has_all_caps(ctx,&["damage.result.committed_permanent_excess_tapped_treasures",
                "damage.result.player_life","target.public.player_or_damageable_permanent"])
        {
            return Err(invalid());
        }
        AmountExpr::Fixed(5)
    };
    let mut token_payload=expected_token;
    token_payload.as_object_mut().ok_or_else(invalid)?.remove("tapped");
    let token=crate::lowering::tokens::lower_fixed_token(ctx,&token_payload)?;
    let token=crate::lowering::tokens::register_token(derivatives,token);
    Ok(Operation::TargetedDamageWithExcessTreasure { amount,target:0,token,announced_creature_only:creature })
}
