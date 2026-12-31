//! Attached activation rule lowering (`ability.static.attached-activation-rule.v1`, CR 602.2 / 605).
//!
//! Partitioned verbatim from `w8_static_ascend_init.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, has_exact_keys,
};
use crate::lowering::continuous::static_effects::ascend::{
    HANDLER_FRAGMENT_KEYS, require_capability, require_fragment_value, require_handler_envelope,
    require_static_shell, require_v6,
};
use crate::lowering::input::AbilityIR;

pub(crate) const HANDLER_ATTACHED_ACTIVATION_RULE_V1: &str =
    "ability.static.attached-activation-rule.v1";

pub(crate) const CAP_ATTACHED_ACTIVATION_RULE: &str = "activation.restriction.attached_static_rule";

const ATTACHED_ACTIVATION_VALUE_KEYS: &[&str] = &["relation", "schema_version", "scope"];

/// Scope of `ability.static.attached-activation-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttachedActivationScope {
    All,
    Nonmana,
}

impl AttachedActivationScope {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "all" => Ok(Self::All),
            "nonmana" => Ok(Self::Nonmana),
            other => Err(LoweringError::native(format!(
                "unsupported attached-activation-rule.v1 scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.attached-activation-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttachedActivationRuleSpec {
    pub(crate) schema_version: u8,
    pub(crate) scope: AttachedActivationScope,
}

impl AttachedActivationRuleSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 2 {
            return Err(LoweringError::native(format!(
                "attached-activation-rule.v1 requires fragment schema_version == 2, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

/// Lowers `ability.static.attached-activation-rule.v1`.
pub(crate) fn lower_attached_activation_rule_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AttachedActivationRuleSpec> {
    require_v6(ctx, HANDLER_ATTACHED_ACTIVATION_RULE_V1)?;
    require_static_shell(ability, HANDLER_ATTACHED_ACTIVATION_RULE_V1)?;
    require_capability(
        ability,
        CAP_ATTACHED_ACTIVATION_RULE,
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "activation_prohibition",
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    )?;
    let val = has_exact_keys(
        value,
        ATTACHED_ACTIVATION_VALUE_KEYS,
        "attached_activation_rule.value",
    )?;
    let sv = val["schema_version"].as_u64().ok_or_else(|| {
        LoweringError::native("attached_activation_rule.schema_version must be an integer")
    })?;
    if sv != 2 {
        return Err(LoweringError::native(format!(
            "attached-activation-rule.v1 requires fragment value schema_version == 2, got {sv}"
        )));
    }
    let relation = exact_str(&val["relation"], "attached_activation_rule.relation")?;
    if relation != "attached" {
        return Err(LoweringError::native(format!(
            "attached-activation-rule.v1 requires relation == \"attached\", got {relation:?}"
        )));
    }
    let scope = AttachedActivationScope::parse(exact_str(
        &val["scope"],
        "attached_activation_rule.scope",
    )?)?;
    let spec = AttachedActivationRuleSpec {
        schema_version: 2,
        scope,
    };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::continuous::static_effects::ascend::EVENT_EVALUATE;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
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

    #[test]
    fn attached_activation_rule_v1_accepts_all_and_nonmana() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        for (scope_str, expected) in [
            ("all", AttachedActivationScope::All),
            ("nonmana", AttachedActivationScope::Nonmana),
        ] {
            let handler = json!({
                "event": "characteristics.evaluate",
                "fragment": {
                    "kind": "activation_prohibition",
                    "value": {
                        "relation": "attached",
                        "schema_version": 2,
                        "scope": scope_str
                    }
                },
                "handler_id": HANDLER_ATTACHED_ACTIVATION_RULE_V1,
                "schema_version": 1
            });
            let ab = make_ability(&[CAP_ATTACHED_ACTIVATION_RULE], handler);
            let spec = lower_attached_activation_rule_v1(&ctx_v6, &ab, &ab.handlers[0])
                .expect("attached activation rule lowers");
            assert_eq!(spec.scope, expected);
            assert!(lower_attached_activation_rule_v1(&ctx_v5, &ab, &ab.handlers[0]).is_err());
        }

        let bad_sv = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "activation_prohibition",
                "value": {
                    "relation": "attached",
                    "schema_version": 1,
                    "scope": "all"
                }
            },
            "handler_id": HANDLER_ATTACHED_ACTIVATION_RULE_V1,
            "schema_version": 1
        });
        let ab_bad = make_ability(&[CAP_ATTACHED_ACTIVATION_RULE], bad_sv);
        assert!(lower_attached_activation_rule_v1(&ctx_v6, &ab_bad, &ab_bad.handlers[0]).is_err());
    }
}
