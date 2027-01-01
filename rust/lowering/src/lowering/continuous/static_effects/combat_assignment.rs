//! Static toughness-assignment lowering (`ability.static.toughness-assignment.v1`, CR 510.1a).
//!
//! Partitioned verbatim from `w8_static_ascend_init.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, has_exact_keys,
    require_version_one,
};
use crate::lowering::continuous::static_effects::ascend::{
    HANDLER_FRAGMENT_KEYS, require_capability, require_fragment_value, require_handler_envelope,
    require_static_shell, require_v6,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;

pub(crate) const HANDLER_TOUGHNESS_ASSIGNMENT_V1: &str = "ability.static.toughness-assignment.v1";

pub(crate) const CAP_TOUGHNESS_ASSIGNMENT: &str = "combat.damage.assignment.toughness";

pub(crate) const HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1: &str =
    "ability.static.as-unblocked-assignment.v1";

pub(crate) const CAP_AS_UNBLOCKED_ASSIGNMENT: &str = "combat.damage.assignment.as_unblocked";

const TOUGHNESS_ASSIGNMENT_VALUE_KEYS: &[&str] = &[
    "during_controller_turn",
    "predicate",
    "schema_version",
    "scope",
    "toughness_greater_than_power",
];

/// Scope of `ability.static.toughness-assignment.v1` (CR 510.1a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ToughnessAssignmentScope {
    Controller,
    Attached,
    All,
    #[serde(rename = "self")]
    SelfPermanent,
}

impl ToughnessAssignmentScope {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controller" => Ok(Self::Controller),
            "attached" => Ok(Self::Attached),
            "all" => Ok(Self::All),
            "self" => Ok(Self::SelfPermanent),
            other => Err(LoweringError::native(format!(
                "unsupported toughness-assignment.v1 scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.toughness-assignment.v1` (CR 510.1a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ToughnessAssignmentSpec {
    pub(crate) scope: ToughnessAssignmentScope,
    pub(crate) during_controller_turn: bool,
    pub(crate) toughness_greater_than_power: bool,
    pub(crate) predicate: ObjectPredicate,
}

impl ToughnessAssignmentSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }
}

/// Lowers `ability.static.toughness-assignment.v1`.
pub(crate) fn lower_toughness_assignment_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ToughnessAssignmentSpec> {
    require_v6(ctx, HANDLER_TOUGHNESS_ASSIGNMENT_V1)?;
    require_static_shell(ability, HANDLER_TOUGHNESS_ASSIGNMENT_V1)?;
    require_capability(
        ability,
        CAP_TOUGHNESS_ASSIGNMENT,
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "toughness_assignment_rule",
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
    )?;
    let val = has_exact_keys(
        value,
        TOUGHNESS_ASSIGNMENT_VALUE_KEYS,
        "toughness_assignment.value",
    )?;
    require_version_one(
        &val["schema_version"],
        "toughness_assignment.schema_version",
    )?;
    let scope =
        ToughnessAssignmentScope::parse(exact_str(&val["scope"], "toughness_assignment.scope")?)?;
    let during_controller_turn = exact_bool(
        &val["during_controller_turn"],
        "toughness_assignment.during_controller_turn",
    )?;
    let toughness_greater_than_power = exact_bool(
        &val["toughness_greater_than_power"],
        "toughness_assignment.toughness_greater_than_power",
    )?;
    let predicate = lower_object_predicate_ext(
        &val["predicate"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    Ok(ToughnessAssignmentSpec {
        scope,
        during_controller_turn,
        toughness_greater_than_power,
        predicate,
    })
}

/// Lowers `ability.static.as-unblocked-assignment.v1` (CR 510.1c).
pub(crate) fn lower_as_unblocked_assignment_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<()> {
    require_v6(ctx, HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1)?;
    require_static_shell(ability, HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1)?;
    require_capability(
        ability,
        CAP_AS_UNBLOCKED_ASSIGNMENT,
        HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
        HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "as_unblocked_assignment",
        HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
    )?;
    let val = has_exact_keys(
        value,
        &["schema_version"],
        "as_unblocked_assignment.value",
    )?;
    require_version_one(
        &val["schema_version"],
        "as_unblocked_assignment.schema_version",
    )?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::continuous::static_effects::ascend::EVENT_EVALUATE;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::control_stack_turns::initiative::{
        CAP_TAKE_INITIATIVE, TakeInitiativeSpec, lower_take_initiative_instruction,
    };
    use serde_json::json;

    fn sample_program() -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn make_ability(capabilities: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: EVENT_EVALUATE.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn battlefield_predicate(keywords_all: Value) -> Value {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": keywords_all,
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn toughness_assignment_and_take_initiative_lower_and_fail_closed() {
        let record = CardRecord::default();
        let mut program = sample_program();
        program.abilities.push(AbilityIR {
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_TAKE_INITIATIVE.to_string()],
            ..AbilityIR::default()
        });
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let tough_handler = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "toughness_assignment_rule",
                "value": {
                    "during_controller_turn": false,
                    "predicate": battlefield_predicate(json!(["defender"])),
                    "schema_version": 1,
                    "scope": "controller",
                    "toughness_greater_than_power": false
                }
            },
            "handler_id": HANDLER_TOUGHNESS_ASSIGNMENT_V1,
            "schema_version": 1
        });
        let ab_tough = make_ability(&[CAP_TOUGHNESS_ASSIGNMENT], tough_handler);
        let tough_spec = lower_toughness_assignment_v1(&ctx_v6, &ab_tough, &ab_tough.handlers[0])
            .expect("Arcades toughness assignment lowers");
        assert_eq!(tough_spec.scope, ToughnessAssignmentScope::Controller);
        assert!(!tough_spec.during_controller_turn);
        assert!(!tough_spec.toughness_greater_than_power);

        let init_ctx_v6 = ctx_v6
            .for_ability(&program.abilities[0])
            .expect("ability ctx");
        let init_ctx_v5 = ctx_v5
            .for_ability(&program.abilities[0])
            .expect("ability ctx");
        let init_ok = json!({
            "op": "choose_option",
            "player": "$controller",
            "take_initiative": { "schema_version": 1 }
        });
        let init_spec =
            lower_take_initiative_instruction(&init_ctx_v6, init_ok.as_object().unwrap())
                .expect("take_initiative lowers");
        assert_eq!(init_spec, TakeInitiativeSpec { schema_version: 1 });
        assert!(
            lower_take_initiative_instruction(&init_ctx_v5, init_ok.as_object().unwrap()).is_err()
        );

        let init_bad_player = json!({
            "op": "choose_option",
            "player": "$target",
            "take_initiative": { "schema_version": 1 }
        });
        assert!(
            lower_take_initiative_instruction(&init_ctx_v6, init_bad_player.as_object().unwrap())
                .is_err()
        );

        assert!(
            serde_json::from_str::<TakeInitiativeSpec>(r#"{"schema_version":1,"x":2}"#).is_err()
        );
    }

    #[test]
    fn toughness_assignment_lowers_all_four_scopes_and_rejects_unknown_scope() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make_tough = |scope: &str, t_gt_p: bool, keywords: Value| {
            let handler = json!({
                "event": "characteristics.evaluate",
                "fragment": {
                    "kind": "toughness_assignment_rule",
                    "value": {
                        "during_controller_turn": false,
                        "predicate": battlefield_predicate(keywords),
                        "schema_version": 1,
                        "scope": scope,
                        "toughness_greater_than_power": t_gt_p
                    }
                },
                "handler_id": HANDLER_TOUGHNESS_ASSIGNMENT_V1,
                "schema_version": 1
            });
            make_ability(&[CAP_TOUGHNESS_ASSIGNMENT], handler)
        };

        // Ghalta the Immovable / Ancient Lumberknot / Bedrock Tortoise
        let ghalta = make_tough("controller", true, json!([]));
        let spec = lower_toughness_assignment_v1(&ctx_v6, &ghalta, &ghalta.handlers[0])
            .expect("controller t>p toughness assignment lowers");
        assert_eq!(spec.scope, ToughnessAssignmentScope::Controller);
        assert!(spec.toughness_greater_than_power);
        assert!(!spec.during_controller_turn);
        assert!(lower_toughness_assignment_v1(&ctx_v5, &ghalta, &ghalta.handlers[0]).is_err());

        // Doran, the Siege Tower
        let doran = make_tough("all", false, json!([]));
        let spec = lower_toughness_assignment_v1(&ctx_v6, &doran, &doran.handlers[0])
            .expect("all toughness assignment lowers");
        assert_eq!(spec.scope, ToughnessAssignmentScope::All);
        assert!(!spec.toughness_greater_than_power);

        // Bark of Doran / Solid Footing
        let bark = make_tough("attached", true, json!([]));
        let spec = lower_toughness_assignment_v1(&ctx_v6, &bark, &bark.handlers[0])
            .expect("attached t>p toughness assignment lowers");
        assert_eq!(spec.scope, ToughnessAssignmentScope::Attached);
        assert!(spec.toughness_greater_than_power);

        let solid = make_tough("attached", false, json!(["vigilance"]));
        let spec = lower_toughness_assignment_v1(&ctx_v6, &solid, &solid.handlers[0])
            .expect("attached vigilance toughness assignment lowers");
        assert_eq!(spec.scope, ToughnessAssignmentScope::Attached);
        assert!(!spec.toughness_greater_than_power);

        // Streetwise Negotiator
        let negotiator = make_tough("self", false, json!([]));
        let spec = lower_toughness_assignment_v1(&ctx_v6, &negotiator, &negotiator.handlers[0])
            .expect("self toughness assignment lowers");
        assert_eq!(spec.scope, ToughnessAssignmentScope::SelfPermanent);
        assert!(!spec.toughness_greater_than_power);

        // Unsupported scope fails closed.
        let bad = make_tough("opponents", false, json!([]));
        assert!(lower_toughness_assignment_v1(&ctx_v6, &bad, &bad.handlers[0]).is_err());
    }

    #[test]
    fn as_unblocked_assignment_v1_lowers_and_fails_closed() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let handler = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "as_unblocked_assignment",
                "value": { "schema_version": 1 }
            },
            "handler_id": HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
            "schema_version": 1
        });
        let valid = make_ability(&[CAP_AS_UNBLOCKED_ASSIGNMENT], handler.clone());
        lower_as_unblocked_assignment_v1(&ctx_v6, &valid, &valid.handlers[0])
            .expect("as-unblocked assignment lowers in v6");
        assert!(lower_as_unblocked_assignment_v1(&ctx_v5, &valid, &valid.handlers[0]).is_err());

        let missing_cap = make_ability(&[], handler.clone());
        assert!(
            lower_as_unblocked_assignment_v1(&ctx_v6, &missing_cap, &missing_cap.handlers[0])
                .is_err()
        );

        let wrong_version = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "as_unblocked_assignment",
                "value": { "schema_version": 2 }
            },
            "handler_id": HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
            "schema_version": 1
        });
        let bad_ver = make_ability(&[CAP_AS_UNBLOCKED_ASSIGNMENT], wrong_version);
        assert!(lower_as_unblocked_assignment_v1(&ctx_v6, &bad_ver, &bad_ver.handlers[0]).is_err());

        let extra_key = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "as_unblocked_assignment",
                "value": { "schema_version": 1, "extra": true }
            },
            "handler_id": HANDLER_AS_UNBLOCKED_ASSIGNMENT_V1,
            "schema_version": 1
        });
        let bad_key = make_ability(&[CAP_AS_UNBLOCKED_ASSIGNMENT], extra_key);
        assert!(lower_as_unblocked_assignment_v1(&ctx_v6, &bad_key, &bad_key.handlers[0]).is_err());
    }
}
