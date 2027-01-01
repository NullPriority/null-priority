//! Goad opcode lowerer (CR 701.38 -> Operation::Goad).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::targets::is_creature_target_list;

/// Lower plain `goad` (CR 701.38) into [`Operation::Goad`].
///
/// Admits schema v6+, single creature target bound as `card: "$target.0"`,
/// with optional boolean `rest_of_game` (default `false`) and optional
/// `schema_version: 2`. Keeps `following_declaration_rule`,
/// `watched_combat_draw_version`, `attack_history_targets`, and `predicate`
/// riders failing closed.
pub(crate) fn lower_goad(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("following_declaration_rule") {
        return Err(err(
            "goad with `following_declaration_rule` is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if map.contains_key("watched_combat_draw_version") {
        return Err(err(
            "goad with `watched_combat_draw_version` is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if map.contains_key("attack_history_targets") {
        return Err(err(
            "goad with `attack_history_targets` is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if map.contains_key("predicate") {
        return Err(err(
            "predicate-scoped goad is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("goad requires schema version 6+"));
    }
    let allowed_keys = ["op", "card", "rest_of_game", "schema_version"];
    if !map.keys().all(|k| allowed_keys.contains(&k.as_str())) || !map.contains_key("card") {
        return Err(err(format!(
            "goad has unexpected fields: got {:?}, expected [\"op\", \"card\"] (with optional \"rest_of_game\", \"schema_version\": 2)",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }
    if let Some(sv) = map.get("schema_version") {
        if sv.as_u64() != Some(2) {
            return Err(err("goad optional `schema_version` must be integer 2"));
        }
    }
    let rest_of_game = match map.get("rest_of_game") {
        None => false,
        Some(value) => value
            .as_bool()
            .ok_or_else(|| err("goad field `rest_of_game` must be a boolean"))?,
    };
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("goad requires `card: \"$target.0\"`"));
    }
    if !is_creature_target_list(targets) {
        return Err(err("goad requires exactly 1 creature target requirement"));
    }
    Ok(Operation::Goad {
        target: 0,
        rest_of_game,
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

    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::state::Zone;
    use crate::lowering::instructions::library_hand::manifest::lower_manifest;
    use crate::lowering::instructions::permanent_state::detain::lower_detain;
    use crate::lowering::instructions::permanent_state::suspect::lower_suspect;

    #[test]
    fn lowers_goad_detain_suspect_manifest_top_plain_shapes() {
        assert_eq!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .expect("plain goad should lower"),
            Operation::Goad {
                target: 0,
                rest_of_game: false,
            }
        );

        assert_eq!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "rest_of_game": true }),
                &[TargetRequirement::Creature],
            )
            .expect("goad rest_of_game should lower"),
            Operation::Goad {
                target: 0,
                rest_of_game: true,
            }
        );

        assert_eq!(
            run_handler(
                lower_detain,
                6,
                "resolve",
                "stack",
                json!({ "op": "detain", "card": "$target.0" }),
                &[TargetRequirement::Planeswalker],
            )
            .expect("plain detain should lower"),
            Operation::Detain { target: 0 }
        );

        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .expect("plain suspect should lower"),
            Operation::Suspect { target: 0 }
        );

        assert_eq!(
            run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
                &[],
            )
            .expect("plain manifest top should lower"),
            Operation::ManifestTop
        );
    }

    #[test]
    fn lowers_goad_v2_detain_targets_and_suspect_targets_corpus_shapes() {
        // goad schema_version=2 (Alela, Karazikar, Grenzo, etc.)
        assert_eq!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "schema_version": 2 }),
                &[TargetRequirement::Creature],
            )
            .expect("goad schema_version=2 should lower"),
            Operation::Goad {
                target: 0,
                rest_of_game: false,
            }
        );

        // detain_permanents single & multi target (Lyev Skyknight, Archon of the Triumvirate)
        assert_eq!(
            run_handler(
                lower_detain,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
                &[TargetRequirement::Creature],
            )
            .expect("single detain_permanents should lower"),
            Operation::Detain { target: 0 }
        );
        assert_eq!(
            run_handler(
                lower_detain,
                6,
                "creature.attacks",
                "battlefield",
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
                &[TargetRequirement::Creature, TargetRequirement::Planeswalker],
            )
            .expect("multi detain_permanents should lower to Sequence"),
            Operation::Sequence {
                body: vec![
                    Operation::Detain { target: 0 },
                    Operation::Detain { target: 1 },
                ],
            }
        );

        // suspect_permanent cards="$targets" (Rune-Brand Juggler, Absolving Lammasu, J. Jonah Jameson)
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect_permanent", "cards": "$targets" }),
                &[TargetRequirement::Creature],
            )
            .expect("single suspect_permanent cards=$targets should lower"),
            Operation::Suspect { target: 0 }
        );
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect_permanent", "cards": "$targets" }),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .expect("multi suspect_permanent cards=$targets should lower to Sequence"),
            Operation::Sequence {
                body: vec![
                    Operation::Suspect { target: 0 },
                    Operation::Suspect { target: 1 },
                ],
            }
        );

        // suspect_permanent source / source_attachment / clear shapes (Wave 3)
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "suspect_permanent", "card": "$source.zone_object" }),
                &[],
            )
            .expect("suspect_permanent $source.zone_object should lower"),
            Operation::SuspectSource
        );
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "suspect_permanent",
                    "card": {
                        "kind": "source_attachment",
                        "relation": "enchanted_object",
                        "required_card_type": "creature",
                        "schema_version": 1
                    }
                }),
                &[],
            )
            .expect("suspect_permanent source_attachment should lower"),
            Operation::SuspectSourceAttachment
        );
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "suspect_permanent", "clear": "suspected_creatures" }),
                &[],
            )
            .expect("suspect_permanent clear suspected_creatures should lower"),
            Operation::ClearSuspected {
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            }
        );

        // Adjacent rejects
        assert!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "schema_version": 3 }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "cards": "$targets", "attack_history_targets": 1 }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_detain,
                6,
                "resolve",
                "stack",
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 2 }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_detain,
                6,
                "resolve",
                "stack",
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect_permanent", "cards": "$targets" }),
                &[TargetRequirement::Planeswalker],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect_permanent", "cards": "$targets" }),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn goad_detain_suspect_manifest_fail_closed_on_riders_schema_or_targets() {
        // Schema < 6
        assert!(
            run_handler(
                lower_goad,
                5,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_detain,
                5,
                "resolve",
                "stack",
                json!({ "op": "detain", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_suspect,
                5,
                "resolve",
                "stack",
                json!({ "op": "suspect", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_manifest,
                5,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
                &[],
            )
            .is_err()
        );

        // Wrong target shape
        assert!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0" }),
                &[TargetRequirement::Planeswalker],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_detain,
                6,
                "resolve",
                "stack",
                json!({ "op": "detain", "card": "$target.0" }),
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect", "card": "$target.0" }),
                &[TargetRequirement::Planeswalker],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // Non-bool rest_of_game & rider keys
        assert!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "rest_of_game": "yes" }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "watched_combat_draw_version": 1 }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_attachment_version": 1 }),
            &[],
        )
        .is_err());
        assert_eq!(
            run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_aura_version": 1 }),
                &[],
            )
            .unwrap(),
            _np_rules_native::game::artifacts::instruction::Operation::ManifestTopAttachSourceAsAura
        );
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_aura_version": 2 }),
            &[],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_result_counters": [] }),
            &[],
        )
        .is_err());
        assert!(
            run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$target.0" }),
                &[],
            )
            .is_err()
        );
    }
}
