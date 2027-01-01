//! Strict Cipher producer binding and retained miscellaneous opcode diagnostics.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::input::AbilityIR;

/// One ranked fail-closed gap row for explicit unsupported opcodes in
/// `w7_inst_misc_tail.json` that lack an existing `Operation` variant.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct W7MiscTailGap {
    pub(crate) opcode: &'static str,
    pub(crate) packet_index: u8,
    pub(crate) dist: u32,
    pub(crate) solo: u32,
    pub(crate) example: &'static str,
    pub(crate) blocker: &'static str,
}

/// Explicit unsupported opcodes from `w7_inst_misc_tail.json` verified to have
/// no exact existing `Operation` variant in `artifacts/instruction.rs`.
pub(crate) const W7_MISC_TAIL_GAP_REPORT: &[W7MiscTailGap] = &[
    W7MiscTailGap {
        opcode: "connive",
        packet_index: 21,
        dist: 25,
        solo: 17,
        example: "Tiger Shark, Abyssal Hunter",
        blocker: "missing Operation::Connive (draw N, discard N, conditional +1/+1 counter per nonland discarded; CR 701.47)",
    },
    W7MiscTailGap {
        opcode: "discover",
        packet_index: 26,
        dist: 17,
        solo: 10,
        example: "Chimil, the Inner Sun",
        blocker: "missing Operation::Discover (exile until nonland MV<=N, free cast or put to hand, bottom rest random; CR 701.57)",
    },
    W7MiscTailGap {
        opcode: "extort",
        packet_index: 29,
        dist: 14,
        solo: 11,
        example: "Syndicate Heavy",
        blocker: "missing Operation::Extort (optional {W/B} pay, each opponent loses 1 life, controller gains total lost; CR 702.101)",
    },
    W7MiscTailGap {
        opcode: "investigate_sequential",
        packet_index: 40,
        dist: 10,
        solo: 8,
        example: "Piper Wright, Publick Reporter",
        blocker: "missing Operation::Investigate / Operation::InvestigateSequential (sequential Clue creation with dynamic scalar_effect_amount; CR 701.35)",
    },
    W7MiscTailGap {
        opcode: "recruit",
        packet_index: 69,
        dist: 4,
        solo: 3,
        example: "Esgaroth Garrison",
        blocker: "missing Operation::Recruit (custom/universes-beyond keyword action without Operation variant)",
    },
    W7MiscTailGap {
        opcode: "ascend",
        packet_index: 71,
        dist: 4,
        solo: 4,
        example: "Secrets of the Golden City",
        blocker: "missing Operation::Ascend (city's blessing designation at >=10 permanents; CR 702.131)",
    },
    W7MiscTailGap {
        opcode: "grant_ability_fragment",
        packet_index: 77,
        dist: 2,
        solo: 0,
        example: "Summon: Primal Odin",
        blocker: "missing Operation::GrantAbilityFragment (runtime granted_triggered ability attachment)",
    },
    W7MiscTailGap {
        opcode: "order_battlefield_creatures_to_owner_bottom",
        packet_index: 80,
        dist: 2,
        solo: 1,
        example: "Terminus",
        blocker: "missing Operation::OrderBattlefieldCreaturesToOwnerBottom (simultaneous owner-ordered tuck of all creatures)",
    },
    W7MiscTailGap {
        opcode: "end_turn",
        packet_index: 85,
        dist: 2,
        solo: 2,
        example: "Time Stop",
        blocker: "missing Operation::EndTurn (exile stack/combat, skip straight to cleanup; CR 722)",
    },
    W7MiscTailGap {
        opcode: "harness",
        packet_index: 86,
        dist: 2,
        solo: 0,
        example: "The Soul Stone",
        blocker: "missing Operation::Harness (harness designation on $source.zone_object)",
    },
    W7MiscTailGap {
        opcode: "resolve_fixed_object_action",
        packet_index: 88,
        dist: 2,
        solo: 0,
        example: "Curtain of Light",
        blocker: "missing Operation::ResolveFixedObjectAction (e.g. become_blocked on $target.0)",
    },
];

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    op_name: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{op_name} has unexpected field `{key}`")));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(err(format!("{op_name} missing required field `{key}`")));
        }
    }
    Ok(())
}

const ENCODE_HANDLER: &str = "casting.lifecycle.cipher.v1";
const GRANT_HANDLER: &str = "continuous.ability.cipher-encoding.v1";

fn has_handler(ability: &AbilityIR, id: &str) -> bool {
    matches!(ability.handlers.as_slice(), [handler] if handler.as_object().is_some_and(|entry|
        entry.len() == 3 && str_field(entry, "handler_id") == Some(id)
            && str_field(entry, "event") == Some(ability.event.as_str())
            && entry.get("schema_version").and_then(Value::as_u64) == Some(1)))
}

pub(crate) fn is_grant(ability: &AbilityIR) -> bool {
    ability.handlers.iter().any(|handler| handler.get("handler_id").and_then(Value::as_str) == Some(GRANT_HANDLER))
}

fn is_spell(ability: &AbilityIR) -> bool {
    ability.event == "resolve" && ability.active_zone == "stack"
        && ability.has_capability("casting.lifecycle.cipher")
        && ability.modes.is_empty() && has_handler(ability, ENCODE_HANDLER)
        && ability.effects.last().is_some_and(|effect| effect == &serde_json::json!({"op":"encode_cipher"}))
        && ability.effects.iter().filter(|effect|
            effect.get("op").and_then(Value::as_str) == Some("encode_cipher")).count() == 1
}

fn is_static(ability: &AbilityIR) -> bool {
    ability.event == "characteristics.evaluate" && ability.active_zone == "exile"
        && ability.has_capability("casting.lifecycle.cipher")
        && ability.has_capability("continuous.ability.fixed_query_grant")
        && ability.effects.is_empty() && ability.modes.is_empty()
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.event_condition.is_none() && ability.destination.is_none()
        && has_handler(ability, GRANT_HANDLER)
}

pub(crate) fn validate_grant(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<()> {
    if ctx.schema_version < 6 || !is_static(ability)
        || ctx.program.abilities.iter().filter(|spell|
            spell.resolved_face_id() == ability.resolved_face_id() && is_spell(spell)).count() != 1
    {
        return Err(err("Cipher requires one exact same-face encoding spell and exile grant"));
    }
    Ok(())
}

/// Encode is the terminal untargeted action of the spell; earlier instructions
/// retain their ordinary announced targets.
pub(crate) fn lower_encode_cipher(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("encode_cipher requires schema version 6+"));
    }
    if str_field(map, "op") != Some("encode_cipher") {
        return Err(err("expected opcode `encode_cipher`"));
    }
    require_exact_keys(map, &["op"], "encode_cipher")?;
    let ability = ctx.current_ability.filter(|ability| is_spell(ability))
        .ok_or_else(|| err("encode_cipher requires its exact authored spell"))?;
    if ctx.current_mode.is_some() || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index.and_then(|index| index.checked_add(1)) != Some(ability.effects.len())
        || ctx.program.abilities.iter().filter(|companion|
            companion.resolved_face_id() == ability.resolved_face_id() && is_static(companion)).count() != 1
    {
        return Err(err("encode_cipher must be one terminal instruction with its exile grant"));
    }
    Ok(Operation::EncodeCipher)
}

pub(crate) fn validate_lowered_body(instructions: &[Operation]) -> LoweringResult<()> {
    if matches!(instructions.last(), Some(Operation::EncodeCipher))
        && instructions.iter().any(|op| matches!(op, Operation::CastTargetedGraveyardSpell { .. }))
    {
        return Err(err(
            "Cipher after a targeted graveyard cast requires casting the chosen spell during the same unresolved parent before encoding",
        ));
    }
    Ok(())
}

/// Fail closed with an explicit ranked-gap diagnostic for the remaining 12
/// unrepresented opcodes in `w7_inst_misc_tail.json`.
pub(crate) fn lower_inst_misc_tail_fail_closed(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("<missing>");
    if op == "encode_cipher" {
        return lower_encode_cipher(ctx, map, targets, derivatives);
    }
    if let Some(gap) = W7_MISC_TAIL_GAP_REPORT.iter().find(|g| g.opcode == op) {
        return Err(err(format!(
            "unsupported w7_inst_misc_tail opcode `{op}` (packet[{}], dist={}, solo={}, ex={}): {}",
            gap.packet_index, gap.dist, gap.solo, gap.example, gap.blocker
        )));
    }
    Err(err(format!("unsupported w7_inst_misc_tail opcode `{op}`")))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;
    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-w7:resolve:front:n1".to_string(),
            ability_id: "card-w7:resolve:front:n1".to_string(),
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
            oracle_id: "card-w7".to_string(),
            name: "Test W7 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Artificer".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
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
    fn fail_closed_reports_known_missing_opcodes() {
        let payload = json!({ "op": "connive" });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let error =
            lower_inst_misc_tail_fail_closed(&ctx, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(error.message.contains("connive"));
        assert!(error.message.contains("Operation::Connive"));
    }

    #[test]
    fn cipher_producer_binds_both_authored_halves_and_preserves_spell_targets() {
        let payload = json!({ "op": "encode_cipher" });
        let (mut record, mut program) = make_ctx_data(vec![
            json!({"op":"mill","count":3,"player":"$target.0"}),
            payload.clone(),
        ]);
        record.type_line = "Sorcery".into();
        program.abilities[0].capability_dependencies = vec!["casting.lifecycle.cipher".into()];
        program.abilities[0].handlers = vec![
            json!({"handler_id": ENCODE_HANDLER, "schema_version": 1, "event": "resolve"}),
        ];
        program.abilities.push(AbilityIR {
            event: "characteristics.evaluate".into(),
            face_id: Some("front".into()), active_zone: "exile".into(),
            capability_dependencies: vec![
                "casting.lifecycle.cipher".into(), "continuous.ability.fixed_query_grant".into(),
            ],
            handlers: vec![
                json!({"handler_id": GRANT_HANDLER, "schema_version": 1, "event": "characteristics.evaluate"}),
            ],
            ..Default::default()
        });
        let base = LoweringContext::new(&record, &program, 6);
        let context = base.for_ability(&program.abilities[0]).unwrap();
        assert_eq!(lower_encode_cipher(&context.for_instruction(1), as_map(&payload),
            &[TargetRequirement::Player], &mut vec![]).unwrap(), Operation::EncodeCipher);
        assert!(lower_encode_cipher(&context.for_instruction(0), as_map(&payload),
            &[TargetRequirement::Player], &mut vec![]).is_err());
        validate_grant(&base, &program.abilities[1]).unwrap();
        let mut forged = program.abilities[1].clone();
        forged.active_zone = "battlefield".into();
        assert!(validate_grant(&base, &forged).is_err());
    }

    #[test]
    fn cipher_graveyard_cast_prefix_fails_in_lowering() {
        use _np_rules_native::game::artifacts::instruction::{
            GraveyardSpellExile, GraveyardSpellOwner, GraveyardSpellPayment, GraveyardSpellSource,
        };
        let graveyard_cast = Operation::CastTargetedGraveyardSpell {
            source: GraveyardSpellSource::Target { slot: 0 },
            owner: GraveyardSpellOwner::Opponent,
            payment: GraveyardSpellPayment::WithoutManaCost,
            exile_on_graveyard: GraveyardSpellExile::None,
            mana_value_max: None,
            types_any: vec![_np_rules_native::game::artifacts::CardType::Sorcery],
            subtype: None,
            allow_land_play: false,
        };
        assert!(validate_lowered_body(std::slice::from_ref(&graveyard_cast)).is_ok());
        let refusal = validate_lowered_body(&[graveyard_cast, Operation::EncodeCipher]).unwrap_err();
        assert!(refusal.message.contains("same unresolved parent"));
        assert!(validate_lowered_body(&[Operation::Draw { amount: 1 }, Operation::EncodeCipher]).is_ok());
    }

    #[test]
    fn encode_cipher_validates_v6_exact_keys_and_fails_closed() {
        let payload = json!({ "op": "encode_cipher" });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let err_v6 =
            lower_inst_misc_tail_fail_closed(&ctx, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(err_v6.message.contains("encode_cipher"));
        assert!(err_v6.message.contains("authored spell"));

        let extra = json!({ "op": "encode_cipher", "extra": 1 });
        let err_extra = lower_encode_cipher(&ctx, as_map(&extra), &[], &mut derivs).unwrap_err();
        assert!(err_extra.message.contains("extra"));

        let err_targets = lower_encode_cipher(
            &ctx,
            as_map(&payload),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_targets.message.contains("authored spell"));

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_v5 = lower_encode_cipher(&ctx_v5, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(err_v5.message.contains("schema version 6+"));
    }
}
