//! `fixed_hand_inspection` delegation helper split from `w7_inst_draw_hand`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

/// Delegate `fixed_hand_inspection` strictly through `w8_hand_inspection::validate_fixed_hand_inspection`
/// (schema-v6 gated across all 3 key sets, 10 sub-shapes, and 20 predicate shapes) and then to
/// `w9_hand_inspection::lower_hand_inspection_opcode`.
///
/// Preserves the single authoritative fail-closed error contract with zero dropped
/// clauses and no duplicated opcode logic.
pub(crate) fn lower_fixed_hand_inspection_delegate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some(crate::lowering::instructions::library_hand::inspection::OP_FIXED_HAND_INSPECTION) {
        return Err(err("expected op `fixed_hand_inspection`"));
    }
    let _spec = crate::lowering::instructions::library_hand::inspection_hand_inspection::validate_fixed_hand_inspection(
        map,
        ctx.schema_version,
        targets,
    )?;
    crate::lowering::instructions::library_hand::inspection::lower_hand_inspection_opcode(ctx, map, targets, derivatives)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn test_record() -> CardRecord {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Spell",
            "layout": "normal",
            "mana_cost": "{1}{U}",
            "type_line": "Instant",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        }))
        .expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [{
                "face_id": "front",
                "name": "Test Spell",
                "type_line": "Instant",
                "mana_cost": "{1}{U}"
            }],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn spell_ability(_kicked: bool) -> AbilityIR {
        let val = json!({
            "key": "spell:front",
            "ability_id": "spell:front",
            "face_id": "front",
            "kind": "spell",
            "label": "Test Spell",
            "active_zone": "stack",
            "event": "resolve",
            "effects": [],
            "handlers": [],
            "capability_dependencies": [],
            "coverage": [],
            "provenance": { "face_id": "front" }
        });
        serde_json::from_value(val).expect("valid AbilityIR fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn fixed_hand_inspection_validates_w8_and_delegates_fail_closed_to_w9() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let opp_target = [TargetRequirement::OpponentPlayer];
        let mut derivs = Vec::new();
        let nonland_predicate = json!({
            "excluded_supertypes": [],
            "mana_value_max": null,
            "mana_value_min": null,
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": ["land"],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["hand"]
            }
        });

        // Valid Gix's Caress shape passes w8_hand_inspection and fails closed via w9.
        let gix_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "discard",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": nonland_predicate.clone()
            })),
            &opp_target,
            &mut derivs,
        )
        .expect("fixed_hand_inspection must lower to Operation::InspectHandAndAct");
        assert!(matches!(
            gix_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Invalid Gix's Caress shape (`predicate: null` on `discard`) is rejected by w8 validator.
        let gix_null_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "discard",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": null
            })),
            &opp_target,
            &mut derivs,
        )
        .expect_err("discard with null predicate must be rejected");
        assert!(format!("{gix_null_err:?}").contains("requires a non-null `predicate`"));

        // Valid Thoughtcutter Agent shape passes w8_hand_inspection and lowers via w9.
        let agent_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "observe",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": null
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("Thoughtcutter Agent observe must lower");
        assert!(matches!(
            agent_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Valid Port Inspector defending-player observation lowers via w9.
        let port_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "observe",
                "inspection": "look",
                "player": "$controller",
                "target": "$context.defending_player",
                "predicate": null,
                "defending_hand_observation_version": 1
            })),
            &[],
            &mut derivs,
        )
        .expect("Port Inspector must lower");
        assert!(matches!(
            port_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Valid Elite Spellbinder play-tax shape lowers via w9.
        let tax_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "exile",
                "inspection": "look",
                "player": "$controller",
                "target": "$target.0",
                "predicate": nonland_predicate,
                "optional_owner_play_tax": 2
            })),
            &opp_target,
            &mut derivs,
        )
        .expect("Elite Spellbinder must lower");
        assert!(matches!(
            tax_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Reject schema version < 6.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        let v5_err = lower_fixed_hand_inspection_delegate(
            &ctx_v5,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "observe",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": null
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect_err("fixed_hand_inspection must reject schema version < 6");
        assert!(format!("{v5_err:?}").contains("schema version 6+"));

        // Reject wrong opcode.
        assert!(
            lower_fixed_hand_inspection_delegate(
                &ctx,
                &obj(json!({ "op": "draw" })),
                &opp_target,
                &mut derivs,
            )
            .is_err()
        );
    }
}
