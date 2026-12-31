//! `choose_option` `venture` and `fixed_self_counter_keyword_action` `monstrosity`
//! parsing and fail-closed lowering.
//!
//! Extracted verbatim from `w8_inst_emblems_choice.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_i32, exact_keys as has_exact_keys,
    exact_nonempty_str, exact_str, exact_u16, exact_u32, require_v6_version as require_v6,
    require_version_one,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const OP_CHOOSE_OPTION: &str = "choose_option";
pub(crate) const OP_FIXED_SELF_COUNTER_KEYWORD_ACTION: &str = "fixed_self_counter_keyword_action";
pub(crate) const ACTION_MONSTROSITY: &str = "monstrosity";

pub(crate) const REF_CONTROLLER: &str = "$controller";
pub(crate) const REF_SOURCE: &str = "$source";

const VENTURE_OUTER_KEYS: &[&str] = &["op", "player", "venture"];
const VENTURE_INNER_KEYS: &[&str] = &["mode", "schema_version"];

const MONSTROSITY_OUTER_KEYS: &[&str] = &["action", "amount", "op", "source"];
const PUBLIC_QUERY_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "coefficient",
    "kind",
    "quantity",
    "schema_version",
];

// ---------------------------------------------------------------------------
// Shared validation helpers
// ---------------------------------------------------------------------------

#[inline]
fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut actual: Vec<&str> = map.keys().map(String::as_str).collect();
        actual.sort_unstable();
        let mut want = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label}: unexpected key set {actual:?}, expected exact keys {want:?}"
        )));
    }
    Ok(())
}

#[inline]
fn require_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label}: missing required field `{key}`")))
}

// ---------------------------------------------------------------------------
// 3. `choose_option` `venture`
// ---------------------------------------------------------------------------

/// Inner `venture` payload (exact keys: `mode`, `schema_version`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct VenturePayloadSpec {
    pub(crate) mode: String,
    pub(crate) schema_version: u16,
}

/// Strict typed specification for `{"op": "choose_option", "player": "$controller", "venture": ...}`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChooseOptionVentureSpec {
    pub(crate) player: String,
    pub(crate) venture: VenturePayloadSpec,
}

impl ChooseOptionVentureSpec {
    pub(crate) fn missing_variant_diagnostic(&self) -> &'static str {
        "`choose_option` has unsupported field or marker subsystem `venture` (requires Operation::VentureIntoDungeon)"
    }
}

/// Parse and strictly validate a `choose_option` `venture` instruction node.
pub(crate) fn parse_choose_option_venture(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseOptionVentureSpec> {
    require_v6(schema_version, "choose_option `venture`")?;
    require_exact_keys(map, VENTURE_OUTER_KEYS, "choose_option `venture`")?;
    if exact_str(
        require_field(map, "op", "choose_option `venture`")?,
        "choose_option.op",
    )? != OP_CHOOSE_OPTION
    {
        return Err(LoweringError::native("expected op `choose_option`"));
    }
    let player = exact_str(
        require_field(map, "player", "choose_option `venture`")?,
        "choose_option.player",
    )?;
    if player != REF_CONTROLLER {
        return Err(LoweringError::native(format!(
            "choose_option `venture`: expected player `$controller`, got `{player}`"
        )));
    }
    let venture_map = require_field(map, "venture", "choose_option `venture`")?
        .as_object()
        .ok_or_else(|| LoweringError::native("choose_option.venture must be a JSON object"))?;
    require_exact_keys(venture_map, VENTURE_INNER_KEYS, "choose_option.venture")?;
    let mode = exact_str(
        require_field(venture_map, "mode", "choose_option.venture")?,
        "choose_option.venture.mode",
    )?;
    if mode != "ordinary" {
        return Err(LoweringError::native(format!(
            "choose_option.venture.mode: expected `ordinary`, got `{mode}`"
        )));
    }
    require_version_one(
        require_field(venture_map, "schema_version", "choose_option.venture")?,
        "choose_option.venture.schema_version",
    )?;
    Ok(ChooseOptionVentureSpec {
        player: player.to_owned(),
        venture: VenturePayloadSpec {
            mode: mode.to_owned(),
            schema_version: 1,
        },
    })
}

/// Fail-closed lowering entrypoint ready to hook into `w7_inst_modal_choice::lower_choose_option_w7`.
pub(crate) fn lower_choose_option_venture(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_choose_option_venture(ctx.schema_version, map)?;
    Err(LoweringError::native(spec.missing_variant_diagnostic()))
}

// ---------------------------------------------------------------------------
// 4. `fixed_self_counter_keyword_action` `monstrosity`
// ---------------------------------------------------------------------------

/// `amount` field for `monstrosity` (28 fixed `u32` + 1 dynamic `public_query_effect_amount`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum MonstrosityAmountSpec {
    Fixed(u32),
    PublicQueryEffectAmount {
        binding_id: String,
        coefficient: i32,
        quantity_json: Value,
        schema_version: u16,
    },
}

/// Strict typed specification for `fixed_self_counter_keyword_action` `monstrosity`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct MonstrositySpec {
    pub(crate) source: String,
    pub(crate) amount: MonstrosityAmountSpec,
}

impl MonstrositySpec {
    pub(crate) fn missing_variant_diagnostic(&self) -> &'static str {
        "fixed_self_counter_keyword_action `monstrosity` is unrepresented; requires monstrous permanent designation + `Operation::Monstrosity { amount }`"
    }
}

/// Parse and strictly validate a `fixed_self_counter_keyword_action` `monstrosity` node.
pub(crate) fn parse_monstrosity(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<MonstrositySpec> {
    require_v6(schema_version, "monstrosity")?;
    require_exact_keys(map, MONSTROSITY_OUTER_KEYS, "monstrosity")?;
    if exact_str(require_field(map, "op", "monstrosity")?, "monstrosity.op")?
        != OP_FIXED_SELF_COUNTER_KEYWORD_ACTION
    {
        return Err(LoweringError::native(
            "expected op `fixed_self_counter_keyword_action`",
        ));
    }
    if exact_str(
        require_field(map, "action", "monstrosity")?,
        "monstrosity.action",
    )? != ACTION_MONSTROSITY
    {
        return Err(LoweringError::native("expected action `monstrosity`"));
    }
    let source = exact_str(
        require_field(map, "source", "monstrosity")?,
        "monstrosity.source",
    )?;
    if source != REF_SOURCE {
        return Err(LoweringError::native(format!(
            "monstrosity.source: expected `$source`, got `{source}`"
        )));
    }
    let amount_val = require_field(map, "amount", "monstrosity")?;
    let amount = if let Some(obj) = amount_val.as_object() {
        require_exact_keys(obj, PUBLIC_QUERY_AMOUNT_KEYS, "monstrosity.amount")?;
        if exact_str(
            require_field(obj, "kind", "monstrosity.amount")?,
            "monstrosity.amount.kind",
        )? != "public_query_effect_amount"
        {
            return Err(LoweringError::native(
                "monstrosity.amount.kind must be `public_query_effect_amount`",
            ));
        }
        let amt_sv = exact_u16(
            require_field(obj, "schema_version", "monstrosity.amount")?,
            "monstrosity.amount.schema_version",
        )?;
        if amt_sv != 2 {
            return Err(LoweringError::native(format!(
                "monstrosity.amount: expected schema_version 2, got {amt_sv}"
            )));
        }
        let quantity = require_field(obj, "quantity", "monstrosity.amount")?;
        if !quantity.is_object() {
            return Err(LoweringError::native(
                "monstrosity.amount.quantity must be a JSON object",
            ));
        }
        MonstrosityAmountSpec::PublicQueryEffectAmount {
            binding_id: exact_nonempty_str(
                require_field(obj, "binding_id", "monstrosity.amount")?,
                "monstrosity.amount.binding_id",
            )?
            .to_owned(),
            coefficient: exact_i32(
                require_field(obj, "coefficient", "monstrosity.amount")?,
                "monstrosity.amount.coefficient",
            )?,
            quantity_json: quantity.clone(),
            schema_version: amt_sv,
        }
    } else {
        let n = exact_u32(amount_val, "monstrosity.amount")?;
        if n == 0 {
            return Err(LoweringError::native(
                "monstrosity.amount must be a positive integer",
            ));
        }
        MonstrosityAmountSpec::Fixed(n)
    };

    Ok(MonstrositySpec {
        source: source.to_owned(),
        amount,
    })
}

/// Fail-closed lowering entrypoint ready to hook into `w9_counters_sets::lower_adapt`.
pub(crate) fn lower_monstrosity(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_monstrosity(ctx.schema_version, map)?;
    Err(LoweringError::native(spec.missing_variant_diagnostic()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().cloned().expect("expected object")
    }

    #[test]
    fn test_choose_option_venture_valid_and_rejects() {
        let valid = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": {"mode": "ordinary", "schema_version": 1}
        }));
        let parsed = parse_choose_option_venture(6, &valid).expect("valid venture");
        assert_eq!(parsed.player, "$controller");
        assert_eq!(parsed.venture.mode, "ordinary");

        let bad_mode = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": {"mode": "initiative", "schema_version": 1}
        }));
        assert!(parse_choose_option_venture(6, &bad_mode).is_err());
    }

    #[test]
    fn test_monstrosity_fixed_and_dynamic_and_rejects() {
        let fixed = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 3
        }));
        assert_eq!(
            parse_monstrosity(6, &fixed).unwrap(),
            MonstrositySpec {
                source: "$source".into(),
                amount: MonstrosityAmountSpec::Fixed(3),
            }
        );

        let dynamic = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "front:front:n2:quantity:x:controlled-creature-counter-monstrosity",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {"reduction": "total_counters"},
                "schema_version": 2
            }
        }));
        assert!(matches!(
            parse_monstrosity(6, &dynamic).unwrap().amount,
            MonstrosityAmountSpec::PublicQueryEffectAmount {
                coefficient: 1,
                schema_version: 2,
                ..
            }
        ));

        let zero = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 0
        }));
        assert!(parse_monstrosity(6, &zero).is_err());
    }

    #[test]
    fn test_schema_v6_gating_and_deny_unknown_fields() {
        let venture = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": {"mode": "ordinary", "schema_version": 1}
        }));
        assert!(parse_choose_option_venture(5, &venture).is_err());

        let mut venture_extra = venture;
        venture_extra.insert("extra".into(), json!(true));
        assert!(parse_choose_option_venture(6, &venture_extra).is_err());

        let monstrosity = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 4
        }));
        assert!(parse_monstrosity(5, &monstrosity).is_err());
        let mut mono_extra = monstrosity;
        mono_extra.insert("unexpected".into(), json!(1));
        assert!(parse_monstrosity(6, &mono_extra).is_err());

        assert!(
            serde_json::from_value::<VenturePayloadSpec>(json!({
                "mode": "ordinary",
                "schema_version": 1,
                "extra": 1
            }))
            .is_err()
        );
    }
}
