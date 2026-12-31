//! W8_HOOKLIST:
//! Additive Wave 8O zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #601..#660 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (23/23 unique cards matched, 24 total findings; see
//! `w8_reports/w8o_10_tail_g.json`).
//!
//! Covered clusters (24 total blocked_native findings across 23 unique cards):
//! 1. Rank #601 (3 cards): trigger event `mill.committed_public_nonland`
//!    (`CommittedPublicNonlandMillConditionSpec`).
//! 2. Rank #603 (3 cards): static handler `restriction.draw.maximum-per-turn.v1`
//!    on event `draw.permission` (`DrawMaximumPerTurnHandlerSpec`).
//! 3. Rank #611 (3 cards): trigger event `permanent.connives`
//!    (`PermanentConnivesConditionSpec`).
//! 4. Rank #612 (3 cards): trigger event `counter.committed_transition.v1`
//!    (`CounterCommittedTransitionConditionSpec`).
//! 5. Rank #615 (3 cards): static handler `ability.static.flagbearer-target-requirement.v1`
//!    on event `target.announcement.requirement` (`FlagbearerTargetRequirementHandlerSpec`).
//! 6. Rank #616 (3 cards): continuous handler
//!    `continuous.characteristics.cross-zone-type-addition.v1` on event
//!    `characteristics.evaluate` (`CrossZoneTypeAdditionHandlerSpec`, covering
//!    both `added_type` v1 and `subtypes: "all_creature_types"` v2 variants).
//! 7. Rank #635 (3 cards): `modify_all_matching_permanents_until_end_of_turn`
//!    with `counter_snapshot_prevention_version` (`CounterSnapshotPreventionModifySpec`).
//! 8. Rank #638 (3 cards): static handler `ability.static.crew-and-saddle-power-bonus.v1`
//!    on event `characteristics.evaluate` (`CrewAndSaddlePowerBonusHandlerSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_g;` alongside sibling `w8_*` modules.
//! 2. Rank #601 (`mill.committed_public_nonland`): in trigger event lowering
//!    when `ctx.schema_version >= 6` and event == `"mill.committed_public_nonland"`,
//!    validate `runtime.event_condition` via
//!    `super::w8_tail_clusters_g::parse_committed_public_nonland_mill_condition(ctx.schema_version, node)`.
//! 3. Rank #603 (`draw.permission`): in static handler dispatch when
//!    `ctx.schema_version >= 6` and `handler_id == "restriction.draw.maximum-per-turn.v1"`,
//!    validate via `super::w8_tail_clusters_g::parse_draw_maximum_per_turn_handler(ctx.schema_version, node)`.
//! 4. Rank #611 (`permanent.connives`): in trigger event lowering when
//!    `ctx.schema_version >= 6` and event == `"permanent.connives"`, validate
//!    `runtime.event_condition` via
//!    `super::w8_tail_clusters_g::parse_permanent_connives_condition(ctx.schema_version, node)`.
//! 5. Rank #612 (`counter.committed_transition.v1`): in trigger event lowering
//!    when `ctx.schema_version >= 6` and event == `"counter.committed_transition.v1"`,
//!    validate `runtime.event_condition` via
//!    `super::w8_tail_clusters_g::parse_counter_committed_transition_condition(ctx.schema_version, node)`.
//! 6. Rank #615 (`target.announcement.requirement`): in static handler dispatch
//!    when `ctx.schema_version >= 6` and
//!    `handler_id == "ability.static.flagbearer-target-requirement.v1"`, validate via
//!    `super::w8_tail_clusters_g::parse_flagbearer_target_requirement_handler(ctx.schema_version, node)`.
//! 7. Rank #616 (`continuous.characteristics.cross-zone-type-addition.v1`): in
//!    continuous handler dispatch when `ctx.schema_version >= 6` and
//!    `handler_id == "continuous.characteristics.cross-zone-type-addition.v1"`,
//!    validate via `super::w8_tail_clusters_g::parse_cross_zone_type_addition_handler(ctx.schema_version, node)`.
//! 8. Rank #635 (`counter_snapshot_prevention_version`): in `instructions.rs`
//!    for `op == "modify_all_matching_permanents_until_end_of_turn"` when
//!    `ctx.schema_version >= 6` and key `counter_snapshot_prevention_version` is
//!    present, validate via
//!    `super::w8_tail_clusters_g::parse_counter_snapshot_prevention_modify_spec(ctx.schema_version, node)`.
//! 9. Rank #638 (`ability.static.crew-and-saddle-power-bonus.v1`): in continuous
//!    handler dispatch when `ctx.schema_version >= 6` and
//!    `handler_id == "ability.static.crew-and-saddle-power-bonus.v1"`, validate via
//!    `super::w8_tail_clusters_g::parse_crew_and_saddle_power_bonus_handler(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_G_SCHEMA_VERSION: u16 = 6;

const MILL_NONLAND_COND_EXACT_KEYS: &[&str] = &["field", "op", "value"];

const DRAW_PERM_HANDLER_EXACT_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "restriction",
    "schema_version",
];
const DRAW_PERM_CONDITION_EXACT_KEYS: &[&str] = &["affected_player_relation"];
const DRAW_PERM_RESTRICTION_EXACT_KEYS: &[&str] = &["maximum_per_turn"];

const ALL_CLAUSE_EXACT_KEYS: &[&str] = &["all"];
const FIELD_OP_VALUE_EXACT_KEYS: &[&str] = &["field", "op", "value"];

const FLAGBEARER_HANDLER_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version"];

const CROSS_ZONE_HANDLER_EXACT_KEYS: &[&str] = &[
    "addition",
    "event",
    "handler_id",
    "requires_complete_card_program",
    "schema_version",
];
const CROSS_ZONE_ADDED_TYPE_KEYS: &[&str] = &["added_type", "includes_owned_cards", "receiver"];
const CROSS_ZONE_ALL_SUBTYPES_KEYS: &[&str] = &[
    "includes_owned_cards",
    "receiver",
    "schema_version",
    "subtypes",
];

const COUNTER_SNAPSHOT_PREV_EXACT_KEYS: &[&str] = &[
    "counter_snapshot_prevention_version",
    "keywords",
    "op",
    "power",
    "predicate",
    "toughness",
];

const CREW_SADDLE_HANDLER_EXACT_KEYS: &[&str] =
    &["event", "fragment", "handler_id", "schema_version"];
const CREW_SADDLE_FRAGMENT_EXACT_KEYS: &[&str] = &["kind", "value"];
const CREW_SADDLE_VALUE_EXACT_KEYS: &[&str] = &["amount", "saddle_mounts", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, context: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_G_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{context} requires schema_version >= {MIN_W8_TAIL_G_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_object<'a>(value: &'a Value, context: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{context} must be a JSON object")))
}

fn check_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    context: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{context} keys mismatch: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn deserialize_strict<T>(value: &Value, context: &str) -> LoweringResult<T>
where
    T: for<'de> Deserialize<'de>,
{
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("invalid {context}: {err}")))
}

// ---------------------------------------------------------------------------
// Rank #601: `mill.committed_public_nonland`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedPublicNonlandMillConditionSpec {
    pub field: String,
    pub op: String,
    pub value: bool,
}

pub fn parse_committed_public_nonland_mill_condition(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CommittedPublicNonlandMillConditionSpec> {
    require_schema_v6(schema_version, "mill.committed_public_nonland")?;
    let map = require_object(value, "mill.committed_public_nonland condition")?;
    check_exact_keys(
        map,
        MILL_NONLAND_COND_EXACT_KEYS,
        "mill.committed_public_nonland condition",
    )?;
    let spec: CommittedPublicNonlandMillConditionSpec =
        deserialize_strict(value, "mill.committed_public_nonland condition")?;
    if spec.field != "committed_nonland_mill_count" {
        return Err(LoweringError::native(format!(
            "mill.committed_public_nonland field must be \"committed_nonland_mill_count\", got {:?}",
            spec.field
        )));
    }
    if spec.op != "truthy" || !spec.value {
        return Err(LoweringError::native(format!(
            "mill.committed_public_nonland requires op=\"truthy\" and value=true, got op={:?} value={}",
            spec.op, spec.value
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #603: `draw.permission` / `restriction.draw.maximum-per-turn.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawPermissionConditionSpec {
    pub affected_player_relation: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawMaximumPerTurnRestrictionSpec {
    pub maximum_per_turn: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawMaximumPerTurnHandlerSpec {
    pub condition: DrawPermissionConditionSpec,
    pub event: String,
    pub handler_id: String,
    pub restriction: DrawMaximumPerTurnRestrictionSpec,
    pub schema_version: u32,
}

pub fn parse_draw_maximum_per_turn_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawMaximumPerTurnHandlerSpec> {
    require_schema_v6(schema_version, "restriction.draw.maximum-per-turn.v1")?;
    let map = require_object(value, "restriction.draw.maximum-per-turn.v1 handler")?;
    check_exact_keys(
        map,
        DRAW_PERM_HANDLER_EXACT_KEYS,
        "restriction.draw.maximum-per-turn.v1 handler",
    )?;
    let cond_map = require_object(
        map.get("condition")
            .ok_or_else(|| LoweringError::native("missing condition"))?,
        "restriction.draw.maximum-per-turn.v1 condition",
    )?;
    check_exact_keys(
        cond_map,
        DRAW_PERM_CONDITION_EXACT_KEYS,
        "restriction.draw.maximum-per-turn.v1 condition",
    )?;
    let rest_map = require_object(
        map.get("restriction")
            .ok_or_else(|| LoweringError::native("missing restriction"))?,
        "restriction.draw.maximum-per-turn.v1 restriction",
    )?;
    check_exact_keys(
        rest_map,
        DRAW_PERM_RESTRICTION_EXACT_KEYS,
        "restriction.draw.maximum-per-turn.v1 restriction",
    )?;

    let spec: DrawMaximumPerTurnHandlerSpec =
        deserialize_strict(value, "restriction.draw.maximum-per-turn.v1 handler")?;
    if spec.event != "draw.permission" {
        return Err(LoweringError::native(format!(
            "draw permission event must be \"draw.permission\", got {:?}",
            spec.event
        )));
    }
    if spec.handler_id != "restriction.draw.maximum-per-turn.v1" {
        return Err(LoweringError::native(format!(
            "draw permission handler_id mismatch: {:?}",
            spec.handler_id
        )));
    }
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "draw permission handler schema_version must be 1, got {}",
            spec.schema_version
        )));
    }
    if !matches!(
        spec.condition.affected_player_relation.as_str(),
        "any" | "opponent" | "controller"
    ) {
        return Err(LoweringError::native(format!(
            "unsupported affected_player_relation {:?}",
            spec.condition.affected_player_relation
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #611: `permanent.connives`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventConditionClauseSpec {
    pub field: String,
    pub op: String,
    pub value: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentConnivesConditionSpec {
    pub all: Vec<EventConditionClauseSpec>,
}

pub fn parse_permanent_connives_condition(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermanentConnivesConditionSpec> {
    require_schema_v6(schema_version, "permanent.connives")?;
    let map = require_object(value, "permanent.connives condition")?;
    check_exact_keys(map, ALL_CLAUSE_EXACT_KEYS, "permanent.connives condition")?;
    let clauses = map
        .get("all")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("permanent.connives `all` must be an array"))?;
    if clauses.len() != 2 {
        return Err(LoweringError::native(format!(
            "permanent.connives expects exactly 2 condition clauses, got {}",
            clauses.len()
        )));
    }
    for (idx, clause) in clauses.iter().enumerate() {
        let cmap = require_object(clause, &format!("permanent.connives clause[{idx}]"))?;
        check_exact_keys(
            cmap,
            FIELD_OP_VALUE_EXACT_KEYS,
            &format!("permanent.connives clause[{idx}]"),
        )?;
    }

    let spec: PermanentConnivesConditionSpec =
        deserialize_strict(value, "permanent.connives condition")?;
    let has_controller = spec.all.iter().any(|c| {
        c.field == "controller" && c.op == "eq" && c.value.as_str() == Some("$source.controller")
    });
    let has_is_creature = spec.all.iter().any(|c| {
        c.field == "conniver_is_creature" && c.op == "eq" && c.value.as_bool() == Some(true)
    });
    if !has_controller || !has_is_creature {
        return Err(LoweringError::native(
            "permanent.connives condition must constrain controller==$source.controller and conniver_is_creature==true",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #612: `counter.committed_transition.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterCommittedTransitionConditionSpec {
    pub all: Vec<EventConditionClauseSpec>,
}

pub fn parse_counter_committed_transition_condition(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterCommittedTransitionConditionSpec> {
    require_schema_v6(schema_version, "counter.committed_transition.v1")?;
    let map = require_object(value, "counter.committed_transition.v1 condition")?;
    check_exact_keys(
        map,
        ALL_CLAUSE_EXACT_KEYS,
        "counter.committed_transition.v1 condition",
    )?;
    let clauses = map
        .get("all")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("counter.committed_transition.v1 `all` must be an array")
        })?;
    if clauses.len() != 5 {
        return Err(LoweringError::native(format!(
            "counter.committed_transition.v1 expects exactly 5 condition clauses, got {}",
            clauses.len()
        )));
    }
    for (idx, clause) in clauses.iter().enumerate() {
        let cmap = require_object(
            clause,
            &format!("counter.committed_transition.v1 clause[{idx}]"),
        )?;
        check_exact_keys(
            cmap,
            FIELD_OP_VALUE_EXACT_KEYS,
            &format!("counter.committed_transition.v1 clause[{idx}]"),
        )?;
    }

    let spec: CounterCommittedTransitionConditionSpec =
        deserialize_strict(value, "counter.committed_transition.v1 condition")?;
    let has_card = spec
        .all
        .iter()
        .any(|c| c.field == "card" && c.op == "eq" && c.value.as_str() == Some("$source.ref"));
    let has_identity = spec.all.iter().any(|c| {
        c.field == "card_object_identity"
            && c.op == "eq"
            && c.value.as_str() == Some("$source.logical_object_id")
    });
    let counter_name = spec
        .all
        .iter()
        .find(|c| c.field == "counter" && c.op == "eq")
        .and_then(|c| c.value.as_str())
        .filter(|s| !s.is_empty());
    let before = spec
        .all
        .iter()
        .find(|c| c.field == "before" && c.op == "lt")
        .and_then(|c| c.value.as_u64());
    let after = spec
        .all
        .iter()
        .find(|c| c.field == "after" && c.op == "gte")
        .and_then(|c| c.value.as_u64());

    if !has_card || !has_identity || counter_name.is_none() || before.is_none() || after.is_none() {
        return Err(LoweringError::native(
            "counter.committed_transition.v1 must include card, card_object_identity, counter, before<N, and after>=N",
        ));
    }
    if before != after {
        return Err(LoweringError::native(format!(
            "counter.committed_transition.v1 threshold mismatch: before < {before:?}, after >= {after:?}"
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #615: `target.announcement.requirement` / Flagbearer
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FlagbearerTargetRequirementHandlerSpec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u32,
}

pub fn parse_flagbearer_target_requirement_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FlagbearerTargetRequirementHandlerSpec> {
    require_schema_v6(
        schema_version,
        "ability.static.flagbearer-target-requirement.v1",
    )?;
    let map = require_object(value, "flagbearer target requirement handler")?;
    check_exact_keys(
        map,
        FLAGBEARER_HANDLER_EXACT_KEYS,
        "flagbearer target requirement handler",
    )?;
    let spec: FlagbearerTargetRequirementHandlerSpec =
        deserialize_strict(value, "flagbearer target requirement handler")?;
    if spec.event != "target.announcement.requirement" {
        return Err(LoweringError::native(format!(
            "flagbearer event must be \"target.announcement.requirement\", got {:?}",
            spec.event
        )));
    }
    if spec.handler_id != "ability.static.flagbearer-target-requirement.v1" {
        return Err(LoweringError::native(format!(
            "flagbearer handler_id mismatch: {:?}",
            spec.handler_id
        )));
    }
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "flagbearer schema_version must be 1, got {}",
            spec.schema_version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #616: `continuous.characteristics.cross-zone-type-addition.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrossZoneAddedTypeSpec {
    pub added_type: String,
    pub includes_owned_cards: bool,
    pub receiver: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrossZoneAllSubtypesSpec {
    pub includes_owned_cards: bool,
    pub receiver: String,
    pub schema_version: u32,
    pub subtypes: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum CrossZoneAdditionPayload {
    AddedType(CrossZoneAddedTypeSpec),
    AllSubtypes(CrossZoneAllSubtypesSpec),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrossZoneTypeAdditionHandlerSpec {
    pub addition: CrossZoneAdditionPayload,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: u32,
}

pub fn parse_cross_zone_type_addition_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CrossZoneTypeAdditionHandlerSpec> {
    require_schema_v6(
        schema_version,
        "continuous.characteristics.cross-zone-type-addition.v1",
    )?;
    let map = require_object(value, "cross-zone-type-addition handler")?;
    check_exact_keys(
        map,
        CROSS_ZONE_HANDLER_EXACT_KEYS,
        "cross-zone-type-addition handler",
    )?;
    let addition_map = require_object(
        map.get("addition")
            .ok_or_else(|| LoweringError::native("missing addition"))?,
        "cross-zone-type-addition.addition",
    )?;
    let is_added_type = has_exact_keys(addition_map, CROSS_ZONE_ADDED_TYPE_KEYS);
    let is_all_subtypes = has_exact_keys(addition_map, CROSS_ZONE_ALL_SUBTYPES_KEYS);
    if !is_added_type && !is_all_subtypes {
        return Err(LoweringError::native(
            "cross-zone-type-addition.addition must match either added_type v1 or subtypes v2 key set",
        ));
    }

    let spec: CrossZoneTypeAdditionHandlerSpec =
        deserialize_strict(value, "cross-zone-type-addition handler")?;
    if spec.event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!(
            "cross-zone-type-addition event must be \"characteristics.evaluate\", got {:?}",
            spec.event
        )));
    }
    if spec.handler_id != "continuous.characteristics.cross-zone-type-addition.v1" {
        return Err(LoweringError::native(format!(
            "cross-zone-type-addition handler_id mismatch: {:?}",
            spec.handler_id
        )));
    }
    if !spec.requires_complete_card_program {
        return Err(LoweringError::native(
            "cross-zone-type-addition requires_complete_card_program must be true",
        ));
    }
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "cross-zone-type-addition schema_version must be 1, got {}",
            spec.schema_version
        )));
    }
    match &spec.addition {
        CrossZoneAdditionPayload::AddedType(inner) => {
            if inner.added_type.is_empty() || inner.receiver.is_empty() {
                return Err(LoweringError::native(
                    "cross-zone added_type and receiver must be non-empty",
                ));
            }
        }
        CrossZoneAdditionPayload::AllSubtypes(inner) => {
            if inner.schema_version != 2 || inner.subtypes != "all_creature_types" {
                return Err(LoweringError::native(format!(
                    "cross-zone all_subtypes requires schema_version=2 and subtypes=\"all_creature_types\", got v{} {:?}",
                    inner.schema_version, inner.subtypes
                )));
            }
            if inner.receiver.is_empty() {
                return Err(LoweringError::native(
                    "cross-zone all_subtypes receiver must be non-empty",
                ));
            }
        }
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #635: `counter_snapshot_prevention_version`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterSnapshotPreventionModifySpec {
    pub counter_snapshot_prevention_version: u32,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i32,
    pub predicate: Value,
    pub toughness: i32,
}

pub fn parse_counter_snapshot_prevention_modify_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterSnapshotPreventionModifySpec> {
    require_schema_v6(schema_version, "counter_snapshot_prevention_version")?;
    let map = require_object(value, "counter_snapshot_prevention_version instruction")?;
    check_exact_keys(
        map,
        COUNTER_SNAPSHOT_PREV_EXACT_KEYS,
        "counter_snapshot_prevention_version instruction",
    )?;
    let predicate = map
        .get("predicate")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("predicate must be a JSON object"))?;
    let min_total = predicate
        .get("state_predicate")
        .and_then(Value::as_object)
        .and_then(|sp| sp.get("minimum_total_counter_count"))
        .and_then(Value::as_u64);

    let spec: CounterSnapshotPreventionModifySpec =
        deserialize_strict(value, "counter_snapshot_prevention_version instruction")?;
    if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "unexpected op {:?} for counter_snapshot_prevention_version",
            spec.op
        )));
    }
    if !matches!(spec.counter_snapshot_prevention_version, 1 | 2) {
        return Err(LoweringError::native(format!(
            "unsupported counter_snapshot_prevention_version {}",
            spec.counter_snapshot_prevention_version
        )));
    }
    if min_total.unwrap_or(0) < 1 {
        return Err(LoweringError::native(
            "counter_snapshot_prevention_version requires state_predicate.minimum_total_counter_count >= 1",
        ));
    }
    if spec.keywords.is_empty() {
        return Err(LoweringError::native(
            "counter_snapshot_prevention_version requires non-empty keywords",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Rank #638: `ability.static.crew-and-saddle-power-bonus.v1`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrewAndSaddleBonusValueSpec {
    pub amount: i32,
    pub saddle_mounts: bool,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrewAndSaddleBonusFragmentSpec {
    pub kind: String,
    pub value: CrewAndSaddleBonusValueSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrewAndSaddlePowerBonusHandlerSpec {
    pub event: String,
    pub fragment: CrewAndSaddleBonusFragmentSpec,
    pub handler_id: String,
    pub schema_version: u32,
}

pub fn parse_crew_and_saddle_power_bonus_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CrewAndSaddlePowerBonusHandlerSpec> {
    require_schema_v6(
        schema_version,
        "ability.static.crew-and-saddle-power-bonus.v1",
    )?;
    let map = require_object(value, "crew-and-saddle-power-bonus handler")?;
    check_exact_keys(
        map,
        CREW_SADDLE_HANDLER_EXACT_KEYS,
        "crew-and-saddle-power-bonus handler",
    )?;
    let frag_map = require_object(
        map.get("fragment")
            .ok_or_else(|| LoweringError::native("missing fragment"))?,
        "crew-and-saddle-power-bonus fragment",
    )?;
    check_exact_keys(
        frag_map,
        CREW_SADDLE_FRAGMENT_EXACT_KEYS,
        "crew-and-saddle-power-bonus fragment",
    )?;
    let val_map = require_object(
        frag_map
            .get("value")
            .ok_or_else(|| LoweringError::native("missing fragment.value"))?,
        "crew-and-saddle-power-bonus fragment.value",
    )?;
    check_exact_keys(
        val_map,
        CREW_SADDLE_VALUE_EXACT_KEYS,
        "crew-and-saddle-power-bonus fragment.value",
    )?;

    let spec: CrewAndSaddlePowerBonusHandlerSpec =
        deserialize_strict(value, "crew-and-saddle-power-bonus handler")?;
    if spec.event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!(
            "crew-and-saddle-power-bonus event must be \"characteristics.evaluate\", got {:?}",
            spec.event
        )));
    }
    if spec.handler_id != "ability.static.crew-and-saddle-power-bonus.v1" {
        return Err(LoweringError::native(format!(
            "crew-and-saddle-power-bonus handler_id mismatch: {:?}",
            spec.handler_id
        )));
    }
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "crew-and-saddle-power-bonus schema_version must be 1, got {}",
            spec.schema_version
        )));
    }
    if spec.fragment.kind != "crew_power_bonus" {
        return Err(LoweringError::native(format!(
            "crew-and-saddle-power-bonus fragment.kind must be \"crew_power_bonus\", got {:?}",
            spec.fragment.kind
        )));
    }
    if spec.fragment.value.schema_version != 2 {
        return Err(LoweringError::native(format!(
            "crew-and-saddle-power-bonus fragment.value.schema_version must be 2, got {}",
            spec.fragment.value.schema_version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 clusters + negative paths)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_mill_nonland_and_draw_permission_and_gates_schema_v6() {
        let mill = json!({
            "field": "committed_nonland_mill_count",
            "op": "truthy",
            "value": true
        });
        assert!(parse_committed_public_nonland_mill_condition(5, &mill).is_err());
        let parsed_mill =
            parse_committed_public_nonland_mill_condition(6, &mill).expect("mill cond ok");
        assert_eq!(parsed_mill.field, "committed_nonland_mill_count");

        let draw = json!({
            "condition": { "affected_player_relation": "opponent" },
            "event": "draw.permission",
            "handler_id": "restriction.draw.maximum-per-turn.v1",
            "restriction": { "maximum_per_turn": 1 },
            "schema_version": 1
        });
        let parsed_draw = parse_draw_maximum_per_turn_handler(6, &draw).expect("draw perm ok");
        assert_eq!(parsed_draw.restriction.maximum_per_turn, 1);
        assert_eq!(parsed_draw.condition.affected_player_relation, "opponent");
    }

    #[test]
    fn parses_permanent_connives_and_counter_committed_transition() {
        let connive = json!({
            "all": [
                { "field": "controller", "op": "eq", "value": "$source.controller" },
                { "field": "conniver_is_creature", "op": "eq", "value": true }
            ]
        });
        let parsed_connive =
            parse_permanent_connives_condition(6, &connive).expect("connive cond ok");
        assert_eq!(parsed_connive.all.len(), 2);

        let transition = json!({
            "all": [
                { "field": "card", "op": "eq", "value": "$source.ref" },
                { "field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id" },
                { "field": "counter", "op": "eq", "value": "hour" },
                { "field": "before", "op": "lt", "value": 12 },
                { "field": "after", "op": "gte", "value": 12 }
            ]
        });
        let parsed_tr =
            parse_counter_committed_transition_condition(6, &transition).expect("transition ok");
        assert_eq!(parsed_tr.all.len(), 5);
    }

    #[test]
    fn parses_flagbearer_and_rejects_extra_keys() {
        let flag = json!({
            "event": "target.announcement.requirement",
            "handler_id": "ability.static.flagbearer-target-requirement.v1",
            "schema_version": 1
        });
        let parsed = parse_flagbearer_target_requirement_handler(6, &flag).expect("flagbearer ok");
        assert_eq!(
            parsed.handler_id,
            "ability.static.flagbearer-target-requirement.v1"
        );

        let bad = json!({
            "event": "target.announcement.requirement",
            "handler_id": "ability.static.flagbearer-target-requirement.v1",
            "schema_version": 1,
            "extra": true
        });
        assert!(parse_flagbearer_target_requirement_handler(6, &bad).is_err());
    }

    #[test]
    fn parses_cross_zone_type_addition_both_variants() {
        let added = json!({
            "addition": {
                "added_type": "artifact",
                "includes_owned_cards": true,
                "receiver": "nonland_permanents"
            },
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.cross-zone-type-addition.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let p1 = parse_cross_zone_type_addition_handler(6, &added).expect("added_type ok");
        assert!(matches!(p1.addition, CrossZoneAdditionPayload::AddedType(_)));

        let all_sub = json!({
            "addition": {
                "includes_owned_cards": true,
                "receiver": "creatures",
                "schema_version": 2,
                "subtypes": "all_creature_types"
            },
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.cross-zone-type-addition.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let p2 = parse_cross_zone_type_addition_handler(6, &all_sub).expect("all_subtypes ok");
        assert!(matches!(p2.addition, CrossZoneAdditionPayload::AllSubtypes(_)));
    }

    #[test]
    fn parses_counter_snapshot_prevention_and_crew_saddle_bonus() {
        let snap = json!({
            "counter_snapshot_prevention_version": 2,
            "keywords": ["Hexproof", "Indestructible"],
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": 0,
            "toughness": 0,
            "predicate": {
                "controller": "$controller",
                "state_predicate": { "minimum_total_counter_count": 1 },
                "types_all": ["creature"],
                "zones": ["battlefield"]
            }
        });
        let parsed_snap =
            parse_counter_snapshot_prevention_modify_spec(6, &snap).expect("snapshot ok");
        assert_eq!(parsed_snap.counter_snapshot_prevention_version, 2);

        let crew = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "crew_power_bonus",
                "value": { "amount": 2, "saddle_mounts": true, "schema_version": 2 }
            },
            "handler_id": "ability.static.crew-and-saddle-power-bonus.v1",
            "schema_version": 1
        });
        let parsed_crew = parse_crew_and_saddle_power_bonus_handler(6, &crew).expect("crew ok");
        assert_eq!(parsed_crew.fragment.value.amount, 2);
        assert!(parsed_crew.fragment.value.saddle_mounts);
    }
}
