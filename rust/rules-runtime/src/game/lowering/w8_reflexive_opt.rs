//! W8_HOOKLIST:
//! Additive Wave 8G submodule for `offer_optional_payment` /
//! `offer_optional_mana_payment` nodes carrying `reflexive_program` or `source`.
//!
//! Covers all 3 mined Wave 7 error buckets in
//! `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`:
//! 1. `offer_optional_payment has unsupported field \`reflexive_program\``:
//!    44 findings (43 commander-legal, 35 primary `card_issue`, 43 matched nodes,
//!    9 unique payment-kind shapes, single exact outer key set:
//!    `["op", "payment", "player", "reflexive_program", "schema_version"]`).
//! 2. `offer_optional_payment has unsupported field \`source\``:
//!    40 findings (38 commander-legal, 33 primary `card_issue`, 40 matched nodes,
//!    6 unique payment-kind shapes, single exact outer key set:
//!    `["op", "payment", "player", "schema_version", "source"]`).
//! 3. `offer_optional_mana_payment has unsupported field \`reflexive_program\``:
//!    27 findings (27 commander-legal, 21 primary `card_issue`, 27 matched nodes,
//!    1 unique shape, single exact outer key set:
//!    `["cost", "op", "payment", "player", "reflexive_program", "schema_version"]`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key validators,
//! and explicit `schema_version >= 6` gating on every public entrypoint.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_reflexive_opt;
//!    ```
//!
//! 2. Hook site A in `rust/rules-runtime/src/game/lowering/batch_ops.rs`
//!    inside `lower_offer_optional_payment` (after `require_v6(ctx, "offer_optional_payment")?`
//!    and before the `ALLOWED_KEYS` rejection loop at ~line 79):
//!    ```ignore
//!    if let Some(spec) = super::w8_reflexive_opt::parse_reflexive_optional(ctx.schema_version, map)? {
//!        return Err(LoweringError::native(spec.missing_variant_diagnostic()));
//!    }
//!    ```
//!
//! 3. Hook site B in `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    inside `lower_optional_mana_payment_base` (after the `ctx.schema_version < 6`
//!    gate at ~line 6327 and before the `ALLOWED_KEYS` rejection loop at ~line 6368):
//!    ```ignore
//!    if map.contains_key("reflexive_program") {
//!        let spec = super::w8_reflexive_opt::parse_mana_reflexive(ctx.schema_version, map)?;
//!        return Err(LoweringError::native(spec.missing_variant_diagnostic()));
//!    }
//!    ```
//!
//! 4. Hook site C in `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    inside `lower_offer_optional_payment_with_w7` (~line 507) and
//!    `lower_optional_mana_payment` (~line 6300):
//!    When `map.contains_key("reflexive_program")` or non-mana
//!    `map.contains_key("source")`, surface the structured `missing_variant_diagnostic()`
//!    from `w8_reflexive_opt` rather than returning the generic
//!    `has unsupported field` error.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_nonempty_str, exact_str, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const OP_OPTIONAL_PAYMENT: &str = "offer_optional_payment";
pub const OP_OPTIONAL_MANA_PAYMENT: &str = "offer_optional_mana_payment";
pub const CONTROLLER_SENTINEL: &str = "$controller";
pub const SOURCE_OBJECT_SENTINEL: &str = "$source.zone_object";
pub const REFLEXIVE_PROGRAM_KIND: &str = "reflexive_trigger_program";

const NON_MANA_REFLEXIVE_KEYS: &[&str] = &[
    "op",
    "payment",
    "player",
    "reflexive_program",
    "schema_version",
];
const NON_MANA_SOURCE_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const MANA_REFLEXIVE_KEYS: &[&str] = &[
    "cost",
    "op",
    "payment",
    "player",
    "reflexive_program",
    "schema_version",
];
const REFLEXIVE_PROGRAM_KEYS: &[&str] = &[
    "effects",
    "kind",
    "mechanic_ids",
    "schema_version",
    "target_schema",
];
const MANA_REQ_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const PAYMENT_BASE_KEYS: &[&str] = &["amount", "kind", "predicate", "requirements", "schema_version"];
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
pub struct ManaPaymentRequirements {
    #[serde(rename = "W")]
    pub white: u32,
    #[serde(rename = "U")]
    pub blue: u32,
    #[serde(rename = "B")]
    pub black: u32,
    #[serde(rename = "R")]
    pub red: u32,
    #[serde(rename = "G")]
    pub green: u32,
    #[serde(rename = "C")]
    pub colorless: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
}

impl ManaPaymentRequirements {
    pub fn total_mana(&self) -> u64 {
        u64::from(self.white)
            + u64::from(self.blue)
            + u64::from(self.black)
            + u64::from(self.red)
            + u64::from(self.green)
            + u64::from(self.colorless)
            + u64::from(self.generic)
    }

    pub fn is_nonzero(&self) -> bool {
        self.total_mana() > 0
    }
}

/// Payment kinds observed across the 110 matched corpus nodes.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OptionalPaymentKind {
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
    pub fn from_str_strict(raw: &str) -> LoweringResult<Self> {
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

    pub fn is_mana(self) -> bool {
        matches!(self, Self::Mana)
    }

    pub fn as_str(self) -> &'static str {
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
pub struct OptionalPaymentObjectSpec {
    pub amount: u32,
    pub kind: OptionalPaymentKind,
    pub predicate: Option<Value>,
    pub requirements: Option<ManaPaymentRequirements>,
    pub schema_version: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_ref: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter_name: Option<String>,
}

impl OptionalPaymentObjectSpec {
    pub fn validate(&self) -> LoweringResult<()> {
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
                if self.source_ref.as_deref() != Some(SOURCE_OBJECT_SENTINEL) {
                    return Err(err(
                        "w8_reflexive_opt `source_sacrifice` requires `source_ref == \"$source.zone_object\"`",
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

/// Strict typed representation of the `reflexive_program` object.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReflexiveProgramSpec {
    pub kind: String,
    pub schema_version: u16,
    pub mechanic_ids: Vec<String>,
    pub target_schema: Option<Value>,
    pub effects: Vec<Value>,
}

impl ReflexiveProgramSpec {
    /// Returns true for modal reflexive programs (e.g. `schema_version == 4`
    /// where `effects` is empty and modes live under `target_schema.modes`).
    pub fn is_modal_target_schema(&self) -> bool {
        self.target_schema
            .as_ref()
            .and_then(Value::as_object)
            .is_some_and(|m| m.contains_key("modes") && m.contains_key("mode_count"))
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.kind != REFLEXIVE_PROGRAM_KIND {
            return Err(err(format!(
                "w8_reflexive_opt `reflexive_program.kind` must be `{REFLEXIVE_PROGRAM_KIND}`"
            )));
        }
        if !matches!(self.schema_version, 1 | 2 | 3 | 4) {
            return Err(err(format!(
                "w8_reflexive_opt `reflexive_program.schema_version` {} is unsupported (expected 1..=4)",
                self.schema_version
            )));
        }
        if self.mechanic_ids.iter().any(|id| id.is_empty()) {
            return Err(err(
                "w8_reflexive_opt `reflexive_program.mechanic_ids` must contain non-empty strings",
            ));
        }
        if self.effects.is_empty() && !self.is_modal_target_schema() {
            return Err(err(
                "w8_reflexive_opt `reflexive_program.effects` must be non-empty unless `target_schema` defines modes",
            ));
        }
        Ok(())
    }
}

/// Bucket 1: non-mana `offer_optional_payment` / `offer_optional_mana_payment`
/// carrying `reflexive_program` (43 matched nodes, 43 commander-legal).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalNonManaReflexiveSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub payment: OptionalPaymentObjectSpec,
    pub reflexive_program: ReflexiveProgramSpec,
}

impl OptionalNonManaReflexiveSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        validate_op_name(&self.op)?;
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt non-mana reflexive `player` must be `{CONTROLLER_SENTINEL}`"
            )));
        }
        if self.schema_version != 4 {
            return Err(err(format!(
                "w8_reflexive_opt non-mana reflexive `schema_version` must be 4, got {}",
                self.schema_version
            )));
        }
        if self.payment.kind.is_mana() {
            return Err(err(
                "w8_reflexive_opt non-mana reflexive spec received `payment.kind == \"mana\"`",
            ));
        }
        self.payment.validate()?;
        self.reflexive_program.validate()?;
        Ok(())
    }
}

/// Bucket 2: non-mana `offer_optional_payment` / `offer_optional_mana_payment`
/// carrying `source: "$source.zone_object"` (40 matched nodes, 38 commander-legal).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalNonManaSourceSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub source: String,
    pub payment: OptionalPaymentObjectSpec,
}

impl OptionalNonManaSourceSpec {
    pub fn validate(&self) -> LoweringResult<()> {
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

/// Bucket 3: mana `offer_optional_mana_payment` carrying `reflexive_program`
/// (27 matched nodes, 27 commander-legal).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalManaReflexiveSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub cost: ManaPaymentRequirements,
    pub payment: OptionalPaymentObjectSpec,
    pub reflexive_program: ReflexiveProgramSpec,
}

impl OptionalManaReflexiveSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        validate_op_name(&self.op)?;
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt mana reflexive `player` must be `{CONTROLLER_SENTINEL}`"
            )));
        }
        if self.schema_version != 4 {
            return Err(err(format!(
                "w8_reflexive_opt mana reflexive `schema_version` must be 4, got {}",
                self.schema_version
            )));
        }
        if !self.payment.kind.is_mana() {
            return Err(err(
                "w8_reflexive_opt mana reflexive spec requires `payment.kind == \"mana\"`",
            ));
        }
        self.payment.validate()?;
        if !self.cost.is_nonzero() {
            return Err(err("w8_reflexive_opt mana reflexive `cost` must be non-zero"));
        }
        if self.payment.requirements.as_ref() != Some(&self.cost) {
            return Err(err(
                "w8_reflexive_opt mana reflexive `cost` does not match `payment.requirements`",
            ));
        }
        self.reflexive_program.validate()?;
        Ok(())
    }
}

/// Unified parsed outcome across all 3 Wave 8G buckets.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case")]
pub enum ReflexiveOptionalSpec {
    NonManaReflexive(OptionalNonManaReflexiveSpec),
    NonManaSource(OptionalNonManaSourceSpec),
    ManaReflexive(OptionalManaReflexiveSpec),
}

impl ReflexiveOptionalSpec {
    /// Precise diagnostic identifying the native runtime variant required to
    /// execute this validated spec without dropping semantics.
    pub fn missing_variant_diagnostic(&self) -> String {
        match self {
            Self::NonManaReflexive(spec) => format!(
                "offer_optional_payment `reflexive_program` (kind={}, rp_sv={}) requires native Operation::ReflexiveTrigger",
                spec.payment.kind.as_str(),
                spec.reflexive_program.schema_version,
            ),
            Self::NonManaSource(spec) => format!(
                "offer_optional_payment `source` maintenance (kind={}, pay_sv={}) requires Operation::OfferOptionalPayment allowing empty then_body",
                spec.payment.kind.as_str(),
                spec.payment.schema_version,
            ),
            Self::ManaReflexive(spec) => format!(
                "offer_optional_mana_payment `reflexive_program` (rp_sv={}) requires native Operation::ReflexiveTrigger",
                spec.reflexive_program.schema_version,
            ),
        }
    }
}

// ---------------------------------------------------------------------------
// Public Entrypoints (schema_version >= 6 gated)
// ---------------------------------------------------------------------------

/// Classify and strictly parse a raw instruction object belonging to any of
/// the 3 Wave 8G buckets. Returns `Ok(None)` if neither `reflexive_program`
/// nor `source` is present.
pub fn parse_reflexive_optional(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<Option<ReflexiveOptionalSpec>> {
    require_v6(ctx_schema_version, "w8_reflexive_opt")?;
    let has_rp = map.contains_key("reflexive_program");
    let has_source = map.contains_key("source");
    if !has_rp && !has_source {
        return Ok(None);
    }
    if has_rp {
        let is_mana = map
            .get("payment")
            .and_then(Value::as_object)
            .and_then(|p| p.get("kind"))
            .and_then(Value::as_str)
            == Some("mana");
        if is_mana {
            Ok(Some(ReflexiveOptionalSpec::ManaReflexive(
                parse_mana_reflexive_inner(map)?,
            )))
        } else {
            Ok(Some(ReflexiveOptionalSpec::NonManaReflexive(
                parse_non_mana_reflexive_inner(map)?,
            )))
        }
    } else {
        Ok(Some(ReflexiveOptionalSpec::NonManaSource(
            parse_non_mana_source_inner(map)?,
        )))
    }
}

/// Strictly parse Bucket 1 (`offer_optional_payment` / non-mana with `reflexive_program`).
pub fn parse_non_mana_reflexive(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaReflexiveSpec> {
    require_v6(ctx_schema_version, "offer_optional_payment `reflexive_program`")?;
    parse_non_mana_reflexive_inner(map)
}

/// Strictly parse Bucket 2 (`offer_optional_payment` / non-mana with `source`).
pub fn parse_non_mana_source(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaSourceSpec> {
    require_v6(ctx_schema_version, "offer_optional_payment `source`")?;
    parse_non_mana_source_inner(map)
}

/// Strictly parse Bucket 3 (`offer_optional_mana_payment` with `reflexive_program`).
pub fn parse_mana_reflexive(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalManaReflexiveSpec> {
    require_v6(
        ctx_schema_version,
        "offer_optional_mana_payment `reflexive_program`",
    )?;
    parse_mana_reflexive_inner(map)
}

// ---------------------------------------------------------------------------
// Internal Exact-Key Parsers
// ---------------------------------------------------------------------------

fn parse_non_mana_reflexive_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaReflexiveSpec> {
    require_exact_keys_strict(map, NON_MANA_REFLEXIVE_KEYS, "offer_optional_payment `reflexive_program`")?;
    let spec = OptionalNonManaReflexiveSpec {
        op: exact_nonempty_str(required_field(map, "op")?, "op")?.to_string(),
        player: exact_nonempty_str(required_field(map, "player")?, "player")?.to_string(),
        schema_version: exact_u16(required_field(map, "schema_version")?, "schema_version")?,
        payment: parse_payment_object(required_field(map, "payment")?)?,
        reflexive_program: parse_reflexive_program(required_field(map, "reflexive_program")?)?,
    };
    spec.validate()?;
    Ok(spec)
}

fn parse_non_mana_source_inner(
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

fn parse_mana_reflexive_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalManaReflexiveSpec> {
    require_exact_keys_strict(
        map,
        MANA_REFLEXIVE_KEYS,
        "offer_optional_mana_payment `reflexive_program`",
    )?;
    let spec = OptionalManaReflexiveSpec {
        op: exact_nonempty_str(required_field(map, "op")?, "op")?.to_string(),
        player: exact_nonempty_str(required_field(map, "player")?, "player")?.to_string(),
        schema_version: exact_u16(required_field(map, "schema_version")?, "schema_version")?,
        cost: parse_mana_requirements(required_field(map, "cost")?, "cost")?,
        payment: parse_payment_object(required_field(map, "payment")?)?,
        reflexive_program: parse_reflexive_program(required_field(map, "reflexive_program")?)?,
    };
    spec.validate()?;
    Ok(spec)
}

fn parse_payment_object(value: &Value) -> LoweringResult<OptionalPaymentObjectSpec> {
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

fn parse_mana_requirements(value: &Value, label: &str) -> LoweringResult<ManaPaymentRequirements> {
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

fn parse_reflexive_program(value: &Value) -> LoweringResult<ReflexiveProgramSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| err("w8_reflexive_opt `reflexive_program` must be an object"))?;
    require_exact_keys_strict(map, REFLEXIVE_PROGRAM_KEYS, "reflexive_program")?;
    let mechanic_ids_arr = required_field(map, "mechanic_ids")?
        .as_array()
        .ok_or_else(|| err("w8_reflexive_opt `reflexive_program.mechanic_ids` must be an array"))?;
    let mut mechanic_ids = Vec::with_capacity(mechanic_ids_arr.len());
    for (idx, item) in mechanic_ids_arr.iter().enumerate() {
        mechanic_ids.push(
            exact_nonempty_str(item, &format!("reflexive_program.mechanic_ids[{idx}]"))?
                .to_string(),
        );
    }
    let effects = required_field(map, "effects")?
        .as_array()
        .ok_or_else(|| err("w8_reflexive_opt `reflexive_program.effects` must be an array"))?
        .clone();
    let target_schema = match required_field(map, "target_schema")? {
        Value::Null => None,
        other => Some(other.clone()),
    };
    Ok(ReflexiveProgramSpec {
        kind: exact_nonempty_str(required_field(map, "kind")?, "reflexive_program.kind")?
            .to_string(),
        schema_version: exact_u16(
            required_field(map, "schema_version")?,
            "reflexive_program.schema_version",
        )?,
        mechanic_ids,
        target_schema,
        effects,
    })
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn validate_op_name(op: &str) -> LoweringResult<()> {
    if !matches!(op, OP_OPTIONAL_PAYMENT | OP_OPTIONAL_MANA_PAYMENT) {
        return Err(err(format!(
            "w8_reflexive_opt received unexpected op `{op}`"
        )));
    }
    Ok(())
}

fn required_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("w8_reflexive_opt missing required field `{key}`")))
}

fn require_exact_keys_strict(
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

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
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
    fn parses_non_mana_reflexive_sacrifice_and_remove_counter() {
        let sacrifice_node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "target_schema": { "categories": ["player"], "count": 1, "zones": ["player"] },
                "effects": [{ "op": "draw", "player": "$target.0", "count": 2, "private": true }]
            }
        }));
        let parsed = parse_reflexive_optional(6, &sacrifice_node)
            .expect("valid")
            .expect("matched");
        match &parsed {
            ReflexiveOptionalSpec::NonManaReflexive(spec) => {
                assert_eq!(spec.payment.kind, OptionalPaymentKind::Sacrifice);
                assert_eq!(spec.reflexive_program.schema_version, 1);
            }
            other => panic!("unexpected variant: {other:?}"),
        }
        assert!(parsed.missing_variant_diagnostic().contains("ReflexiveTrigger"));

        let counter_node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 2,
                "counter_name": "oil",
                "kind": "remove_source_counter",
                "predicate": null,
                "requirements": null,
                "schema_version": 4,
                "source_ref": "$source.zone_object"
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "categories": ["permanent"], "count": 1, "zones": ["battlefield"] },
                "effects": [{ "op": "grant_declaration_restriction_until_end_of_turn" }]
            }
        }));
        let spec = parse_non_mana_reflexive(6, &counter_node).expect("valid counter node");
        assert_eq!(spec.payment.kind, OptionalPaymentKind::RemoveSourceCounter);
        assert_eq!(spec.payment.counter_name.as_deref(), Some("oil"));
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

    #[test]
    fn parses_mana_reflexive_and_rejects_cost_mismatch() {
        let node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "categories": ["permanent"], "count": 1, "zones": ["battlefield"] },
                "effects": [{ "op": "grant_declaration_restriction_until_end_of_turn" }]
            }
        }));
        let spec = parse_mana_reflexive(6, &node).expect("valid mana reflexive");
        assert_eq!(spec.cost.total_mana(), 2);

        let mut mismatch = node.clone();
        mismatch.insert(
            "cost".to_string(),
            json!({ "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
        );
        assert!(parse_mana_reflexive(6, &mismatch).is_err());

        let mut zero_cost = node;
        let zero = json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 });
        zero_cost.insert("cost".to_string(), zero.clone());
        zero_cost
            .get_mut("payment")
            .and_then(Value::as_object_mut)
            .unwrap()
            .insert("requirements".to_string(), zero);
        assert!(parse_mana_reflexive(6, &zero_cost).is_err());
    }

    #[test]
    fn enforces_schema_v6_gate_and_deny_unknown_fields() {
        let node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "amount": 2,
                "kind": "energy",
                "predicate": null,
                "requirements": null,
                "schema_version": 2
            }
        }));
        assert!(parse_reflexive_optional(5, &node).is_err());
        assert!(parse_non_mana_source(5, &node).is_err());
        assert!(parse_non_mana_reflexive(5, &node).is_err());
        assert!(parse_mana_reflexive(5, &node).is_err());

        let mut extra = node.clone();
        extra.insert("unexpected".to_string(), json!(true));
        assert!(parse_non_mana_source(6, &extra).is_err());

        let serde_err = serde_json::from_value::<OptionalNonManaSourceSpec>(Value::Object(extra));
        assert!(serde_err.is_err());
    }

    #[test]
    fn parses_modal_reflexive_program_v4_and_rejects_empty_non_modal() {
        let modal = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "mechanic_ids": ["fixed-nonrepeating-modal"],
                "target_schema": { "max_modes": 2, "min_modes": 2, "mode_count": 2, "modes": {} },
                "effects": []
            }
        }));
        let spec = parse_non_mana_reflexive(6, &modal).expect("valid modal v4");
        assert!(spec.reflexive_program.is_modal_target_schema());

        let mut non_modal_empty = modal.clone();
        non_modal_empty
            .get_mut("reflexive_program")
            .and_then(Value::as_object_mut)
            .unwrap()
            .insert("target_schema".to_string(), Value::Null);
        assert!(parse_non_mana_reflexive(6, &non_modal_empty).is_err());

        let mut bad_kind = modal;
        bad_kind
            .get_mut("reflexive_program")
            .and_then(Value::as_object_mut)
            .unwrap()
            .insert("kind".to_string(), json!("unknown_kind"));
        assert!(parse_non_mana_reflexive(6, &bad_kind).is_err());
    }
}
