//! Closed lowering for `permission.action.opening-hand-reveal.v1`
//! (CR 103.6b, 603.7a, 603.7g).
//!
//! Lowers the opening-hand reveal envelope shared by:
//! - *Chancellor of the Forge* (`first_upkeep`)
//! - *Chancellor of the Tangle* (`your_first_main`)
//! - *Chancellor of the Dross* (`first_upkeep`)
//! - *Devourer of Destiny* (`first_upkeep`)
//! - *Sphinx of Foresight* (`your_first_upkeep`)

use std::collections::BTreeSet;

use np_card_program::artifacts::{Operation, TokenDefinition};
use np_card_program::permission_spec::opening_hand_reveal::{
    CAP_OPENING_HAND_REVEAL, HANDLER_OPENING_HAND_REVEAL, OpeningRevealTiming,
};
use serde_json::Value;

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use crate::BatchHooks;

const EVENT_ACTION_PERMISSION: &str = "action.permission";
const HANDLER_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "permission",
    "requires_complete_card_program",
    "scheduled_result",
    "schema_version",
];
const SCHEDULED_RESULT_KEYS: &[&str] = &["effects", "mechanics", "schema_version", "timing"];

fn has_exact_keys(value: &Value, expected: &[&str]) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

/// Lower a `permission.action.opening-hand-reveal.v1` ability envelope into its
/// closed [`OpeningRevealTiming`] and lowered scheduled-trigger `Vec<Operation>`,
/// registering any derived token definitions into `derivatives`.
///
/// Returns `Ok(None)` for unrelated `action.permission` handlers.
pub fn lower_opening_hand_reveal(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &BatchHooks,
) -> LoweringResult<Option<(OpeningRevealTiming, Vec<Operation>)>> {
    if ability.event != EVENT_ACTION_PERMISSION || ability.handlers.len() != 1 {
        return Ok(None);
    }
    let handler = &ability.handlers[0];
    if handler.get("handler_id").and_then(Value::as_str) != Some(HANDLER_OPENING_HAND_REVEAL) {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "opening-hand reveal requires schema-v6",
        ));
    }
    if ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
    {
        return Err(LoweringError::native(
            "opening-hand reveal requires a static hand action.permission shell with no extra operands",
        ));
    }
    if !ability.has_capability(CAP_OPENING_HAND_REVEAL) {
        return Err(LoweringError::native(
            "opening-hand reveal requires capability game.opening_hand.reveal_scheduled",
        ));
    }
    if !has_exact_keys(handler, HANDLER_KEYS)
        || handler["schema_version"].as_u64() != Some(1)
        || handler["event"].as_str() != Some(EVENT_ACTION_PERMISSION)
        || handler["handler_id"].as_str() != Some(HANDLER_OPENING_HAND_REVEAL)
        || handler["permission"].as_str() != Some("opening_hand_reveal")
        || handler["requires_complete_card_program"].as_bool() != Some(true)
    {
        return Err(LoweringError::native(
            "opening-hand reveal requires a closed v1 action.permission carrier",
        ));
    }
    let scheduled = &handler["scheduled_result"];
    if !has_exact_keys(scheduled, SCHEDULED_RESULT_KEYS)
        || scheduled["schema_version"].as_u64() != Some(1)
    {
        return Err(LoweringError::native(
            "opening-hand reveal scheduled_result fields do not match closed v1 contract",
        ));
    }
    let Some(timing_str) = scheduled["timing"].as_str() else {
        return Err(LoweringError::native(
            "opening-hand reveal timing must be a string",
        ));
    };
    let Some(timing) = OpeningRevealTiming::from_wire(timing_str) else {
        return Err(LoweringError::native(format!(
            "opening-hand reveal timing {timing_str:?} is outside the closed contract"
        )));
    };
    let Some(mechanics) = scheduled["mechanics"].as_array() else {
        return Err(LoweringError::native(
            "opening-hand reveal mechanics must be an array",
        ));
    };
    let mut seen_mechanics = BTreeSet::new();
    for entry in mechanics {
        let Some(name) = entry.as_str() else {
            return Err(LoweringError::native(
                "opening-hand reveal mechanics entries must be strings",
            ));
        };
        if name.is_empty() || !seen_mechanics.insert(name) {
            return Err(LoweringError::native(
                "opening-hand reveal mechanics entries must be unique non-empty strings",
            ));
        }
    }
    let Some(effects) = scheduled["effects"].as_array() else {
        return Err(LoweringError::native(
            "opening-hand reveal effects must be an array",
        ));
    };
    if effects.is_empty() {
        return Err(LoweringError::native(
            "opening-hand reveal scheduled_result.effects must be non-empty",
        ));
    }
    let mut body_ability = ability.clone();
    body_ability.event = "resolve".to_string();
    body_ability.active_zone = "stack".to_string();
    body_ability.handlers.clear();
    body_ability.effects = effects.clone();
    let mut body_ctx = *ctx;
    body_ctx.current_ability = Some(&body_ability);
    let mut ops = Vec::with_capacity(effects.len());
    for (idx, effect) in effects.iter().enumerate() {
        if !effect.is_object() {
            return Err(LoweringError::native(
                "opening-hand reveal scheduled_result.effects entries must be objects",
            ));
        }
        ops.push((hooks.lower_instruction_with_derivatives)(
            &body_ctx.for_instruction(idx),
            effect,
            &[],
            derivatives,
        )?);
    }
    Ok(Some((timing, ops)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;


    fn stub_hooks() -> BatchHooks {
        crate::batch_ops::test_stub_hooks()
    }

    fn dummy_fixture() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "2a521811-7106-4531-b69c-631e207b8988",
            "name": "Chancellor of the Tangle",
            "type_line": "Creature — Phyrexian Beast",
            "commander_legal": true,
            "faces": [],
            "oracle_text": ""
        }))
        .unwrap();
        let program: CardProgram = serde_json::from_value(json!({
            "oracle_id": "2a521811-7106-4531-b69c-631e207b8988",
            "compiler_version": "oracle-ir-v1301",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "abilities": [],
            "residuals": [],
            "faces": [],
            "oracle_source_hash": "test",
            "rulings_source_hash": "test",
            "fingerprint": "test"
        }))
        .unwrap();
        (record, program)
    }

    fn reveal_ability(timing: &str, effects: Value, caps: &[&str]) -> AbilityIR {
        serde_json::from_value(json!({
            "key": "2a521811-7106-4531-b69c-631e207b8988:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "action.permission",
            "active_zone": "hand",
            "handlers": [{
                "handler_id": HANDLER_OPENING_HAND_REVEAL,
                "schema_version": 1,
                "event": "action.permission",
                "permission": "opening_hand_reveal",
                "requires_complete_card_program": true,
                "scheduled_result": {
                    "schema_version": 1,
                    "timing": timing,
                    "effects": effects,
                    "mechanics": []
                }
            }],
            "effects": [],
            "coverage": ["generated_oracle_ir", "runtime_static_handler"],
            "capability_dependencies": caps
        }))
        .unwrap()
    }

    #[test]
    #[ignore = "requires np-lowering::instructions::lower_instruction_with_derivatives"]
    fn lowers_scry_and_mana_opening_hand_reveals() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        let scry = reveal_ability(
            "your_first_upkeep",
            json!([{"op": "scry", "player": "$controller", "count": 3}]),
            &[CAP_OPENING_HAND_REVEAL, "library.scry.fixed_controller"],
        );
        let lowered = lower_opening_hand_reveal(&ctx, &scry, &mut derivatives, &stub_hooks())
            .unwrap()
            .expect("expected lowered opening-hand reveal");
        assert_eq!(lowered.0, OpeningRevealTiming::YourFirstUpkeep);
        assert_eq!(lowered.1.len(), 1);
    }

    #[test]
    fn rejects_non_hand_zone_and_schema_below_v6() {
        let (record, program) = dummy_fixture();
        let v5_ctx = LoweringContext::new(&record, &program, 5);
        let mut derivatives = Vec::new();

        let valid = reveal_ability(
            "first_upkeep",
            json!([{"op": "scry", "player": "$controller", "count": 3}]),
            &[CAP_OPENING_HAND_REVEAL],
        );
        assert!(lower_opening_hand_reveal(&v5_ctx, &valid, &mut derivatives, &stub_hooks()).is_err());

        let v6_ctx = LoweringContext::new(&record, &program, 6);
        let mut bad_zone = valid;
        bad_zone.active_zone = "battlefield".to_string();
        assert!(lower_opening_hand_reveal(&v6_ctx, &bad_zone, &mut derivatives, &stub_hooks()).is_err());
    }

    #[test]
    fn rejects_unknown_timing_empty_effects_and_duplicate_mechanics() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        let bad_timing = reveal_ability(
            "second_upkeep",
            json!([{"op": "scry", "player": "$controller", "count": 1}]),
            &[CAP_OPENING_HAND_REVEAL],
        );
        assert!(lower_opening_hand_reveal(&ctx, &bad_timing, &mut derivatives, &stub_hooks()).is_err());

        let empty_effects = reveal_ability("first_upkeep", json!([]), &[CAP_OPENING_HAND_REVEAL]);
        assert!(lower_opening_hand_reveal(&ctx, &empty_effects, &mut derivatives, &stub_hooks()).is_err());

        let mut dup_mech = reveal_ability(
            "first_upkeep",
            json!([{"op": "scry", "player": "$controller", "count": 1}]),
            &[CAP_OPENING_HAND_REVEAL],
        );
        dup_mech.handlers[0]["scheduled_result"]["mechanics"] = json!(["scry", "scry"]);
        assert!(lower_opening_hand_reveal(&ctx, &dup_mech, &mut derivatives, &stub_hooks()).is_err());
    }

    #[test]
    fn returns_none_for_unrelated_action_permission_handler() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivatives = Vec::new();

        let other: AbilityIR = serde_json::from_value(json!({
            "key": "other:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "action.permission",
            "active_zone": "battlefield",
            "handlers": [{
                "handler_id": "permission.action.mulligan-redraw.v1",
                "schema_version": 1
            }],
            "effects": [],
            "coverage": ["generated_oracle_ir", "runtime_static_handler"],
            "capability_dependencies": ["game.opening_hand.exile_and_redraw"]
        }))
        .unwrap();
        assert!(
            lower_opening_hand_reveal(&ctx, &other, &mut derivatives, &stub_hooks())
                .unwrap()
                .is_none()
        );
    }
}
