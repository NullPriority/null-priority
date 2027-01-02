//! Wave 9 misc-tail closed 3-key `extra_turn` lowering (`Operation::ExtraTurn`).

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::{ManaColor, TokenDefinition};

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};
use crate::hooks::ControlHooks;

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{op} has unexpected instruction fields; expected {expected:?}"
        )));
    }
    Ok(())
}

fn is_sole_player_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
    )
}

/// Lower closed 3-key `extra_turn` instructions (33/39 corpus cards) into
/// [`Operation::ExtraTurn`].
///
/// Extends `instructions::lower_extra_turn` by also accepting
/// `player: "$controller"` (27 corpus cards) alongside `player: "$target.0"`
/// (6 corpus cards). Extended variants (`extra_turn_end_step_loss_version`,
/// `spell_color_history_version`, `$target_group.*`) fail closed.
pub fn lower_extra_turn_tail(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("extra_turn requires schema version 5+"));
    }
    if str_field(map, "op") != Some("extra_turn") {
        return Err(err("expected opcode `extra_turn`"));
    }
    if map.contains_key("extra_turn_end_step_loss_version") {
        let ability = ctx.current_ability.ok_or_else(|| err("extra turn loss requires its source spell"))?;
        let exact = serde_json::json!({"op":"extra_turn","player":"$controller","source":"$source",
            "extra_turn_end_step_loss_version":1});
        if ctx.schema_version < 6 || !np_lowering_input::context::is_spell_source(ctx)
            || !targets.is_empty() || ability.target_schema.is_some() || !ability.modes.is_empty()
            || ctx.current_instruction_index != Some(0) || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || exact.as_object() != Some(map) || ability.effects != [exact]
            || !["game.loss.effect","trigger.placement.apnap","turn.extra.fixed_after_current"]
                .iter().all(|cap| ability.has_capability(cap))
        {
            return Err(err("granted-turn loss requires the exact controller spell"));
        }
        return Ok(Operation::ExtraTurnWithEndStepLoss {
            ability_id: (hooks.companion_ability_id)(ctx)?,
        });
    }
    if map.contains_key("spell_color_history_version") {
        return lower_opponent_cast_color_turn(ctx, map, targets);
    }
    require_exact_keys(map, &["op", "player", "source"], "extra_turn")?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("extra_turn requires `source: \"$source\"`"));
    }

    let recipient = match str_field(map, "player") {
        Some("$controller") => {
            if !targets.is_empty() && !is_destroy_draw_then_extra_turn(ctx, map, targets) {
                return Err(err(
                    "extra_turn for `$controller` does not accept announced targets",
                ));
            }
            RecipientRef::Controller
        }
        Some("$target.0") => {
            if !is_sole_player_target(targets) {
                return Err(err(
                    "extra_turn for `$target.0` requires sole announced Player or OpponentPlayer target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        Some(other) if other.starts_with("$target_group.") => {
            return Err(err(format!(
                "extra_turn with `{other}` awaits multi-group target slot resolution"
            )));
        }
        Some(other) => {
            return Err(err(format!("extra_turn has unsupported player `{other}`")));
        }
        None => return Err(err("extra_turn `player` must be a string")),
    };

    Ok(Operation::ExtraTurn { recipient })
}

fn is_destroy_draw_then_extra_turn(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> bool {
    use serde_json::json;
    use np_card_program::artifacts::ObjectPredicate;
    use np_game_types::object::Zone;
    let turn = json!({"op":"extra_turn","player":"$controller","source":"$source"});
    ctx.schema_version >= 6 && ctx.current_instruction_index == Some(2)
        && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && turn.as_object() == Some(map)
        && targets == [TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], ..Default::default()
        }}, TargetRequirement::Player]
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack"
                && ability.destination.as_deref() == Some("exile") && ability.modes.is_empty()
                && ["permanent.destroy.effect","resolution.effect_program.grouped_destroy_draw_extra_turn",
                    "target.revalidate_resolution","turn.extra.fixed_after_current","zone.draw.library_to_hand",
                    "zone.exile.resolving_spell"].iter().all(|cap| ability.has_capability(cap))
                && ability.target_schema.as_ref() == Some(&json!({"groups":[
                    {"categories":["permanent"],"id":"clause_0","max":1,"min":1,"zones":["battlefield"]},
                    {"categories":["player"],"id":"clause_1","max":1,"min":1,"player_relation":"any","zones":["player"]},
                ]}))
                && ability.effects == [
                    json!({"op":"destroy","card":"$target_group.clause_0.0"}),
                    json!({"op":"draw","player":"$target_group.clause_1.0","count":4,"private":true}),
                    turn,
                ]
        })
}

pub fn has_grouped_turn_and_return(ability: &np_lowering_input::input::AbilityIR) -> bool {
    ability.effects.first().is_some_and(|effect| effect["op"] == "extra_turn"
        && effect["player"].as_str().is_some_and(|player| player.starts_with("$target_group.")))
}

pub fn lower_grouped_turn_and_return(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    flat: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    use serde_json::json;
    let bad = || err("grouped extra turn requires its exact player and optional nonland permanent");
    let ability=ctx.current_ability.ok_or_else(bad)?;
    let terms=np_card_program::artifacts::target_plan::extra_turn_and_nonland_return(groups).ok_or_else(bad)?;
    if ctx.schema_version<6 || !flat.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || ability.event!="resolve" || ability.active_zone!="stack"
        || ability.destination.as_deref()!=Some("exile")
        || !["target.revalidate_resolution","turn.extra.fixed_after_current",
            "permanent.return.owner_hand","resolution.effect.fixed_homogeneous_target_set",
            "target.permanent.characteristic_predicate","zone.exile.resolving_spell",
        ].into_iter().all(|cap| ctx.has_capability(cap))
        || ability.target_schema.as_ref()!=Some(&json!({"groups":[
            {"categories":["player"],"id":"clause_0","max":1,"min":1,"player_relation":"any","zones":["player"]},
            {"categories":["permanent"],"id":"clause_1","max":1,"min":0,"types_none":["land"],"zones":["battlefield"]}
        ]}))
        || ability.effects!=[
            json!({"op":"extra_turn","player":"$target_group.clause_0.0","source":"$source"}),
            json!({"op":"return_permanent_targets_to_owner_hand","cards":"$target_group.clause_1","maximum_targets":1}),
        ]
    { return Err(bad()); }
    let index=ctx.current_instruction_index.filter(|&index| ability.effects.get(index)==Some(effect))
        .ok_or_else(bad)?;
    terms.get(index).cloned().ok_or_else(bad)
}

#[cfg(test)]
#[test]
fn grouped_extra_turn_and_return_preserve_independent_bindings() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    let mut ability = AbilityIR {
        event: "resolve".into(), active_zone: "stack".into(), destination: Some("exile".into()),
        capability_dependencies: [
            "target.revalidate_resolution", "turn.extra.fixed_after_current",
            "permanent.return.owner_hand", "resolution.effect.fixed_homogeneous_target_set",
            "target.permanent.characteristic_predicate", "zone.exile.resolving_spell",
        ].into_iter().map(String::from).collect(),
        effects: vec![json!({"op":"extra_turn","player":"$target_group.clause_0.0","source":"$source"}),
            json!({"op":"return_permanent_targets_to_owner_hand","cards":"$target_group.clause_1","maximum_targets":1})],
        target_schema: Some(json!({"groups":[
            {"categories":["player"],"id":"clause_0","max":1,"min":1,"player_relation":"any","zones":["player"]},
            {"categories":["permanent"],"id":"clause_1","max":1,"min":0,"types_none":["land"],"zones":["battlefield"]}
        ]})),
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let lower = |ability: &AbilityIR, index| {
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(index);
        ctx.current_ability = Some(ability);
        let groups = np_lower_targets::targets::lower_target_groups(&ctx, ability.target_schema.as_ref().unwrap())?;
        lower_grouped_turn_and_return(&ctx, &ability.effects[index], &[], &groups)
    };
    assert_eq!(lower(&ability, 0).unwrap(), Operation::ExtraTurn {
        recipient: RecipientRef::AnnouncedPlayerSet { group: 0 },
    });
    assert_eq!(lower(&ability, 1).unwrap(), Operation::ReturnToHandTargets { targets: vec![1] });
    ability.effects[0]["player"] = json!("$target_group.clause_1.0");
    assert!(lower(&ability, 0).is_err());
}

fn lower_opponent_cast_color_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let invalid = || err("extra_turn spell_color_history_version requires one exact untargeted resolving spell");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    require_exact_keys(map, &["op", "player", "source", "spell_color_history_version",
        "opponent_cast_color"], "extra_turn")?;
    if ctx.schema_version < 6 || !ctx.has_capability("turn.extra.fixed_after_current")
        || !targets.is_empty() || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ability.event != "resolve" || ability.active_zone != "stack"
        || ability.target_schema.is_some() || ability.effects.len() != 1
        || ability.effects[0].as_object() != Some(map)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "source") != Some("$source")
        || map["spell_color_history_version"].as_u64() != Some(1)
    {
        return Err(invalid());
    }
    let color = np_lower_queries::predicates::parse_color(
        str_field(map, "opponent_cast_color").ok_or_else(invalid)?,
    )?;
    if color == ManaColor::Colorless {
        return Err(invalid());
    }
    Ok(Operation::ExtraTurnIfOpponentCastColor { color })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{3}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn extra_turn_and_optional_return_lower_two_independent_groups() {
        let effects=vec![
            json!({"op":"extra_turn","player":"$target_group.clause_0.0","source":"$source"}),
            json!({"op":"return_permanent_targets_to_owner_hand","cards":"$target_group.clause_1","maximum_targets":1})
        ];
        let (record,mut program)=make_ctx_data(effects);
        let ability=&mut program.abilities[0];
        ability.target_schema=Some(json!({"groups":[
            {"categories":["player"],"id":"clause_0","max":1,"min":1,"player_relation":"any","zones":["player"]},
            {"categories":["permanent"],"id":"clause_1","max":1,"min":0,"types_none":["land"],"zones":["battlefield"]}
        ]}));
        ability.destination=Some("exile".into());
        ability.capability_dependencies=["target.revalidate_resolution","turn.extra.fixed_after_current",
            "permanent.return.owner_hand","resolution.effect.fixed_homogeneous_target_set",
            "target.permanent.characteristic_predicate","zone.exile.resolving_spell"]
            .into_iter().map(str::to_owned).collect();
        let lower=|program:&CardProgram,index| {
            let ability=&program.abilities[0];
            let ctx=LoweringContext::new(&record,program,6).for_ability(ability).unwrap().for_instruction(index);
            let groups=np_lower_targets::targets::lower_target_groups(&ctx,ability.target_schema.as_ref().unwrap())?;
            lower_grouped_turn_and_return(&ctx,&ability.effects[index],&[],&groups)
        };
        assert_eq!(lower(&program,0).unwrap(),Operation::ExtraTurn {
            recipient:RecipientRef::AnnouncedPlayerSet { group:0 },
        });
        assert_eq!(lower(&program,1).unwrap(),Operation::ReturnToHandTargets { targets:vec![1] });
        program.abilities[0].destination=Some("graveyard".into());
        assert!(lower(&program,0).is_err());
        program.abilities[0].destination=Some("exile".into());
        program.abilities[0].target_schema.as_mut().unwrap()["groups"][1]["min"]=json!(1);
        assert!(lower(&program,0).is_err());
    }

    #[test]
    fn opponent_cast_color_turn_requires_exact_color_source_and_frame() {
        let effect=json!({"op":"extra_turn", "player":"$controller","source":"$source",
            "opponent_cast_color":"U","spell_color_history_version":1});
        let (record,mut program)=make_ctx_data(vec![effect.clone()]);
        program.abilities[0].capability_dependencies.push("turn.extra.fixed_after_current".into());
        let lower=|program:&CardProgram, targets:&[TargetRequirement]| {
            let ability=&program.abilities[0];
            let ctx=LoweringContext::new(&record,program,6).for_ability(ability).unwrap().for_instruction(0);
            lower_extra_turn_tail(&ctx,as_map(&ability.effects[0]),targets,&mut Vec::new(),&crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert_eq!(lower(&program,&[]).unwrap(),Operation::ExtraTurnIfOpponentCastColor { color:ManaColor::Blue });
        assert!(lower(&program,&[TargetRequirement::Player]).is_err());
        for (field,value) in [("player",json!("$target.0")),("source",json!("$stack")),
            ("opponent_cast_color",json!("C")),("spell_color_history_version",json!(2))] {
            program.abilities[0].effects[0][field]=value;
            assert!(lower(&program,&[]).is_err());
            program.abilities[0].effects[0]=effect.clone();
        }
    }

    #[test]
    fn extra_turn_tail_lowers_controller_and_target_and_rejects_extensions() {
        let controller = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source"
        });
        let (rec, prog) = make_ctx_data(vec![controller.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_extra_turn_tail(&ctx, as_map(&controller), &[], &mut derivs, &crate::hooks::test_stubs::STUB_HOOKS).unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::Controller
            }
        );

        let targeted = json!({
            "op": "extra_turn",
            "player": "$target.0",
            "source": "$source"
        });
        assert_eq!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&targeted),
                &[TargetRequirement::Player],
                &mut derivs,
                &crate::hooks::test_stubs::STUB_HOOKS,
            )
            .unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        assert_eq!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&targeted),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs,
                &crate::hooks::test_stubs::STUB_HOOKS,
            )
            .unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        let target_group = json!({
            "op": "extra_turn",
            "player": "$target_group.clause_0.0",
            "source": "$source"
        });
        assert!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&target_group),
                &[TargetRequirement::Player],
                &mut derivs,
                &crate::hooks::test_stubs::STUB_HOOKS,
            )
            .unwrap_err()
            .to_string()
            .contains("$target_group.clause_0.0")
        );

        // Controller extra turn with stray target fails.
        assert!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&controller),
                &[TargetRequirement::Player],
                &mut derivs,
                &crate::hooks::test_stubs::STUB_HOOKS,
            )
            .is_err()
        );

        // An extension cannot borrow the unrelated plain spell's source frame.
        let end_step_loss = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "extra_turn_end_step_loss_version": 1
        });
        assert_eq!(
            lower_extra_turn_tail(&ctx, as_map(&end_step_loss), &[], &mut derivs, &crate::hooks::test_stubs::STUB_HOOKS)
                .unwrap_err().message,
            "granted-turn loss requires the exact controller spell",
        );
        let (loss_record, mut loss_program) = make_ctx_data(vec![end_step_loss.clone()]);
        loss_program.abilities[0].capability_dependencies = [
            "game.loss.effect", "trigger.placement.apnap", "turn.extra.fixed_after_current",
        ].into_iter().map(str::to_owned).collect();
        let lower_loss = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&loss_record, program, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            let mut hooks = crate::hooks::test_stubs::STUB_HOOKS;
            hooks.companion_ability_id = |ctx| {
                let ability = ctx.current_ability.unwrap();
                let idx = ctx.current_instruction_index.unwrap_or(0);
                Ok(format!("{}:delayed:{idx}", ability.key))
            };
            let operation = lower_extra_turn_tail(&ctx, as_map(&ability.effects[0]), &[], &mut vec![], &hooks)?;
            Ok::<_, np_lowering_input::context::LoweringError>(operation)
        };
        let operation = lower_loss(&loss_program).unwrap();
        let companion_id = format!("{}:delayed:0", loss_program.abilities[0].key);
        assert_eq!(operation, Operation::ExtraTurnWithEndStepLoss { ability_id: companion_id.clone() });
        // UNIQUE-DEFERRED-TO-RUNTIME: extra_turn loss companion check (requires np-lowering::delayed_trigger::collect_delayed_trigger_companions)
        #[cfg(any())]
        {
            let companions = crate::lowering::delayed_trigger::collect_delayed_trigger_companions(
                &ctx, &ability.effects, &[], &mut vec![],
            )?;
            let [companion] = companions.as_slice() else { panic!("expected exactly one loss companion") };
            assert_eq!(companion.id, companion_id);
            assert!(matches!(companion.kind, np_card_program::artifacts::AbilityKind::Triggered {
                event: np_card_program::artifacts::TriggerEvent::DelayedBoundary,
            }));
            assert_eq!(companion.instructions, [Operation::LoseControllerAtGrantedEndStep]);
            assert!(companion.targets.is_empty() && companion.target_groups.is_empty());
        }
        loss_program.abilities[0].effects[0]["extra_turn_end_step_loss_version"] = json!(2);
        assert_eq!(lower_loss(&loss_program).unwrap_err().message,
            "granted-turn loss requires the exact controller spell");

        let color_history = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "spell_color_history_version": 1,
            "opponent_cast_color": "U"
        });
        assert!(
            lower_extra_turn_tail(&ctx, as_map(&color_history), &[], &mut derivs, &crate::hooks::test_stubs::STUB_HOOKS)
                .unwrap_err()
                .to_string()
                .contains("spell_color_history_version")
        );

        // Schema < 5 fails.
        let base_v4 = LoweringContext::new(&rec, &prog, 4);
        let ctx_v4 = base_v4
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_extra_turn_tail(&ctx_v4, as_map(&controller), &[], &mut derivs, &crate::hooks::test_stubs::STUB_HOOKS).is_err());
    }
}
