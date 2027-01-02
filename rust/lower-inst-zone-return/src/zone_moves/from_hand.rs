//! Targeted `put_card_from_hand` and general kicked conditional lowering split from `w7_inst_draw_hand`.

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::instruction_path::{EffectCondition, InstructionBranch};
use np_card_program::artifacts::{
    CardType, HandSelection, ObjectPredicate, TokenDefinition,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err,
    require_exact_keys_in_label as require_exact_keys, str_field,
};
use np_lower_queries::predicates::lower_object_predicate_ext;

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn require_event_zone_in(
    ctx: &LoweringContext<'_>,
    allowed: &[(&str, &str)],
) -> LoweringResult<()> {
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))?;
    if allowed.contains(&(ab.event.as_str(), ab.active_zone.as_str())) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

/// Lower `put_card_from_hand` for controller's hand land placement even when the
/// enclosing spell/ability declares targets (e.g. `Broken Bond`).
///
/// Maps strictly to `Operation::SelectFromHand { instruction: HandSelection::PutLand | PutLandTapped }`,
/// which `effects/admission.rs` already admits without requiring empty `targets`.
/// Rejects non-land queries, non-controller players, `library_top` with targets,
/// extra/missing keys, `tapped: true` below V6, and schema versions below V5.
pub fn lower_put_card_from_hand_targeted(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("put_card_from_hand requires schema version 5+"));
    }
    let allowed = if ctx.schema_version >= 6 {
        &[
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("activate", "battlefield"),
            ("damage.dealt.self", "battlefield"),
            ("damage.dealt", "battlefield"),
            ("damage.received", "battlefield"),
        ][..]
    } else {
        &[("resolve", "stack")][..]
    };
    require_event_zone_in(ctx, allowed)?;
    if str_field(map, "destination").is_some() {
        return Err(err(
            "put_card_from_hand with `destination` requires no targets",
        ));
    }
    require_exact_keys(
        map,
        &["op", "player", "query", "tapped"],
        "put_card_from_hand",
    )?;
    let tapped = req_bool(map, "tapped", "put_card_from_hand")?;
    if tapped && ctx.schema_version < 6 {
        return Err(err(
            "put_card_from_hand with `tapped: true` requires schema version 6+",
        ));
    }
    let predicate = lower_object_predicate_ext(
        &map["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let hand_land = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: vec![CardType::Land],
        ..ObjectPredicate::default()
    };
    if str_field(map, "player") != Some("$controller") || predicate != hand_land {
        return Err(err(
            "put_card_from_hand requires controller's hand land query",
        ));
    }
    Ok(Operation::SelectFromHand {
        instruction: if tapped {
            HandSelection::PutLandTapped
        } else {
            HandSelection::PutLand
        },
    })
}

/// Lower V6 `apply_if_public_condition` with `condition.kind == "kicked_cast"`
/// without requiring a preceding `bounce` on `$target.0` (e.g. `Protect the Negotiators`).
///
/// Maps strictly to `Operation::Conditional { condition: EffectCondition::PaidKicker, then_body, else_body: [] }`,
/// which `effects/admission.rs` (lines 1765-1776) already admits for V6+ spells declaring
/// `costs.kicker.is_some()` and a non-empty `then_body`.
pub fn lower_kicked_conditional_general(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_spell_cost: fn(
        &LoweringContext<'_>,
        &np_lowering_input::input::AbilityIR,
    ) -> LoweringResult<Option<np_card_program::artifacts::cost::CostSpec>>,
    lower_instruction_with_derivatives: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "general kicked conditional branch requires schema version 6+",
        ));
    }
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))?;
    if ab.event != "resolve" || ab.active_zone != "stack" {
        return Err(err(
            "kicked conditional branch requires a resolving spell on the stack",
        ));
    }
    if targets.len() > 1 {
        return Err(err(
            "kicked conditional branch supports at most one spell target",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
        ],
        "apply_if_public_condition",
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "cast_fact") != Some("$context.kicked")
    {
        return Err(err("conditional branch has invalid kicked-cast envelope"));
    }
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1)
    {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    require_exact_keys(cond, &["kind", "schema_version"], "kicked_cast condition")?;
    let has_kicker =
        lower_spell_cost(ctx, ab)?.is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err(
            "conditional branch references an undeclared kicker payment",
        ));
    }
    let children = map["effects"]
        .as_array()
        .ok_or_else(|| err("conditional `effects` must be an array"))?;
    if children.len() != 1 {
        return Err(err("kicked branch requires exactly one child instruction"));
    }
    let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, 0);
    let child = lower_instruction_with_derivatives(
        &child_ctx,
        &children[0],
        &[],
        derivatives,
    )?;
    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![child],
        else_body: Vec::new(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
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

    fn kicker_cost_ability() -> AbilityIR {
        serde_json::from_value(json!({
            "key": "oid:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "cast.cost",
            "active_zone": "all",
            "trust_level": "trusted",
            "effects": [],
            "capability_dependencies": ["casting.kicker.fixed_mana"],
            "handlers": [{
                "handler_id": "casting.kicker.fixed-mana.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "kicker": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Kicker {1}{R}",
                    "cost_text": "{1}{R}",
                    "mana_cost": {
                        "GENERIC": 1,
                        "W": 0,
                        "U": 0,
                        "B": 0,
                        "R": 1,
                        "G": 0,
                        "C": 0
                    }
                }
            }],
            "coverage": [],
            "provenance": { "face_id": "front" }
        }))
        .expect("valid kicker AbilityIR fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn put_card_from_hand_targeted_accepts_land_and_rejects_adjacent() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..ObjectPredicate::default()
            },
        }];
        let mut derivs = Vec::new();

        // Accept: Broken Bond shape (targeted spell + controller hand land).
        let land_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["land"],
            "types_any": [],
            "zones": ["hand"]
        });
        let op = lower_put_card_from_hand_targeted(
            &ctx,
            &obj(json!({
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": land_query,
                "tapped": false
            })),
            &targets,
            &mut derivs,
        )
        .expect("targeted put land should lower");
        assert_eq!(
            op,
            Operation::SelectFromHand {
                instruction: HandSelection::PutLand,
            }
        );

        // Accept: tapped: true in V6.
        let op_tapped = lower_put_card_from_hand_targeted(
            &ctx,
            &obj(json!({
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": land_query,
                "tapped": true
            })),
            &targets,
            &mut derivs,
        )
        .expect("targeted put land tapped should lower in V6");
        assert_eq!(
            op_tapped,
            Operation::SelectFromHand {
                instruction: HandSelection::PutLandTapped,
            }
        );

        // Reject: tapped: true in V5.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx_v5,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": land_query,
                    "tapped": true
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Reject: non-land query (Stoneforge Mystic Equipment shape).
        let equip_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": ["equipment"],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["artifact"],
            "types_any": [],
            "zones": ["hand"]
        });
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": equip_query,
                    "tapped": false
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Reject: library_top with targets.
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "destination": "library_top",
                    "count": 1
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Reject: extra key.
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": land_query,
                    "tapped": false,
                    "extra": true
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Accept: damage triggers on battlefield in V6 (damage.dealt.self, damage.dealt, damage.received).
        for event in ["damage.dealt.self", "damage.dealt", "damage.received"] {
            let mut dmg_ab = spell_ability(false);
            dmg_ab.event = event.to_string();
            dmg_ab.active_zone = "battlefield".to_string();
            let mut dmg_ctx = LoweringContext::new(&rec, &prog, 6);
            dmg_ctx.current_ability = Some(&dmg_ab);
            let op = lower_put_card_from_hand_targeted(
                &dmg_ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": land_query,
                    "tapped": false
                })),
                &[],
                &mut derivs,
            )
            .expect("V6 battlefield damage trigger should lower put_card_from_hand");
            assert_eq!(
                op,
                Operation::SelectFromHand {
                    instruction: HandSelection::PutLand,
                }
            );

            // Reject in V5.
            dmg_ctx.schema_version = 5;
            assert!(
                lower_put_card_from_hand_targeted(
                    &dmg_ctx,
                    &obj(json!({
                        "op": "put_card_from_hand",
                        "player": "$controller",
                        "query": land_query,
                        "tapped": false
                    })),
                    &[],
                    &mut derivs,
                )
                .is_err()
            );

            // Reject off battlefield in V6.
            dmg_ctx.schema_version = 6;
            let mut dmg_ab_gy = dmg_ab.clone();
            dmg_ab_gy.active_zone = "graveyard".to_string();
            dmg_ctx.current_ability = Some(&dmg_ab_gy);
            assert!(
                lower_put_card_from_hand_targeted(
                    &dmg_ctx,
                    &obj(json!({
                        "op": "put_card_from_hand",
                        "player": "$controller",
                        "query": land_query,
                        "tapped": false
                    })),
                    &[],
                    &mut derivs,
                )
                .is_err()
            );
        }
    }

    #[test]
    fn kicked_conditional_general_accepts_and_rejects_adjacent() {
        let rec = test_record();
        let mut prog = test_program();
        prog.abilities.push(spell_ability(true));
        prog.abilities.push(kicker_cost_ability());
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .expect("verified source face")
            .for_instruction(0);
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..ObjectPredicate::default()
            },
        }];
        let mut derivs = Vec::new();

        // Accept: kicked branch at index 0 (no preceding bounce required).
        let lower_kicked_conditional_general = |ctx: &LoweringContext<'_>,
                                                map: &Map<String, Value>,
                                                targets: &[TargetRequirement],
                                                derivatives: &mut Vec<TokenDefinition>| {
            super::lower_kicked_conditional_general(
                ctx,
                map,
                targets,
                derivatives,
                |c, _ab| {
                    if c.program.abilities.iter().any(|a| {
                        a.handlers.iter().any(|h| h.get("kicker").is_some())
                    }) {
                        Ok(Some(np_card_program::artifacts::cost::CostSpec {
                            kicker: Some(np_card_program::artifacts::ManaCost { generic: 0, colored: [0; 6] }),
                            ..Default::default()
                        }))
                    } else {
                        Ok(None)
                    }
                },
                |_c, child, _t, _d| {
                    if child.get("op").and_then(Value::as_str) == Some("draw") {
                        Ok(Operation::Draw { amount: 1 })
                    } else {
                        Err(err("unexpected child in unit test"))
                    }
                },
            )
        };
        let op = lower_kicked_conditional_general(
            &ctx,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .expect("V6 kicked conditional should lower without preceding bounce");
        assert_eq!(
            op,
            Operation::Conditional {
                condition: EffectCondition::PaidKicker,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            }
        );

        // Reject: schema version 5.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(lower_kicked_conditional_general(
            &ctx_v5,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": [],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .is_err());

        // Reject: spell without declared kicker.
        let mut prog_no_kicker = test_program();
        prog_no_kicker.abilities.push(spell_ability(false));
        let ctx_no_kicker = LoweringContext::new(&rec, &prog_no_kicker, 6)
            .for_ability(&prog_no_kicker.abilities[0])
            .expect("verified source face")
            .for_instruction(0);
        assert!(lower_kicked_conditional_general(
            &ctx_no_kicker,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": [],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .is_err());

        // Reject: extra key in condition or multiple children.
        assert!(lower_kicked_conditional_general(
            &ctx,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1, "extra": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": [],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .is_err());
        assert!(
            lower_kicked_conditional_general(
                &ctx,
                &obj(json!({
                    "op": "apply_if_public_condition",
                    "schema_version": 2,
                    "player": "$controller",
                    "cast_fact": "$context.kicked",
                    "condition": { "kind": "kicked_cast", "schema_version": 1 },
                    "effects": [
                        { "op": "draw", "player": "$controller", "count": 1, "private": true },
                        { "op": "draw", "player": "$controller", "count": 1, "private": true }
                    ],
                    "mechanic_ids": [],
                    "prefix_mechanic_ids": []
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );
    }
}
