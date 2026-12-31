//! W8_HOOKLIST:
//! Additive Wave 8R zero-compile submodule covering 15 uncovered `1`-card
//! (`singleton`) `blocked_native` opcode families mined from
//! `np_project_v6_wave7_final/results.jsonl` (excluding any opcode or marker
//! already covered in existing `w8_*.rs` or `w8_singletons_a..g.rs` modules),
//! joined against `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8r_09_singletons_h.json`).
//!
//! Covered singleton families (15 total blocked_native findings across 15 unique cards):
//! 1. `apply_other_creature_stat_counter_set` (Summon: Knights of Round) -> `ApplyOtherCreatureStatCounterSetSpec`
//! 2. `cast_gy_free_spell_exile` (Spectral Arcanist) -> `CastGyFreeSpellExileSpec`
//! 3. `choose_artifact_imprint` (Prototype Portal) -> `ChooseArtifactImprintSpec`
//! 4. `choose_linked_instant_imprint` (Isochron Scepter) -> `ChooseLinkedInstantImprintSpec`
//! 5. `choose_linked_mana_imprint` (Chrome Mox) -> `ChooseLinkedManaImprintSpec`
//! 6. `choose_tap_permanents_by_source_counters` (Tangle Wire) -> `ChooseTapPermanentsBySourceCountersSpec`
//! 7. `copy_all_tokens` (Brudiclad, Telchor Engineer) -> `CopyAllTokensSpec`
//! 8. `counter_opponent_spells` (Counterflux) -> `CounterOpponentSpellsSpec`
//! 9. `destroy_sharing_color_with_event_object` (Spreading Plague) -> `DestroySharingColorWithEventObjectSpec`
//! 10. `each_player_reveal_mv_loss` (Duskmantle Seer) -> `EachPlayerRevealMvLossSpec`
//! 11. `exile_library_top_until_same_name` (Tainted Pact) -> `ExileLibraryTopUntilSameNameSpec`
//! 12. `grant_additional_planeswalker_loyalty_use` (The Chain Veil) -> `GrantAdditionalPlaneswalkerLoyaltyUseSpec`
//! 13. `grant_opponent_block_control_this_turn` (Brutal Hordechief) -> `GrantOpponentBlockControlThisTurnSpec`
//! 14. `grant_target_graveyard_escape` (Confession Dial) -> `GrantTargetGraveyardEscapeSpec`
//! 15. `schedule_additional_beginning` (Sphinx of the Second Sun) -> `ScheduleAdditionalBeginningSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_h;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - `"apply_other_creature_stat_counter_set"` => `super::w8_singletons_h::parse_apply_other_creature_stat_counter_set_spec(ctx.schema_version, node)`
//!      - `"cast_gy_free_spell_exile"` => `super::w8_singletons_h::parse_cast_gy_free_spell_exile_spec(ctx.schema_version, node)`
//!      - `"choose_artifact_imprint"` => `super::w8_singletons_h::parse_choose_artifact_imprint_spec(ctx.schema_version, node)`
//!      - `"choose_linked_instant_imprint"` => `super::w8_singletons_h::parse_choose_linked_instant_imprint_spec(ctx.schema_version, node)`
//!      - `"choose_linked_mana_imprint"` => `super::w8_singletons_h::parse_choose_linked_mana_imprint_spec(ctx.schema_version, node)`
//!      - `"choose_tap_permanents_by_source_counters"` => `super::w8_singletons_h::parse_choose_tap_permanents_by_source_counters_spec(ctx.schema_version, node)`
//!      - `"copy_all_tokens"` => `super::w8_singletons_h::parse_copy_all_tokens_spec(ctx.schema_version, node)`
//!      - `"counter_opponent_spells"` => `super::w8_singletons_h::parse_counter_opponent_spells_spec(ctx.schema_version, node)`
//!      - `"destroy_sharing_color_with_event_object"` => `super::w8_singletons_h::parse_destroy_sharing_color_with_event_object_spec(ctx.schema_version, node)`
//!      - `"each_player_reveal_mv_loss"` => `super::w8_singletons_h::parse_each_player_reveal_mv_loss_spec(ctx.schema_version, node)`
//!      - `"exile_library_top_until_same_name"` => `super::w8_singletons_h::parse_exile_library_top_until_same_name_spec(ctx.schema_version, node)`
//!      - `"grant_additional_planeswalker_loyalty_use"` => `super::w8_singletons_h::parse_grant_additional_planeswalker_loyalty_use_spec(ctx.schema_version, node)`
//!      - `"grant_opponent_block_control_this_turn"` => `super::w8_singletons_h::parse_grant_opponent_block_control_this_turn_spec(ctx.schema_version, node)`
//!      - `"grant_target_graveyard_escape"` => `super::w8_singletons_h::parse_grant_target_graveyard_escape_spec(ctx.schema_version, node)`
//!      - `"schedule_additional_beginning"` => `super::w8_singletons_h::parse_schedule_additional_beginning_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_H_SCHEMA_VERSION: u16 = 6;

const APPLY_OTHER_CREATURE_STAT_COUNTER_SET_KEYS: &[&str] = &[
    "counter",
    "op",
    "power",
    "schema_version",
    "toughness",
];

const CAST_GY_FREE_SPELL_EXILE_KEYS: &[&str] = &[
    "card",
    "exile_on_graveyard",
    "gy_free_spell_cast_exile",
    "gy_free_spell_cast_exile_version",
    "op",
    "player",
];
const GY_FREE_SPELL_CAST_EXILE_INNER_KEYS: &[&str] = &[
    "bound_kind",
    "owner_relation",
    "subtype",
    "targeted",
    "types_any",
];

const CHOOSE_ARTIFACT_IMPRINT_KEYS: &[&str] = &["imprint_token_pair", "op", "player", "schema_version"];

const CHOOSE_LINKED_INSTANT_IMPRINT_KEYS: &[&str] = &[
    "linked_hand_instant_pair",
    "op",
    "player",
    "schema_version",
];

const CHOOSE_LINKED_MANA_IMPRINT_KEYS: &[&str] = &[
    "linked_hand_mana_pair",
    "op",
    "player",
    "schema_version",
];

const CHOOSE_TAP_PERMANENTS_BY_SOURCE_COUNTERS_KEYS: &[&str] = &[
    "count",
    "counter",
    "op",
    "player",
    "schema_version",
    "types_any",
    "upkeep_source_fade_counter_tap",
];
const SOURCE_COUNTER_SCALAR_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "counter_name",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

const COPY_ALL_TOKENS_KEYS: &[&str] = &["op", "player", "schema_version"];

const COUNTER_OPPONENT_SPELLS_KEYS: &[&str] = &["op", "player", "schema_version"];

const DESTROY_SHARING_COLOR_WITH_EVENT_OBJECT_KEYS: &[&str] = &[
    "event_card",
    "event_colors",
    "event_identity",
    "op",
    "regeneration_prohibited",
    "schema_version",
];

const EACH_PLAYER_REVEAL_MV_LOSS_KEYS: &[&str] = &[
    "each_player_reveal_mv_loss",
    "each_player_reveal_mv_loss_version",
    "op",
];
const EACH_PLAYER_REVEAL_MV_LOSS_INNER_KEYS: &[&str] = &[
    "controller",
    "destination",
    "order",
    "public_reveal",
];

const EXILE_LIBRARY_TOP_UNTIL_SAME_NAME_KEYS: &[&str] = &["op", "player", "schema_version"];

const GRANT_ADDITIONAL_PLANESWALKER_LOYALTY_USE_KEYS: &[&str] = &["op", "player", "schema_version"];

const GRANT_OPPONENT_BLOCK_CONTROL_THIS_TURN_KEYS: &[&str] = &["op", "player", "schema_version"];

const GRANT_TARGET_GRAVEYARD_ESCAPE_KEYS: &[&str] = &["card", "op", "schema_version"];

const SCHEDULE_ADDITIONAL_BEGINNING_KEYS: &[&str] = &["op", "player", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_H_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_H_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_optional_str(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(Value::String(s)) if !s.trim().is_empty() => Ok(Some(s.clone())),
        _ => Err(LoweringError::native(format!(
            "{label}.{key} must be null or a non-empty string"
        ))),
    }
}

fn exact_op(map: &Map<String, Value>, expected_op: &str, label: &str) -> LoweringResult<String> {
    let op = exact_nonempty_str(map, "op", label)?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "{label}.op must be {expected_op:?}, got {op:?}"
        )));
    }
    Ok(op)
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_i64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i64> {
    map.get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an integer")))
}

fn exact_version(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    label: &str,
) -> LoweringResult<u16> {
    let v = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a non-negative integer")))?;
    let v_u16 = u16::try_from(v).map_err(|_| {
        LoweringError::native(format!("{label}.{key} out of range for u16: {v}"))
    })?;
    if v_u16 != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {v_u16}"
        )));
    }
    Ok(v_u16)
}

fn exact_str_list(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a JSON array")))?;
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

// ---------------------------------------------------------------------------
// Typed Specs (#[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyOtherCreatureStatCounterSetSpec {
    pub counter: String,
    pub op: String,
    pub power: i64,
    pub schema_version: u16,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GyFreeSpellCastExileInnerSpec {
    pub bound_kind: String,
    pub owner_relation: String,
    pub subtype: String,
    pub targeted: bool,
    pub types_any: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastGyFreeSpellExileSpec {
    pub card: Option<String>,
    pub exile_on_graveyard: bool,
    pub gy_free_spell_cast_exile: GyFreeSpellCastExileInnerSpec,
    pub gy_free_spell_cast_exile_version: u16,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseArtifactImprintSpec {
    pub imprint_token_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLinkedInstantImprintSpec {
    pub linked_hand_instant_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLinkedManaImprintSpec {
    pub linked_hand_mana_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCounterScalarAmountSpec {
    pub binding_id: Option<String>,
    pub characteristic: Option<String>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<String>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseTapPermanentsBySourceCountersSpec {
    pub count: SourceCounterScalarAmountSpec,
    pub counter: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub types_any: Vec<String>,
    pub upkeep_source_fade_counter_tap: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyAllTokensSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterOpponentSpellsSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySharingColorWithEventObjectSpec {
    pub event_card: String,
    pub event_colors: String,
    pub event_identity: String,
    pub op: String,
    pub regeneration_prohibited: bool,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EachPlayerRevealMvLossInnerSpec {
    pub controller: String,
    pub destination: String,
    pub order: String,
    pub public_reveal: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EachPlayerRevealMvLossSpec {
    pub each_player_reveal_mv_loss: EachPlayerRevealMvLossInnerSpec,
    pub each_player_reveal_mv_loss_version: u16,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileLibraryTopUntilSameNameSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAdditionalPlaneswalkerLoyaltyUseSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantOpponentBlockControlThisTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardEscapeSpec {
    pub card: String,
    pub op: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleAdditionalBeginningSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

// ---------------------------------------------------------------------------
// Public Parser Entrypoints (schema_version >= 6 gated)
// ---------------------------------------------------------------------------

pub fn parse_apply_other_creature_stat_counter_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyOtherCreatureStatCounterSetSpec> {
    const LABEL: &str = "apply_other_creature_stat_counter_set";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, APPLY_OTHER_CREATURE_STAT_COUNTER_SET_KEYS, LABEL)?;
    Ok(ApplyOtherCreatureStatCounterSetSpec {
        counter: exact_nonempty_str(map, "counter", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        power: exact_i64(map, "power", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
        toughness: exact_i64(map, "toughness", LABEL)?,
    })
}

pub fn parse_cast_gy_free_spell_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastGyFreeSpellExileSpec> {
    const LABEL: &str = "cast_gy_free_spell_exile";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CAST_GY_FREE_SPELL_EXILE_KEYS, LABEL)?;
    let inner_val = map
        .get("gy_free_spell_cast_exile")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.gy_free_spell_cast_exile missing")))?;
    let inner_label = "cast_gy_free_spell_exile.gy_free_spell_cast_exile";
    let inner_map = expect_exact_object(inner_val, GY_FREE_SPELL_CAST_EXILE_INNER_KEYS, inner_label)?;
    Ok(CastGyFreeSpellExileSpec {
        card: exact_optional_str(map, "card", LABEL)?,
        exile_on_graveyard: exact_bool(map, "exile_on_graveyard", LABEL)?,
        gy_free_spell_cast_exile: GyFreeSpellCastExileInnerSpec {
            bound_kind: exact_nonempty_str(inner_map, "bound_kind", inner_label)?,
            owner_relation: exact_nonempty_str(inner_map, "owner_relation", inner_label)?,
            subtype: exact_nonempty_str(inner_map, "subtype", inner_label)?,
            targeted: exact_bool(inner_map, "targeted", inner_label)?,
            types_any: exact_str_list(inner_map, "types_any", inner_label)?,
        },
        gy_free_spell_cast_exile_version: exact_version(
            map,
            "gy_free_spell_cast_exile_version",
            1,
            LABEL,
        )?,
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
    })
}

pub fn parse_choose_artifact_imprint_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseArtifactImprintSpec> {
    const LABEL: &str = "choose_artifact_imprint";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_ARTIFACT_IMPRINT_KEYS, LABEL)?;
    Ok(ChooseArtifactImprintSpec {
        imprint_token_pair: exact_nonempty_str(map, "imprint_token_pair", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_choose_linked_instant_imprint_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseLinkedInstantImprintSpec> {
    const LABEL: &str = "choose_linked_instant_imprint";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_LINKED_INSTANT_IMPRINT_KEYS, LABEL)?;
    Ok(ChooseLinkedInstantImprintSpec {
        linked_hand_instant_pair: exact_nonempty_str(map, "linked_hand_instant_pair", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_choose_linked_mana_imprint_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseLinkedManaImprintSpec> {
    const LABEL: &str = "choose_linked_mana_imprint";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_LINKED_MANA_IMPRINT_KEYS, LABEL)?;
    Ok(ChooseLinkedManaImprintSpec {
        linked_hand_mana_pair: exact_nonempty_str(map, "linked_hand_mana_pair", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_choose_tap_permanents_by_source_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseTapPermanentsBySourceCountersSpec> {
    const LABEL: &str = "choose_tap_permanents_by_source_counters";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_TAP_PERMANENTS_BY_SOURCE_COUNTERS_KEYS, LABEL)?;
    let count_val = map
        .get("count")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.count missing")))?;
    let count_label = "choose_tap_permanents_by_source_counters.count";
    let count_map = expect_exact_object(count_val, SOURCE_COUNTER_SCALAR_AMOUNT_KEYS, count_label)?;
    Ok(ChooseTapPermanentsBySourceCountersSpec {
        count: SourceCounterScalarAmountSpec {
            binding_id: exact_optional_str(count_map, "binding_id", count_label)?,
            characteristic: exact_optional_str(count_map, "characteristic", count_label)?,
            coefficient: exact_i64(count_map, "coefficient", count_label)?,
            counter_name: exact_nonempty_str(count_map, "counter_name", count_label)?,
            history_fact: exact_optional_str(count_map, "history_fact", count_label)?,
            kind: exact_nonempty_str(count_map, "kind", count_label)?,
            origin: exact_nonempty_str(count_map, "origin", count_label)?,
            schema_version: exact_version(count_map, "schema_version", 2, count_label)?,
        },
        counter: exact_nonempty_str(map, "counter", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
        types_any: exact_str_list(map, "types_any", LABEL)?,
        upkeep_source_fade_counter_tap: exact_version(
            map,
            "upkeep_source_fade_counter_tap",
            1,
            LABEL,
        )?,
    })
}

pub fn parse_copy_all_tokens_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CopyAllTokensSpec> {
    const LABEL: &str = "copy_all_tokens";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, COPY_ALL_TOKENS_KEYS, LABEL)?;
    Ok(CopyAllTokensSpec {
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 2, LABEL)?,
    })
}

pub fn parse_counter_opponent_spells_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterOpponentSpellsSpec> {
    const LABEL: &str = "counter_opponent_spells";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, COUNTER_OPPONENT_SPELLS_KEYS, LABEL)?;
    Ok(CounterOpponentSpellsSpec {
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_destroy_sharing_color_with_event_object_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroySharingColorWithEventObjectSpec> {
    const LABEL: &str = "destroy_sharing_color_with_event_object";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, DESTROY_SHARING_COLOR_WITH_EVENT_OBJECT_KEYS, LABEL)?;
    Ok(DestroySharingColorWithEventObjectSpec {
        event_card: exact_nonempty_str(map, "event_card", LABEL)?,
        event_colors: exact_nonempty_str(map, "event_colors", LABEL)?,
        event_identity: exact_nonempty_str(map, "event_identity", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        regeneration_prohibited: exact_bool(map, "regeneration_prohibited", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_each_player_reveal_mv_loss_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EachPlayerRevealMvLossSpec> {
    const LABEL: &str = "each_player_reveal_mv_loss";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, EACH_PLAYER_REVEAL_MV_LOSS_KEYS, LABEL)?;
    let inner_val = map
        .get("each_player_reveal_mv_loss")
        .ok_or_else(|| LoweringError::native(format!("{LABEL}.each_player_reveal_mv_loss missing")))?;
    let inner_label = "each_player_reveal_mv_loss.each_player_reveal_mv_loss";
    let inner_map = expect_exact_object(inner_val, EACH_PLAYER_REVEAL_MV_LOSS_INNER_KEYS, inner_label)?;
    Ok(EachPlayerRevealMvLossSpec {
        each_player_reveal_mv_loss: EachPlayerRevealMvLossInnerSpec {
            controller: exact_nonempty_str(inner_map, "controller", inner_label)?,
            destination: exact_nonempty_str(inner_map, "destination", inner_label)?,
            order: exact_nonempty_str(inner_map, "order", inner_label)?,
            public_reveal: exact_bool(inner_map, "public_reveal", inner_label)?,
        },
        each_player_reveal_mv_loss_version: exact_version(
            map,
            "each_player_reveal_mv_loss_version",
            1,
            LABEL,
        )?,
        op: exact_op(map, LABEL, LABEL)?,
    })
}

pub fn parse_exile_library_top_until_same_name_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileLibraryTopUntilSameNameSpec> {
    const LABEL: &str = "exile_library_top_until_same_name";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, EXILE_LIBRARY_TOP_UNTIL_SAME_NAME_KEYS, LABEL)?;
    Ok(ExileLibraryTopUntilSameNameSpec {
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_grant_additional_planeswalker_loyalty_use_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantAdditionalPlaneswalkerLoyaltyUseSpec> {
    const LABEL: &str = "grant_additional_planeswalker_loyalty_use";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GRANT_ADDITIONAL_PLANESWALKER_LOYALTY_USE_KEYS, LABEL)?;
    Ok(GrantAdditionalPlaneswalkerLoyaltyUseSpec {
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_grant_opponent_block_control_this_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantOpponentBlockControlThisTurnSpec> {
    const LABEL: &str = "grant_opponent_block_control_this_turn";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GRANT_OPPONENT_BLOCK_CONTROL_THIS_TURN_KEYS, LABEL)?;
    Ok(GrantOpponentBlockControlThisTurnSpec {
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_grant_target_graveyard_escape_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantTargetGraveyardEscapeSpec> {
    const LABEL: &str = "grant_target_graveyard_escape";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, GRANT_TARGET_GRAVEYARD_ESCAPE_KEYS, LABEL)?;
    Ok(GrantTargetGraveyardEscapeSpec {
        card: exact_nonempty_str(map, "card", LABEL)?,
        op: exact_op(map, LABEL, LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
    })
}

pub fn parse_schedule_additional_beginning_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleAdditionalBeginningSpec> {
    const LABEL: &str = "schedule_additional_beginning";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, SCHEDULE_ADDITIONAL_BEGINNING_KEYS, LABEL)?;
    Ok(ScheduleAdditionalBeginningSpec {
        op: exact_op(map, LABEL, LABEL)?,
        player: exact_nonempty_str(map, "player", LABEL)?,
        schema_version: exact_version(map, "schema_version", 1, LABEL)?,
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
    fn rejects_schema_below_v6_and_unknown_fields() {
        let valid_stat = json!({
            "counter": "indestructible",
            "op": "apply_other_creature_stat_counter_set",
            "power": 2,
            "schema_version": 1,
            "toughness": 2
        });
        assert!(parse_apply_other_creature_stat_counter_set_spec(5, &valid_stat).is_err());

        let extra_key = json!({
            "op": "copy_all_tokens",
            "player": "$controller",
            "schema_version": 2,
            "unexpected": true
        });
        assert!(parse_copy_all_tokens_spec(6, &extra_key).is_err());
    }

    #[test]
    fn parses_stat_counter_set_and_gy_free_spell_exile() {
        let stat = json!({
            "counter": "indestructible",
            "op": "apply_other_creature_stat_counter_set",
            "power": 2,
            "schema_version": 1,
            "toughness": 2
        });
        let parsed_stat = parse_apply_other_creature_stat_counter_set_spec(6, &stat).expect("stat ok");
        assert_eq!(parsed_stat.counter, "indestructible");
        assert_eq!(parsed_stat.power, 2);
        assert_eq!(parsed_stat.toughness, 2);

        let gy_free = json!({
            "card": null,
            "exile_on_graveyard": true,
            "gy_free_spell_cast_exile": {
                "bound_kind": "subtype_count_le",
                "owner_relation": "any",
                "subtype": "spirit",
                "targeted": false,
                "types_any": ["instant", "sorcery"]
            },
            "gy_free_spell_cast_exile_version": 1,
            "op": "cast_gy_free_spell_exile",
            "player": "$controller"
        });
        let parsed_gy = parse_cast_gy_free_spell_exile_spec(6, &gy_free).expect("gy free ok");
        assert!(parsed_gy.card.is_none());
        assert!(parsed_gy.exile_on_graveyard);
        assert_eq!(parsed_gy.gy_free_spell_cast_exile.subtype, "spirit");
    }

    #[test]
    fn parses_imprint_trio_and_fade_counter_tap() {
        let art = json!({
            "imprint_token_pair": "ability-exile:7adfd2262d640f3bcbcf608b",
            "op": "choose_artifact_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_artifact_imprint_spec(6, &art).is_ok());

        let inst = json!({
            "linked_hand_instant_pair": "ability-exile:83b4f73d277211507174bd58",
            "op": "choose_linked_instant_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_linked_instant_imprint_spec(6, &inst).is_ok());

        let mana = json!({
            "linked_hand_mana_pair": "ability-exile:b6509dd18514be3572322390",
            "op": "choose_linked_mana_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_linked_mana_imprint_spec(6, &mana).is_ok());

        let tap = json!({
            "count": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "counter_name": "fade",
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 2
            },
            "counter": "fade",
            "op": "choose_tap_permanents_by_source_counters",
            "player": "$context.player",
            "schema_version": 1,
            "types_any": ["artifact", "creature", "land"],
            "upkeep_source_fade_counter_tap": 1
        });
        let parsed_tap =
            parse_choose_tap_permanents_by_source_counters_spec(6, &tap).expect("tap ok");
        assert_eq!(parsed_tap.count.counter_name, "fade");
        assert_eq!(parsed_tap.types_any.len(), 3);
    }

    #[test]
    fn parses_copy_counter_destroy_and_reveal_mv_loss() {
        let copy_tok = json!({
            "op": "copy_all_tokens",
            "player": "$controller",
            "schema_version": 2
        });
        assert_eq!(
            parse_copy_all_tokens_spec(6, &copy_tok)
                .expect("copy tokens ok")
                .schema_version,
            2
        );

        let counter = json!({
            "op": "counter_opponent_spells",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_counter_opponent_spells_spec(6, &counter).is_ok());

        let destroy = json!({
            "event_card": "$context.card",
            "event_colors": "$context.colors",
            "event_identity": "$context.card_object_identity",
            "op": "destroy_sharing_color_with_event_object",
            "regeneration_prohibited": true,
            "schema_version": 1
        });
        assert!(
            parse_destroy_sharing_color_with_event_object_spec(6, &destroy)
                .expect("destroy ok")
                .regeneration_prohibited
        );

        let reveal = json!({
            "each_player_reveal_mv_loss": {
                "controller": "$controller",
                "destination": "hand",
                "order": "apnap",
                "public_reveal": true
            },
            "each_player_reveal_mv_loss_version": 1,
            "op": "each_player_reveal_mv_loss"
        });
        let parsed_rev = parse_each_player_reveal_mv_loss_spec(6, &reveal).expect("reveal ok");
        assert!(parsed_rev.each_player_reveal_mv_loss.public_reveal);
        assert_eq!(parsed_rev.each_player_reveal_mv_loss.order, "apnap");
    }

    #[test]
    fn parses_library_scan_loyalty_block_escape_and_beginning() {
        let scan = json!({
            "op": "exile_library_top_until_same_name",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_exile_library_top_until_same_name_spec(6, &scan).is_ok());

        let loyalty = json!({
            "op": "grant_additional_planeswalker_loyalty_use",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_grant_additional_planeswalker_loyalty_use_spec(6, &loyalty).is_ok());

        let block = json!({
            "op": "grant_opponent_block_control_this_turn",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_grant_opponent_block_control_this_turn_spec(6, &block).is_ok());

        let escape = json!({
            "card": "$target.0",
            "op": "grant_target_graveyard_escape",
            "schema_version": 1
        });
        assert_eq!(
            parse_grant_target_graveyard_escape_spec(6, &escape)
                .expect("escape ok")
                .card,
            "$target.0"
        );

        let extra_beg = json!({
            "op": "schedule_additional_beginning",
            "player": "$context.player",
            "schema_version": 1
        });
        assert!(parse_schedule_additional_beginning_spec(6, &extra_beg).is_ok());
    }
}
