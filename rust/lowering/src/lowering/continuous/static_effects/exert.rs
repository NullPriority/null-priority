//! Static optional attack-exert lowering (`ability.static.exert-as-attacks.v1`, CR 701.39).

use serde_json::Value;

use _np_rules_native::game::artifacts::ExertAsAttacksSpec;

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64, has_exact_keys,
};
use crate::lowering::continuous::static_effects::ascend::{
    HANDLER_FRAGMENT_KEYS, require_capability, require_fragment_value, require_handler_envelope,
    require_static_shell, require_v6,
};
use crate::lowering::input::AbilityIR;

pub(crate) const HANDLER_EXERT_AS_ATTACKS_V1: &str = "ability.static.exert-as-attacks.v1";

pub(crate) const CAP_EXERT_ATTACK: &str = "combat.attack.exert";

pub(crate) const CAP_EXERT_FIRST_THIS_TURN: &str = "combat.attack.exert_first_this_turn";

const EXERT_VALUE_KEYS: &[&str] = &["result_semantic_key", "schema_version"];

/// Lowers `ability.static.exert-as-attacks.v1` (CR 701.39).
pub(crate) fn lower_exert_as_attacks_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ExertAsAttacksSpec> {
    require_v6(ctx, HANDLER_EXERT_AS_ATTACKS_V1)?;
    require_static_shell(ability, HANDLER_EXERT_AS_ATTACKS_V1)?;
    require_capability(ability, CAP_EXERT_ATTACK, HANDLER_EXERT_AS_ATTACKS_V1)?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_EXERT_AS_ATTACKS_V1,
        HANDLER_EXERT_AS_ATTACKS_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "exert_as_attacks",
        HANDLER_EXERT_AS_ATTACKS_V1,
    )?;
    let val = has_exact_keys(value, EXERT_VALUE_KEYS, "exert_as_attacks.value")?;
    let version = exact_u64(&val["schema_version"], "exert_as_attacks.schema_version")?;
    let requires_unexerted_this_turn = match version {
        1 => false,
        2 => true,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported exert_as_attacks schema_version {other} (expected 1 or 2)"
            )));
        }
    };
    let has_first_cap = ability
        .capability_dependencies
        .iter()
        .any(|c| c == CAP_EXERT_FIRST_THIS_TURN);
    if requires_unexerted_this_turn && !has_first_cap {
        return Err(LoweringError::native(format!(
            "{HANDLER_EXERT_AS_ATTACKS_V1} schema_version 2 requires capability {CAP_EXERT_FIRST_THIS_TURN:?}"
        )));
    }
    if !requires_unexerted_this_turn && has_first_cap {
        return Err(LoweringError::native(format!(
            "{HANDLER_EXERT_AS_ATTACKS_V1} schema_version 1 forbids capability {CAP_EXERT_FIRST_THIS_TURN:?}"
        )));
    }
    let result_semantic_key = exact_str(
        &val["result_semantic_key"],
        "exert_as_attacks.result_semantic_key",
    )?;
    let spec = ExertAsAttacksSpec {
        result_semantic_key: result_semantic_key.to_owned(),
        requires_unexerted_this_turn,
    };
    spec.validate().map_err(LoweringError::native)?;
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
                face_id: "front".to_owned(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn make_ability(capabilities: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: EVENT_EVALUATE.to_owned(),
            active_zone: "battlefield".to_owned(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_owned()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn make_handler(schema_version: u64, result_key: &str) -> Value {
        json!({
            "handler_id": HANDLER_EXERT_AS_ATTACKS_V1,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "exert_as_attacks",
                "value": {
                    "schema_version": schema_version,
                    "result_semantic_key": result_key,
                }
            }
        })
    }

    #[test]
    fn lowers_v1_and_v2_exert_as_attacks_and_fails_closed() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let key_v1 = "04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2";
        let key_v2 = "5e15ff93-99a0-4000-918e-4bd2c257188d:trigger:front:n1";

        let v1 = make_ability(&[CAP_EXERT_ATTACK], make_handler(1, key_v1));
        assert_eq!(
            lower_exert_as_attacks_v1(&ctx_v6, &v1, &v1.handlers[0]).unwrap(),
            ExertAsAttacksSpec {
                result_semantic_key: key_v1.to_owned(),
                requires_unexerted_this_turn: false,
            }
        );

        let v2 = make_ability(
            &[CAP_EXERT_ATTACK, CAP_EXERT_FIRST_THIS_TURN],
            make_handler(2, key_v2),
        );
        assert_eq!(
            lower_exert_as_attacks_v1(&ctx_v6, &v2, &v2.handlers[0]).unwrap(),
            ExertAsAttacksSpec {
                result_semantic_key: key_v2.to_owned(),
                requires_unexerted_this_turn: true,
            }
        );

        // Fail-closed rejections
        assert!(lower_exert_as_attacks_v1(&ctx_v5, &v1, &v1.handlers[0]).is_err());
        let no_cap = make_ability(&[], make_handler(1, key_v1));
        assert!(lower_exert_as_attacks_v1(&ctx_v6, &no_cap, &no_cap.handlers[0]).is_err());
        let v2_missing_first = make_ability(&[CAP_EXERT_ATTACK], make_handler(2, key_v2));
        assert!(
            lower_exert_as_attacks_v1(&ctx_v6, &v2_missing_first, &v2_missing_first.handlers[0])
                .is_err()
        );
        let v1_extra_first = make_ability(
            &[CAP_EXERT_ATTACK, CAP_EXERT_FIRST_THIS_TURN],
            make_handler(1, key_v1),
        );
        assert!(
            lower_exert_as_attacks_v1(&ctx_v6, &v1_extra_first, &v1_extra_first.handlers[0])
                .is_err()
        );
        let v3 = make_ability(&[CAP_EXERT_ATTACK], make_handler(3, key_v1));
        assert!(lower_exert_as_attacks_v1(&ctx_v6, &v3, &v3.handlers[0]).is_err());
        let blank_key = make_ability(&[CAP_EXERT_ATTACK], make_handler(1, "  "));
        assert!(lower_exert_as_attacks_v1(&ctx_v6, &blank_key, &blank_key.handlers[0]).is_err());
    }
}
