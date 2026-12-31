//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule for energy payment costs across
//! activated abilities (`energy_payment`) and optional payment nodes
//! (`offer_optional_mana_payment` with `payment.kind == "energy"`).
//!
//! Covers both mined families from `np_project_v6_wave7_final/results.jsonl`
//! joined against `corpus_enriched_jsonl` (see
//! `w8_reports/w8g_06_energy_payment.json`):
//! 1. `activation catalog retains unported payment or requirement field: energy_payment (missing from ActivationCost)`
//!    - 47 commander-legal cards / 52 findings / 52 `program.abilities[].costs`
//!      entries (amounts: 1=>13, 2=>13, 3=>12, 4=>4, 5=>2, 6=>5, 8=>3).
//!    - Co-occurring costs: `tap_source` (25), `sacrifice_source` (2),
//!      nonzero `mana` (1), optional `activation_limit` (`"exhaust_once"`, 1).
//! 2. `offer_optional_payment has unsupported payment kind \`energy\``
//!    - 27 commander-legal cards / 27 findings / 27 IR nodes.
//!    - All 27 use `op: "offer_optional_mana_payment"`, `player: "$controller"`,
//!      node `schema_version: 2`, `payment.schema_version: 2`,
//!      `payment.predicate: null`, `payment.requirements: null`, and positive
//!      integer `payment.amount` (1=>8, 2=>14, 3=>4, 8=>1).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_energy_payment;` alongside sibling `w8_*` modules.
//! 2. In `rust/rules-runtime/src/game/lowering/activations.rs`
//!    (`describe_unported_catalog_field`, line ~2452):
//!      When `ctx.schema_version >= 6` and `raw.get("energy_payment")` is a
//!      positive integer, validate via:
//!      `super::w8_energy_payment::parse_activation_energy_cost_spec(ctx.schema_version, raw)`
//!      (and track the resulting `ActivationEnergyCostSpec` until
//!      `ActivationCost` gains an `energy_payment` field).
//! 3. In `rust/rules-runtime/src/game/lowering/batch_ops.rs`
//!    (`parse_optional_payment_cost`, line ~200) and fallback in
//!    `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    (`lower_offer_optional_payment_with_w7`, line ~507):
//!      When `ctx.schema_version >= 6` and `payment.kind == "energy"`,
//!      validate via:
//!      `super::w8_energy_payment::parse_optional_energy_payment_spec(ctx.schema_version, node)`.
//! 4. In `rust/rules-runtime/src/game/artifacts/activation.rs` and `operation.rs`:
//!      Once runtime execution semantics are enabled, add `energy_payment: u16`
//!      (or `Option<u16>`) to `ActivationCost` and
//!      `OptionalPaymentCost::PayEnergy { amount: u16 }`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, allow_keys, exact_bool, exact_nonempty_str, exact_str,
    exact_u16, exact_u32, has_exact_keys, require_keys,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_ENERGY_SCHEMA_VERSION: u16 = 6;
pub const EXPECTED_OPTIONAL_ENERGY_NODE_SCHEMA_VERSION: u16 = 2;

const MANA_KEYS: [&str; 7] = ["W", "U", "B", "R", "G", "C", "GENERIC"];

const ACTIVATION_COST_REQUIRED_KEYS: &[&str] = &[
    "choices",
    "complex_symbols",
    "discard_source",
    "energy_payment",
    "exile_source",
    "life_payment",
    "loyalty_delta",
    "mana",
    "sacrifice_source",
    "source_counter_removal_cost",
    "tap_source",
    "text",
    "uncompiled_costs",
    "untap_source",
];

const ACTIVATION_COST_ALLOWED_KEYS: &[&str] = &[
    "activation_limit",
    "choices",
    "complex_symbols",
    "discard_source",
    "energy_payment",
    "exile_source",
    "life_payment",
    "loyalty_delta",
    "mana",
    "sacrifice_source",
    "source_counter_removal_cost",
    "tap_source",
    "text",
    "uncompiled_costs",
    "untap_source",
];

const OPTIONAL_ENERGY_NODE_KEYS: [&str; 5] =
    ["effects", "op", "payment", "player", "schema_version"];

const OPTIONAL_ENERGY_PAYMENT_KEYS: [&str; 5] =
    ["amount", "kind", "predicate", "requirements", "schema_version"];

// ---------------------------------------------------------------------------
// Closed dispositions & strict typed specs
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EnergyPaymentDisposition {
    /// Validated activation-cost `{E}` payment awaiting an `ActivationCost`
    /// field and runtime payment execution.
    PendingActivationCostField,
    /// Validated optional `{E}` payment node awaiting
    /// `OptionalPaymentCost::PayEnergy { amount }` and runtime execution.
    PendingOptionalPaymentVariant,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnergyPaymentManaSpec {
    pub w: u16,
    pub u: u16,
    pub b: u16,
    pub r: u16,
    pub g: u16,
    pub c: u16,
    pub generic: u16,
}

impl EnergyPaymentManaSpec {
    pub fn is_zero(&self) -> bool {
        self.w == 0
            && self.u == 0
            && self.b == 0
            && self.r == 0
            && self.g == 0
            && self.c == 0
            && self.generic == 0
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationEnergyCostSpec {
    pub schema_version: u16,
    pub energy_payment: u16,
    pub mana: EnergyPaymentManaSpec,
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub untap_source: bool,
    pub exile_source: bool,
    pub discard_source: bool,
    pub life_payment: u32,
    pub activation_limit: Option<String>,
    pub text: String,
    pub disposition: EnergyPaymentDisposition,
}

impl ActivationEnergyCostSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "ActivationEnergyCostSpec")?;
        if self.energy_payment == 0 {
            return Err(LoweringError::native(
                "ActivationEnergyCostSpec.energy_payment must be > 0",
            ));
        }
        if self.untap_source || self.exile_source || self.discard_source {
            return Err(LoweringError::native(
                "ActivationEnergyCostSpec rejects unported untap/exile/discard source flags",
            ));
        }
        if self.life_payment > 0 {
            return Err(LoweringError::native(
                "ActivationEnergyCostSpec does not yet combine life_payment with energy_payment",
            ));
        }
        if let Some(limit) = self.activation_limit.as_deref() {
            if limit != "exhaust_once" {
                return Err(LoweringError::native(format!(
                    "ActivationEnergyCostSpec has unsupported activation_limit `{limit}`"
                )));
            }
        }
        if self.disposition != EnergyPaymentDisposition::PendingActivationCostField {
            return Err(LoweringError::native(
                "ActivationEnergyCostSpec must carry PendingActivationCostField disposition",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalEnergyPaymentInnerSpec {
    pub kind: String,
    pub amount: u16,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalEnergyPaymentSpec {
    pub card_schema_version: u16,
    pub node_schema_version: u16,
    pub op: String,
    pub player: String,
    pub payment: OptionalEnergyPaymentInnerSpec,
    /// Preserved verbatim so no downstream effect clause is ever dropped.
    pub effects: Vec<Value>,
    pub disposition: EnergyPaymentDisposition,
}

impl OptionalEnergyPaymentSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.card_schema_version, "OptionalEnergyPaymentSpec")?;
        if self.node_schema_version != EXPECTED_OPTIONAL_ENERGY_NODE_SCHEMA_VERSION {
            return Err(LoweringError::native(format!(
                "OptionalEnergyPaymentSpec.node_schema_version must be {}",
                EXPECTED_OPTIONAL_ENERGY_NODE_SCHEMA_VERSION
            )));
        }
        if self.op != "offer_optional_mana_payment" {
            return Err(LoweringError::native(format!(
                "OptionalEnergyPaymentSpec has unexpected op `{}`",
                self.op
            )));
        }
        if self.player != "$controller" {
            return Err(LoweringError::native(format!(
                "OptionalEnergyPaymentSpec has unsupported player `{}`",
                self.player
            )));
        }
        if self.payment.kind != "energy" {
            return Err(LoweringError::native(format!(
                "OptionalEnergyPaymentSpec has unsupported payment.kind `{}`",
                self.payment.kind
            )));
        }
        if self.payment.amount == 0 {
            return Err(LoweringError::native(
                "OptionalEnergyPaymentSpec.payment.amount must be > 0",
            ));
        }
        if self.payment.schema_version != EXPECTED_OPTIONAL_ENERGY_NODE_SCHEMA_VERSION {
            return Err(LoweringError::native(format!(
                "OptionalEnergyPaymentSpec.payment.schema_version must be {}",
                EXPECTED_OPTIONAL_ENERGY_NODE_SCHEMA_VERSION
            )));
        }
        if self.effects.is_empty() {
            return Err(LoweringError::native(
                "OptionalEnergyPaymentSpec.effects must be non-empty",
            ));
        }
        if self.disposition != EnergyPaymentDisposition::PendingOptionalPaymentVariant {
            return Err(LoweringError::native(
                "OptionalEnergyPaymentSpec must carry PendingOptionalPaymentVariant disposition",
            ));
        }
        Ok(())
    }
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_ENERGY_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_ENERGY_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_empty_array(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    if !arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be empty (unported clauses cannot be dropped)"
        )));
    }
    Ok(())
}

fn require_null(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Null) => Ok(()),
        _ => Err(LoweringError::native(format!("{label}.{key} must be null"))),
    }
}

fn parse_mana_spec(value: &Value, label: &str) -> LoweringResult<EnergyPaymentManaSpec> {
    let map = has_exact_keys(value, &MANA_KEYS, label)?;
    Ok(EnergyPaymentManaSpec {
        w: exact_u16(&map["W"], &format!("{label}.W"))?,
        u: exact_u16(&map["U"], &format!("{label}.U"))?,
        b: exact_u16(&map["B"], &format!("{label}.B"))?,
        r: exact_u16(&map["R"], &format!("{label}.R"))?,
        g: exact_u16(&map["G"], &format!("{label}.G"))?,
        c: exact_u16(&map["C"], &format!("{label}.C"))?,
        generic: exact_u16(&map["GENERIC"], &format!("{label}.GENERIC"))?,
    })
}

// ---------------------------------------------------------------------------
// Public entrypoints
// ---------------------------------------------------------------------------

/// Parse and strictly validate an `abilities[].costs` object carrying a
/// positive `energy_payment` field.
pub fn parse_activation_energy_cost_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<ActivationEnergyCostSpec> {
    require_v6(schema_version, "activation_energy_cost")?;
    let map = require_keys(raw, ACTIVATION_COST_REQUIRED_KEYS, "activation_energy_cost")?;
    allow_keys(raw, ACTIVATION_COST_ALLOWED_KEYS, "activation_energy_cost")?;

    require_empty_array(map, "choices", "activation_energy_cost")?;
    require_empty_array(map, "complex_symbols", "activation_energy_cost")?;
    require_empty_array(map, "uncompiled_costs", "activation_energy_cost")?;
    require_null(map, "loyalty_delta", "activation_energy_cost")?;
    require_null(map, "source_counter_removal_cost", "activation_energy_cost")?;

    let energy_payment = exact_u16(&map["energy_payment"], "activation_energy_cost.energy_payment")?;
    let mana = parse_mana_spec(&map["mana"], "activation_energy_cost.mana")?;
    let tap_source = exact_bool(&map["tap_source"], "activation_energy_cost.tap_source")?;
    let sacrifice_source = exact_bool(
        &map["sacrifice_source"],
        "activation_energy_cost.sacrifice_source",
    )?;
    let untap_source = exact_bool(&map["untap_source"], "activation_energy_cost.untap_source")?;
    let exile_source = exact_bool(&map["exile_source"], "activation_energy_cost.exile_source")?;
    let discard_source = exact_bool(
        &map["discard_source"],
        "activation_energy_cost.discard_source",
    )?;
    let life_payment = exact_u32(&map["life_payment"], "activation_energy_cost.life_payment")?;
    let activation_limit = match map.get("activation_limit") {
        Some(v) => Some(
            exact_nonempty_str(v, "activation_energy_cost.activation_limit")?.to_string(),
        ),
        None => None,
    };
    let text = exact_str(&map["text"], "activation_energy_cost.text")?.to_string();

    let spec = ActivationEnergyCostSpec {
        schema_version,
        energy_payment,
        mana,
        tap_source,
        sacrifice_source,
        untap_source,
        exile_source,
        discard_source,
        life_payment,
        activation_limit,
        text,
        disposition: EnergyPaymentDisposition::PendingActivationCostField,
    };
    spec.validate()?;
    Ok(spec)
}

/// Parse and strictly validate an `offer_optional_mana_payment` IR node whose
/// `payment.kind` is `"energy"`.
pub fn parse_optional_energy_payment_spec(
    card_schema_version: u16,
    raw: &Value,
) -> LoweringResult<OptionalEnergyPaymentSpec> {
    require_v6(card_schema_version, "optional_energy_payment")?;
    let map = has_exact_keys(raw, &OPTIONAL_ENERGY_NODE_KEYS, "optional_energy_payment")?;

    let op = exact_nonempty_str(&map["op"], "optional_energy_payment.op")?.to_string();
    let player = exact_nonempty_str(&map["player"], "optional_energy_payment.player")?.to_string();
    let node_schema_version =
        exact_u16(&map["schema_version"], "optional_energy_payment.schema_version")?;

    let payment_map = has_exact_keys(
        &map["payment"],
        &OPTIONAL_ENERGY_PAYMENT_KEYS,
        "optional_energy_payment.payment",
    )?;
    require_null(payment_map, "predicate", "optional_energy_payment.payment")?;
    require_null(
        payment_map,
        "requirements",
        "optional_energy_payment.payment",
    )?;
    let kind =
        exact_nonempty_str(&payment_map["kind"], "optional_energy_payment.payment.kind")?
            .to_string();
    let amount = exact_u16(
        &payment_map["amount"],
        "optional_energy_payment.payment.amount",
    )?;
    let payment_schema_version = exact_u16(
        &payment_map["schema_version"],
        "optional_energy_payment.payment.schema_version",
    )?;

    let effects = map["effects"]
        .as_array()
        .ok_or_else(|| LoweringError::native("optional_energy_payment.effects must be an array"))?
        .clone();
    for (idx, item) in effects.iter().enumerate() {
        if !item.is_object() {
            return Err(LoweringError::native(format!(
                "optional_energy_payment.effects[{idx}] must be an object"
            )));
        }
    }

    let spec = OptionalEnergyPaymentSpec {
        card_schema_version,
        node_schema_version,
        op,
        player,
        payment: OptionalEnergyPaymentInnerSpec {
            kind,
            amount,
            schema_version: payment_schema_version,
        },
        effects,
        disposition: EnergyPaymentDisposition::PendingOptionalPaymentVariant,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_activation_cost() -> Value {
        json!({
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 4,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 2 },
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": false,
            "text": "{2}{B}, Pay {E}{E}{E}{E}",
            "uncompiled_costs": [],
            "untap_source": false
        })
    }

    fn sample_optional_energy_node() -> Value {
        json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "energy",
                "amount": 2,
                "predicate": null,
                "requirements": null,
                "schema_version": 2
            },
            "effects": [
                {
                    "op": "place_counters",
                    "amount": 1,
                    "card": "$source.zone_object",
                    "counter": "+1/+1",
                    "source": "$source"
                }
            ]
        })
    }

    #[test]
    fn parses_activation_energy_cost_with_mana() {
        let spec = parse_activation_energy_cost_spec(6, &sample_activation_cost())
            .expect("valid v6 energy activation cost should parse");
        assert_eq!(spec.energy_payment, 4);
        assert_eq!(spec.mana.b, 1);
        assert_eq!(spec.mana.generic, 2);
        assert!(!spec.mana.is_zero());
        assert_eq!(spec.activation_limit, None);
        assert_eq!(
            spec.disposition,
            EnergyPaymentDisposition::PendingActivationCostField
        );
    }

    #[test]
    fn parses_activation_energy_cost_with_exhaust_once_limit() {
        let mut raw = sample_activation_cost();
        raw["energy_payment"] = json!(6);
        raw["activation_limit"] = json!("exhaust_once");
        raw["mana"] = json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 });
        raw["text"] = json!("Pay six {E}");
        let spec = parse_activation_energy_cost_spec(6, &raw)
            .expect("exhaust_once activation energy cost should parse");
        assert_eq!(spec.energy_payment, 6);
        assert!(spec.mana.is_zero());
        assert_eq!(spec.activation_limit.as_deref(), Some("exhaust_once"));
    }

    #[test]
    fn rejects_activation_energy_cost_unknown_key_or_pre_v6() {
        let pre_v6 = parse_activation_energy_cost_spec(5, &sample_activation_cost());
        assert!(pre_v6.is_err(), "schema_version < 6 must be rejected");

        let mut extra = sample_activation_cost();
        extra["unexpected_field"] = json!(true);
        let err = parse_activation_energy_cost_spec(6, &extra);
        assert!(err.is_err(), "unknown key must be rejected");
    }

    #[test]
    fn parses_optional_energy_payment_preserving_effects() {
        let raw = sample_optional_energy_node();
        let spec = parse_optional_energy_payment_spec(6, &raw)
            .expect("valid v6 optional energy payment node should parse");
        assert_eq!(spec.op, "offer_optional_mana_payment");
        assert_eq!(spec.player, "$controller");
        assert_eq!(spec.payment.kind, "energy");
        assert_eq!(spec.payment.amount, 2);
        assert_eq!(spec.effects.len(), 1);
        assert_eq!(spec.effects[0]["op"], "place_counters");
        assert_eq!(
            spec.disposition,
            EnergyPaymentDisposition::PendingOptionalPaymentVariant
        );
    }

    #[test]
    fn rejects_optional_energy_payment_bad_kind_or_empty_effects() {
        let mut bad_kind = sample_optional_energy_node();
        bad_kind["payment"]["kind"] = json!("tickets");
        assert!(parse_optional_energy_payment_spec(6, &bad_kind).is_err());

        let mut empty_eff = sample_optional_energy_node();
        empty_eff["effects"] = json!([]);
        assert!(parse_optional_energy_payment_spec(6, &empty_eff).is_err());

        let mut extra_key = sample_optional_energy_node();
        extra_key["payment"]["extra"] = json!(1);
        assert!(parse_optional_energy_payment_spec(6, &extra_key).is_err());
    }
}
