//! Closed lowering helpers for static `turn.step.skip` participation rules.
//!
//! Lowers `event == "turn.step.skip"` ability envelopes carrying:
//! - `participation.turn-step.skip.v1`
//! - `participation.turn-step.opponent-extra-skip.v1`
//! directly into [`TurnStepSkipRule`].

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_keys, exact_str,
    is_version_one,
};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::turn_step_skip_rule::{
    TurnStepSkipRule, TurnStepSkipScope, TurnStepSkipTarget,
};

/// Canonical ability event for static turn-step / extra-turn skip rules.
pub const TURN_STEP_SKIP_EVENT: &str = "turn.step.skip";

pub const HANDLER_SKIP: &str = "participation.turn-step.skip.v1";
pub const HANDLER_OPPONENT_EXTRA_SKIP: &str =
    "participation.turn-step.opponent-extra-skip.v1";

const HANDLER_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "requires_empty_hand",
    "schema_version",
    "scope",
    "step",
];

fn parse_step(value: &Value) -> LoweringResult<TurnStepSkipTarget> {
    match exact_str(value, "turn.step.skip step")? {
        "untap" => Ok(TurnStepSkipTarget::Untap),
        "upkeep" => Ok(TurnStepSkipTarget::Upkeep),
        "draw" => Ok(TurnStepSkipTarget::Draw),
        "extra_turn" => Ok(TurnStepSkipTarget::ExtraTurn),
        other => Err(LoweringError::native(format!(
            "unsupported turn.step.skip step {other:?}"
        ))),
    }
}

fn parse_scope(value: &Value) -> LoweringResult<TurnStepSkipScope> {
    match exact_str(value, "turn.step.skip scope")? {
        "source_controller" => Ok(TurnStepSkipScope::SourceController),
        "all_players" => Ok(TurnStepSkipScope::AllPlayers),
        "source_opponents" => Ok(TurnStepSkipScope::SourceOpponents),
        other => Err(LoweringError::native(format!(
            "unsupported turn.step.skip scope {other:?}"
        ))),
    }
}

fn lower_handler(map: &Map<String, Value>) -> LoweringResult<TurnStepSkipRule> {
    if !exact_keys(map, HANDLER_KEYS) {
        return Err(LoweringError::native(
            "turn.step.skip handler has unexpected or missing keys",
        ));
    }
    if !is_version_one(&map["schema_version"]) {
        return Err(LoweringError::native(
            "turn.step.skip handler requires schema_version 1",
        ));
    }
    if exact_str(&map["event"], "turn.step.skip event")? != TURN_STEP_SKIP_EVENT {
        return Err(LoweringError::native(
            "turn.step.skip handler event mismatch",
        ));
    }
    let handler_id = exact_str(&map["handler_id"], "turn.step.skip handler_id")?;
    let step = parse_step(&map["step"])?;
    let scope = parse_scope(&map["scope"])?;
    let requires_empty_hand =
        exact_bool(&map["requires_empty_hand"], "turn.step.skip requires_empty_hand")?;

    let rule = TurnStepSkipRule::new(step, scope, requires_empty_hand);
    if handler_id != HANDLER_SKIP && handler_id != HANDLER_OPPONENT_EXTRA_SKIP {
        return Err(LoweringError::native(format!(
            "unsupported turn.step.skip handler_id {handler_id:?}"
        )));
    }
    if rule.handler_id() != handler_id {
        return Err(LoweringError::native(format!(
            "turn.step.skip handler_id {handler_id:?} does not match step {step:?}"
        )));
    }
    rule.validate().map_err(LoweringError::native)?;
    Ok(rule)
}

/// Lowers a single `event == "turn.step.skip"` ability envelope into a
/// validated [`TurnStepSkipRule`]. Returns `Ok(None)` when the ability is not
/// a supported closed static skip rule.
pub fn lower_turn_step_skip_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<TurnStepSkipRule>> {
    if ability.event != TURN_STEP_SKIP_EVENT {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "turn.step.skip rule requires schema-v6",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Ok(None);
    }
    if !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
    {
        return Ok(None);
    }
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(handler) = ability.handlers[0].as_object() else {
        return Err(LoweringError::native(
            "turn.step.skip handler must be a JSON object",
        ));
    };
    lower_handler(handler).map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn make_handler(handler_id: &str, scope: &str, step: &str, empty_hand: bool) -> Map<String, Value> {
        json!({
            "event": "turn.step.skip",
            "handler_id": handler_id,
            "requires_empty_hand": empty_hand,
            "schema_version": 1,
            "scope": scope,
            "step": step,
        })
        .as_object()
        .unwrap()
        .clone()
    }

    #[test]
    fn lowers_all_eight_wave7_handler_shapes() {
        let cases = [
            // Wild Wasteland / Symbiotic Deployment / Infernal Sovereign / Dragon Appeasement
            (
                HANDLER_SKIP,
                "source_controller",
                "draw",
                false,
                TurnStepSkipRule::new(
                    TurnStepSkipTarget::Draw,
                    TurnStepSkipScope::SourceController,
                    false,
                ),
            ),
            // Eon Hub
            (
                HANDLER_SKIP,
                "all_players",
                "upkeep",
                false,
                TurnStepSkipRule::new(
                    TurnStepSkipTarget::Upkeep,
                    TurnStepSkipScope::AllPlayers,
                    false,
                ),
            ),
            // Stasis
            (
                HANDLER_SKIP,
                "all_players",
                "untap",
                false,
                TurnStepSkipRule::new(
                    TurnStepSkipTarget::Untap,
                    TurnStepSkipScope::AllPlayers,
                    false,
                ),
            ),
            // Gibbering Descent
            (
                HANDLER_SKIP,
                "source_controller",
                "upkeep",
                true,
                TurnStepSkipRule::new(
                    TurnStepSkipTarget::Upkeep,
                    TurnStepSkipScope::SourceController,
                    true,
                ),
            ),
            // Stranglehold
            (
                HANDLER_OPPONENT_EXTRA_SKIP,
                "source_opponents",
                "extra_turn",
                false,
                TurnStepSkipRule::new(
                    TurnStepSkipTarget::ExtraTurn,
                    TurnStepSkipScope::SourceOpponents,
                    false,
                ),
            ),
        ];
        for (handler_id, scope, step, empty_hand, expected) in cases {
            let map = make_handler(handler_id, scope, step, empty_hand);
            assert_eq!(lower_handler(&map).unwrap(), expected);
        }
    }

    #[test]
    fn rejects_mismatched_handler_or_extra_keys() {
        let mismatch = make_handler(HANDLER_SKIP, "source_opponents", "extra_turn", false);
        assert!(lower_handler(&mismatch).is_err());

        let mut extra = make_handler(HANDLER_SKIP, "source_controller", "draw", false);
        extra.insert("unknown".into(), json!(true));
        assert!(lower_handler(&extra).is_err());

        let bad_step = make_handler(HANDLER_SKIP, "all_players", "cleanup", false);
        assert!(lower_handler(&bad_step).is_err());
    }
}
