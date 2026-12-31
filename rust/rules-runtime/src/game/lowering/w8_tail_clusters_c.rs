//! W8_HOOKLIST:
//! Additive Wave 8K zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #381..#420 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (see `w8_reports/w8k_03_tail_c.json`).
//!
//! Covered clusters (52 total blocked_native findings across 52 cards):
//! 1. Rank #381 (7 cards): `cast_origin_zones` filter on fixed spell cost
//!    reduction (`CastOriginZoneFilterSpec`).
//! 2. Rank #382 (7 cards): `choose_permanents_to_keep_by_type` effect node
//!    (`ChoosePermanentsToKeepByTypeSpec`).
//! 3. Rank #387 (7 cards): `remove_one_counter_from_permanent` activation cost
//!    selector (`RemoveOneCounterFromPermanentCostSpec`).
//! 4. Rank #390 (7 cards): `choose_cards_apnap` with `greatest_power_sacrifice`
//!    (`GreatestPowerSacrificeSpec`).
//! 5. Rank #399 (6 cards): `choose_objects` with `cast_snapshot` + `ripple`
//!    (`RippleChooseObjectsSpec`).
//! 6. Rank #405 (6 cards): `set_public_tap_state` with `extra_combat_after_untap`
//!    (`ExtraCombatAfterUntapSpec`).
//! 7. Rank #414 (6 cards): `exile_until_nonland_then_cast` effect node
//!    (`ExileUntilNonlandThenCastSpec`).
//! 8. Rank #420 (6 cards): `exert_source` activation catalog cost field
//!    (`ActivationExertCostSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! on every parsed JSON object, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_c;` alongside sibling `w8_*` modules.
//! 2. Rank #381 (`cast_origin_zones`): in continuous spell-cost reduction
//!    lowering when `ctx.schema_version >= 6` and `cast_origin_zones` or
//!    `excluded_cast_origin_zones` is non-empty, validate via:
//!      `super::w8_tail_clusters_c::parse_cast_origin_zone_filter_spec(ctx.schema_version, node)`.
//! 3. Rank #382 (`choose_permanents_to_keep_by_type`): in `instructions.rs`
//!    opcode dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_c::parse_choose_permanents_to_keep_by_type_spec(ctx.schema_version, node)`.
//! 4. Rank #387 (`remove_one_counter_from_permanent`): in `activations.rs`
//!    selected cost admission when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_c::parse_remove_one_counter_from_permanent_cost_spec(ctx.schema_version, cost)`.
//! 5. Rank #390 (`greatest_power_sacrifice`): in `choose_cards_apnap` lowering
//!    when `ctx.schema_version >= 6` and key `greatest_power_sacrifice` is present,
//!    validate via:
//!      `super::w8_tail_clusters_c::parse_greatest_power_sacrifice_spec(ctx.schema_version, node)`.
//! 6. Rank #399 (`cast_snapshot` / `ripple`): in `choose_objects` lowering
//!    when `ctx.schema_version >= 6` and key `cast_snapshot` is present, validate via:
//!      `super::w8_tail_clusters_c::parse_ripple_choose_objects_spec(ctx.schema_version, node)`.
//! 7. Rank #405 (`extra_combat_after_untap`): in `set_public_tap_state` lowering
//!    when `ctx.schema_version >= 6` and key `extra_combat_after_untap` is present,
//!    validate via:
//!      `super::w8_tail_clusters_c::parse_extra_combat_after_untap_spec(ctx.schema_version, node)`.
//! 8. Rank #414 (`exile_until_nonland_then_cast`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via:
//!      `super::w8_tail_clusters_c::parse_exile_until_nonland_then_cast_spec(ctx.schema_version, node)`.
//! 9. Rank #420 (`exert_source`): in `activations.rs` (`describe_unported_catalog_field`)
//!    when `ctx.schema_version >= 6` and `exert_source == true`, validate via:
//!      `super::w8_tail_clusters_c::parse_activation_exert_cost_spec(ctx.schema_version, raw)`.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, allow_keys, exact_bool, exact_i32, exact_nonempty_str,
    exact_str, exact_str_list, exact_u16, exact_u32, has_exact_keys, require_keys,
};

// ---------------------------------------------------------------------------
// Constants & Shared Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_C_SCHEMA_VERSION: u16 = 6;

const PREDICATE_EXACT_KEYS: &[&str] = &[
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

const CAST_ORIGIN_FILTER_EXACT_KEYS: &[&str] = &[
    "affected_controller",
    "cast_origin_zones",
    "excluded_cast_origin_zones",
    "mana_adjustment",
    "maximum_mana_value",
    "minimum_mana_value",
    "multiplier",
    "ordinal",
    "predicates_any",
    "schema_version",
    "turn_relation",
];

const KEEP_BY_TYPE_REQUIRED_KEYS: &[&str] = &["mode", "op", "player", "schema_version"];
const KEEP_BY_TYPE_ALLOWED_KEYS: &[&str] = &[
    "mode",
    "op",
    "paid_br_keep_chooser_v1",
    "player",
    "schema_version",
];

const REMOVE_ONE_COUNTER_EXACT_KEYS: &[&str] =
    &["another", "card_type", "count", "kind", "zone"];

const GREATEST_SACRIFICE_REQUIRED_KEYS: &[&str] = &[
    "actor",
    "count",
    "greatest_power_sacrifice",
    "op",
    "players",
    "predicate",
    "prompt",
    "then",
    "zone",
];
const GREATEST_SACRIFICE_ALLOWED_KEYS: &[&str] = &[
    "actor",
    "count",
    "greatest_power_sacrifice",
    "op",
    "players",
    "predicate",
    "prompt",
    "target",
    "then",
    "zone",
];

const RIPPLE_CHOOSE_OBJECTS_EXACT_KEYS: &[&str] = &["cast_snapshot", "op", "player", "ripple"];
const RIPPLE_INNER_EXACT_KEYS: &[&str] = &["count", "schema_version"];

const EXTRA_COMBAT_UNTAP_EXACT_KEYS: &[&str] = &["extra_combat_after_untap", "op", "tapped"];

const EXILE_UNTIL_NONLAND_REQUIRED_KEYS: &[&str] = &["op", "player", "schema_version"];
const EXILE_UNTIL_NONLAND_ALLOWED_KEYS: &[&str] =
    &["nonland_cast_limit", "op", "player", "schema_version"];

const ACTIVATION_EXERT_COST_EXACT_KEYS: &[&str] = &[
    "choices",
    "complex_symbols",
    "discard_source",
    "energy_payment",
    "exert_source",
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

const MANA_EXACT_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_C_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_C_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn parse_string_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    exact_str_list(value, label).map(|xs| xs.into_iter().map(str::to_owned).collect())
}

fn parse_opt_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_nonempty_str(value, label)?.to_owned()))
}

fn parse_opt_bool(value: &Value, label: &str) -> LoweringResult<Option<bool>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_bool(value, label)?))
}

fn parse_opt_u16(value: &Value, label: &str) -> LoweringResult<Option<u16>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_u16(value, label)?))
}

fn parse_empty_array(value: &Value, label: &str) -> LoweringResult<()> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if !arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} must be empty in Wave 8K spec, got {} element(s)",
            arr.len()
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Shared Object Predicate Spec (16 exact keys)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TailObjectPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

fn parse_predicate_spec(value: &Value, label: &str) -> LoweringResult<TailObjectPredicateSpec> {
    let obj = has_exact_keys(value, PREDICATE_EXACT_KEYS, label)?;
    Ok(TailObjectPredicateSpec {
        colors_all: parse_string_vec(&obj["colors_all"], &format!("{label}.colors_all"))?,
        colors_any: parse_string_vec(&obj["colors_any"], &format!("{label}.colors_any"))?,
        controller: parse_opt_nonempty_str(&obj["controller"], &format!("{label}.controller"))?,
        exclude_ref: parse_opt_nonempty_str(&obj["exclude_ref"], &format!("{label}.exclude_ref"))?,
        excluded_types: parse_string_vec(
            &obj["excluded_types"],
            &format!("{label}.excluded_types"),
        )?,
        include_phased_out: exact_bool(
            &obj["include_phased_out"],
            &format!("{label}.include_phased_out"),
        )?,
        keywords_all: parse_string_vec(&obj["keywords_all"], &format!("{label}.keywords_all"))?,
        known_to_actor: parse_opt_bool(&obj["known_to_actor"], &format!("{label}.known_to_actor"))?,
        owner: parse_opt_nonempty_str(&obj["owner"], &format!("{label}.owner"))?,
        subtypes_all: parse_string_vec(&obj["subtypes_all"], &format!("{label}.subtypes_all"))?,
        supertypes_all: parse_string_vec(
            &obj["supertypes_all"],
            &format!("{label}.supertypes_all"),
        )?,
        tapped: parse_opt_bool(&obj["tapped"], &format!("{label}.tapped"))?,
        token: parse_opt_bool(&obj["token"], &format!("{label}.token"))?,
        types_all: parse_string_vec(&obj["types_all"], &format!("{label}.types_all"))?,
        types_any: parse_string_vec(&obj["types_any"], &format!("{label}.types_any"))?,
        zones: parse_string_vec(&obj["zones"], &format!("{label}.zones"))?,
    })
}

// ---------------------------------------------------------------------------
// 1. Rank #381 — CastOriginZoneFilterSpec (7 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CastOriginAffectedController {
    SourceController,
    SourceOpponents,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastOriginZoneFilterSpec {
    pub schema_version: u16,
    pub affected_controller: CastOriginAffectedController,
    pub cast_origin_zones: Vec<String>,
    pub excluded_cast_origin_zones: Vec<String>,
    pub mana_adjustment: BTreeMap<String, i32>,
    pub minimum_mana_value: Option<u16>,
    pub maximum_mana_value: Option<u16>,
    pub multiplier: Option<u16>,
    pub ordinal: String,
    pub turn_relation: String,
    pub predicates_any: Vec<TailObjectPredicateSpec>,
}

pub fn parse_cast_origin_zone_filter_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<CastOriginZoneFilterSpec> {
    let label = "cast_origin_zones";
    require_schema_v6(schema_version, label)?;
    let obj = has_exact_keys(raw, CAST_ORIGIN_FILTER_EXACT_KEYS, label)?;

    let node_sv = exact_u16(&obj["schema_version"], "cast_origin_zones.schema_version")?;
    if node_sv != 2 {
        return Err(LoweringError::native(format!(
            "cast_origin_zones.schema_version must be 2, got {node_sv}"
        )));
    }

    let affected_controller = match exact_str(
        &obj["affected_controller"],
        "cast_origin_zones.affected_controller",
    )? {
        "source_controller" => CastOriginAffectedController::SourceController,
        "source_opponents" => CastOriginAffectedController::SourceOpponents,
        other => {
            return Err(LoweringError::native(format!(
                "cast_origin_zones.affected_controller has unsupported value {other:?}"
            )));
        }
    };

    let cast_origin_zones =
        parse_string_vec(&obj["cast_origin_zones"], "cast_origin_zones.cast_origin_zones")?;
    let excluded_cast_origin_zones = parse_string_vec(
        &obj["excluded_cast_origin_zones"],
        "cast_origin_zones.excluded_cast_origin_zones",
    )?;
    if cast_origin_zones.is_empty() && excluded_cast_origin_zones.is_empty() {
        return Err(LoweringError::native(
            "cast_origin_zones requires non-empty cast_origin_zones or excluded_cast_origin_zones",
        ));
    }

    let adj_obj = require_object(&obj["mana_adjustment"], "cast_origin_zones.mana_adjustment")?;
    if adj_obj.is_empty() {
        return Err(LoweringError::native(
            "cast_origin_zones.mana_adjustment must be non-empty",
        ));
    }
    let mut mana_adjustment = BTreeMap::new();
    for (k, v) in adj_obj {
        if !MANA_EXACT_KEYS.contains(&k.as_str()) {
            return Err(LoweringError::native(format!(
                "cast_origin_zones.mana_adjustment has unexpected mana key {k:?}"
            )));
        }
        let delta = exact_i32(v, &format!("cast_origin_zones.mana_adjustment.{k}"))?;
        if delta == 0 {
            return Err(LoweringError::native(format!(
                "cast_origin_zones.mana_adjustment.{k} must be non-zero"
            )));
        }
        mana_adjustment.insert(k.clone(), delta);
    }

    let ordinal = exact_str(&obj["ordinal"], "cast_origin_zones.ordinal")?;
    if ordinal != "any" {
        return Err(LoweringError::native(format!(
            "cast_origin_zones.ordinal must be \"any\", got {ordinal:?}"
        )));
    }
    let turn_relation = exact_str(&obj["turn_relation"], "cast_origin_zones.turn_relation")?;
    if turn_relation != "any" {
        return Err(LoweringError::native(format!(
            "cast_origin_zones.turn_relation must be \"any\", got {turn_relation:?}"
        )));
    }

    let preds_arr = obj["predicates_any"]
        .as_array()
        .ok_or_else(|| LoweringError::native("cast_origin_zones.predicates_any must be an array"))?;
    if preds_arr.is_empty() {
        return Err(LoweringError::native(
            "cast_origin_zones.predicates_any must be non-empty",
        ));
    }
    let mut predicates_any = Vec::with_capacity(preds_arr.len());
    for (idx, p) in preds_arr.iter().enumerate() {
        predicates_any.push(parse_predicate_spec(
            p,
            &format!("cast_origin_zones.predicates_any[{idx}]"),
        )?);
    }

    Ok(CastOriginZoneFilterSpec {
        schema_version: node_sv,
        affected_controller,
        cast_origin_zones,
        excluded_cast_origin_zones,
        mana_adjustment,
        minimum_mana_value: parse_opt_u16(
            &obj["minimum_mana_value"],
            "cast_origin_zones.minimum_mana_value",
        )?,
        maximum_mana_value: parse_opt_u16(
            &obj["maximum_mana_value"],
            "cast_origin_zones.maximum_mana_value",
        )?,
        multiplier: parse_opt_u16(&obj["multiplier"], "cast_origin_zones.multiplier")?,
        ordinal: ordinal.to_owned(),
        turn_relation: turn_relation.to_owned(),
        predicates_any,
    })
}

// ---------------------------------------------------------------------------
// 2. Rank #382 — ChoosePermanentsToKeepByTypeSpec (7 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum KeepByTypeMode {
    ControllerCreatureChoice,
    NonlandSelfChoice,
    OpponentAllTypesChoice,
    CreatureOrPlaneswalkerSelfChoice,
    NonlandControllerChoice,
    LandSelfChoice,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoosePermanentsToKeepByTypeSpec {
    pub op: String,
    pub mode: KeepByTypeMode,
    pub player: String,
    pub schema_version: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub paid_br_keep_chooser_v1: Option<u16>,
}

pub fn parse_choose_permanents_to_keep_by_type_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<ChoosePermanentsToKeepByTypeSpec> {
    let label = "choose_permanents_to_keep_by_type";
    require_schema_v6(schema_version, label)?;
    let obj = require_keys(raw, KEEP_BY_TYPE_REQUIRED_KEYS, label)?;
    allow_keys(raw, KEEP_BY_TYPE_ALLOWED_KEYS, label)?;

    let op = exact_str(&obj["op"], "choose_permanents_to_keep_by_type.op")?;
    if op != "choose_permanents_to_keep_by_type" {
        return Err(LoweringError::native(format!(
            "choose_permanents_to_keep_by_type.op must match opcode, got {op:?}"
        )));
    }
    let mode = match exact_str(&obj["mode"], "choose_permanents_to_keep_by_type.mode")? {
        "controller_creature_choice" => KeepByTypeMode::ControllerCreatureChoice,
        "nonland_self_choice" => KeepByTypeMode::NonlandSelfChoice,
        "opponent_all_types_choice" => KeepByTypeMode::OpponentAllTypesChoice,
        "creature_or_planeswalker_self_choice" => KeepByTypeMode::CreatureOrPlaneswalkerSelfChoice,
        "nonland_controller_choice" => KeepByTypeMode::NonlandControllerChoice,
        "land_self_choice" => KeepByTypeMode::LandSelfChoice,
        other => {
            return Err(LoweringError::native(format!(
                "choose_permanents_to_keep_by_type.mode has unsupported value {other:?}"
            )));
        }
    };
    let player = exact_str(&obj["player"], "choose_permanents_to_keep_by_type.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "choose_permanents_to_keep_by_type.player must be \"$controller\", got {player:?}"
        )));
    }
    let node_sv = exact_u16(
        &obj["schema_version"],
        "choose_permanents_to_keep_by_type.schema_version",
    )?;
    if !(1..=3).contains(&node_sv) {
        return Err(LoweringError::native(format!(
            "choose_permanents_to_keep_by_type.schema_version must be in 1..=3, got {node_sv}"
        )));
    }
    let paid_br_keep_chooser_v1 = match obj.get("paid_br_keep_chooser_v1") {
        Some(v) => {
            let n = exact_u16(
                v,
                "choose_permanents_to_keep_by_type.paid_br_keep_chooser_v1",
            )?;
            if n == 0 {
                return Err(LoweringError::native(
                    "choose_permanents_to_keep_by_type.paid_br_keep_chooser_v1 must be >= 1",
                ));
            }
            Some(n)
        }
        None => None,
    };

    Ok(ChoosePermanentsToKeepByTypeSpec {
        op: op.to_owned(),
        mode,
        player: player.to_owned(),
        schema_version: node_sv,
        paid_br_keep_chooser_v1,
    })
}

// ---------------------------------------------------------------------------
// 3. Rank #387 — RemoveOneCounterFromPermanentCostSpec (7 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "filter_kind", rename_all = "snake_case")]
pub enum CounterRemovalCardTypeFilter {
    Permanent,
    Creature,
    OtherCreature,
    NonlandPermanent,
    PermanentWithCounters { counter_kinds: Vec<String> },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveOneCounterFromPermanentCostSpec {
    pub kind: String,
    pub another: bool,
    pub count: u16,
    pub zone: String,
    pub card_type: String,
    pub parsed_filter: CounterRemovalCardTypeFilter,
}

fn parse_counter_removal_filter(card_type: &str) -> LoweringResult<CounterRemovalCardTypeFilter> {
    match card_type {
        "permanent" => Ok(CounterRemovalCardTypeFilter::Permanent),
        "creature" => Ok(CounterRemovalCardTypeFilter::Creature),
        "other creature" => Ok(CounterRemovalCardTypeFilter::OtherCreature),
        "nonland permanent" => Ok(CounterRemovalCardTypeFilter::NonlandPermanent),
        other if other.starts_with("permanent:") => {
            let kinds: Vec<String> = other["permanent:".len()..]
                .split('|')
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned)
                .collect();
            if kinds.is_empty() {
                return Err(LoweringError::native(format!(
                    "remove_one_counter_from_permanent.card_type has empty counter list: {other:?}"
                )));
            }
            Ok(CounterRemovalCardTypeFilter::PermanentWithCounters {
                counter_kinds: kinds,
            })
        }
        other => Err(LoweringError::native(format!(
            "remove_one_counter_from_permanent.card_type has unsupported filter {other:?}"
        ))),
    }
}

pub fn parse_remove_one_counter_from_permanent_cost_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<RemoveOneCounterFromPermanentCostSpec> {
    let label = "remove_one_counter_from_permanent";
    require_schema_v6(schema_version, label)?;
    let obj = has_exact_keys(raw, REMOVE_ONE_COUNTER_EXACT_KEYS, label)?;

    let kind = exact_str(&obj["kind"], "remove_one_counter_from_permanent.kind")?;
    if kind != "remove_one_counter_from_permanent" {
        return Err(LoweringError::native(format!(
            "remove_one_counter_from_permanent.kind mismatch: {kind:?}"
        )));
    }
    let another = exact_bool(&obj["another"], "remove_one_counter_from_permanent.another")?;
    let count = exact_u16(&obj["count"], "remove_one_counter_from_permanent.count")?;
    if count != 1 {
        return Err(LoweringError::native(format!(
            "remove_one_counter_from_permanent.count must be 1, got {count}"
        )));
    }
    let zone = exact_str(&obj["zone"], "remove_one_counter_from_permanent.zone")?;
    if zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "remove_one_counter_from_permanent.zone must be \"battlefield\", got {zone:?}"
        )));
    }
    let card_type = exact_nonempty_str(
        &obj["card_type"],
        "remove_one_counter_from_permanent.card_type",
    )?;
    let parsed_filter = parse_counter_removal_filter(card_type)?;

    Ok(RemoveOneCounterFromPermanentCostSpec {
        kind: kind.to_owned(),
        another,
        count,
        zone: zone.to_owned(),
        card_type: card_type.to_owned(),
        parsed_filter,
    })
}

// ---------------------------------------------------------------------------
// 4. Rank #390 — GreatestPowerSacrificeSpec (7 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum GreatestSacrificeMetric {
    ManaValue,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "variant", rename_all = "snake_case")]
pub enum GreatestPowerSacrificeVariant {
    LostLifeOnly {
        schema_version: u16,
        lost_life_only: bool,
    },
    ByMetric {
        schema_version: u16,
        metric: GreatestSacrificeMetric,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_opponent_only: Option<bool>,
    },
    GainMaximum {
        schema_version: u16,
        gain_maximum: bool,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum ApnapPlayersTarget {
    Opponents,
    Explicit(Vec<String>),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GreatestPowerSacrificeSpec {
    pub op: String,
    pub actor: String,
    pub count: u16,
    pub players: ApnapPlayersTarget,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target: Option<String>,
    pub predicate: TailObjectPredicateSpec,
    pub prompt: String,
    pub then: String,
    pub zone: String,
    pub greatest_power_sacrifice: GreatestPowerSacrificeVariant,
}

fn parse_greatest_power_sacrifice_variant(
    value: &Value,
) -> LoweringResult<GreatestPowerSacrificeVariant> {
    let label = "choose_cards_apnap.greatest_power_sacrifice";
    let obj = require_object(value, label)?;
    let sv = exact_u16(
        obj.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{label} missing schema_version")))?,
        &format!("{label}.schema_version"),
    )?;
    match sv {
        1 => {
            has_exact_keys(value, &["lost_life_only", "schema_version"], label)?;
            Ok(GreatestPowerSacrificeVariant::LostLifeOnly {
                schema_version: sv,
                lost_life_only: exact_bool(
                    &obj["lost_life_only"],
                    &format!("{label}.lost_life_only"),
                )?,
            })
        }
        3 => {
            has_exact_keys(value, &["metric", "schema_version"], label)?;
            let metric = match exact_str(&obj["metric"], &format!("{label}.metric"))? {
                "mana_value" => GreatestSacrificeMetric::ManaValue,
                other => {
                    return Err(LoweringError::native(format!(
                        "{label}.metric has unsupported value {other:?}"
                    )));
                }
            };
            Ok(GreatestPowerSacrificeVariant::ByMetric {
                schema_version: sv,
                metric,
                target_opponent_only: None,
            })
        }
        5 => {
            has_exact_keys(
                value,
                &["metric", "schema_version", "target_opponent_only"],
                label,
            )?;
            let metric = match exact_str(&obj["metric"], &format!("{label}.metric"))? {
                "mana_value" => GreatestSacrificeMetric::ManaValue,
                other => {
                    return Err(LoweringError::native(format!(
                        "{label}.metric has unsupported value {other:?}"
                    )));
                }
            };
            Ok(GreatestPowerSacrificeVariant::ByMetric {
                schema_version: sv,
                metric,
                target_opponent_only: Some(exact_bool(
                    &obj["target_opponent_only"],
                    &format!("{label}.target_opponent_only"),
                )?),
            })
        }
        6 => {
            has_exact_keys(value, &["gain_maximum", "schema_version"], label)?;
            Ok(GreatestPowerSacrificeVariant::GainMaximum {
                schema_version: sv,
                gain_maximum: exact_bool(
                    &obj["gain_maximum"],
                    &format!("{label}.gain_maximum"),
                )?,
            })
        }
        other => Err(LoweringError::native(format!(
            "{label}.schema_version must be one of 1, 3, 5, 6, got {other}"
        ))),
    }
}

pub fn parse_greatest_power_sacrifice_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<GreatestPowerSacrificeSpec> {
    let label = "choose_cards_apnap";
    require_schema_v6(schema_version, label)?;
    let obj = require_keys(raw, GREATEST_SACRIFICE_REQUIRED_KEYS, label)?;
    allow_keys(raw, GREATEST_SACRIFICE_ALLOWED_KEYS, label)?;

    let op = exact_str(&obj["op"], "choose_cards_apnap.op")?;
    if op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "choose_cards_apnap.op mismatch: {op:?}"
        )));
    }
    let actor = exact_str(&obj["actor"], "choose_cards_apnap.actor")?;
    if actor != "$controller" {
        return Err(LoweringError::native(format!(
            "choose_cards_apnap.actor must be \"$controller\", got {actor:?}"
        )));
    }
    let count = exact_u16(&obj["count"], "choose_cards_apnap.count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "choose_cards_apnap.count must be positive",
        ));
    }
    let players = match &obj["players"] {
        Value::String(s) if s == "opponents" => ApnapPlayersTarget::Opponents,
        Value::Array(_) => {
            let list = parse_string_vec(&obj["players"], "choose_cards_apnap.players")?;
            if list.is_empty() {
                return Err(LoweringError::native(
                    "choose_cards_apnap.players list must be non-empty",
                ));
            }
            ApnapPlayersTarget::Explicit(list)
        }
        _ => {
            return Err(LoweringError::native(
                "choose_cards_apnap.players must be \"opponents\" or a non-empty string array",
            ));
        }
    };
    let target = match obj.get("target") {
        Some(v) => Some(exact_nonempty_str(v, "choose_cards_apnap.target")?.to_owned()),
        None => None,
    };
    let predicate = parse_predicate_spec(&obj["predicate"], "choose_cards_apnap.predicate")?;
    let prompt = exact_nonempty_str(&obj["prompt"], "choose_cards_apnap.prompt")?;
    let then = exact_str(&obj["then"], "choose_cards_apnap.then")?;
    if then != "sacrifice" {
        return Err(LoweringError::native(format!(
            "choose_cards_apnap.then must be \"sacrifice\", got {then:?}"
        )));
    }
    let zone = exact_str(&obj["zone"], "choose_cards_apnap.zone")?;
    if zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "choose_cards_apnap.zone must be \"battlefield\", got {zone:?}"
        )));
    }
    let greatest_power_sacrifice =
        parse_greatest_power_sacrifice_variant(&obj["greatest_power_sacrifice"])?;

    Ok(GreatestPowerSacrificeSpec {
        op: op.to_owned(),
        actor: actor.to_owned(),
        count,
        players,
        target,
        predicate,
        prompt: prompt.to_owned(),
        then: then.to_owned(),
        zone: zone.to_owned(),
        greatest_power_sacrifice,
    })
}

// ---------------------------------------------------------------------------
// 5. Rank #399 — RippleChooseObjectsSpec (6 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RippleSpec {
    pub count: u16,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RippleChooseObjectsSpec {
    pub op: String,
    pub player: String,
    pub cast_snapshot: String,
    pub ripple: RippleSpec,
}

pub fn parse_ripple_choose_objects_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<RippleChooseObjectsSpec> {
    let label = "choose_objects.ripple";
    require_schema_v6(schema_version, label)?;
    let obj = has_exact_keys(raw, RIPPLE_CHOOSE_OBJECTS_EXACT_KEYS, label)?;

    let op = exact_str(&obj["op"], "choose_objects.op")?;
    if op != "choose_objects" {
        return Err(LoweringError::native(format!(
            "choose_objects.op mismatch: {op:?}"
        )));
    }
    let player = exact_str(&obj["player"], "choose_objects.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "choose_objects.player must be \"$controller\", got {player:?}"
        )));
    }
    let cast_snapshot = exact_str(&obj["cast_snapshot"], "choose_objects.cast_snapshot")?;
    if cast_snapshot != "$context.ripple_cast_snapshot" {
        return Err(LoweringError::native(format!(
            "choose_objects.cast_snapshot must be \"$context.ripple_cast_snapshot\", got {cast_snapshot:?}"
        )));
    }

    let ripple_obj = has_exact_keys(&obj["ripple"], RIPPLE_INNER_EXACT_KEYS, "choose_objects.ripple")?;
    let ripple_count = exact_u16(&ripple_obj["count"], "choose_objects.ripple.count")?;
    if ripple_count == 0 {
        return Err(LoweringError::native(
            "choose_objects.ripple.count must be positive",
        ));
    }
    let ripple_sv = exact_u16(
        &ripple_obj["schema_version"],
        "choose_objects.ripple.schema_version",
    )?;
    if ripple_sv != 1 {
        return Err(LoweringError::native(format!(
            "choose_objects.ripple.schema_version must be 1, got {ripple_sv}"
        )));
    }

    Ok(RippleChooseObjectsSpec {
        op: op.to_owned(),
        player: player.to_owned(),
        cast_snapshot: cast_snapshot.to_owned(),
        ripple: RippleSpec {
            count: ripple_count,
            schema_version: ripple_sv,
        },
    })
}

// ---------------------------------------------------------------------------
// 6. Rank #405 — ExtraCombatAfterUntapSpec (6 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "mode", rename_all = "snake_case")]
pub enum ExtraCombatUntapMode {
    ControlledCreatures {
        schema_version: u16,
        controlled_creatures: bool,
    },
    AttackingCreatures {
        schema_version: u16,
        attacking_creatures: bool,
    },
    ControlledCreaturesMainPair {
        schema_version: u16,
        controlled_creatures_main_pair: bool,
    },
    AttackingCreaturesWithKeywords {
        schema_version: u16,
        attacking_creatures_with_keywords: bool,
    },
    GoadAttackers {
        schema_version: u16,
        goad_attackers: bool,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtraCombatAfterUntapSpec {
    pub op: String,
    pub tapped: bool,
    pub extra_combat_after_untap: ExtraCombatUntapMode,
}

fn parse_extra_combat_untap_mode(value: &Value) -> LoweringResult<ExtraCombatUntapMode> {
    let label = "set_public_tap_state.extra_combat_after_untap";
    let obj = require_object(value, label)?;
    let sv = exact_u16(
        obj.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{label} missing schema_version")))?,
        &format!("{label}.schema_version"),
    )?;
    match sv {
        1 => {
            has_exact_keys(value, &["controlled_creatures", "schema_version"], label)?;
            let flag = exact_bool(
                &obj["controlled_creatures"],
                &format!("{label}.controlled_creatures"),
            )?;
            if !flag {
                return Err(LoweringError::native(format!(
                    "{label}.controlled_creatures must be true"
                )));
            }
            Ok(ExtraCombatUntapMode::ControlledCreatures {
                schema_version: sv,
                controlled_creatures: flag,
            })
        }
        4 => {
            has_exact_keys(value, &["attacking_creatures", "schema_version"], label)?;
            let flag = exact_bool(
                &obj["attacking_creatures"],
                &format!("{label}.attacking_creatures"),
            )?;
            if !flag {
                return Err(LoweringError::native(format!(
                    "{label}.attacking_creatures must be true"
                )));
            }
            Ok(ExtraCombatUntapMode::AttackingCreatures {
                schema_version: sv,
                attacking_creatures: flag,
            })
        }
        5 => {
            has_exact_keys(
                value,
                &["controlled_creatures_main_pair", "schema_version"],
                label,
            )?;
            let flag = exact_bool(
                &obj["controlled_creatures_main_pair"],
                &format!("{label}.controlled_creatures_main_pair"),
            )?;
            if !flag {
                return Err(LoweringError::native(format!(
                    "{label}.controlled_creatures_main_pair must be true"
                )));
            }
            Ok(ExtraCombatUntapMode::ControlledCreaturesMainPair {
                schema_version: sv,
                controlled_creatures_main_pair: flag,
            })
        }
        7 => {
            has_exact_keys(
                value,
                &["attacking_creatures_with_keywords", "schema_version"],
                label,
            )?;
            let flag = exact_bool(
                &obj["attacking_creatures_with_keywords"],
                &format!("{label}.attacking_creatures_with_keywords"),
            )?;
            if !flag {
                return Err(LoweringError::native(format!(
                    "{label}.attacking_creatures_with_keywords must be true"
                )));
            }
            Ok(ExtraCombatUntapMode::AttackingCreaturesWithKeywords {
                schema_version: sv,
                attacking_creatures_with_keywords: flag,
            })
        }
        14 => {
            has_exact_keys(value, &["goad_attackers", "schema_version"], label)?;
            let flag = exact_bool(&obj["goad_attackers"], &format!("{label}.goad_attackers"))?;
            if !flag {
                return Err(LoweringError::native(format!(
                    "{label}.goad_attackers must be true"
                )));
            }
            Ok(ExtraCombatUntapMode::GoadAttackers {
                schema_version: sv,
                goad_attackers: flag,
            })
        }
        other => Err(LoweringError::native(format!(
            "{label}.schema_version must be one of 1, 4, 5, 7, 14, got {other}"
        ))),
    }
}

pub fn parse_extra_combat_after_untap_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<ExtraCombatAfterUntapSpec> {
    let label = "set_public_tap_state";
    require_schema_v6(schema_version, label)?;
    let obj = has_exact_keys(raw, EXTRA_COMBAT_UNTAP_EXACT_KEYS, label)?;

    let op = exact_str(&obj["op"], "set_public_tap_state.op")?;
    if op != "set_public_tap_state" {
        return Err(LoweringError::native(format!(
            "set_public_tap_state.op mismatch: {op:?}"
        )));
    }
    let tapped = exact_bool(&obj["tapped"], "set_public_tap_state.tapped")?;
    if tapped {
        return Err(LoweringError::native(
            "set_public_tap_state.tapped must be false when extra_combat_after_untap is present",
        ));
    }
    let extra_combat_after_untap =
        parse_extra_combat_untap_mode(&obj["extra_combat_after_untap"])?;

    Ok(ExtraCombatAfterUntapSpec {
        op: op.to_owned(),
        tapped,
        extra_combat_after_untap,
    })
}

// ---------------------------------------------------------------------------
// 7. Rank #414 — ExileUntilNonlandThenCastSpec (6 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileUntilNonlandThenCastSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub nonland_cast_limit: Option<u16>,
}

pub fn parse_exile_until_nonland_then_cast_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<ExileUntilNonlandThenCastSpec> {
    let label = "exile_until_nonland_then_cast";
    require_schema_v6(schema_version, label)?;
    let obj = require_keys(raw, EXILE_UNTIL_NONLAND_REQUIRED_KEYS, label)?;
    allow_keys(raw, EXILE_UNTIL_NONLAND_ALLOWED_KEYS, label)?;

    let op = exact_str(&obj["op"], "exile_until_nonland_then_cast.op")?;
    if op != "exile_until_nonland_then_cast" {
        return Err(LoweringError::native(format!(
            "exile_until_nonland_then_cast.op mismatch: {op:?}"
        )));
    }
    let player = exact_str(&obj["player"], "exile_until_nonland_then_cast.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "exile_until_nonland_then_cast.player must be \"$controller\", got {player:?}"
        )));
    }
    let node_sv = exact_u16(
        &obj["schema_version"],
        "exile_until_nonland_then_cast.schema_version",
    )?;
    if !(1..=4).contains(&node_sv) {
        return Err(LoweringError::native(format!(
            "exile_until_nonland_then_cast.schema_version must be in 1..=4, got {node_sv}"
        )));
    }
    let nonland_cast_limit = match obj.get("nonland_cast_limit") {
        Some(v) => {
            let n = exact_u16(v, "exile_until_nonland_then_cast.nonland_cast_limit")?;
            if n == 0 {
                return Err(LoweringError::native(
                    "exile_until_nonland_then_cast.nonland_cast_limit must be positive",
                ));
            }
            Some(n)
        }
        None => None,
    };

    Ok(ExileUntilNonlandThenCastSpec {
        op: op.to_owned(),
        player: player.to_owned(),
        schema_version: node_sv,
        nonland_cast_limit,
    })
}

// ---------------------------------------------------------------------------
// 8. Rank #420 — ActivationExertCostSpec (6 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExertManaSpec {
    #[serde(rename = "W")]
    pub w: u16,
    #[serde(rename = "U")]
    pub u: u16,
    #[serde(rename = "B")]
    pub b: u16,
    #[serde(rename = "R")]
    pub r: u16,
    #[serde(rename = "G")]
    pub g: u16,
    #[serde(rename = "C")]
    pub c: u16,
    #[serde(rename = "GENERIC")]
    pub generic: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationExertCostSpec {
    pub exert_source: bool,
    pub tap_source: bool,
    pub untap_source: bool,
    pub sacrifice_source: bool,
    pub discard_source: bool,
    pub exile_source: bool,
    pub energy_payment: u16,
    pub life_payment: u32,
    pub mana: ExertManaSpec,
    pub text: String,
}

pub fn parse_activation_exert_cost_spec(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<ActivationExertCostSpec> {
    let label = "activation_cost.exert_source";
    require_schema_v6(schema_version, label)?;
    let obj = has_exact_keys(raw, ACTIVATION_EXERT_COST_EXACT_KEYS, label)?;

    let exert_source = exact_bool(&obj["exert_source"], "activation_cost.exert_source")?;
    if !exert_source {
        return Err(LoweringError::native(
            "activation_cost.exert_source must be true",
        ));
    }
    parse_empty_array(&obj["choices"], "activation_cost.choices")?;
    parse_empty_array(&obj["complex_symbols"], "activation_cost.complex_symbols")?;
    parse_empty_array(&obj["uncompiled_costs"], "activation_cost.uncompiled_costs")?;
    if !obj["loyalty_delta"].is_null() {
        return Err(LoweringError::native(
            "activation_cost.loyalty_delta must be null for exert_source spec",
        ));
    }
    if !obj["source_counter_removal_cost"].is_null() {
        return Err(LoweringError::native(
            "activation_cost.source_counter_removal_cost must be null for exert_source spec",
        ));
    }

    let mana_obj = has_exact_keys(&obj["mana"], MANA_EXACT_KEYS, "activation_cost.mana")?;
    let mana = ExertManaSpec {
        w: exact_u16(&mana_obj["W"], "activation_cost.mana.W")?,
        u: exact_u16(&mana_obj["U"], "activation_cost.mana.U")?,
        b: exact_u16(&mana_obj["B"], "activation_cost.mana.B")?,
        r: exact_u16(&mana_obj["R"], "activation_cost.mana.R")?,
        g: exact_u16(&mana_obj["G"], "activation_cost.mana.G")?,
        c: exact_u16(&mana_obj["C"], "activation_cost.mana.C")?,
        generic: exact_u16(&mana_obj["GENERIC"], "activation_cost.mana.GENERIC")?,
    };

    Ok(ActivationExertCostSpec {
        exert_source,
        tap_source: exact_bool(&obj["tap_source"], "activation_cost.tap_source")?,
        untap_source: exact_bool(&obj["untap_source"], "activation_cost.untap_source")?,
        sacrifice_source: exact_bool(
            &obj["sacrifice_source"],
            "activation_cost.sacrifice_source",
        )?,
        discard_source: exact_bool(&obj["discard_source"], "activation_cost.discard_source")?,
        exile_source: exact_bool(&obj["exile_source"], "activation_cost.exile_source")?,
        energy_payment: exact_u16(&obj["energy_payment"], "activation_cost.energy_payment")?,
        life_payment: exact_u32(&obj["life_payment"], "activation_cost.life_payment")?,
        mana,
        text: exact_nonempty_str(&obj["text"], "activation_cost.text")?.to_owned(),
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (5 focused tests covering all 8 clusters)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn cast_origin_zones_and_keep_by_type_roundtrip_and_strict_gates() {
        let origin_raw = json!({
            "affected_controller": "source_controller",
            "cast_origin_zones": ["graveyard", "exile"],
            "excluded_cast_origin_zones": [],
            "mana_adjustment": {"GENERIC": -2},
            "maximum_mana_value": null,
            "minimum_mana_value": null,
            "multiplier": null,
            "ordinal": "any",
            "predicates_any": [{
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": []
            }],
            "schema_version": 2,
            "turn_relation": "any"
        });
        assert!(parse_cast_origin_zone_filter_spec(5, &origin_raw).is_err());
        let parsed = parse_cast_origin_zone_filter_spec(6, &origin_raw).expect("valid origin");
        assert_eq!(parsed.cast_origin_zones, vec!["graveyard", "exile"]);
        let roundtrip: CastOriginZoneFilterSpec =
            serde_json::from_value(serde_json::to_value(&parsed).unwrap()).unwrap();
        assert_eq!(roundtrip, parsed);

        let mut bad_origin = origin_raw.clone();
        bad_origin.as_object_mut().unwrap().insert("extra".into(), json!(1));
        assert!(parse_cast_origin_zone_filter_spec(6, &bad_origin).is_err());

        let keep_raw = json!({
            "mode": "nonland_self_choice",
            "op": "choose_permanents_to_keep_by_type",
            "paid_br_keep_chooser_v1": 1,
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_permanents_to_keep_by_type_spec(5, &keep_raw).is_err());
        let keep_parsed =
            parse_choose_permanents_to_keep_by_type_spec(6, &keep_raw).expect("valid keep");
        assert_eq!(keep_parsed.mode, KeepByTypeMode::NonlandSelfChoice);
        assert_eq!(keep_parsed.paid_br_keep_chooser_v1, Some(1));
        let keep_rt: ChoosePermanentsToKeepByTypeSpec =
            serde_json::from_value(serde_json::to_value(&keep_parsed).unwrap()).unwrap();
        assert_eq!(keep_rt, keep_parsed);
    }

    #[test]
    fn remove_one_counter_cost_filters_and_rejects_bad_count() {
        let raw = json!({
            "another": false,
            "card_type": "permanent:+1/+1|charge",
            "count": 1,
            "kind": "remove_one_counter_from_permanent",
            "zone": "battlefield"
        });
        assert!(parse_remove_one_counter_from_permanent_cost_spec(5, &raw).is_err());
        let parsed =
            parse_remove_one_counter_from_permanent_cost_spec(6, &raw).expect("valid cost");
        assert_eq!(
            parsed.parsed_filter,
            CounterRemovalCardTypeFilter::PermanentWithCounters {
                counter_kinds: vec!["+1/+1".into(), "charge".into()],
            }
        );
        let rt: RemoveOneCounterFromPermanentCostSpec =
            serde_json::from_value(serde_json::to_value(&parsed).unwrap()).unwrap();
        assert_eq!(rt, parsed);

        let mut bad_count = raw.clone();
        bad_count.as_object_mut().unwrap().insert("count".into(), json!(2));
        assert!(parse_remove_one_counter_from_permanent_cost_spec(6, &bad_count).is_err());
    }

    #[test]
    fn greatest_power_sacrifice_variants_roundtrip_strictly() {
        let raw = json!({
            "actor": "$controller",
            "count": 1,
            "greatest_power_sacrifice": {
                "metric": "mana_value",
                "schema_version": 5,
                "target_opponent_only": true
            },
            "op": "choose_cards_apnap",
            "players": ["$target.0"],
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": ["creature", "planeswalker"],
                "zones": ["battlefield"]
            },
            "prompt": "Choose a creature or planeswalker you control with the greatest mana value to sacrifice.",
            "target": "$target.0",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(parse_greatest_power_sacrifice_spec(5, &raw).is_err());
        let parsed = parse_greatest_power_sacrifice_spec(6, &raw).expect("valid sacrifice spec");
        assert_eq!(
            parsed.greatest_power_sacrifice,
            GreatestPowerSacrificeVariant::ByMetric {
                schema_version: 5,
                metric: GreatestSacrificeMetric::ManaValue,
                target_opponent_only: Some(true),
            }
        );
        let rt: GreatestPowerSacrificeSpec =
            serde_json::from_value(serde_json::to_value(&parsed).unwrap()).unwrap();
        assert_eq!(rt, parsed);
    }

    #[test]
    fn ripple_and_extra_combat_untap_roundtrip_and_reject_invalid() {
        let ripple_raw = json!({
            "cast_snapshot": "$context.ripple_cast_snapshot",
            "op": "choose_objects",
            "player": "$controller",
            "ripple": {"count": 4, "schema_version": 1}
        });
        assert!(parse_ripple_choose_objects_spec(5, &ripple_raw).is_err());
        let ripple = parse_ripple_choose_objects_spec(6, &ripple_raw).expect("valid ripple");
        assert_eq!(ripple.ripple.count, 4);
        let ripple_rt: RippleChooseObjectsSpec =
            serde_json::from_value(serde_json::to_value(&ripple).unwrap()).unwrap();
        assert_eq!(ripple_rt, ripple);

        let untap_raw = json!({
            "extra_combat_after_untap": {
                "attacking_creatures_with_keywords": true,
                "schema_version": 7
            },
            "op": "set_public_tap_state",
            "tapped": false
        });
        assert!(parse_extra_combat_after_untap_spec(5, &untap_raw).is_err());
        let untap = parse_extra_combat_after_untap_spec(6, &untap_raw).expect("valid untap");
        assert_eq!(
            untap.extra_combat_after_untap,
            ExtraCombatUntapMode::AttackingCreaturesWithKeywords {
                schema_version: 7,
                attacking_creatures_with_keywords: true,
            }
        );
        let mut bad_tapped = untap_raw.clone();
        bad_tapped.as_object_mut().unwrap().insert("tapped".into(), json!(true));
        assert!(parse_extra_combat_after_untap_spec(6, &bad_tapped).is_err());
    }

    #[test]
    fn exile_until_nonland_and_exert_source_roundtrip_and_deny_unknown() {
        let exile_raw = json!({
            "nonland_cast_limit": 8,
            "op": "exile_until_nonland_then_cast",
            "player": "$controller",
            "schema_version": 2
        });
        assert!(parse_exile_until_nonland_then_cast_spec(5, &exile_raw).is_err());
        let exile =
            parse_exile_until_nonland_then_cast_spec(6, &exile_raw).expect("valid exile spec");
        assert_eq!(exile.nonland_cast_limit, Some(8));
        let exile_rt: ExileUntilNonlandThenCastSpec =
            serde_json::from_value(serde_json::to_value(&exile).unwrap()).unwrap();
        assert_eq!(exile_rt, exile);

        let exert_raw = json!({
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exert_source": true,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 1},
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": true,
            "text": "{2}{W}, {T}, Exert this creature",
            "uncompiled_costs": [],
            "untap_source": false
        });
        assert!(parse_activation_exert_cost_spec(5, &exert_raw).is_err());
        let exert = parse_activation_exert_cost_spec(6, &exert_raw).expect("valid exert spec");
        assert_eq!(exert.mana.generic, 2);
        assert_eq!(exert.mana.w, 1);
        let exert_rt: ActivationExertCostSpec =
            serde_json::from_value(serde_json::to_value(&exert).unwrap()).unwrap();
        assert_eq!(exert_rt, exert);

        let unknown_err: Result<ExileUntilNonlandThenCastSpec, _> = serde_json::from_value(json!({
            "op": "exile_until_nonland_then_cast",
            "player": "$controller",
            "schema_version": 1,
            "unexpected": true
        }));
        assert!(unknown_err.is_err());
    }
}
