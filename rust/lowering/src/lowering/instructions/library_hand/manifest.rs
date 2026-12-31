//! Manifest and cloak opcode lowerers (CR 701.34/701.58/701.59).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation};
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};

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

fn reject_manifest_riders(map: &Map<String, Value>) -> LoweringResult<()> {
    if map.contains_key("manifest_attachment_version") {
        return Err(err(
            "manifest_card with `manifest_attachment_version` is outside the closed Operation::ManifestTop contract (CR 701.34/701.58)",
        ));
    }
    if map.contains_key("manifest_aura_version") {
        return Err(err(
            "manifest_card with `manifest_aura_version` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    if map.contains_key("manifest_result_counters") {
        return Err(err(
            "manifest_card with `manifest_result_counters` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    Ok(())
}

/// Strictly validate the closed controller `manifest_dread` carrier shape
/// (CR 701.58) before failing closed on the missing native runtime contract.
///
/// Enforces schema v6+, exact keys `["op", "mode", "player"]`,
/// `op` in `{"manifest_card", "manifest"}`, `mode == "dread"`,
/// `player == "$controller"`, zero targets, and no rider fields.
fn validate_manifest_dread_carrier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    reject_manifest_riders(map)?;
    if ctx.schema_version < 6 {
        return Err(err("manifest_dread requires schema version 6+"));
    }
    require_exact_keys("manifest_dread", map, &["op", "mode", "player"])?;
    if !matches!(str_field(map, "op"), Some("manifest_card" | "manifest")) {
        return Err(err(
            "manifest_dread requires `op: \"manifest_card\"` or `\"manifest\"`",
        ));
    }
    if str_field(map, "mode") != Some("dread") {
        return Err(err(
            "manifest_dread requires `mode: \"dread\"` (CR 701.58)",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("manifest_dread requires `player: \"$controller\"`"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "manifest_dread expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    Ok(())
}

/// Lower plain `manifest` / `manifest_card` (CR 701.34) into
/// [`Operation::ManifestTop`].
///
/// Admits schema v6+, `mode == "top"`, `player == "$controller"`, and no
/// targets. Validates `dread` strictly via [`lower_manifest_dread`] before
/// failing closed until native `Operation::ManifestDread`, private
/// `PendingInstruction`, and atomic face-down entry land. Keeps
/// `death_counter_count` and attachment/aura/counter riders failing closed.
pub(crate) fn lower_manifest(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    reject_manifest_riders(map)?;
    match str_field(map, "mode") {
        Some("dread") => return lower_manifest_dread(ctx, map, targets, derivatives),
        Some("death_counter_count") => {
            return Err(err(
                "manifest_card mode=\"death_counter_count\" is outside the closed Operation::ManifestTop contract (CR 701.34)",
            ));
        }
        Some("top") => {}
        _ => {
            return Err(err(
                "manifest requires `mode: \"top\"` for Operation::ManifestTop (CR 701.34)",
            ));
        }
    }
    if ctx.schema_version < 6 {
        return Err(err("manifest requires schema version 6+"));
    }
    require_exact_keys("manifest", map, &["op", "mode", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("manifest requires `player: \"$controller\"`"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "manifest expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    Ok(Operation::ManifestTop)
}

/// `manifest_dread` (CR 701.58) — validates the closed controller carrier
/// shape (schema v6+, exact keys, `player == "$controller"`, 0 targets, no
/// riders) and fails closed until native `Operation::ManifestDread`,
/// `PendingInstruction::ManifestDread` (private top-2 domain), and atomic
/// face-down entry commit exist in `rules-runtime`.
pub(crate) fn lower_manifest_dread(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    validate_manifest_dread_carrier(ctx, map, targets)?;
    Err(err(
        "manifest_dread (`manifest_card` mode=\"dread\") is outside the closed Operation::ManifestTop contract and requires native Operation::ManifestDread with PendingInstruction private top-2 choice and atomic face-down entry (CR 701.58)",
    ))
}

/// `cloak` (CR 701.59) — fails closed until a native `Operation::Cloak`
/// instruction variant exists.
pub(crate) fn lower_cloak(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "cloak instruction has no native Operation variant (requires face-down 2/2 with ward {2}, CR 701.59)",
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
            oracle_id: "card-manifest-test".to_string(),
            name: "Test Manifest Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{G}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Manifest Card".to_string(),
            type_line,
            mana_cost: Some("{2}{G}".to_string()),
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
            oracle_id: "card-manifest-test".to_string(),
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
    fn manifest_top_v6_accepts_closed_controller_shape() {
        let res = run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
            &[],
        );
        assert_eq!(res.unwrap(), Operation::ManifestTop);

        // Triggered ability carrier also accepts plain ManifestTop.
        let trig = run_handler(
            lower_manifest,
            6,
            "creature.dies.self",
            "battlefield",
            json!({ "op": "manifest", "mode": "top", "player": "$controller" }),
            &[],
        );
        assert_eq!(trig.unwrap(), Operation::ManifestTop);
    }

    #[test]
    fn manifest_dread_validates_v6_and_closed_carrier_before_fail_closed() {
        // Valid v6 controller dread carrier must NOT downgrade to Operation::ManifestTop;
        // it must fail closed citing Operation::ManifestDread and PendingInstruction.
        for effect in [
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            json!({ "op": "manifest", "mode": "dread", "player": "$controller" }),
        ] {
            let err_from_manifest =
                run_handler(lower_manifest, 6, "creature.dies.self", "battlefield", effect.clone(), &[])
                    .unwrap_err();
            let err_from_dread =
                run_handler(lower_manifest_dread, 6, "creature.dies.self", "battlefield", effect, &[])
                    .unwrap_err();
            for err in [err_from_manifest, err_from_dread] {
                assert!(
                    err.message.contains("Operation::ManifestDread"),
                    "expected Operation::ManifestDread refusal, got: {}",
                    err.message
                );
                assert!(
                    err.message.contains("PendingInstruction"),
                    "expected PendingInstruction privacy requirement, got: {}",
                    err.message
                );
            }
        }

        // Schema v5 gate fires BEFORE the missing-variant error.
        let v5_err = run_handler(
            lower_manifest,
            5,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            &[],
        )
        .unwrap_err();
        assert!(
            v5_err.message.contains("schema version 6+"),
            "expected v6 gate error, got: {}",
            v5_err.message
        );

        // Non-controller player must be rejected (no opponent library peek / hidden-info leak).
        for bad_player in [json!("$opponent"), json!("$target.0"), json!(null)] {
            let err = run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "dread", "player": bad_player }),
                &[],
            )
            .unwrap_err();
            assert!(
                err.message.contains("player: \"$controller\""),
                "expected controller gate error, got: {}",
                err.message
            );
        }

        // Extra fields (including static choose_index injection and count) must fail closed.
        for bad_effect in [
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "choose_index": 0 }),
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "count": 2 }),
        ] {
            let err = run_handler(lower_manifest, 6, "resolve", "stack", bad_effect, &[]).unwrap_err();
            assert!(
                err.message.contains("unexpected fields"),
                "expected exact-keys error, got: {}",
                err.message
            );
        }

        // Non-empty targets must be rejected.
        let target_err = run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            &[TargetRequirement::Creature],
        )
        .unwrap_err();
        assert!(
            target_err.message.contains("0 target requirements"),
            "expected 0-target error, got: {}",
            target_err.message
        );

        // Bare op without mode/player and wrong mode both fail closed on lower_manifest_dread.
        assert!(
            run_handler(
                lower_manifest_dread,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_dread" }),
                &[],
            )
            .unwrap_err()
            .message
            .contains("unexpected fields")
        );
        assert!(
            run_handler(
                lower_manifest_dread,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
                &[],
            )
            .unwrap_err()
            .message
            .contains("mode: \"dread\"")
        );
    }

    #[test]
    fn manifest_dread_riders_and_cloak_fail_closed() {
        for (effect, expected) in [
            (
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "manifest_attachment_version": 1 }),
                "manifest_attachment_version",
            ),
            (
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "manifest_aura_version": 1 }),
                "manifest_aura_version",
            ),
            (
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "manifest_result_counters": { "schema_version": 1, "count": 1 } }),
                "manifest_result_counters",
            ),
            (
                json!({ "op": "manifest_card", "mode": "death_counter_count", "player": "$controller", "count": "$context.death_counter_total" }),
                "death_counter_count",
            ),
        ] {
            let err = run_handler(lower_manifest, 6, "resolve", "stack", effect, &[]).unwrap_err();
            assert!(
                err.message.contains(expected),
                "expected `{expected}` error, got: {}",
                err.message
            );
        }

        let cloak_err = run_handler(
            lower_cloak,
            6,
            "resolve",
            "stack",
            json!({ "op": "cloak" }),
            &[],
        )
        .unwrap_err();
        assert!(cloak_err.message.contains("CR 701.59"));
    }
}
