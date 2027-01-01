//! Exact resolution-scoped spell prohibitions.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{CastPermissionGrant, Operation};

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum CastLock {
    Opponents,
    OpponentsNoncreature,
    AllNoncreature,
}

fn parse_cast_lock(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<CastLock> {
    let Some(ability) = ctx.current_ability else {
        return Err(err("temporary casting prohibition requires a resolving ability"));
    };
    if ctx.schema_version != 6
        || !ctx.has_capability("casting.prohibition.resolution_until_end_of_turn")
        || !matches!(
            (ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve", "stack") | ("activate", "battlefield")
        )
        || map.len() != 4
        || str_field(map, "op") != Some("prohibit_casting_until_end_of_turn")
        || str_field(map, "actor") != Some("$controller")
        || !map.get("player").is_some_and(Value::is_null)
    {
        return Err(err("unsupported temporary casting prohibition envelope"));
    }
    let spec = map.get("restriction").and_then(Value::as_object)
        .filter(|spec| spec.len() == 3 && spec.get("schema_version").and_then(Value::as_u64) == Some(1))
        .ok_or_else(|| err("temporary casting prohibition requires the exact v1 restriction"))?;
    match (str_field(spec, "player_scope"), str_field(spec, "spell_kind")) {
        (Some("opponents"), Some("any")) => Ok(CastLock::Opponents),
        (Some("opponents"), Some("noncreature")) => Ok(CastLock::OpponentsNoncreature),
        (Some("all"), Some("noncreature")) => Ok(CastLock::AllNoncreature),
        _ => Err(err("unsupported player scope or spell kind for temporary casting prohibition")),
    }
}

pub(crate) fn lower_prohibit_casting_until_end_of_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(grant) = lower_bound_cast_lock(ctx, map, targets)? {
        return Ok(Operation::GrantCastPermission { grant });
    }
    let grant = match parse_cast_lock(ctx, map)? {
        CastLock::Opponents => CastPermissionGrant::ProhibitOpponentSpellsThisTurn,
        CastLock::OpponentsNoncreature => CastPermissionGrant::ProhibitOpponentNoncreatureSpellsThisTurn,
        CastLock::AllNoncreature => CastPermissionGrant::ProhibitAllNoncreatureSpellsThisTurn,
    };
    Ok(Operation::GrantCastPermission { grant })
}

fn lower_bound_cast_lock(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Option<CastPermissionGrant>> {
    use serde_json::json;
    let Some(player) = map.get("player").and_then(Value::as_str) else { return Ok(None) };
    let fail = || err("bound casting prohibition requires its exact authored player and source");
    let Some(ability) = ctx.current_ability else { return Err(fail()) };
    if ctx.schema_version != 6 || ctx.has_instruction_children() || !ability.modes.is_empty()
        || !ctx.has_capability("casting.prohibition.resolution_until_end_of_turn")
    {
        return Err(fail());
    }
    let spec = map.get("restriction").ok_or_else(fail)?;
    let kind = spec.get("spell_kind").and_then(Value::as_str).ok_or_else(fail)?;
    if !matches!(kind, "any" | "creature")
        || json!({"op":"prohibit_casting_until_end_of_turn","actor":"$controller","player":player,
            "restriction":{"player_scope":"target","schema_version":1,"spell_kind":kind}}).as_object() != Some(map)
    {
        return Err(fail());
    }
    match player {
        "$target.0" if crate::lowering::context::is_spell_source(ctx)
            && matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
            && ctx.has_capability("target.revalidate_resolution") =>
            Ok(Some(CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { creature_only: kind == "creature" })),
        "$context.defending_player" if kind == "any" && targets.is_empty()
            && ability.event == "creature.attacks" && ability.active_zone == "battlefield"
            && capability_self_attack(ability) =>
            Ok(Some(CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn)),
        _ => Err(fail()),
    }
}

fn capability_self_attack(ability: &crate::lowering::input::AbilityIR) -> bool {
    ability.has_capability("trigger.event.normalized_self_attack")
        && ability.event_condition.as_ref() == Some(&serde_json::json!({"field":"card","op":"eq","value":"$source.ref"}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    #[test]
    fn attacking_source_binds_only_the_original_defending_player_cast_lock() {
        let record=CardRecord::default();
        let program=CardProgram::default();
        let mut ability=AbilityIR {
            event:"creature.attacks".into(),active_zone:"battlefield".into(),
            capability_dependencies:vec!["casting.prohibition.resolution_until_end_of_turn".into(),
                "trigger.event.normalized_self_attack".into()],
            event_condition:Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
            ..Default::default()
        };
        let mut exact=json!({"op":"prohibit_casting_until_end_of_turn","actor":"$controller",
            "player":"$context.defending_player",
            "restriction":{"player_scope":"target","schema_version":1,"spell_kind":"any"}});
        let lower=|ability:&AbilityIR,wire:&Value| {
            let mut ctx=LoweringContext::new(&record,&program,6);
            ctx.current_ability=Some(ability);
            lower_prohibit_casting_until_end_of_turn(&ctx,wire.as_object().unwrap(),&[],&mut vec![])
        };
        assert!(matches!(lower(&ability,&exact).unwrap(),Operation::GrantCastPermission {
            grant:CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn,
        }));
        exact["player"]=json!("$target.0");
        assert!(lower(&ability,&exact).is_err());
        exact["player"]=json!("$context.defending_player");
        ability.event_condition=None;
        assert!(lower(&ability,&exact).is_err());
    }

    #[test]
    fn cast_lock_checks_scope_kind_source_and_exact_fields() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            capability_dependencies: vec!["casting.prohibition.resolution_until_end_of_turn".into()],
            ..AbilityIR::default()
        };
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        for (scope, kind, lock) in [
            ("opponents", "any", CastLock::Opponents),
            ("opponents", "noncreature", CastLock::OpponentsNoncreature),
            ("all", "noncreature", CastLock::AllNoncreature),
        ] {
            let wire = json!({
                "op": "prohibit_casting_until_end_of_turn",
                "actor": "$controller",
                "player": null,
                "restriction": {"schema_version": 1, "player_scope": scope, "spell_kind": kind}
            });
            let map = wire.as_object().unwrap();
            assert_eq!(parse_cast_lock(&ctx, map).unwrap(), lock);
            assert!(matches!(
                lower_prohibit_casting_until_end_of_turn(&ctx, map, &[], &mut Vec::new()),
                Ok(Operation::GrantCastPermission { .. })
            ));
            let mut older = LoweringContext::new(&record, &program, 5);
            older.current_ability = Some(&ability);
            assert!(parse_cast_lock(&older, map).is_err());
            for (field, value) in [
                ("schema_version", json!(2)),
                ("player_scope", json!("target")),
                ("spell_kind", json!("creature")),
                ("extra", json!(true)),
            ] {
                let mut bad = map.clone();
                bad["restriction"][field] = value;
                assert!(parse_cast_lock(&ctx, &bad).is_err());
            }
            let mut targeted = map.clone();
            targeted.insert("player".into(), json!("$target.0"));
            assert!(parse_cast_lock(&ctx, &targeted).is_err());
        }
    }
}
