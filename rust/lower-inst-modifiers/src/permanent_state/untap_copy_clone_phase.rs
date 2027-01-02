//! Untap-prohibition lowering helpers (`prohibit_next_untap`, `prohibit_untap`,
//! `does_not_untap`) extracted verbatim from `w9_copy_clone_phase`.

use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{EventObjectRef, Operation};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

// ============================================================================
// 1. prohibit_next_untap -> Operation::ProhibitNextUntap (NEW opcode)
// ============================================================================

fn lower_untap_snapshot(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;
    use np_card_program::artifacts::instruction::UntapSnapshotScope;
    let invalid = || err("untap prohibition requires an exact resolving spell and authored cohort");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if !np_lowering_input::context::is_spell_source(ctx) || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || !ctx.has_capability("untap.step.prohibit_next_controller")
    {
        return Err(invalid());
    }
    let scope = if map == json!({"op":"prohibit_next_untap","attacking_creatures_next_untap_version":1}).as_object().unwrap()
        && targets.is_empty() && ctx.current_instruction_index == Some(1)
        && ctx.has_capability("damage.prevention.persistent_amount")
        && matches!(ability.effects.as_slice(), [fog, exact] if exact.as_object() == Some(map)
            && fog == &json!({"damage_kind":"combat","duration":"until_end_of_turn","mode":"all",
                "op":"create_damage_prevention_shield","source":"$source","subject":"*"}))
    {
        UntapSnapshotScope::AttackingCreatures
    } else {
        if ctx.current_instruction_index != Some(0) || !ctx.has_capability("target.revalidate_resolution")
            || !matches!(ability.effects.as_slice(), [exact] if exact.as_object() == Some(map))
        { return Err(invalid()); }
        let expected = |scope| json!({"op":"prohibit_next_untap", "schema_version":2, "player":"$target.0","scope":scope});
        match targets {
            [TargetRequirement::Player] if map == expected("lands").as_object().unwrap() =>
                UntapSnapshotScope::TargetPlayerLands,
            [TargetRequirement::OpponentPlayer] if map == expected("creatures_and_lands").as_object().unwrap() =>
                UntapSnapshotScope::TargetOpponentCreaturesAndLands,
            _ => return Err(invalid()),
        }
    };
    Ok(Operation::ProhibitUntapSnapshot { scope })
}

/// Lower closed `prohibit_next_untap` instructions into
/// [`Operation::ProhibitNextUntap`].
///
/// Admits:
/// - `{"op": "prohibit_next_untap", "card": "$target.0"}` (39 corpus rows, e.g.
///   *Frost Trickster*) -> `Operation::ProhibitNextUntap { target: 0, steps: 1 }`.
/// - `{"op": "prohibit_next_untap", "card": "$target.0",
///     "controller_untap_step_count": N, "schema_version": 2}` (*Telekinesis*,
///   `N = 1..=u8::MAX`) -> `Operation::ProhibitNextUntap { target: 0, steps: N }`.
///
/// - `{"op": "prohibit_next_untap", "card": "$event.damaged_permanent"}`
///   (9 corpus rows, e.g. *Kashi-Tribe Warriors*) ->
///   `Operation::ProhibitNextUntapEventObject { source: EventObjectRef::DamagedPermanent, steps: 1 }`
///   (also admits `controller_untap_step_count` in `1..=2` with `schema_version: 2`).
///
/// Also accepts the exact opposing mana-land and creature block-pair receipts.
/// Fails closed on unrelated event bindings, source-bound cards
/// (`$source.zone_object`), target-group bindings (`$target_group.*`),
/// player-scoped sets (`player` + `scope`), and attacking-creature sets
/// (`attacking_creatures_next_untap_version`).
pub fn lower_prohibit_next_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    require_v6(ctx, "prohibit_next_untap")?;

    if ["attacking_creatures_next_untap_version", "player", "scope"].iter().any(|key| map.contains_key(*key)) {
        return lower_untap_snapshot(ctx, map, targets);
    }

    let steps = if map.contains_key("controller_untap_step_count") {
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller_untap_step_count",
                "schema_version",
            ],
            "prohibit_next_untap",
        )?;
        match map.get("schema_version").and_then(Value::as_u64) {
            Some(2) => {}
            _ => {
                return Err(err(
                    "prohibit_next_untap with `controller_untap_step_count` requires `schema_version: 2`",
                ));
            }
        }
        let raw = map
            .get("controller_untap_step_count")
            .and_then(Value::as_u64)
            .ok_or_else(|| {
                err("prohibit_next_untap `controller_untap_step_count` must be a positive integer")
            })?;
        let parsed = u8::try_from(raw).map_err(|_| {
            err(format!(
                "prohibit_next_untap `controller_untap_step_count` {raw} exceeds u8::MAX"
            ))
        })?;
        if parsed == 0 {
            return Err(err(
                "prohibit_next_untap `controller_untap_step_count` must be positive",
            ));
        }
        parsed
    } else {
        require_exact_keys(map, &["op", "card"], "prohibit_next_untap")?;
        1
    };

    let card = str_field(map, "card")
        .ok_or_else(|| err("prohibit_next_untap requires a string `card` binding"))?;
    match card {
        "$target.0" => {
            if targets.len() != 1 {
                return Err(err(format!(
                    "prohibit_next_untap requires exactly 1 target requirement, got {}",
                    targets.len()
                )));
            }
            Ok(Operation::ProhibitNextUntap { target: 0, steps })
        }
        group if group.starts_with("$target_group.") => {
            
            use np_lower_targets::targets::is_permanent_target_list;
            if !np_lowering_input::context::is_spell_source(ctx)
                || !ctx.has_capability("untap.step.prohibit_next_controller")
                || !ctx.has_capability("target.revalidate_resolution")
            {
                return Err(err("target-group untap prohibition requires its exact resolving spell"));
            }
            let target = (hooks.resolve_target_group_slot_ref)(ctx, group, targets)?;
            if !is_permanent_target_list(std::slice::from_ref(&targets[usize::from(target)])) {
                return Err(err("target-group untap prohibition requires a battlefield permanent"));
            }
            Ok(Operation::ProhibitNextUntap { target, steps })
        }
        "$event.block_counterpart" if targets.is_empty() && map.len() == 2 => {
            use np_card_program::artifacts::{AbilityKind, CardType, ObjectPredicate, TriggerEvent};
            use np_card_program::event_spec::{Subscription, Timing};
            use np_game_types::object::Zone;
            let ability = ctx.current_ability.ok_or_else(|| err("block counterpart lacks ability"))?;
            if ability.event != "creature.blocks"
                || ability.active_zone != "battlefield"
                || !ctx.has_capability("trigger.event.block_pair_counterpart")
                || !ctx.has_capability("trigger.event.block_counterpart_characteristics")
                || !ctx.has_capability("untap.step.prohibit_next_controller")
                || !matches!((hooks.inst_helpers.lower_trigger)(ctx, ability)?,
                    Some(AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            timing: Timing::BlockPair { attacker: Some(predicate) },
                            limit: None,
                            intervening: None,
                            ..
                        }),
                    }) if predicate == ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    })
            {
                return Err(err("untap prohibition requires a creature block-pair receipt"));
            }
            Ok(Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::BlockCounterpart,
                steps: 1,
            })
        }
        "$event.permanent_object" if targets.is_empty()
            && map.len() == 2
            && ctx.has_capability("untap.step.prohibit_next_controller")
            && ctx.current_ability.is_some_and(|ability| {
                ability.event == "land.tapped_for_mana"
                    && ability.active_zone == "battlefield"
                    && ability.event_condition.as_ref() == Some(&serde_json::json!({
                        "field": "player", "op": "ne", "value": "$source.controller"
                    }))
            }) =>
        {
            Ok(Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::PermanentObject,
                steps: 1,
            })
        }
        "$event.damaged_permanent" => {
            if !targets.is_empty() {
                return Err(err(format!(
                    "prohibit_next_untap event binding `{card}` requires 0 targets, got {}",
                    targets.len()
                )));
            }
            if !matches!(steps, 1 | 2) {
                return Err(err(format!(
                    "prohibit_next_untap event binding `{card}` requires steps 1 or 2, got {steps}"
                )));
            }
            let op = Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::DamagedPermanent,
                steps,
            };
            op.validate().map_err(|e| err(e.to_string()))?;
            Ok(op)
        }
        "$source.zone_object" if targets.is_empty() && map.len() == 2
            && ctx.has_capability("untap.step.prohibit_next_controller")
            && ctx.has_capability("trigger.event.normalized_self_attack")
            && ctx.current_ability.is_some_and(|ab| {
                ab.event == "creature.attacks" && ab.active_zone == "battlefield"
                    && ab.event_condition.as_ref() == Some(&serde_json::json!({
                        "field":"card", "op":"eq", "value":"$source.ref"
                    }))
                    && ab.effects.len() == 1 && ab.target_schema.as_ref().is_none_or(Value::is_null)
                    && ab.trigger_limit.as_ref().is_none_or(Value::is_null)
            }) => Ok(Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::AttackingSource,
                steps: 1,
            }),
        "$source.zone_object" | "$source" => Err(err(format!(
            "prohibit_next_untap source binding `{card}` requires a source-targeted untap prohibition Operation (target is non-optional u8)"
        ))),
        other if other.starts_with("$event.") => Err(err(format!(
            "prohibit_next_untap event binding `{other}` is not representable on Operation::ProhibitNextUntap {{ target: u8, steps: u8 }}"
        ))),
        other if other.starts_with("$target_group.") => Err(err(format!(
            "prohibit_next_untap target-group binding `{other}` requires clause target-group index mapping"
        ))),
        other => Err(err(format!(
            "prohibit_next_untap has unsupported card binding `{other}`"
        ))),
    }
}

/// Fail-closed handler for `prohibit_untap` (0 exact corpus rows; corpus uses
/// `prohibit_next_untap` [66]).
pub(crate) fn lower_prohibit_untap(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `prohibit_untap` is not supported; use `prohibit_next_untap` for Operation::ProhibitNextUntap",
    ))
}

/// Fail-closed handler for `does_not_untap` (0 exact corpus rows; continuous
/// static untap-step prohibition has no `Operation::*` variant).
pub(crate) fn lower_does_not_untap(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `does_not_untap` requires a static untap-prohibition layer rule, not an Operation variant",
    ))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: Vec<&str>,
        effect: Value,
    ) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            ..Default::default()
        };
        let ability = AbilityIR {
            key: "a0".to_string(),
            ability_id: "a0".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
            effects: vec![effect],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn prohibit_next_untap_lowers_plain_and_telekinesis_shapes() {
        let plain = json!({ "op": "prohibit_next_untap", "card": "$target.0" });
        let multi = json!({
            "op": "prohibit_next_untap",
            "card": "$target.0",
            "controller_untap_step_count": 2,
            "schema_version": 2,
        });
        let (rec, prog) =
            make_ctx_data("permanent.enter.self", "battlefield", vec![], plain.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_eq!(
            lower_prohibit_next_untap(&ctx, as_map(&plain), &targets, &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            }
        );
        assert_eq!(
            lower_prohibit_next_untap(&ctx, as_map(&multi), &targets, &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 2,
            }
        );

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_prohibit_next_untap(&ctx_v5, as_map(&plain), &targets, &mut derivs, &crate::test_hooks()).is_err());
        assert!(lower_prohibit_next_untap(&ctx, as_map(&plain), &[], &mut derivs, &crate::test_hooks()).is_err());
        let two_targets = [TargetRequirement::Creature, TargetRequirement::Creature];
        assert!(
            lower_prohibit_next_untap(&ctx, as_map(&plain), &two_targets, &mut derivs, &crate::test_hooks()).is_err()
        );
    }


    #[test]
    fn untap_snapshot_blocks_the_exact_set_and_target_role() {
        use np_card_program::artifacts::instruction::UntapSnapshotScope;
        for (filter, required, shape) in [
            ("lands", TargetRequirement::Player, UntapSnapshotScope::TargetPlayerLands),
            ("creatures_and_lands", TargetRequirement::OpponentPlayer, UntapSnapshotScope::TargetOpponentCreaturesAndLands),
        ] {
            let effect = json!({"op":"prohibit_next_untap","player":"$target.0","schema_version":2,"scope":filter});
            let (record, program) = make_ctx_data("resolve", "stack",
                vec!["untap.step.prohibit_next_controller","target.revalidate_resolution"], effect.clone());
            let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            assert_eq!(lower_prohibit_next_untap(&ctx,as_map(&effect),std::slice::from_ref(&required),&mut vec![], &crate::test_hooks()).unwrap(),
                Operation::ProhibitUntapSnapshot { scope: shape });
            assert!(lower_prohibit_next_untap(&ctx,as_map(&effect),&[TargetRequirement::Creature],&mut vec![], &crate::test_hooks()).is_err());
        }
    }

    #[test]
    fn prohibit_next_untap_fails_closed_on_unrepresentable_corpus_shapes() {
        let (rec, prog) = make_ctx_data("permanent.enter.self", "battlefield", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        for bad in [
            json!({ "op": "prohibit_next_untap", "card": "$event.block_counterpart" }),
            json!({ "op": "prohibit_next_untap", "card": "$event.permanent_object" }),
            json!({ "op": "prohibit_next_untap", "card": "$source.zone_object" }),
            json!({ "op": "prohibit_next_untap", "card": "$target_group.clause_0.0" }),
            json!({ "op": "prohibit_next_untap", "player": "$target.0", "schema_version": 2, "scope": "lands" }),
            json!({ "op": "prohibit_next_untap", "attacking_creatures_next_untap_version": 1 }),
            json!({ "op": "prohibit_next_untap", "card": "$target.0", "controller_untap_step_count": 0, "schema_version": 2 }),
            json!({ "op": "prohibit_next_untap", "card": "$target.0", "controller_untap_step_count": 256, "schema_version": 2 }),
            json!({ "op": "prohibit_next_untap", "card": "$target.0", "controller_untap_step_count": 2, "schema_version": 1 }),
        ] {
            assert!(
                lower_prohibit_next_untap(&ctx, as_map(&bad), &targets, &mut derivs, &crate::test_hooks()).is_err(),
                "expected fail-closed error for {bad}"
            );
        }
    }

    #[test]
    fn block_counterpart_prohibition_requires_exact_pair_and_one_step() {
        let effect = json!({"op":"prohibit_next_untap","card":"$event.block_counterpart"});
        let (rec, mut prog) = make_ctx_data("creature.blocks", "battlefield", vec![
            "trigger.event.block_pair_counterpart", "trigger.event.block_counterpart_characteristics",
            "untap.step.prohibit_next_controller",
        ], effect.clone());
        let ability = &mut prog.abilities[0];
        ability.coverage.push("current_ability_fragment_required".into());
        ability.event_condition = Some(json!({"all":[
            {"field":"card","op":"eq","value":"$source.ref"},
            {"field":"blocked_attacker","op":"truthy","value":true},
            {"field":"block_counterpart_matches","op":"eq","value":true,
             "query":{"zones":["battlefield"],"types_all":["creature"]}}
        ]}));
        let lower = |program: &CardProgram, raw: &Value| {
            let base = LoweringContext::new(&rec, program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_prohibit_next_untap(&ctx, as_map(raw), &[], &mut Vec::new(), &crate::test_hooks())
        };
        assert_eq!(lower(&prog, &effect).unwrap(), Operation::ProhibitNextUntapEventObject {
            source: EventObjectRef::BlockCounterpart, steps: 1,
        });
        assert!(lower(&prog, &json!({"op":"prohibit_next_untap","card":"$event.block_counterpart",
            "schema_version":2,"controller_untap_step_count":2})).is_err());
        prog.abilities[0].event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        assert!(lower(&prog, &effect).is_err());
        prog.abilities[0].event = "creature.attacks".into();
        assert!(lower(&prog, &effect).is_err());
    }

    #[test]
    fn self_attack_prohibits_only_its_original_sources_next_untap() {
        let effect = json!({"op":"prohibit_next_untap","card":"$source.zone_object"});
        let (rec, mut prog) = make_ctx_data("creature.attacks", "battlefield",
            vec!["trigger.event.normalized_self_attack","untap.step.prohibit_next_controller"], effect.clone());
        for (field, valid) in [("card",true),("controller",false)] {
            prog.abilities[0].event_condition = Some(json!({"field":field,"op":"eq","value":"$source.ref"}));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let result = lower_prohibit_next_untap(&ctx, as_map(&effect), &[], &mut vec![], &crate::test_hooks());
            if valid {
                assert_eq!(result.unwrap(), Operation::ProhibitNextUntapEventObject {
                    source: EventObjectRef::AttackingSource, steps: 1,
                });
            } else {
                assert!(result.is_err());
            }
        }
    }

    #[test]
    fn prohibit_next_untap_binds_only_opposing_mana_land_receipt() {
        let effect = json!({"op": "prohibit_next_untap", "card": "$event.permanent_object"});
        let (rec, mut prog) = make_ctx_data(
            "land.tapped_for_mana", "battlefield",
            vec!["untap.step.prohibit_next_controller"], effect.clone(),
        );
        for op in ["ne", "eq"] {
            prog.abilities[0].event_condition = Some(json!({
                "field": "player", "op": op, "value": "$source.controller"
            }));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let result = lower_prohibit_next_untap(&ctx, as_map(&effect), &[], &mut Vec::new(), &crate::test_hooks());
            if op == "ne" {
                assert_eq!(result.unwrap(), Operation::ProhibitNextUntapEventObject {
                    source: EventObjectRef::PermanentObject, steps: 1,
                });
            } else {
                assert!(result.is_err());
            }
        }
    }

    #[test]
    fn prohibit_next_untap_lowers_damaged_permanent_event_binding() {
        let plain = json!({ "op": "prohibit_next_untap", "card": "$event.damaged_permanent" });
        let two_steps = json!({
            "op": "prohibit_next_untap",
            "card": "$event.damaged_permanent",
            "controller_untap_step_count": 2,
            "schema_version": 2,
        });
        let three_steps = json!({
            "op": "prohibit_next_untap",
            "card": "$event.damaged_permanent",
            "controller_untap_step_count": 3,
            "schema_version": 2,
        });
        let (rec, prog) = make_ctx_data("damage.dealt", "battlefield", vec![], plain.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_prohibit_next_untap(&ctx, as_map(&plain), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::DamagedPermanent,
                steps: 1,
            }
        );
        assert_eq!(
            lower_prohibit_next_untap(&ctx, as_map(&two_steps), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::DamagedPermanent,
                steps: 2,
            }
        );
        assert!(lower_prohibit_next_untap(&ctx, as_map(&three_steps), &[], &mut derivs, &crate::test_hooks()).is_err());
        let targets = [TargetRequirement::Creature];
        assert!(lower_prohibit_next_untap(&ctx, as_map(&plain), &targets, &mut derivs, &crate::test_hooks()).is_err());
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_prohibit_next_untap(&ctx_v5, as_map(&plain), &[], &mut derivs, &crate::test_hooks()).is_err());
    }
}
