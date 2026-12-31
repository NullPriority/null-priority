//! Cipher (`encode_cipher`) validation and explicit fail-closed gap report
//! split from `w7_inst_misc_tail.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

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
        opcode: "encode_cipher",
        packet_index: 39,
        dist: 10,
        solo: 0,
        example: "Paranoid Delusions",
        blocker: "missing Operation::EncodeCipher (exile encoded onto creature + combat-damage free-cast trigger; CR 702.99)",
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

/// Validate CR 702.99a `encode_cipher` (`schema_version >= 6`, exact key `["op"]`,
/// no announced targets) matching `w8_inst_control_ext::parse_encode_cipher_v6`,
/// then fail closed until `Operation::EncodeCipher` exists in `artifacts/instruction.rs`.
pub(crate) fn lower_encode_cipher(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("encode_cipher requires schema version 6+"));
    }
    if str_field(map, "op") != Some("encode_cipher") {
        return Err(err("expected opcode `encode_cipher`"));
    }
    if !targets.is_empty() {
        return Err(err("encode_cipher does not accept announced targets"));
    }
    require_exact_keys(map, &["op"], "encode_cipher")?;
    let gap = W7_MISC_TAIL_GAP_REPORT
        .iter()
        .find(|g| g.opcode == "encode_cipher")
        .expect("encode_cipher gap entry present");
    Err(err(format!(
        "unsupported w7_inst_misc_tail opcode `encode_cipher` (packet[{}], dist={}, solo={}, ex={}): {}",
        gap.packet_index, gap.dist, gap.solo, gap.example, gap.blocker
    )))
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
        assert!(err_v6.message.contains("Operation::EncodeCipher"));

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
        assert!(err_targets.message.contains("targets"));

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_v5 = lower_encode_cipher(&ctx_v5, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(err_v5.message.contains("schema version 6+"));
    }
}
