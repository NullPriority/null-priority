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

/// Ordered resolution step required by CR 701.31a for `monstrosity`.
///
/// The permanent must first be checked for an existing `monstrous_value`
/// designation (NOT `+1/+1` counters). If not yet monstrous, `+1/+1` counters
/// are placed (subject to replacement effects) and then the permanent receives
/// its once-only `BecomeMonstrous(n)` designation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum MonstrosityStep {
    /// Put `amount` `+1/+1` counters on `$source` (replacement effects apply).
    PutPlusOnePlusOneCounters,
    /// Commit `PermanentStatusChange::BecomeMonstrous(amount)` on `$source`.
    DesignateMonstrous,
}

/// Typed CR 701.31a resolution contract for a validated `monstrosity` node.
///
/// Encodes the exact ordering and runtime prerequisites so future
/// `Operation::Monstrosity` lowering cannot accidentally regress to
/// `adapt`-style counter checks or drop `Maester Seymour`'s dynamic query.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct MonstrosityResolutionContract {
    /// Already-monstrous permanent is a no-op (never gated by `+1/+1` counters).
    pub(crate) already_monstrous_noop: bool,
    /// Exact resolution ordering: counters first, then designation.
    pub(crate) steps: [MonstrosityStep; 2],
    /// Even an evaluated amount of `0` designates the permanent monstrous once.
    pub(crate) zero_amount_designates: bool,
    /// True for dynamic `public_query_effect_amount` (`Maester Seymour`).
    pub(crate) requires_public_query_total_counters: bool,
}

impl MonstrositySpec {
    pub(crate) fn resolution_contract(&self) -> MonstrosityResolutionContract {
        MonstrosityResolutionContract {
            already_monstrous_noop: true,
            steps: [
                MonstrosityStep::PutPlusOnePlusOneCounters,
                MonstrosityStep::DesignateMonstrous,
            ],
            zero_amount_designates: true,
            requires_public_query_total_counters: matches!(
                self.amount,
                MonstrosityAmountSpec::PublicQueryEffectAmount { .. }
            ),
        }
    }

    pub(crate) fn missing_variant_diagnostic(&self) -> &'static str {
        match self.amount {
            MonstrosityAmountSpec::Fixed(_) => {
                "fixed_self_counter_keyword_action `monstrosity` is unrepresented; requires monstrous permanent designation + `Operation::Monstrosity { amount }`"
            }
            MonstrosityAmountSpec::PublicQueryEffectAmount { .. } => {
                "fixed_self_counter_keyword_action `monstrosity` is unrepresented; requires monstrous permanent designation + `Operation::Monstrosity { amount }` + `QueryReduction::TotalCounters` for `public_query_effect_amount`"
            }
        }
    }
}

#[inline]
fn reject_monstrosity_targets(targets: &[TargetRequirement]) -> LoweringResult<()> {
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "monstrosity does not accept target slots",
        ));
    }
    Ok(())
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

/// Fail-closed lowering entrypoint called from `instructions::counters_tokens::adapt::lower_adapt`.
pub(crate) fn lower_monstrosity(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_monstrosity(ctx.schema_version, map)?;
    reject_monstrosity_targets(targets)?;
    match spec.amount {
        MonstrosityAmountSpec::Fixed(amount) => Ok(Operation::Monstrosity { amount }),
        MonstrosityAmountSpec::PublicQueryEffectAmount { coefficient, quantity_json, .. }
            if coefficient == 1 && quantity_json == serde_json::json!({
                "counter_name":null,"exclude_attached_object":false,"exclude_source":false,"mana_colors":[],
                "multiplier":1,"offset":0,"reduction":"total_counters","schema_version":2,"scope":"controller_zone",
                "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
                    "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],
                    "supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]}
            }) && ctx.current_ability.is_some_and(|ability| ability.event == "activate"
                && ability.active_zone == "battlefield" && ability.effects.len() == 1
                && ability.has_capability("keyword_action.monstrosity.controlled_creature_counters")
                && ability.has_capability("quantity_expression.public_counter_total")) =>
            Ok(Operation::MonstrosityFromControlledCreatureCounters),
        MonstrosityAmountSpec::PublicQueryEffectAmount { .. } => {
            Err(LoweringError::native(spec.missing_variant_diagnostic()))
        }
    }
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
    fn monstrosity_action_keeps_trigger_condition_out_of_the_action() {
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut node = as_map(json!({
            "op":"fixed_self_counter_keyword_action", "action":"monstrosity",
            "source":"$source", "amount":3
        }));
        assert!(matches!(
            lower_monstrosity(&ctx, &node, &[], &mut Vec::new()).unwrap(),
            Operation::Monstrosity { amount: 3 }
        ));
        assert!(lower_monstrosity(&ctx, &node, &[TargetRequirement::Player], &mut Vec::new()).is_err());
        node.insert("event_condition".into(), json!({"field":"card","op":"eq","value":"$source.ref"}));
        assert!(lower_monstrosity(&ctx, &node, &[], &mut Vec::new()).is_err());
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

    #[test]
    fn test_monstrosity_resolution_contract_ordering_and_noop() {
        let fixed_node = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 1
        }));
        let fixed_spec = parse_monstrosity(6, &fixed_node).expect("valid fixed monstrosity");
        let fixed_contract = fixed_spec.resolution_contract();
        assert!(fixed_contract.already_monstrous_noop);
        assert_eq!(
            fixed_contract.steps,
            [
                MonstrosityStep::PutPlusOnePlusOneCounters,
                MonstrosityStep::DesignateMonstrous,
            ]
        );
        assert!(fixed_contract.zero_amount_designates);
        assert!(!fixed_contract.requires_public_query_total_counters);
        assert!(!fixed_spec
            .missing_variant_diagnostic()
            .contains("QueryReduction::TotalCounters"));
        assert!(reject_monstrosity_targets(&[]).is_ok());

        let dynamic_node = as_map(json!({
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
        let dynamic_spec =
            parse_monstrosity(6, &dynamic_node).expect("valid dynamic monstrosity");
        let dynamic_contract = dynamic_spec.resolution_contract();
        assert!(dynamic_contract.already_monstrous_noop);
        assert_eq!(
            dynamic_contract.steps,
            [
                MonstrosityStep::PutPlusOnePlusOneCounters,
                MonstrosityStep::DesignateMonstrous,
            ]
        );
        assert!(dynamic_contract.zero_amount_designates);
        assert!(dynamic_contract.requires_public_query_total_counters);
        assert!(dynamic_spec
            .missing_variant_diagnostic()
            .contains("QueryReduction::TotalCounters"));
    }

    #[test]
    fn test_monstrosity_malformed_and_v6_gate() {
        let valid = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 3
        }));
        assert!(parse_monstrosity(5, &valid).is_err());

        let bad_op = as_map(json!({
            "op": "adapt",
            "source": "$source",
            "action": "monstrosity",
            "amount": 3
        }));
        assert!(parse_monstrosity(6, &bad_op).is_err());

        let bad_action = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "adapt",
            "amount": 3
        }));
        assert!(parse_monstrosity(6, &bad_action).is_err());

        let bad_source = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$target",
            "action": "monstrosity",
            "amount": 3
        }));
        assert!(parse_monstrosity(6, &bad_source).is_err());

        let bad_dyn_kind = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "b",
                "coefficient": 1,
                "kind": "other_kind",
                "quantity": {"reduction": "total_counters"},
                "schema_version": 2
            }
        }));
        assert!(parse_monstrosity(6, &bad_dyn_kind).is_err());

        let bad_dyn_sv = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "b",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {"reduction": "total_counters"},
                "schema_version": 1
            }
        }));
        assert!(parse_monstrosity(6, &bad_dyn_sv).is_err());

        let bad_dyn_qty = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "b",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": "not_an_object",
                "schema_version": 2
            }
        }));
        assert!(parse_monstrosity(6, &bad_dyn_qty).is_err());
    }
}
