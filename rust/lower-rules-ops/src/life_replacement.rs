//! Lower static life-change replacement rules (`event = "life.change"`) into
//! `np_card_program::artifacts::AbilityKind::LifeReplacement`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::Value;

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_keys, exact_str, exact_u32, is_version_one,
};

fn require_keys(
    map: &serde_json::Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(LoweringError::native(format!(
            "{label} requires exact keys {expected:?}"
        )))
    }
}
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::AbilityKind;
use np_card_program::event_spec::{LifeReplacementPlayerScope, LifeReplacementRule};

const EVENT_LIFE_CHANGE: &str = "life.change";
const EVENT_LIFE_GAIN_PERMISSION: &str = "life.gain.permission";

const HANDLER_GAIN_ADDITION_V1: &str = "replacement.life.gain.addition.v1";
const HANDLER_GAIN_MULTIPLIER_V1: &str = "replacement.life.gain.multiplier.v1";
const HANDLER_GAIN_ALL_TO_ZERO_V1: &str = "replacement.life.gain.multiplier.all_to_zero.v1";
const HANDLER_GAIN_TO_LOSS_OPPONENT_V1: &str = "replacement.life.gain.to_loss.opponent.v1";
const HANDLER_LOSS_MULTIPLIER_OPPONENT_OWN_TURN_V1: &str =
    "replacement.life.loss.multiplier.opponent_own_turn.v1";
const HANDLER_RADIATION_LOSS_TO_GAIN_V1: &str = "replacement.life.radiation_loss_to_gain.v1";
const HANDLER_GAIN_PROHIBITION_V1: &str = "life.gain.prohibition.v1";
const HANDLER_LIFE_TOTAL_PROHIBITION_CONTROLLER_V1: &str = "life.total.prohibition.controller.v1";
const HANDLER_PAY_LIFE_CAST_ACTIVATE_PROHIBITION_V1: &str =
    "life.payment.prohibition.cast-activate.v1";

fn has_static_life_shell(ability: &AbilityIR, event: &str) -> bool {
    ability.event == event
        && ability.active_zone == "battlefield"
        && ability.event_condition.is_none()
        && ability.cost_schema.is_none()
        && ability.target_schema.is_none()
        && ability.trigger_limit.is_none()
        && ability.destination.is_none()
        && ability.effects.is_empty()
        && ability.handlers.len() == 1
}

fn has_static_life_change_shell(ability: &AbilityIR) -> bool {
    ability.event == EVENT_LIFE_CHANGE
        && ability.active_zone == "battlefield"
        && ability.event_condition.is_none()
        && ability.cost_schema.is_none()
        && ability.target_schema.is_none()
        && ability.trigger_limit.is_none()
        && ability.destination.is_none()
        && ability.effects.is_empty()
        && ability.handlers.len() == 1
}

fn parse_player_scope(raw: &str, label: &str) -> LoweringResult<LifeReplacementPlayerScope> {
    match raw {
        "source_controller" => Ok(LifeReplacementPlayerScope::Controller),
        "opponent" | "opponents" | "source_opponents" => Ok(LifeReplacementPlayerScope::Opponent),
        "any" => Ok(LifeReplacementPlayerScope::Any),
        other => Err(LoweringError::native(format!(
            "unsupported {label} affected_player_relation {other:?}"
        ))),
    }
}

fn parse_condition_scope(condition: &Value, label: &str) -> LoweringResult<LifeReplacementPlayerScope> {
    let map = condition
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} condition must be an object")))?;
    require_keys(map, &["affected_player_relation"], label)?;
    let rel = exact_str(&map["affected_player_relation"], "affected_player_relation")?;
    parse_player_scope(rel, label)
}

/// Lower a static `event = "life.change"` replacement ability into
/// `AbilityKind::LifeReplacement`. Returns `Ok(None)` when the ability is not
/// a recognized life-change replacement envelope.
pub fn lower_life_replacement_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != EVENT_LIFE_CHANGE {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "life.change replacement rules require schema-v6",
        ));
    }
    if !has_static_life_change_shell(ability) {
        return Ok(None);
    }
    let Some(map) = ability.handlers[0].as_object() else {
        return Err(LoweringError::native(
            "life.change handler must be a JSON object",
        ));
    };
    if !map.get("event").is_some_and(|v| v == EVENT_LIFE_CHANGE) {
        return Err(LoweringError::native(
            "life.change handler event mismatch",
        ));
    }
    if !map.get("schema_version").is_some_and(is_version_one) {
        return Err(LoweringError::native(
            "life.change handler requires schema_version 1",
        ));
    }
    let handler_id = exact_str(
        map.get("handler_id")
            .ok_or_else(|| LoweringError::native("life.change handler missing handler_id"))?,
        "handler_id",
    )?;

    let rule = match handler_id {
        HANDLER_GAIN_ADDITION_V1 => {
            require_keys(
                map,
                &["event", "handler_id", "schema_version", "condition", "modification"],
                HANDLER_GAIN_ADDITION_V1,
            )?;
            let scope = parse_condition_scope(&map["condition"], HANDLER_GAIN_ADDITION_V1)?;
            let mod_map = map["modification"].as_object().ok_or_else(|| {
                LoweringError::native("life gain addition modification must be an object")
            })?;
            require_keys(mod_map, &["addition"], HANDLER_GAIN_ADDITION_V1)?;
            let addition = exact_u32(&mod_map["addition"], "addition")?;
            if addition == 0 {
                return Err(LoweringError::native(
                    "life gain addition replacement must be positive",
                ));
            }
            LifeReplacementRule::GainAdd { scope, addition }
        }
        HANDLER_GAIN_MULTIPLIER_V1 => {
            require_keys(
                map,
                &["event", "handler_id", "schema_version", "condition", "modification"],
                HANDLER_GAIN_MULTIPLIER_V1,
            )?;
            let scope = parse_condition_scope(&map["condition"], HANDLER_GAIN_MULTIPLIER_V1)?;
            let mod_map = map["modification"].as_object().ok_or_else(|| {
                LoweringError::native("life gain multiplier modification must be an object")
            })?;
            require_keys(mod_map, &["multiplier"], HANDLER_GAIN_MULTIPLIER_V1)?;
            let multiplier = exact_u32(&mod_map["multiplier"], "multiplier")?;
            if multiplier == 1 {
                return Err(LoweringError::native(
                    "life gain multiplier replacement cannot be 1",
                ));
            }
            LifeReplacementRule::GainMultiply { scope, multiplier }
        }
        HANDLER_GAIN_ALL_TO_ZERO_V1 => {
            require_keys(
                map,
                &["event", "handler_id", "schema_version", "condition", "modification"],
                HANDLER_GAIN_ALL_TO_ZERO_V1,
            )?;
            let scope = parse_condition_scope(&map["condition"], HANDLER_GAIN_ALL_TO_ZERO_V1)?;
            if scope != LifeReplacementPlayerScope::Any {
                return Err(LoweringError::native(
                    "all_to_zero life gain replacement requires affected_player_relation \"any\"",
                ));
            }
            let mod_map = map["modification"].as_object().ok_or_else(|| {
                LoweringError::native("life gain all_to_zero modification must be an object")
            })?;
            require_keys(mod_map, &["multiplier"], HANDLER_GAIN_ALL_TO_ZERO_V1)?;
            let multiplier = exact_u32(&mod_map["multiplier"], "multiplier")?;
            if multiplier != 0 {
                return Err(LoweringError::native(
                    "all_to_zero life gain replacement requires multiplier 0",
                ));
            }
            LifeReplacementRule::GainMultiply {
                scope: LifeReplacementPlayerScope::Any,
                multiplier: 0,
            }
        }
        HANDLER_GAIN_TO_LOSS_OPPONENT_V1 => {
            require_keys(map, &["event", "handler_id", "schema_version"], HANDLER_GAIN_TO_LOSS_OPPONENT_V1)?;
            LifeReplacementRule::GainToLoss {
                scope: LifeReplacementPlayerScope::Opponent,
            }
        }
        HANDLER_LOSS_MULTIPLIER_OPPONENT_OWN_TURN_V1 => {
            require_keys(map, &["event", "handler_id", "schema_version"], HANDLER_LOSS_MULTIPLIER_OPPONENT_OWN_TURN_V1)?;
            LifeReplacementRule::LossMultiply {
                scope: LifeReplacementPlayerScope::Opponent,
                multiplier: 2,
                during_controller_turn_only: true,
            }
        }
        HANDLER_RADIATION_LOSS_TO_GAIN_V1 => {
            require_keys(map, &["event", "handler_id", "schema_version"], HANDLER_RADIATION_LOSS_TO_GAIN_V1)?;
            LifeReplacementRule::RadiationLossToGain {
                scope: LifeReplacementPlayerScope::Controller,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported life.change handler {other:?}"
            )));
        }
    };

    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::LifeReplacement { rule }))
}

/// Lower a static `event = "life.gain.permission"` prohibition ability into
/// `AbilityKind::LifeReplacement` (CR 119.8 `GainProhibited` or CR 119.9
/// `LifeTotalCantChange`). Returns `Ok(None)` when the ability is not a
/// recognized static `life.gain.permission` envelope.
pub fn lower_life_gain_permission_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != EVENT_LIFE_GAIN_PERMISSION {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "life.gain.permission rules require schema-v6",
        ));
    }
    if !has_static_life_shell(ability, EVENT_LIFE_GAIN_PERMISSION) {
        return Ok(None);
    }
    let Some(map) = ability.handlers[0].as_object() else {
        return Err(LoweringError::native(
            "life.gain.permission handler must be a JSON object",
        ));
    };
    if !map
        .get("event")
        .is_some_and(|v| v == EVENT_LIFE_GAIN_PERMISSION)
    {
        return Err(LoweringError::native(
            "life.gain.permission handler event mismatch",
        ));
    }
    if !map.get("schema_version").is_some_and(is_version_one) {
        return Err(LoweringError::native(
            "life.gain.permission handler requires schema_version 1",
        ));
    }
    let handler_id = exact_str(
        map.get("handler_id")
            .ok_or_else(|| LoweringError::native("life.gain.permission handler missing handler_id"))?,
        "handler_id",
    )?;

    let rule = match handler_id {
        HANDLER_GAIN_PROHIBITION_V1 => {
            require_keys(
                map,
                &["event", "handler_id", "schema_version", "condition"],
                HANDLER_GAIN_PROHIBITION_V1,
            )?;
            let cond = map["condition"].as_object().ok_or_else(|| {
                LoweringError::native("life.gain.prohibition.v1 condition must be an object")
            })?;
            require_keys(
                cond,
                &["affected_player_relation", "schema_version"],
                HANDLER_GAIN_PROHIBITION_V1,
            )?;
            if !cond.get("schema_version").is_some_and(is_version_one) {
                return Err(LoweringError::native(
                    "life.gain.prohibition.v1 condition requires schema_version 1",
                ));
            }
            let rel = exact_str(&cond["affected_player_relation"], "affected_player_relation")?;
            let scope = parse_player_scope(rel, HANDLER_GAIN_PROHIBITION_V1)?;
            LifeReplacementRule::GainProhibited { scope }
        }
        HANDLER_LIFE_TOTAL_PROHIBITION_CONTROLLER_V1 => {
            require_keys(
                map,
                &[
                    "event",
                    "handler_id",
                    "schema_version",
                    "affected_player_relation",
                ],
                HANDLER_LIFE_TOTAL_PROHIBITION_CONTROLLER_V1,
            )?;
            let rel = exact_str(&map["affected_player_relation"], "affected_player_relation")?;
            if rel != "controller" {
                return Err(LoweringError::native(format!(
                    "unsupported {HANDLER_LIFE_TOTAL_PROHIBITION_CONTROLLER_V1} affected_player_relation {rel:?}"
                )));
            }
            LifeReplacementRule::LifeTotalCantChange {
                scope: LifeReplacementPlayerScope::Controller,
            }
        }
        HANDLER_PAY_LIFE_CAST_ACTIVATE_PROHIBITION_V1 => {
            return Err(LoweringError::native(
                "deferred life.gain.permission handler \"life.payment.prohibition.cast-activate.v1\" (Karn's Sylex cast/non-mana activation life payment prohibition awaits Phyrexian mana and non-mana activation payment gating)",
            ));
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported life.gain.permission handler {other:?}"
            )));
        }
    };

    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::LifeReplacement { rule }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn dummy_ctx(schema_version: u16) -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000001",
            "name": "Test Life Rule",
            "layout": "normal",
            "type_line": "Enchantment",
            "mana_cost": "{W}",
            "colors": ["W"],
            "color_identity": ["W"],
            "keywords": [],
            "power": null,
            "toughness": null,
            "loyalty": null,
            "defense": null,
            "commander_legal": true,
            "faces": [],
            "oracle_text": ""
        }))
        .unwrap();
        let program: CardProgram = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000001",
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
        let _ = schema_version;
        (record, program)
    }

    fn static_ability(handler: Value) -> AbilityIR {
        serde_json::from_value(json!({
            "key": "00000000-0000-0000-0000-000000000001:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "life.change",
            "active_zone": "battlefield",
            "handlers": [handler],
            "effects": [],
            "coverage": ["generated_oracle_ir", "runtime_static_handler"],
            "capability_dependencies": []
        }))
        .unwrap()
    }

    #[test]
    fn lowers_all_six_life_change_handler_families() {
        let (record, program) = dummy_ctx(6);
        let ctx = LoweringContext::new(&record, &program, 6);

        let add = lower_life_replacement_rule(
            &ctx,
            &static_ability(json!({
                "event": "life.change",
                "handler_id": "replacement.life.gain.addition.v1",
                "schema_version": 1,
                "condition": {"affected_player_relation": "source_controller"},
                "modification": {"addition": 1}
            })),
        )
        .unwrap();
        assert_eq!(
            add,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainAdd {
                    scope: LifeReplacementPlayerScope::Controller,
                    addition: 1,
                }
            })
        );

        let mul = lower_life_replacement_rule(
            &ctx,
            &static_ability(json!({
                "event": "life.change",
                "handler_id": "replacement.life.gain.multiplier.v1",
                "schema_version": 1,
                "condition": {"affected_player_relation": "source_controller"},
                "modification": {"multiplier": 2}
            })),
        )
        .unwrap();
        assert_eq!(
            mul,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 2,
                }
            })
        );

        let zero = lower_life_replacement_rule(
            &ctx,
            &static_ability(json!({
                "event": "life.change",
                "handler_id": "replacement.life.gain.multiplier.all_to_zero.v1",
                "schema_version": 1,
                "condition": {"affected_player_relation": "any"},
                "modification": {"multiplier": 0}
            })),
        )
        .unwrap();
        assert_eq!(
            zero,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Any,
                    multiplier: 0,
                }
            })
        );

        let to_loss = lower_life_replacement_rule(
            &ctx,
            &static_ability(json!({
                "event": "life.change",
                "handler_id": "replacement.life.gain.to_loss.opponent.v1",
                "schema_version": 1
            })),
        )
        .unwrap();
        assert_eq!(
            to_loss,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                }
            })
        );

        let loss_mul = lower_life_replacement_rule(
            &ctx,
            &static_ability(json!({
                "event": "life.change",
                "handler_id": "replacement.life.loss.multiplier.opponent_own_turn.v1",
                "schema_version": 1
            })),
        )
        .unwrap();
        assert_eq!(
            loss_mul,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::LossMultiply {
                    scope: LifeReplacementPlayerScope::Opponent,
                    multiplier: 2,
                    during_controller_turn_only: true,
                }
            })
        );

        let rad = lower_life_replacement_rule(
            &ctx,
            &static_ability(json!({
                "event": "life.change",
                "handler_id": "replacement.life.radiation_loss_to_gain.v1",
                "schema_version": 1
            })),
        )
        .unwrap();
        assert_eq!(
            rad,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::RadiationLossToGain {
                    scope: LifeReplacementPlayerScope::Controller,
                }
            })
        );
    }

    #[test]
    fn rejects_invalid_and_legacy_schema_envelopes() {
        let (record_v5, program_v5) = dummy_ctx(5);
        let ctx_v5 = LoweringContext::new(&record_v5, &program_v5, 5);
        assert!(
            lower_life_replacement_rule(
                &ctx_v5,
                &static_ability(json!({
                    "event": "life.change",
                    "handler_id": "replacement.life.gain.addition.v1",
                    "schema_version": 1,
                    "condition": {"affected_player_relation": "source_controller"},
                    "modification": {"addition": 1}
                })),
            )
            .is_err()
        );

        let (record, program) = dummy_ctx(6);
        let ctx = LoweringContext::new(&record, &program, 6);
        // Zero addition is invalid.
        assert!(
            lower_life_replacement_rule(
                &ctx,
                &static_ability(json!({
                    "event": "life.change",
                    "handler_id": "replacement.life.gain.addition.v1",
                    "schema_version": 1,
                    "condition": {"affected_player_relation": "source_controller"},
                    "modification": {"addition": 0}
                })),
            )
            .is_err()
        );
        // Multiplier 1 is a no-op and rejected.
        assert!(
            lower_life_replacement_rule(
                &ctx,
                &static_ability(json!({
                    "event": "life.change",
                    "handler_id": "replacement.life.gain.multiplier.v1",
                    "schema_version": 1,
                    "condition": {"affected_player_relation": "source_controller"},
                    "modification": {"multiplier": 1}
                })),
            )
            .is_err()
        );
        // Unknown handler rejected.
        assert!(
            lower_life_replacement_rule(
                &ctx,
                &static_ability(json!({
                    "event": "life.change",
                    "handler_id": "replacement.life.unknown.v1",
                    "schema_version": 1
                })),
            )
            .is_err()
        );
    }

    fn static_permission_ability(handler: Value) -> AbilityIR {
        serde_json::from_value(json!({
            "key": "00000000-0000-0000-0000-000000000001:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "life.gain.permission",
            "active_zone": "battlefield",
            "handlers": [handler],
            "effects": [],
            "coverage": ["generated_oracle_ir", "runtime_static_handler"],
            "capability_dependencies": []
        }))
        .unwrap()
    }

    #[test]
    fn lowers_life_gain_permission_prohibition_and_emperion() {
        let (record, program) = dummy_ctx(6);
        let ctx = LoweringContext::new(&record, &program, 6);

        let opp = lower_life_gain_permission_rule(
            &ctx,
            &static_permission_ability(json!({
                "event": "life.gain.permission",
                "handler_id": "life.gain.prohibition.v1",
                "schema_version": 1,
                "condition": {"affected_player_relation": "opponent", "schema_version": 1}
            })),
        )
        .unwrap();
        assert_eq!(
            opp,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainProhibited {
                    scope: LifeReplacementPlayerScope::Opponent,
                }
            })
        );

        let any = lower_life_gain_permission_rule(
            &ctx,
            &static_permission_ability(json!({
                "event": "life.gain.permission",
                "handler_id": "life.gain.prohibition.v1",
                "schema_version": 1,
                "condition": {"affected_player_relation": "any", "schema_version": 1}
            })),
        )
        .unwrap();
        assert_eq!(
            any,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainProhibited {
                    scope: LifeReplacementPlayerScope::Any,
                }
            })
        );

        let emperion = lower_life_gain_permission_rule(
            &ctx,
            &static_permission_ability(json!({
                "event": "life.gain.permission",
                "handler_id": "life.total.prohibition.controller.v1",
                "schema_version": 1,
                "affected_player_relation": "controller"
            })),
        )
        .unwrap();
        assert_eq!(
            emperion,
            Some(AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::LifeTotalCantChange {
                    scope: LifeReplacementPlayerScope::Controller,
                }
            })
        );
    }

    #[test]
    fn rejects_legacy_malformed_and_deferred_life_gain_permission() {
        let (record_v5, program_v5) = dummy_ctx(5);
        let ctx_v5 = LoweringContext::new(&record_v5, &program_v5, 5);
        assert!(
            lower_life_gain_permission_rule(
                &ctx_v5,
                &static_permission_ability(json!({
                    "event": "life.gain.permission",
                    "handler_id": "life.gain.prohibition.v1",
                    "schema_version": 1,
                    "condition": {"affected_player_relation": "any", "schema_version": 1}
                })),
            )
            .is_err()
        );

        let (record, program) = dummy_ctx(6);
        let ctx = LoweringContext::new(&record, &program, 6);
        // Missing condition schema_version.
        assert!(
            lower_life_gain_permission_rule(
                &ctx,
                &static_permission_ability(json!({
                    "event": "life.gain.permission",
                    "handler_id": "life.gain.prohibition.v1",
                    "schema_version": 1,
                    "condition": {"affected_player_relation": "any"}
                })),
            )
            .is_err()
        );
        // Non-controller scope on Platinum Emperion handler rejected.
        assert!(
            lower_life_gain_permission_rule(
                &ctx,
                &static_permission_ability(json!({
                    "event": "life.gain.permission",
                    "handler_id": "life.total.prohibition.controller.v1",
                    "schema_version": 1,
                    "affected_player_relation": "any"
                })),
            )
            .is_err()
        );
        // Karn's Sylex handler is honestly deferred.
        assert!(
            lower_life_gain_permission_rule(
                &ctx,
                &static_permission_ability(json!({
                    "event": "life.gain.permission",
                    "handler_id": "life.payment.prohibition.cast-activate.v1",
                    "schema_version": 1,
                    "condition": {"players": "any", "scope": "cast_or_nonmana_activate"}
                })),
            )
            .is_err()
        );
    }
}
