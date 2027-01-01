//! Creature power damage lowerers (creature_power_damage, ight, ite).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, PowerDamageParticipantRef};
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::targets::is_creature_target_list;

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

/// Standalone `fight` opcode — fails closed (canonical corpus uses
/// `creature_power_damage` with `kind: "fight"`).
pub(crate) fn lower_fight(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "standalone `fight` opcode is unsupported; use `creature_power_damage` with `kind: \"fight\"`",
    ))
}

/// Standalone `bite` opcode — fails closed (canonical corpus uses
/// `creature_power_damage` with `kind: \"bite\"`; riders `source_lki`,
/// `recipient_is_original_source`, and `power_multiplier` are also unlowered).
pub(crate) fn lower_bite(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "standalone `bite` opcode is unsupported; use `creature_power_damage` with `kind: \"bite\"`",
    ))
}

/// Lower solo `creature_power_damage` (`source: "$source"`, `target: "$target.0"`)
/// into [`Operation::CreaturePowerDamageBy`].
///
/// Corpus audit (`corpus_enriched_jsonl`): 43 solo shapes share exact 6-key form
/// `{"op": "creature_power_damage", "kind": "fight"|"bite", "source": "$source",
/// "source_lki": "$context.creature_power_damage_source_lki", "target": "$target.0",
/// "target_must_be_creature": true|false}`:
/// - 21 `fight` (`target_must_be_creature: true`) -> `CreatureDamageMode::Fight`
/// - 13 `bite` (`target_must_be_creature: true`) -> `CreatureDamageMode::OneSided`
/// - 9 `bite` (`target_must_be_creature: false`) -> `CreatureDamageMode::OneSided`
///
/// Requires schema v6+ and exactly 1 target requirement (creature when
/// `target_must_be_creature` is `true`, battlefield object or a verified any-target activation when `false`).
/// Extra riders (`power_multiplier`, `recipient_is_original_source`,
/// `skip_combat_assignment_this_turn`, etc.) fail closed.
pub(crate) fn lower_creature_power_damage_solo(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "solo creature_power_damage requires schema version 6+",
        ));
    }
    require_exact_keys(
        "creature_power_damage",
        map,
        &[
            "op",
            "kind",
            "source",
            "source_lki",
            "target",
            "target_must_be_creature",
        ],
    )?;
    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "solo creature_power_damage requires `source: \"$source\"`",
        ));
    }
    if str_field(map, "target") != Some("$target.0") {
        return Err(err(
            "solo creature_power_damage requires `target: \"$target.0\"`",
        ));
    }
    let lki_ok = match map.get("source_lki") {
        Some(Value::Null) => true,
        Some(Value::String(s)) => s == "$context.creature_power_damage_source_lki",
        _ => false,
    };
    if !lki_ok {
        return Err(err(
            "solo creature_power_damage `source_lki` must be null or \"$context.creature_power_damage_source_lki\"",
        ));
    }
    let target_must_be_creature = map
        .get("target_must_be_creature")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            err("solo creature_power_damage `target_must_be_creature` must be a boolean")
        })?;
    let mode = match str_field(map, "kind") {
        Some("fight") => {
            if !target_must_be_creature {
                return Err(err(
                    "solo fight creature_power_damage requires `target_must_be_creature: true`",
                ));
            }
            CreatureDamageMode::Fight
        }
        Some("bite") => CreatureDamageMode::OneSided,
        other => {
            return Err(err(format!(
                "solo creature_power_damage unsupported `kind`: {other:?}"
            )));
        }
    };
    if target_must_be_creature {
        if !is_creature_target_list(targets) {
            return Err(err(
                "solo creature_power_damage requires exactly 1 creature target requirement",
            ));
        }
    } else if matches!(targets, [TargetRequirement::AnyTarget]) {
        if map["source_lki"].as_str() != Some("$context.creature_power_damage_source_lki")
            || ctx.current_ability.is_none_or(|ab| {
                ab.event != "activate" || ab.active_zone != "battlefield"
            })
            || ![
                "damage.amount.positive",
                "damage.creature_power.fixed_interaction",
                "damage.result.multitype_permanent",
                "damage.result.player_life",
                "target.revalidate_resolution",
            ]
            .iter()
            .all(|cap| ctx.has_capability(cap))
        {
            return Err(err(
                "any-target power damage requires a battlefield activation with source LKI and damage capabilities",
            ));
        }
    } else if targets.len() != 1 || !targets[0].is_battlefield_object() {
        return Err(err(
            "solo bite creature_power_damage with `target_must_be_creature: false` requires exactly 1 permanent target requirement",
        ));
    }
    Ok(Operation::CreaturePowerDamageBy {
        source: PowerDamageParticipantRef::Source,
        recipient: PowerDamageParticipantRef::Target { slot: 0 },
        mode,
    })
}

#[cfg(test)]
mod tests {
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

    #[test]
    fn lower_creature_power_damage_solo_fight_and_bite_v6() {
        let fight = run_handler(
            lower_creature_power_damage_solo,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "creature_power_damage",
                "kind": "fight",
                "source": "$source",
                "source_lki": "$context.creature_power_damage_source_lki",
                "target": "$target.0",
                "target_must_be_creature": true
            }),
            &[TargetRequirement::Creature],
        )
        .expect("solo fight should lower on v6");
        assert_eq!(
            fight,
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::Fight,
            }
        );

        let bite_creature = run_handler(
            lower_creature_power_damage_solo,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "creature_power_damage",
                "kind": "bite",
                "source": "$source",
                "source_lki": "$context.creature_power_damage_source_lki",
                "target": "$target.0",
                "target_must_be_creature": true
            }),
            &[TargetRequirement::Creature],
        )
        .expect("solo bite creature-only should lower on v6");
        assert_eq!(
            bite_creature,
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }
        );

        let bite_any = run_handler(
            lower_creature_power_damage_solo,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "creature_power_damage",
                "kind": "bite",
                "source": "$source",
                "source_lki": null,
                "target": "$target.0",
                "target_must_be_creature": false
            }),
            &[TargetRequirement::Planeswalker],
        )
        .expect("solo bite non-creature permanent should lower on v6");
        assert_eq!(
            bite_any,
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }
        );
    }

    #[test]
    fn any_target_power_damage_requires_activation_lki_and_player_capability() {
        let effect = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$source",
            "source_lki": "$context.creature_power_damage_source_lki",
            "target": "$target.0",
            "target_must_be_creature": false
        });
        let (record, mut program) = make_ctx_data("activate", "battlefield", vec![effect.clone()]);
        program.abilities[0].capability_dependencies = vec![
            "damage.amount.positive".into(),
            "damage.creature_power.fixed_interaction".into(),
            "damage.result.multitype_permanent".into(),
            "target.revalidate_resolution".into(),
            "damage.result.player_life".into(),
        ];
        let lower = |program: &CardProgram, effect: &Value| {
            let base = LoweringContext::new(&record, program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_creature_power_damage_solo(
                &ctx,
                effect.as_object().unwrap(),
                &[TargetRequirement::AnyTarget],
                &mut Vec::new(),
            )
        };
        assert_eq!(
            lower(&program, &effect).unwrap(),
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }
        );
        let mut missing_lki = effect.clone();
        missing_lki["source_lki"] = Value::Null;
        assert!(lower(&program, &missing_lki).is_err());
        program.abilities[0].event = "permanent.enter.self".into();
        assert!(lower(&program, &effect).is_err());
        program.abilities[0].event = "activate".into();
        program.abilities[0].capability_dependencies.pop();
        assert!(lower(&program, &effect).is_err());
    }

    #[test]
    fn lower_creature_power_damage_solo_rejects_bad_schema_and_riders() {
        assert!(
            run_handler(
                lower_creature_power_damage_solo,
                5,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "creature_power_damage",
                    "kind": "fight",
                    "source": "$source",
                    "source_lki": "$context.creature_power_damage_source_lki",
                    "target": "$target.0",
                    "target_must_be_creature": true
                }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_creature_power_damage_solo,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "creature_power_damage",
                    "kind": "fight",
                    "source": "$source",
                    "source_lki": "$context.creature_power_damage_source_lki",
                    "target": "$target.0",
                    "target_must_be_creature": false
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_creature_power_damage_solo,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "creature_power_damage",
                    "kind": "bite",
                    "source": "$source",
                    "source_lki": "$context.creature_power_damage_source_lki",
                    "target": "$target.0",
                    "target_must_be_creature": true,
                    "power_multiplier": 2
                }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }
}
