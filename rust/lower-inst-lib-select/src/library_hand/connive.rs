//! Connive opcode lowerer (CR 701.47 -> Operation::Connive).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{ConniveCardRef, ConnivePlayerRef, Operation};
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use np_lower_targets::targets::is_permanent_target_list;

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

/// Lower `connive` (CR 701.47) into [`Operation::Connive`].
///
/// Admits schema v6+ with exact shape
/// `{"op": "connive", "card": ..., "player": ..., "spec": {"count": N, "schema_version": 1}}`
/// where `N` is a positive `u32` and `(card, player)` is either:
/// - `("$source", "$source.connive_controller")`, or
/// - `("$target.0", "$target.current_controller.0")` with 1 permanent target.
pub fn lower_equipped_combat_connive(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_trigger: crate::LowerTriggerFn,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::AbilityKind;
    use np_card_program::event_spec::Timing;
    let invalid = || err("Equipped combat connive must use the exact wearer and committed damage");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !targets.is_empty() || ability.effects.len() != 1
        || !["attachment.reference.current_or_lki", "hand.connive.fixed_count",
            "quantity_expression.scalar_effect_amount", "trigger.event.normalized_damage"]
            .iter().all(|capability| ctx.has_capability(capability))
        || !matches!(lower_trigger(ctx, ability)?,
            Some(AbilityKind::Triggered { event }) if matches!(event.subscriptions(), [sub]
                if sub.timing == Timing::EquippedCombatDamageToPlayer))
        || serde_json::json!({
            "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                      "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},
            "card":"$event.source_object","controller":"$controller","equipped_combat_damage_connive_x_version":1,
            "op":"equipped_combat_damage_connive_x"
        }).as_object() != Some(map)
    {
        return Err(invalid());
    }
    Ok(Operation::Connive {
        card: ConniveCardRef::EquippedCombatDealer,
        player: ConnivePlayerRef::SourceConniveController,
        count: 1,
    })
}

pub fn lower_first_surveil_damage_and_life(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_library_action_trigger: fn(u16, &np_lowering_input::input::AbilityIR) -> LoweringResult<np_card_program::artifacts::AbilityKind>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{AbilityKind, RecipientRef, quantity::AmountExpr,
        recipient::DamageBatch};
    use np_card_program::event_spec::{LibraryTiming, Timing};
    let invalid = || err("First surveil damage and life requires the exact resolving controller occurrence");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.instruction_child_depth != 0 || ctx.current_mode.is_some() || !targets.is_empty()
        || !ctx.has_capability("trigger.surveil.first_each_turn_drain_opponents")
        || !matches!(lower_library_action_trigger(ctx.schema_version, ability)?,
            AbilityKind::Triggered { event } if matches!(event.subscriptions(), [sub]
                if matches!(sub.timing, Timing::Library { action: LibraryTiming::FirstSurveilPlayer, .. })))
        || ability.effects.len() != 1
        || serde_json::json!({"damage":1,"life":1,"op":"p2_b2_07_whispering_snitch_first_surveil_drain",
            "p2_b2_07_version":1}).as_object() != Some(map)
    {
        return Err(invalid());
    }
    Ok(Operation::Sequence { body: vec![
        Operation::DamageBatch { batch: DamageBatch {
            amount: AmountExpr::Fixed(1), recipients: vec![RecipientRef::Opponents],
        }},
        Operation::GainLife { amount: 1 },
    ]})
}

pub fn lower_connive(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("connive requires schema version 6+"));
    }
    require_exact_keys("connive", map, &["op", "card", "player", "spec"])?;
    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("connive field `spec` must be an object"))?;
    require_exact_keys("connive.spec", spec, &["count", "schema_version"])?;
    if spec.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(err("connive `spec.schema_version` must be integer 1"));
    }
    let count_u64 = spec
        .get("count")
        .and_then(Value::as_u64)
        .filter(|&n| n >= 1)
        .ok_or_else(|| err("connive `spec.count` must be a positive integer"))?;
    let count = u32::try_from(count_u64)
        .map_err(|_| err("connive `spec.count` overflows u32"))?;
    match (str_field(map, "card"), str_field(map, "player")) {
        (Some("$source"), Some("$source.connive_controller")) => Ok(Operation::Connive {
            card: ConniveCardRef::Source,
            player: ConnivePlayerRef::SourceConniveController,
            count,
        }),
        (Some("$target.0"), Some("$target.current_controller.0")) => {
            if !is_permanent_target_list(targets) {
                return Err(err(
                    "targeted connive requires exactly 1 permanent target requirement",
                ));
            }
            Ok(Operation::Connive {
                card: ConniveCardRef::Target { slot: 0 },
                player: ConnivePlayerRef::TargetCurrentController { slot: 0 },
                count,
            })
        }
        (card, player) => Err(err(format!(
            "connive unsupported (card, player) binding ({card:?}, {player:?})"
        ))),
    }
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
    fn lowers_connive_source_and_targeted_and_rejects_invalid_shapes() {
        let source_op = run_handler(
            lower_connive,
            6,
            "resolve",
            "stack",
            json!({
                "op": "connive",
                "card": "$source",
                "player": "$source.connive_controller",
                "spec": { "count": 1, "schema_version": 1 }
            }),
            &[],
        )
        .expect("source connive should lower");
        assert_eq!(
            source_op,
            Operation::Connive {
                card: ConniveCardRef::Source,
                player: ConnivePlayerRef::SourceConniveController,
                count: 1,
            }
        );

        let target_op = run_handler(
            lower_connive,
            6,
            "resolve",
            "stack",
            json!({
                "op": "connive",
                "card": "$target.0",
                "player": "$target.current_controller.0",
                "spec": { "count": 1, "schema_version": 1 }
            }),
            &[TargetRequirement::Creature],
        )
        .expect("targeted connive should lower");
        assert_eq!(
            target_op,
            Operation::Connive {
                card: ConniveCardRef::Target { slot: 0 },
                player: ConnivePlayerRef::TargetCurrentController { slot: 0 },
                count: 1,
            }
        );

        assert!(
            run_handler(
                lower_connive,
                5,
                "resolve",
                "stack",
                json!({
                    "op": "connive",
                    "card": "$source",
                    "player": "$source.connive_controller",
                    "spec": { "count": 1, "schema_version": 1 }
                }),
                &[],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_connive,
                6,
                "resolve",
                "stack",
                json!({
                    "op": "connive",
                    "card": "$target.0",
                    "player": "$target.current_controller.0",
                    "spec": { "count": 1, "schema_version": 1 }
                }),
                &[],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_connive,
                6,
                "resolve",
                "stack",
                json!({
                    "op": "connive",
                    "card": "$source",
                    "player": "$source.connive_controller",
                    "spec": { "count": 0, "schema_version": 1 }
                }),
                &[],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_connive,
                6,
                "resolve",
                "stack",
                json!({
                    "op": "connive",
                    "card": "$source",
                    "player": "$target.current_controller.0",
                    "spec": { "count": 1, "schema_version": 1 }
                }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_connive,
                6,
                "resolve",
                "stack",
                json!({
                    "op": "connive",
                    "card": "$source",
                    "player": "$source.connive_controller",
                    "spec": { "count": 1, "schema_version": 2 }
                }),
                &[],
            )
            .is_err()
        );
    }
}
