//! W8_HOOKLIST:
//! Additive Wave 8G submodule for energy payment costs across
//! activated abilities (`energy_payment`) and optional payment nodes
//! (`offer_optional_mana_payment` with `payment.kind == "energy"`).
//!
//! Verified against `verification/phase2/full/results.jsonl` and
//! `corpus_enriched_jsonl` (77 shards):
//! 1. `activation catalog retains unported payment or requirement field: energy_payment (missing from ActivationCost)`
//!    - Phase 2: 47 Commander-legal cards / 52 findings (2 solo).
//!    - Corpus: 49 cards / 54 `program.abilities[].costs` entries
//!      (amounts: 1=>13, 2=>13, 3=>12, 4=>4, 5=>2, 6=>5, 8=>5).
//!    - Co-occurring costs: `tap_source` (25), `sacrifice_source` (2),
//!      `exile_source` (1, `Gonti's Aether Heart`), nonzero `mana` (1,
//!      `Demon of Dark Schemes`), optional `activation_limit` (`"exhaust_once"`,
//!      1, `Peema Trailblazer`).
//! 2. `offer_optional_mana_payment` with `payment.kind == "energy"`
//!    - Corpus: 34 cards / 34 IR nodes (`player: "$controller"`,
//!      `payment.schema_version: 2`, `payment.predicate: null`,
//!      `payment.requirements: null`, amounts: 1=>8, 2=>19, 3=>6, 8=>1):
//!      - 28 standard (`effects`, node `schema_version: 2`)
//!      - 1 declined (`effects: []` + `declined_effects`, node `schema_version: 2`,
//!        `Rush of Inspiration // Crackling Falls`)
//!      - 2 `source` maintenance (node `schema_version: 3`, handled by `batch_ops.rs`)
//!      - 3 `reflexive_program` (node `schema_version: 4`, handled by `batch_ops.rs`)
//!
//! Note: `announced_x_symbols` (61 Commander-legal cards / 28 solo in Phase 2;
//! 0 overlap with `energy_payment`) is owned by `w8_ext_x_costs.rs`, not here.
//!
//! Strict `#[serde(deny_unknown_fields)]` on every typed spec, zero dropped
//! clauses, and explicit `schema_version >= 6` gating on every public parser.
//!
//! Hook status:
//! - Wired: `mod.rs` (`pub mod w8_energy_payment;`),
//!   `batch_ops.rs` (`parse_optional_energy_payment_spec`).
//! - Pending engine fields (see `engine_requests/w8_energy_payment.md`):
//!   - `ActivationCost.energy_payment: u16` (or `u32`) in
//!     `rust/rules-runtime/src/game/artifacts/activation.rs` + wire in
//!     `activations.rs` (`describe_unported_catalog_field`).
//!   - `OptionalPaymentCost::PayEnergy { amount: u16 }` in
//!     `rust/rules-runtime/src/game/artifacts/operation.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, allow_keys, exact_bool, exact_nonempty_str, exact_str,
    exact_u16, exact_u32, has_exact_keys, require_keys, require_v6_version_paren as require_v6,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8_ENERGY_SCHEMA_VERSION: u16 = 6;
pub(crate) const EXPECTED_OPTIONAL_ENERGY_NODE_SCHEMA_VERSION: u16 = 2;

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

const OPTIONAL_ENERGY_NODE_REQUIRED_KEYS: &[&str] =
    &["effects", "op", "payment", "player", "schema_version"];

const OPTIONAL_ENERGY_NODE_ALLOWED_KEYS: &[&str] = &[
    "declined_effects",
    "effects",
    "op",
    "payment",
    "player",
    "schema_version",
];

const OPTIONAL_ENERGY_PAYMENT_KEYS: [&str; 5] = [
    "amount",
    "kind",
    "predicate",
    "requirements",
    "schema_version",
];

// ---------------------------------------------------------------------------
// Closed dispositions & strict typed specs
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EnergyPaymentDisposition {
    /// Validated activation-cost `{E}` payment awaiting an `ActivationCost`
    /// field and runtime payment execution.
    PendingActivationCostField,
    /// Validated optional `{E}` payment node awaiting
    /// `OptionalPaymentCost::PayEnergy { amount }` and runtime execution.
    PendingOptionalPaymentVariant,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EnergyPaymentManaSpec {
    pub(crate) w: u16,
    pub(crate) u: u16,
    pub(crate) b: u16,
    pub(crate) r: u16,
    pub(crate) g: u16,
    pub(crate) c: u16,
    pub(crate) generic: u16,
}

impl EnergyPaymentManaSpec {
    pub(crate) fn is_zero(&self) -> bool {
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
pub(crate) struct ActivationEnergyCostSpec {
    pub(crate) schema_version: u16,
    pub(crate) energy_payment: u16,
    pub(crate) mana: EnergyPaymentManaSpec,
    pub(crate) tap_source: bool,
    pub(crate) sacrifice_source: bool,
    pub(crate) untap_source: bool,
    pub(crate) exile_source: bool,
    pub(crate) discard_source: bool,
    pub(crate) life_payment: u32,
    pub(crate) activation_limit: Option<String>,
    pub(crate) text: String,
    pub(crate) disposition: EnergyPaymentDisposition,
}

impl ActivationEnergyCostSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "ActivationEnergyCostSpec")?;
        if self.energy_payment == 0 {
            return Err(LoweringError::native(
                "ActivationEnergyCostSpec.energy_payment must be > 0",
            ));
        }
        if self.untap_source || self.discard_source {
            return Err(LoweringError::native(
                "ActivationEnergyCostSpec rejects unported untap/discard source flags",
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
pub(crate) struct OptionalEnergyPaymentInnerSpec {
    pub(crate) kind: String,
    pub(crate) amount: u16,
    pub(crate) schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalEnergyPaymentSpec {
    pub(crate) card_schema_version: u16,
    pub(crate) node_schema_version: u16,
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) payment: OptionalEnergyPaymentInnerSpec,
    /// Preserved verbatim so no downstream effect clause is ever dropped.
    pub(crate) effects: Vec<Value>,
    /// Optional declined branch preserved verbatim (`Rush of Inspiration // Crackling Falls`).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) declined_effects: Vec<Value>,
    pub(crate) disposition: EnergyPaymentDisposition,
}

impl OptionalEnergyPaymentSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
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
        if self.effects.is_empty() && self.declined_effects.is_empty() {
            return Err(LoweringError::native(
                "OptionalEnergyPaymentSpec requires non-empty effects or declined_effects",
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

fn parse_effect_object_array(
    value: &Value,
    label: &str,
) -> LoweringResult<Vec<Value>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?
        .clone();
    for (idx, item) in items.iter().enumerate() {
        if !item.is_object() {
            return Err(LoweringError::native(format!(
                "{label}[{idx}] must be an object"
            )));
        }
    }
    Ok(items)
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
pub(crate) fn parse_activation_energy_cost_spec(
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

    let energy_payment = exact_u16(
        &map["energy_payment"],
        "activation_energy_cost.energy_payment",
    )?;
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
        Some(v) => {
            Some(exact_nonempty_str(v, "activation_energy_cost.activation_limit")?.to_string())
        }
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
pub(crate) fn parse_optional_energy_payment_spec(
    card_schema_version: u16,
    raw: &Value,
) -> LoweringResult<OptionalEnergyPaymentSpec> {
    require_v6(card_schema_version, "optional_energy_payment")?;
    let map = require_keys(
        raw,
        OPTIONAL_ENERGY_NODE_REQUIRED_KEYS,
        "optional_energy_payment",
    )?;
    allow_keys(
        raw,
        OPTIONAL_ENERGY_NODE_ALLOWED_KEYS,
        "optional_energy_payment",
    )?;

    let op = exact_nonempty_str(&map["op"], "optional_energy_payment.op")?.to_string();
    let player = exact_nonempty_str(&map["player"], "optional_energy_payment.player")?.to_string();
    let node_schema_version = exact_u16(
        &map["schema_version"],
        "optional_energy_payment.schema_version",
    )?;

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
    let kind = exact_nonempty_str(&payment_map["kind"], "optional_energy_payment.payment.kind")?
        .to_string();
    let amount = exact_u16(
        &payment_map["amount"],
        "optional_energy_payment.payment.amount",
    )?;
    let payment_schema_version = exact_u16(
        &payment_map["schema_version"],
        "optional_energy_payment.payment.schema_version",
    )?;

    let effects = parse_effect_object_array(&map["effects"], "optional_energy_payment.effects")?;
    let declined_effects = match map.get("declined_effects") {
        Some(value) => {
            parse_effect_object_array(value, "optional_energy_payment.declined_effects")?
        }
        None => Vec::new(),
    };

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
        declined_effects,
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
    fn parses_salvation_colossus_and_gontis_aether_heart_exile_energy_costs() {
        let mut salvation = sample_activation_cost();
        salvation["energy_payment"] = json!(8);
        salvation["mana"] =
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 });
        salvation["text"] = json!("Pay eight {E}");
        let spec = parse_activation_energy_cost_spec(6, &salvation)
            .expect("Salvation Colossus energy cost should parse");
        assert_eq!(spec.energy_payment, 8);
        assert!(spec.mana.is_zero());
        assert!(!spec.exile_source);

        let mut gonti = salvation;
        gonti["exile_source"] = json!(true);
        gonti["text"] = json!("Pay eight {E}, Exile Gonti's Aether Heart");
        let spec = parse_activation_energy_cost_spec(6, &gonti)
            .expect("Gonti's Aether Heart energy + exile_source cost should parse");
        assert_eq!(spec.energy_payment, 8);
        assert!(spec.exile_source);
    }

    #[test]
    fn rejects_activation_energy_cost_unported_flags_and_clauses() {
        let mut untap = sample_activation_cost();
        untap["untap_source"] = json!(true);
        assert!(parse_activation_energy_cost_spec(6, &untap).is_err());

        let mut discard = sample_activation_cost();
        discard["discard_source"] = json!(true);
        assert!(parse_activation_energy_cost_spec(6, &discard).is_err());

        let mut life = sample_activation_cost();
        life["life_payment"] = json!(2);
        assert!(parse_activation_energy_cost_spec(6, &life).is_err());

        let mut zero_energy = sample_activation_cost();
        zero_energy["energy_payment"] = json!(0);
        assert!(parse_activation_energy_cost_spec(6, &zero_energy).is_err());

        let mut bad_limit = sample_activation_cost();
        bad_limit["activation_limit"] = json!("once_per_turn");
        assert!(parse_activation_energy_cost_spec(6, &bad_limit).is_err());

        let mut non_empty_choices = sample_activation_cost();
        non_empty_choices["choices"] = json!([{ "kind": "sacrifice" }]);
        assert!(parse_activation_energy_cost_spec(6, &non_empty_choices).is_err());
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
        assert!(spec.declined_effects.is_empty());
        assert_eq!(
            spec.disposition,
            EnergyPaymentDisposition::PendingOptionalPaymentVariant
        );
    }

    #[test]
    fn parses_optional_energy_payment_with_declined_effects() {
        let raw = json!({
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
            "effects": [],
            "declined_effects": [
                {
                    "actor": "$controller",
                    "count": 1,
                    "op": "discard_random_cards",
                    "players": ["$controller"]
                }
            ]
        });
        let spec = parse_optional_energy_payment_spec(6, &raw)
            .expect("Rush of Inspiration declined_effects shape should parse");
        assert_eq!(spec.payment.amount, 2);
        assert!(spec.effects.is_empty());
        assert_eq!(spec.declined_effects.len(), 1);
        assert_eq!(spec.declined_effects[0]["op"], "discard_random_cards");
    }

    #[test]
    fn rejects_optional_energy_payment_bad_kind_or_empty_effects() {
        let mut bad_kind = sample_optional_energy_node();
        bad_kind["payment"]["kind"] = json!("tickets");
        assert!(parse_optional_energy_payment_spec(6, &bad_kind).is_err());

        let mut empty_eff = sample_optional_energy_node();
        empty_eff["effects"] = json!([]);
        assert!(parse_optional_energy_payment_spec(6, &empty_eff).is_err());

        let mut both_empty = empty_eff;
        both_empty["declined_effects"] = json!([]);
        assert!(parse_optional_energy_payment_spec(6, &both_empty).is_err());

        let mut bad_declined_item = sample_optional_energy_node();
        bad_declined_item["declined_effects"] = json!(["not_an_object"]);
        assert!(parse_optional_energy_payment_spec(6, &bad_declined_item).is_err());

        let mut non_null_pred = sample_optional_energy_node();
        non_null_pred["payment"]["predicate"] = json!({"kind": "creature"});
        assert!(parse_optional_energy_payment_spec(6, &non_null_pred).is_err());

        let mut extra_key = sample_optional_energy_node();
        extra_key["payment"]["extra"] = json!(1);
        assert!(parse_optional_energy_payment_spec(6, &extra_key).is_err());

        assert!(parse_optional_energy_payment_spec(5, &sample_optional_energy_node()).is_err());
    }

    #[test]
    fn serde_round_trips_energy_payment_specs() {
        let act = parse_activation_energy_cost_spec(6, &sample_activation_cost())
            .expect("activation cost should parse");
        let act_json = serde_json::to_string(&act).expect("serialize activation cost");
        let act_back: ActivationEnergyCostSpec =
            serde_json::from_str(&act_json).expect("deserialize activation cost");
        assert_eq!(act, act_back);

        let opt = parse_optional_energy_payment_spec(6, &sample_optional_energy_node())
            .expect("optional payment should parse");
        let opt_json = serde_json::to_string(&opt).expect("serialize optional payment");
        let opt_back: OptionalEnergyPaymentSpec =
            serde_json::from_str(&opt_json).expect("deserialize optional payment");
        assert_eq!(opt, opt_back);
    }
}
