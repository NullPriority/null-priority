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


#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::choose_option::payments_reflexive_opt::{
    CONTROLLER_SENTINEL, GRANTING_ATTACHMENT_OBJECT_SENTINEL, ManaPaymentRequirements,
    OptionalNonManaSourceDeclineSpec, OptionalNonManaSourceSpec, OptionalPaymentObjectSpec,
    parse_mana_requirements, parse_non_mana_source_decline_inner, parse_non_mana_source_inner,
    parse_payment_object, require_exact_keys_strict, required_field, validate_op_name,
};
use crate::lowering::context::{
    LoweringResult, err, exact_nonempty_str, exact_u16, require_v6_version as require_v6,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const REFLEXIVE_PROGRAM_KIND: &str = "reflexive_trigger_program";

const NON_MANA_REFLEXIVE_KEYS: &[&str] = &[
    "op",
    "payment",
    "player",
    "reflexive_program",
    "schema_version",
];
const MANA_REFLEXIVE_KEYS: &[&str] = &[
    "cost",
    "op",
    "payment",
    "player",
    "reflexive_program",
    "schema_version",
];
const GY_FREE_SPELL_CAST_EXILE_X_REFLEXIVE_KEYS: &[&str] = &[
    "gy_free_spell_cast_exile_x_payment_version",
    "op",
    "player",
    "reflexive_program",
    "schema_version",
];
const ENTRANT_PAID_X_REFLEXIVE_KEYS: &[&str] = &[
    "op",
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

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

/// Strict typed representation of the `reflexive_program` object.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ReflexiveProgramSpec {
    pub(crate) kind: String,
    pub(crate) schema_version: u16,
    pub(crate) mechanic_ids: Vec<String>,
    pub(crate) target_schema: Option<Value>,
    pub(crate) effects: Vec<Value>,
}

impl ReflexiveProgramSpec {
    /// Returns true for modal reflexive programs (e.g. `schema_version == 4`
    /// where `effects` is empty and modes live under `target_schema.modes`).
    pub(crate) fn is_modal_target_schema(&self) -> bool {
        self.target_schema
            .as_ref()
            .and_then(Value::as_object)
            .is_some_and(|m| m.contains_key("modes") && m.contains_key("mode_count"))
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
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
pub(crate) struct OptionalNonManaReflexiveSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u16,
    pub(crate) payment: OptionalPaymentObjectSpec,
    pub(crate) reflexive_program: ReflexiveProgramSpec,
}

impl OptionalNonManaReflexiveSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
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


/// Bucket 3: mana `offer_optional_mana_payment` carrying `reflexive_program`
/// (27 matched nodes, 27 commander-legal).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalManaReflexiveSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u16,
    pub(crate) cost: ManaPaymentRequirements,
    pub(crate) payment: OptionalPaymentObjectSpec,
    pub(crate) reflexive_program: ReflexiveProgramSpec,
}

impl OptionalManaReflexiveSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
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
            return Err(err(
                "w8_reflexive_opt mana reflexive `cost` must be non-zero",
            ));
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

/// Bucket 4: `offer_optional_mana_payment` with X-payment graveyard free-cast
/// exile reflexive trigger (1 corpus node: Halo Forager).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalGyFreeSpellCastExileXReflexiveSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u16,
    pub(crate) gy_free_spell_cast_exile_x_payment_version: u16,
    pub(crate) reflexive_program: ReflexiveProgramSpec,
}

impl OptionalGyFreeSpellCastExileXReflexiveSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        validate_op_name(&self.op)?;
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt gy-free-spell-cast-exile-x reflexive `player` must be `{CONTROLLER_SENTINEL}`"
            )));
        }
        if self.schema_version != 4 {
            return Err(err(format!(
                "w8_reflexive_opt gy-free-spell-cast-exile-x reflexive `schema_version` must be 4, got {}",
                self.schema_version
            )));
        }
        if self.gy_free_spell_cast_exile_x_payment_version != 1 {
            return Err(err(format!(
                "w8_reflexive_opt `gy_free_spell_cast_exile_x_payment_version` must be 1, got {}",
                self.gy_free_spell_cast_exile_x_payment_version
            )));
        }
        self.reflexive_program.validate()?;
        Ok(())
    }
}

/// Bucket 5: `offer_optional_mana_payment` with entrant paid-X counter
/// reflexive trigger (1 corpus node: Jugan Defends the Temple // Remnant of the Rising Star).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalEntrantPaidXReflexiveSpec {
    pub(crate) op: String,
    pub(crate) player: String,
    pub(crate) schema_version: u16,
    pub(crate) reflexive_program: ReflexiveProgramSpec,
}

impl OptionalEntrantPaidXReflexiveSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        validate_op_name(&self.op)?;
        if self.player != CONTROLLER_SENTINEL {
            return Err(err(format!(
                "w8_reflexive_opt entrant-paid-x reflexive `player` must be `{CONTROLLER_SENTINEL}`"
            )));
        }
        if self.schema_version != 19 {
            return Err(err(format!(
                "w8_reflexive_opt entrant-paid-x reflexive `schema_version` must be 19, got {}",
                self.schema_version
            )));
        }
        self.reflexive_program.validate()?;
        let has_paid_x_counter = self.reflexive_program.effects.iter().any(|eff| {
            eff.as_object()
                .and_then(|m| m.get("reflexive_entrant_paid_x_counter"))
                .and_then(Value::as_bool)
                == Some(true)
        });
        if !has_paid_x_counter {
            return Err(err(
                "w8_reflexive_opt entrant-paid-x reflexive requires an effect with `reflexive_entrant_paid_x_counter == true`",
            ));
        }
        Ok(())
    }
}

/// Unified parsed outcome across all Wave 8G buckets.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case")]
pub(crate) enum ReflexiveOptionalSpec {
    NonManaReflexive(OptionalNonManaReflexiveSpec),
    NonManaSource(OptionalNonManaSourceSpec),
    NonManaSourceDecline(OptionalNonManaSourceDeclineSpec),
    ManaReflexive(OptionalManaReflexiveSpec),
    GyFreeSpellCastExileXReflexive(OptionalGyFreeSpellCastExileXReflexiveSpec),
    EntrantPaidXReflexive(OptionalEntrantPaidXReflexiveSpec),
}

impl ReflexiveOptionalSpec {
    /// Precise diagnostic identifying the native runtime variant required to
    /// execute this validated spec without dropping semantics.
    pub(crate) fn missing_variant_diagnostic(&self) -> String {
        match self {
            Self::NonManaReflexive(spec) => {
                if spec.payment.source_ref.as_deref() == Some(GRANTING_ATTACHMENT_OBJECT_SENTINEL) {
                    format!(
                        "offer_optional_payment `reflexive_program` (kind={}, source_ref=granting_attachment, rp_sv={}) requires native granting-attachment sacrifice and Operation::ReflexiveTrigger",
                        spec.payment.kind.as_str(),
                        spec.reflexive_program.schema_version,
                    )
                } else {
                    format!(
                        "offer_optional_payment `reflexive_program` (kind={}, rp_sv={}) requires native Operation::ReflexiveTrigger",
                        spec.payment.kind.as_str(),
                        spec.reflexive_program.schema_version,
                    )
                }
            }
            Self::NonManaSource(spec) => format!(
                "offer_optional_payment `source` maintenance (kind={}, pay_sv={}) requires Operation::OfferOptionalPayment allowing empty then_body",
                spec.payment.kind.as_str(),
                spec.payment.schema_version,
            ),
            Self::NonManaSourceDecline(spec) => format!(
                "offer_optional_payment `source` maintenance with decline=`{}` (kind={}, pay_sv={}) requires native TapSource else_body",
                spec.decline,
                spec.payment.kind.as_str(),
                spec.payment.schema_version,
            ),
            Self::ManaReflexive(spec) => format!(
                "offer_optional_mana_payment `reflexive_program` (rp_sv={}) requires native Operation::ReflexiveTrigger",
                spec.reflexive_program.schema_version,
            ),
            Self::GyFreeSpellCastExileXReflexive(spec) => format!(
                "offer_optional_mana_payment `reflexive_program` (gy_free_spell_cast_exile_x_payment_version={}, rp_sv={}) requires native Operation::ReflexiveTrigger",
                spec.gy_free_spell_cast_exile_x_payment_version,
                spec.reflexive_program.schema_version,
            ),
            Self::EntrantPaidXReflexive(spec) => format!(
                "offer_optional_mana_payment `reflexive_program` (entrant_paid_x, sv={}, rp_sv={}) requires native Operation::ReflexiveTrigger",
                spec.schema_version,
                spec.reflexive_program.schema_version,
            ),
        }
    }
}

// ---------------------------------------------------------------------------
// Entrypoints (schema_version >= 6 gated)
// ---------------------------------------------------------------------------

/// Classify and strictly parse a raw instruction object belonging to any of
/// the 3 Wave 8G buckets. Returns `Ok(None)` if neither `reflexive_program`
/// nor `source` is present.
pub(crate) fn parse_reflexive_optional(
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
        if map.contains_key("gy_free_spell_cast_exile_x_payment_version") {
            return Ok(Some(
                ReflexiveOptionalSpec::GyFreeSpellCastExileXReflexive(
                    parse_gy_free_spell_cast_exile_x_reflexive_inner(map)?,
                ),
            ));
        }
        if !map.contains_key("payment") {
            return Ok(Some(ReflexiveOptionalSpec::EntrantPaidXReflexive(
                parse_entrant_paid_x_reflexive_inner(map)?,
            )));
        }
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
    } else if map.contains_key("decline") {
        Ok(Some(ReflexiveOptionalSpec::NonManaSourceDecline(
            parse_non_mana_source_decline_inner(map)?,
        )))
    } else {
        Ok(Some(ReflexiveOptionalSpec::NonManaSource(
            parse_non_mana_source_inner(map)?,
        )))
    }
}


/// Strictly parse Bucket 1 (`offer_optional_payment` / non-mana with `reflexive_program`).
pub(crate) fn parse_non_mana_reflexive(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaReflexiveSpec> {
    require_v6(
        ctx_schema_version,
        "offer_optional_payment `reflexive_program`",
    )?;
    parse_non_mana_reflexive_inner(map)
}


/// Strictly parse Bucket 3 (`offer_optional_mana_payment` with `reflexive_program`).
pub(crate) fn parse_mana_reflexive(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalManaReflexiveSpec> {
    require_v6(
        ctx_schema_version,
        "offer_optional_mana_payment `reflexive_program`",
    )?;
    parse_mana_reflexive_inner(map)
}

/// Strictly parse Bucket 4 (`offer_optional_mana_payment` with
/// `gy_free_spell_cast_exile_x_payment_version` and `reflexive_program`).
pub(crate) fn parse_gy_free_spell_cast_exile_x_reflexive(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalGyFreeSpellCastExileXReflexiveSpec> {
    require_v6(
        ctx_schema_version,
        "offer_optional_mana_payment `gy_free_spell_cast_exile_x_payment_version`",
    )?;
    parse_gy_free_spell_cast_exile_x_reflexive_inner(map)
}

/// Strictly parse Bucket 5 (`offer_optional_mana_payment` without `payment`,
/// carrying `reflexive_program` with `reflexive_entrant_paid_x_counter`).
pub(crate) fn parse_entrant_paid_x_reflexive(
    ctx_schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<OptionalEntrantPaidXReflexiveSpec> {
    require_v6(
        ctx_schema_version,
        "offer_optional_mana_payment entrant_paid_x `reflexive_program`",
    )?;
    parse_entrant_paid_x_reflexive_inner(map)
}

// ---------------------------------------------------------------------------
// Internal Exact-Key Parsers
// ---------------------------------------------------------------------------

fn parse_non_mana_reflexive_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalNonManaReflexiveSpec> {
    require_exact_keys_strict(
        map,
        NON_MANA_REFLEXIVE_KEYS,
        "offer_optional_payment `reflexive_program`",
    )?;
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

fn parse_gy_free_spell_cast_exile_x_reflexive_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalGyFreeSpellCastExileXReflexiveSpec> {
    require_exact_keys_strict(
        map,
        GY_FREE_SPELL_CAST_EXILE_X_REFLEXIVE_KEYS,
        "offer_optional_mana_payment `gy_free_spell_cast_exile_x_payment_version`",
    )?;
    let spec = OptionalGyFreeSpellCastExileXReflexiveSpec {
        op: exact_nonempty_str(required_field(map, "op")?, "op")?.to_string(),
        player: exact_nonempty_str(required_field(map, "player")?, "player")?.to_string(),
        schema_version: exact_u16(required_field(map, "schema_version")?, "schema_version")?,
        gy_free_spell_cast_exile_x_payment_version: exact_u16(
            required_field(map, "gy_free_spell_cast_exile_x_payment_version")?,
            "gy_free_spell_cast_exile_x_payment_version",
        )?,
        reflexive_program: parse_reflexive_program(required_field(map, "reflexive_program")?)?,
    };
    spec.validate()?;
    Ok(spec)
}

fn parse_entrant_paid_x_reflexive_inner(
    map: &Map<String, Value>,
) -> LoweringResult<OptionalEntrantPaidXReflexiveSpec> {
    require_exact_keys_strict(
        map,
        ENTRANT_PAID_X_REFLEXIVE_KEYS,
        "offer_optional_mana_payment entrant_paid_x `reflexive_program`",
    )?;
    let spec = OptionalEntrantPaidXReflexiveSpec {
        op: exact_nonempty_str(required_field(map, "op")?, "op")?.to_string(),
        player: exact_nonempty_str(required_field(map, "player")?, "player")?.to_string(),
        schema_version: exact_u16(required_field(map, "schema_version")?, "schema_version")?,
        reflexive_program: parse_reflexive_program(required_field(map, "reflexive_program")?)?,
    };
    spec.validate()?;
    Ok(spec)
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

// ---------------------------------------------------------------------------
// Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::choose_option::payments_reflexive_opt::{
        OptionalPaymentKind, SOURCE_DECLINE_TAP, SOURCE_OBJECT_SENTINEL, parse_non_mana_source,
        parse_non_mana_source_decline,
    };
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
        assert!(
            parsed
                .missing_variant_diagnostic()
                .contains("ReflexiveTrigger")
        );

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

    #[test]
    fn parses_non_mana_source_decline_tap_and_rejects_other_decline() {
        let node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "decline": "tap",
            "payment": {
                "amount": 2,
                "kind": "life",
                "predicate": null,
                "requirements": null,
                "schema_version": 2
            }
        }));
        let parsed = parse_reflexive_optional(6, &node)
            .expect("valid decline node")
            .expect("matched");
        match &parsed {
            ReflexiveOptionalSpec::NonManaSourceDecline(spec) => {
                assert_eq!(spec.decline, SOURCE_DECLINE_TAP);
                assert_eq!(spec.payment.kind, OptionalPaymentKind::Life);
                assert_eq!(spec.payment.amount, 2);
            }
            other => panic!("unexpected variant: {other:?}"),
        }
        assert!(parsed.missing_variant_diagnostic().contains("TapSource"));

        let spec = parse_non_mana_source_decline(6, &node).expect("direct parse");
        assert_eq!(spec.source, SOURCE_OBJECT_SENTINEL);
        assert!(parse_non_mana_source_decline(5, &node).is_err());

        let mut bad_decline = node;
        bad_decline.insert("decline".to_string(), json!("sacrifice"));
        assert!(parse_non_mana_source_decline(6, &bad_decline).is_err());
    }

    #[test]
    fn parses_granting_attachment_source_sacrifice_reflexive() {
        let node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "source_sacrifice",
                "predicate": null,
                "requirements": null,
                "schema_version": 7,
                "source_ref": "$granting_attachment.zone_object"
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 2,
                "mechanic_ids": ["cr-120-damage", "cr-115-targets"],
                "target_schema": {
                    "categories": ["player", "permanent"],
                    "count": 1,
                    "predicate": "damageable",
                    "zones": ["player", "battlefield"]
                },
                "effects": [{
                    "amount": 2,
                    "op": "damage",
                    "source": "$source",
                    "target": "$target.0"
                }]
            }
        }));
        let parsed = parse_reflexive_optional(6, &node)
            .expect("valid granting attachment source_sacrifice")
            .expect("matched");
        assert!(parsed
            .missing_variant_diagnostic()
            .contains("granting_attachment"));
        assert!(parsed
            .missing_variant_diagnostic()
            .contains("ReflexiveTrigger"));

        let mut bad_ref = node;
        bad_ref
            .get_mut("payment")
            .and_then(Value::as_object_mut)
            .unwrap()
            .insert("source_ref".to_string(), json!("$target.0"));
        assert!(parse_non_mana_reflexive(6, &bad_ref).is_err());
    }

    #[test]
    fn parses_gy_free_spell_cast_exile_x_reflexive_and_rejects_bad_version() {
        let node = as_map(json!({
            "gy_free_spell_cast_exile_x_payment_version": 1,
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 2,
                "mechanic_ids": [
                    "cr-115-targets",
                    "cr-608-resolving-spells-and-abilities",
                    "cr-614-replacement-effects",
                    "gy-free-spell-cast-exile"
                ],
                "target_schema": {
                    "categories": ["card"],
                    "count": 1,
                    "mana_value_eq": "$context.paid_x",
                    "owner_relation": "any",
                    "types_any": ["instant", "sorcery"],
                    "zones": ["graveyard"]
                },
                "effects": [{
                    "card": "$target.0",
                    "exile_on_graveyard": true,
                    "gy_free_spell_cast_exile": {
                        "bound_kind": "exact_paid_x",
                        "owner_relation": "any",
                        "subtype": null,
                        "targeted": true,
                        "types_any": ["instant", "sorcery"]
                    },
                    "gy_free_spell_cast_exile_version": 1,
                    "op": "cast_gy_free_spell_exile",
                    "player": "$controller"
                }]
            }
        }));
        let parsed = parse_reflexive_optional(6, &node)
            .expect("valid Halo Forager shape")
            .expect("matched");
        match &parsed {
            ReflexiveOptionalSpec::GyFreeSpellCastExileXReflexive(spec) => {
                assert_eq!(spec.gy_free_spell_cast_exile_x_payment_version, 1);
                assert_eq!(spec.schema_version, 4);
            }
            other => panic!("unexpected variant: {other:?}"),
        }
        assert!(parsed
            .missing_variant_diagnostic()
            .contains("ReflexiveTrigger"));
        assert!(parse_gy_free_spell_cast_exile_x_reflexive(5, &node).is_err());

        let mut bad_ver = node.clone();
        bad_ver.insert(
            "gy_free_spell_cast_exile_x_payment_version".to_string(),
            json!(2),
        );
        assert!(parse_gy_free_spell_cast_exile_x_reflexive(6, &bad_ver).is_err());

        let mut extra = node;
        extra.insert("extra".to_string(), json!(true));
        assert!(parse_gy_free_spell_cast_exile_x_reflexive(6, &extra).is_err());
    }

    #[test]
    fn parses_entrant_paid_x_reflexive_and_rejects_missing_flag() {
        let node = as_map(json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 19,
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 2,
                "mechanic_ids": ["cr-122-counters"],
                "target_schema": null,
                "effects": [{
                    "op": "place_counters",
                    "reflexive_entrant_paid_x_counter": true
                }]
            }
        }));
        let parsed = parse_reflexive_optional(6, &node)
            .expect("valid Jugan Defends the Temple shape")
            .expect("matched");
        match &parsed {
            ReflexiveOptionalSpec::EntrantPaidXReflexive(spec) => {
                assert_eq!(spec.schema_version, 19);
                assert_eq!(spec.reflexive_program.schema_version, 2);
            }
            other => panic!("unexpected variant: {other:?}"),
        }
        assert!(parsed
            .missing_variant_diagnostic()
            .contains("ReflexiveTrigger"));
        assert!(parse_entrant_paid_x_reflexive(5, &node).is_err());

        let mut bad_sv = node.clone();
        bad_sv.insert("schema_version".to_string(), json!(4));
        assert!(parse_entrant_paid_x_reflexive(6, &bad_sv).is_err());

        let mut missing_flag = node;
        missing_flag
            .get_mut("reflexive_program")
            .and_then(Value::as_object_mut)
            .unwrap()
            .insert("effects".to_string(), json!([{ "op": "place_counters" }]));
        assert!(parse_entrant_paid_x_reflexive(6, &missing_flag).is_err());
    }
}
