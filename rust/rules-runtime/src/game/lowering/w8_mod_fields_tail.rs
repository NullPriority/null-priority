//! W8_HOOKLIST:
//! Additive Wave 8I zero-compile submodule for the trailing source-modifier fields,
//! `static_component` granted ability fragments, `state_predicate.modified`, and
//! `any_creature_died_this_turn` public-fact metric.
//!
//! Zero modifications to existing files. No cargo/build/test/check executed.
//! All entrypoints fail closed on `schema_version < 6`, non-exact keys, wrong versions,
//! invalid keyword/color enums, and unexpected operand combinations. Zero card-name dispatch.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_mod_fields_tail;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - Inside `lower_source_modifier_base` (around lines 3375-3490, before rejecting
//!      `"source modifier has unexpected field `{key}`"` at line 3486):
//!      Dispatch schema-v6+ `apply_source_characteristics_until_end_of_turn` maps to:
//!      `super::w8_mod_fields_tail::try_lower_source_modifier_tail(ctx.schema_version, map)`
//!      which returns `Ok(None)` when the map does not belong to these 4 tail families:
//!      * `remove_keywords` (14 cards, `schema_version: 11`, optional `set_creature_subtypes`)
//!      * `permission` (13 cards, `schema_version: 3 | 13`, `"ignore_defender"`)
//!      * `schema_version: 12` switch P/T (11 cards; coordinate with `w8_inst_stat_switch.rs`
//!        and `w8_inst_modify_multi.rs` so only one dispatcher owns v12 at wire-in)
//!      * `ability_fragments` (10 cards, 38 ops: 9 cards / 37 ops color protection v7,
//!        1 card / 1 op subtype-progression `granted_triggered` v1)
//!
//! 3. Hook site in `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!    - Inside `lower_granted_ability` / continuous granted ability fragment dispatcher
//!      (before returning `"unsupported continuous granted ability fragment kind \"static_component\""`):
//!      Dispatch `kind == "static_component"` fragments to:
//!      `super::w8_mod_fields_tail::lower_static_component_fragment(ctx.schema_version, value)`
//!      covering 11 cards:
//!      * `event == "characteristics.evaluate"`, `schema_version: 3`, `grant_timestamp: Option<u64>` (9 cards)
//!      * `event == "cast.cost.modify"`, `schema_version: 2`, no `grant_timestamp` (2 cards)
//!      Note: `w8_inst_tokens_ext.rs` handles Role-token `static_component` separately.
//!
//! 4. Hook site in `rust/rules-runtime/src/game/lowering/predicates.rs`:
//!    - Inside `state_predicate` lowering (around lines 485-496, before rejecting
//!      `"unsupported state_predicate field `{key}`"`):
//!      Allow `modified` and delegate extraction/validation to:
//!      `super::w8_mod_fields_tail::lower_state_predicate_modified(ctx.schema_version, state, resolved_zones)`
//!      covering 12 cards (CR 700.9 modified creature filter, battlefield-scoped).
//!
//! 5. Hook site in `rust/rules-runtime/src/game/lowering/quantities.rs` / `w8_pub_conditions.rs`:
//!    - Inside `public_fact_at_least` condition lowering (before rejecting
//!      `"unrepresented turn-history metric `any_creature_died_this_turn`"`):
//!      Delegate to:
//!      `super::w8_mod_fields_tail::lower_any_creature_died_this_turn_fact(ctx.schema_version, value)`
//!      covering 10 cards (`schema_version: 4`, `fact == "any_creature_died_this_turn"`, `amount >= 1`).
//!      Cross-reference: `w8_cast_perm_ext.rs:416` and `w8_trig_enter_cast.rs:885` already recognize
//!      the metric name in their respective narrow domains.
//!
//! Total mined coverage (Wave 7 final `results.jsonl` + `corpus_enriched_jsonl`):
//! - `remove_keywords`: 14 unique cards (14 cmd)
//! - `permission`: 13 unique cards (13 cmd)
//! - `schema_version` (v12 switch P/T): 11 unique cards (11 cmd)
//! - `ability_fragments`: 10 unique cards (10 cmd, 38 ops)
//! - `static_component`: 11 unique cards (11 cmd)
//! - `state_predicate.modified`: 12 unique cards (12 cmd)
//! - `any_creature_died_this_turn`: 10 unique cards (10 cmd)
//! Total: 81 unique cards (all 81 commander-legal).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, exact_u32, exact_u64, has_exact_keys, keyword_from_name,
    mana_color_from_symbol, require_version_one,
};
use crate::game::artifacts::{Keyword, ManaColor};
use crate::game::state::Zone;

pub const OP_APPLY_SOURCE_CHARS: &str = "apply_source_characteristics_until_end_of_turn";
pub const SOURCE_ZONE_OBJECT_REF: &str = "$source.zone_object";
pub const PERMISSION_IGNORE_DEFENDER: &str = "ignore_defender";
pub const FRAGMENT_KIND_PROTECTION: &str = "protection";
pub const FRAGMENT_KIND_GRANTED_TRIGGERED: &str = "granted_triggered";
pub const FRAGMENT_KIND_STATIC_COMPONENT: &str = "static_component";
pub const EVENT_CHARACTERISTICS_EVALUATE: &str = "characteristics.evaluate";
pub const EVENT_CAST_COST_MODIFY: &str = "cast.cost.modify";
pub const PUBLIC_CONDITION_FACT_AT_LEAST: &str = "public_fact_at_least";
pub const METRIC_ANY_CREATURE_DIED_THIS_TURN: &str = "any_creature_died_this_turn";

const REMOVE_KW_KEYS: &[&str] = &[
    "op",
    "card",
    "keywords",
    "power",
    "remove_keywords",
    "schema_version",
    "toughness",
];

const REMOVE_KW_SUBTYPE_KEYS: &[&str] = &[
    "op",
    "card",
    "keywords",
    "power",
    "remove_keywords",
    "schema_version",
    "set_creature_subtypes",
    "toughness",
];

const PERMISSION_KEYS: &[&str] = &[
    "op",
    "card",
    "keywords",
    "permission",
    "power",
    "schema_version",
    "toughness",
];

const SWITCH_PT_KEYS: &[&str] = &["op", "card", "schema_version"];

const PROTECTION_MOD_KEYS: &[&str] = &[
    "ability_fragments",
    "card",
    "exclude_source",
    "keywords",
    "op",
    "printed_only",
    "schema_version",
];

const PROGRESSION_GRANT_KEYS: &[&str] = &[
    "ability_fragments",
    "card",
    "op",
    "source_subtype_progression_version",
    "stage",
];

const FRAGMENT_WRAPPER_KEYS: &[&str] = &["kind", "value"];

const PROTECTION_VALUE_KEYS: &[&str] = &["quality", "quality_kind", "schema_version"];

const GRANTED_TRIGGERED_VALUE_KEYS: &[&str] = &[
    "ability_id",
    "event",
    "label",
    "schema_version",
    "semantic_key",
];

const STATIC_COMPONENT_EVAL_KEYS: &[&str] = &[
    "event",
    "grant_timestamp",
    "schema_version",
    "semantic_key",
];

const STATIC_COMPONENT_COST_KEYS: &[&str] = &["event", "schema_version", "semantic_key"];

const STATE_PREDICATE_MODIFIED_KEYS: &[&str] = &[
    "attacking",
    "blocking",
    "counter_name",
    "enchanted",
    "entered_this_turn",
    "equipped",
    "minimum_counter_count",
    "modified",
    "monstrous",
    "tapped",
];

const PUBLIC_FACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

#[inline]
fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema version 6+"
        )));
    }
    Ok(())
}

fn require_source_modifier_envelope(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let op = exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native(format!("{label} missing `op`")))?,
        &format!("{label}.op"),
    )?;
    if op != OP_APPLY_SOURCE_CHARS {
        return Err(LoweringError::native(format!(
            "{label} expected op `{OP_APPLY_SOURCE_CHARS}`, got `{op}`"
        )));
    }
    let card = exact_str(
        map.get("card")
            .ok_or_else(|| LoweringError::native(format!("{label} missing `card`")))?,
        &format!("{label}.card"),
    )?;
    if card != SOURCE_ZONE_OBJECT_REF {
        return Err(LoweringError::native(format!(
            "{label} expected card `{SOURCE_ZONE_OBJECT_REF}`, got `{card}`"
        )));
    }
    Ok(())
}

fn parse_keyword_list(value: &Value, label: &str) -> LoweringResult<Vec<Keyword>> {
    let names = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(names.len());
    for (idx, name) in names.iter().enumerate() {
        let kw = keyword_from_name(name).ok_or_else(|| {
            LoweringError::native(format!("{label}[{idx}] unknown keyword `{name}`"))
        })?;
        out.push(kw);
    }
    Ok(out)
}

fn parse_exact_map<'a>(
    map: &'a Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    if map.len() != expected.len() {
        return Err(LoweringError::native(format!(
            "{label} expected {} exact keys ({expected:?}), got {}",
            expected.len(),
            map.len()
        )));
    }
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} has unexpected field `{key}`"
            )));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "{label} missing required field `{key}`"
            )));
        }
    }
    Ok(map)
}

// ---------------------------------------------------------------------------
// 1-4. Source modifier tail variants
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceModifierPermission {
    IgnoreDefender,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceRemoveKeywordsSpec {
    pub power: i32,
    pub toughness: i32,
    pub grant_keywords: Vec<Keyword>,
    pub remove_keywords: Vec<Keyword>,
    pub set_creature_subtypes: Option<Vec<String>>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourcePermissionSpec {
    pub inner_schema_version: u64,
    pub power: i32,
    pub toughness: i32,
    pub grant_keywords: Vec<Keyword>,
    pub permission: SourceModifierPermission,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceSwitchPowerToughnessSpec {
    pub inner_schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceProtectionGrantSpec {
    pub grant_keywords: Vec<Keyword>,
    pub protection_colors: Vec<ManaColor>,
    pub exclude_source: bool,
    pub printed_only: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantedTriggeredFragmentSpec {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub semantic_key: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceProgressionGrantSpec {
    pub progression_version: u64,
    pub stage: String,
    pub granted_triggered: Vec<GrantedTriggeredFragmentSpec>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case", deny_unknown_fields)]
pub enum SourceModifierTailSpec {
    RemoveKeywords(SourceRemoveKeywordsSpec),
    Permission(SourcePermissionSpec),
    SwitchPowerToughness(SourceSwitchPowerToughnessSpec),
    ProtectionGrant(SourceProtectionGrantSpec),
    ProgressionGrant(SourceProgressionGrantSpec),
}

/// Strictly parse any of the 4 Wave 8I source-modifier tail families.
/// Returns `Ok(None)` when `map` does not carry one of these 4 tail signatures.
pub fn try_lower_source_modifier_tail(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<Option<SourceModifierTailSpec>> {
    if map.contains_key("remove_keywords") {
        require_v6(schema_version, "source modifier remove_keywords")?;
        return lower_remove_keywords(map).map(|s| Some(SourceModifierTailSpec::RemoveKeywords(s)));
    }
    if map.contains_key("permission") {
        require_v6(schema_version, "source modifier permission")?;
        return lower_permission(map).map(|s| Some(SourceModifierTailSpec::Permission(s)));
    }
    if map.contains_key("ability_fragments") {
        require_v6(schema_version, "source modifier ability_fragments")?;
        if map.contains_key("source_subtype_progression_version") {
            return lower_progression_grant(map)
                .map(|s| Some(SourceModifierTailSpec::ProgressionGrant(s)));
        }
        return lower_protection_grant(map)
            .map(|s| Some(SourceModifierTailSpec::ProtectionGrant(s)));
    }
    if map.len() == SWITCH_PT_KEYS.len()
        && map.contains_key("schema_version")
        && map.contains_key("op")
        && map.contains_key("card")
    {
        require_v6(schema_version, "source modifier switch P/T (v12)")?;
        return lower_switch_pt(map)
            .map(|s| Some(SourceModifierTailSpec::SwitchPowerToughness(s)));
    }
    Ok(None)
}

fn lower_remove_keywords(map: &Map<String, Value>) -> LoweringResult<SourceRemoveKeywordsSpec> {
    let label = "source_modifier.remove_keywords";
    let expected = if map.contains_key("set_creature_subtypes") {
        REMOVE_KW_SUBTYPE_KEYS
    } else {
        REMOVE_KW_KEYS
    };
    parse_exact_map(map, expected, label)?;
    require_source_modifier_envelope(map, label)?;

    let inner_ver = exact_u64(&map["schema_version"], &format!("{label}.schema_version"))?;
    if inner_ver != 11 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 11, got {inner_ver}"
        )));
    }
    let power = exact_i32(&map["power"], &format!("{label}.power"))?;
    let toughness = exact_i32(&map["toughness"], &format!("{label}.toughness"))?;
    let grant_keywords = parse_keyword_list(&map["keywords"], &format!("{label}.keywords"))?;
    let remove_keywords =
        parse_keyword_list(&map["remove_keywords"], &format!("{label}.remove_keywords"))?;
    if remove_keywords.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.remove_keywords must be non-empty"
        )));
    }
    let set_creature_subtypes = if let Some(raw) = map.get("set_creature_subtypes") {
        let items = exact_str_list(raw, &format!("{label}.set_creature_subtypes"))?;
        if items.is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.set_creature_subtypes must be non-empty when present"
            )));
        }
        let mut subtypes = Vec::with_capacity(items.len());
        for (idx, st) in items.iter().enumerate() {
            if st.trim().is_empty() {
                return Err(LoweringError::native(format!(
                    "{label}.set_creature_subtypes[{idx}] must be non-empty"
                )));
            }
            subtypes.push((*st).to_string());
        }
        Some(subtypes)
    } else {
        None
    };

    Ok(SourceRemoveKeywordsSpec {
        power,
        toughness,
        grant_keywords,
        remove_keywords,
        set_creature_subtypes,
    })
}

fn lower_permission(map: &Map<String, Value>) -> LoweringResult<SourcePermissionSpec> {
    let label = "source_modifier.permission";
    parse_exact_map(map, PERMISSION_KEYS, label)?;
    require_source_modifier_envelope(map, label)?;

    let inner_schema_version =
        exact_u64(&map["schema_version"], &format!("{label}.schema_version"))?;
    if !matches!(inner_schema_version, 3 | 13) {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 3 or 13, got {inner_schema_version}"
        )));
    }
    let perm_str = exact_str(&map["permission"], &format!("{label}.permission"))?;
    let permission = match perm_str {
        PERMISSION_IGNORE_DEFENDER => SourceModifierPermission::IgnoreDefender,
        other => {
            return Err(LoweringError::native(format!(
                "{label}.permission unsupported value `{other}`"
            )));
        }
    };
    let power = exact_i32(&map["power"], &format!("{label}.power"))?;
    let toughness = exact_i32(&map["toughness"], &format!("{label}.toughness"))?;
    let grant_keywords = parse_keyword_list(&map["keywords"], &format!("{label}.keywords"))?;

    Ok(SourcePermissionSpec {
        inner_schema_version,
        power,
        toughness,
        grant_keywords,
        permission,
    })
}

fn lower_switch_pt(map: &Map<String, Value>) -> LoweringResult<SourceSwitchPowerToughnessSpec> {
    let label = "source_modifier.switch_power_toughness";
    parse_exact_map(map, SWITCH_PT_KEYS, label)?;
    require_source_modifier_envelope(map, label)?;

    let inner_schema_version =
        exact_u64(&map["schema_version"], &format!("{label}.schema_version"))?;
    if inner_schema_version != 12 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 12, got {inner_schema_version}"
        )));
    }
    Ok(SourceSwitchPowerToughnessSpec {
        inner_schema_version,
    })
}

fn lower_protection_grant(map: &Map<String, Value>) -> LoweringResult<SourceProtectionGrantSpec> {
    let label = "source_modifier.ability_fragments.protection";
    parse_exact_map(map, PROTECTION_MOD_KEYS, label)?;
    require_source_modifier_envelope(map, label)?;

    let inner_ver = exact_u64(&map["schema_version"], &format!("{label}.schema_version"))?;
    if inner_ver != 7 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 7, got {inner_ver}"
        )));
    }
    let exclude_source = exact_bool(&map["exclude_source"], &format!("{label}.exclude_source"))?;
    let printed_only = exact_bool(&map["printed_only"], &format!("{label}.printed_only"))?;
    if exclude_source || printed_only {
        return Err(LoweringError::native(format!(
            "{label} requires exclude_source=false and printed_only=false"
        )));
    }
    let grant_keywords = parse_keyword_list(&map["keywords"], &format!("{label}.keywords"))?;
    let frags = map["ability_fragments"]
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label}.ability_fragments must be an array")))?;
    if frags.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.ability_fragments must be non-empty"
        )));
    }

    let mut protection_colors = Vec::with_capacity(frags.len());
    for (idx, frag) in frags.iter().enumerate() {
        let flabel = format!("{label}.ability_fragments[{idx}]");
        let fobj = has_exact_keys(frag, FRAGMENT_WRAPPER_KEYS, &flabel)?;
        let kind = exact_str(&fobj["kind"], &format!("{flabel}.kind"))?;
        if kind != FRAGMENT_KIND_PROTECTION {
            return Err(LoweringError::native(format!(
                "{flabel}.kind expected `{FRAGMENT_KIND_PROTECTION}`, got `{kind}`"
            )));
        }
        let vobj = has_exact_keys(&fobj["value"], PROTECTION_VALUE_KEYS, &format!("{flabel}.value"))?;
        require_version_one(&vobj["schema_version"], &format!("{flabel}.value.schema_version"))?;
        let quality_kind = exact_str(&vobj["quality_kind"], &format!("{flabel}.value.quality_kind"))?;
        if quality_kind != "color" {
            return Err(LoweringError::native(format!(
                "{flabel}.value.quality_kind expected `color`, got `{quality_kind}`"
            )));
        }
        let quality = exact_str(&vobj["quality"], &format!("{flabel}.value.quality"))?;
        let color = mana_color_from_symbol(quality)
            .filter(|c| !matches!(c, ManaColor::Colorless))
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "{flabel}.value.quality expected W/U/B/R/G color symbol, got `{quality}`"
                ))
            })?;
        protection_colors.push(color);
    }

    Ok(SourceProtectionGrantSpec {
        grant_keywords,
        protection_colors,
        exclude_source,
        printed_only,
    })
}

fn lower_progression_grant(map: &Map<String, Value>) -> LoweringResult<SourceProgressionGrantSpec> {
    let label = "source_modifier.ability_fragments.progression";
    parse_exact_map(map, PROGRESSION_GRANT_KEYS, label)?;
    require_source_modifier_envelope(map, label)?;

    let progression_version = exact_u64(
        &map["source_subtype_progression_version"],
        &format!("{label}.source_subtype_progression_version"),
    )?;
    if progression_version != 1 {
        return Err(LoweringError::native(format!(
            "{label}.source_subtype_progression_version must be 1, got {progression_version}"
        )));
    }
    let stage = exact_nonempty_str(&map["stage"], &format!("{label}.stage"))?.to_string();
    let frags = map["ability_fragments"]
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label}.ability_fragments must be an array")))?;
    if frags.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.ability_fragments must be non-empty"
        )));
    }

    let mut granted_triggered = Vec::with_capacity(frags.len());
    for (idx, frag) in frags.iter().enumerate() {
        let flabel = format!("{label}.ability_fragments[{idx}]");
        let fobj = has_exact_keys(frag, FRAGMENT_WRAPPER_KEYS, &flabel)?;
        let kind = exact_str(&fobj["kind"], &format!("{flabel}.kind"))?;
        if kind != FRAGMENT_KIND_GRANTED_TRIGGERED {
            return Err(LoweringError::native(format!(
                "{flabel}.kind expected `{FRAGMENT_KIND_GRANTED_TRIGGERED}`, got `{kind}`"
            )));
        }
        let vobj = has_exact_keys(
            &fobj["value"],
            GRANTED_TRIGGERED_VALUE_KEYS,
            &format!("{flabel}.value"),
        )?;
        require_version_one(&vobj["schema_version"], &format!("{flabel}.value.schema_version"))?;
        granted_triggered.push(GrantedTriggeredFragmentSpec {
            ability_id: exact_nonempty_str(&vobj["ability_id"], &format!("{flabel}.value.ability_id"))?
                .to_string(),
            event: exact_nonempty_str(&vobj["event"], &format!("{flabel}.value.event"))?.to_string(),
            label: exact_nonempty_str(&vobj["label"], &format!("{flabel}.value.label"))?.to_string(),
            semantic_key: exact_nonempty_str(
                &vobj["semantic_key"],
                &format!("{flabel}.value.semantic_key"),
            )?
            .to_string(),
        });
    }

    Ok(SourceProgressionGrantSpec {
        progression_version,
        stage,
        granted_triggered,
    })
}

// ---------------------------------------------------------------------------
// 5. Granted ability fragment `static_component`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticComponentFragmentSpec {
    pub event: String,
    pub inner_schema_version: u64,
    pub semantic_key: String,
    pub grant_timestamp: Option<u64>,
}

/// Strictly parse a continuous granted `static_component` ability fragment.
pub fn lower_static_component_fragment(
    schema_version: u16,
    fragment: &Value,
) -> LoweringResult<StaticComponentFragmentSpec> {
    require_v6(schema_version, "static_component granted ability fragment")?;
    let label = "static_component";
    let fobj = has_exact_keys(fragment, FRAGMENT_WRAPPER_KEYS, label)?;
    let kind = exact_str(&fobj["kind"], &format!("{label}.kind"))?;
    if kind != FRAGMENT_KIND_STATIC_COMPONENT {
        return Err(LoweringError::native(format!(
            "{label}.kind expected `{FRAGMENT_KIND_STATIC_COMPONENT}`, got `{kind}`"
        )));
    }
    let val_map = fobj["value"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label}.value must be a JSON object")))?;

    if val_map.contains_key("grant_timestamp") {
        parse_exact_map(val_map, STATIC_COMPONENT_EVAL_KEYS, &format!("{label}.value"))?;
        let event = exact_str(&val_map["event"], &format!("{label}.value.event"))?;
        if event != EVENT_CHARACTERISTICS_EVALUATE {
            return Err(LoweringError::native(format!(
                "{label}.value.event expected `{EVENT_CHARACTERISTICS_EVALUATE}`, got `{event}`"
            )));
        }
        let inner_schema_version = exact_u64(
            &val_map["schema_version"],
            &format!("{label}.value.schema_version"),
        )?;
        if inner_schema_version != 3 {
            return Err(LoweringError::native(format!(
                "{label}.value.schema_version must be 3 for `{EVENT_CHARACTERISTICS_EVALUATE}`, got {inner_schema_version}"
            )));
        }
        let grant_timestamp = match &val_map["grant_timestamp"] {
            Value::Null => None,
            other => Some(exact_u64(other, &format!("{label}.value.grant_timestamp"))?),
        };
        let semantic_key =
            exact_nonempty_str(&val_map["semantic_key"], &format!("{label}.value.semantic_key"))?
                .to_string();
        Ok(StaticComponentFragmentSpec {
            event: event.to_string(),
            inner_schema_version,
            semantic_key,
            grant_timestamp,
        })
    } else {
        parse_exact_map(val_map, STATIC_COMPONENT_COST_KEYS, &format!("{label}.value"))?;
        let event = exact_str(&val_map["event"], &format!("{label}.value.event"))?;
        if event != EVENT_CAST_COST_MODIFY {
            return Err(LoweringError::native(format!(
                "{label}.value.event expected `{EVENT_CAST_COST_MODIFY}`, got `{event}`"
            )));
        }
        let inner_schema_version = exact_u64(
            &val_map["schema_version"],
            &format!("{label}.value.schema_version"),
        )?;
        if inner_schema_version != 2 {
            return Err(LoweringError::native(format!(
                "{label}.value.schema_version must be 2 for `{EVENT_CAST_COST_MODIFY}`, got {inner_schema_version}"
            )));
        }
        let semantic_key =
            exact_nonempty_str(&val_map["semantic_key"], &format!("{label}.value.semantic_key"))?
                .to_string();
        Ok(StaticComponentFragmentSpec {
            event: event.to_string(),
            inner_schema_version,
            semantic_key,
            grant_timestamp: None,
        })
    }
}

// ---------------------------------------------------------------------------
// 6. `state_predicate.modified` (CR 700.9)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StatePredicateModifiedSpec {
    pub modified: bool,
    pub attacking: Option<bool>,
    pub blocking: Option<bool>,
    pub tapped: Option<bool>,
    pub enchanted: Option<bool>,
    pub equipped: Option<bool>,
    pub entered_this_turn: Option<bool>,
    pub monstrous: Option<bool>,
    pub counter_name: Option<String>,
    pub minimum_counter_count: Option<u32>,
}

/// Strictly validate a `state_predicate` containing `modified` (CR 700.9).
pub fn lower_state_predicate_modified(
    schema_version: u16,
    state: &Map<String, Value>,
    resolved_zones: &[Zone],
) -> LoweringResult<StatePredicateModifiedSpec> {
    require_v6(schema_version, "state_predicate.modified")?;
    let label = "state_predicate";
    parse_exact_map(state, STATE_PREDICATE_MODIFIED_KEYS, label)?;

    if resolved_zones != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "state_predicate.modified requires an exact battlefield zone scope",
        ));
    }

    let parse_opt_bool = |key: &str| -> LoweringResult<Option<bool>> {
        match &state[key] {
            Value::Null => Ok(None),
            other => Ok(Some(exact_bool(other, &format!("{label}.{key}"))?)),
        }
    };

    let modified = exact_bool(&state["modified"], &format!("{label}.modified"))?;
    let attacking = parse_opt_bool("attacking")?;
    let blocking = parse_opt_bool("blocking")?;
    let tapped = parse_opt_bool("tapped")?;
    let enchanted = parse_opt_bool("enchanted")?;
    let equipped = parse_opt_bool("equipped")?;
    let entered_this_turn = match &state["entered_this_turn"] {
        Value::Null => None,
        other => {
            if exact_bool(other, &format!("{label}.entered_this_turn"))? {
                Some(true)
            } else {
                None
            }
        }
    };
    let monstrous = parse_opt_bool("monstrous")?;
    let counter_name = match &state["counter_name"] {
        Value::Null => None,
        other => Some(exact_nonempty_str(other, &format!("{label}.counter_name"))?.to_string()),
    };
    let minimum_counter_count = match &state["minimum_counter_count"] {
        Value::Null => None,
        other => Some(exact_u32(other, &format!("{label}.minimum_counter_count"))?),
    };

    Ok(StatePredicateModifiedSpec {
        modified,
        attacking,
        blocking,
        tapped,
        enchanted,
        equipped,
        entered_this_turn,
        monstrous,
        counter_name,
        minimum_counter_count,
    })
}

// ---------------------------------------------------------------------------
// 7. Public turn-history fact `any_creature_died_this_turn`
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnyCreatureDiedThisTurnSpec {
    pub inner_schema_version: u64,
    pub minimum_count: u32,
}

/// Strictly parse `public_fact_at_least` with `fact == "any_creature_died_this_turn"`.
pub fn lower_any_creature_died_this_turn_fact(
    schema_version: u16,
    condition: &Value,
) -> LoweringResult<AnyCreatureDiedThisTurnSpec> {
    require_v6(schema_version, "public_fact_at_least.any_creature_died_this_turn")?;
    let label = "public_fact_at_least";
    let obj = has_exact_keys(condition, PUBLIC_FACT_KEYS, label)?;

    let inner_schema_version =
        exact_u64(&obj["schema_version"], &format!("{label}.schema_version"))?;
    if inner_schema_version != 4 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 4, got {inner_schema_version}"
        )));
    }
    let kind = exact_str(&obj["kind"], &format!("{label}.kind"))?;
    if kind != PUBLIC_CONDITION_FACT_AT_LEAST {
        return Err(LoweringError::native(format!(
            "{label}.kind expected `{PUBLIC_CONDITION_FACT_AT_LEAST}`, got `{kind}`"
        )));
    }
    let fact = exact_str(&obj["fact"], &format!("{label}.fact"))?;
    if fact != METRIC_ANY_CREATURE_DIED_THIS_TURN {
        return Err(LoweringError::native(format!(
            "{label}.fact expected `{METRIC_ANY_CREATURE_DIED_THIS_TURN}`, got `{fact}`"
        )));
    }
    for null_key in ["counter_name", "fact_parameter", "predicate", "quantity"] {
        if !obj[null_key].is_null() {
            return Err(LoweringError::native(format!(
                "{label}.{null_key} must be null for `{METRIC_ANY_CREATURE_DIED_THIS_TURN}`"
            )));
        }
    }
    let minimum_count = exact_u32(&obj["amount"], &format!("{label}.amount"))?;
    if minimum_count == 0 {
        return Err(LoweringError::native(format!(
            "{label}.amount must be >= 1"
        )));
    }

    Ok(AnyCreatureDiedThisTurnSpec {
        inner_schema_version,
        minimum_count,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn remove_keywords_and_permission_modifiers_validate_strictly() {
        let rk = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "keywords": [],
            "power": 0,
            "toughness": 0,
            "remove_keywords": ["Defender"],
            "set_creature_subtypes": ["human"],
            "schema_version": 11
        });
        assert!(try_lower_source_modifier_tail(5, rk.as_object().unwrap()).is_err());
        let parsed = try_lower_source_modifier_tail(6, rk.as_object().unwrap())
            .unwrap()
            .unwrap();
        assert_eq!(
            parsed,
            SourceModifierTailSpec::RemoveKeywords(SourceRemoveKeywordsSpec {
                power: 0,
                toughness: 0,
                grant_keywords: vec![],
                remove_keywords: vec![Keyword::Defender],
                set_creature_subtypes: Some(vec!["human".to_string()]),
            })
        );

        let perm = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "keywords": ["Trample"],
            "permission": "ignore_defender",
            "power": 2,
            "toughness": 0,
            "schema_version": 13
        });
        let parsed_perm = try_lower_source_modifier_tail(6, perm.as_object().unwrap())
            .unwrap()
            .unwrap();
        assert_eq!(
            parsed_perm,
            SourceModifierTailSpec::Permission(SourcePermissionSpec {
                inner_schema_version: 13,
                power: 2,
                toughness: 0,
                grant_keywords: vec![Keyword::Trample],
                permission: SourceModifierPermission::IgnoreDefender,
            })
        );

        let bad_perm = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "keywords": [],
            "permission": "ignore_flying",
            "power": 0,
            "toughness": 0,
            "schema_version": 3
        });
        assert!(try_lower_source_modifier_tail(6, bad_perm.as_object().unwrap()).is_err());
    }

    #[test]
    fn switch_pt_v12_validates_exact_keys_and_version() {
        let valid = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 12
        });
        assert!(try_lower_source_modifier_tail(5, valid.as_object().unwrap()).is_err());
        assert_eq!(
            try_lower_source_modifier_tail(6, valid.as_object().unwrap())
                .unwrap()
                .unwrap(),
            SourceModifierTailSpec::SwitchPowerToughness(SourceSwitchPowerToughnessSpec {
                inner_schema_version: 12,
            })
        );

        let wrong_ver = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 11
        });
        assert!(try_lower_source_modifier_tail(6, wrong_ver.as_object().unwrap()).is_err());
    }

    #[test]
    fn ability_fragments_cover_protection_and_progression_grants() {
        let prot = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "exclude_source": false,
            "printed_only": false,
            "keywords": ["Flying"],
            "schema_version": 7,
            "ability_fragments": [
                {"kind": "protection", "value": {"quality": "G", "quality_kind": "color", "schema_version": 1}},
                {"kind": "protection", "value": {"quality": "W", "quality_kind": "color", "schema_version": 1}}
            ]
        });
        assert_eq!(
            try_lower_source_modifier_tail(6, prot.as_object().unwrap())
                .unwrap()
                .unwrap(),
            SourceModifierTailSpec::ProtectionGrant(SourceProtectionGrantSpec {
                grant_keywords: vec![Keyword::Flying],
                protection_colors: vec![ManaColor::Green, ManaColor::White],
                exclude_source: false,
                printed_only: false,
            })
        );

        let prog = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "source_subtype_progression_version": 1,
            "stage": "rogue",
            "ability_fragments": [{
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n2:granted",
                    "event": "damage.dealt.self",
                    "label": "Whenever this creature deals combat damage to a player...",
                    "schema_version": 1,
                    "semantic_key": "8be62f5c-0ab2-4869-97a2-d8a69a3fde95:trigger:front:n2:granted"
                }
            }]
        });
        let parsed = try_lower_source_modifier_tail(6, prog.as_object().unwrap())
            .unwrap()
            .unwrap();
        assert!(matches!(parsed, SourceModifierTailSpec::ProgressionGrant(_)));

        let bad_color = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "exclude_source": false,
            "printed_only": false,
            "keywords": [],
            "schema_version": 7,
            "ability_fragments": [
                {"kind": "protection", "value": {"quality": "C", "quality_kind": "color", "schema_version": 1}}
            ]
        });
        assert!(try_lower_source_modifier_tail(6, bad_color.as_object().unwrap()).is_err());
    }

    #[test]
    fn static_component_fragments_validate_both_events() {
        let eval_frag = json!({
            "kind": "static_component",
            "value": {
                "event": "characteristics.evaluate",
                "grant_timestamp": null,
                "schema_version": 3,
                "semantic_key": "016a6ec3-f4f6-4b47-9931-e0b14a25bd5e:static:granted:front:n2"
            }
        });
        assert!(lower_static_component_fragment(5, &eval_frag).is_err());
        let parsed_eval = lower_static_component_fragment(6, &eval_frag).unwrap();
        assert_eq!(parsed_eval.event, EVENT_CHARACTERISTICS_EVALUATE);
        assert_eq!(parsed_eval.inner_schema_version, 3);
        assert_eq!(parsed_eval.grant_timestamp, None);

        let cost_frag = json!({
            "kind": "static_component",
            "value": {
                "event": "cast.cost.modify",
                "schema_version": 2,
                "semantic_key": "aab55af7-8084-47b6-910f-75a75a6313a4:static:granted:front:n2"
            }
        });
        let parsed_cost = lower_static_component_fragment(6, &cost_frag).unwrap();
        assert_eq!(parsed_cost.event, EVENT_CAST_COST_MODIFY);
        assert_eq!(parsed_cost.inner_schema_version, 2);

        let wrong_ver = json!({
            "kind": "static_component",
            "value": {
                "event": "cast.cost.modify",
                "schema_version": 3,
                "semantic_key": "bad"
            }
        });
        assert!(lower_static_component_fragment(6, &wrong_ver).is_err());
    }

    #[test]
    fn state_predicate_modified_and_any_creature_died_fact_validate_strictly() {
        let pred = json!({
            "attacking": true,
            "blocking": null,
            "counter_name": null,
            "enchanted": null,
            "entered_this_turn": false,
            "equipped": null,
            "minimum_counter_count": null,
            "modified": true,
            "monstrous": null,
            "tapped": null
        });
        assert!(
            lower_state_predicate_modified(5, pred.as_object().unwrap(), &[Zone::Battlefield])
                .is_err()
        );
        assert!(
            lower_state_predicate_modified(6, pred.as_object().unwrap(), &[Zone::Graveyard])
                .is_err()
        );
        let parsed_pred =
            lower_state_predicate_modified(6, pred.as_object().unwrap(), &[Zone::Battlefield])
                .unwrap();
        assert!(parsed_pred.modified);
        assert_eq!(parsed_pred.attacking, Some(true));
        assert_eq!(parsed_pred.entered_this_turn, None);

        let fact = json!({
            "amount": 1,
            "counter_name": null,
            "fact": "any_creature_died_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_any_creature_died_this_turn_fact(5, &fact).is_err());
        assert_eq!(
            lower_any_creature_died_this_turn_fact(6, &fact).unwrap(),
            AnyCreatureDiedThisTurnSpec {
                inner_schema_version: 4,
                minimum_count: 1,
            }
        );

        let bad_fact = json!({
            "amount": 0,
            "counter_name": null,
            "fact": "any_creature_died_this_turn",
            "fact_parameter": null,
            "kind": "public_fact_at_least",
            "predicate": null,
            "quantity": null,
            "schema_version": 4
        });
        assert!(lower_any_creature_died_this_turn_fact(6, &bad_fact).is_err());
    }
}
