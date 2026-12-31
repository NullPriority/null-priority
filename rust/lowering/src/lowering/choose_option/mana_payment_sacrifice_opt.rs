//! Optional mana-payment specs, strict JSON validation helpers, and parsers
//! split from `w8_inst_sacrifice_opt` for `offer_optional_mana_payment (sacrifice source)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, exact_bool, exact_str, exact_u16, exact_u32,
    require_v6_version as require_v6,
};
use _np_rules_native::game::artifacts::ManaCost;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::recipient::RecipientRef;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub(crate) const OP_NAME: &str = "offer_optional_mana_payment";
pub(crate) const SOURCE_SENTINEL: &str = "$source.zone_object";
pub(crate) const CONTROLLER_SENTINEL: &str = "$controller";

pub(crate) const MANA_COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
const MANA_ALL_KEYS: [&str; 7] = ["W", "U", "B", "R", "G", "C", "GENERIC"];

const STANDARD_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
pub(crate) const PAYMENT_KEYS: &[&str] = &[
    "amount",
    "kind",
    "predicate",
    "requirements",
    "schema_version",
];
const ALT_MANA_OUTER_KEYS: &[&str] = &[
    "alternative_mana_price",
    "op",
    "player",
    "schema_version",
    "source",
];
const ALT_MANA_INNER_KEYS: &[&str] = &["colors", "schema_version"];
const SOURCE_ATTACHMENT_OUTER_KEYS: &[&str] = &[
    "cost",
    "declined_effects",
    "effects",
    "op",
    "payment",
    "player",
    "schema_version",
    "source",
];
const SOURCE_ATTACHMENT_INNER_KEYS: &[&str] =
    &["kind", "relation", "required_card_type", "schema_version"];
const EXPECTED_PREDICATE_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

// ---------------------------------------------------------------------------
// Strict typed specs (all #[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

/// Validated standard mana-payment-unless-sacrifice-source spec (sv=3, 55 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ManaUnlessSacrificeSourceSpec {
    pub(crate) schema_version: u16,
    pub(crate) player: String,
    pub(crate) source: String,
    pub(crate) payment_schema_version: u16,
    pub(crate) amount: u32,
    pub(crate) generic: u16,
    pub(crate) colored: [u16; 6],
}

impl ManaUnlessSacrificeSourceSpec {
    pub(crate) fn mana_cost(&self) -> ManaCost {
        ManaCost {
            generic: self.generic,
            colored: self.colored,
        }
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 3 {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires schema_version 3, got {}",
                self.schema_version
            )));
        }
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires player `{CONTROLLER_SENTINEL}`, got `{}`",
                self.player
            )));
        }
        if self.source != SOURCE_SENTINEL {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires source `{SOURCE_SENTINEL}`, got `{}`",
                self.source
            )));
        }
        if self.payment_schema_version != 2 {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires payment.schema_version 2, got {}",
                self.payment_schema_version
            )));
        }
        if self.amount != 1 {
            return Err(err(format!(
                "mana-unless-sacrifice-source requires payment.amount 1, got {}",
                self.amount
            )));
        }
        if self.generic == 0 && self.colored == [0; 6] {
            return Err(err(
                "mana-unless-sacrifice-source payment requirements must be non-zero",
            ));
        }
        Ok(())
    }

    pub(crate) fn into_operation(self) -> LoweringResult<Operation> {
        self.validate()?;
        let op = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: self.mana_cost(),
            then_body: Vec::new(),
            else_body: vec![Operation::SacrificeSource],
        };
        op.validate().map_err(|e| {
            err(format!(
                "invalid OfferOptionalManaPayment(SacrificeSource) operation: {e}"
            ))
        })?;
        Ok(op)
    }
}

/// Cumulative upkeep with alternative single-color mana choice (sv=9, 4 nodes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AlternativeManaPriceSpec {
    pub(crate) schema_version: u16,
    pub(crate) inner_schema_version: u16,
    pub(crate) player: String,
    pub(crate) source: String,
    pub(crate) colors: Vec<String>,
}

impl AlternativeManaPriceSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 9 {
            return Err(err(format!(
                "alternative_mana_price requires schema_version 9, got {}",
                self.schema_version
            )));
        }
        if self.inner_schema_version != 1 {
            return Err(err(format!(
                "alternative_mana_price.schema_version must be 1, got {}",
                self.inner_schema_version
            )));
        }
        require_controller_and_source(&self.player, &self.source, "alternative_mana_price")?;
        if self.colors.is_empty() {
            return Err(err("alternative_mana_price.colors must be non-empty"));
        }
        for (idx, c) in self.colors.iter().enumerate() {
            if !MANA_COLOR_KEYS.contains(&c.as_str()) {
                return Err(err(format!(
                    "alternative_mana_price.colors[{idx}] has invalid color `{c}`"
                )));
            }
            if self.colors[..idx].contains(c) {
                return Err(err(format!(
                    "alternative_mana_price.colors contains duplicate color `{c}`"
                )));
            }
        }
        Ok(())
    }
}

/// Source-attachment optional mana payment with `effects` and `declined_effects` (sv=18, 1 node).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SourceAttachmentOptionalManaSpec {
    pub(crate) schema_version: u16,
    pub(crate) player: String,
    pub(crate) source_relation: String,
    pub(crate) source_required_card_type: String,
    pub(crate) source_schema_version: u16,
    pub(crate) generic: u16,
    pub(crate) colored: [u16; 6],
    pub(crate) effects: Vec<Value>,
    pub(crate) declined_effects: Vec<Value>,
}

impl SourceAttachmentOptionalManaSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 18 {
            return Err(err(format!(
                "source_attachment optional mana payment requires schema_version 18, got {}",
                self.schema_version
            )));
        }
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "source_attachment optional mana payment requires player `{CONTROLLER_SENTINEL}`, got `{}`",
                self.player
            )));
        }
        if self.source_schema_version != 2 {
            return Err(err(format!(
                "source_attachment.schema_version must be 2, got {}",
                self.source_schema_version
            )));
        }
        if self.source_relation != "enchanted_object" {
            return Err(err(format!(
                "source_attachment.relation must be `enchanted_object`, got `{}`",
                self.source_relation
            )));
        }
        if self.source_required_card_type.trim().is_empty() {
            return Err(err(
                "source_attachment.required_card_type must be non-empty",
            ));
        }
        if self.generic == 0 && self.colored == [0; 6] {
            return Err(err(
                "source_attachment optional mana payment cost must be non-zero",
            ));
        }
        if self.effects.is_empty() {
            return Err(err(
                "source_attachment optional mana payment requires non-empty `effects`",
            ));
        }
        if self.declined_effects.is_empty() {
            return Err(err(
                "source_attachment optional mana payment requires non-empty `declined_effects`",
            ));
        }
        Ok(())
    }
}

// ---------------------------------------------------------------------------
// Shared strict JSON validation helpers
// ---------------------------------------------------------------------------

pub(crate) fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

pub(crate) fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{label} requires exact keys {expected:?}, got {:?}",
            map.keys().collect::<Vec<_>>()
        )));
    }
    Ok(())
}

pub(crate) fn require_controller_and_source(player: &str, source: &str, label: &str) -> LoweringResult<()> {
    if player != CONTROLLER_SENTINEL {
        return Err(err(format!(
            "{label} requires player `{CONTROLLER_SENTINEL}`, got `{player}`"
        )));
    }
    if source != SOURCE_SENTINEL {
        return Err(err(format!(
            "{label} requires source `{SOURCE_SENTINEL}`, got `{source}`"
        )));
    }
    Ok(())
}

pub(crate) fn parse_mana_cost_strict(map: &Map<String, Value>, label: &str) -> LoweringResult<ManaCost> {
    expect_exact_keys(map, &MANA_ALL_KEYS, label)?;
    let generic = exact_u16(&map["GENERIC"], &format!("{label}.GENERIC"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in MANA_COLOR_KEYS.iter().enumerate() {
        colored[idx] = exact_u16(&map[*key], &format!("{label}.{key}"))?;
    }
    Ok(ManaCost { generic, colored })
}

pub(crate) fn validate_predicate_envelope(value: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, EXPECTED_PREDICATE_KEYS, label)?;
    let _ = exact_bool(
        &map["include_phased_out"],
        &format!("{label}.include_phased_out"),
    )?;
    for key in [
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
        "types_all",
        "types_any",
        "zones",
    ] {
        let arr = map[key]
            .as_array()
            .ok_or_else(|| err(format!("{label}.{key} must be a JSON array")))?;
        for (i, item) in arr.iter().enumerate() {
            let _ = exact_str(item, &format!("{label}.{key}[{i}]"))?;
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Strict optional mana payment parsers (schema_version >= 6 gated)
// ---------------------------------------------------------------------------

/// Strictly parse the standard 5-key mana-payment-unless-sacrifice-source shape (55 nodes).
pub(crate) fn parse_mana_unless_sacrifice_source(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ManaUnlessSacrificeSourceSpec> {
    require_v6(ctx_schema_version, "mana_unless_sacrifice_source")?;
    expect_exact_keys(map, STANDARD_KEYS, "mana_unless_sacrifice_source")?;
    if exact_str(&map["op"], "mana_unless_sacrifice_source.op")? != OP_NAME {
        return Err(err(format!("expected op `{OP_NAME}`")));
    }
    let schema_version = exact_u16(
        &map["schema_version"],
        "mana_unless_sacrifice_source.schema_version",
    )?;
    let player = exact_str(&map["player"], "mana_unless_sacrifice_source.player")?.to_string();
    let source = exact_str(&map["source"], "mana_unless_sacrifice_source.source")?.to_string();
    let payment = expect_obj(&map["payment"], "mana_unless_sacrifice_source.payment")?;
    expect_exact_keys(
        payment,
        PAYMENT_KEYS,
        "mana_unless_sacrifice_source.payment",
    )?;
    let payment_schema_version = exact_u16(
        &payment["schema_version"],
        "mana_unless_sacrifice_source.payment.schema_version",
    )?;
    if exact_str(
        &payment["kind"],
        "mana_unless_sacrifice_source.payment.kind",
    )? != "mana"
    {
        return Err(err(
            "mana_unless_sacrifice_source requires payment.kind `mana`",
        ));
    }
    if !payment["predicate"].is_null() {
        return Err(err(
            "mana_unless_sacrifice_source requires payment.predicate to be null",
        ));
    }
    let amount = exact_u32(
        &payment["amount"],
        "mana_unless_sacrifice_source.payment.amount",
    )?;
    let reqs = expect_obj(
        &payment["requirements"],
        "mana_unless_sacrifice_source.payment.requirements",
    )?;
    let price = parse_mana_cost_strict(reqs, "mana_unless_sacrifice_source.payment.requirements")?;
    let spec = ManaUnlessSacrificeSourceSpec {
        schema_version,
        player,
        source,
        payment_schema_version,
        amount,
        generic: price.generic,
        colored: price.colored,
    };
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn parse_alternative_mana_price(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<AlternativeManaPriceSpec> {
    require_v6(ctx_schema_version, "alternative_mana_price")?;
    expect_exact_keys(map, ALT_MANA_OUTER_KEYS, "alternative_mana_price")?;
    let schema_version = exact_u16(
        &map["schema_version"],
        "alternative_mana_price.schema_version",
    )?;
    let player = exact_str(&map["player"], "alternative_mana_price.player")?.to_string();
    let source = exact_str(&map["source"], "alternative_mana_price.source")?.to_string();
    let inner = expect_obj(
        &map["alternative_mana_price"],
        "alternative_mana_price.alternative_mana_price",
    )?;
    expect_exact_keys(
        inner,
        ALT_MANA_INNER_KEYS,
        "alternative_mana_price.alternative_mana_price",
    )?;
    let inner_schema_version = exact_u16(
        &inner["schema_version"],
        "alternative_mana_price.alternative_mana_price.schema_version",
    )?;
    let colors_arr = inner["colors"]
        .as_array()
        .ok_or_else(|| err("alternative_mana_price.colors must be an array"))?;
    let mut colors = Vec::with_capacity(colors_arr.len());
    for (i, item) in colors_arr.iter().enumerate() {
        colors.push(exact_str(item, &format!("alternative_mana_price.colors[{i}]"))?.to_string());
    }
    let spec = AlternativeManaPriceSpec {
        schema_version,
        inner_schema_version,
        player,
        source,
        colors,
    };
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn parse_source_attachment_optional_mana(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<SourceAttachmentOptionalManaSpec> {
    require_v6(
        ctx_schema_version,
        "source_attachment optional mana payment",
    )?;
    expect_exact_keys(
        map,
        SOURCE_ATTACHMENT_OUTER_KEYS,
        "source_attachment optional mana payment",
    )?;
    let schema_version = exact_u16(
        &map["schema_version"],
        "source_attachment optional mana payment.schema_version",
    )?;
    let player = exact_str(
        &map["player"],
        "source_attachment optional mana payment.player",
    )?
    .to_string();
    let src_obj = expect_obj(
        &map["source"],
        "source_attachment optional mana payment.source",
    )?;
    expect_exact_keys(
        src_obj,
        SOURCE_ATTACHMENT_INNER_KEYS,
        "source_attachment optional mana payment.source",
    )?;
    if exact_str(&src_obj["kind"], "source_attachment.kind")? != "source_attachment" {
        return Err(err("source.kind must be `source_attachment`"));
    }
    let source_relation =
        exact_str(&src_obj["relation"], "source_attachment.relation")?.to_string();
    let source_required_card_type = exact_str(
        &src_obj["required_card_type"],
        "source_attachment.required_card_type",
    )?
    .to_string();
    let source_schema_version = exact_u16(
        &src_obj["schema_version"],
        "source_attachment.schema_version",
    )?;

    let cost_map = expect_obj(&map["cost"], "source_attachment optional mana payment.cost")?;
    let cost_price =
        parse_mana_cost_strict(cost_map, "source_attachment optional mana payment.cost")?;
    let pay = expect_obj(
        &map["payment"],
        "source_attachment optional mana payment.payment",
    )?;
    expect_exact_keys(
        pay,
        PAYMENT_KEYS,
        "source_attachment optional mana payment.payment",
    )?;
    if exact_u16(&pay["schema_version"], "payment.schema_version")? != 2
        || exact_str(&pay["kind"], "payment.kind")? != "mana"
        || exact_u32(&pay["amount"], "payment.amount")? != 1
        || !pay["predicate"].is_null()
    {
        return Err(err(
            "source_attachment optional mana payment requires v2 mana payment with amount 1 and null predicate",
        ));
    }
    let reqs = expect_obj(&pay["requirements"], "payment.requirements")?;
    let pay_price = parse_mana_cost_strict(reqs, "payment.requirements")?;
    if cost_price != pay_price {
        return Err(err(
            "source_attachment optional mana payment `cost` does not match `payment.requirements`",
        ));
    }
    let effects = map["effects"]
        .as_array()
        .ok_or_else(|| err("source_attachment optional mana payment `effects` must be an array"))?
        .clone();
    let declined_effects = map["declined_effects"]
        .as_array()
        .ok_or_else(|| {
            err("source_attachment optional mana payment `declined_effects` must be an array")
        })?
        .clone();

    let spec = SourceAttachmentOptionalManaSpec {
        schema_version,
        player,
        source_relation,
        source_required_card_type,
        source_schema_version,
        generic: cost_price.generic,
        colored: cost_price.colored,
        effects,
        declined_effects,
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

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().expect("object").clone()
    }

    #[test]
    fn rejects_zero_mana_cost_and_extra_keys() {
        let zero = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        }));
        assert!(parse_mana_unless_sacrifice_source(6, &zero).is_err());

        let extra_key = as_map(json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "extra": true
        }));
        assert!(parse_mana_unless_sacrifice_source(6, &extra_key).is_err());
    }
}
