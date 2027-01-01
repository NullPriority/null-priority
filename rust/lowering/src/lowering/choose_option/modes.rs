//! Strict marker classifiers for `choose_option`, `choose_objects`, and
//! unsupported modal/choice opcodes.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

pub(crate) fn missing_variant(surface: &str, missing: &str) -> LoweringResult<Operation> {
    Err(err(format!(
        "{surface} requires unimplemented runtime variant {missing}"
    )))
}

/// Wrapper around `crate::lowering::choose_option::lower_choose_option` that reports
/// exact missing runtime variants for known marker subsystems in Wave 7M.
pub(crate) fn lower_choose_option_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("venture") {
        return crate::lowering::choose_option::dungeon::lower_choose_option_venture(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    if map.contains_key("take_initiative") {
        return crate::lowering::choose_option::dungeon::lower_choose_option_take_initiative(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    if map.contains_key("target_keyword_removal_choice_version") {
        return missing_variant(
            "choose_option `target_keyword_removal_choice_version`",
            "Modifier::remove_keywords",
        );
    }
    if map.contains_key("chosen_card_type_target_protection_version") {
        return missing_variant(
            "choose_option `chosen_card_type_target_protection_version`",
            "Keyword::ProtectionFromCardType",
        );
    }
    if let Some(target_str) = str_field(map, "target") {
        if target_str != "$target.0" {
            return missing_variant(
                &format!("choose_option target `{target_str}`"),
                "Operation::ChooseOption target-group slot binding",
            );
        }
    }
    crate::lowering::choose_option::lower_choose_option(ctx, map, targets, derivatives)
}

/// Wrapper around `crate::lowering::choose_option::lower_controlled_return` that reports
/// exact missing runtime variants for known `choose_objects` marker subsystems.
pub(crate) fn lower_choose_objects_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("revealed_library_cast_by_mana_value")
        || str_field(map, "cast_snapshot") == Some("$context.hand_cast_reveal_snapshot")
    {
        return missing_variant(
            "choose_objects `revealed_library_cast_by_mana_value`",
            "Operation::RevealedLibraryCastByManaValue",
        );
    }
    if map.contains_key("cast_snapshot") || map.contains_key("ripple") {
        return missing_variant(
            "choose_objects `ripple`/`cast_snapshot`",
            "Operation::Ripple",
        );
    }
    if map.contains_key("returned_permanent_land_payment") {
        return missing_variant(
            "choose_objects `returned_permanent_land_payment`",
            "Operation::ChainOfVaporCopy",
        );
    }
    if map.contains_key("binding_id") || map.contains_key("linked_death_upkeep_return") {
        return missing_variant(
            "choose_objects `linked_death_upkeep_return`",
            "Operation::ChooseLinkedExiledReturn",
        );
    }
    if map.contains_key("empower_jace") {
        return missing_variant(
            "choose_objects `empower_jace`",
            "Operation::EmpowerPlaneswalkerToken",
        );
    }
    if map.contains_key("landfall_resolution_ordinal") {
        return super::lower_landfall_ordinal(ctx, map, targets, derivatives);
    }
    if map.contains_key("bounded_hand_cast") {
        // CR 608.2g requires casting during resolution. A permission that
        // survives the resolving instruction changes both timing and priority.
        return Err(err(
            "choose_objects `bounded_hand_cast` requires Operation::BoundedHandCast casting during resolution",
        ));
    }
    if map.contains_key("revealed_library_cast_by_mana_value") {
        return missing_variant(
            "choose_objects `revealed_library_cast_by_mana_value`",
            "Operation::RevealedLibraryCastByManaValue",
        );
    }
    if map.contains_key("affected_player_resolving_copy") {
        return missing_variant(
            "choose_objects `affected_player_resolving_copy`",
            "Operation::ChainOfSmogCopy",
        );
    }
    if map.contains_key("loyalty_removal_impulse_choice") {
        return missing_variant(
            "choose_objects `loyalty_removal_impulse_choice`",
            "Operation::LoyaltyRemovalImpulseChoice",
        );
    }
    if map.contains_key("choose_exiled_void_counter_card") {
        return missing_variant(
            "choose_objects `choose_exiled_void_counter_card`",
            "Operation::ChooseExiledVoidCounterCard",
        );
    }
    if map.contains_key("opponent_greatest_power_exile") {
        return missing_variant(
            "choose_objects `opponent_greatest_power_exile`",
            "Operation::OpponentGreatestPowerExile",
        );
    }
    if map.contains_key("opponent_greatest_power_destruction") {
        return missing_variant(
            "choose_objects `opponent_greatest_power_destruction`",
            "Operation::OpponentGreatestPowerDestruction",
        );
    }
    if map.contains_key("bounce_power_counters") {
        if ctx.schema_version < 6 || !targets.is_empty() || serde_json::json!({
            "op":"choose_objects", "bounce_power_counters_version":1,
            "bounce_power_counters":{"controller":"$controller","counter_name":"+1/+1",
                "exclude_source":true,"optional":true}
        }).as_object() != Some(map) {
            return Err(err("bounce-to-counters requires exactly another controlled creature"));
        }
        return Ok(Operation::BounceForPowerCounters);
    }
    if map.contains_key("spare_creature_or_planeswalker_before_destruction") {
        return super::lower_spared_permanent(ctx, map, targets);
    }
    if map.contains_key("controlled_creature_counter_choice") {
        return super::lower_controlled_counter_choice(ctx, map, targets);
    }
    if map.contains_key("saga_lore_reward_version") {
        return missing_variant(
            "choose_objects `saga_lore_reward_version`",
            "Operation::SagaLoreReward",
        );
    }
    if map.contains_key("enchanted_death_lesser_mv_hand") {
        return missing_variant(
            "choose_objects `enchanted_death_lesser_mv_hand`",
            "Operation::EnchantedDeathLesserMvHand",
        );
    }
    if map.contains_key("free_hand_spell_attack") {
        return missing_variant(
            "choose_objects `free_hand_spell_attack`",
            "Operation::FreeHandSpellAttack",
        );
    }
    if map.contains_key("owned_silver_exile_return") {
        return missing_variant(
            "choose_objects `owned_silver_exile_return`",
            "Operation::OwnedSilverExileReturn",
        );
    }
    if map.contains_key("owned_face_up_artifact_exile_return") {
        return missing_variant(
            "choose_objects `owned_face_up_artifact_exile_return`",
            "Operation::OwnedFaceUpArtifactExileReturn",
        );
    }
    crate::lowering::choose_option::lower_controlled_return(ctx, map, targets, derivatives)
}

/// Explicit fail-closed handler for unsupported Wave 7M opcodes with exact
/// missing runtime variant diagnostics.
pub(crate) fn lower_unsupported_modal_choice_opcode(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match str_field(map, "op") {
        Some("choose_creature_type") => crate::lowering::choose_option::designations::lower_choose_creature_type(
            ctx,
            map,
            targets,
            derivatives,
        ),
        Some("choose_target_basic_land_type") => {
            crate::lowering::instructions::modifiers_keywords::type_grants::lower_choose_target_basic_land_type(
                ctx,
                map,
                targets,
                derivatives,
            )
        }
        Some("choose_permanents_to_keep_by_type") => missing_variant(
            "choose_permanents_to_keep_by_type",
            "Operation::ChoosePermanentsToKeepByType",
        ),
        Some("retarget_stack_item") if ctx.schema_version >= 6
            && matches!(targets, [TargetRequirement::SingleTargetSpell])
            && map.len() == 3
            && str_field(map, "stack") == Some("$target.0")
            && map.get("mandatory_single_stack_target_change").and_then(Value::as_u64) == Some(1) =>
        {
            Ok(Operation::ChangeSingleSpellTarget)
        }
        Some("retarget_stack_item") => {
            missing_variant("retarget_stack_item", "Operation::RetargetStackItem")
        }
        Some("all_player_turn_rule")
            if map.get("schema_version").and_then(Value::as_u64) == Some(2) =>
        {
            let spell = ctx.current_ability.is_some_and(|ability| {
                ability.event == "resolve" && ability.active_zone == "stack"
                    && ability.trust_level == "trusted" && !ability.requires_arbiter
                    && ability.has_capability("rule.player.turn_controller_hexproof")
            });
            if ctx.schema_version < 6 || !spell || !targets.is_empty()
                || map.len() != 5
                || str_field(map, "player") != Some("$controller")
                || str_field(map, "source") != Some("$stack")
                || str_field(map, "rule") != Some("hexproof")
            {
                return Err(err("unsupported all_player_turn_rule controller hexproof envelope"));
            }
            Ok(Operation::ControllerHexproofUntilEndOfTurn)
        }
        Some("all_player_turn_rule") => {
            missing_variant("all_player_turn_rule", "Operation::ApplyAllPlayerTurnRule")
        }
        Some("public_planar_vote") => {
            missing_variant("public_planar_vote", "Operation::PublicPlanarVote")
        }
        Some("choose_control_recipient") => missing_variant(
            "choose_control_recipient",
            "Operation::ChooseControlRecipient",
        ),
        Some("choose_card_name") => {
            missing_variant("choose_card_name", "Operation::ChooseCardName")
        }
        other => Err(err(format!(
            "unsupported modal/choice instruction opcode {other:?}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::predicates::public_state_choice::lower_apply_if_public_condition_w7;
    use serde_json::json;


    fn make_ctx_data(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("w7:{event}:front:n1"),
            ability_id: format!("w7:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7-card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7-card-1".to_string(),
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

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be JSON object")
    }

    #[test]
    fn controller_hexproof_requires_exact_untargeted_spell_grant() {
        let value = json!({
            "op":"all_player_turn_rule", "player":"$controller", "source":"$stack",
            "rule":"hexproof", "schema_version":2
        });
        let caps = vec!["rule.player.turn_controller_hexproof"];
        let (record, program) = make_ctx_data("resolve", "stack", caps.clone());
        let lower = |ctx: &LoweringContext<'_>, payload: &Value, targets: &[TargetRequirement]| {
            lower_unsupported_modal_choice_opcode(ctx, as_map(payload), targets, &mut Vec::new())
        };
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap();
        assert_eq!(lower(&ctx, &value, &[]).unwrap(), Operation::ControllerHexproofUntilEndOfTurn);
        assert!(lower(&ctx, &value, &[TargetRequirement::Player]).is_err());
        for (field, replacement) in [
            ("rule", json!("no_life_loss")), ("source", json!("$source")),
            ("player", json!("$opponent")), ("schema_version", json!(1)),
            ("extra", json!(true)),
        ] {
            let mut changed = value.clone();
            changed[field] = replacement;
            assert!(lower(&ctx, &changed, &[]).is_err());
        }
        for (event, zone, version, caps) in [
            ("resolve", "stack", 5, caps.clone()),
            ("resolve", "stack", 6, vec![]),
            ("activate", "battlefield", 6, caps),
        ] {
            let (record, program) = make_ctx_data(event, zone, caps);
            let ctx = LoweringContext::new(&record, &program, version)
                .for_ability(&program.abilities[0]).unwrap();
            assert!(lower(&ctx, &value, &[]).is_err());
        }
    }

    #[test]
    fn mandatory_target_change_requires_exact_stack_binding() {
        let (record, program) = make_ctx_data("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap();
        let mut input = json!({"op":"retarget_stack_item","stack":"$target.0",
            "mandatory_single_stack_target_change":1});
        let lower = |v: &Value, targets: &[TargetRequirement]| {
            lower_unsupported_modal_choice_opcode(&ctx, as_map(v), targets, &mut vec![])
        };
        let targets = [TargetRequirement::SingleTargetSpell];
        assert!(matches!(lower(&input, &targets), Ok(Operation::ChangeSingleSpellTarget)));
        assert!(lower(&input, &[TargetRequirement::StackSpell { exclude_self: false, predicate: None }]).is_err());
        input["stack"] = json!("$target.1");
        assert!(lower(&input, &targets).is_err());
        input["stack"] = json!("$target.0");
        input["optional"] = json!(true);
        assert!(lower(&input, &targets).is_err());
    }

    #[test]
    fn classifiers_fail_closed_with_exact_missing_variants() {
        let (record, program) = make_ctx_data("upkeep", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        for (payload, expected_substr) in [
            (
                json!({"op": "choose_option", "venture": {}}),
                "venture",
            ),
            (
                json!({"op": "choose_option", "take_initiative": {}}),
                "take_initiative",
            ),
            (
                json!({"op": "choose_option", "target_keyword_removal_choice_version": 1}),
                "remove_keywords",
            ),
            (
                json!({"op": "choose_option", "chosen_card_type_target_protection_version": 1}),
                "ProtectionFromCardType",
            ),
            (
                json!({"op": "choose_option", "target": "$target_group.clause_0.0"}),
                "target-group",
            ),
        ] {
            let msg = lower_choose_option_w7(&ctx, as_map(&payload), &[], &mut derivatives)
                .unwrap_err()
                .message;
            assert!(msg.contains(expected_substr), "got {msg}");
        }

        for (payload, expected_substr) in [
            (
                json!({"op": "choose_objects", "cast_snapshot": "$context.ripple_cast_snapshot"}),
                "Ripple",
            ),
            (
                json!({
                    "op": "choose_objects", "player": "$controller",
                    "cast_snapshot": "$context.hand_cast_reveal_snapshot",
                    "revealed_library_cast_by_mana_value": 1
                }),
                "RevealedLibraryCastByManaValue",
            ),
            (
                json!({"op": "choose_objects", "returned_permanent_land_payment": 1}),
                "ChainOfVaporCopy",
            ),
            (
                json!({"op": "choose_objects", "binding_id": "x"}),
                "ChooseLinkedExiledReturn",
            ),
            (
                json!({"op": "choose_objects", "player": "$controller", "empower_jace": {}}),
                "EmpowerPlaneswalkerToken",
            ),
            (
                json!({"op": "choose_objects", "player": "$controller", "bounded_hand_cast": {}}),
                "BoundedHandCast",
            ),
            (
                json!({
                    "op": "choose_objects",
                    "player": "$controller",
                    "bounded_hand_cast": {
                        "schema_version": 1,
                        "mana_value_limit": {"schema_version": 1, "maximum": 3}
                    }
                }),
                "casting during resolution",
            ),
            (
                json!({"op": "choose_objects", "player": "$controller", "revealed_library_cast_by_mana_value": 2}),
                "RevealedLibraryCastByManaValue",
            ),
            (
                json!({"op": "choose_objects", "landfall_resolution_ordinal": 1}),
                "LandfallOrdinal",
            ),
        ] {
            let msg = lower_choose_objects_w7(&ctx, as_map(&payload), &[], &mut derivatives)
                .unwrap_err()
                .message;
            assert!(msg.contains(expected_substr), "got {msg}");
        }

        for opcode in [
            "choose_creature_type",
            "choose_target_basic_land_type",
            "choose_permanents_to_keep_by_type",
            "retarget_stack_item",
            "all_player_turn_rule",
            "public_planar_vote",
            "choose_control_recipient",
            "choose_card_name",
        ] {
            let payload = json!({"op": opcode});
            assert!(
                lower_unsupported_modal_choice_opcode(
                    &ctx,
                    as_map(&payload),
                    &[],
                    &mut derivatives
                )
                .is_err()
            );
        }

        for payload in [
            json!({"op": "apply_if_public_condition", "target_binding": "x"}),
            json!({"op": "apply_if_public_condition", "condition_target": "$target.0"}),
        ] {
            assert!(
                lower_apply_if_public_condition_w7(&ctx, as_map(&payload), &[], &mut derivatives)
                    .is_err()
            );
        }
    }
}
