//! Explore opcode lowerer (explore -> Operation::Library(LibraryInstruction::Explore)).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{LibraryInstruction, TokenDefinition};

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::targets::is_creature_target_list;

const EXPLORE_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.dies.self", "battlefield"),
];

const EXPLORE_V6_DAMAGE_EVENTS: &[(&str, &str)] = &[
    ("damage.dealt.self", "battlefield"),
    ("damage.dealt", "battlefield"),
];

fn require_event_zone_in(
    ctx: &LoweringContext<'_>,
    allowed: &[(&str, &str)],
) -> LoweringResult<()> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("instruction requires a current ability context"))?;
    let pair = (ability.event.as_str(), ability.active_zone.as_str());
    if allowed.contains(&pair) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            pair.0, pair.1
        )))
    }
}

/// Lower `explore` into [`Operation::Library`] with [`LibraryInstruction::Explore`].
///
/// Extends the `instructions::lower_explore` contract to also admit the dominant
/// mined corpus binding `card: "$source.zone_object"` (22/23 blocked findings,
/// 15 directly blocked by the closed binding check on `permanent.enter.self`).
pub(crate) fn lower_explore(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("explore requires schema version 4+"));
    }
    if ctx.schema_version >= 6 {
        if require_event_zone_in(ctx, EXPLORE_EVENTS).is_err() {
            require_event_zone_in(ctx, EXPLORE_V6_DAMAGE_EVENTS)?;
        }
    } else {
        require_event_zone_in(ctx, EXPLORE_EVENTS)?;
    }

    if map.contains_key("entry_explore_subject") {
        return Err(err(
            "explore with `entry_explore_subject` (`$context.card`) is not yet representable on LibraryInstruction::Explore",
        ));
    }

    if exact_keys(map, &["op", "player", "card"]) {
        let player = str_field(map, "player");
        let card = str_field(map, "card");
        if player == Some("$source.controller")
            && matches!(card, Some("$source") | Some("$source.zone_object"))
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            });
        }
        if player == Some("$target.controller.0")
            && card == Some("$target.0")
            && is_creature_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            });
        }
    }

    Err(err(
        "explore shape or target binding is outside the closed LibraryInstruction::Explore contract",
    ))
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
    fn lowers_explore_source_and_zone_object_and_target() {
        for card in ["$source", "$source.zone_object"] {
            let op = run_handler(
                lower_explore,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "explore",
                    "player": "$source.controller",
                    "card": card,
                }),
                &[],
            )
            .unwrap_or_else(|e| panic!("explore with card={card} should lower: {e}"));
            assert_eq!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::Explore { target: None },
                }
            );
        }

        let targeted = run_handler(
            lower_explore,
            6,
            "resolve",
            "stack",
            json!({
                "op": "explore",
                "player": "$target.controller.0",
                "card": "$target.0",
            }),
            &[TargetRequirement::Creature],
        )
        .expect("targeted explore should lower");
        assert_eq!(
            targeted,
            Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            }
        );
    }

    #[test]
    fn lowers_explore_on_damage_dealt_events() {
        for event in ["damage.dealt.self", "damage.dealt"] {
            let op = run_handler(
                lower_explore,
                6,
                event,
                "battlefield",
                json!({
                    "op": "explore",
                    "player": "$source.controller",
                    "card": "$source.zone_object",
                }),
                &[],
            )
            .unwrap_or_else(|e| panic!("explore on {event}/battlefield should lower: {e}"));
            assert_eq!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::Explore { target: None },
                }
            );
        }
    }

    #[test]
    fn lowers_self_explore_with_ability_targets_deadeye_tracker_shape() {
        let op = run_handler(
            lower_explore,
            6,
            "activate",
            "battlefield",
            json!({
                "op": "explore",
                "player": "$source.controller",
                "card": "$source",
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .expect("self-explore should lower even when earlier clauses declare targets");
        assert_eq!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            }
        );
    }

    #[test]
    fn explore_fails_closed_on_entry_explore_subject() {
        let err = run_handler(
            lower_explore,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "explore",
                "player": "$controller",
                "card": "$context.card",
                "entry_explore_subject": 1,
            }),
            &[],
        )
        .unwrap_err();
        assert!(err.message.contains("entry_explore_subject"));
    }
}
