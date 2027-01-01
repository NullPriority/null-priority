//! Attached goad lowering (`ability.static.attached-goad.v1`, CR 701.38).
//!
//! Mirrors `activation.rs` for the closed `AttachedGoadSpec` emitted by
//! `quorune/compiler/combat_metadata_templates.py`.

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

pub(crate) const HANDLER_ATTACHED_GOAD_V1: &str = "ability.static.attached-goad.v1";

pub(crate) const CAP_ATTACHED_GOAD: &str = "combat.goad.attached_creature";

const ATTACHED_GOAD_VALUE_KEYS: &[&str] = &["schema_version", "source_subtype"];

/// Source attachment subtype for `ability.static.attached-goad.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttachedGoadSubtype {
    Aura,
    Equipment,
}

impl AttachedGoadSubtype {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "aura" => Ok(Self::Aura),
            "equipment" => Ok(Self::Equipment),
            other => Err(LoweringError::native(format!(
                "unsupported attached-goad.v1 source_subtype {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.attached-goad.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttachedGoadSpec {
    pub(crate) schema_version: u8,
    pub(crate) source_subtype: AttachedGoadSubtype,
}

impl AttachedGoadSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(LoweringError::native(format!(
                "attached-goad.v1 requires fragment schema_version == 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

/// Lowers `ability.static.attached-goad.v1`.
pub(crate) fn lower_attached_goad_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AttachedGoadSpec> {
    require_v6(ctx, HANDLER_ATTACHED_GOAD_V1)?;
    require_static_shell(ability, HANDLER_ATTACHED_GOAD_V1)?;
    require_capability(ability, CAP_ATTACHED_GOAD, HANDLER_ATTACHED_GOAD_V1)?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_ATTACHED_GOAD_V1,
        HANDLER_ATTACHED_GOAD_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "attached_goad",
        HANDLER_ATTACHED_GOAD_V1,
    )?;
    let val = has_exact_keys(value, ATTACHED_GOAD_VALUE_KEYS, "attached_goad.value")?;
    let sv = val["schema_version"].as_u64().ok_or_else(|| {
        LoweringError::native("attached_goad.schema_version must be an integer")
    })?;
    if sv != 1 {
        return Err(LoweringError::native(format!(
            "attached-goad.v1 requires fragment value schema_version == 1, got {sv}"
        )));
    }
    let source_subtype = AttachedGoadSubtype::parse(exact_str(
        &val["source_subtype"],
        "attached_goad.source_subtype",
    )?)?;
    let spec = AttachedGoadSpec {
        schema_version: 1,
        source_subtype,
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
    fn attached_goad_v1_accepts_aura_and_equipment_and_gates_v6() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        for (subtype_str, expected) in [
            ("aura", AttachedGoadSubtype::Aura),
            ("equipment", AttachedGoadSubtype::Equipment),
        ] {
            let handler = json!({
                "event": "characteristics.evaluate",
                "fragment": {
                    "kind": "attached_goad",
                    "value": {
                        "schema_version": 1,
                        "source_subtype": subtype_str
                    }
                },
                "handler_id": HANDLER_ATTACHED_GOAD_V1,
                "schema_version": 1
            });
            let ab = make_ability(&[CAP_ATTACHED_GOAD], handler);
            let spec = lower_attached_goad_v1(&ctx_v6, &ab, &ab.handlers[0])
                .expect("attached goad lowers");
            assert_eq!(spec.source_subtype, expected);
            assert!(lower_attached_goad_v1(&ctx_v5, &ab, &ab.handlers[0]).is_err());
        }
    }

    #[test]
    fn attached_goad_v1_rejects_bad_schema_subtype_and_missing_cap() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let bad_sv = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "attached_goad",
                "value": {
                    "schema_version": 2,
                    "source_subtype": "aura"
                }
            },
            "handler_id": HANDLER_ATTACHED_GOAD_V1,
            "schema_version": 1
        });
        let ab_bad_sv = make_ability(&[CAP_ATTACHED_GOAD], bad_sv);
        assert!(lower_attached_goad_v1(&ctx_v6, &ab_bad_sv, &ab_bad_sv.handlers[0]).is_err());

        let bad_subtype = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "attached_goad",
                "value": {
                    "schema_version": 1,
                    "source_subtype": "fortification"
                }
            },
            "handler_id": HANDLER_ATTACHED_GOAD_V1,
            "schema_version": 1
        });
        let ab_bad_sub = make_ability(&[CAP_ATTACHED_GOAD], bad_subtype);
        assert!(lower_attached_goad_v1(&ctx_v6, &ab_bad_sub, &ab_bad_sub.handlers[0]).is_err());

        let valid = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "attached_goad",
                "value": {
                    "schema_version": 1,
                    "source_subtype": "aura"
                }
            },
            "handler_id": HANDLER_ATTACHED_GOAD_V1,
            "schema_version": 1
        });
        let ab_no_cap = make_ability(&[], valid.clone());
        assert!(lower_attached_goad_v1(&ctx_v6, &ab_no_cap, &ab_no_cap.handlers[0]).is_err());

        let mut ab_bad_zone = make_ability(&[CAP_ATTACHED_GOAD], valid);
        ab_bad_zone.active_zone = "graveyard".to_string();
        assert!(lower_attached_goad_v1(&ctx_v6, &ab_bad_zone, &ab_bad_zone.handlers[0]).is_err());
    }
}
