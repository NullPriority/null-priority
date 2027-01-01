//! Fail-closed combat-step and remove-from-combat opcode lowerers.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RemoveFromCombatSubject};
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// `extra_combat` — fails closed until a native `Operation::ExtraCombat`
/// variant exists.
pub(crate) fn lower_extra_combat(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "extra_combat has no native Operation variant (only `Operation::ExtraTurn` exists)",
    ))
}

/// `untap_and_extra_combat` — fails closed until a native
/// `Operation::ExtraCombat` variant exists.
pub(crate) fn lower_untap_and_extra_combat(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "untap_and_extra_combat has no native Operation variant (extra combat scheduling is unrepresented)",
    ))
}

pub(crate) fn lower_become_blocked(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>,
    targets: &[TargetRequirement], _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let activated = ctx.current_ability.is_some_and(|ability| {
        ability.event == "activate" && ability.active_zone == "battlefield"
            && ability.has_capability("activation.condition.fixed_public_state")
            && ability.cost_schema.as_ref().and_then(|cost| cost.get("text")).and_then(Value::as_str) == Some("{T}")
            && matches!(ability.handlers.as_slice(), [catalog] if catalog["ability"]["activation_conditions"]
                == serde_json::json!([{"condition":{"amount":1,"counter_name":null,
                    "fact":"current_combat_after_blockers","fact_parameter":null,"kind":"public_fact_at_least",
                    "predicate":null,"quantity":null,"schema_version":4},"kind":"fixed_public_state","schema_version":2}]))
    });
    if ctx.schema_version < 6 || (!crate::lowering::context::is_spell_source(ctx) && !activated)
        || !ctx.has_capability("combat.declaration.typed_components")
        || !ctx.has_capability("target.revalidate_resolution")
        || targets.len() != 1
        || ctx.current_ability.and_then(|ab| ab.target_schema.as_ref()) != Some(&serde_json::json!({
            "zones":["battlefield"], "categories":["permanent"], "types_any":["creature"],
            "count":1, "combat_state":"unblocked_attacking"
        }))
        || serde_json::json!({"op":"resolve_fixed_object_action", "object":"$target.0",
            "schema_version":4, "action":"become_blocked"}).as_object() != Some(map)
    {
        return Err(err("unrepresented fixed object action or unblocked attacker binding"));
    }
    Ok(Operation::BecomeBlocked { target: 0 })
}

/// Lower `remove_from_combat` (CR 506.4) into `Operation::RemoveFromCombat`.
///
/// Supported shapes:
/// - `{ "op": "remove_from_combat", "card": "$target.0" }` (Labyrinth of Skophos, Hollowhenge Spirit)
/// - `{ "op": "remove_from_combat", "card": "$target.0", "untap": "before" }`
/// - `{ "op": "remove_from_combat", "card": "$target.0", "untap": "after" }`
/// - `{ "op": "remove_from_combat", "card": "$event.permanent_object", "untap": "before" }`
///   on `creature.becomes_blocked` triggers (Gustcloak cycle)
///
/// An activated post-removal untap stays bound to the original target occurrence.
pub(crate) fn lower_remove_from_combat(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("remove_from_combat requires schema version 6+"));
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "op" | "card" | "untap") {
            return Err(err(format!(
                "remove_from_combat has unsupported field `{key}`"
            )));
        }
    }
    let card = map
        .get("card")
        .and_then(Value::as_str)
        .ok_or_else(|| err("remove_from_combat requires a string `card` field"))?;
    let subject = match card {
        "$target.0" => {
            if targets.is_empty() {
                return Err(err(
                    "remove_from_combat targeting `$target.0` requires a declared target",
                ));
            }
            RemoveFromCombatSubject::Target { slot: 0 }
        }
        "$event.permanent_object" => {
            let is_becomes_blocked = ctx
                .current_ability
                .is_some_and(|ability| ability.event == "creature.becomes_blocked");
            if !is_becomes_blocked {
                return Err(err(
                    "remove_from_combat on `$event.permanent_object` requires a `creature.becomes_blocked` trigger",
                ));
            }
            RemoveFromCombatSubject::EventBlockedAttacker
        }
        other => {
            return Err(err(format!(
                "remove_from_combat has unsupported `card` binding `{other}`"
            )));
        }
    };
    let (untap_before, untap_after) = match map.get("untap") {
        None => (false, false),
        Some(Value::String(order)) if order == "before" => (true, false),
        Some(Value::String(order)) if order == "after"
            && targets.len() == 1 && matches!(subject, RemoveFromCombatSubject::Target { slot: 0 })
            && ctx.current_ability.is_some_and(|ab| ab.event == "activate" && ab.active_zone == "battlefield")
            => (false, true),
        _ => return Err(err("unsupported remove_from_combat untap order or subject")),
    };
    Ok(Operation::RemoveFromCombat { subject, untap_before, untap_after })
}

#[cfg(test)]
mod tests {
    #[test]
    fn activated_becomes_blocked_requires_the_exact_after_blockers_gate() {
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
        use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
        use _np_rules_native::game::artifacts::object_predicate::CombatStateFilter;
        use _np_rules_native::game::state::Zone;
        use serde_json::json;
        let mut ability = AbilityIR {
            event: "activate".into(), active_zone: "battlefield".into(),
            cost_schema: Some(json!({"text":"{T}"})),
            target_schema: Some(json!({"categories":["permanent"],"combat_state":"unblocked_attacking","count":1,"types_any":["creature"],"zones":["battlefield"]})),
            handlers: vec![json!({"ability":{"activation_conditions":[{"condition":{"amount":1,"counter_name":null,"fact":"current_combat_after_blockers","fact_parameter":null,"kind":"public_fact_at_least","predicate":null,"quantity":null,"schema_version":4},"kind":"fixed_public_state","schema_version":2}]}})],
            capability_dependencies: ["activation.condition.fixed_public_state","combat.declaration.typed_components","target.revalidate_resolution","trigger.event.normalized_public_action"].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let operation = json!({"action":"become_blocked","object":"$target.0","op":"resolve_fixed_object_action","schema_version":4});
        let targets = [TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            combat_state: Some(CombatStateFilter::UnblockedAttacking), ..Default::default()
        }}];
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_become_blocked(&ctx, operation.as_object().unwrap(), &targets, &mut vec![])
        };
        assert_eq!(lower(&ability).unwrap(), Operation::BecomeBlocked { target: 0 });
        ability.handlers[0]["ability"]["activation_conditions"][0]["condition"]["amount"] = json!(0);
        assert!(lower(&ability).is_err());
    }

    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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

    use crate::lowering::instructions::damage_life::{lower_bite, lower_fight};
    use crate::lowering::instructions::library_hand::manifest::{
        lower_cloak, lower_manifest, lower_manifest_dread,
    };
    use crate::lowering::instructions::permanent_state::detain::lower_detain;
    use crate::lowering::instructions::permanent_state::goad::lower_goad;
    use crate::lowering::instructions::permanent_state::suspect::lower_suspect;

    #[test]
    fn unrepresented_combat_and_keyword_ops_fail_closed() {
        let cases: &[(&str, Handler, Value)] = &[
            ("fight", lower_fight, json!({ "op": "fight" })),
            ("bite", lower_bite, json!({ "op": "bite" })),
            (
                "goad_untargeted",
                lower_goad,
                json!({ "op": "goad", "card": "$target.0" }),
            ),
            (
                "goad_rule",
                lower_goad,
                json!({
                    "op": "goad",
                    "predicate": {},
                    "following_declaration_rule": { "restriction": "cant_block" }
                }),
            ),
            (
                "detain",
                lower_detain,
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
            ),
            (
                "detain_mv",
                lower_detain,
                json!({ "op": "detain_permanents", "maximum_mana_value": 4, "schema_version": 1 }),
            ),
            (
                "manifest_death_counter",
                lower_manifest,
                json!({ "op": "manifest_card", "mode": "death_counter_count", "player": "$controller" }),
            ),
            (
                "manifest_dread",
                lower_manifest_dread,
                json!({ "op": "manifest_dread" }),
            ),
            ("cloak", lower_cloak, json!({ "op": "cloak" })),
            (
                "extra_combat",
                lower_extra_combat,
                json!({ "op": "extra_combat" }),
            ),
            (
                "untap_and_extra_combat",
                lower_untap_and_extra_combat,
                json!({ "op": "untap_and_extra_combat" }),
            ),
            (
                "remove_from_combat_untap_after",
                lower_remove_from_combat,
                json!({ "op": "remove_from_combat", "card": "$target.0", "untap": "after" }),
            ),
            (
                "suspect",
                lower_suspect,
                json!({ "op": "suspect_permanent", "cards": "$target_group.clause_1" }),
            ),
            (
                "suspect_clear_unknown",
                lower_suspect,
                json!({ "op": "suspect_permanent", "clear": "suspected_artifacts" }),
            ),
            (
                "suspect_clear_targeted",
                lower_suspect,
                json!({ "op": "suspect_permanent", "clear": "suspected_creatures", "extra": true }),
            ),
            (
                "suspect_source_attachment_wrong_relation",
                lower_suspect,
                json!({
                    "op": "suspect_permanent",
                    "card": {
                        "kind": "source_attachment",
                        "relation": "equipped_object",
                        "required_card_type": "creature",
                        "schema_version": 1
                    }
                }),
            ),
            (
                "suspect_source_attachment_wrong_version",
                lower_suspect,
                json!({
                    "op": "suspect_permanent",
                    "card": {
                        "kind": "source_attachment",
                        "relation": "enchanted_object",
                        "required_card_type": "creature",
                        "schema_version": 2
                    }
                }),
            ),
        ];

        for (label, handler, effect) in cases {
            let res = run_handler(*handler, 6, "resolve", "stack", effect.clone(), &[]);
            assert!(res.is_err(), "{label} should fail closed");
        }
    }

    #[test]
    fn remove_from_combat_lowers_supported_shapes_and_fails_closed() {
        let targets = [TargetRequirement::Object {
            predicate: Default::default(),
        }];

        let target_plain = run_handler(
            lower_remove_from_combat,
            6,
            "activate",
            "battlefield",
            json!({ "op": "remove_from_combat", "card": "$target.0" }),
            &targets,
        )
        .unwrap();
        assert_eq!(
            target_plain,
            Operation::RemoveFromCombat {
                subject: RemoveFromCombatSubject::Target { slot: 0 },
                untap_before: false,
                untap_after: false,
            }
        );

        let target_untap_before = run_handler(
            lower_remove_from_combat,
            6,
            "activate",
            "battlefield",
            json!({ "op": "remove_from_combat", "card": "$target.0", "untap": "before" }),
            &targets,
        )
        .unwrap();
        assert_eq!(
            target_untap_before,
            Operation::RemoveFromCombat {
                subject: RemoveFromCombatSubject::Target { slot: 0 },
                untap_before: true,
                untap_after: false,
            }
        );

        let gustcloak = run_handler(
            lower_remove_from_combat,
            6,
            "creature.becomes_blocked",
            "battlefield",
            json!({
                "op": "remove_from_combat",
                "card": "$event.permanent_object",
                "untap": "before"
            }),
            &[],
        )
        .unwrap();
        assert_eq!(
            gustcloak,
            Operation::RemoveFromCombat {
                subject: RemoveFromCombatSubject::EventBlockedAttacker,
                untap_before: true,
                untap_after: false,
            }
        );

        let after = run_handler(
            lower_remove_from_combat,6,"activate","battlefield",
            json!({"op":"remove_from_combat","card":"$target.0","untap":"after"}),&targets,
        ).unwrap();
        assert!(matches!(after, Operation::RemoveFromCombat { untap_after:true, untap_before:false, .. }));
        assert!(run_handler(lower_remove_from_combat,6,"creature.becomes_blocked","battlefield",
            json!({"op":"remove_from_combat","card":"$event.permanent_object","untap":"after"}),&[]).is_err());
        // Missing target fails closed.
        assert!(
            run_handler(
                lower_remove_from_combat,
                6,
                "activate",
                "battlefield",
                json!({ "op": "remove_from_combat", "card": "$target.0" }),
                &[],
            )
            .is_err()
        );
        // Event binding on wrong trigger event fails closed.
        assert!(
            run_handler(
                lower_remove_from_combat,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "remove_from_combat",
                    "card": "$event.permanent_object",
                    "untap": "before"
                }),
                &[],
            )
            .is_err()
        );
        // Unknown field fails closed.
        assert!(
            run_handler(
                lower_remove_from_combat,
                6,
                "activate",
                "battlefield",
                json!({ "op": "remove_from_combat", "card": "$target.0", "extra": true }),
                &targets,
            )
            .is_err()
        );
        // Schema < 6 fails closed.
        assert!(
            run_handler(
                lower_remove_from_combat,
                5,
                "activate",
                "battlefield",
                json!({ "op": "remove_from_combat", "card": "$target.0" }),
                &targets,
            )
            .is_err()
        );
    }
}
