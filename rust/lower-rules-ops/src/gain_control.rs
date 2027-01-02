//! Lowerer for the native `gain_control` effect instruction (Wave 4 / schema-v6).
//!
//! Covers the closed permanent-control contract (`card: "$target.0"`,
//! `controller: "$controller"`, `source: "$source"`):
//! - **Phase 4a** (5 keys, `source_bound: false`):
//!   - `"until_end_of_turn"` -> [`Duration::UntilEndOfTurn`]
//!   - `"zone_object"` -> [`Duration::ZoneObject`]
//! - **Phase 4b** (6 keys with `duration_source: "$source.zone_object"`, `source_bound: true`):
//!   - `"until_source_control_changes"` -> [`Duration::UntilSourceControlChanges`]
//!   - `"until_source_leaves"` -> [`Duration::UntilSourceLeaves`]
//!   - `"until_source_control_changes_or_untaps"` -> [`Duration::UntilSourceControlChangesOrUntaps`]
//!   - `"until_source_leaves_or_untaps"` -> [`Duration::UntilSourceLeavesOrUntaps`]
//!
//! Deferred families (`stack_spell_control`, `artifact_mana_tap_control`,
//! `source_upkeep_handoff`, and related keys) fail closed with explicit diagnostics.

pub mod transfer_life;

pub mod transfer;

pub mod gain_control_set;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::layer_spec::Duration;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};

const KEYS_PHASE_4A: &[&str] = &["op", "card", "controller", "duration", "source"];
const KEYS_PHASE_4B: &[&str] = &[
    "op",
    "card",
    "controller",
    "duration",
    "duration_source",
    "source",
];

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k)) {
        Ok(())
    } else {
        Err(err(format!(
            "gain_control has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("gain_control missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("gain_control field `{key}` must be a string")))
}

fn reject_deferred_families(map: &Map<String, Value>) -> LoweringResult<()> {
    if map.contains_key("stack_spell_control")
        || map.contains_key("original_stack_coin_step")
        || map.contains_key("stack")
    {
        return Err(err(
            "gain_control stack spell control (`stack_spell_control`) is not supported yet",
        ));
    }
    if map.contains_key("artifact_mana_tap_control") {
        return Err(err(
            "gain_control artifact mana tap control (`artifact_mana_tap_control`) is not supported yet",
        ));
    }
    if map.contains_key("source_upkeep_handoff")
        || map.contains_key("expected_transform_count")
        || map.contains_key("recipient")
    {
        return Err(err(
            "gain_control source upkeep handoff (`source_upkeep_handoff`) is not supported yet",
        ));
    }
    Ok(())
}

pub fn implicit_tap_or_control_target(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
    matches_printed_legacy_activation: crate::MatchesPrintedLegacyActivationFn<'_>,
    printed_activation_line: crate::PrintedActivationLineFn<'_>,
) -> bool {
    let raw = serde_json::json!({
        "op":"crown_of_empires_tap_or_steal", "player":"$controller", "version":1,
    });
    matches_printed_legacy_activation(ctx, ability, &raw,
        "activated.tap_creature_or_gain_control_with_named_artifacts")
        && named_artifact_pair(printed_activation_line(ctx, ability)).is_some()
}

fn named_artifact_pair(line: Option<&str>) -> Option<(&str, &str)> {
    let clause = line?.strip_prefix(
        "{3}, {T}: Tap target creature. Gain control of that creature instead if you control artifacts named ")?
        .strip_suffix('.')?;
    let (first, second) = clause.split_once(" and ")?;
    (!first.is_empty() && !second.is_empty() && first.trim() == first && second.trim() == second
        && !first.eq_ignore_ascii_case(second)).then_some((first, second))
}

pub fn lower_tap_or_control_activation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    matches_printed_legacy_activation: crate::MatchesPrintedLegacyActivationFn<'_>,
    printed_activation_line: crate::PrintedActivationLineFn<'_>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use np_card_program::artifacts::instruction_path::EffectCondition;
    use np_card_program::artifacts::quantity::{PublicCondition, QueryDomain, QueryQuantity, QueryReduction};
    use np_game_types::object::Zone;
    let invalid = || err("tap or control needs its exact paying activation and two printed artifact names");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let (first, second) = named_artifact_pair(printed_activation_line(ctx, ability)).ok_or_else(invalid)?;
    if !implicit_tap_or_control_target(
        ctx,
        ability,
        matches_printed_legacy_activation,
        printed_activation_line,
    ) || ability.effects[0].as_object() != Some(map)
        || targets != [TargetRequirement::Creature] || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
    {
        return Err(invalid());
    }
    let exists = |name: &str| PublicCondition::QuantityAtLeast {
        subject: np_card_program::artifacts::quantity::ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact], literal_name: Some(name.to_owned()),
                ..ObjectPredicate::default()
            },
        },
        minimum: 1,
    };
    let condition = EffectCondition::PublicCondition(PublicCondition::All {
        conditions: vec![exists(first), exists(second)],
    });
    Ok(Operation::Conditional {
        condition,
        then_body: vec![Operation::GainControl { target: 0, duration: Duration::ZoneObject, source_bound: false }],
        else_body: vec![Operation::TapTarget { target: 0 }],
    })
}

/// Lower a `gain_control` effect JSON node into [`Operation::GainControl`].
pub fn lower_gain_control(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("gain_control requires schema-v6"));
    }

    reject_deferred_families(map)?;

    if targets.len() != 1 {
        return Err(err(format!(
            "gain_control requires exactly 1 target requirement, got {}",
            targets.len()
        )));
    }

    let duration_str = req_str(map, "duration")?;
    let (duration, source_bound) = match duration_str {
        "until_end_of_turn" => (Duration::UntilEndOfTurn, false),
        "zone_object" => (Duration::ZoneObject, false),
        "until_source_control_changes" => (Duration::UntilSourceControlChanges, true),
        "until_source_leaves" => (Duration::UntilSourceLeaves, true),
        "until_source_control_changes_or_untaps" => {
            (Duration::UntilSourceControlChangesOrUntaps, true)
        }
        "until_source_leaves_or_untaps" => (Duration::UntilSourceLeavesOrUntaps, true),
        other => {
            return Err(err(format!("gain_control unsupported duration `{other}`")));
        }
    };

    if source_bound {
        require_exact_keys(map, KEYS_PHASE_4B)?;
        let duration_source = req_str(map, "duration_source")?;
        if duration_source != "$source.zone_object" {
            return Err(err(format!(
                "gain_control `duration_source` must be \"$source.zone_object\", got `{duration_source}`"
            )));
        }
    } else {
        require_exact_keys(map, KEYS_PHASE_4A)?;
    }

    let card = req_str(map, "card")?;
    if card != "$target.0" {
        return Err(err(format!(
            "gain_control `card` must be \"$target.0\", got `{card}`"
        )));
    }

    let controller = req_str(map, "controller")?;
    if controller != "$controller" {
        return Err(err(format!(
            "gain_control `controller` must be \"$controller\", got `{controller}`"
        )));
    }

    let source = req_str(map, "source")?;
    if source != "$source" {
        return Err(err(format!(
            "gain_control `source` must be \"$source\", got `{source}`"
        )));
    }

    debug_assert_eq!(source_bound, duration.source_bound());

    Ok(Operation::GainControl {
        target: 0,
        duration,
        source_bound,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{R}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = np_lowering_input::input::FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{R}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn lower(
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data("resolve", "stack", vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        lower_gain_control(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn lowers_phase_4a_durations() {
        let targets = [TargetRequirement::Creature];
        for (raw, expected) in [
            ("until_end_of_turn", Duration::UntilEndOfTurn),
            ("zone_object", Duration::ZoneObject),
        ] {
            let op = lower(
                6,
                json!({
                    "op": "gain_control",
                    "card": "$target.0",
                    "controller": "$controller",
                    "duration": raw,
                    "source": "$source",
                }),
                &targets,
            )
            .unwrap_or_else(|e| panic!("duration {raw} should lower: {e}"));
            assert_eq!(
                op,
                Operation::GainControl {
                    target: 0,
                    duration: expected,
                    source_bound: false,
                }
            );
        }
    }

    #[test]
    fn lowers_phase_4b_source_bound_durations() {
        let targets = [TargetRequirement::Creature];
        for (raw, expected) in [
            (
                "until_source_control_changes",
                Duration::UntilSourceControlChanges,
            ),
            ("until_source_leaves", Duration::UntilSourceLeaves),
            (
                "until_source_control_changes_or_untaps",
                Duration::UntilSourceControlChangesOrUntaps,
            ),
            (
                "until_source_leaves_or_untaps",
                Duration::UntilSourceLeavesOrUntaps,
            ),
        ] {
            let op = lower(
                6,
                json!({
                    "op": "gain_control",
                    "card": "$target.0",
                    "controller": "$controller",
                    "duration": raw,
                    "duration_source": "$source.zone_object",
                    "source": "$source",
                }),
                &targets,
            )
            .unwrap_or_else(|e| panic!("duration {raw} should lower: {e}"));
            assert_eq!(
                op,
                Operation::GainControl {
                    target: 0,
                    duration: expected,
                    source_bound: true,
                }
            );
        }
    }

    #[test]
    fn rejects_schema_below_v6() {
        let err = lower(
            5,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "source": "$source",
            }),
            &[TargetRequirement::Creature],
        )
        .unwrap_err();
        assert!(err.message.contains("schema-v6"), "got: {}", err.message);
    }

    #[test]
    fn rejects_deferred_families() {
        let targets = [TargetRequirement::Creature];

        let stack_err = lower(
            6,
            json!({
                "op": "gain_control",
                "controller": "$controller",
                "stack": "$target.0",
                "stack_spell_control": true,
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            stack_err.message.contains("stack_spell_control"),
            "got: {}",
            stack_err.message
        );

        let coin_err = lower(
            6,
            json!({
                "op": "gain_control",
                "controller": "$controller",
                "original_stack_coin_step": "flip",
                "stack": "$target.0",
                "stack_spell_control": true,
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            coin_err.message.contains("stack_spell_control"),
            "got: {}",
            coin_err.message
        );

        let nabber_err = lower(
            6,
            json!({
                "op": "gain_control",
                "artifact_mana_tap_control": true,
                "controller": "$controller",
                "duration": "until_end_of_next_turn",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            nabber_err.message.contains("artifact_mana_tap_control"),
            "got: {}",
            nabber_err.message
        );

        let slicer_err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$source.zone_object",
                "expected_transform_count": 0,
                "recipient": "$opponent",
                "source_upkeep_handoff": true,
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            slicer_err.message.contains("source_upkeep_handoff"),
            "got: {}",
            slicer_err.message
        );
    }

    #[test]
    fn rejects_invalid_duration_and_key_shapes() {
        let targets = [TargetRequirement::Creature];

        // Unknown duration
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "until_end_of_next_turn",
                "source": "$source",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(err.message.contains("duration"), "got: {}", err.message);

        // Missing duration_source on Phase 4b duration
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "until_source_leaves",
                "source": "$source",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            err.message.contains("unexpected fields"),
            "got: {}",
            err.message
        );

        // Extra duration_source on Phase 4a duration
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "zone_object",
                "duration_source": "$source.zone_object",
                "source": "$source",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            err.message.contains("unexpected fields"),
            "got: {}",
            err.message
        );

        // Non-$source.zone_object duration_source
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "until_source_leaves",
                "duration_source": "$target.0",
                "source": "$source",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(
            err.message.contains("duration_source"),
            "got: {}",
            err.message
        );

        // Non-$target.0 card
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target_group.clause_0.0",
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "source": "$source",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(err.message.contains("card"), "got: {}", err.message);

        // Non-$controller controller
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$owner",
                "duration": "until_end_of_turn",
                "source": "$source",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(err.message.contains("controller"), "got: {}", err.message);

        // Non-$source source
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "source": "$target.0",
            }),
            &targets,
        )
        .unwrap_err();
        assert!(err.message.contains("source"), "got: {}", err.message);

        // Wrong target count
        let err = lower(
            6,
            json!({
                "op": "gain_control",
                "card": "$target.0",
                "controller": "$controller",
                "duration": "until_end_of_turn",
                "source": "$source",
            }),
            &[],
        )
        .unwrap_err();
        assert!(err.message.contains("1 target"), "got: {}", err.message);
    }
}
