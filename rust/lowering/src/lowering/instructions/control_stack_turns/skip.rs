//! Turn-skip scheduling lowering (`schedule_turn_skip`).
//!
//! Moved verbatim from `lowering/w7_inst_control_attach.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef, TurnSkipScope};
use _np_rules_native::game::scheduler::SkippableBoundary;

use crate::lowering::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source, str_field,
};
use crate::lowering::continuous::attachment::type_changes::require_exact_keys;

/// Strictly lowers `schedule_turn_skip` onto [`Operation::SkipNextTurn`].
///
/// Matches the exact authority contract enforced by `effects/admission.rs`
/// (spell source, schema v5+, untargeted, `current_instruction_index == Some(1)`,
/// capability `turn.boundary.scheduled_skip`, `$controller`, `boundary == "turn"`,
/// `count == 1`, `scope == "next"`).
pub(crate) fn lower_schedule_turn_skip(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("schedule_turn_skip") {
        return Err(err("expected `schedule_turn_skip` opcode"));
    }
    require_exact_keys(map, &["op", "player", "spec"], "schedule_turn_skip")?;
    let spec = map["spec"]
        .as_object()
        .ok_or_else(|| err("schedule_turn_skip spec must be an object"))?;
    require_exact_keys(
        spec,
        &["boundary", "count", "scope"],
        "schedule_turn_skip.spec",
    )?;

    let player = str_field(map, "player").unwrap_or("");
    let boundary = str_field(spec, "boundary").unwrap_or("");
    let scope = str_field(spec, "scope").unwrap_or("");
    let count = as_u16(&spec["count"]);

    if boundary != "turn" {
        return Err(err(format!(
            "schedule_turn_skip boundary `{boundary}` requires missing step-skip variant (only `turn` is admitted)"
        )));
    }
    if player != "$controller" || scope != "next" || !matches!(count, Some(1..=10)) {
        return Err(err(
            "schedule_turn_skip requires exact controller next-turn count 1..=10",
        ));
    }
    if !ctx.has_capability("turn.boundary.scheduled_skip") {
        return Err(err(
            "schedule_turn_skip lacks its exact ordered controller body",
        ));
    }
    if ctx.schema_version >= 5
        && is_spell_source(ctx)
        && targets.is_empty()
        && ctx.current_instruction_index == Some(1)
        && count == Some(1)
    {
        return Ok(Operation::SkipNextTurn {
            recipient: RecipientRef::Controller,
        });
    }
    if ctx.schema_version >= 6
        && targets.is_empty()
        && matches!(count, Some(1..=10))
        && !is_spell_source(ctx)
    {
        return Ok(Operation::ScheduleTurnSkip {
            recipient: RecipientRef::Controller,
            boundary: SkippableBoundary::NextTurn,
            count: count.unwrap(),
            scope: TurnSkipScope::Next,
        });
    }
    Err(err(
        "schedule_turn_skip lacks its exact ordered controller body",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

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
    fn schedule_turn_skip_accepts_controller_turn_and_rejects_adjacent() {
        let ok = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 1, "scope": "next" }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            &["turn.boundary.scheduled_skip"],
            vec![json!({"op": "draw", "count": 4}), ok.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(1);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::SkipNextTurn {
                recipient: RecipientRef::Controller
            }
        );

        // Fatigue (`boundary: "draw"`, `$target.0`) fails closed.
        let fatigue = json!({
            "op": "schedule_turn_skip",
            "player": "$target.0",
            "spec": { "boundary": "draw", "count": 1, "scope": "next" }
        });
        assert!(
            lower_schedule_turn_skip(
                &ctx,
                as_map(&fatigue),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .to_string()
            .contains("step-skip")
        );

        // Wrong instruction index fails closed.
        let ctx_idx0 = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_schedule_turn_skip(&ctx_idx0, as_map(&ok), &[], &mut derivs).is_err());

        // Stray target fails closed.
        assert!(
            lower_schedule_turn_skip(&ctx, as_map(&ok), &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn schedule_turn_skip_v6_admits_permanent_whole_turn_skips() {
        let one = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 1, "scope": "next" }
        });
        let two = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 2, "scope": "next" }
        });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            &["turn.boundary.scheduled_skip"],
            vec![one.clone()],
        );
        let mut perm_rec = rec;
        perm_rec.type_line = "Creature — Leviathan".to_string();
        let base = LoweringContext::new(&perm_rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&one), &[], &mut derivs).unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::Controller,
                boundary: SkippableBoundary::NextTurn,
                count: 1,
                scope: TurnSkipScope::Next,
            }
        );
        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&two), &[], &mut derivs).unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::Controller,
                boundary: SkippableBoundary::NextTurn,
                count: 2,
                scope: TurnSkipScope::Next,
            }
        );

        // Step-boundary skips stay fail-closed until BoundarySkipQueue is mounted on TurnAgenda.
        let untap = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "untap", "count": 1, "scope": "next" }
        });
        assert!(lower_schedule_turn_skip(&ctx, as_map(&untap), &[], &mut derivs).is_err());

        // Count > 10 fails closed.
        let too_many = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 11, "scope": "next" }
        });
        assert!(lower_schedule_turn_skip(&ctx, as_map(&too_many), &[], &mut derivs).is_err());
    }
}
