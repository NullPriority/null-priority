//! Fail-closed combat-step and remove-from-combat opcode lowerers.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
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

/// `remove_from_combat` (CR 506.4) — fails closed until a native
/// `Operation::RemoveFromCombat` variant exists.
pub(crate) fn lower_remove_from_combat(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("untap") {
        return Err(err(
            "remove_from_combat with `untap` rider has no native Operation variant (CR 506.4)",
        ));
    }
    Err(err(
        "remove_from_combat has no native Operation variant (CR 506.4)",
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

    use crate::lowering::instructions::damage_life::creature_power::{lower_bite, lower_fight};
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
                "manifest_dread_mode",
                lower_manifest,
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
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
                "remove_from_combat",
                lower_remove_from_combat,
                json!({ "op": "remove_from_combat", "card": "$target.0" }),
            ),
            (
                "remove_from_combat_untap",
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
}
