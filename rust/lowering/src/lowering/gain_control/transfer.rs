//! Fail-closed control-transfer lowering handlers (`give_control`,
//! `exchange_permanent_control`, `restore_owner_control`).
//!
//! Moved verbatim from `lowering/w7_inst_control_attach.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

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

/// Validated fail-closed handler for `exchange_permanent_control` (19 corpus occurrences, 14 cards).
pub(crate) fn lower_exchange_permanent_control(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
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
    let scope = str_field(map, "scope")
        .or_else(|| {
            map.contains_key("source_turn_up_control_exchange")
                .then_some("source_turn_up_control_exchange")
        })
        .unwrap_or("unknown");
    Err(err(format!(
        "unsupported effect instruction opcode `exchange_permanent_control` (scope `{scope}`): missing Operation::ExchangePermanentControl"
    )))
}

/// Validated fail-closed handler for `restore_owner_control` (4 corpus nodes).
pub(crate) fn lower_restore_owner_control(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("restore_owner_control") {
        return Err(err("expected `restore_owner_control` opcode"));
    }
    require_exact_keys(
        map,
        &["op", "schema_version", "scope", "source"],
        "restore_owner_control",
    )?;
    let scope = str_field(map, "scope").unwrap_or("unknown");
    Err(err(format!(
        "unsupported effect instruction opcode `restore_owner_control` (scope `{scope}`): missing Operation::RestoreOwnerControl"
    )))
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
        assert!(
            lower_exchange_permanent_control(&ctx, as_map(&plotter), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("ExchangePermanentControl")
        );

        let chromeshell = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "source_turn_up_control_exchange": 1
        });
        let chromeshell_err =
            lower_exchange_permanent_control(&ctx, as_map(&chromeshell), &[], &mut derivs)
                .unwrap_err()
                .to_string();
        assert!(chromeshell_err.contains("ExchangePermanentControl"));
        assert!(chromeshell_err.contains("source_turn_up_control_exchange"));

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
