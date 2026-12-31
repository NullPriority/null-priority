//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule covering 15 singleton (1-card)
//! `blocked_native` opcode families mined from `np_project_v6_wave7_final/results.jsonl`
//! with card names starting with `Q–T` (skipping anything already in `w8_*.rs`),
//! joined against `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8q_05_singletons_f.json`).
//!
//! Covered singleton opcode families (15 total blocked_native findings across 15 unique cards):
//! 1. `subtype_sacrifice_reflexive` (Ravenous Rotbelly) -> `SubtypeSacrificeReflexiveSpec`.
//! 2. `goad_target_draw_and_add_red` (Red Death, Shipwrecker) -> `GoadTargetDrawAndAddRedSpec`.
//! 3. `dies_create_token_with_upkeep_return_named` (Rekindling Phoenix) -> `DiesCreateTokenWithUpkeepReturnNamedSpec`.
//! 4. `choose_sacrifice_type_order` (Rite of Ruin) -> `ChooseSacrificeTypeOrderSpec`.
//! 5. `choose_linked_graveyard_exile` (S.S. Botany Bay) -> `ChooseLinkedGraveyardExileSpec`.
//! 6. `exile_private_linked_library_pair` (Scarlet Witch, Chaotic Avenger) -> `ExilePrivateLinkedLibraryPairSpec`.
//! 7. `choose_fame_or_fortune` (Seize the Spotlight) -> `ChooseFameOrFortuneSpec`.
//! 8. `choose_linked_nonland_imprint` (Semblance Anvil) -> `ChooseLinkedNonlandImprintSpec`.
//! 9. `discard_nonland_reflexive_counters` (Seven of Nine, Tertiary Adjunct) -> `DiscardNonlandReflexiveCountersSpec`.
//! 10. `upkeep_each_mill_exile_copy` (Shadow Kin) -> `UpkeepEachMillExileCopySpec`.
//! 11. `prohibit_library_search_until_end_of_turn` (Shadow of Doubt) -> `ProhibitLibrarySearchUntilEndOfTurnSpec`.
//! 12. `exchange_permanent_control` (Shifting Borders) -> `ExchangePermanentControlSpec`.
//! 13. `give_control_set` (Sky Swallower) -> `GiveControlSetSpec`.
//! 14. `target_creature_become_prepared` (Skycoach Waypoint) -> `TargetCreatureBecomePreparedSpec`.
//! 15. `choose_creature_imprint` (Soul Foundry) -> `ChooseCreatureImprintSpec`.
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_f;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`, route each
//!    matching `op` string to its corresponding `super::w8_singletons_f::parse_*_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_F_SCHEMA_VERSION: u16 = 6;

const SUBTYPE_SACRIFICE_REFLEXIVE_KEYS: &[&str] = &[
    "op",
    "subtype_sacrifice_reflexive",
    "subtype_sacrifice_reflexive_version",
];
const SUBTYPE_SACRIFICE_INNER_KEYS: &[&str] = &[
    "controller",
    "exclude_source",
    "max_count",
    "opponent_types",
    "subtype",
];

const GOAD_TARGET_DRAW_ADD_RED_KEYS: &[&str] = &["card", "op"];

const DIES_CREATE_TOKEN_KEYS: &[&str] = &[
    "controller",
    "dies_create_token_upkeep_return_named_v1",
    "op",
    "token",
];
const DIES_CREATE_TOKEN_CONFIG_KEYS: &[&str] = &[
    "grant_duration",
    "grant_keyword",
    "granted_condition",
    "granted_event",
    "sacrifice_token",
    "schema_version",
    "target_name_binding",
    "target_owner",
    "target_zone",
];
const DIES_CREATE_TOKEN_CONDITION_KEYS: &[&str] = &["active_player", "phase", "step"];
const DIES_CREATE_TOKEN_PAYLOAD_KEYS: &[&str] = &["characteristics", "name", "quantity"];
const DIES_CREATE_TOKEN_CHARS_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];

const CHOOSE_SACRIFICE_TYPE_ORDER_KEYS: &[&str] = &["op", "player", "schema_version"];

const CHOOSE_LINKED_GRAVEYARD_EXILE_KEYS: &[&str] = &[
    "binding_id",
    "graveyard_return_key",
    "linked_graveyard_combat",
    "op",
    "schema_version",
];

const EXILE_PRIVATE_LINKED_LIBRARY_PAIR_KEYS: &[&str] = &[
    "ability_pair",
    "count",
    "op",
    "player",
    "schema_version",
];

const CHOOSE_FAME_OR_FORTUNE_KEYS: &[&str] = &["op", "player", "schema_version", "treasure"];
const TREASURE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const TREASURE_CHARS_KEYS: &[&str] = &[
    "activated_ability_profile",
    "display_text",
    "literal_token_name_version",
    "type_line",
];

const CHOOSE_LINKED_NONLAND_IMPRINT_KEYS: &[&str] = &[
    "linked_nonland_imprint_pair",
    "op",
    "player",
    "schema_version",
];

const DISCARD_NONLAND_REFLEXIVE_COUNTERS_KEYS: &[&str] = &["op", "player", "schema_version"];

const UPKEEP_EACH_MILL_EXILE_COPY_KEYS: &[&str] = &[
    "op",
    "upkeep_each_mill_exile_copy_spec",
    "upkeep_each_mill_exile_copy_version",
];
const UPKEEP_EACH_MILL_EXILE_COPY_INNER_KEYS: &[&str] = &[
    "card_type",
    "controller",
    "keep_this_ability",
    "mill_count",
    "optional",
];

const PROHIBIT_LIBRARY_SEARCH_KEYS: &[&str] = &["actor", "op"];

const EXCHANGE_PERMANENT_CONTROL_KEYS: &[&str] =
    &["left", "op", "right", "schema_version", "scope"];

const GIVE_CONTROL_SET_KEYS: &[&str] = &[
    "controller",
    "exclude_source",
    "op",
    "schema_version",
    "scope",
    "source",
];

const TARGET_CREATURE_BECOME_PREPARED_KEYS: &[&str] = &["card", "op"];

const CHOOSE_CREATURE_IMPRINT_KEYS: &[&str] =
    &["imprint_token_pair", "op", "player", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_F_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_F_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} key mismatch: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let s = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if s.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(s.to_owned())
}

fn exact_const_str(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<String> {
    let s = exact_nonempty_str(map, key, label)?;
    if s != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be `{expected}`, got `{s}`"
        )));
    }
    Ok(s)
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16: {n}")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(n)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32: {n}")))
}

fn exact_positive_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = exact_u32(map, key, label)?;
    if n == 0 {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be >= 1"
        )));
    }
    Ok(n)
}

fn exact_nonempty_str_list(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key} entries must be strings"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key} entries must be non-empty"
            )));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

fn exact_object<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing key `{key}`")))
}

// ---------------------------------------------------------------------------
// 1. subtype_sacrifice_reflexive
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SubtypeSacrificeReflexiveInnerSpec {
    pub controller: String,
    pub exclude_source: bool,
    pub max_count: u32,
    pub opponent_types: Vec<String>,
    pub subtype: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SubtypeSacrificeReflexiveSpec {
    pub op: String,
    pub subtype_sacrifice_reflexive: SubtypeSacrificeReflexiveInnerSpec,
    pub subtype_sacrifice_reflexive_version: u16,
}

pub fn parse_subtype_sacrifice_reflexive_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SubtypeSacrificeReflexiveSpec> {
    let label = "subtype_sacrifice_reflexive";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SUBTYPE_SACRIFICE_REFLEXIVE_KEYS, label)?;
    let op = exact_const_str(map, "op", "subtype_sacrifice_reflexive", label)?;
    let version = exact_u16(map, "subtype_sacrifice_reflexive_version", label)?;
    if version == 0 {
        return Err(LoweringError::native(format!(
            "{label}.subtype_sacrifice_reflexive_version must be >= 1"
        )));
    }
    let inner_val = exact_object(map, "subtype_sacrifice_reflexive", label)?;
    let inner = expect_exact_object(inner_val, SUBTYPE_SACRIFICE_INNER_KEYS, label)?;
    Ok(SubtypeSacrificeReflexiveSpec {
        op,
        subtype_sacrifice_reflexive: SubtypeSacrificeReflexiveInnerSpec {
            controller: exact_nonempty_str(inner, "controller", label)?,
            exclude_source: exact_bool(inner, "exclude_source", label)?,
            max_count: exact_positive_u32(inner, "max_count", label)?,
            opponent_types: exact_nonempty_str_list(inner, "opponent_types", label)?,
            subtype: exact_nonempty_str(inner, "subtype", label)?,
        },
        subtype_sacrifice_reflexive_version: version,
    })
}

// ---------------------------------------------------------------------------
// 2. goad_target_draw_and_add_red
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GoadTargetDrawAndAddRedSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_goad_target_draw_and_add_red_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GoadTargetDrawAndAddRedSpec> {
    let label = "goad_target_draw_and_add_red";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GOAD_TARGET_DRAW_ADD_RED_KEYS, label)?;
    Ok(GoadTargetDrawAndAddRedSpec {
        card: exact_nonempty_str(map, "card", label)?,
        op: exact_const_str(map, "op", "goad_target_draw_and_add_red", label)?,
    })
}

// ---------------------------------------------------------------------------
// 3. dies_create_token_with_upkeep_return_named
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepReturnConditionSpec {
    pub active_player: String,
    pub phase: String,
    pub step: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokenUpkeepReturnConfigSpec {
    pub grant_duration: String,
    pub grant_keyword: String,
    pub granted_condition: UpkeepReturnConditionSpec,
    pub granted_event: String,
    pub sacrifice_token: bool,
    pub schema_version: u16,
    pub target_name_binding: String,
    pub target_owner: String,
    pub target_zone: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokenPayloadSpec {
    pub characteristics: DiesCreateTokenCharacteristicsSpec,
    pub name: String,
    pub quantity: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokenWithUpkeepReturnNamedSpec {
    pub controller: String,
    pub dies_create_token_upkeep_return_named_v1: DiesCreateTokenUpkeepReturnConfigSpec,
    pub op: String,
    pub token: DiesCreateTokenPayloadSpec,
}

pub fn parse_dies_create_token_with_upkeep_return_named_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DiesCreateTokenWithUpkeepReturnNamedSpec> {
    let label = "dies_create_token_with_upkeep_return_named";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DIES_CREATE_TOKEN_KEYS, label)?;
    let cfg_val = exact_object(map, "dies_create_token_upkeep_return_named_v1", label)?;
    let cfg = expect_exact_object(cfg_val, DIES_CREATE_TOKEN_CONFIG_KEYS, label)?;
    let cond_val = exact_object(cfg, "granted_condition", label)?;
    let cond = expect_exact_object(cond_val, DIES_CREATE_TOKEN_CONDITION_KEYS, label)?;
    let tok_val = exact_object(map, "token", label)?;
    let tok = expect_exact_object(tok_val, DIES_CREATE_TOKEN_PAYLOAD_KEYS, label)?;
    let chars_val = exact_object(tok, "characteristics", label)?;
    let chars = expect_exact_object(chars_val, DIES_CREATE_TOKEN_CHARS_KEYS, label)?;
    Ok(DiesCreateTokenWithUpkeepReturnNamedSpec {
        controller: exact_nonempty_str(map, "controller", label)?,
        dies_create_token_upkeep_return_named_v1: DiesCreateTokenUpkeepReturnConfigSpec {
            grant_duration: exact_nonempty_str(cfg, "grant_duration", label)?,
            grant_keyword: exact_nonempty_str(cfg, "grant_keyword", label)?,
            granted_condition: UpkeepReturnConditionSpec {
                active_player: exact_nonempty_str(cond, "active_player", label)?,
                phase: exact_nonempty_str(cond, "phase", label)?,
                step: exact_nonempty_str(cond, "step", label)?,
            },
            granted_event: exact_nonempty_str(cfg, "granted_event", label)?,
            sacrifice_token: exact_bool(cfg, "sacrifice_token", label)?,
            schema_version: exact_u16(cfg, "schema_version", label)?,
            target_name_binding: exact_nonempty_str(cfg, "target_name_binding", label)?,
            target_owner: exact_nonempty_str(cfg, "target_owner", label)?,
            target_zone: exact_nonempty_str(cfg, "target_zone", label)?,
        },
        op: exact_const_str(map, "op", "dies_create_token_with_upkeep_return_named", label)?,
        token: DiesCreateTokenPayloadSpec {
            characteristics: DiesCreateTokenCharacteristicsSpec {
                colors: exact_nonempty_str_list(chars, "colors", label)?,
                literal_token_name_version: exact_u16(chars, "literal_token_name_version", label)?,
                power: exact_nonempty_str(chars, "power", label)?,
                toughness: exact_nonempty_str(chars, "toughness", label)?,
                type_line: exact_nonempty_str(chars, "type_line", label)?,
            },
            name: exact_nonempty_str(tok, "name", label)?,
            quantity: exact_positive_u32(tok, "quantity", label)?,
        },
    })
}

// ---------------------------------------------------------------------------
// 4. choose_sacrifice_type_order
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseSacrificeTypeOrderSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_sacrifice_type_order_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseSacrificeTypeOrderSpec> {
    let label = "choose_sacrifice_type_order";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHOOSE_SACRIFICE_TYPE_ORDER_KEYS, label)?;
    Ok(ChooseSacrificeTypeOrderSpec {
        op: exact_const_str(map, "op", "choose_sacrifice_type_order", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
    })
}

// ---------------------------------------------------------------------------
// 5. choose_linked_graveyard_exile
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLinkedGraveyardExileSpec {
    pub binding_id: String,
    pub graveyard_return_key: String,
    pub linked_graveyard_combat: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_choose_linked_graveyard_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseLinkedGraveyardExileSpec> {
    let label = "choose_linked_graveyard_exile";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHOOSE_LINKED_GRAVEYARD_EXILE_KEYS, label)?;
    let combat = exact_nonempty_str(map, "linked_graveyard_combat", label)?;
    if combat != "opponents" && combat != "self" {
        return Err(LoweringError::native(format!(
            "{label}.linked_graveyard_combat must be `opponents` or `self`, got `{combat}`"
        )));
    }
    Ok(ChooseLinkedGraveyardExileSpec {
        binding_id: exact_nonempty_str(map, "binding_id", label)?,
        graveyard_return_key: exact_nonempty_str(map, "graveyard_return_key", label)?,
        linked_graveyard_combat: combat,
        op: exact_const_str(map, "op", "choose_linked_graveyard_exile", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
    })
}

// ---------------------------------------------------------------------------
// 6. exile_private_linked_library_pair
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePrivateLinkedLibraryPairSpec {
    pub ability_pair: String,
    pub count: u32,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_exile_private_linked_library_pair_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExilePrivateLinkedLibraryPairSpec> {
    let label = "exile_private_linked_library_pair";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, EXILE_PRIVATE_LINKED_LIBRARY_PAIR_KEYS, label)?;
    Ok(ExilePrivateLinkedLibraryPairSpec {
        ability_pair: exact_nonempty_str(map, "ability_pair", label)?,
        count: exact_positive_u32(map, "count", label)?,
        op: exact_const_str(map, "op", "exile_private_linked_library_pair", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
    })
}

// ---------------------------------------------------------------------------
// 7. choose_fame_or_fortune
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TreasureTokenCharacteristicsSpec {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: u16,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TreasureTokenSpec {
    pub characteristics: TreasureTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseFameOrFortuneSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub treasure: TreasureTokenSpec,
}

pub fn parse_choose_fame_or_fortune_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseFameOrFortuneSpec> {
    let label = "choose_fame_or_fortune";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHOOSE_FAME_OR_FORTUNE_KEYS, label)?;
    let tok_val = exact_object(map, "treasure", label)?;
    let tok = expect_exact_object(tok_val, TREASURE_TOKEN_KEYS, label)?;
    let chars_val = exact_object(tok, "characteristics", label)?;
    let chars = expect_exact_object(chars_val, TREASURE_CHARS_KEYS, label)?;
    Ok(ChooseFameOrFortuneSpec {
        op: exact_const_str(map, "op", "choose_fame_or_fortune", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
        treasure: TreasureTokenSpec {
            characteristics: TreasureTokenCharacteristicsSpec {
                activated_ability_profile: exact_nonempty_str(
                    chars,
                    "activated_ability_profile",
                    label,
                )?,
                display_text: exact_nonempty_str(chars, "display_text", label)?,
                literal_token_name_version: exact_u16(chars, "literal_token_name_version", label)?,
                type_line: exact_nonempty_str(chars, "type_line", label)?,
            },
            controller: exact_nonempty_str(tok, "controller", label)?,
            name: exact_nonempty_str(tok, "name", label)?,
            op: exact_const_str(tok, "op", "create_token", label)?,
            quantity: exact_positive_u32(tok, "quantity", label)?,
        },
    })
}

// ---------------------------------------------------------------------------
// 8. choose_linked_nonland_imprint
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLinkedNonlandImprintSpec {
    pub linked_nonland_imprint_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_linked_nonland_imprint_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseLinkedNonlandImprintSpec> {
    let label = "choose_linked_nonland_imprint";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHOOSE_LINKED_NONLAND_IMPRINT_KEYS, label)?;
    Ok(ChooseLinkedNonlandImprintSpec {
        linked_nonland_imprint_pair: exact_nonempty_str(map, "linked_nonland_imprint_pair", label)?,
        op: exact_const_str(map, "op", "choose_linked_nonland_imprint", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
    })
}

// ---------------------------------------------------------------------------
// 9. discard_nonland_reflexive_counters
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardNonlandReflexiveCountersSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_discard_nonland_reflexive_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DiscardNonlandReflexiveCountersSpec> {
    let label = "discard_nonland_reflexive_counters";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DISCARD_NONLAND_REFLEXIVE_COUNTERS_KEYS, label)?;
    Ok(DiscardNonlandReflexiveCountersSpec {
        op: exact_const_str(map, "op", "discard_nonland_reflexive_counters", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
    })
}

// ---------------------------------------------------------------------------
// 10. upkeep_each_mill_exile_copy
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepEachMillExileCopyInnerSpec {
    pub card_type: String,
    pub controller: String,
    pub keep_this_ability: bool,
    pub mill_count: u32,
    pub optional: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepEachMillExileCopySpec {
    pub op: String,
    pub upkeep_each_mill_exile_copy_spec: UpkeepEachMillExileCopyInnerSpec,
    pub upkeep_each_mill_exile_copy_version: u16,
}

pub fn parse_upkeep_each_mill_exile_copy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UpkeepEachMillExileCopySpec> {
    let label = "upkeep_each_mill_exile_copy";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, UPKEEP_EACH_MILL_EXILE_COPY_KEYS, label)?;
    let version = exact_u16(map, "upkeep_each_mill_exile_copy_version", label)?;
    if version == 0 {
        return Err(LoweringError::native(format!(
            "{label}.upkeep_each_mill_exile_copy_version must be >= 1"
        )));
    }
    let inner_val = exact_object(map, "upkeep_each_mill_exile_copy_spec", label)?;
    let inner = expect_exact_object(inner_val, UPKEEP_EACH_MILL_EXILE_COPY_INNER_KEYS, label)?;
    Ok(UpkeepEachMillExileCopySpec {
        op: exact_const_str(map, "op", "upkeep_each_mill_exile_copy", label)?,
        upkeep_each_mill_exile_copy_spec: UpkeepEachMillExileCopyInnerSpec {
            card_type: exact_nonempty_str(inner, "card_type", label)?,
            controller: exact_nonempty_str(inner, "controller", label)?,
            keep_this_ability: exact_bool(inner, "keep_this_ability", label)?,
            mill_count: exact_positive_u32(inner, "mill_count", label)?,
            optional: exact_bool(inner, "optional", label)?,
        },
        upkeep_each_mill_exile_copy_version: version,
    })
}

// ---------------------------------------------------------------------------
// 11. prohibit_library_search_until_end_of_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProhibitLibrarySearchUntilEndOfTurnSpec {
    pub actor: String,
    pub op: String,
}

pub fn parse_prohibit_library_search_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ProhibitLibrarySearchUntilEndOfTurnSpec> {
    let label = "prohibit_library_search_until_end_of_turn";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PROHIBIT_LIBRARY_SEARCH_KEYS, label)?;
    Ok(ProhibitLibrarySearchUntilEndOfTurnSpec {
        actor: exact_nonempty_str(map, "actor", label)?,
        op: exact_const_str(map, "op", "prohibit_library_search_until_end_of_turn", label)?,
    })
}

// ---------------------------------------------------------------------------
// 12. exchange_permanent_control
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangePermanentControlSpec {
    pub left: String,
    pub op: String,
    pub right: String,
    pub schema_version: u16,
    pub scope: String,
}

pub fn parse_exchange_permanent_control_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExchangePermanentControlSpec> {
    let label = "exchange_permanent_control";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, EXCHANGE_PERMANENT_CONTROL_KEYS, label)?;
    Ok(ExchangePermanentControlSpec {
        left: exact_nonempty_str(map, "left", label)?,
        op: exact_const_str(map, "op", "exchange_permanent_control", label)?,
        right: exact_nonempty_str(map, "right", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
        scope: exact_nonempty_str(map, "scope", label)?,
    })
}

// ---------------------------------------------------------------------------
// 13. give_control_set
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiveControlSetSpec {
    pub controller: String,
    pub exclude_source: String,
    pub op: String,
    pub schema_version: u16,
    pub scope: String,
    pub source: String,
}

pub fn parse_give_control_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GiveControlSetSpec> {
    let label = "give_control_set";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GIVE_CONTROL_SET_KEYS, label)?;
    Ok(GiveControlSetSpec {
        controller: exact_nonempty_str(map, "controller", label)?,
        exclude_source: exact_nonempty_str(map, "exclude_source", label)?,
        op: exact_const_str(map, "op", "give_control_set", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
        scope: exact_nonempty_str(map, "scope", label)?,
        source: exact_nonempty_str(map, "source", label)?,
    })
}

// ---------------------------------------------------------------------------
// 14. target_creature_become_prepared
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetCreatureBecomePreparedSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_target_creature_become_prepared_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TargetCreatureBecomePreparedSpec> {
    let label = "target_creature_become_prepared";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, TARGET_CREATURE_BECOME_PREPARED_KEYS, label)?;
    Ok(TargetCreatureBecomePreparedSpec {
        card: exact_nonempty_str(map, "card", label)?,
        op: exact_const_str(map, "op", "target_creature_become_prepared", label)?,
    })
}

// ---------------------------------------------------------------------------
// 15. choose_creature_imprint
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureImprintSpec {
    pub imprint_token_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_creature_imprint_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCreatureImprintSpec> {
    let label = "choose_creature_imprint";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHOOSE_CREATURE_IMPRINT_KEYS, label)?;
    Ok(ChooseCreatureImprintSpec {
        imprint_token_pair: exact_nonempty_str(map, "imprint_token_pair", label)?,
        op: exact_const_str(map, "op", "choose_creature_imprint", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_u16(map, "schema_version", label)?,
    })
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let goad = json!({
            "card": "$target.0",
            "op": "goad_target_draw_and_add_red"
        });
        assert!(parse_goad_target_draw_and_add_red_spec(5, &goad).is_err());
        assert!(parse_goad_target_draw_and_add_red_spec(6, &goad).is_ok());

        let extra = json!({
            "card": "$target.0",
            "op": "goad_target_draw_and_add_red",
            "extra": true
        });
        assert!(parse_goad_target_draw_and_add_red_spec(6, &extra).is_err());
    }

    #[test]
    fn parses_subtype_sacrifice_reflexive_and_dies_create_token() {
        let sac = json!({
            "op": "subtype_sacrifice_reflexive",
            "subtype_sacrifice_reflexive": {
                "controller": "$controller",
                "exclude_source": false,
                "max_count": 3,
                "opponent_types": ["creature"],
                "subtype": "zombie"
            },
            "subtype_sacrifice_reflexive_version": 1
        });
        let parsed_sac = parse_subtype_sacrifice_reflexive_spec(6, &sac).expect("sac ok");
        assert_eq!(parsed_sac.subtype_sacrifice_reflexive.max_count, 3);
        assert_eq!(parsed_sac.subtype_sacrifice_reflexive.subtype, "zombie");

        let dies = json!({
            "controller": "$controller",
            "dies_create_token_upkeep_return_named_v1": {
                "grant_duration": "until_end_of_turn",
                "grant_keyword": "haste",
                "granted_condition": {
                    "active_player": "$source.controller",
                    "phase": "beginning",
                    "step": "upkeep"
                },
                "granted_event": "step.begin",
                "sacrifice_token": true,
                "schema_version": 1,
                "target_name_binding": "$source.card_name",
                "target_owner": "controller",
                "target_zone": "graveyard"
            },
            "op": "dies_create_token_with_upkeep_return_named",
            "token": {
                "characteristics": {
                    "colors": ["R"],
                    "literal_token_name_version": 1,
                    "power": "0",
                    "toughness": "1",
                    "type_line": "Token Creature — Elemental"
                },
                "name": "Elemental Token",
                "quantity": 1
            }
        });
        let parsed_dies =
            parse_dies_create_token_with_upkeep_return_named_spec(6, &dies).expect("dies ok");
        assert_eq!(parsed_dies.token.name, "Elemental Token");
        assert_eq!(
            parsed_dies
                .dies_create_token_upkeep_return_named_v1
                .granted_condition
                .step,
            "upkeep"
        );
    }

    #[test]
    fn parses_linked_graveyard_exile_library_pair_and_fame_or_fortune() {
        let gy = json!({
            "binding_id": "ability-exile:00f8498147ad876308c3654a",
            "graveyard_return_key": "8284c6ae-d86e-4f72-81da-7d3f9861fd12:trigger:front:n4",
            "linked_graveyard_combat": "opponents",
            "op": "choose_linked_graveyard_exile",
            "schema_version": 1
        });
        let parsed_gy = parse_choose_linked_graveyard_exile_spec(6, &gy).expect("gy ok");
        assert_eq!(parsed_gy.linked_graveyard_combat, "opponents");

        let bad_gy = json!({
            "binding_id": "ability-exile:00f8498147ad876308c3654a",
            "graveyard_return_key": "8284c6ae-d86e-4f72-81da-7d3f9861fd12:trigger:front:n4",
            "linked_graveyard_combat": "invalid",
            "op": "choose_linked_graveyard_exile",
            "schema_version": 1
        });
        assert!(parse_choose_linked_graveyard_exile_spec(6, &bad_gy).is_err());

        let lib_pair = json!({
            "ability_pair": "combat-private-library-spell-pool-v1",
            "count": 2,
            "op": "exile_private_linked_library_pair",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_exile_private_linked_library_pair_spec(6, &lib_pair)
                .expect("lib pair ok")
                .count,
            2
        );

        let fame = json!({
            "op": "choose_fame_or_fortune",
            "player": "$controller",
            "schema_version": 1,
            "treasure": {
                "characteristics": {
                    "activated_ability_profile": "tap_sac_any_color_mana_v1",
                    "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
                    "literal_token_name_version": 1,
                    "type_line": "Token Artifact — Treasure"
                },
                "controller": "$controller",
                "name": "Treasure Token",
                "op": "create_token",
                "quantity": 1
            }
        });
        assert_eq!(
            parse_choose_fame_or_fortune_spec(6, &fame)
                .expect("fame ok")
                .treasure
                .name,
            "Treasure Token"
        );
    }

    #[test]
    fn parses_imprint_sacrifice_order_discard_and_mill_copy() {
        let sac_order = json!({
            "op": "choose_sacrifice_type_order",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_sacrifice_type_order_spec(6, &sac_order).is_ok());

        let nonland_imp = json!({
            "linked_nonland_imprint_pair": "ability-exile:f5ad74b596ba06ce94006b59",
            "op": "choose_linked_nonland_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_linked_nonland_imprint_spec(6, &nonland_imp).is_ok());

        let discard = json!({
            "op": "discard_nonland_reflexive_counters",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_discard_nonland_reflexive_counters_spec(6, &discard).is_ok());

        let mill_copy = json!({
            "op": "upkeep_each_mill_exile_copy",
            "upkeep_each_mill_exile_copy_spec": {
                "card_type": "creature",
                "controller": "$source.controller",
                "keep_this_ability": true,
                "mill_count": 3,
                "optional": true
            },
            "upkeep_each_mill_exile_copy_version": 1
        });
        let parsed_mill = parse_upkeep_each_mill_exile_copy_spec(6, &mill_copy).expect("mill ok");
        assert_eq!(parsed_mill.upkeep_each_mill_exile_copy_spec.mill_count, 3);

        let creat_imp = json!({
            "imprint_token_pair": "ability-exile:56c6d78f76a490a20a9a2a5a",
            "op": "choose_creature_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_creature_imprint_spec(6, &creat_imp).is_ok());
    }

    #[test]
    fn parses_prohibit_search_exchange_give_control_and_prepared() {
        let prohibit = json!({
            "actor": "$controller",
            "op": "prohibit_library_search_until_end_of_turn"
        });
        assert!(parse_prohibit_library_search_until_end_of_turn_spec(6, &prohibit).is_ok());

        let exchange = json!({
            "left": "$target.0",
            "op": "exchange_permanent_control",
            "right": "$target.1",
            "schema_version": 1,
            "scope": "land"
        });
        assert_eq!(
            parse_exchange_permanent_control_spec(6, &exchange)
                .expect("exchange ok")
                .scope,
            "land"
        );

        let give = json!({
            "controller": "$target.0",
            "exclude_source": "$source.zone_object",
            "op": "give_control_set",
            "schema_version": 1,
            "scope": "other_controlled_permanents",
            "source": "$source"
        });
        assert_eq!(
            parse_give_control_set_spec(6, &give)
                .expect("give ok")
                .scope,
            "other_controlled_permanents"
        );

        let prep = json!({
            "card": "$target.0",
            "op": "target_creature_become_prepared"
        });
        assert_eq!(
            parse_target_creature_become_prepared_spec(6, &prep)
                .expect("prep ok")
                .card,
            "$target.0"
        );
    }
}
