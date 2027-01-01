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
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let grant = match parse_cast_lock(ctx, map)? {
        CastLock::Opponents => CastPermissionGrant::ProhibitOpponentSpellsThisTurn,
        CastLock::OpponentsNoncreature => CastPermissionGrant::ProhibitOpponentNoncreatureSpellsThisTurn,
        CastLock::AllNoncreature => CastPermissionGrant::ProhibitAllNoncreatureSpellsThisTurn,
    };
    Ok(Operation::GrantCastPermission { grant })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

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
