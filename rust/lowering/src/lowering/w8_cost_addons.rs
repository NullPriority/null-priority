//! Wave 8 Batch 2C (`w8_cost_addons`) strict parsers, validators, and typed
//! specs for 12 high-volume casting-cost addon and targeted-cost-modifier
//! families (300+ commander-legal cards audited from `corpus_enriched_jsonl`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_cost_addons;`
//! 2. In `lowering/costs.rs` handler dispatch (`cast.cost` / `cast.cost.modify`):
//!      - `"casting.additional.paid-entry-copy.v1"` ->
//!          `super::w8_cost_addons::parse_paid_entry_copy_handler(ctx.schema_version, map)`
//!      - `"casting.cost.splice.v1"` ->
//!          `super::w8_cost_addons::parse_splice_handler(ctx.schema_version, map)`
//!      - `"casting.additional.per-target-mana.v1"` ->
//!          `super::w8_cost_addons::parse_per_target_mana_handler(ctx.schema_version, map)`
//!      - `"casting.bargain.optional-sacrifice.v1"` ->
//!          `super::w8_cost_addons::parse_bargain_handler(ctx.schema_version, map)`
//!      - `"casting.kicker.paired-fixed-mana.v1"` ->
//!          `super::w8_cost_addons::parse_paired_kicker_handler(ctx.schema_version, map)`
//!      - `"casting.replicate.fixed-mana.v1"` ->
//!          `super::w8_cost_addons::parse_replicate_handler(ctx.schema_version, map)`
//!      - `"casting.casualty.fixed-sacrifice.v1"` ->
//!          `super::w8_cost_addons::parse_casualty_handler(ctx.schema_version, map)`
//!      - `"casting.conspire.fixed-tap.v1"` ->
//!          `super::w8_cost_addons::parse_conspire_handler(ctx.schema_version, map)`
//!      - `"modification.cast-cost.targeted-fixed.v1"` ->
//!          `super::w8_cost_addons::parse_targeted_fixed_cost_handler(ctx.schema_version, map)`
//! 3. In `lowering/costs.rs` `ability.costs` dispatch:
//!      - `"entwine"` carrier (`{"entwine": {...}}`) ->
//!          `super::w8_cost_addons::parse_entwine_cost_carrier(ctx.schema_version, map)`
//!      - `"spree"` carrier (`{"spree": {...}}`) ->
//!          `super::w8_cost_addons::parse_spree_cost_carrier(ctx.schema_version, map)`
//!      - `kind: "alternative_additional_cost"` ->
//!          `super::w8_cost_addons::parse_alternative_additional_cost(ctx.schema_version, map)`
//! 4. In `artifacts/cost.rs`:
//!      - Attach optional v6-gated typed fields or convert each parsed spec into
//!        `CostSpec` / `RepeatableAddon` / `CastCostModifier` once runtime
//!        semantics for each mechanic are wired.
//!      - For nested `predicate` / `spell_predicate` JSON blobs validated here,
//!        hand off to `super::predicates::lower_object_predicate` during full
//!        lowering integration.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::cast_permissions::{has_exact_keys, is_valid_instance_id};
use super::context::{LoweringResult, card_type_from_name, err, exact_str, exact_u16, exact_u32};
use super::costs::other_query_fields_are_default;
use super::predicates::lower_object_predicate;
use super::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::cost::{AlternativeCostOption, ObjectCost};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use _np_rules_native::game::artifacts::{CardType, ManaCost};
use _np_rules_native::game::state::Zone;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(super) const PAID_ENTRY_COPY_HANDLER_ID: &str = "casting.additional.paid-entry-copy.v1";
pub(super) const SPLICE_HANDLER_ID: &str = "casting.cost.splice.v1";
pub(super) const PER_TARGET_MANA_HANDLER_ID: &str = "casting.additional.per-target-mana.v1";
pub(super) const BARGAIN_HANDLER_ID: &str = "casting.bargain.optional-sacrifice.v1";
pub(super) const PAIRED_KICKER_HANDLER_ID: &str = "casting.kicker.paired-fixed-mana.v1";
pub(super) const REPLICATE_HANDLER_ID: &str = "casting.replicate.fixed-mana.v1";
pub(super) const CASUALTY_HANDLER_ID: &str = "casting.casualty.fixed-sacrifice.v1";
pub(super) const CONSPIRE_HANDLER_ID: &str = "casting.conspire.fixed-tap.v1";
pub(super) const TARGETED_FIXED_COST_HANDLER_ID: &str = "modification.cast-cost.targeted-fixed.v1";

const CAST_COST_EVENT: &str = "cast.cost";
const CAST_COST_MODIFY_EVENT: &str = "cast.cost.modify";

const MANA_ALL_KEYS: [&str; 7] = ["W", "U", "B", "R", "G", "C", "GENERIC"];
const MANA_COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

const EXPECTED_PREDICATE_KEYS: [&str; 16] = [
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
// Shared strict helpers
// ---------------------------------------------------------------------------

use super::context::require_v6_version as require_v6;

fn expect_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn expect_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!("{label} requires exact keys {expected:?}")));
    }
    Ok(())
}

fn expect_bool(value: &Value, label: &str) -> LoweringResult<bool> {
    value
        .as_bool()
        .ok_or_else(|| err(format!("{label} must be a boolean")))
}

fn expect_i32(value: &Value, label: &str) -> LoweringResult<i32> {
    let raw = value
        .as_i64()
        .ok_or_else(|| err(format!("{label} must be an integer")))?;
    i32::try_from(raw).map_err(|_| err(format!("{label} out of i32 range: {raw}")))
}

fn expect_string_vec(value: &Value, label: &str, allow_empty: bool) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be an array")))?;
    if !allow_empty && arr.is_empty() {
        return Err(err(format!("{label} must be non-empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let s = exact_str(item, &format!("{label}[{idx}]"))?;
        if s.is_empty() {
            return Err(err(format!("{label}[{idx}] must be non-empty")));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

fn expect_instance_id(value: &Value, label: &str) -> LoweringResult<String> {
    let raw = exact_str(value, label)?;
    if !is_valid_instance_id(raw) {
        return Err(err(format!("{label} has invalid instance_id: {raw:?}")));
    }
    Ok(raw.to_string())
}

fn parse_exact_mana_map(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, &MANA_ALL_KEYS, label)?;
    let generic = exact_u16(&map["GENERIC"], &format!("{label}.GENERIC"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in MANA_COLOR_KEYS.iter().enumerate() {
        colored[idx] = exact_u16(&map[*key], &format!("{label}.{key}"))?;
    }
    Ok(ManaCost { generic, colored })
}

/// Parse a partial mana reduction map (used by `targeted-fixed` v7, e.g.
/// `{"GENERIC": 1, "U": 1}` on `Brush Off`). Rejects unknown keys and empty maps.
fn parse_partial_mana_map(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let map = expect_obj(value, label)?;
    if map.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut generic = 0u16;
    let mut colored = [0u16; 6];
    for (k, v) in map {
        let amt = exact_u16(v, &format!("{label}.{k}"))?;
        if k == "GENERIC" {
            generic = amt;
        } else if let Some(idx) = MANA_COLOR_KEYS.iter().position(|ck| ck == k) {
            colored[idx] = amt;
        } else {
            return Err(err(format!("{label} contains unknown mana key `{k}`")));
        }
    }
    if generic == 0 && colored.iter().all(|c| *c == 0) {
        return Err(err(format!(
            "{label} must specify at least one nonzero pip"
        )));
    }
    Ok(ManaCost { generic, colored })
}

/// Parse canonical mana symbol strings like `"{1}{U}"`, `"{B}"`, `"{R}"`.
fn parse_mana_symbol_string(raw: &str, label: &str) -> LoweringResult<ManaCost> {
    if raw.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    let mut generic = 0u16;
    let mut colored = [0u16; 6];
    let mut rest = raw;
    let mut saw_symbol = false;
    while !rest.is_empty() {
        let after_open = rest
            .strip_prefix('{')
            .ok_or_else(|| err(format!("{label} malformed mana symbol near {rest:?}")))?;
        let close = after_open
            .find('}')
            .ok_or_else(|| err(format!("{label} missing closing `}}` in {raw:?}")))?;
        let sym = &after_open[..close];
        rest = &after_open[close + 1..];
        if sym.is_empty() {
            return Err(err(format!(
                "{label} contains empty mana symbol in {raw:?}"
            )));
        }
        saw_symbol = true;
        if sym.bytes().all(|b| b.is_ascii_digit()) {
            let n: u16 = sym
                .parse()
                .map_err(|_| err(format!("{label} generic mana out of u16 range: {sym:?}")))?;
            generic = generic
                .checked_add(n)
                .ok_or_else(|| err(format!("{label} generic mana overflow in {raw:?}")))?;
        } else if let Some(idx) = MANA_COLOR_KEYS.iter().position(|ck| *ck == sym) {
            colored[idx] = colored[idx]
                .checked_add(1)
                .ok_or_else(|| err(format!("{label} colored mana overflow in {raw:?}")))?;
        } else {
            return Err(err(format!(
                "{label} unsupported mana symbol `{{{sym}}}` in {raw:?}"
            )));
        }
    }
    if !saw_symbol {
        return Err(err(format!("{label} must contain at least one symbol")));
    }
    Ok(ManaCost { generic, colored })
}

fn validate_raw_predicate_shape(value: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(map, &EXPECTED_PREDICATE_KEYS, label)?;
    Ok(())
}

fn validate_cast_cost_envelope(
    map: &Map<String, Value>,
    expected_handler_id: &str,
    payload_key: &str,
) -> LoweringResult<()> {
    let expected = [
        "event",
        "handler_id",
        payload_key,
        "requires_complete_card_program",
        "schema_version",
    ];
    expect_exact_keys(map, &expected, expected_handler_id)?;
    if exact_str(&map["event"], &format!("{expected_handler_id}.event"))? != CAST_COST_EVENT {
        return Err(err(format!(
            "{expected_handler_id} requires event `{CAST_COST_EVENT}`"
        )));
    }
    if exact_str(
        &map["handler_id"],
        &format!("{expected_handler_id}.handler_id"),
    )? != expected_handler_id
    {
        return Err(err(format!("expected handler_id `{expected_handler_id}`")));
    }
    if !expect_bool(
        &map["requires_complete_card_program"],
        &format!("{expected_handler_id}.requires_complete_card_program"),
    )? {
        return Err(err(format!(
            "{expected_handler_id} requires requires_complete_card_program == true"
        )));
    }
    if exact_u32(
        &map["schema_version"],
        &format!("{expected_handler_id}.schema_version"),
    )? != 1
    {
        return Err(err(format!(
            "{expected_handler_id} requires outer schema_version == 1"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. `casting.additional.paid-entry-copy.v1` (35 v1 + 1 v2)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum PaidEntryCopyKeyword {
    Offspring,
    Squad,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PaidEntryCopySpec {
    pub instance_id: String,
    pub keyword: PaidEntryCopyKeyword,
    pub requirements: ManaCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub exile_graveyard_per_payment: Option<u16>,
}

impl PaidEntryCopySpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "paid_copy.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        if let Some(count) = self.exile_graveyard_per_payment {
            if count == 0 {
                return Err(err("paid_copy.exile_graveyard_per_payment must be >= 1"));
            }
        }
        Ok(())
    }
}

pub(super) fn parse_paid_entry_copy_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<PaidEntryCopySpec> {
    require_v6(schema_version, PAID_ENTRY_COPY_HANDLER_ID)?;
    validate_cast_cost_envelope(map, PAID_ENTRY_COPY_HANDLER_ID, "paid_copy")?;
    let pc = expect_obj(&map["paid_copy"], "paid_copy")?;
    let inner_sv = exact_u32(
        pc.get("schema_version")
            .ok_or_else(|| err("paid_copy missing required key `schema_version`"))?,
        "paid_copy.schema_version",
    )?;
    let exile_graveyard_per_payment = match inner_sv {
        1 => {
            expect_exact_keys(
                pc,
                &["instance_id", "keyword", "requirements", "schema_version"],
                "paid_copy(v1)",
            )?;
            None
        }
        2 => {
            expect_exact_keys(
                pc,
                &[
                    "exile_graveyard_per_payment",
                    "instance_id",
                    "keyword",
                    "requirements",
                    "schema_version",
                ],
                "paid_copy(v2)",
            )?;
            Some(exact_u16(
                &pc["exile_graveyard_per_payment"],
                "paid_copy.exile_graveyard_per_payment",
            )?)
        }
        other => {
            return Err(err(format!("paid_copy unsupported schema_version {other}")));
        }
    };
    let keyword = match exact_str(&pc["keyword"], "paid_copy.keyword")? {
        "offspring" => PaidEntryCopyKeyword::Offspring,
        "squad" => PaidEntryCopyKeyword::Squad,
        other => return Err(err(format!("paid_copy unsupported keyword {other:?}"))),
    };
    let spec = PaidEntryCopySpec {
        instance_id: expect_instance_id(&pc["instance_id"], "paid_copy.instance_id")?,
        keyword,
        requirements: parse_exact_mana_map(&pc["requirements"], "paid_copy.requirements")?,
        exile_graveyard_per_payment,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. `casting.cost.splice.v1` (29 cards: 28 v1 + 1 v2)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum SpliceQuality {
    Arcane,
    InstantOrSorcery,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum SpliceZoneChangeOp {
    ExileOneFromGraveyard,
    ReturnOneToOwnerHand,
    SacrificeOne,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SpliceZoneChangeSpec {
    pub choice_field: String,
    pub count: u16,
    pub operation: SpliceZoneChangeOp,
    pub predicate_json: Value,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SpliceTapCostSpec {
    pub colors_all: Vec<String>,
    pub count: u16,
    pub permanent_types: Vec<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SpliceCostSpec {
    pub quality: SpliceQuality,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub zone_change: Option<SpliceZoneChangeSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tap: Option<SpliceTapCostSpec>,
}

impl SpliceCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        let present_count = usize::from(self.mana.is_some())
            + usize::from(self.zone_change.is_some())
            + usize::from(self.tap.is_some());
        if present_count == 0 {
            return Err(err(
                "splice cost must specify at least one of mana, zone_change, or tap",
            ));
        }
        if let Some(ref zc) = self.zone_change {
            if zc.count == 0 {
                return Err(err("splice.zone_change.count must be >= 1"));
            }
            if zc.choice_field.is_empty() {
                return Err(err("splice.zone_change.choice_field must be non-empty"));
            }
            validate_raw_predicate_shape(&zc.predicate_json, "splice.zone_change.predicate")?;
        }
        if let Some(ref tap) = self.tap {
            if tap.count == 0 {
                return Err(err("splice.tap.count must be >= 1"));
            }
            if tap.permanent_types.is_empty() {
                return Err(err("splice.tap.permanent_types must be non-empty"));
            }
        }
        Ok(())
    }
}

fn parse_splice_zone_change(value: &Value, label: &str) -> LoweringResult<SpliceZoneChangeSpec> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(
        map,
        &[
            "choice_field",
            "count",
            "kind",
            "operation",
            "predicate",
            "schema_version",
        ],
        label,
    )?;
    if exact_str(&map["kind"], &format!("{label}.kind"))? != "zone_change" {
        return Err(err(format!("{label}.kind must be `zone_change`")));
    }
    if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
        return Err(err(format!("{label}.schema_version must be 1")));
    }
    let operation = match exact_str(&map["operation"], &format!("{label}.operation"))? {
        "exile_one_from_graveyard" => SpliceZoneChangeOp::ExileOneFromGraveyard,
        "return_one_to_owner_hand" => SpliceZoneChangeOp::ReturnOneToOwnerHand,
        "sacrifice_one" => SpliceZoneChangeOp::SacrificeOne,
        other => {
            return Err(err(format!(
                "{label}.operation unsupported value {other:?}"
            )));
        }
    };
    validate_raw_predicate_shape(&map["predicate"], &format!("{label}.predicate"))?;
    Ok(SpliceZoneChangeSpec {
        choice_field: exact_str(&map["choice_field"], &format!("{label}.choice_field"))?
            .to_string(),
        count: exact_u16(&map["count"], &format!("{label}.count"))?,
        operation,
        predicate_json: map["predicate"].clone(),
    })
}

fn parse_splice_tap(value: &Value, label: &str) -> LoweringResult<SpliceTapCostSpec> {
    let map = expect_obj(value, label)?;
    expect_exact_keys(
        map,
        &[
            "colors_all",
            "count",
            "kind",
            "permanent_types",
            "schema_version",
        ],
        label,
    )?;
    if exact_str(&map["kind"], &format!("{label}.kind"))? != "fixed_tap" {
        return Err(err(format!("{label}.kind must be `fixed_tap`")));
    }
    if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 3 {
        return Err(err(format!("{label}.schema_version must be 3")));
    }
    Ok(SpliceTapCostSpec {
        colors_all: expect_string_vec(&map["colors_all"], &format!("{label}.colors_all"), false)?,
        count: exact_u16(&map["count"], &format!("{label}.count"))?,
        permanent_types: expect_string_vec(
            &map["permanent_types"],
            &format!("{label}.permanent_types"),
            false,
        )?,
    })
}

pub(super) fn parse_splice_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<SpliceCostSpec> {
    require_v6(schema_version, SPLICE_HANDLER_ID)?;
    validate_cast_cost_envelope(map, SPLICE_HANDLER_ID, "splice")?;
    let sp = expect_obj(&map["splice"], "splice")?;
    let inner_sv = exact_u32(
        sp.get("schema_version")
            .ok_or_else(|| err("splice missing required key `schema_version`"))?,
        "splice.schema_version",
    )?;
    let tap = match inner_sv {
        1 => {
            expect_exact_keys(
                sp,
                &["mana", "quality", "schema_version", "zone_change"],
                "splice(v1)",
            )?;
            None
        }
        2 => {
            expect_exact_keys(
                sp,
                &["mana", "quality", "schema_version", "tap", "zone_change"],
                "splice(v2)",
            )?;
            if sp["tap"].is_null() {
                None
            } else {
                Some(parse_splice_tap(&sp["tap"], "splice.tap")?)
            }
        }
        other => return Err(err(format!("splice unsupported schema_version {other}"))),
    };
    let quality = match exact_str(&sp["quality"], "splice.quality")? {
        "arcane" => SpliceQuality::Arcane,
        "instant_or_sorcery" => SpliceQuality::InstantOrSorcery,
        other => return Err(err(format!("splice unsupported quality {other:?}"))),
    };
    let mana = if sp["mana"].is_null() {
        None
    } else {
        Some(parse_exact_mana_map(&sp["mana"], "splice.mana")?)
    };
    let zone_change = if sp["zone_change"].is_null() {
        None
    } else {
        Some(parse_splice_zone_change(
            &sp["zone_change"],
            "splice.zone_change",
        )?)
    };
    let spec = SpliceCostSpec {
        quality,
        mana,
        zone_change,
        tap,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. `casting.additional.per-target-mana.v1` (21 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PerTargetManaSpec {
    pub instance_id: String,
    pub free_targets: u16,
    pub requirements: ManaCost,
}

impl PerTargetManaSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "target_cost.cost.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        if self.free_targets == 0 {
            return Err(err("target_cost.free_targets must be >= 1"));
        }
        Ok(())
    }
}

pub(super) fn parse_per_target_mana_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<PerTargetManaSpec> {
    require_v6(schema_version, PER_TARGET_MANA_HANDLER_ID)?;
    validate_cast_cost_envelope(map, PER_TARGET_MANA_HANDLER_ID, "target_cost")?;
    let tc = expect_obj(&map["target_cost"], "target_cost")?;
    expect_exact_keys(
        tc,
        &["cost", "free_targets", "schema_version"],
        "target_cost",
    )?;
    if exact_u32(&tc["schema_version"], "target_cost.schema_version")? != 1 {
        return Err(err("target_cost.schema_version must be 1"));
    }
    let cost = expect_obj(&tc["cost"], "target_cost.cost")?;
    expect_exact_keys(
        cost,
        &["instance_id", "requirements", "schema_version"],
        "target_cost.cost",
    )?;
    if exact_u32(&cost["schema_version"], "target_cost.cost.schema_version")? != 1 {
        return Err(err("target_cost.cost.schema_version must be 1"));
    }
    let spec = PerTargetManaSpec {
        instance_id: expect_instance_id(&cost["instance_id"], "target_cost.cost.instance_id")?,
        free_targets: exact_u16(&tc["free_targets"], "target_cost.free_targets")?,
        requirements: parse_exact_mana_map(&cost["requirements"], "target_cost.cost.requirements")?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. `casting.bargain.optional-sacrifice.v1` (22 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct BargainCostSpec {
    pub instance_id: String,
}

impl BargainCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "bargain.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        Ok(())
    }
}

pub(super) fn parse_bargain_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<BargainCostSpec> {
    require_v6(schema_version, BARGAIN_HANDLER_ID)?;
    validate_cast_cost_envelope(map, BARGAIN_HANDLER_ID, "bargain")?;
    let b = expect_obj(&map["bargain"], "bargain")?;
    expect_exact_keys(b, &["instance_id", "schema_version"], "bargain")?;
    if exact_u32(&b["schema_version"], "bargain.schema_version")? != 1 {
        return Err(err("bargain.schema_version must be 1"));
    }
    let spec = BargainCostSpec {
        instance_id: expect_instance_id(&b["instance_id"], "bargain.instance_id")?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. `entwine` cost carrier (20 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntwineCostSpec {
    pub mana: ManaCost,
    pub mode_ids: [String; 2],
}

impl EntwineCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if self.mode_ids[0].is_empty() || self.mode_ids[1].is_empty() {
            return Err(err("entwine.mode_ids entries must be non-empty"));
        }
        if self.mode_ids[0] == self.mode_ids[1] {
            return Err(err("entwine.mode_ids must be distinct"));
        }
        Ok(())
    }
}

pub(super) fn parse_entwine_cost_carrier(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<EntwineCostSpec> {
    require_v6(schema_version, "entwine")?;
    expect_exact_keys(map, &["entwine"], "entwine carrier")?;
    let e = expect_obj(&map["entwine"], "entwine")?;
    expect_exact_keys(e, &["mana", "mode_ids", "schema_version"], "entwine")?;
    if exact_u32(&e["schema_version"], "entwine.schema_version")? != 1 {
        return Err(err("entwine.schema_version must be 1"));
    }
    let ids = expect_string_vec(&e["mode_ids"], "entwine.mode_ids", false)?;
    if ids.len() != 2 {
        return Err(err(format!(
            "entwine.mode_ids requires exactly 2 modes, got {}",
            ids.len()
        )));
    }
    let mut iter = ids.into_iter();
    let spec = EntwineCostSpec {
        mana: parse_exact_mana_map(&e["mana"], "entwine.mana")?,
        mode_ids: [
            iter.next().unwrap_or_default(),
            iter.next().unwrap_or_default(),
        ],
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. `casting.kicker.paired-fixed-mana.v1` (18 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PairedKickerCostSpec {
    pub prices: [ManaCost; 2],
}

impl PairedKickerCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        for (idx, price) in self.prices.iter().enumerate() {
            if price.generic == 0 && price.colored.iter().all(|c| *c == 0) {
                return Err(err(format!(
                    "kicker.prices[{idx}] must specify a nonzero mana cost"
                )));
            }
        }
        Ok(())
    }
}

pub(super) fn parse_paired_kicker_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<PairedKickerCostSpec> {
    require_v6(schema_version, PAIRED_KICKER_HANDLER_ID)?;
    validate_cast_cost_envelope(map, PAIRED_KICKER_HANDLER_ID, "kicker")?;
    let k = expect_obj(&map["kicker"], "kicker")?;
    expect_exact_keys(k, &["prices", "schema_version"], "kicker")?;
    if exact_u32(&k["schema_version"], "kicker.schema_version")? != 1 {
        return Err(err("kicker.schema_version must be 1"));
    }
    let raw_prices = expect_string_vec(&k["prices"], "kicker.prices", false)?;
    if raw_prices.len() != 2 {
        return Err(err(format!(
            "kicker.prices requires exactly 2 mana costs, got {}",
            raw_prices.len()
        )));
    }
    let spec = PairedKickerCostSpec {
        prices: [
            parse_mana_symbol_string(&raw_prices[0], "kicker.prices[0]")?,
            parse_mana_symbol_string(&raw_prices[1], "kicker.prices[1]")?,
        ],
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. `spree` cost carrier (17 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SpreeCostSpec {
    pub mode_costs: BTreeMap<String, ManaCost>,
}

impl SpreeCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        let len = self.mode_costs.len();
        if !(2..=3).contains(&len) {
            return Err(err(format!(
                "spree.mode_costs requires 2 or 3 modes, got {len}"
            )));
        }
        for i in 1..=len {
            let expected = format!("mode_{i}");
            if !self.mode_costs.contains_key(&expected) {
                return Err(err(format!(
                    "spree.mode_costs missing contiguous mode key `{expected}`"
                )));
            }
        }
        Ok(())
    }
}

pub(super) fn parse_spree_cost_carrier(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<SpreeCostSpec> {
    require_v6(schema_version, "spree")?;
    expect_exact_keys(map, &["spree"], "spree carrier")?;
    let sp = expect_obj(&map["spree"], "spree")?;
    expect_exact_keys(sp, &["mode_costs", "schema_version"], "spree")?;
    if exact_u32(&sp["schema_version"], "spree.schema_version")? != 1 {
        return Err(err("spree.schema_version must be 1"));
    }
    let raw_modes = expect_obj(&sp["mode_costs"], "spree.mode_costs")?;
    let mut mode_costs = BTreeMap::new();
    for (k, v) in raw_modes {
        mode_costs.insert(
            k.clone(),
            parse_exact_mana_map(v, &format!("spree.mode_costs.{k}"))?,
        );
    }
    let spec = SpreeCostSpec { mode_costs };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. `casting.replicate.fixed-mana.v1` (16 standard + 1 aura_spell)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ReplicateCostSpec {
    pub instance_id: String,
    pub requirements: ManaCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub aura_spell: Option<bool>,
}

impl ReplicateCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "replicate.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        if let Some(false) = self.aura_spell {
            return Err(err(
                "replicate.aura_spell when present must be true (omit when false)",
            ));
        }
        Ok(())
    }
}

pub(super) fn parse_replicate_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ReplicateCostSpec> {
    require_v6(schema_version, REPLICATE_HANDLER_ID)?;
    validate_cast_cost_envelope(map, REPLICATE_HANDLER_ID, "replicate")?;
    let r = expect_obj(&map["replicate"], "replicate")?;
    let aura_spell = if r.contains_key("aura_spell") {
        expect_exact_keys(
            r,
            &[
                "aura_spell",
                "instance_id",
                "requirements",
                "schema_version",
            ],
            "replicate(aura)",
        )?;
        Some(expect_bool(&r["aura_spell"], "replicate.aura_spell")?)
    } else {
        expect_exact_keys(
            r,
            &["instance_id", "requirements", "schema_version"],
            "replicate",
        )?;
        None
    };
    if exact_u32(&r["schema_version"], "replicate.schema_version")? != 1 {
        return Err(err("replicate.schema_version must be 1"));
    }
    let spec = ReplicateCostSpec {
        instance_id: expect_instance_id(&r["instance_id"], "replicate.instance_id")?,
        requirements: parse_exact_mana_map(&r["requirements"], "replicate.requirements")?,
        aura_spell,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. `casting.casualty.fixed-sacrifice.v1` (15 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct CasualtyCostSpec {
    pub instance_id: String,
    pub minimum_power: u16,
}

impl CasualtyCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "casualty.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        if self.minimum_power == 0 {
            return Err(err("casualty.minimum_power must be >= 1"));
        }
        Ok(())
    }
}

pub(super) fn parse_casualty_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CasualtyCostSpec> {
    require_v6(schema_version, CASUALTY_HANDLER_ID)?;
    validate_cast_cost_envelope(map, CASUALTY_HANDLER_ID, "casualty")?;
    let c = expect_obj(&map["casualty"], "casualty")?;
    expect_exact_keys(
        c,
        &["instance_id", "minimum_power", "schema_version"],
        "casualty",
    )?;
    if exact_u32(&c["schema_version"], "casualty.schema_version")? != 1 {
        return Err(err("casualty.schema_version must be 1"));
    }
    let spec = CasualtyCostSpec {
        instance_id: expect_instance_id(&c["instance_id"], "casualty.instance_id")?,
        minimum_power: exact_u16(&c["minimum_power"], "casualty.minimum_power")?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. `casting.conspire.fixed-tap.v1` (11 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ConspireCostSpec {
    pub instance_id: String,
}

impl ConspireCostSpec {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        if !is_valid_instance_id(&self.instance_id) {
            return Err(err(format!(
                "conspire.instance_id invalid: {:?}",
                self.instance_id
            )));
        }
        Ok(())
    }
}

pub(super) fn parse_conspire_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ConspireCostSpec> {
    require_v6(schema_version, CONSPIRE_HANDLER_ID)?;
    validate_cast_cost_envelope(map, CONSPIRE_HANDLER_ID, "conspire")?;
    let c = expect_obj(&map["conspire"], "conspire")?;
    expect_exact_keys(c, &["instance_id", "schema_version"], "conspire")?;
    if exact_u32(&c["schema_version"], "conspire.schema_version")? != 1 {
        return Err(err("conspire.schema_version must be 1"));
    }
    let spec = ConspireCostSpec {
        instance_id: expect_instance_id(&c["instance_id"], "conspire.instance_id")?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 11. `alternative_additional_cost` (40 cards, 7 option kinds)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(super) enum AlternativeAdditionalOption {
    FixedManaPayment {
        requirements: ManaCost,
    },
    ZoneChange {
        choice_field: String,
        count: u16,
        operation: String,
        predicate_json: Value,
    },
    RevealFromHand {
        subtype: String,
    },
    Behold {
        subtype: String,
    },
    FixedLifePayment {
        amount: u16,
    },
    CounterPlacement {
        amount: u16,
        choice_field: String,
        counter: String,
        predicate_json: Value,
    },
    FixedTap {
        count: u16,
        permanent_types: Vec<String>,
    },
}

impl AlternativeAdditionalOption {
    pub(super) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::FixedManaPayment { .. } => Ok(()),
            Self::ZoneChange {
                choice_field,
                count,
                operation,
                predicate_json,
            } => {
                if choice_field.is_empty() || operation.is_empty() || *count == 0 {
                    return Err(err(
                        "alternative_additional_cost zone_change requires non-empty choice_field/operation and count >= 1",
                    ));
                }
                validate_raw_predicate_shape(
                    predicate_json,
                    "alternative_additional_cost.zone_change.predicate",
                )
            }
            Self::RevealFromHand { subtype } | Self::Behold { subtype } => {
                if subtype.is_empty() {
                    return Err(err("alternative_additional_cost subtype must be non-empty"));
                }
                Ok(())
            }
            Self::FixedLifePayment { amount } => {
                if *amount == 0 {
                    return Err(err(
                        "alternative_additional_cost fixed_life_payment.amount must be >= 1",
                    ));
                }
                Ok(())
            }
            Self::CounterPlacement {
                amount,
                choice_field,
                counter,
                predicate_json,
            } => {
                if *amount == 0 || choice_field.is_empty() || counter.is_empty() {
                    return Err(err(
                        "alternative_additional_cost counter_placement requires amount >= 1 and non-empty choice_field/counter",
                    ));
                }
                validate_raw_predicate_shape(
                    predicate_json,
                    "alternative_additional_cost.counter_placement.predicate",
                )
            }
            Self::FixedTap {
                count,
                permanent_types,
            } => {
                if *count == 0 || permanent_types.is_empty() {
                    return Err(err(
                        "alternative_additional_cost fixed_tap requires count >= 1 and non-empty permanent_types",
                    ));
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct AlternativeAdditionalCostSpec {
    pub options: [AlternativeAdditionalOption; 2],
}

fn parse_alternative_option(
    value: &Value,
    label: &str,
) -> LoweringResult<AlternativeAdditionalOption> {
    let map = expect_obj(value, label)?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err(format!("{label} missing required key `kind`")))?,
        &format!("{label}.kind"),
    )?;
    let opt = match kind {
        "fixed_mana_payment" => {
            expect_exact_keys(map, &["kind", "requirements", "schema_version"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::FixedManaPayment {
                requirements: parse_exact_mana_map(
                    &map["requirements"],
                    &format!("{label}.requirements"),
                )?,
            }
        }
        "zone_change" => {
            expect_exact_keys(
                map,
                &[
                    "choice_field",
                    "count",
                    "kind",
                    "operation",
                    "predicate",
                    "schema_version",
                ],
                label,
            )?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::ZoneChange {
                choice_field: exact_str(&map["choice_field"], &format!("{label}.choice_field"))?
                    .to_string(),
                count: exact_u16(&map["count"], &format!("{label}.count"))?,
                operation: exact_str(&map["operation"], &format!("{label}.operation"))?.to_string(),
                predicate_json: map["predicate"].clone(),
            }
        }
        "reveal_from_hand" => {
            expect_exact_keys(map, &["kind", "schema_version", "subtype"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::RevealFromHand {
                subtype: exact_str(&map["subtype"], &format!("{label}.subtype"))?.to_string(),
            }
        }
        "behold" => {
            expect_exact_keys(map, &["kind", "schema_version", "subtype"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::Behold {
                subtype: exact_str(&map["subtype"], &format!("{label}.subtype"))?.to_string(),
            }
        }
        "fixed_life_payment" => {
            expect_exact_keys(map, &["amount", "kind", "schema_version"], label)?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::FixedLifePayment {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            }
        }
        "counter_placement" => {
            expect_exact_keys(
                map,
                &[
                    "amount",
                    "choice_field",
                    "counter",
                    "kind",
                    "predicate",
                    "schema_version",
                ],
                label,
            )?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 2 {
                return Err(err(format!("{label}.schema_version must be 2")));
            }
            AlternativeAdditionalOption::CounterPlacement {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
                choice_field: exact_str(&map["choice_field"], &format!("{label}.choice_field"))?
                    .to_string(),
                counter: exact_str(&map["counter"], &format!("{label}.counter"))?.to_string(),
                predicate_json: map["predicate"].clone(),
            }
        }
        "fixed_tap" => {
            expect_exact_keys(
                map,
                &["count", "kind", "permanent_types", "schema_version"],
                label,
            )?;
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(err(format!("{label}.schema_version must be 1")));
            }
            AlternativeAdditionalOption::FixedTap {
                count: exact_u16(&map["count"], &format!("{label}.count"))?,
                permanent_types: expect_string_vec(
                    &map["permanent_types"],
                    &format!("{label}.permanent_types"),
                    false,
                )?,
            }
        }
        other => {
            return Err(err(format!(
                "{label} unsupported alternative_additional_cost option kind {other:?}"
            )));
        }
    };
    opt.validate()?;
    Ok(opt)
}

impl AlternativeAdditionalCostSpec {
    /// Convert this parsed alternative additional cost spec into a validated
    /// `ObjectCost::Alternative` artifact matching `artifacts/cost.rs`.
    pub(super) fn to_object_cost(&self, schema_version: u16) -> LoweringResult<ObjectCost> {
        require_v6(schema_version, "alternative_additional_cost")?;
        let opt0 = self.options[0].to_artifact_option(schema_version)?;
        let opt1 = self.options[1].to_artifact_option(schema_version)?;
        if opt0 == opt1 {
            return Err(err(
                "alternative_additional_cost options must be distinct",
            ));
        }
        let cost = ObjectCost::Alternative {
            options: Box::new([opt0, opt1]),
        };
        cost.validate(false).map_err(|e| err(e.to_string()))?;
        Ok(cost)
    }
}

fn validate_alt_subtype(subtype: &str) -> LoweringResult<String> {
    if subtype.is_empty() || subtype.trim() != subtype || subtype.to_ascii_lowercase() != subtype {
        return Err(err(
            "alternative_additional_cost subtype must be a nonempty normalized lowercase string",
        ));
    }
    Ok(subtype.to_string())
}

fn lower_alt_zone_change_object_cost(
    choice_field: &str,
    count: u16,
    operation: &str,
    predicate_json: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectCost> {
    if count == 0 {
        return Err(err(
            "alternative_additional_cost zone_change requires count >= 1",
        ));
    }
    let raw_pred = expect_obj(
        predicate_json,
        "alternative_additional_cost.zone_change.predicate",
    )?;
    match (operation, choice_field) {
        ("sacrifice_one", "sacrifice_cards") => {
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
            let controller = raw_pred.get("controller").and_then(Value::as_str);
            let types_any = raw_pred
                .get("types_any")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("creature"));
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            if count == 1
                && zones.is_some()
                && controller == Some("$actor")
                && types_any.is_some()
                && known == Some(true)
                && other_query_fields_are_default(
                    raw_pred,
                    &["zones", "controller", "types_any", "known_to_actor"],
                )
            {
                return Ok(ObjectCost::Sacrifice {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                });
            }
            if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                return Err(err(
                    "alternative_additional_cost sacrifice requires controlled permanents on the battlefield",
                ));
            }
            let mut cleaned = raw_pred.clone();
            cleaned.remove("known_to_actor");
            cleaned.remove("controller");
            let predicate = lower_object_predicate(
                &Value::Object(cleaned),
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?;
            let term = SelectedCost {
                operation: SelectedOperation::Sacrifice,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: Some(predicate),
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        ("discard_one", "discard_cards") => {
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("hand"));
            let owner = raw_pred.get("owner").and_then(Value::as_str);
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            if zones.is_none() || owner != Some("$actor") || known != Some(true) {
                return Err(err(
                    "alternative_additional_cost discard requires cards in the payer's hand",
                ));
            }
            let is_default = other_query_fields_are_default(
                raw_pred,
                &["zones", "owner", "known_to_actor"],
            );
            if count == 1 && is_default {
                return Ok(ObjectCost::Discard);
            }
            let predicate = if is_default {
                None
            } else {
                let mut cleaned = raw_pred.clone();
                cleaned.remove("owner");
                cleaned.remove("known_to_actor");
                Some(lower_object_predicate(
                    &Value::Object(cleaned),
                    &[Zone::Hand],
                    ControllerRelation::Any,
                    false,
                    schema_version,
                    false,
                    false,
                )?)
            };
            let term = SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count,
                predicate,
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        (
            op @ ("exile_one_from_graveyard"
            | "exile_one_from_hand"
            | "exile_one_from_battlefield"),
            _,
        ) => {
            let (access, expected_zone, expected_zone_name, source_relation, requires_controller) =
                match op {
                    "exile_one_from_graveyard" => (
                        PayerAccess::OwnGraveyard,
                        Zone::Graveyard,
                        "graveyard",
                        SourceRelation::Another,
                        false,
                    ),
                    "exile_one_from_hand" => (
                        PayerAccess::OwnHand,
                        Zone::Hand,
                        "hand",
                        SourceRelation::Another,
                        false,
                    ),
                    _ => (
                        PayerAccess::ControlledBattlefield,
                        Zone::Battlefield,
                        "battlefield",
                        SourceRelation::Eligible,
                        true,
                    ),
                };
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some(expected_zone_name));
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            let predicate = if requires_controller {
                let controller = raw_pred.get("controller").and_then(Value::as_str);
                if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                    return Err(err(
                        "alternative_additional_cost exile requires controlled permanents on the battlefield",
                    ));
                }
                let mut cleaned = raw_pred.clone();
                cleaned.remove("controller");
                cleaned.remove("known_to_actor");
                Some(lower_object_predicate(
                    &Value::Object(cleaned),
                    &[expected_zone],
                    ControllerRelation::Any,
                    false,
                    schema_version,
                    false,
                    false,
                )?)
            } else {
                let owner = raw_pred.get("owner").and_then(Value::as_str);
                if zones.is_none() || owner != Some("$actor") || known != Some(true) {
                    return Err(err(format!(
                        "alternative_additional_cost exile requires cards in the payer's own {expected_zone_name}"
                    )));
                }
                if other_query_fields_are_default(raw_pred, &["zones", "owner", "known_to_actor"]) {
                    None
                } else {
                    let mut cleaned = raw_pred.clone();
                    cleaned.remove("owner");
                    cleaned.remove("known_to_actor");
                    Some(lower_object_predicate(
                        &Value::Object(cleaned),
                        &[expected_zone],
                        ControllerRelation::Any,
                        false,
                        schema_version,
                        false,
                        false,
                    )?)
                }
            };
            let term = SelectedCost {
                operation: SelectedOperation::Exile,
                access,
                source_relation,
                count,
                predicate,
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        ("return_one_to_owner_hand", "return_cards") => {
            let zones = raw_pred
                .get("zones")
                .and_then(Value::as_array)
                .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
            let controller = raw_pred.get("controller").and_then(Value::as_str);
            let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
            if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                return Err(err(
                    "alternative_additional_cost return_one_to_owner_hand requires controlled permanents on the battlefield",
                ));
            }
            let mut cleaned = raw_pred.clone();
            cleaned.remove("controller");
            cleaned.remove("known_to_actor");
            let predicate = lower_object_predicate(
                &Value::Object(cleaned),
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?;
            let term = SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: Some(predicate),
            };
            term.validate().map_err(|e| err(e.to_string()))?;
            Ok(ObjectCost::Selected { term })
        }
        _ => Err(err(format!(
            "alternative_additional_cost unsupported zone_change operation/choice_field ({operation:?}, {choice_field:?})"
        ))),
    }
}

impl AlternativeAdditionalOption {
    /// Convert a single parsed alternative option into the typed
    /// `AlternativeCostOption` branch expected by `ObjectCost::Alternative`.
    pub(super) fn to_artifact_option(
        &self,
        schema_version: u16,
    ) -> LoweringResult<AlternativeCostOption> {
        require_v6(schema_version, "alternative_additional_cost")?;
        match self {
            Self::FixedManaPayment { requirements } => {
                if requirements.generic == 0 && requirements.colored.iter().all(|&c| c == 0) {
                    return Err(err(
                        "alternative_additional_cost fixed_mana_payment must be nonzero",
                    ));
                }
                Ok(AlternativeCostOption::Mana(*requirements))
            }
            Self::ZoneChange {
                choice_field,
                count,
                operation,
                predicate_json,
            } => Ok(AlternativeCostOption::Object(
                lower_alt_zone_change_object_cost(
                    choice_field,
                    *count,
                    operation,
                    predicate_json,
                    schema_version,
                )?,
            )),
            Self::RevealFromHand { subtype } => Ok(AlternativeCostOption::RevealFromHand {
                subtype: validate_alt_subtype(subtype)?,
            }),
            Self::Behold { subtype } => Ok(AlternativeCostOption::Behold {
                subtype: validate_alt_subtype(subtype)?,
            }),
            Self::FixedLifePayment { amount } => {
                if *amount == 0 {
                    return Err(err(
                        "alternative_additional_cost fixed_life_payment.amount must be >= 1",
                    ));
                }
                Ok(AlternativeCostOption::Object(ObjectCost::LifePayment {
                    amount: u32::from(*amount),
                }))
            }
            Self::CounterPlacement {
                amount,
                choice_field,
                counter,
                predicate_json,
            } => {
                if *amount == 0 || choice_field.is_empty() || counter.is_empty() {
                    return Err(err(
                        "alternative_additional_cost counter_placement requires amount >= 1 and non-empty choice_field/counter",
                    ));
                }
                let counter_kind = lower_counter_kind(counter, schema_version)?;
                let raw_pred = expect_obj(
                    predicate_json,
                    "alternative_additional_cost.counter_placement.predicate",
                )?;
                let zones = raw_pred
                    .get("zones")
                    .and_then(Value::as_array)
                    .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
                let controller = raw_pred.get("controller").and_then(Value::as_str);
                let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
                if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                    return Err(err(
                        "alternative_additional_cost counter_placement requires controlled permanents on the battlefield",
                    ));
                }
                let mut cleaned = raw_pred.clone();
                cleaned.remove("controller");
                cleaned.remove("known_to_actor");
                let predicate = lower_object_predicate(
                    &Value::Object(cleaned),
                    &[Zone::Battlefield],
                    ControllerRelation::ContextController,
                    false,
                    schema_version,
                    false,
                    false,
                )?;
                Ok(AlternativeCostOption::CounterPlacement {
                    amount: *amount,
                    counter: counter_kind,
                    predicate,
                })
            }
            Self::FixedTap {
                count,
                permanent_types,
            } => {
                if *count == 0 || permanent_types.is_empty() {
                    return Err(err(
                        "alternative_additional_cost fixed_tap requires count >= 1 and non-empty permanent_types",
                    ));
                }
                let mut parsed_types = Vec::with_capacity(permanent_types.len());
                for name in permanent_types {
                    let card_type = card_type_from_name(name).ok_or_else(|| {
                        err(format!(
                            "alternative_additional_cost fixed_tap unsupported permanent type {name:?}"
                        ))
                    })?;
                    if !matches!(
                        card_type,
                        CardType::Artifact
                            | CardType::Battle
                            | CardType::Creature
                            | CardType::Enchantment
                            | CardType::Land
                            | CardType::Planeswalker
                    ) {
                        return Err(err(format!(
                            "alternative_additional_cost fixed_tap permanent type {name:?} is not a permanent card type"
                        )));
                    }
                    parsed_types.push(card_type);
                }
                let (types_all, types_any) = if parsed_types.len() == 1 {
                    (parsed_types, Vec::new())
                } else {
                    (Vec::new(), parsed_types)
                };
                let predicate = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Any,
                    types_all,
                    types_any,
                    ..ObjectPredicate::default()
                };
                let term = SelectedCost {
                    operation: SelectedOperation::Tap,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: *count,
                    predicate: Some(predicate),
                };
                term.validate().map_err(|e| err(e.to_string()))?;
                Ok(AlternativeCostOption::Object(ObjectCost::Selected { term }))
            }
        }
    }
}

/// Parse and lower a schema-v6 `alternative_additional_cost` descriptor directly
/// into a validated `ObjectCost::Alternative`.
pub(super) fn lower_alternative_additional_cost(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ObjectCost> {
    parse_alternative_additional_cost(schema_version, map)?.to_object_cost(schema_version)
}

pub(super) fn parse_alternative_additional_cost(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<AlternativeAdditionalCostSpec> {
    require_v6(schema_version, "alternative_additional_cost")?;
    expect_exact_keys(
        map,
        &["kind", "options", "schema_version"],
        "alternative_additional_cost",
    )?;
    if exact_str(&map["kind"], "alternative_additional_cost.kind")? != "alternative_additional_cost"
    {
        return Err(err(
            "alternative_additional_cost.kind must be `alternative_additional_cost`",
        ));
    }
    if exact_u32(
        &map["schema_version"],
        "alternative_additional_cost.schema_version",
    )? != 1
    {
        return Err(err("alternative_additional_cost.schema_version must be 1"));
    }
    let opts = map["options"]
        .as_array()
        .ok_or_else(|| err("alternative_additional_cost.options must be an array"))?;
    if opts.len() != 2 {
        return Err(err(format!(
            "alternative_additional_cost.options requires exactly 2 options, got {}",
            opts.len()
        )));
    }
    Ok(AlternativeAdditionalCostSpec {
        options: [
            parse_alternative_option(&opts[0], "alternative_additional_cost.options[0]")?,
            parse_alternative_option(&opts[1], "alternative_additional_cost.options[1]")?,
        ],
    })
}

// ---------------------------------------------------------------------------
// 12. `modification.cast-cost.targeted-fixed.v1` (64 cards, schema v1..=v7)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum TargetedCostSubject {
    SpellTarget,
    Source,
    PublicTarget,
    DistinctTargets,
    ControlledCommander,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum TargetedCasterRelation {
    Any,
    SourceController,
    SourceOpponents,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "version", rename_all = "snake_case", deny_unknown_fields)]
pub(super) enum TargetedFixedCostModifierSpec {
    V1 {
        subject: TargetedCostSubject,
        generic: i32,
    },
    V2 {
        subject: TargetedCostSubject,
        generic: i32,
        target_schema_json: Value,
    },
    V3 {
        subject: TargetedCostSubject,
        caster_relation: TargetedCasterRelation,
        generic: i32,
        target_schema_json: Option<Value>,
    },
    V4 {
        subject: TargetedCostSubject,
        caster_relation: TargetedCasterRelation,
        generic: i32,
        spell_predicate_json: Value,
        target_subject_json: Value,
    },
    V5 {
        subject: TargetedCostSubject,
        caster_relation: TargetedCasterRelation,
        counted_targets: String,
        generic: i32,
        spell_predicate_json: Value,
    },
    V6 {
        subject: TargetedCostSubject,
        life: u16,
    },
    V7 {
        subject: TargetedCostSubject,
        mana_reduction: ManaCost,
        target_schema_json: Value,
    },
}

fn parse_targeted_subject(value: &Value, label: &str) -> LoweringResult<TargetedCostSubject> {
    match exact_str(value, label)? {
        "spell_target" => Ok(TargetedCostSubject::SpellTarget),
        "source" => Ok(TargetedCostSubject::Source),
        "public_target" => Ok(TargetedCostSubject::PublicTarget),
        "distinct_targets" => Ok(TargetedCostSubject::DistinctTargets),
        "controlled_commander" => Ok(TargetedCostSubject::ControlledCommander),
        other => Err(err(format!("{label} unsupported subject {other:?}"))),
    }
}

fn parse_targeted_caster_relation(
    value: &Value,
    label: &str,
) -> LoweringResult<TargetedCasterRelation> {
    match exact_str(value, label)? {
        "any" => Ok(TargetedCasterRelation::Any),
        "source_controller" => Ok(TargetedCasterRelation::SourceController),
        "source_opponents" => Ok(TargetedCasterRelation::SourceOpponents),
        other => Err(err(format!(
            "{label} unsupported caster_relation {other:?}"
        ))),
    }
}

fn validate_target_schema_object(value: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_obj(value, label)?;
    if !map.contains_key("categories") || !map.contains_key("count") || !map.contains_key("zones") {
        return Err(err(format!(
            "{label} requires at least `categories`, `count`, and `zones`"
        )));
    }
    let count = exact_u16(&map["count"], &format!("{label}.count"))?;
    if count == 0 {
        return Err(err(format!("{label}.count must be >= 1")));
    }
    let _ = expect_string_vec(&map["categories"], &format!("{label}.categories"), false)?;
    let _ = expect_string_vec(&map["zones"], &format!("{label}.zones"), false)?;
    Ok(())
}

pub(super) fn parse_targeted_fixed_cost_handler(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<TargetedFixedCostModifierSpec> {
    require_v6(schema_version, TARGETED_FIXED_COST_HANDLER_ID)?;
    expect_exact_keys(
        map,
        &["event", "handler_id", "modifier", "schema_version"],
        TARGETED_FIXED_COST_HANDLER_ID,
    )?;
    if exact_str(&map["event"], "targeted_fixed.event")? != CAST_COST_MODIFY_EVENT {
        return Err(err(format!(
            "{TARGETED_FIXED_COST_HANDLER_ID} requires event `{CAST_COST_MODIFY_EVENT}`"
        )));
    }
    if exact_str(&map["handler_id"], "targeted_fixed.handler_id")? != TARGETED_FIXED_COST_HANDLER_ID
    {
        return Err(err(format!(
            "expected handler_id `{TARGETED_FIXED_COST_HANDLER_ID}`"
        )));
    }
    if exact_u32(&map["schema_version"], "targeted_fixed.schema_version")? != 1 {
        return Err(err("targeted_fixed outer schema_version must be 1"));
    }
    let m = expect_obj(&map["modifier"], "targeted_fixed.modifier")?;
    let inner_sv = exact_u32(
        m.get("schema_version")
            .ok_or_else(|| err("targeted_fixed.modifier missing required key `schema_version`"))?,
        "targeted_fixed.modifier.schema_version",
    )?;
    let subject = parse_targeted_subject(
        m.get("subject")
            .ok_or_else(|| err("targeted_fixed.modifier missing required key `subject`"))?,
        "targeted_fixed.modifier.subject",
    )?;

    match inner_sv {
        1 => {
            expect_exact_keys(
                m,
                &["generic", "schema_version", "subject"],
                "targeted_fixed.modifier(v1)",
            )?;
            let generic = expect_i32(&m["generic"], "targeted_fixed.modifier.generic")?;
            if generic == 0 {
                return Err(err("targeted_fixed.modifier(v1).generic must be nonzero"));
            }
            Ok(TargetedFixedCostModifierSpec::V1 { subject, generic })
        }
        2 => {
            expect_exact_keys(
                m,
                &["generic", "schema_version", "subject", "target_schema"],
                "targeted_fixed.modifier(v2)",
            )?;
            let generic = expect_i32(&m["generic"], "targeted_fixed.modifier.generic")?;
            if generic == 0 {
                return Err(err("targeted_fixed.modifier(v2).generic must be nonzero"));
            }
            validate_target_schema_object(
                &m["target_schema"],
                "targeted_fixed.modifier.target_schema",
            )?;
            Ok(TargetedFixedCostModifierSpec::V2 {
                subject,
                generic,
                target_schema_json: m["target_schema"].clone(),
            })
        }
        3 => {
            expect_exact_keys(
                m,
                &[
                    "caster_relation",
                    "generic",
                    "schema_version",
                    "subject",
                    "target_schema",
                ],
                "targeted_fixed.modifier(v3)",
            )?;
            let generic = expect_i32(&m["generic"], "targeted_fixed.modifier.generic")?;
            if generic == 0 {
                return Err(err("targeted_fixed.modifier(v3).generic must be nonzero"));
            }
            let target_schema_json = if m["target_schema"].is_null() {
                None
            } else {
                validate_target_schema_object(
                    &m["target_schema"],
                    "targeted_fixed.modifier.target_schema",
                )?;
                Some(m["target_schema"].clone())
            };
            Ok(TargetedFixedCostModifierSpec::V3 {
                subject,
                caster_relation: parse_targeted_caster_relation(
                    &m["caster_relation"],
                    "targeted_fixed.modifier.caster_relation",
                )?,
                generic,
                target_schema_json,
            })
        }
        4 => {
            expect_exact_keys(
                m,
                &[
                    "caster_relation",
                    "generic",
                    "schema_version",
                    "spell_predicate",
                    "subject",
                    "target_subject",
                ],
                "targeted_fixed.modifier(v4)",
            )?;
            let generic = expect_i32(&m["generic"], "targeted_fixed.modifier.generic")?;
            if generic == 0 {
                return Err(err("targeted_fixed.modifier(v4).generic must be nonzero"));
            }
            validate_raw_predicate_shape(
                &m["spell_predicate"],
                "targeted_fixed.modifier.spell_predicate",
            )?;
            let ts = expect_obj(
                &m["target_subject"],
                "targeted_fixed.modifier.target_subject",
            )?;
            expect_exact_keys(
                ts,
                &["controller_relation", "predicate", "relation"],
                "targeted_fixed.modifier.target_subject",
            )?;
            validate_raw_predicate_shape(
                &ts["predicate"],
                "targeted_fixed.modifier.target_subject.predicate",
            )?;
            Ok(TargetedFixedCostModifierSpec::V4 {
                subject,
                caster_relation: parse_targeted_caster_relation(
                    &m["caster_relation"],
                    "targeted_fixed.modifier.caster_relation",
                )?,
                generic,
                spell_predicate_json: m["spell_predicate"].clone(),
                target_subject_json: m["target_subject"].clone(),
            })
        }
        5 => {
            expect_exact_keys(
                m,
                &[
                    "caster_relation",
                    "counted_targets",
                    "generic",
                    "schema_version",
                    "spell_predicate",
                    "subject",
                ],
                "targeted_fixed.modifier(v5)",
            )?;
            let generic = expect_i32(&m["generic"], "targeted_fixed.modifier.generic")?;
            if generic == 0 {
                return Err(err("targeted_fixed.modifier(v5).generic must be nonzero"));
            }
            let counted_targets = exact_str(
                &m["counted_targets"],
                "targeted_fixed.modifier.counted_targets",
            )?;
            if counted_targets.is_empty() {
                return Err(err(
                    "targeted_fixed.modifier(v5).counted_targets must be non-empty",
                ));
            }
            validate_raw_predicate_shape(
                &m["spell_predicate"],
                "targeted_fixed.modifier.spell_predicate",
            )?;
            Ok(TargetedFixedCostModifierSpec::V5 {
                subject,
                caster_relation: parse_targeted_caster_relation(
                    &m["caster_relation"],
                    "targeted_fixed.modifier.caster_relation",
                )?,
                counted_targets: counted_targets.to_string(),
                generic,
                spell_predicate_json: m["spell_predicate"].clone(),
            })
        }
        6 => {
            expect_exact_keys(
                m,
                &["life", "schema_version", "subject"],
                "targeted_fixed.modifier(v6)",
            )?;
            let life = exact_u16(&m["life"], "targeted_fixed.modifier.life")?;
            if life == 0 {
                return Err(err("targeted_fixed.modifier(v6).life must be >= 1"));
            }
            Ok(TargetedFixedCostModifierSpec::V6 { subject, life })
        }
        7 => {
            expect_exact_keys(
                m,
                &[
                    "mana_reduction",
                    "schema_version",
                    "subject",
                    "target_schema",
                ],
                "targeted_fixed.modifier(v7)",
            )?;
            validate_target_schema_object(
                &m["target_schema"],
                "targeted_fixed.modifier.target_schema",
            )?;
            Ok(TargetedFixedCostModifierSpec::V7 {
                subject,
                mana_reduction: parse_partial_mana_map(
                    &m["mana_reduction"],
                    "targeted_fixed.modifier.mana_reduction",
                )?,
                target_schema_json: m["target_schema"].clone(),
            })
        }
        other => Err(err(format!(
            "targeted_fixed.modifier unsupported schema_version {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests (positive + adjacent reject + pre-v6 gate)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(val: Value) -> Map<String, Value> {
        val.as_object()
            .expect("test fixture must be object")
            .clone()
    }

    #[test]
    fn paid_entry_copy_positive_reject_and_prev6() {
        let v1 = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.paid-entry-copy.v1",
            "paid_copy": {
                "instance_id": "front:n1",
                "keyword": "offspring",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0},
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_paid_entry_copy_handler(5, &v1).is_err());
        let parsed = parse_paid_entry_copy_handler(6, &v1).expect("valid offspring");
        assert_eq!(parsed.keyword, PaidEntryCopyKeyword::Offspring);
        assert_eq!(parsed.requirements.generic, 1);
        assert_eq!(parsed.requirements.colored[1], 1);

        let v2 = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.paid-entry-copy.v1",
            "paid_copy": {
                "exile_graveyard_per_payment": 4,
                "instance_id": "front:n1",
                "keyword": "squad",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
                "schema_version": 2
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        let parsed_v2 = parse_paid_entry_copy_handler(6, &v2).expect("valid squad v2");
        assert_eq!(parsed_v2.exile_graveyard_per_payment, Some(4));

        let bad_kw = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.paid-entry-copy.v1",
            "paid_copy": {
                "instance_id": "front:n1",
                "keyword": "replicate",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_paid_entry_copy_handler(6, &bad_kw).is_err());
    }

    #[test]
    fn splice_positive_v2_tap_reject_and_prev6() {
        let mana_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0},
                "quality": "arcane",
                "schema_version": 1,
                "zone_change": null
            }
        }));
        assert!(parse_splice_handler(5, &mana_splice).is_err());
        let parsed = parse_splice_handler(6, &mana_splice).expect("valid mana splice");
        assert_eq!(parsed.quality, SpliceQuality::Arcane);
        assert!(parsed.mana.is_some());

        let tap_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": null,
                "quality": "arcane",
                "schema_version": 2,
                "tap": {
                    "colors_all": ["W"],
                    "count": 1,
                    "kind": "fixed_tap",
                    "permanent_types": ["creature"],
                    "schema_version": 3
                },
                "zone_change": null
            }
        }));
        assert!(
            parse_splice_handler(6, &tap_splice)
                .expect("valid tap splice")
                .tap
                .is_some()
        );

        let empty_splice = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.cost.splice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "splice": {
                "mana": null,
                "quality": "arcane",
                "schema_version": 1,
                "zone_change": null
            }
        }));
        assert!(parse_splice_handler(6, &empty_splice).is_err());
    }

    #[test]
    fn per_target_bargain_entwine_paired_kicker_and_spree() {
        let pt = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.additional.per-target-mana.v1",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "target_cost": {
                "cost": {
                    "instance_id": "front:target-count-cost",
                    "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0},
                    "schema_version": 1
                },
                "free_targets": 1,
                "schema_version": 1
            }
        }));
        assert!(parse_per_target_mana_handler(5, &pt).is_err());
        assert_eq!(
            parse_per_target_mana_handler(6, &pt)
                .expect("pt")
                .free_targets,
            1
        );

        let bargain = as_map(json!({
            "bargain": {"instance_id": "front:bargain:1", "schema_version": 1},
            "event": "cast.cost",
            "handler_id": "casting.bargain.optional-sacrifice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_bargain_handler(5, &bargain).is_err());
        assert!(parse_bargain_handler(6, &bargain).is_ok());

        let entwine = as_map(json!({
            "entwine": {
                "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0},
                "mode_ids": ["mode_1", "mode_2"],
                "schema_version": 1
            }
        }));
        assert!(parse_entwine_cost_carrier(5, &entwine).is_err());
        assert!(parse_entwine_cost_carrier(6, &entwine).is_ok());

        let dup_entwine = as_map(json!({
            "entwine": {
                "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0},
                "mode_ids": ["mode_1", "mode_1"],
                "schema_version": 1
            }
        }));
        assert!(parse_entwine_cost_carrier(6, &dup_entwine).is_err());

        let kicker = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.kicker.paired-fixed-mana.v1",
            "kicker": {"prices": ["{1}{U}", "{B}"], "schema_version": 1},
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_paired_kicker_handler(5, &kicker).is_err());
        let parsed_kicker = parse_paired_kicker_handler(6, &kicker).expect("kicker");
        assert_eq!(parsed_kicker.prices[0].generic, 1);
        assert_eq!(parsed_kicker.prices[0].colored[1], 1);
        assert_eq!(parsed_kicker.prices[1].colored[2], 1);

        let spree = as_map(json!({
            "spree": {
                "mode_costs": {
                    "mode_1": {"B": 1, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0},
                    "mode_2": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}
                },
                "schema_version": 1
            }
        }));
        assert!(parse_spree_cost_carrier(5, &spree).is_err());
        assert_eq!(
            parse_spree_cost_carrier(6, &spree)
                .expect("spree")
                .mode_costs
                .len(),
            2
        );

        let gap_spree = as_map(json!({
            "spree": {
                "mode_costs": {
                    "mode_1": {"B": 1, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0},
                    "mode_3": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}
                },
                "schema_version": 1
            }
        }));
        assert!(parse_spree_cost_carrier(6, &gap_spree).is_err());
    }

    #[test]
    fn replicate_casualty_conspire_and_alternative_additional() {
        let rep = as_map(json!({
            "event": "cast.cost",
            "handler_id": "casting.replicate.fixed-mana.v1",
            "replicate": {
                "aura_spell": true,
                "instance_id": "front:replicate:line:2",
                "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0},
                "schema_version": 1
            },
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_replicate_handler(5, &rep).is_err());
        assert_eq!(
            parse_replicate_handler(6, &rep).expect("rep").aura_spell,
            Some(true)
        );

        let cas = as_map(json!({
            "casualty": {"instance_id": "front:casualty:line:1", "minimum_power": 3, "schema_version": 1},
            "event": "cast.cost",
            "handler_id": "casting.casualty.fixed-sacrifice.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_casualty_handler(5, &cas).is_err());
        assert_eq!(
            parse_casualty_handler(6, &cas).expect("cas").minimum_power,
            3
        );

        let con = as_map(json!({
            "conspire": {"instance_id": "front:conspire:line:2", "schema_version": 1},
            "event": "cast.cost",
            "handler_id": "casting.conspire.fixed-tap.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        }));
        assert!(parse_conspire_handler(5, &con).is_err());
        assert!(parse_conspire_handler(6, &con).is_ok());

        let alt = as_map(json!({
            "kind": "alternative_additional_cost",
            "options": [
                {"kind": "behold", "schema_version": 1, "subtype": "dragon"},
                {"amount": 5, "kind": "fixed_life_payment", "schema_version": 1}
            ],
            "schema_version": 1
        }));
        assert!(parse_alternative_additional_cost(5, &alt).is_err());
        assert!(parse_alternative_additional_cost(6, &alt).is_ok());
        assert!(matches!(
            lower_alternative_additional_cost(6, &alt).expect("lower alt"),
            ObjectCost::Alternative { .. }
        ));
        assert!(lower_alternative_additional_cost(5, &alt).is_err());

        let bad_alt = as_map(json!({
            "kind": "alternative_additional_cost",
            "options": [{"kind": "behold", "schema_version": 1, "subtype": "dragon"}],
            "schema_version": 1
        }));
        assert!(parse_alternative_additional_cost(6, &bad_alt).is_err());
    }

    #[test]
    fn targeted_fixed_versions_reject_and_prev6() {
        let v1 = as_map(json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.targeted-fixed.v1",
            "modifier": {"generic": 2, "schema_version": 1, "subject": "source"},
            "schema_version": 1
        }));
        assert!(parse_targeted_fixed_cost_handler(5, &v1).is_err());
        assert!(matches!(
            parse_targeted_fixed_cost_handler(6, &v1).expect("v1"),
            TargetedFixedCostModifierSpec::V1 { generic: 2, .. }
        ));

        let v6 = as_map(json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.targeted-fixed.v1",
            "modifier": {"life": 3, "schema_version": 6, "subject": "source"},
            "schema_version": 1
        }));
        assert!(matches!(
            parse_targeted_fixed_cost_handler(6, &v6).expect("v6"),
            TargetedFixedCostModifierSpec::V6 { life: 3, .. }
        ));

        let v7 = as_map(json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.targeted-fixed.v1",
            "modifier": {
                "mana_reduction": {"GENERIC": 1, "U": 1},
                "schema_version": 7,
                "subject": "spell_target",
                "target_schema": {
                    "categories": ["spell"],
                    "count": 1,
                    "source_exclusion": true,
                    "types_any": ["instant", "sorcery"],
                    "zones": ["stack"]
                }
            },
            "schema_version": 1
        }));
        assert!(matches!(
            parse_targeted_fixed_cost_handler(6, &v7).expect("v7"),
            TargetedFixedCostModifierSpec::V7 { .. }
        ));

        let zero_v1 = as_map(json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.targeted-fixed.v1",
            "modifier": {"generic": 0, "schema_version": 1, "subject": "source"},
            "schema_version": 1
        }));
        assert!(parse_targeted_fixed_cost_handler(6, &zero_v1).is_err());
    }
}
