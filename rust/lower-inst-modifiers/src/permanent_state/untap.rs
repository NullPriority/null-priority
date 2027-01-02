//! Untap-targets opcode lowerer (untap_targets -> Operation::UntapTarget).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

/// Announced X is a single group, including at X=0. Never expand it into
/// a sequence of independently resolving taps, or infer X from the survivors.
fn exact_announced_untap(schema: &Value, effect: &Value) -> bool {
    use serde_json::json;
    (schema == &json!({
        "categories":["permanent"], "zones":["battlefield"], "types_any":["land"],
        "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"}
    }) || schema == &json!({
        "categories":["permanent"], "zones":["battlefield"],
        "types_any":["artifact"], "types_none":["creature"],
        "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"}
    })) && effect == &json!({
        "op":"untap_targets", "cards":"$targets", "announced_target_count":true,
        "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
    })
}

const ANNOUNCED_UNTAP_CAPABILITIES: &[&str] = &[
    "activation.mana_cost.announced_x",
    "permanent.untap.effect",
    "quantity_expression.declared_effect_amount",
    "resolution.effect.fixed_homogeneous_target_set",
    "target.cardinality.mana_announced_x",
    "target.permanent.characteristic_predicate",
    "target.revalidate_resolution",
];

pub fn lower_announced_tap_state(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let invalid = || err("announced tap state requires one exact X permanent group and activation");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let schema = ability.target_schema.as_ref().ok_or_else(invalid)?;
    let [group] = groups else { return Err(invalid()) };
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || ctx.current_instruction_index != Some(0)
        || ctx.instruction_child_depth != 0
        || !(exact_announced_untap(schema, effect)
            && ANNOUNCED_UNTAP_CAPABILITIES.iter().all(|cap| {
                ctx.has_capability(cap)
                    || (*cap == "target.permanent.characteristic_predicate"
                        && schema["types_any"] == serde_json::json!(["land"]))
            })
            || (hooks.has_loyalty_x)(ability)
                && ANNOUNCED_UNTAP_CAPABILITIES[1..].iter().all(|cap|
                    *cap == "target.permanent.characteristic_predicate" || ctx.has_capability(cap))
                && schema == &serde_json::json!({
                    "categories":["permanent"],"zones":["battlefield"],"types_any":["artifact"],
                    "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"}
                })
                && effect == &serde_json::json!({
                    "op":"untap_targets","cards":"$targets","announced_target_count":true,
                    "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
                }))
        || np_lower_targets::targets::lower_target_group(ctx, schema)? != *group
        || !targets.is_empty()
        || !group.requirement.is_battlefield_object()
        || group != &TargetGroup::new(
            TargetGroupId(0), group.requirement.clone(),
            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
        )
    {
        return Err(invalid());
    }
    Ok(Operation::SetAnnouncedTargetsTapped { tapped: false })
}

fn is_permanent_untap_target(target: &TargetRequirement) -> bool {
    target.is_battlefield_object()
}

/// Lower closed `untap_targets` (`{"op": "untap_targets", "cards": "$targets",
/// "maximum_targets": N}`) into [`Operation::UntapTarget`] (1 slot) or
/// [`Operation::Sequence`] of [`Operation::UntapTarget`] (2..=N slots).
///
/// Corpus audit (wave 6): 20/21 blocked `untap_targets` findings share this
/// exact 3-key shape; `grouped_controller_tap_state_version` (Teferi, Who Slows
/// the Sunset) fails closed.
pub fn lower_untap_targets(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("grouped_controller_tap_state_version") {
        return Err(err(
            "untap_targets with `grouped_controller_tap_state_version` is outside the closed Operation::UntapTarget contract",
        ));
    }
    require_exact_keys("untap_targets", map, &["op", "cards", "maximum_targets"])?;
    if str_field(map, "cards") != Some("$targets") {
        return Err(err("untap_targets requires `cards: \"$targets\"`"));
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .filter(|&n| n >= 1)
        .ok_or_else(|| err("untap_targets requires positive integer `maximum_targets`"))?;
    let max_usize = usize::try_from(max_targets)
        .map_err(|_| err("untap_targets `maximum_targets` overflows usize"))?;
    if targets.is_empty() || targets.len() > max_usize {
        return Err(err(format!(
            "untap_targets target count {} is outside 1..={max_usize}",
            targets.len()
        )));
    }
    if targets.len() > usize::from(u8::MAX) {
        return Err(err("untap_targets target count exceeds u8 slot range"));
    }
    if !targets.iter().all(is_permanent_untap_target) {
        return Err(err(
            "untap_targets requires permanent target requirements only",
        ));
    }
    if targets.len() == 1 {
        return Ok(Operation::UntapTarget { target: 0 });
    }
    let body = (0..targets.len() as u8)
        .map(|slot| Operation::UntapTarget { target: slot })
        .collect();
    Ok(Operation::Sequence { body })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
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
            oracle_id: "card-w9".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{W}".to_string()),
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
            oracle_id: "card-w9".to_string(),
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

    type Handler = fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>;

    fn run_handler(
        handler: Handler,
        schema_version: u16,
        event: &str,
        zone: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn untap_exact_x_lands_needs_its_own_declared_domain() {
        let schema = json!({
            "categories":["permanent"],"zones":["battlefield"],"types_any":["land"],
            "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"}
        });
        let effect = json!({
            "op":"untap_targets","cards":"$targets","announced_target_count":true,
            "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        });
        let (record, mut program) = make_ctx_data("activate", "battlefield", vec![effect.clone()]);
        program.abilities[0].target_schema = Some(schema.clone());
        program.abilities[0].capability_dependencies = ANNOUNCED_UNTAP_CAPABILITIES.iter()
            .filter(|cap| **cap != "target.permanent.characteristic_predicate")
            .map(|cap| cap.to_string()).collect();
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let mut groups = np_lower_targets::targets::lower_target_groups(&ctx, &schema).unwrap();
        assert_eq!(lower_announced_tap_state(&ctx, &effect, &[], &groups, &crate::test_hooks()).unwrap(),
            Operation::SetAnnouncedTargetsTapped { tapped: false });
        groups[0].requirement = TargetRequirement::Creature;
        assert!(lower_announced_tap_state(&ctx, &effect, &[], &groups, &crate::test_hooks()).is_err());
        let mut wrong = schema.clone();
        wrong["types_any"] = json!(["creature"]);
        assert!(!exact_announced_untap(&wrong, &effect));
    }

    #[test]
    fn announced_tap_state_needs_exact_x_and_preserves_direction() {
        let schema = json!({
            "categories":["permanent"],"zones":["battlefield"],
            "types_any":["artifact"], "types_none":["creature"],
            "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"}
        });
        let mut effect = json!({
            "op":"untap_targets","cards":"$targets","announced_target_count":true,
            "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        });
        let (record, mut program) = make_ctx_data("activate", "battlefield", vec![effect.clone()]);
        program.abilities[0].target_schema = Some(schema.clone());
        program.abilities[0].capability_dependencies = ANNOUNCED_UNTAP_CAPABILITIES
            .iter().map(|s| s.to_string()).collect();
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let groups = np_lower_targets::targets::lower_target_groups(&ctx, &schema).unwrap();
        assert_eq!(lower_announced_tap_state(&ctx, &effect, &[], &groups, &crate::test_hooks()).unwrap(),
            Operation::SetAnnouncedTargetsTapped { tapped: false });
        assert!(lower_announced_tap_state(&ctx, &effect, &[], &[], &crate::test_hooks()).is_err());
        program.abilities[0].capability_dependencies.pop();
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_announced_tap_state(&ctx, &effect, &[], &groups, &crate::test_hooks()).is_err());
        let mut up_to = schema.clone();
        up_to["count_parameter"]["selection"] = json!("up_to");
        assert!(!exact_announced_untap(&up_to, &effect));
        effect["op"] = json!("tap_targets");
        assert!(!exact_announced_untap(&schema, &effect));
        effect["op"] = json!("untap_targets");
        effect["maximum_targets"]["coefficient"] = json!(2);
        assert!(!exact_announced_untap(&schema, &effect));
        effect["maximum_targets"]["coefficient"] = json!(1);
        effect["prohibit_next_untap"] = json!(true);
        assert!(!exact_announced_untap(&schema, &effect));
    }

    #[test]
    fn lowers_untap_targets_single_and_sequence_and_fails_closed() {
        let single = run_handler(
            lower_untap_targets,
            6,
            "resolve",
            "stack",
            json!({
                "op": "untap_targets",
                "cards": "$targets",
                "maximum_targets": 1,
            }),
            &[TargetRequirement::Creature],
        )
        .expect("single untap_targets should lower to UntapTarget");
        assert_eq!(single, Operation::UntapTarget { target: 0 });

        let multi = run_handler(
            lower_untap_targets,
            6,
            "activate",
            "battlefield",
            json!({
                "op": "untap_targets",
                "cards": "$targets",
                "maximum_targets": 4,
            }),
            &[TargetRequirement::Creature, TargetRequirement::Planeswalker],
        )
        .expect("multi untap_targets should lower to Sequence of UntapTarget");
        assert_eq!(
            multi,
            Operation::Sequence {
                body: vec![
                    Operation::UntapTarget { target: 0 },
                    Operation::UntapTarget { target: 1 },
                ],
            }
        );

        assert!(
            run_handler(
                lower_untap_targets,
                6,
                "activate",
                "battlefield",
                json!({
                    "op": "untap_targets",
                    "grouped_controller_tap_state_version": 1,
                }),
                &[],
            )
            .unwrap_err()
            .message
            .contains("grouped_controller_tap_state_version")
        );

        assert!(
            run_handler(
                lower_untap_targets,
                6,
                "resolve",
                "stack",
                json!({
                    "op": "untap_targets",
                    "cards": "$targets",
                    "maximum_targets": 1,
                }),
                &[TargetRequirement::Player],
            )
            .is_err()
        );

        assert!(
            run_handler(
                lower_untap_targets,
                6,
                "resolve",
                "stack",
                json!({
                    "op": "untap_targets",
                    "cards": "$targets",
                    "maximum_targets": 1,
                }),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .is_err()
        );
    }
}
