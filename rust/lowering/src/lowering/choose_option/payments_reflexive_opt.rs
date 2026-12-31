//! Optional payment specs, validators, and exact-key parsers split from
//! `w8_reflexive_opt.rs` (payments half).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, exact_nonempty_str, exact_str, exact_u16, exact_u32,
    require_v6_version as require_v6,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub(crate) const OP_OPTIONAL_PAYMENT: &str = "offer_optional_payment";
pub(crate) const OP_OPTIONAL_MANA_PAYMENT: &str = "offer_optional_mana_payment";
pub(crate) const CONTROLLER_SENTINEL: &str = "$controller";
pub(crate) const SOURCE_OBJECT_SENTINEL: &str = "$source.zone_object";
pub(crate) const GRANTING_ATTACHMENT_OBJECT_SENTINEL: &str = "$granting_attachment.zone_object";
pub(crate) const SOURCE_DECLINE_TAP: &str = "tap";

const NON_MANA_SOURCE_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const NON_MANA_SOURCE_DECLINE_KEYS: &[&str] = &[
    "decline",
    "op",
    "payment",
    "player",
    "schema_version",
    "source",
];
const MANA_REQ_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const PAYMENT_BASE_KEYS: &[&str] = &[
    "amount",
    "kind",
    "predicate",
    "requirements",
    "schema_version",
];
const PAYMENT_SOURCE_REF_KEYS: &[&str] = &[
    "amount",
    "kind",
    "predicate",
    "requirements",
    "schema_version",
    "source_ref",
];
const PAYMENT_REMOVE_COUNTER_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "requirements",
    "schema_version",
    "source_ref",
];

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

/// Strict mana cost / requirements map observed in all 27 mana-reflexive nodes.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ManaPaymentRequirements {
    #[serde(rename = "W")]
    pub(crate) white: u32,
    #[serde(rename = "U")]
    pub(crate) blue: u32,
    #[serde(rename = "B")]
    pub(crate) black: u32,
    #[serde(rename = "R")]
    pub(crate) red: u32,
    #[serde(rename = "G")]
    pub(crate) green: u32,
    #[serde(rename = "C")]
    pub(crate) colorless: u32,
    #[serde(rename = "GENERIC")]
    pub(crate) generic: u32,
}

impl ManaPaymentRequirements {
    pub(crate) fn total_mana(&self) -> u64 {
        u64::from(self.white)
            + u64::from(self.blue)
            + u64::from(self.black)
            + u64::from(self.red)
            + u64::from(self.green)
            + u64::from(self.colorless)
            + u64::from(self.generic)
    }

    pub(crate) fn is_nonzero(&self) -> bool {
        self.total_mana() > 0
    }
}

/// Payment kinds observed across the 110 matched corpus nodes.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum OptionalPaymentKind {
    Mana,
    Sacrifice,
    Discard,
    Exile,
    Life,
    Energy,
    Tap,
    Blight,
    SourceSacrifice,
    RemoveSourceCounter,
}

impl OptionalPaymentKind {
    pub(crate) fn from_str_strict(raw: &str) -> LoweringResult<Self> {
        match raw {
            "mana" => Ok(Self::Mana),
            "sacrifice" => Ok(Self::Sacrifice),
            "discard" => Ok(Self::Discard),
            "exile" => Ok(Self::Exile),
            "life" => Ok(Self::Life),
            "energy" => Ok(Self::Energy),
            "tap" => Ok(Self::Tap),
            "blight" => Ok(Self::Blight),
            "source_sacrifice" => Ok(Self::SourceSacrifice),
            "remove_source_counter" => Ok(Self::RemoveSourceCounter),
            other => Err(err(format!(
                "w8_reflexive_opt has unsupported payment.kind `{other}`"
            ))),
        }
    }

    pub(crate) fn is_mana(self) -> bool {
        matches!(self, Self::Mana)
    }

    pub(crate) fn as_str(self) -> &'static str {
        match self {
            Self::Mana => "mana",
            Self::Sacrifice => "sacrifice",
            Self::Discard => "discard",
            Self::Exile => "exile",
            Self::Life => "life",
            Self::Energy => "energy",
            Self::Tap => "tap",
            Self::Blight => "blight",
            Self::SourceSacrifice => "source_sacrifice",
            Self::RemoveSourceCounter => "remove_source_counter",
        }
    }
}

/// Strict typed representation of the `payment` object.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalPaymentObjectSpec {
    pub(crate) amount: u32,
    pub(crate) kind: OptionalPaymentKind,
    pub(crate) predicate: Option<Value>,
    pub(crate) requirements: Option<ManaPaymentRequirements>,
    pub(crate) schema_version: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) source_ref: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) counter_name: Option<String>,
}

impl OptionalPaymentObjectSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.amount == 0 {
            return Err(err("w8_reflexive_opt `payment.amount` must be >= 1"));
        }
        match self.kind {
            OptionalPaymentKind::Mana => {
                let req = self.requirements.as_ref().ok_or_else(|| {
                    err("w8_reflexive_opt mana payment requires `payment.requirements`")
                })?;
                if !req.is_nonzero() {
                    return Err(err(
                        "w8_reflexive_opt mana `payment.requirements` must be non-zero",
                    ));
                }
                if self.predicate.is_some() {
                    return Err(err(
                        "w8_reflexive_opt mana `payment.predicate` must be null",
                    ));
                }
                if self.source_ref.is_some() || self.counter_name.is_some() {
                    return Err(err(
                        "w8_reflexive_opt mana payment does not accept `source_ref` or `counter_name`",
                    ));
                }
            }
            OptionalPaymentKind::SourceSacrifice => {
                if self.requirements.is_some() {
                    return Err(err(
                        "w8_reflexive_opt non-mana `payment.requirements` must be null",
                    ));
                }
                if !matches!(
                    self.source_ref.as_deref(),
                    Some(SOURCE_OBJECT_SENTINEL | GRANTING_ATTACHMENT_OBJECT_SENTINEL)
                ) {
                    return Err(err(
                        "w8_reflexive_opt `source_sacrifice` requires `source_ref` to be \"$source.zone_object\" or \"$granting_attachment.zone_object\"",
                    ));
                }
                if self.counter_name.is_some() {
                    return Err(err(
                        "w8_reflexive_opt `source_sacrifice` does not accept `counter_name`",
                    ));
                }
            }
            OptionalPaymentKind::RemoveSourceCounter => {
                if self.requirements.is_some() {
                    return Err(err(
                        "w8_reflexive_opt non-mana `payment.requirements` must be null",
                    ));
                }
                if self.source_ref.as_deref() != Some(SOURCE_OBJECT_SENTINEL) {
                    return Err(err(
                        "w8_reflexive_opt `remove_source_counter` requires `source_ref == \"$source.zone_object\"`",
                    ));
                }
                match self.counter_name.as_deref() {
                    Some(name) if !name.is_empty() => {}
                    _ => {
                        return Err(err(
                            "w8_reflexive_opt `remove_source_counter` requires non-empty `counter_name`",
                        ));
                    }
                }
            }
            _ => {
                if self.requirements.is_some() {
                    return Err(err(
                        "w8_reflexive_opt non-mana `payment.requirements` must be null",
                    ));
                }
                if self.source_ref.is_some() || self.counter_name.is_some() {
                    return Err(err(
                        "w8_reflexive_opt standard non-mana payment does not accept `source_ref` or `counter_name`",
                    ));
                }
            }
        }
        Ok(())
    }
}


/// Bucket 2: non-mana `offer_optional_payment` / `offer_optional_mana_payment`
/// carrying `source: "$source.zone_object"` (40 matched nodes, 38 commander-legal).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalNonManaSourceSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u16,
    pub(crate) source: String,
    pub(crate) payment: OptionalPaymentObjectSpec,
}

impl OptionalNonManaSourceSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        validate_op_name(&self.op)?;
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source `player` must be `{CONTROLLER_SENTINEL}`"
            )));
        }
        if self.schema_version != 3 {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source `schema_version` must be 3, got {}",
                self.schema_version
            )));
        }
        if self.source != SOURCE_OBJECT_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source `source` must be `{SOURCE_OBJECT_SENTINEL}`"
            )));
        }
        if self.payment.kind.is_mana() {
            return Err(err(
                "w8_reflexive_opt non-mana source spec received `payment.kind == \"mana\"`",
            ));
        }
        self.payment.validate()?;
        Ok(())
    }
}

/// Bucket 2b: non-mana `offer_optional_payment` / `offer_optional_mana_payment`
/// carrying `source: "$source.zone_object"` and `decline: "tap"`
/// (2 matched nodes: Sangrophage, Carnophage). Kept separate from
/// `NonManaSource` so callers never mis-lower `decline: "tap"` to
/// `Operation::SacrificeSource`.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalNonManaSourceDeclineSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u16,
    pub(crate) source: String,
    pub(crate) decline: String,
    pub(crate) payment: OptionalPaymentObjectSpec,
}

impl OptionalNonManaSourceDeclineSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        validate_op_name(&self.op)?;
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source decline `player` must be `{CONTROLLER_SENTINEL}`"
            )));
        }
        if self.schema_version != 3 {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source decline `schema_version` must be 3, got {}",
                self.schema_version
            )));
        }
        if self.source != SOURCE_OBJECT_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source decline `source` must be `{SOURCE_OBJECT_SENTINEL}`"
            )));
        }
        if self.decline != SOURCE_DECLINE_TAP {
            return Err(err(format!(
                "w8_reflexive_opt non-mana source decline `decline` must be `{SOURCE_DECLINE_TAP}`, got `{}`",
                self.decline
            )));
        }
        if self.payment.kind.is_mana() {
            return Err(err(
                "w8_reflexive_opt non-mana source decline spec received `payment.kind == \"mana\"`",
            ));
        }
        self.payment.validate()?;
        Ok(())
    }
}


// ---------------------------------------------------------------------------
// Entrypoints (schema_version >= 6 gated)
// ---------------------------------------------------------------------------

/// Strictly parse Bucket 2b (`offer_optional_payment` / non-mana with `source` and `decline`).
pub(crate) fn parse_non_mana_source_decline(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaSourceDeclineSpec> {
    require_v6(
        ctx_schema_version,
        "offer_optional_payment `source` decline",
    )?;
    parse_non_mana_source_decline_inner(map)
}


/// Strictly parse Bucket 2 (`offer_optional_payment` / non-mana with `source`).
pub(crate) fn parse_non_mana_source(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaSourceSpec> {
    require_v6(ctx_schema_version, "offer_optional_payment `source`")?;
    parse_non_mana_source_inner(map)
}


// ---------------------------------------------------------------------------
// Internal Exact-Key Parsers (shared with reflexive_reflexive_opt)
// ---------------------------------------------------------------------------

pub(crate) fn parse_non_mana_source_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaSourceSpec> {
    require_exact_keys_strict(map, NON_MANA_SOURCE_KEYS, "offer_optional_payment `source`")?;
    let spec = OptionalNonManaSourceSpec {
        op: exact_nonempty_str(required_field(map, "op")?, "op")?.to_string(),
        player: exact_nonempty_str(required_field(map, "player")?, "player")?.to_string(),
        schema_version: exact_u16(required_field(map, "schema_version")?, "schema_version")?,
        source: exact_nonempty_str(required_field(map, "source")?, "source")?.to_string(),
        payment: parse_payment_object(required_field(map, "payment")?)?,
    };
    spec.validate()?;
    Ok(spec)
}

pub(crate) fn parse_non_mana_source_decline_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaSourceDeclineSpec> {
    require_exact_keys_strict(
        map,
        NON_MANA_SOURCE_DECLINE_KEYS,
        "offer_optional_payment `source` decline",
    )?;
    let spec = OptionalNonManaSourceDeclineSpec {
        op: exact_nonempty_str(required_field(map, "op")?, "op")?.to_string(),
        player: exact_nonempty_str(required_field(map, "player")?, "player")?.to_string(),
        schema_version: exact_u16(required_field(map, "schema_version")?, "schema_version")?,
        source: exact_nonempty_str(required_field(map, "source")?, "source")?.to_string(),
        decline: exact_nonempty_str(required_field(map, "decline")?, "decline")?.to_string(),
        payment: parse_payment_object(required_field(map, "payment")?)?,
    };
    spec.validate()?;
    Ok(spec)
}


pub(crate) fn parse_payment_object(value: &Value) -> LoweringResult<OptionalPaymentObjectSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| err("w8_reflexive_opt `payment` must be an object"))?;
    let kind_raw = exact_str(required_field(map, "kind")?, "payment.kind")?;
    let kind = OptionalPaymentKind::from_str_strict(kind_raw)?;
    let expected_keys = match kind {
        OptionalPaymentKind::SourceSacrifice => PAYMENT_SOURCE_REF_KEYS,
        OptionalPaymentKind::RemoveSourceCounter => PAYMENT_REMOVE_COUNTER_KEYS,
        _ => PAYMENT_BASE_KEYS,
    };
    require_exact_keys_strict(map, expected_keys, "w8_reflexive_opt.payment")?;
    let predicate = match required_field(map, "predicate")? {
        Value::Null => None,
        other => Some(other.clone()),
    };
    let requirements = match required_field(map, "requirements")? {
        Value::Null => None,
        other => Some(parse_mana_requirements(other, "payment.requirements")?),
    };
    let source_ref = map
        .get("source_ref")
        .map(|v| exact_nonempty_str(v, "payment.source_ref").map(str::to_string))
        .transpose()?;
    let counter_name = map
        .get("counter_name")
        .map(|v| exact_nonempty_str(v, "payment.counter_name").map(str::to_string))
        .transpose()?;
    Ok(OptionalPaymentObjectSpec {
        amount: exact_u32(required_field(map, "amount")?, "payment.amount")?,
        kind,
        predicate,
        requirements,
        schema_version: exact_u16(
            required_field(map, "schema_version")?,
            "payment.schema_version",
        )?,
        source_ref,
        counter_name,
    })
}

pub(crate) fn parse_mana_requirements(value: &Value, label: &str) -> LoweringResult<ManaPaymentRequirements> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("w8_reflexive_opt `{label}` must be an object")))?;
    require_exact_keys_strict(map, MANA_REQ_KEYS, label)?;
    Ok(ManaPaymentRequirements {
        white: exact_u32(required_field(map, "W")?, &format!("{label}.W"))?,
        blue: exact_u32(required_field(map, "U")?, &format!("{label}.U"))?,
        black: exact_u32(required_field(map, "B")?, &format!("{label}.B"))?,
        red: exact_u32(required_field(map, "R")?, &format!("{label}.R"))?,
        green: exact_u32(required_field(map, "G")?, &format!("{label}.G"))?,
        colorless: exact_u32(required_field(map, "C")?, &format!("{label}.C"))?,
        generic: exact_u32(required_field(map, "GENERIC")?, &format!("{label}.GENERIC"))?,
    })
}


pub(crate) fn validate_op_name(op: &str) -> LoweringResult<()> {
    if !matches!(op, OP_OPTIONAL_PAYMENT | OP_OPTIONAL_MANA_PAYMENT) {
        return Err(err(format!(
            "w8_reflexive_opt received unexpected op `{op}`"
        )));
    }
    Ok(())
}

pub(crate) fn required_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("w8_reflexive_opt missing required field `{key}`")))
}

pub(crate) fn require_exact_keys_strict(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    Ok(())
}


// ---------------------------------------------------------------------------
// Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().expect("object").clone()
    }

    #[test]
    fn parses_non_mana_source_maintenance_spec() {
        let node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "amount": 1,
                "kind": "exile",
                "predicate": { "owner": "$controller", "zones": ["graveyard"] },
                "requirements": null,
                "schema_version": 3
            }
        }));
        let spec = parse_non_mana_source(6, &node).expect("valid source node");
        assert_eq!(spec.source, SOURCE_OBJECT_SENTINEL);
        assert_eq!(spec.payment.kind, OptionalPaymentKind::Exile);

        let mut bad_source = node.clone();
        bad_source.insert("source".to_string(), json!("$target.0"));
        assert!(parse_non_mana_source(6, &bad_source).is_err());
    }
}
