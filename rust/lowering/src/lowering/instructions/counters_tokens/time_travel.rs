//! Time travel and exact suspended-card effects (CR 701.55).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

pub(crate) fn lower_single_counter_adjustment(
    ctx:&LoweringContext<'_>, map:&Map<String,Value>, targets:&[TargetRequirement], _:&mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
    let ability = ctx.current_ability.ok_or_else(||err("counter adjustment requires its source"))?;
    let (time_only_optional,event,zone,kind,scope) = match targets {
        [TargetRequirement::PermanentOrSuspended { battlefield:Branch::AnyPermanent }] =>
            (false,"resolve","stack",Value::Null,"any"),
        [TargetRequirement::PermanentOrSuspended { battlefield:Branch::ControlledPermanentOrOwnedSuspended }] =>
            (true,"activate","battlefield",Value::String("time".into()),"controlled_or_owned"),
        _ => return Err(err("counter adjustment requires its exact permanent or suspended card")),
    };
    let expected = serde_json::json!({"counter_kind":kind,"op":"adjust_time_counter_choice",
        "optional":time_only_optional,"schema_version":1,"source":"$source","target":"$target.0","target_scope":scope});
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || ability.event != event || ability.active_zone != zone || !ability.modes.is_empty()
        || expected.as_object() != Some(map) || ability.effects.as_slice() != [expected]
        || !["counter.placement.quantity_replacement","counter.producer.fixed_effect",
            "counter.removal.fixed_effect","target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("single counter adjustment differs from its exact source and target"));
    }
    Ok(Operation::AdjustOneTargetCounter { time_only_optional })
}

pub(crate) fn has_announced_time_counter_modes(ability: &crate::lowering::input::AbilityIR) -> bool {
    use serde_json::json;
    let branch = |direction, predicate| json!({
        "categories":["permanent","card"],"count":1,"zones":["battlefield","exile"],
        "predicate":predicate,
        "mechanics":["adjust-time-counters","cr-115-targets","cr-702-62-suspend"],
        "effects":[{"op":"adjust_time_counters","scope":"target","source":"$source","card":"$target.0",
            "schema_version":1,"direction":direction,
            "amount":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}}]
    });
    let first = branch("remove","permanent_or_suspended_card");
    let second = branch("add","permanent_with_time_counter_or_suspended_card");
    ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.event == "resolve" && ability.active_zone == "stack"
        && ability.effects.is_empty()
        && (ability.modes.is_empty() || ability.modes == [
            json!({"mode_id":"mode_1","definition":first}),
            json!({"mode_id":"mode_2","definition":second}),
        ])
        && ability.target_schema.as_ref() == Some(&json!({"mode_count":1,"modes":{
            "mode_1":first, "mode_2":second,
        }}))
        && ["choice.modal.fixed_one","counter.producer.fixed_effect",
            "counter.removal.fixed_effect","target.revalidate_resolution"]
            .into_iter().all(|capability| ability.has_capability(capability))
}

pub(crate) fn lower_adjust_time_counters(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CounterKind, action_targets::SuspendedBattlefieldBranch as Branch};
    if str_field(map, "scope") == Some("each") {
        require_exact_keys(map, &["op","amount","direction","schema_version","scope","source"])?;
        if ctx.schema_version != 6 || ctx.current_mode.is_none() || ctx.has_instruction_children()
            || !crate::lowering::context::is_spell_source(ctx) || !targets.is_empty()
            || str_field(map,"op") != Some("adjust_time_counters")
            || str_field(map,"source") != Some("$source") || map["amount"].as_u64() != Some(2)
            || map["schema_version"].as_u64() != Some(1)
            || !ctx.has_capability("choice.modal.fixed_one")
            || !ctx.has_capability("counter.producer.fixed_effect")
            || !ctx.has_capability("counter.removal.fixed_effect")
        {
            return Err(err("global time-counter adjustment lacks its untargeted spell mode"));
        }
        let add = match str_field(map,"direction") {
            Some("add") => true,
            Some("remove") => false,
            _ => return Err(err("invalid global time-counter adjustment direction")),
        };
        return Ok(Operation::AdjustTimeCountersAcrossZones { add, amount: 2 });
    }

    require_exact_keys(map, &["op","amount","card","direction","schema_version","scope","source"])?;
    let ability = ctx.current_ability.ok_or_else(|| err("time counters require an enclosing ability"))?;
    if map["amount"].is_object() {
        let expected = serde_json::json!({
            "op":"adjust_time_counters","scope":"target","source":"$source","card":"$target.0",
            "schema_version":1,"direction":map["direction"],
            "amount":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        });
        if ctx.schema_version != 6 || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0) || !has_announced_time_counter_modes(ability)
            || expected.as_object() != Some(map)
        {
            return Err(err("variable time counters require the exact paid modal pair"));
        }
        return match (ctx.current_mode, str_field(map, "direction"), targets) {
            (Some(0), Some("remove"), [TargetRequirement::PermanentOrSuspended { battlefield: Branch::AnyPermanent }]) =>
                Ok(Operation::AdjustTargetTimeCountersWithX { add: false }),
            (Some(1), Some("add"), [TargetRequirement::PermanentOrSuspended { battlefield: Branch::PermanentWithTimeCounter }]) =>
                Ok(Operation::AdjustTargetTimeCountersWithX { add: true }),
            _ => Err(err("variable time counter direction does not match its target mode")),
        };
    }
    if ctx.schema_version != 6 || ctx.current_mode.is_none() || ctx.has_instruction_children()
        || !matches!((ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve","stack") | ("permanent.enter.self","battlefield") | ("permanent.turned_face_up","battlefield"))
        || !ctx.has_capability("target.revalidate_resolution")
        || map["amount"].as_u64() != Some(2) || map["schema_version"].as_u64() != Some(1)
        || str_field(map,"card") != Some("$target.0") || str_field(map,"scope") != Some("target")
        || str_field(map,"source") != Some("$source")
    {
        return Err(err("time counter adjustment lacks its exact announced target and source"));
    }
    match (str_field(map,"direction"), targets) {
        (Some("remove"), [TargetRequirement::PermanentOrSuspended { battlefield: Branch::AnyPermanent }]) =>
            Ok(Operation::RemoveCounters { target: Some(0), kind: CounterKind::Time, count: 2 }),
        (Some("add"), [TargetRequirement::PermanentOrSuspended { battlefield: Branch::PermanentWithTimeCounter }]) =>
            Ok(Operation::AddCounters { target: 0, kind: CounterKind::Time, count: 2 }),
        _ => Err(err("placement needs a permanent with a time counter or a suspended card")),
    }
}

pub(crate) fn lower_return_nonland_or_suspended(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
    require_exact_keys(map, &["op","schema_version","source","target"])?;
    if ctx.schema_version != 6 || !crate::lowering::context::is_spell_source(ctx)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || map["schema_version"].as_u64() != Some(1)
        || str_field(map,"target") != Some("$target.0") || str_field(map,"source") != Some("$source")
        || !ctx.has_capability("target.revalidate_resolution")
        || !matches!(targets, [TargetRequirement::PermanentOrSuspended { battlefield: Branch::NonlandPermanent }])
    {
        return Err(err("return needs its exact nonland permanent or suspended card target"));
    }
    Ok(Operation::ReturnToHandTargets { targets: vec![0] })
}

/// Lower the ordinary untargeted time travel action.
pub(crate) fn lower_time_travel(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("time_travel requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("time_travel does not accept targets"));
    }
    require_exact_keys(map, &["op"])?;
    if str_field(map, "op") != Some("time_travel") {
        return Err(err("expected op `time_travel`"));
    }
    let ability = ctx.current_ability.ok_or_else(|| err("time travel needs its resolving source"))?;
    if ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !matches!((ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve", "stack") | ("activate", "battlefield") | ("damage.dealt.self", "battlefield"))
        || !["keyword_action.time_travel", "counter.producer.time_travel"]
            .iter().all(|capability| ability.has_capability(capability))
    {
        return Err(err("time travel lacks its exact untargeted action and source"));
    }
    Ok(Operation::TimeTravel)
}



#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn time_travel_lowers_exact_action_and_rejects_adjacent_payloads() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[],
            &["keyword_action.time_travel", "counter.producer.time_travel"]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();


        let tt = parse_obj(json!({"op": "time_travel"}));
        assert_eq!(lower_time_travel(&ctx, &tt, &[], &mut derivs).unwrap(), Operation::TimeTravel);
        assert!(lower_time_travel(&ctx, &tt, &[TargetRequirement::Creature], &mut derivs).is_err());

        // Adjacent reject: extra key on time_travel
        let bad_tt = parse_obj(json!({"op": "time_travel", "extra": 1}));
        assert!(
            lower_time_travel(&ctx, &bad_tt, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("unexpected field")
        );
    }
}

#[cfg(test)]
#[test]
fn paid_time_modes_accept_only_matching_companion_mode_descriptors() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    let record = CardRecord::default();
    let program = CardProgram::default();
    let mut ability = AbilityIR {
        event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
        modes: serde_json::from_str::<Value>(r#"
            [{"definition":{"categories":["permanent","card"],"count":1,"effects":[{"amount":{"coefficient":1,"kind":
            "cast_x_effect_amount","schema_version":1},"card":"$target.0","direction":"remove","op":"adjust_time_counters",
            "schema_version":1,"scope":"target","source":"$source"}],"mechanics":["adjust-time-counters","cr-115-targets",
            "cr-702-62-suspend"],"predicate":"permanent_or_suspended_card","zones":["battlefield","exile"]},"mode_id":
            "mode_1"},{"definition":{"categories":["permanent","card"],"count":1,"effects":[{"amount":{"coefficient":
            1,"kind":"cast_x_effect_amount","schema_version":1},"card":"$target.0","direction":"add","op":"adjust_time_counters",
            "schema_version":1,"scope":"target","source":"$source"}],"mechanics":["adjust-time-counters","cr-115-targets",
            "cr-702-62-suspend"],"predicate":"permanent_with_time_counter_or_suspended_card","zones":["battlefield","exile"]},
            "mode_id":"mode_2"}]
            "#).unwrap().as_array().unwrap().clone(),
        target_schema: Some(serde_json::from_str::<Value>(r#"
            {"mode_count":1,"modes":{"mode_1":{"categories":["permanent","card"],"count":1,"effects":[{"amount":{"coefficient":
            1,"kind":"cast_x_effect_amount","schema_version":1},"card":"$target.0","direction":"remove","op":"adjust_time_counters",
            "schema_version":1,"scope":"target","source":"$source"}],"mechanics":["adjust-time-counters","cr-115-targets",
            "cr-702-62-suspend"],"predicate":"permanent_or_suspended_card","zones":["battlefield","exile"]},"mode_2":
            {"categories":["permanent","card"],"count":1,"effects":[{"amount":{"coefficient":1,"kind":"cast_x_effect_amount",
            "schema_version":1},"card":"$target.0","direction":"add","op":"adjust_time_counters","schema_version":1,"scope":
            "target","source":"$source"}],"mechanics":["adjust-time-counters","cr-115-targets","cr-702-62-suspend"],"predicate":
            "permanent_with_time_counter_or_suspended_card","zones":["battlefield","exile"]}}}
            "#).unwrap()),
        capability_dependencies: ["choice.modal.fixed_one", "counter.placement.quantity_replacement", "counter.producer.fixed_effect", "counter.removal.fixed_effect", "target.revalidate_resolution", "trigger.placement.apnap", "zone.change.destination_replacement", "zone.move.fixed_public_set"].into_iter().map(String::from).collect(),
        ..Default::default()
    };
    assert!(has_announced_time_counter_modes(&ability));
    let mut ctx = LoweringContext::new(&record,&program,6).for_mode(1).unwrap().for_instruction(0);
    ctx.current_ability = Some(&ability);
    let node = &ability.target_schema.as_ref().unwrap()["modes"]["mode_2"]["effects"][0];
    assert_eq!(lower_adjust_time_counters(&ctx, node.as_object().unwrap(),
        &[TargetRequirement::PermanentOrSuspended { battlefield:
            _np_rules_native::game::artifacts::action_targets::SuspendedBattlefieldBranch::PermanentWithTimeCounter }],
        &mut Vec::new()).unwrap(), Operation::AdjustTargetTimeCountersWithX {add:true});
    ability.modes[1]["definition"]["predicate"] = serde_json::json!("permanent_or_suspended_card");
    assert!(!has_announced_time_counter_modes(&ability));
}
