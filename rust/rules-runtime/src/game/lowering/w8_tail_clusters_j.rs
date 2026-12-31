//! W8_HOOKLIST:
//! Additive Wave 8O submodule for the top 8 uncovered native error clusters in
//! `np_project_v6_wave7_final/results.jsonl` ranks #781..#840 (excluding
//! `lowered`/`blocked_upstream`), joined with `corpus_enriched_jsonl` (24/24 unique
//! `blocked_native` cards joined across 8 uncovered clusters).
//!
//! Covered clusters (ranks #781..#840, zero prior `w8_*.rs` coverage):
//!   1. Rank #814 (`island_toughness_return_version`) — 2 cards
//!      - Op: `"move_public_zone_set"`
//!      - Exact keys: `["island_toughness_return_version", "op", "set", "source"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   2. Rank #816 (`resolution_target_color`) — 2 cards (8 nodes)
//!      - Ops: `"counter_stack_target"` (`["op", "resolution_target_color", "stack"]`),
//!             `"destroy"` (`["card", "op", "resolution_target_color"]`)
//!      - Inner keys: `["color", "schema_version"]`, `color in {"R", "U"}`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   3. Rank #817 (`stack_spell_exile`) — 3 cards
//!      - Op: `"exile"`
//!      - Exact keys: `["op", "stack_spell_exile", "stacks"]` (targeted) or
//!                    `["op", "stack_spell_exile"]` (global other_spells_then_all_abilities)
//!      - Inner keys: `["schema_version", "scope"]`
//!      - Scopes: `"selected_spells"`, `"target_spell_then_plot"`, `"other_spells_then_all_abilities"`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   4. Rank #808 (`return_draw_if_controlled_version`) — 2 cards
//!      - Op: `"bounce"`
//!      - Exact keys: `["card", "op", "return_draw_if_controlled_version"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   5. Rank #809 (`cast_spell_suspend_version`) — 8 cards (6 structural variants)
//!      - Op: `"exile"`
//!      - Variants v1..v6:
//!        - v1: `["cast_spell_suspend_version", "copy_source", "op", "stack"]`
//!        - v2: `["card", "cast_spell_suspend_version", "op"]`
//!        - v3: `["card", "cast_spell_suspend_version", "op", "with_time_counters"]`
//!        - v4/v5: `["cast_spell_suspend_version", "op", "then_time_counters", "until"]`
//!        - v6: `["cast_spell_suspend_version", "grant_suspend", "minimum_mana_value", "op", "remainder", "reveal_until", "with_time_counters"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   6. Rank #810 (`combat_keyword_share_version`) — 3 cards
//!      - v1/v2: op `"modify_all_matching_permanents_until_end_of_turn"`,
//!               exact keys `["combat_keyword_share_version", "op", "predicate"]`
//!      - v3: op `"choose_option"`,
//!            exact keys `["combat_keyword_share_version", "op", "options", "player", "prompt", "then_by_choice"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   7. Rank #812 (`end_step_source_owner_shuffle`) — 2 cards
//!      - Op: `"shuffle_into_library"`
//!      - Exact keys: `["end_step_source_owner_shuffle", "op"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!   8. Rank #807 (`linked_self_activation_binding`) — 2 cards
//!      - Ops: `"exile_public_graveyard_card"`, `"exile_permanent"`
//!      - Exact keys: `["card", "linked_self_activation_binding", "op"]`
//!      - Hook: `rust/rules-runtime/src/game/lowering/instructions.rs`
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_tail_clusters_j;
//!    ```
//!
//! 2. Zero card-name dispatch, zero silent fallbacks, zero `todo!`/`unimplemented!`, zero existing file edits.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

pub const MIN_SUPPORTED_SCHEMA_VERSION: u32 = 6;

const ISLAND_TOUGHNESS_RETURN_KEYS: &[&str] =
    &["island_toughness_return_version", "op", "set", "source"];
const RESOLUTION_TARGET_COLOR_STACK_KEYS: &[&str] =
    &["op", "resolution_target_color", "stack"];
const RESOLUTION_TARGET_COLOR_CARD_KEYS: &[&str] =
    &["card", "op", "resolution_target_color"];
const RESOLUTION_TARGET_COLOR_INNER_KEYS: &[&str] = &["color", "schema_version"];
const STACK_SPELL_EXILE_TARGETED_KEYS: &[&str] = &["op", "stack_spell_exile", "stacks"];
const STACK_SPELL_EXILE_GLOBAL_KEYS: &[&str] = &["op", "stack_spell_exile"];
const STACK_SPELL_EXILE_INNER_KEYS: &[&str] = &["schema_version", "scope"];
const RETURN_DRAW_IF_CONTROLLED_KEYS: &[&str] =
    &["card", "op", "return_draw_if_controlled_version"];
const SUSPEND_V1_COPY_KEYS: &[&str] =
    &["cast_spell_suspend_version", "copy_source", "op", "stack"];
const SUSPEND_V2_SELF_KEYS: &[&str] = &["card", "cast_spell_suspend_version", "op"];
const SUSPEND_V3_TARGET_KEYS: &[&str] =
    &["card", "cast_spell_suspend_version", "op", "with_time_counters"];
const SUSPEND_V4_V5_UNTIL_KEYS: &[&str] =
    &["cast_spell_suspend_version", "op", "then_time_counters", "until"];
const SUSPEND_V6_DISCOVER_KEYS: &[&str] = &[
    "cast_spell_suspend_version",
    "grant_suspend",
    "minimum_mana_value",
    "op",
    "remainder",
    "reveal_until",
    "with_time_counters",
];
const COMBAT_KEYWORD_SHARE_PREDICATE_KEYS: &[&str] =
    &["combat_keyword_share_version", "op", "predicate"];
const COMBAT_KEYWORD_SHARE_CHOICE_KEYS: &[&str] = &[
    "combat_keyword_share_version",
    "op",
    "options",
    "player",
    "prompt",
    "then_by_choice",
];
const END_STEP_SOURCE_OWNER_SHUFFLE_KEYS: &[&str] =
    &["end_step_source_owner_shuffle", "op"];
const LINKED_SELF_ACTIVATION_BINDING_KEYS: &[&str] =
    &["card", "linked_self_activation_binding", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut actual: Vec<&str> = map.keys().map(String::as_str).collect();
        actual.sort_unstable();
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} exact key mismatch: got {actual:?}, expected {want:?}"
        )));
    }
    Ok(())
}

fn validate_schema_version(schema_version: u32, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_SUPPORTED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_SUPPORTED_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

// ---------------------------------------------------------------------------
// 1. Rank #814: island_toughness_return_version
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneSetQuerySpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<String>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneSetSpec {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: PublicZoneSetQuerySpec,
    pub relation_axis: String,
    pub schema_version: u32,
    pub seat_relation: String,
    pub target_seat: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IslandToughnessReturnSpec {
    pub island_toughness_return_version: u32,
    pub op: String,
    pub set: PublicZoneSetSpec,
    pub source: String,
}

pub fn parse_island_toughness_return_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<IslandToughnessReturnSpec> {
    validate_schema_version(envelope_schema_version, "island_toughness_return")?;
    let map = expect_object(value, "island_toughness_return")?;
    require_exact_keys(map, ISLAND_TOUGHNESS_RETURN_KEYS, "island_toughness_return")?;
    let spec: IslandToughnessReturnSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("island_toughness_return decode: {err}")))?;
    if spec.op != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "island_toughness_return expects op=\"move_public_zone_set\", got {:?}",
            spec.op
        )));
    }
    if spec.island_toughness_return_version != 1 {
        return Err(LoweringError::native(format!(
            "island_toughness_return supports version 1, got {}",
            spec.island_toughness_return_version
        )));
    }
    if spec.set.origin != "battlefield" || spec.set.destination != "hand" {
        return Err(LoweringError::native(format!(
            "island_toughness_return requires battlefield->hand move, got {}->{}",
            spec.set.origin, spec.set.destination
        )));
    }
    if spec.set.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "island_toughness_return set.schema_version must be 1, got {}",
            spec.set.schema_version
        )));
    }
    if spec.source.is_empty() {
        return Err(LoweringError::native(
            "island_toughness_return source ref must be non-empty",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. Rank #816: resolution_target_color
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionTargetColorFilterSpec {
    pub color: String,
    pub schema_version: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionTargetColorStackSpec {
    pub op: String,
    pub resolution_target_color: ResolutionTargetColorFilterSpec,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolutionTargetColorCardSpec {
    pub card: String,
    pub op: String,
    pub resolution_target_color: ResolutionTargetColorFilterSpec,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum ResolutionTargetColorSpec {
    CounterStack(ResolutionTargetColorStackSpec),
    DestroyPermanent(ResolutionTargetColorCardSpec),
}

fn validate_color_filter(filter: &ResolutionTargetColorFilterSpec) -> LoweringResult<()> {
    if filter.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "resolution_target_color inner schema_version must be 1, got {}",
            filter.schema_version
        )));
    }
    match filter.color.as_str() {
        "W" | "U" | "B" | "R" | "G" => Ok(()),
        other => Err(LoweringError::native(format!(
            "resolution_target_color invalid color symbol {other:?}"
        ))),
    }
}

pub fn parse_resolution_target_color_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<ResolutionTargetColorSpec> {
    validate_schema_version(envelope_schema_version, "resolution_target_color")?;
    let map = expect_object(value, "resolution_target_color")?;
    let filter_obj = map
        .get("resolution_target_color")
        .ok_or_else(|| LoweringError::native("resolution_target_color missing inner object"))?;
    let filter_map = expect_object(filter_obj, "resolution_target_color.inner")?;
    require_exact_keys(
        filter_map,
        RESOLUTION_TARGET_COLOR_INNER_KEYS,
        "resolution_target_color.inner",
    )?;
    if has_exact_keys(map, RESOLUTION_TARGET_COLOR_STACK_KEYS) {
        let spec: ResolutionTargetColorStackSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("resolution_target_color stack: {err}")))?;
        if spec.op != "counter_stack_target" {
            return Err(LoweringError::native(format!(
                "resolution_target_color stack op must be \"counter_stack_target\", got {:?}",
                spec.op
            )));
        }
        validate_color_filter(&spec.resolution_target_color)?;
        if spec.stack.is_empty() {
            return Err(LoweringError::native(
                "resolution_target_color stack ref must be non-empty",
            ));
        }
        Ok(ResolutionTargetColorSpec::CounterStack(spec))
    } else if has_exact_keys(map, RESOLUTION_TARGET_COLOR_CARD_KEYS) {
        let spec: ResolutionTargetColorCardSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("resolution_target_color card: {err}")))?;
        if spec.op != "destroy" {
            return Err(LoweringError::native(format!(
                "resolution_target_color card op must be \"destroy\", got {:?}",
                spec.op
            )));
        }
        validate_color_filter(&spec.resolution_target_color)?;
        if spec.card.is_empty() {
            return Err(LoweringError::native(
                "resolution_target_color card ref must be non-empty",
            ));
        }
        Ok(ResolutionTargetColorSpec::DestroyPermanent(spec))
    } else {
        Err(LoweringError::native(
            "resolution_target_color does not match stack or card exact-key shape",
        ))
    }
}

// ---------------------------------------------------------------------------
// 3. Rank #817: stack_spell_exile
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StackSpellExileInnerSpec {
    pub schema_version: u32,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StackSpellExileTargetedSpec {
    pub op: String,
    pub stack_spell_exile: StackSpellExileInnerSpec,
    pub stacks: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StackSpellExileGlobalSpec {
    pub op: String,
    pub stack_spell_exile: StackSpellExileInnerSpec,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum StackSpellExileSpec {
    Targeted(StackSpellExileTargetedSpec),
    Global(StackSpellExileGlobalSpec),
}

pub fn parse_stack_spell_exile_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<StackSpellExileSpec> {
    validate_schema_version(envelope_schema_version, "stack_spell_exile")?;
    let map = expect_object(value, "stack_spell_exile")?;
    let inner_obj = map
        .get("stack_spell_exile")
        .ok_or_else(|| LoweringError::native("stack_spell_exile missing inner object"))?;
    let inner_map = expect_object(inner_obj, "stack_spell_exile.inner")?;
    require_exact_keys(
        inner_map,
        STACK_SPELL_EXILE_INNER_KEYS,
        "stack_spell_exile.inner",
    )?;
    if has_exact_keys(map, STACK_SPELL_EXILE_TARGETED_KEYS) {
        let spec: StackSpellExileTargetedSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("stack_spell_exile targeted: {err}")))?;
        if spec.op != "exile" {
            return Err(LoweringError::native(format!(
                "stack_spell_exile op must be \"exile\", got {:?}",
                spec.op
            )));
        }
        match (
            spec.stack_spell_exile.schema_version,
            spec.stack_spell_exile.scope.as_str(),
        ) {
            (1, "selected_spells") | (2, "target_spell_then_plot") => {}
            (ver, scope) => {
                return Err(LoweringError::native(format!(
                    "stack_spell_exile unsupported targeted (schema_version={ver}, scope={scope:?})"
                )));
            }
        }
        if spec.stacks.is_empty() {
            return Err(LoweringError::native(
                "stack_spell_exile stacks ref must be non-empty",
            ));
        }
        Ok(StackSpellExileSpec::Targeted(spec))
    } else if has_exact_keys(map, STACK_SPELL_EXILE_GLOBAL_KEYS) {
        let spec: StackSpellExileGlobalSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("stack_spell_exile global: {err}")))?;
        if spec.op != "exile" {
            return Err(LoweringError::native(format!(
                "stack_spell_exile op must be \"exile\", got {:?}",
                spec.op
            )));
        }
        if spec.stack_spell_exile.schema_version != 1
            || spec.stack_spell_exile.scope != "other_spells_then_all_abilities"
        {
            return Err(LoweringError::native(format!(
                "stack_spell_exile unsupported global (schema_version={}, scope={:?})",
                spec.stack_spell_exile.schema_version, spec.stack_spell_exile.scope
            )));
        }
        Ok(StackSpellExileSpec::Global(spec))
    } else {
        Err(LoweringError::native(
            "stack_spell_exile does not match targeted or global exact-key shape",
        ))
    }
}

// ---------------------------------------------------------------------------
// 4. Rank #808: return_draw_if_controlled_version
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnDrawIfControlledSpec {
    pub card: String,
    pub op: String,
    pub return_draw_if_controlled_version: u32,
}

pub fn parse_return_draw_if_controlled_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<ReturnDrawIfControlledSpec> {
    validate_schema_version(envelope_schema_version, "return_draw_if_controlled")?;
    let map = expect_object(value, "return_draw_if_controlled")?;
    require_exact_keys(
        map,
        RETURN_DRAW_IF_CONTROLLED_KEYS,
        "return_draw_if_controlled",
    )?;
    let spec: ReturnDrawIfControlledSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("return_draw_if_controlled decode: {err}")))?;
    if spec.op != "bounce" {
        return Err(LoweringError::native(format!(
            "return_draw_if_controlled expects op=\"bounce\", got {:?}",
            spec.op
        )));
    }
    if spec.return_draw_if_controlled_version != 1 {
        return Err(LoweringError::native(format!(
            "return_draw_if_controlled supports version 1, got {}",
            spec.return_draw_if_controlled_version
        )));
    }
    if spec.card.is_empty() {
        return Err(LoweringError::native(
            "return_draw_if_controlled card ref must be non-empty",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. Rank #809: cast_spell_suspend_version
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastSpellSuspendCopySpec {
    pub cast_spell_suspend_version: u32,
    pub copy_source: String,
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastSpellSuspendSelfSpec {
    pub card: String,
    pub cast_spell_suspend_version: u32,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastSpellSuspendTargetSpec {
    pub card: String,
    pub cast_spell_suspend_version: u32,
    pub op: String,
    pub with_time_counters: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastSpellSuspendUntilSpec {
    pub cast_spell_suspend_version: u32,
    pub op: String,
    pub then_time_counters: u32,
    pub until: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastSpellSuspendDiscoverSpec {
    pub cast_spell_suspend_version: u32,
    pub grant_suspend: String,
    pub minimum_mana_value: u32,
    pub op: String,
    pub remainder: String,
    pub reveal_until: String,
    pub with_time_counters: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum CastSpellSuspendSpec {
    CopyV1(CastSpellSuspendCopySpec),
    SelfV2(CastSpellSuspendSelfSpec),
    TargetV3(CastSpellSuspendTargetSpec),
    UntilV4OrV5(CastSpellSuspendUntilSpec),
    DiscoverV6(CastSpellSuspendDiscoverSpec),
}

pub fn parse_cast_spell_suspend_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<CastSpellSuspendSpec> {
    validate_schema_version(envelope_schema_version, "cast_spell_suspend")?;
    let map = expect_object(value, "cast_spell_suspend")?;
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("cast_spell_suspend missing string op"))?;
    if op != "exile" {
        return Err(LoweringError::native(format!(
            "cast_spell_suspend expects op=\"exile\", got {op:?}"
        )));
    }
    if has_exact_keys(map, SUSPEND_V1_COPY_KEYS) {
        let spec: CastSpellSuspendCopySpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("cast_spell_suspend v1: {err}")))?;
        if spec.cast_spell_suspend_version != 1 {
            return Err(LoweringError::native(format!(
                "cast_spell_suspend copy shape expects version 1, got {}",
                spec.cast_spell_suspend_version
            )));
        }
        Ok(CastSpellSuspendSpec::CopyV1(spec))
    } else if has_exact_keys(map, SUSPEND_V2_SELF_KEYS) {
        let spec: CastSpellSuspendSelfSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("cast_spell_suspend v2: {err}")))?;
        if spec.cast_spell_suspend_version != 2 {
            return Err(LoweringError::native(format!(
                "cast_spell_suspend self shape expects version 2, got {}",
                spec.cast_spell_suspend_version
            )));
        }
        Ok(CastSpellSuspendSpec::SelfV2(spec))
    } else if has_exact_keys(map, SUSPEND_V3_TARGET_KEYS) {
        let spec: CastSpellSuspendTargetSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("cast_spell_suspend v3: {err}")))?;
        if spec.cast_spell_suspend_version != 3 || spec.with_time_counters == 0 {
            return Err(LoweringError::native(format!(
                "cast_spell_suspend target shape invalid (version={}, with_time_counters={})",
                spec.cast_spell_suspend_version, spec.with_time_counters
            )));
        }
        Ok(CastSpellSuspendSpec::TargetV3(spec))
    } else if has_exact_keys(map, SUSPEND_V4_V5_UNTIL_KEYS) {
        let spec: CastSpellSuspendUntilSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("cast_spell_suspend v4/v5: {err}")))?;
        if !matches!(spec.cast_spell_suspend_version, 4 | 5)
            || spec.then_time_counters == 0
            || spec.until != "nonland"
        {
            return Err(LoweringError::native(format!(
                "cast_spell_suspend until shape invalid (version={}, then_time_counters={}, until={:?})",
                spec.cast_spell_suspend_version, spec.then_time_counters, spec.until
            )));
        }
        Ok(CastSpellSuspendSpec::UntilV4OrV5(spec))
    } else if has_exact_keys(map, SUSPEND_V6_DISCOVER_KEYS) {
        let spec: CastSpellSuspendDiscoverSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("cast_spell_suspend v6: {err}")))?;
        if spec.cast_spell_suspend_version != 6
            || spec.grant_suspend != "if_absent"
            || spec.with_time_counters == 0
            || spec.reveal_until != "nonland"
        {
            return Err(LoweringError::native(format!(
                "cast_spell_suspend discover shape invalid (version={}, grant_suspend={:?}, reveal_until={:?}, with_time_counters={})",
                spec.cast_spell_suspend_version,
                spec.grant_suspend,
                spec.reveal_until,
                spec.with_time_counters
            )));
        }
        Ok(CastSpellSuspendSpec::DiscoverV6(spec))
    } else {
        Err(LoweringError::native(
            "cast_spell_suspend does not match any admitted exact-key shape (v1..v6)",
        ))
    }
}

// ---------------------------------------------------------------------------
// 6. Rank #810: combat_keyword_share_version
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatKeywordChoiceOptionSpec {
    pub id: String,
    pub label: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatKeywordSharePredicateSpec {
    pub combat_keyword_share_version: u32,
    pub op: String,
    pub predicate: PublicZoneSetQuerySpec,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatKeywordShareChoiceSpec {
    pub combat_keyword_share_version: u32,
    pub op: String,
    pub options: Vec<CombatKeywordChoiceOptionSpec>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: BTreeMap<String, Vec<Value>>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum CombatKeywordShareSpec {
    ShareFromBoard(CombatKeywordSharePredicateSpec),
    ChooseKeyword(CombatKeywordShareChoiceSpec),
}

pub fn parse_combat_keyword_share_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<CombatKeywordShareSpec> {
    validate_schema_version(envelope_schema_version, "combat_keyword_share")?;
    let map = expect_object(value, "combat_keyword_share")?;
    if has_exact_keys(map, COMBAT_KEYWORD_SHARE_PREDICATE_KEYS) {
        let spec: CombatKeywordSharePredicateSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("combat_keyword_share predicate: {err}")))?;
        if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
            return Err(LoweringError::native(format!(
                "combat_keyword_share predicate op invalid: {:?}",
                spec.op
            )));
        }
        if !matches!(spec.combat_keyword_share_version, 1 | 2) {
            return Err(LoweringError::native(format!(
                "combat_keyword_share predicate version must be 1 or 2, got {}",
                spec.combat_keyword_share_version
            )));
        }
        Ok(CombatKeywordShareSpec::ShareFromBoard(spec))
    } else if has_exact_keys(map, COMBAT_KEYWORD_SHARE_CHOICE_KEYS) {
        let spec: CombatKeywordShareChoiceSpec = serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("combat_keyword_share choice: {err}")))?;
        if spec.op != "choose_option" || spec.combat_keyword_share_version != 3 {
            return Err(LoweringError::native(format!(
                "combat_keyword_share choice invalid (op={:?}, version={})",
                spec.op, spec.combat_keyword_share_version
            )));
        }
        if spec.options.is_empty() {
            return Err(LoweringError::native(
                "combat_keyword_share choice options must be non-empty",
            ));
        }
        for option in &spec.options {
            if !spec.then_by_choice.contains_key(&option.id) {
                return Err(LoweringError::native(format!(
                    "combat_keyword_share missing then_by_choice branch for option {:?}",
                    option.id
                )));
            }
        }
        Ok(CombatKeywordShareSpec::ChooseKeyword(spec))
    } else {
        Err(LoweringError::native(
            "combat_keyword_share does not match predicate (v1/v2) or choice (v3) exact-key shape",
        ))
    }
}

// ---------------------------------------------------------------------------
// 7. Rank #812: end_step_source_owner_shuffle
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EndStepSourceOwnerShuffleSpec {
    pub end_step_source_owner_shuffle: String,
    pub op: String,
}

pub fn parse_end_step_source_owner_shuffle_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<EndStepSourceOwnerShuffleSpec> {
    validate_schema_version(envelope_schema_version, "end_step_source_owner_shuffle")?;
    let map = expect_object(value, "end_step_source_owner_shuffle")?;
    require_exact_keys(
        map,
        END_STEP_SOURCE_OWNER_SHUFFLE_KEYS,
        "end_step_source_owner_shuffle",
    )?;
    let spec: EndStepSourceOwnerShuffleSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("end_step_source_owner_shuffle decode: {err}")))?;
    if spec.op != "shuffle_into_library" {
        return Err(LoweringError::native(format!(
            "end_step_source_owner_shuffle expects op=\"shuffle_into_library\", got {:?}",
            spec.op
        )));
    }
    if spec.end_step_source_owner_shuffle != "$context.end_step_source_owner_shuffle" {
        return Err(LoweringError::native(format!(
            "end_step_source_owner_shuffle unexpected context binding {:?}",
            spec.end_step_source_owner_shuffle
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. Rank #807: linked_self_activation_binding
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedSelfActivationBindingSpec {
    pub card: String,
    pub linked_self_activation_binding: String,
    pub op: String,
}

pub fn parse_linked_self_activation_binding_spec(
    value: &Value,
    envelope_schema_version: u32,
) -> LoweringResult<LinkedSelfActivationBindingSpec> {
    validate_schema_version(envelope_schema_version, "linked_self_activation_binding")?;
    let map = expect_object(value, "linked_self_activation_binding")?;
    require_exact_keys(
        map,
        LINKED_SELF_ACTIVATION_BINDING_KEYS,
        "linked_self_activation_binding",
    )?;
    let spec: LinkedSelfActivationBindingSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("linked_self_activation_binding decode: {err}")))?;
    if !matches!(
        spec.op.as_str(),
        "exile_public_graveyard_card" | "exile_permanent"
    ) {
        return Err(LoweringError::native(format!(
            "linked_self_activation_binding unsupported op {:?}",
            spec.op
        )));
    }
    if !spec.linked_self_activation_binding.starts_with("ability-exile:") {
        return Err(LoweringError::native(format!(
            "linked_self_activation_binding must start with \"ability-exile:\", got {:?}",
            spec.linked_self_activation_binding
        )));
    }
    if spec.card.is_empty() {
        return Err(LoweringError::native(
            "linked_self_activation_binding card ref must be non-empty",
        ));
    }
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_island_toughness_return_and_rejects_old_schema() {
        let payload = json!({
            "island_toughness_return_version": 1,
            "op": "move_public_zone_set",
            "set": {
                "destination": "hand",
                "exclude_source": false,
                "origin": "battlefield",
                "query": {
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
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "relation_axis": "controller",
                "schema_version": 1,
                "seat_relation": "opponents",
                "target_seat": null
            },
            "source": "$source"
        });
        let spec = parse_island_toughness_return_spec(&payload, 6).expect("valid v6 payload");
        assert_eq!(spec.op, "move_public_zone_set");
        assert_eq!(spec.set.seat_relation, "opponents");
        assert!(parse_island_toughness_return_spec(&payload, 5).is_err());
    }

    #[test]
    fn parses_resolution_target_color_stack_and_card_variants() {
        let stack_payload = json!({
            "op": "counter_stack_target",
            "resolution_target_color": { "color": "R", "schema_version": 1 },
            "stack": "$target.0"
        });
        let card_payload = json!({
            "card": "$target.0",
            "op": "destroy",
            "resolution_target_color": { "color": "U", "schema_version": 1 }
        });
        assert!(matches!(
            parse_resolution_target_color_spec(&stack_payload, 6).expect("stack variant"),
            ResolutionTargetColorSpec::CounterStack(_)
        ));
        assert!(matches!(
            parse_resolution_target_color_spec(&card_payload, 6).expect("card variant"),
            ResolutionTargetColorSpec::DestroyPermanent(_)
        ));
        let bad_color = json!({
            "op": "counter_stack_target",
            "resolution_target_color": { "color": "X", "schema_version": 1 },
            "stack": "$target.0"
        });
        assert!(parse_resolution_target_color_spec(&bad_color, 6).is_err());
    }

    #[test]
    fn parses_stack_spell_exile_and_return_draw_if_controlled() {
        let targeted = json!({
            "op": "exile",
            "stack_spell_exile": { "schema_version": 2, "scope": "target_spell_then_plot" },
            "stacks": "$targets"
        });
        let global = json!({
            "op": "exile",
            "stack_spell_exile": { "schema_version": 1, "scope": "other_spells_then_all_abilities" }
        });
        let bounce = json!({
            "card": "$target.0",
            "op": "bounce",
            "return_draw_if_controlled_version": 1
        });
        assert!(matches!(
            parse_stack_spell_exile_spec(&targeted, 6).expect("targeted exile"),
            StackSpellExileSpec::Targeted(_)
        ));
        assert!(matches!(
            parse_stack_spell_exile_spec(&global, 6).expect("global exile"),
            StackSpellExileSpec::Global(_)
        ));
        assert_eq!(
            parse_return_draw_if_controlled_spec(&bounce, 6)
                .expect("bounce draw")
                .return_draw_if_controlled_version,
            1
        );
        let extra_key = json!({
            "card": "$target.0",
            "op": "bounce",
            "return_draw_if_controlled_version": 1,
            "extra": true
        });
        assert!(parse_return_draw_if_controlled_spec(&extra_key, 6).is_err());
    }

    #[test]
    fn parses_cast_spell_suspend_variants_v1_through_v6() {
        let v1 = json!({
            "cast_spell_suspend_version": 1,
            "copy_source": "$context.event_spell_copy_source",
            "op": "exile",
            "stack": "$context.stack"
        });
        let v2 = json!({
            "card": "$card",
            "cast_spell_suspend_version": 2,
            "op": "exile"
        });
        let v3 = json!({
            "card": "$target.0",
            "cast_spell_suspend_version": 3,
            "op": "exile",
            "with_time_counters": 2
        });
        let v5 = json!({
            "cast_spell_suspend_version": 5,
            "op": "exile",
            "then_time_counters": 3,
            "until": "nonland"
        });
        let v6 = json!({
            "cast_spell_suspend_version": 6,
            "grant_suspend": "if_absent",
            "minimum_mana_value": 3,
            "op": "exile",
            "remainder": "library_bottom_random",
            "reveal_until": "nonland",
            "with_time_counters": 3
        });
        assert!(matches!(
            parse_cast_spell_suspend_spec(&v1, 6).expect("v1"),
            CastSpellSuspendSpec::CopyV1(_)
        ));
        assert!(matches!(
            parse_cast_spell_suspend_spec(&v2, 6).expect("v2"),
            CastSpellSuspendSpec::SelfV2(_)
        ));
        assert!(matches!(
            parse_cast_spell_suspend_spec(&v3, 6).expect("v3"),
            CastSpellSuspendSpec::TargetV3(_)
        ));
        assert!(matches!(
            parse_cast_spell_suspend_spec(&v5, 6).expect("v5"),
            CastSpellSuspendSpec::UntilV4OrV5(_)
        ));
        assert!(matches!(
            parse_cast_spell_suspend_spec(&v6, 6).expect("v6"),
            CastSpellSuspendSpec::DiscoverV6(_)
        ));
    }

    #[test]
    fn parses_keyword_share_end_step_shuffle_and_linked_binding() {
        let share = json!({
            "combat_keyword_share_version": 1,
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$controller",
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
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            }
        });
        let shuffle = json!({
            "end_step_source_owner_shuffle": "$context.end_step_source_owner_shuffle",
            "op": "shuffle_into_library"
        });
        let linked = json!({
            "card": "$target.0",
            "linked_self_activation_binding": "ability-exile:501af5d3f4e4cfaa42227bc9",
            "op": "exile_public_graveyard_card"
        });
        assert!(matches!(
            parse_combat_keyword_share_spec(&share, 6).expect("share"),
            CombatKeywordShareSpec::ShareFromBoard(_)
        ));
        assert_eq!(
            parse_end_step_source_owner_shuffle_spec(&shuffle, 6)
                .expect("shuffle")
                .op,
            "shuffle_into_library"
        );
        assert_eq!(
            parse_linked_self_activation_binding_spec(&linked, 6)
                .expect("linked")
                .op,
            "exile_public_graveyard_card"
        );
        let bad_linked = json!({
            "card": "$target.0",
            "linked_self_activation_binding": "invalid-prefix:1234",
            "op": "exile_permanent"
        });
        assert!(parse_linked_self_activation_binding_spec(&bad_linked, 6).is_err());
    }
}
