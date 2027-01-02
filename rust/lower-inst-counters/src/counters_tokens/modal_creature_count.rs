//! A modal, controller-owned token batch counted from the announced player's creatures.
use super::*;
use serde_json::json;

pub fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let fail = || err("target-player creature token count needs its exact one-player spell mode");
    let ability = require_ability(ctx)?;
    let mode = ctx.current_mode.ok_or_else(fail)?;
    let declaration = ability.target_schema.as_ref().and_then(|schema|
        schema.get("modes")?.get(format!("mode_{}", usize::from(mode) + 1))).ok_or_else(fail)?;
    let quantity = map.get("quantity").and_then(Value::as_object).ok_or_else(fail)?;
    require_exact_keys(map, &["op", "controller", "quantity", "name", "characteristics"])?;
    require_exact_keys(quantity, &["kind", "schema_version", "target_ref", "amount"])?;
    if ctx.schema_version != 6 || targets != [TargetRequirement::Player]
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || ability.event != "resolve" || ability.active_zone != "stack"
        || !has_all_caps(ctx, &["choice.modal.commander_cast_both", "target.revalidate_resolution",
            "quantity_expression.target_player_public_query", "token.creation.target_player_creature_count",
            "token.creation.fixed_definition"])
        || str_field(map, "op") != Some("create_token")
        || str_field(map, "controller") != Some("$controller")
        || str_field(quantity, "kind") != Some("target_player_public_query_amount")
        || quantity["schema_version"].as_u64() != Some(2)
        || str_field(quantity, "target_ref") != Some("$target.0")
        || !matches!(declaration.get("effects").and_then(Value::as_array).map(Vec::as_slice),
            Some([only]) if only.as_object() == Some(map))
    {
        return Err(fail());
    }
    let wire = json!({"kind":"target_player_public_query_amount","schema_version":1,
        "target_index":0,"amount":quantity["amount"]});
    let amount = np_lower_queries::quantities::lower_amount(&wire, ctx.schema_version)?;
    if !matches!(&amount, AmountExpr::TargetPlayerBattlefieldCount { slot: 0, predicate }
        if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![np_card_program::artifacts::CardType::Creature], ..Default::default() })
    {
        return Err(fail());
    }
    let mut fixed = map.clone();
    fixed.insert("quantity".into(), Value::from(1));
    let definition = hooks.lower_fixed_token(ctx, &Value::Object(fixed))?;
    if definition.card_types != [np_card_program::artifacts::CardType::Creature] {
        return Err(fail());
    }
    Ok(Operation::CreateTokenAmount {
        token: register_token(derivatives, definition), amount,
        recipient: None, tapped: false, attacking: false, cleanup: None,
    })
}
