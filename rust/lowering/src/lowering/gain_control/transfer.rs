//! Fail-closed control-transfer lowering handlers (`give_control`,
//! `exchange_permanent_control`, `restore_owner_control`).
//!
//! Moved verbatim from `lowering/w7_inst_control_attach.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{ExchangePermanentRef, Operation};

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::continuous::attachment::type_changes::require_exact_keys;

pub(crate) fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if let Some(key) = map.keys().find(|k| !allowed.contains(&k.as_str())) {
        return Err(err(format!("{label} contains unsupported field `{key}`")));
    }
    Ok(())
}

/// Validated fail-closed handler for `give_control` (27 corpus nodes).
///
/// [`Operation::GainControl`] has no recipient player slot, so transferring
/// control to `$target.0` or a dynamic player selector requires a new variant.
pub(crate) fn lower_give_control(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("give_control") {
        return Err(err("expected `give_control` opcode"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "card",
            "controller",
            "schema_version",
            "source",
            "source_control_reflexive",
        ],
        "give_control",
    )?;
    Err(err(
        "unsupported effect instruction opcode `give_control`: missing Operation::GiveControl (or recipient slot on Operation::GainControl)",
    ))
}

pub(crate) fn lower_give_control_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let expected = serde_json::json!({"controller":"$target.0","exclude_source":"$source.zone_object",
        "op":"give_control_set","schema_version":1,"scope":"other_controlled_permanents","source":"$source"});
    if ctx.schema_version < 6 || expected.as_object() != Some(map)
        || targets != [TargetRequirement::OpponentPlayer]
        || !ctx.current_ability.is_some_and(|ability| ability.event == "permanent.enter.self"
            && ability.active_zone == "battlefield" && ability.event_condition.is_none()
            && ability.effects.as_slice() == [Value::Object(map.clone())])
        || !ctx.has_capability("continuous.control.fixed_recipient")
        || !ctx.has_capability("continuous.control.fixed_resolution")
        || !ctx.has_capability("target.revalidate_resolution")
    {
        return Err(err("group transfer needs its original self-entry and opponent target"));
    }
    Ok(Operation::GiveOtherControlledPermanents)
}

/// Permanently transfer the source or announced permanent to a different
/// live player chosen by the resolving controller. The recipient is untargeted.
pub(crate) fn lower_choose_control_recipient(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::ControlTarget;
    use _np_rules_native::game::artifacts::ControllerRelation;
    use _np_rules_native::game::state::Zone;

    let invalid = || err("control recipient requires its exact resolving controller and subject");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let version = map.get("schema_version").and_then(Value::as_u64);
    require_exact_keys(map, &["op","schema_version","card","player","opponent_only"], "control recipient")?;
    if ctx.schema_version < 6 || ctx.has_instruction_children()
        || str_field(map, "op") != Some("choose_control_recipient")
        || str_field(map, "player") != Some("$controller")
        || !ability.has_capability("continuous.control.fixed_recipient")
        || !ability.has_capability("continuous.control.fixed_resolution")
        || !ability.effects.iter().any(|effect| effect.as_object() == Some(map))
    {
        return Err(invalid());
    }
    let target = match (version, str_field(map, "card"), map["opponent_only"].as_bool(),
        ability.event.as_str(), ability.active_zone.as_str())
    {
        (Some(1), Some("$source.zone_object"), Some(true), "permanent.enter.self" | "activate", "battlefield")
            if targets.is_empty() && ability.target_schema.is_none() => ControlTarget::Source,
        (Some(2), Some("$target.0"), Some(true), "resolve", "stack")
        | (Some(3), Some("$target.0"), Some(false), "activate", "battlefield")
            if ability.has_capability("target.revalidate_resolution")
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.zones == [Zone::Battlefield]
                        && predicate.controller == ControllerRelation::ContextController)
            => ControlTarget::Target { slot: 0 },
        _ => return Err(invalid()),
    };
    Ok(Operation::ChooseControlRecipient { target })
}

const EXCHANGE_PERMANENT_CONTROL_SCOPES: &[&str] = &[
    "controller_and_opponent_land",
    "own_artifact_or_creature_for_small_opponent_creature",
    "creature",
    "artifact",
    "enchantment",
    "land",
    "source_and_nonland",
    "source_and_creature",
    "entry_shared_type",
    "shared_artifact_or_creature_type",
    "shared_permanent_type",
];

fn parse_exchange_permanent_ref(raw: &str) -> LoweringResult<ExchangePermanentRef> {
    match raw {
        "$source.zone_object" => Ok(ExchangePermanentRef::Source),
        "$event.entry_object" => Ok(ExchangePermanentRef::EntryObject),
        _ => {
            let slot_str = raw.strip_prefix("$target.").ok_or_else(|| {
                err(format!(
                    "exchange_permanent_control unsupported permanent ref `{raw}`"
                ))
            })?;
            let slot = slot_str.parse::<u8>().map_err(|_| {
                err(format!(
                    "exchange_permanent_control invalid target slot `{raw}`"
                ))
            })?;
            Ok(ExchangePermanentRef::Target { slot })
        }
    }
}

/// Lower `exchange_permanent_control` (CR 701.10a/b) into
/// [`Operation::ExchangePermanentControl`].
pub(crate) fn lower_exchange_permanent_control(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "exchange_permanent_control requires schema version 6+",
        ));
    }
    if str_field(map, "op") != Some("exchange_permanent_control") {
        return Err(err("expected `exchange_permanent_control` opcode"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "left",
            "right",
            "schema_version",
            "scope",
            "source_turn_up_control_exchange",
        ],
        "exchange_permanent_control",
    )?;
    if let Some(version) = map.get("schema_version")
        && version.as_u64() != Some(1)
    {
        return Err(err(
            "exchange_permanent_control requires schema_version 1",
        ));
    }
    if let Some(scope_val) = map.get("scope") {
        let scope = scope_val
            .as_str()
            .ok_or_else(|| err("exchange_permanent_control `scope` must be a string"))?;
        if !EXCHANGE_PERMANENT_CONTROL_SCOPES.contains(&scope) {
            return Err(err(format!(
                "exchange_permanent_control unsupported scope `{scope}`"
            )));
        }
    }
    if let Some(turn_up) = map.get("source_turn_up_control_exchange")
        && turn_up.as_u64() != Some(1)
    {
        return Err(err(
            "exchange_permanent_control `source_turn_up_control_exchange` must be 1",
        ));
    }
    let left_raw = str_field(map, "left")
        .ok_or_else(|| err("exchange_permanent_control missing string field `left`"))?;
    let right_raw = str_field(map, "right")
        .ok_or_else(|| err("exchange_permanent_control missing string field `right`"))?;
    let left = parse_exchange_permanent_ref(left_raw)?;
    let right = parse_exchange_permanent_ref(right_raw)?;
    if left == right {
        return Err(err(
            "exchange_permanent_control requires two distinct permanent references",
        ));
    }
    Ok(Operation::ExchangePermanentControl { left, right })
}

/// Restore custody of the creatures present when this untargeted effect resolves.
pub(crate) fn lower_restore_owner_control(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "schema_version", "scope", "source"], "restore_owner_control")?;
    if str_field(map, "scope") == Some("nontoken_permanents") {
        let expected = serde_json::json!({"all":[{"field":"step","op":"eq","value":"end_step"}]});
        if ctx.schema_version < 6 || !targets.is_empty()
            || str_field(map,"op") != Some("restore_owner_control")
            || str_field(map,"source") != Some("$source")
            || map["schema_version"].as_u64() != Some(1)
            || !ctx.has_capability("continuous.control.fixed_owner_restoration")
            || !ctx.has_capability("continuous.control.fixed_resolution")
            || !ctx.current_ability.is_some_and(|ability| ability.event == "step.begin"
                && ability.active_zone == "battlefield" && ability.event_condition.as_ref() == Some(&expected)
                && ability.target_schema.is_none() && ability.effects.as_slice() == [Value::Object(map.clone())])
        {
            return Err(err("nontoken restoration requires its untargeted each-end-step trigger"));
        }
        return Ok(Operation::RestoreNontokenPermanentControlToOwners);
    }
    if str_field(map, "scope") == Some("permanents") {
        const PRINTED: &str = "II — Each player gains control of all permanents they own.";
        let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
            return Err(err("permanent owner restoration requires its printed Saga chapter"));
        };
        let line = ability.source_line().ok_or_else(|| err("owner restoration requires its source line"))?;
        let verified_face = if ctx.record.faces.is_empty() && face.face_id == "front" {
            Some(ctx.record.oracle_text.as_str())
        } else {
            ctx.record.faces.iter().find(|printed| printed.name == face.name)
                .map(|printed| printed.oracle_text.as_str())
        };
        let printed_line = line.checked_sub(1).and_then(|index| face.oracle_text.lines().nth(index as usize));
        if ctx.schema_version != 6
            || str_field(map, "op") != Some("restore_owner_control")
            || str_field(map, "source") != Some("$source")
            || map["schema_version"].as_u64() != Some(1)
            || ability.event != "saga.chapter.2" || ability.active_zone != "battlefield"
            || verified_face != Some(face.oracle_text.as_str())
            || !ctx.is_current_face(ability)
            || ability.ability_id != format!("trigger:{}:n{line}", face.face_id)
            || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
            || printed_line != Some(PRINTED)
            || !targets.is_empty() || ability.target_schema.is_some() || ability.event_condition.is_some()
            || !ability.modes.is_empty() || ctx.current_instruction_index != Some(0)
            || ability.effects.as_slice() != [Value::Object(map.clone())]
            || !ctx.has_capability("continuous.control.fixed_owner_restoration")
            || !ctx.has_capability("continuous.control.fixed_resolution")
        {
            return Err(err("permanent owner restoration requires its printed Saga chapter"));
        }
        return Ok(Operation::RestorePermanentControlToOwners);
    }
    if ctx.schema_version != 6
        || !targets.is_empty()
        || str_field(map, "op") != Some("restore_owner_control")
        || str_field(map, "scope") != Some("creatures")
        || str_field(map, "source") != Some("$source")
        || map["schema_version"].as_u64() != Some(1)
        || !ctx.has_capability("continuous.control.fixed_owner_restoration")
        || !ctx.has_capability("continuous.control.fixed_resolution")
        || !ctx.current_ability.is_some_and(|ability| {
            ability.active_zone == "battlefield"
                && matches!(ability.event.as_str(), "step.begin" | "activate")
        })
    {
        return Err(err("RestoreOwnerControl requires an untargeted creature restoration"));
    }
    Ok(Operation::RestoreCreatureControlToOwners)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::continuous::attachment::type_changes::{
        lower_move_source_attachment, unrepresented_control_attach_turn_metric,
    };
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::control_stack_turns::turn_control::lower_control_next_turn;
    use serde_json::json;

    #[test]
    fn saga_owner_permanent_control_rejects_unverified_scope_and_chapter() {
        let effect = json!({"op":"restore_owner_control","schema_version":1,"scope":"permanents","source":"$source"});
        let (mut rec, mut prog) = make_ctx_data("saga.chapter.2", "battlefield", &[
            "continuous.control.fixed_owner_restoration", "continuous.control.fixed_resolution",
        ], vec![effect.clone()]);
        rec.type_line = "Enchantment — Saga".into();
        rec.oracle_text = "II — Each player gains control of all permanents they own.".into();
        prog.faces[0].type_line = rec.type_line.clone();
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        let ability = &mut prog.abilities[0];
        ability.face_id = Some("front".into());
        ability.ability_id = "trigger:front:n1".into();
        ability.key = format!("{}:{}", rec.oracle_id, ability.ability_id);
        ability.provenance = json!({"source_span":{"line":1}});
        let lower = |p: &CardProgram, r: &CardRecord, op: &Value| {
            let ctx = LoweringContext::new(r, p, 6).for_ability(&p.abilities[0]).unwrap()
                .for_instruction(0);
            lower_restore_owner_control(&ctx, as_map(op), &[], &mut Vec::new())
        };
        assert_eq!(lower(&prog, &rec, &effect).unwrap(), Operation::RestorePermanentControlToOwners);
        let mut wrong_chapter = prog.clone();
        wrong_chapter.abilities[0].event = "saga.chapter.3".into();
        assert!(lower(&wrong_chapter, &rec, &effect).is_err());
        let mut wrong_text = rec.clone();
        wrong_text.oracle_text = rec.oracle_text.replace("all permanents", "nontoken permanents");
        prog.faces[0].oracle_text = wrong_text.oracle_text.clone();
        assert!(lower(&prog, &wrong_text, &effect).is_err());
    }

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: &[&str],
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            ability_id: "test:0".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            effects,
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7m-test".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7m-test".to_string(),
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

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test json must be object")
    }

    #[test]
    fn opponent_cohort_transfer_and_nontoken_restoration_keep_exact_trigger_roles() {
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
        let record=CardRecord::default();
        let program=CardProgram::default();
        let transfer=serde_json::json!({"controller":"$target.0","exclude_source":"$source.zone_object",
            "op":"give_control_set","schema_version":1,"scope":"other_controlled_permanents","source":"$source"});
        let mut ability=AbilityIR { event:"permanent.enter.self".into(),active_zone:"battlefield".into(),
            effects:vec![transfer.clone()],
            capability_dependencies:["continuous.control.fixed_recipient","continuous.control.fixed_resolution",
                "target.revalidate_resolution","continuous.control.fixed_owner_restoration"].map(str::to_owned).to_vec(),
            ..AbilityIR::default() };
        {
            let mut ctx=LoweringContext::new(&record,&program,6); ctx.current_ability=Some(&ability);
            assert_eq!(lower_give_control_set(&ctx, transfer.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],&mut vec![]).unwrap(),Operation::GiveOtherControlledPermanents);
            assert!(lower_give_control_set(&ctx, transfer.as_object().unwrap(),
                &[TargetRequirement::Player],&mut vec![]).is_err());
        }
        let restore=serde_json::json!({"op":"restore_owner_control","schema_version":1,
            "scope":"nontoken_permanents","source":"$source"});
        ability.event="step.begin".into();
        ability.effects=vec![restore.clone()];
        ability.event_condition=Some(serde_json::json!({"all":[{"field":"step","op":"eq","value":"end_step"}]}));
        let mut ctx=LoweringContext::new(&record,&program,6); ctx.current_ability=Some(&ability);
        assert_eq!(lower_restore_owner_control(&ctx,restore.as_object().unwrap(),&[],&mut vec![]).unwrap(),
            Operation::RestoreNontokenPermanentControlToOwners);
        ability.event_condition=Some(serde_json::json!({"field":"step","op":"eq","value":"upkeep"}));
        let mut ctx=LoweringContext::new(&record,&program,6);
        ctx.current_ability=Some(&ability);
        assert!(lower_restore_owner_control(&ctx,restore.as_object().unwrap(),&[],&mut vec![]).is_err());
    }

    #[test]
    fn restore_creature_control_checks_source_scope_and_capabilities() {
        let node = json!({"op":"restore_owner_control","schema_version":1,"scope":"creatures","source":"$source"});
        for event in ["step.begin", "activate"] {
            let (rec, prog) = make_ctx_data(event, "battlefield", &[
                "continuous.control.fixed_owner_restoration", "continuous.control.fixed_resolution",
            ], vec![node.clone()]);
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let lower = |v: &Value| lower_restore_owner_control(&ctx, as_map(v), &[], &mut vec![]);
            assert_eq!(lower(&node).unwrap(), Operation::RestoreCreatureControlToOwners);
            for (key, value) in [
                ("scope", json!("permanents")), ("source", json!("$target.0")),
                ("schema_version", json!(2)), ("untap", json!(true)),
            ] {
                let mut bad = node.clone();
                bad[key] = value;
                assert!(lower(&bad).is_err());
            }
        }
    }

    #[test]
    fn fail_closed_control_and_attachment_opcodes_report_missing_variants() {
        let (rec, prog) = make_ctx_data("resolve", "stack", &[], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let donate = json!({
            "op": "give_control",
            "card": "$target.1",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        assert!(
            lower_give_control(&ctx, as_map(&donate), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("GiveControl")
        );

        let yes_man = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": "$target.0",
            "schema_version": 5,
            "source": "$source",
            "source_control_reflexive": { "kind": "reflexive_trigger_program", "schema_version": 2 }
        });
        assert!(
            lower_give_control(&ctx, as_map(&yes_man), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("GiveControl")
        );

        let plotter = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "scope": "controller_and_opponent_land"
        });
        assert_eq!(
            lower_exchange_permanent_control(&ctx, as_map(&plotter), &[], &mut derivs).unwrap(),
            Operation::ExchangePermanentControl {
                left: ExchangePermanentRef::Target { slot: 0 },
                right: ExchangePermanentRef::Target { slot: 1 },
            }
        );

        let chromeshell = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "source_turn_up_control_exchange": 1
        });
        assert_eq!(
            lower_exchange_permanent_control(&ctx, as_map(&chromeshell), &[], &mut derivs).unwrap(),
            Operation::ExchangePermanentControl {
                left: ExchangePermanentRef::Target { slot: 0 },
                right: ExchangePermanentRef::Target { slot: 1 },
            }
        );

        let avarice = json!({
            "op": "exchange_permanent_control",
            "left": "$source.zone_object",
            "right": "$target.0",
            "schema_version": 1,
            "scope": "source_and_nonland"
        });
        assert_eq!(
            lower_exchange_permanent_control(&ctx, as_map(&avarice), &[], &mut derivs).unwrap(),
            Operation::ExchangePermanentControl {
                left: ExchangePermanentRef::Source,
                right: ExchangePermanentRef::Target { slot: 0 },
            }
        );

        let confusion = json!({
            "op": "exchange_permanent_control",
            "left": "$event.entry_object",
            "right": "$target.0",
            "schema_version": 1,
            "scope": "entry_shared_type"
        });
        assert_eq!(
            lower_exchange_permanent_control(&ctx, as_map(&confusion), &[], &mut derivs).unwrap(),
            Operation::ExchangePermanentControl {
                left: ExchangePermanentRef::EntryObject,
                right: ExchangePermanentRef::Target { slot: 0 },
            }
        );

        let duplicate_ref = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.0",
            "schema_version": 1,
            "scope": "creature"
        });
        assert!(
            lower_exchange_permanent_control(&ctx, as_map(&duplicate_ref), &[], &mut derivs)
                .is_err()
        );

        let exchange_unknown = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "unexpected_field": true
        });
        assert!(
            lower_exchange_permanent_control(&ctx, as_map(&exchange_unknown), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("unsupported field `unexpected_field`")
        );

        let alicia = json!({
            "op": "restore_owner_control",
            "schema_version": 1,
            "scope": "creatures",
            "source": "$source"
        });
        assert!(
            lower_restore_owner_control(&ctx, as_map(&alicia), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("RestoreOwnerControl")
        );

        let emrakul = json!({
            "op": "control_next_turn",
            "player": "$target.0",
            "turn_control_lifetime_version": 1
        });
        assert!(
            lower_control_next_turn(&ctx, as_map(&emrakul), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("ControlNextTurn")
        );

        let shattered = json!({
            "op": "move",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            },
            "destination": "library",
            "position": 3
        });
        assert!(
            lower_move_source_attachment(&ctx, as_map(&shattered), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("MoveAttachedToOwnerZone")
        );

        for name in [
            "controller_nonland_permanents_entered_this_turn",
            "controls_a_greatest_power_creature",
            "controller_completed_a_dungeon",
            "controller_other_creatures_entered_this_turn",
            "controller_has_enduring_story",
            "controller_committed_crime_this_turn",
            "controller_artifacts_entered_this_turn",
        ] {
            assert!(unrepresented_control_attach_turn_metric(name).is_some());
        }
        assert!(unrepresented_control_attach_turn_metric("spells_cast_this_turn").is_none());
    }
}
