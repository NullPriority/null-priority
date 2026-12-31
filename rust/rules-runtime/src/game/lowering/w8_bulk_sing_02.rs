//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct singleton
//! (1-card, non-`p2_`) `blocked_native` findings whose `oracle_id` starts with hex
//! `2` or `3`, mined from `np_project_v6_wave7_final/results.jsonl` (skipping all
//! already-covered oracle_ids and covered unsupported opcodes), joined against
//! `corpus_enriched_jsonl` (45/45 cards matched; see `w8_reports/w8t_02_bulk_sing_02.json`).
//!
//! Covered singleton specs (45 total blocked_native findings across 45 unique cards):
//!  1. `exile_permanent_targets` (`W8t02ExilePermanentTargetsSpec`, instruction) — oid `2002dd67-2347-4869-98de-299074206684`
//!  2. `choose_option` (`W8t02ChooseOptionSpec`, instruction) — oid `20053847-6623-493c-8cdb-a69cda3b1577`
//!  3. `end_combat` (`W8t02EndCombatSpec`, instruction) — oid `201269a1-8f11-485a-a9be-6447b189b4df`
//!  4. `linked_exile_return` (`W8t02LinkedExileReturnSpec`, instruction) — oid `20a1671d-e8a4-4cf1-87a7-f2f6319f4b9e`
//!  5. `life` (`W8t02LifeSpec`, instruction) — oid `20d69989-7250-40c7-a064-8ed78ccbe556`
//!  6. `damage` (`W8t02DamageSpec`, instruction) — oid `20d94561-7526-4305-8d2d-7daf62729ff4`
//!  7. `offer_optional_mana_payment` (`W8t02OfferOptionalManaPaymentSpec`, instruction) — oid `210d1077-6e60-4f06-a8a4-10b842979ac5`
//!  8. `draw` (`W8t02DrawSpec`, instruction) — oid `22e0e822-c4aa-4ec1-b7e4-0c1c869ef71b`
//!  9. `exile_public_graveyard_targets` (`W8t02ExilePublicGraveyardTargetsSpec`, instruction) — oid `23320d55-80cb-4da3-a53c-8c75abdc8c8f`
//! 10. `counter_stack_target` (`W8t02CounterStackTargetSpec`, instruction) — oid `23917517-7561-45b3-b156-77cd2f340466`
//! 11. `exile_permanent_targets_24d194` (`W8t02ExilePermanentTargets24d194Spec`, instruction) — oid `24d194d3-f83a-496b-921a-77c09c68b0e1`
//! 12. `search` (`W8t02SearchSpec`, instruction) — oid `2549bc57-9ffb-4053-9f10-f2a5f792b845`
//! 13. `create_token` (`W8t02CreateTokenSpec`, instruction) — oid `25dce517-ac0a-4577-89ed-04296c7c4069`
//! 14. `lose_life` (`W8t02LoseLifeSpec`, instruction) — oid `283e7a23-ae25-48d1-abb5-cd021f66cc29`
//! 15. `place_counters` (`W8t02PlaceCountersSpec`, instruction) — oid `28b1ed69-784c-4642-86c7-104792d5afc2`
//! 16. `counter_stack_target_2912d9` (`W8t02CounterStackTarget2912d9Spec`, instruction) — oid `2912d93d-ed51-41ef-b64f-3cb6581c09e5`
//! 17. `linked_exile_return_29b537` (`W8t02LinkedExileReturn29b537Spec`, instruction) — oid `29b537f5-4d9f-40ed-b38b-e8faa2b5af7d`
//! 18. `choose_option_29e07d` (`W8t02ChooseOption29e07dSpec`, instruction) — oid `29e07d57-0f05-441c-844f-cf1d71102b2d`
//! 19. `destroy_all` (`W8t02DestroyAllSpec`, instruction) — oid `2a4bf27f-cf53-4a10-b909-be2ca696649d`
//! 20. `lose_life_2ad8ff` (`W8t02LoseLife2ad8ffSpec`, instruction) — oid `2ad8ff62-d090-4835-9274-3b755ba0f8e6`
//! 21. `tap` (`W8t02TapSpec`, instruction) — oid `2b3f2e85-5ea4-44d6-86e8-e8ce6d4f98c0`
//! 22. `create_token_2b7c4d` (`W8t02CreateToken2b7c4dSpec`, instruction) — oid `2b7c4dab-e432-4b34-b058-3cec5c0d72df`
//! 23. `amass` (`W8t02AmassSpec`, instruction) — oid `2bade11e-04e0-42a2-8861-9257c99a7c08`
//! 24. `lose_life_2c0de9` (`W8t02LoseLife2c0de9Spec`, instruction) — oid `2c0de95f-4269-439c-a1bc-faa11348b185`
//! 25. `transform` (`W8t02TransformSpec`, instruction) — oid `2c306e87-e3c8-4066-9be5-570e2f2d6bad`
//! 26. `damage_2c75b8` (`W8t02Damage2c75b8Spec`, instruction) — oid `2c75b870-263b-41ab-9ece-6e3845bc3d8d`
//! 27. `create_token_batch` (`W8t02CreateTokenBatchSpec`, instruction) — oid `2db23ceb-448b-45d6-a931-d72e8ccdb541`
//! 28. `choose_cards_apnap` (`W8t02ChooseCardsApnapSpec`, instruction) — oid `2e3ee458-fa3f-4452-ab95-5a7fb5a0483b`
//! 29. `place_counters_2ed0c6` (`W8t02PlaceCounters2ed0c6Spec`, instruction) — oid `2ed0c6fc-b8b4-47da-a04b-1d995bdeecb0`
//! 30. `choose_cards_apnap_301d1d` (`W8t02ChooseCardsApnap301d1dSpec`, instruction) — oid `301d1d8e-d3fc-4010-8b29-4724fa0b31cd`
//! 31. `choose_cards_apnap_317ab0` (`W8t02ChooseCardsApnap317ab0Spec`, instruction) — oid `317ab0b3-1163-4893-a881-4c397feb213d`
//! 32. `scry` (`W8t02ScrySpec`, instruction) — oid `31851cb6-0caf-4575-aa5e-41aeadccafc1`
//! 33. `offer_optional_effect` (`W8t02OfferOptionalEffectSpec`, instruction) — oid `31d572b8-2c5e-4819-b2a6-e7ef90872d9e`
//! 34. `create_token_327026` (`W8t02CreateToken327026Spec`, instruction) — oid `3270265f-fa9f-4ef0-a1a3-a68fc2349bf1`
//! 35. `damage_each_opponent` (`W8t02DamageEachOpponentSpec`, instruction) — oid `32c14d7f-fdaa-4340-af94-1f10bf064f51`
//! 36. `place_counters_on_set` (`W8t02PlaceCountersOnSetSpec`, instruction) — oid `32de1b70-f993-4423-b0ef-0762c2b4d1b1`
//! 37. `lose_life_33f29f` (`W8t02LoseLife33f29fSpec`, instruction) — oid `33f29fcb-c9ea-4d81-afa2-5c9575b4d58e`
//! 38. `life_34242c` (`W8t02Life34242cSpec`, instruction) — oid `34242c44-a987-412c-9652-5242b9b5200c`
//! 39. `copy_stack_item` (`W8t02CopyStackItemSpec`, instruction) — oid `34da0b06-565f-4964-b8bc-dd106278e086`
//! 40. `bounce` (`W8t02BounceSpec`, instruction) — oid `35426427-4268-4c8f-9fe1-270f2ce43d97`
//! 41. `place_counters_35453c` (`W8t02PlaceCounters35453cSpec`, instruction) — oid `35453c9e-e1ae-4fe9-926d-75724deb0555`
//! 42. `create_token_35807c` (`W8t02CreateToken35807cSpec`, instruction) — oid `35807c14-4647-482f-9ba1-6d640fd5e8d8`
//! 43. `resolve_stack_counter_followup` (`W8t02ResolveStackCounterFollowupSpec`, instruction) — oid `35e2f82e-7ca3-4a92-9134-b7999eef5337`
//! 44. `create_token_36a9de` (`W8t02CreateToken36a9deSpec`, instruction) — oid `36a9de4c-8073-475d-8679-e50844eef09e`
//! 45. `apply_if_public_condition` (`W8t02ApplyIfPublicConditionSpec`, instruction) — oid `3708eaae-9306-46b2-ae41-7ce6c50be3c7`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_02;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` / ability lowering dispatch when `ctx.schema_version >= 6`,
//!    route each spec above to `super::w8_bulk_sing_02::parse_<slug>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_02_SCHEMA_VERSION: u16 = 6;

const K01_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "followup", "maximum_targets", "op"];
const K02_EXACT_KEYS: &[&str] = &["chosen_color_target_grants_version", "op", "options", "player", "prompt", "then_by_choice"];
const K03_EXACT_KEYS: &[&str] = &["op"];
const K04_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K05_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K06_EXACT_KEYS: &[&str] = &["amount", "committed_excess_power_and_trample_version", "op", "source", "target"];
const K07_EXACT_KEYS: &[&str] = &["gy_free_spell_cast_exile_x_payment_version", "op", "player", "reflexive_program", "schema_version"];
const K08_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K09_EXACT_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const K10_EXACT_KEYS: &[&str] = &["counter_if_shares_color_with_controlled_creature_version", "op", "stack"];
const K11_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K12_EXACT_KEYS: &[&str] = &["count", "destination", "enters_tapped_override", "op", "reveal", "schema_version", "selector", "shared_land_type", "shuffle_after", "shuffle_before_placement", "zone"];
const K13_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K14_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K15_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source", "use_paid_library_top_exile_mana_value"];
const K16_EXACT_KEYS: &[&str] = &["counter_if_mana_value_equals_announced_x", "op", "stack"];
const K17_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K18_EXACT_KEYS: &[&str] = &["combat_keyword_share_version", "op", "options", "player", "prompt", "then_by_choice"];
const K19_EXACT_KEYS: &[&str] = &["op", "regeneration_prohibited", "set", "source"];
const K20_EXACT_KEYS: &[&str] = &["amount", "op", "players"];
const K21_EXACT_KEYS: &[&str] = &["card", "op"];
const K22_EXACT_KEYS: &[&str] = &["cast_x_created_tokens_sweep", "characteristics", "controller", "name", "op", "quantity"];
const K23_EXACT_KEYS: &[&str] = &["amount", "cast_amass_version", "op", "subtype"];
const K24_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K25_EXACT_KEYS: &[&str] = &["op", "subtype", "subtype_transform_version"];
const K26_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K27_EXACT_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K28_EXACT_KEYS: &[&str] = &["actor", "count", "creature_planeswalker_discard_fallback", "op", "players", "predicate", "prompt", "then", "zone"];
const K29_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K30_EXACT_KEYS: &[&str] = &["actor", "count", "op", "ordered_opponent_creature_sacrifice", "players", "predicate", "prompt", "then", "zone"];
const K31_EXACT_KEYS: &[&str] = &["defender", "defender_clash", "op", "player"];
const K32_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K33_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K34_EXACT_KEYS: &[&str] = &["characteristics", "controlled_creature_counter_token_version", "controller", "name", "op", "quantity"];
const K35_EXACT_KEYS: &[&str] = &["cast_spell_color_damage_version", "op", "source"];
const K36_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "set", "source", "source_death_named_counters"];
const K37_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K38_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K39_EXACT_KEYS: &[&str] = &["fixed_copy_count", "op", "retain_targets_only", "stack"];
const K40_EXACT_KEYS: &[&str] = &["card", "op"];
const K41_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K42_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K43_EXACT_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K44_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K45_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, spec_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_02_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{spec_id}` requires schema_version >= {MIN_W8_BULK_SING_02_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_non_empty_str(value: &str, field: &str, spec_id: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "`{spec_id}` field `{field}` must be a non-empty string"
        )));
    }
    Ok(())
}

fn require_non_empty_field_str(map: &Map<String, Value>, field: &str, spec_id: &str) -> LoweringResult<()> {
    match map.get(field).and_then(Value::as_str) {
        Some(val) if !val.trim().is_empty() => Ok(()),
        other => Err(LoweringError::native(format!(
            "`{spec_id}` field `{field}` must be a non-empty string, got {other:?}"
        ))),
    }
}

fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    match map.get("op").and_then(Value::as_str) {
        Some(actual) if actual == expected_op => Ok(()),
        other => Err(LoweringError::native(format!(
            "expected opcode `{expected_op}`, got {other:?}"
        ))),
    }
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(value: &Value, spec_id: &str) -> LoweringResult<T> {
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{spec_id}` payload: {err}")))
}
// ---------------------------------------------------------------------------
// 1. exile_permanent_targets (instruction, oracle_id=2002dd67-2347-4869-98de-299074206684)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ExilePermanentTargetsSpecFollowup {
    pub schema_version: u64,
    pub token: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ExilePermanentTargetsSpecMaximumTargets {
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ExilePermanentTargetsSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub followup: W8t02ExilePermanentTargetsSpecFollowup,
    pub maximum_targets: W8t02ExilePermanentTargetsSpecMaximumTargets,
    pub op: String,
}

pub fn parse_exile_permanent_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ExilePermanentTargetsSpec> {
    const SPEC_ID: &str = "exile_permanent_targets";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "exile_permanent_targets")?;
    if !has_exact_keys(map, K01_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K01_EXACT_KEYS:?}")));
    }
    let spec: W8t02ExilePermanentTargetsSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.cards, "cards", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. choose_option (instruction, oracle_id=20053847-6623-493c-8cdb-a69cda3b1577)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseOptionSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseOptionSpecThenByChoice {
    #[serde(rename = "B")]
    pub b: Vec<Value>,
    #[serde(rename = "G")]
    pub g: Vec<Value>,
    #[serde(rename = "R")]
    pub r: Vec<Value>,
    #[serde(rename = "U")]
    pub u: Vec<Value>,
    #[serde(rename = "W")]
    pub w: Vec<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseOptionSpec {
    pub chosen_color_target_grants_version: u64,
    pub op: String,
    pub options: Vec<W8t02ChooseOptionSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: W8t02ChooseOptionSpecThenByChoice,
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ChooseOptionSpec> {
    const SPEC_ID: &str = "choose_option";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "choose_option")?;
    if !has_exact_keys(map, K02_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K02_EXACT_KEYS:?}")));
    }
    let spec: W8t02ChooseOptionSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    require_non_empty_str(&spec.prompt, "prompt", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. end_combat (instruction, oracle_id=201269a1-8f11-485a-a9be-6447b189b4df)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02EndCombatSpec {
    pub op: String,
}

pub fn parse_end_combat_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02EndCombatSpec> {
    const SPEC_ID: &str = "end_combat";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "end_combat")?;
    if !has_exact_keys(map, K03_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K03_EXACT_KEYS:?}")));
    }
    let spec: W8t02EndCombatSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. linked_exile_return (instruction, oracle_id=20a1671d-e8a4-4cf1-87a7-f2f6319f4b9e)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LinkedExileReturnSpecSpec {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<Value>,
    pub schema_version: u64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: W8t02LinkedExileReturnSpecSpec,
}

pub fn parse_linked_exile_return_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LinkedExileReturnSpec> {
    const SPEC_ID: &str = "linked_exile_return";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "linked_exile_return")?;
    if !has_exact_keys(map, K04_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K04_EXACT_KEYS:?}")));
    }
    let spec: W8t02LinkedExileReturnSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.binding_id, "binding_id", SPEC_ID)?;
    require_non_empty_str(&spec.cards, "cards", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.phase, "phase", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. life (instruction, oracle_id=20d69989-7250-40c7-a064-8ed78ccbe556)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LifeSpecDelta {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: u64,
    pub history_fact: String,
    pub kind: String,
    pub origin: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LifeSpec {
    pub delta: W8t02LifeSpecDelta,
    pub op: String,
    pub player: String,
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LifeSpec> {
    const SPEC_ID: &str = "life";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "life")?;
    if !has_exact_keys(map, K05_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K05_EXACT_KEYS:?}")));
    }
    let spec: W8t02LifeSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. damage (instruction, oracle_id=20d94561-7526-4305-8d2d-7daf62729ff4)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02DamageSpec {
    pub amount: u64,
    pub committed_excess_power_and_trample_version: u64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02DamageSpec> {
    const SPEC_ID: &str = "damage";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "damage")?;
    if !has_exact_keys(map, K06_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K06_EXACT_KEYS:?}")));
    }
    let spec: W8t02DamageSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    require_non_empty_str(&spec.target, "target", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. offer_optional_mana_payment (instruction, oracle_id=210d1077-6e60-4f06-a8a4-10b842979ac5)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02OfferOptionalManaPaymentSpecReflexiveProgram {
    pub effects: Vec<Value>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: u64,
    pub target_schema: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02OfferOptionalManaPaymentSpec {
    pub gy_free_spell_cast_exile_x_payment_version: u64,
    pub op: String,
    pub player: String,
    pub reflexive_program: W8t02OfferOptionalManaPaymentSpecReflexiveProgram,
    pub schema_version: u64,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02OfferOptionalManaPaymentSpec> {
    const SPEC_ID: &str = "offer_optional_mana_payment";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "offer_optional_mana_payment")?;
    if !has_exact_keys(map, K07_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K07_EXACT_KEYS:?}")));
    }
    let spec: W8t02OfferOptionalManaPaymentSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. draw (instruction, oracle_id=22e0e822-c4aa-4ec1-b7e4-0c1c869ef71b)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02DrawSpec {
    pub count: u64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02DrawSpec> {
    const SPEC_ID: &str = "draw";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "draw")?;
    if !has_exact_keys(map, K08_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K08_EXACT_KEYS:?}")));
    }
    let spec: W8t02DrawSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. exile_public_graveyard_targets (instruction, oracle_id=23320d55-80cb-4da3-a53c-8c75abdc8c8f)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ExilePublicGraveyardTargetsSpecFollowup {
    pub outcome: String,
    pub schema_version: u64,
    pub scope: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub followup: W8t02ExilePublicGraveyardTargetsSpecFollowup,
    pub maximum_targets: u64,
    pub op: String,
}

pub fn parse_exile_public_graveyard_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ExilePublicGraveyardTargetsSpec> {
    const SPEC_ID: &str = "exile_public_graveyard_targets";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "exile_public_graveyard_targets")?;
    if !has_exact_keys(map, K09_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K09_EXACT_KEYS:?}")));
    }
    let spec: W8t02ExilePublicGraveyardTargetsSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.cards, "cards", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. counter_stack_target (instruction, oracle_id=23917517-7561-45b3-b156-77cd2f340466)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CounterStackTargetSpec {
    pub counter_if_shares_color_with_controlled_creature_version: u64,
    pub op: String,
    pub stack: String,
}

pub fn parse_counter_stack_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CounterStackTargetSpec> {
    const SPEC_ID: &str = "counter_stack_target";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "counter_stack_target")?;
    if !has_exact_keys(map, K10_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K10_EXACT_KEYS:?}")));
    }
    let spec: W8t02CounterStackTargetSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.stack, "stack", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 11. exile_permanent_targets_24d194 (instruction, oracle_id=24d194d3-f83a-496b-921a-77c09c68b0e1)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ExilePermanentTargets24d194Spec {
    pub cards: String,
    pub maximum_targets: u64,
    pub op: String,
}

pub fn parse_exile_permanent_targets_24d194_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ExilePermanentTargets24d194Spec> {
    const SPEC_ID: &str = "exile_permanent_targets_24d194";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "exile_permanent_targets")?;
    if !has_exact_keys(map, K11_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K11_EXACT_KEYS:?}")));
    }
    let spec: W8t02ExilePermanentTargets24d194Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.cards, "cards", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 12. search (instruction, oracle_id=2549bc57-9ffb-4053-9f10-f2a5f792b845)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02SearchSpecCount {
    pub maximum: u64,
    pub minimum: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02SearchSpecSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02SearchSpec {
    pub count: W8t02SearchSpecCount,
    pub destination: String,
    pub enters_tapped_override: bool,
    pub op: String,
    pub reveal: bool,
    pub schema_version: u64,
    pub selector: W8t02SearchSpecSelector,
    pub shared_land_type: bool,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02SearchSpec> {
    const SPEC_ID: &str = "search";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "search")?;
    if !has_exact_keys(map, K12_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K12_EXACT_KEYS:?}")));
    }
    let spec: W8t02SearchSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.destination, "destination", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.zone, "zone", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 13. create_token (instruction, oracle_id=25dce517-ac0a-4577-89ed-04296c7c4069)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateTokenSpecCharacteristics {
    pub ability_fragments: Vec<Value>,
    pub colors: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateTokenSpec {
    pub characteristics: W8t02CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u64,
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CreateTokenSpec> {
    const SPEC_ID: &str = "create_token";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "create_token")?;
    if !has_exact_keys(map, K13_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K13_EXACT_KEYS:?}")));
    }
    let spec: W8t02CreateTokenSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.controller, "controller", SPEC_ID)?;
    require_non_empty_str(&spec.name, "name", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 14. lose_life (instruction, oracle_id=283e7a23-ae25-48d1-abb5-cd021f66cc29)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LoseLifeSpec {
    pub amount: u64,
    pub op: String,
    pub player: String,
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LoseLifeSpec> {
    const SPEC_ID: &str = "lose_life";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "lose_life")?;
    if !has_exact_keys(map, K14_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K14_EXACT_KEYS:?}")));
    }
    let spec: W8t02LoseLifeSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 15. place_counters (instruction, oracle_id=28b1ed69-784c-4642-86c7-104792d5afc2)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02PlaceCountersSpec {
    pub amount: String,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub use_paid_library_top_exile_mana_value: bool,
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02PlaceCountersSpec> {
    const SPEC_ID: &str = "place_counters";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "place_counters")?;
    if !has_exact_keys(map, K15_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K15_EXACT_KEYS:?}")));
    }
    let spec: W8t02PlaceCountersSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.amount, "amount", SPEC_ID)?;
    require_non_empty_str(&spec.card, "card", SPEC_ID)?;
    require_non_empty_str(&spec.counter, "counter", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 16. counter_stack_target_2912d9 (instruction, oracle_id=2912d93d-ed51-41ef-b64f-3cb6581c09e5)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CounterStackTarget2912d9SpecCounterIfManaValueEqual {
    pub coefficient: u64,
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CounterStackTarget2912d9Spec {
    pub counter_if_mana_value_equals_announced_x: W8t02CounterStackTarget2912d9SpecCounterIfManaValueEqual,
    pub op: String,
    pub stack: String,
}

pub fn parse_counter_stack_target_2912d9_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CounterStackTarget2912d9Spec> {
    const SPEC_ID: &str = "counter_stack_target_2912d9";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "counter_stack_target")?;
    if !has_exact_keys(map, K16_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K16_EXACT_KEYS:?}")));
    }
    let spec: W8t02CounterStackTarget2912d9Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.stack, "stack", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 17. linked_exile_return_29b537 (instruction, oracle_id=29b537f5-4d9f-40ed-b38b-e8faa2b5af7d)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LinkedExileReturn29b537SpecSpec {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<Value>,
    pub schema_version: u64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LinkedExileReturn29b537Spec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: W8t02LinkedExileReturn29b537SpecSpec,
}

pub fn parse_linked_exile_return_29b537_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LinkedExileReturn29b537Spec> {
    const SPEC_ID: &str = "linked_exile_return_29b537";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "linked_exile_return")?;
    if !has_exact_keys(map, K17_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K17_EXACT_KEYS:?}")));
    }
    let spec: W8t02LinkedExileReturn29b537Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.binding_id, "binding_id", SPEC_ID)?;
    require_non_empty_str(&spec.cards, "cards", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.phase, "phase", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 18. choose_option_29e07d (instruction, oracle_id=29e07d57-0f05-441c-844f-cf1d71102b2d)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseOption29e07dSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseOption29e07dSpec {
    pub combat_keyword_share_version: u64,
    pub op: String,
    pub options: Vec<W8t02ChooseOption29e07dSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: Value,
}

pub fn parse_choose_option_29e07d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ChooseOption29e07dSpec> {
    const SPEC_ID: &str = "choose_option_29e07d";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "choose_option")?;
    if !has_exact_keys(map, K18_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K18_EXACT_KEYS:?}")));
    }
    let spec: W8t02ChooseOption29e07dSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    require_non_empty_str(&spec.prompt, "prompt", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 19. destroy_all (instruction, oracle_id=2a4bf27f-cf53-4a10-b909-be2ca696649d)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02DestroyAllSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: Value,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02DestroyAllSpec {
    pub op: String,
    pub regeneration_prohibited: bool,
    pub set: W8t02DestroyAllSpecSet,
    pub source: String,
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02DestroyAllSpec> {
    const SPEC_ID: &str = "destroy_all";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "destroy_all")?;
    if !has_exact_keys(map, K19_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K19_EXACT_KEYS:?}")));
    }
    let spec: W8t02DestroyAllSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 20. lose_life_2ad8ff (instruction, oracle_id=2ad8ff62-d090-4835-9274-3b755ba0f8e6)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LoseLife2ad8ffSpec {
    pub amount: u64,
    pub op: String,
    pub players: String,
}

pub fn parse_lose_life_2ad8ff_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LoseLife2ad8ffSpec> {
    const SPEC_ID: &str = "lose_life_2ad8ff";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "lose_life")?;
    if !has_exact_keys(map, K20_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K20_EXACT_KEYS:?}")));
    }
    let spec: W8t02LoseLife2ad8ffSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.players, "players", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 21. tap (instruction, oracle_id=2b3f2e85-5ea4-44d6-86e8-e8ce6d4f98c0)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02TapSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_tap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02TapSpec> {
    const SPEC_ID: &str = "tap";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "tap")?;
    if !has_exact_keys(map, K21_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K21_EXACT_KEYS:?}")));
    }
    let spec: W8t02TapSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.card, "card", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 22. create_token_2b7c4d (instruction, oracle_id=2b7c4dab-e432-4b34-b058-3cec5c0d72df)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken2b7c4dSpecCastXCreatedTokensSweep {
    pub minimum: u64,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken2b7c4dSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken2b7c4dSpecQuantity {
    pub coefficient: u64,
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken2b7c4dSpec {
    pub cast_x_created_tokens_sweep: W8t02CreateToken2b7c4dSpecCastXCreatedTokensSweep,
    pub characteristics: W8t02CreateToken2b7c4dSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: W8t02CreateToken2b7c4dSpecQuantity,
}

pub fn parse_create_token_2b7c4d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CreateToken2b7c4dSpec> {
    const SPEC_ID: &str = "create_token_2b7c4d";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "create_token")?;
    if !has_exact_keys(map, K22_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K22_EXACT_KEYS:?}")));
    }
    let spec: W8t02CreateToken2b7c4dSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.controller, "controller", SPEC_ID)?;
    require_non_empty_str(&spec.name, "name", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 23. amass (instruction, oracle_id=2bade11e-04e0-42a2-8861-9257c99a7c08)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02AmassSpecAmount {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: u64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02AmassSpec {
    pub amount: W8t02AmassSpecAmount,
    pub cast_amass_version: u64,
    pub op: String,
    pub subtype: String,
}

pub fn parse_amass_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02AmassSpec> {
    const SPEC_ID: &str = "amass";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "amass")?;
    if !has_exact_keys(map, K23_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K23_EXACT_KEYS:?}")));
    }
    let spec: W8t02AmassSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.subtype, "subtype", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 24. lose_life_2c0de9 (instruction, oracle_id=2c0de95f-4269-439c-a1bc-faa11348b185)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LoseLife2c0de9SpecAmount {
    pub coefficient: u64,
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LoseLife2c0de9Spec {
    pub amount: W8t02LoseLife2c0de9SpecAmount,
    pub op: String,
    pub player: String,
}

pub fn parse_lose_life_2c0de9_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LoseLife2c0de9Spec> {
    const SPEC_ID: &str = "lose_life_2c0de9";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "lose_life")?;
    if !has_exact_keys(map, K24_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K24_EXACT_KEYS:?}")));
    }
    let spec: W8t02LoseLife2c0de9Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 25. transform (instruction, oracle_id=2c306e87-e3c8-4066-9be5-570e2f2d6bad)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02TransformSpec {
    pub op: String,
    pub subtype: String,
    pub subtype_transform_version: u64,
}

pub fn parse_transform_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02TransformSpec> {
    const SPEC_ID: &str = "transform";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "transform")?;
    if !has_exact_keys(map, K25_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K25_EXACT_KEYS:?}")));
    }
    let spec: W8t02TransformSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.subtype, "subtype", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 26. damage_2c75b8 (instruction, oracle_id=2c75b870-263b-41ab-9ece-6e3845bc3d8d)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02Damage2c75b8Spec {
    pub amount: u64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_2c75b8_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02Damage2c75b8Spec> {
    const SPEC_ID: &str = "damage_2c75b8";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "damage")?;
    if !has_exact_keys(map, K26_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K26_EXACT_KEYS:?}")));
    }
    let spec: W8t02Damage2c75b8Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    require_non_empty_str(&spec.target, "target", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 27. create_token_batch (instruction, oracle_id=2db23ceb-448b-45d6-a931-d72e8ccdb541)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateTokenBatchSpecCopyBatch {
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateTokenBatchSpec {
    pub controller: String,
    pub copy_batch: W8t02CreateTokenBatchSpecCopyBatch,
    pub op: String,
}

pub fn parse_create_token_batch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CreateTokenBatchSpec> {
    const SPEC_ID: &str = "create_token_batch";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "create_token_batch")?;
    if !has_exact_keys(map, K27_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K27_EXACT_KEYS:?}")));
    }
    let spec: W8t02CreateTokenBatchSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.controller, "controller", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 28. choose_cards_apnap (instruction, oracle_id=2e3ee458-fa3f-4452-ab95-5a7fb5a0483b)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseCardsApnapSpec {
    pub actor: String,
    pub count: u64,
    pub creature_planeswalker_discard_fallback: u64,
    pub op: String,
    pub players: String,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ChooseCardsApnapSpec> {
    const SPEC_ID: &str = "choose_cards_apnap";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "choose_cards_apnap")?;
    if !has_exact_keys(map, K28_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K28_EXACT_KEYS:?}")));
    }
    let spec: W8t02ChooseCardsApnapSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.actor, "actor", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.players, "players", SPEC_ID)?;
    require_non_empty_str(&spec.prompt, "prompt", SPEC_ID)?;
    require_non_empty_str(&spec.then, "then", SPEC_ID)?;
    require_non_empty_str(&spec.zone, "zone", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 29. place_counters_2ed0c6 (instruction, oracle_id=2ed0c6fc-b8b4-47da-a04b-1d995bdeecb0)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02PlaceCounters2ed0c6Spec {
    pub amount: u64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_2ed0c6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02PlaceCounters2ed0c6Spec> {
    const SPEC_ID: &str = "place_counters_2ed0c6";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "place_counters")?;
    if !has_exact_keys(map, K29_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K29_EXACT_KEYS:?}")));
    }
    let spec: W8t02PlaceCounters2ed0c6Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.card, "card", SPEC_ID)?;
    require_non_empty_str(&spec.counter, "counter", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 30. choose_cards_apnap_301d1d (instruction, oracle_id=301d1d8e-d3fc-4010-8b29-4724fa0b31cd)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseCardsApnap301d1dSpec {
    pub actor: String,
    pub count: u64,
    pub op: String,
    pub ordered_opponent_creature_sacrifice: u64,
    pub players: String,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_301d1d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ChooseCardsApnap301d1dSpec> {
    const SPEC_ID: &str = "choose_cards_apnap_301d1d";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "choose_cards_apnap")?;
    if !has_exact_keys(map, K30_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K30_EXACT_KEYS:?}")));
    }
    let spec: W8t02ChooseCardsApnap301d1dSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.actor, "actor", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.players, "players", SPEC_ID)?;
    require_non_empty_str(&spec.prompt, "prompt", SPEC_ID)?;
    require_non_empty_str(&spec.then, "then", SPEC_ID)?;
    require_non_empty_str(&spec.zone, "zone", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 31. choose_cards_apnap_317ab0 (instruction, oracle_id=317ab0b3-1163-4893-a881-4c397feb213d)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ChooseCardsApnap317ab0Spec {
    pub defender: String,
    pub defender_clash: u64,
    pub op: String,
    pub player: String,
}

pub fn parse_choose_cards_apnap_317ab0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ChooseCardsApnap317ab0Spec> {
    const SPEC_ID: &str = "choose_cards_apnap_317ab0";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "choose_cards_apnap")?;
    if !has_exact_keys(map, K31_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K31_EXACT_KEYS:?}")));
    }
    let spec: W8t02ChooseCardsApnap317ab0Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.defender, "defender", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 32. scry (instruction, oracle_id=31851cb6-0caf-4575-aa5e-41aeadccafc1)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ScrySpec {
    pub count: u64,
    pub op: String,
    pub player: String,
}

pub fn parse_scry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ScrySpec> {
    const SPEC_ID: &str = "scry";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "scry")?;
    if !has_exact_keys(map, K32_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K32_EXACT_KEYS:?}")));
    }
    let spec: W8t02ScrySpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 33. offer_optional_effect (instruction, oracle_id=31d572b8-2c5e-4819-b2a6-e7ef90872d9e)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02OfferOptionalEffectSpecEffectsItem {
    pub delta: Value,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02OfferOptionalEffectSpec {
    pub effects: Vec<W8t02OfferOptionalEffectSpecEffectsItem>,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02OfferOptionalEffectSpec> {
    const SPEC_ID: &str = "offer_optional_effect";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "offer_optional_effect")?;
    if !has_exact_keys(map, K33_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K33_EXACT_KEYS:?}")));
    }
    let spec: W8t02OfferOptionalEffectSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 34. create_token_327026 (instruction, oracle_id=3270265f-fa9f-4ef0-a1a3-a68fc2349bf1)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken327026SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken327026Spec {
    pub characteristics: W8t02CreateToken327026SpecCharacteristics,
    pub controlled_creature_counter_token_version: u64,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u64,
}

pub fn parse_create_token_327026_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CreateToken327026Spec> {
    const SPEC_ID: &str = "create_token_327026";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "create_token")?;
    if !has_exact_keys(map, K34_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K34_EXACT_KEYS:?}")));
    }
    let spec: W8t02CreateToken327026Spec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.controller, "controller", SPEC_ID)?;
    require_non_empty_str(&spec.name, "name", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 35. damage_each_opponent (instruction, oracle_id=32c14d7f-fdaa-4340-af94-1f10bf064f51)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02DamageEachOpponentSpec {
    pub cast_spell_color_damage_version: u64,
    pub op: String,
    pub source: String,
}

pub fn parse_damage_each_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02DamageEachOpponentSpec> {
    const SPEC_ID: &str = "damage_each_opponent";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "damage_each_opponent")?;
    if !has_exact_keys(map, K35_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K35_EXACT_KEYS:?}")));
    }
    let spec: W8t02DamageEachOpponentSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 36. place_counters_on_set (instruction, oracle_id=32de1b70-f993-4423-b0ef-0762c2b4d1b1)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02PlaceCountersOnSetSpecAmount {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: u64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02PlaceCountersOnSetSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: Value,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02PlaceCountersOnSetSpec {
    pub amount: W8t02PlaceCountersOnSetSpecAmount,
    pub counter: String,
    pub op: String,
    pub set: W8t02PlaceCountersOnSetSpecSet,
    pub source: String,
    pub source_death_named_counters: String,
}

pub fn parse_place_counters_on_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02PlaceCountersOnSetSpec> {
    const SPEC_ID: &str = "place_counters_on_set";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "place_counters_on_set")?;
    if !has_exact_keys(map, K36_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K36_EXACT_KEYS:?}")));
    }
    let spec: W8t02PlaceCountersOnSetSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.counter, "counter", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    require_non_empty_str(&spec.source_death_named_counters, "source_death_named_counters", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 37. lose_life_33f29f (instruction, oracle_id=33f29fcb-c9ea-4d81-afa2-5c9575b4d58e)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LoseLife33f29fSpecAmount {
    pub coefficient: u64,
    pub kind: String,
    pub quantity: Value,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02LoseLife33f29fSpec {
    pub amount: W8t02LoseLife33f29fSpecAmount,
    pub op: String,
    pub player: String,
}

pub fn parse_lose_life_33f29f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02LoseLife33f29fSpec> {
    const SPEC_ID: &str = "lose_life_33f29f";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "lose_life")?;
    if !has_exact_keys(map, K37_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K37_EXACT_KEYS:?}")));
    }
    let spec: W8t02LoseLife33f29fSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 38. life_34242c (instruction, oracle_id=34242c44-a987-412c-9652-5242b9b5200c)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02Life34242cSpec {
    pub delta: u64,
    pub op: String,
    pub player: String,
}

pub fn parse_life_34242c_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02Life34242cSpec> {
    const SPEC_ID: &str = "life_34242c";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "life")?;
    if !has_exact_keys(map, K38_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K38_EXACT_KEYS:?}")));
    }
    let spec: W8t02Life34242cSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 39. copy_stack_item (instruction, oracle_id=34da0b06-565f-4964-b8bc-dd106278e086)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CopyStackItemSpec {
    pub fixed_copy_count: u64,
    pub op: String,
    pub retain_targets_only: bool,
    pub stack: String,
}

pub fn parse_copy_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CopyStackItemSpec> {
    const SPEC_ID: &str = "copy_stack_item";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "copy_stack_item")?;
    if !has_exact_keys(map, K39_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K39_EXACT_KEYS:?}")));
    }
    let spec: W8t02CopyStackItemSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.stack, "stack", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 40. bounce (instruction, oracle_id=35426427-4268-4c8f-9fe1-270f2ce43d97)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02BounceSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_bounce_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02BounceSpec> {
    const SPEC_ID: &str = "bounce";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "bounce")?;
    if !has_exact_keys(map, K40_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K40_EXACT_KEYS:?}")));
    }
    let spec: W8t02BounceSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.card, "card", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 41. place_counters_35453c (instruction, oracle_id=35453c9e-e1ae-4fe9-926d-75724deb0555)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02PlaceCounters35453cSpec {
    pub amount: u64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_35453c_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02PlaceCounters35453cSpec> {
    const SPEC_ID: &str = "place_counters_35453c";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "place_counters")?;
    if !has_exact_keys(map, K41_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K41_EXACT_KEYS:?}")));
    }
    let spec: W8t02PlaceCounters35453cSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.card, "card", SPEC_ID)?;
    require_non_empty_str(&spec.counter, "counter", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.source, "source", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 42. create_token_35807c (instruction, oracle_id=35807c14-4647-482f-9ba1-6d640fd5e8d8)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken35807cSpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken35807cSpecQuantity {
    pub coefficient: u64,
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken35807cSpec {
    pub characteristics: W8t02CreateToken35807cSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: W8t02CreateToken35807cSpecQuantity,
}

pub fn parse_create_token_35807c_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CreateToken35807cSpec> {
    const SPEC_ID: &str = "create_token_35807c";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "create_token")?;
    if !has_exact_keys(map, K42_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K42_EXACT_KEYS:?}")));
    }
    let spec: W8t02CreateToken35807cSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.controller, "controller", SPEC_ID)?;
    require_non_empty_str(&spec.name, "name", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 43. resolve_stack_counter_followup (instruction, oracle_id=35e2f82e-7ca3-4a92-9134-b7999eef5337)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ResolveStackCounterFollowupSpec {
    pub op: String,
    pub schema_version: u64,
    pub stack: String,
}

pub fn parse_resolve_stack_counter_followup_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ResolveStackCounterFollowupSpec> {
    const SPEC_ID: &str = "resolve_stack_counter_followup";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "resolve_stack_counter_followup")?;
    if !has_exact_keys(map, K43_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K43_EXACT_KEYS:?}")));
    }
    let spec: W8t02ResolveStackCounterFollowupSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    require_non_empty_str(&spec.stack, "stack", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 44. create_token_36a9de (instruction, oracle_id=36a9de4c-8073-475d-8679-e50844eef09e)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken36a9deSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02CreateToken36a9deSpec {
    pub characteristics: W8t02CreateToken36a9deSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u64,
}

pub fn parse_create_token_36a9de_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02CreateToken36a9deSpec> {
    const SPEC_ID: &str = "create_token_36a9de";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "create_token")?;
    if !has_exact_keys(map, K44_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K44_EXACT_KEYS:?}")));
    }
    let spec: W8t02CreateToken36a9deSpec = deserialize_strict(node, SPEC_ID)?;
    require_non_empty_str(&spec.controller, "controller", SPEC_ID)?;
    require_non_empty_str(&spec.name, "name", SPEC_ID)?;
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 45. apply_if_public_condition (instruction, oracle_id=3708eaae-9306-46b2-ae41-7ce6c50be3c7)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ApplyIfPublicConditionSpecCondition {
    pub amount: u64,
    pub counter_name: Option<Value>,
    pub fact: String,
    pub fact_parameter: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ApplyIfPublicConditionSpecEffectsItem {
    pub count: u64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub count: u64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct W8t02ApplyIfPublicConditionSpec {
    pub condition: W8t02ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<W8t02ApplyIfPublicConditionSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<W8t02ApplyIfPublicConditionSpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: u64,
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8t02ApplyIfPublicConditionSpec> {
    const SPEC_ID: &str = "apply_if_public_condition";
    require_schema_v6(schema_version, SPEC_ID)?;
    let map = expect_object(node, SPEC_ID)?;
    require_exact_op(map, "apply_if_public_condition")?;
    if !has_exact_keys(map, K45_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{SPEC_ID}` unexpected keys; expected {K45_EXACT_KEYS:?}")));
    }
    let spec: W8t02ApplyIfPublicConditionSpec = deserialize_strict(node, SPEC_ID)?;
    if spec.mechanic_ids.is_empty() { return Err(LoweringError::native(format!("`{SPEC_ID}.mechanic_ids` must not be empty"))); }
    require_non_empty_str(&spec.op, "op", SPEC_ID)?;
    if spec.otherwise_mechanic_ids.is_empty() { return Err(LoweringError::native(format!("`{SPEC_ID}.otherwise_mechanic_ids` must not be empty"))); }
    require_non_empty_str(&spec.player, "player", SPEC_ID)?;
    Ok(spec)
}
#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_group_01_to_06() {
        let n1 = json!(
        {
            "announced_target_count": true,
            "cards": "$targets",
            "followup": {
                "schema_version": 1,
                "token": {
                    "characteristics": {
                        "colors": [
                            "U"
                        ],
                        "keywords": [
                            "Flying"
                        ],
                        "literal_token_name_version": 1,
                        "power": "4",
                        "toughness": "4",
                        "type_line": "Token Creature — Sphinx"
                    },
                    "controller": "$controller",
                    "name": "Sphinx Token",
                    "op": "create_token",
                    "quantity": 1
                }
            },
            "maximum_targets": {
                "kind": "selected_target_count",
                "schema_version": 1
            },
            "op": "exile_permanent_targets"
        }
        );
        let s1 = parse_exile_permanent_targets_spec(6, &n1).expect("exile_permanent_targets");
        assert_eq!(s1.op, "exile_permanent_targets");
        let n2 = json!(
        {
            "chosen_color_target_grants_version": 1,
            "op": "choose_option",
            "options": [
                {
                    "id": "W",
                    "label": "White"
                },
                {
                    "id": "U",
                    "label": "Blue"
                },
                {
                    "id": "B",
                    "label": "Black"
                },
                {
                    "id": "R",
                    "label": "Red"
                },
                {
                    "id": "G",
                    "label": "Green"
                }
            ],
            "player": "$controller",
            "prompt": "Choose a color.",
            "then_by_choice": {
                "B": [
                    {
                        "ability_fragments": [
                            {
                                "kind": "toxic",
                                "value": {
                                    "schema_version": 1,
                                    "value": 1
                                }
                            }
                        ],
                        "card": "$target.0",
                        "exclude_source": false,
                        "keywords": [
                            "Hexproof From Black"
                        ],
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "printed_only": false,
                        "schema_version": 7
                    },
                    {
                        "card": "$target.0",
                        "op": "grant_declaration_restriction_until_end_of_turn",
                        "restriction": {
                            "except_matching": false,
                            "kind": "color",
                            "quality": "B",
                            "schema_version": 3
                        }
                    }
                ],
                "G": [
                    {
                        "ability_fragments": [
                            {
                                "kind": "toxic",
                                "value": {
                                    "schema_version": 1,
                                    "value": 1
                                }
                            }
                        ],
                        "card": "$target.0",
                        "exclude_source": false,
                        "keywords": [
                            "Hexproof From Green"
                        ],
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "printed_only": false,
                        "schema_version": 7
                    },
                    {
                        "card": "$target.0",
                        "op": "grant_declaration_restriction_until_end_of_turn",
                        "restriction": {
                            "except_matching": false,
                            "kind": "color",
                            "quality": "G",
                            "schema_version": 3
                        }
                    }
                ],
                "R": [
                    {
                        "ability_fragments": [
                            {
                                "kind": "toxic",
                                "value": {
                                    "schema_version": 1,
                                    "value": 1
                                }
                            }
                        ],
                        "card": "$target.0",
                        "exclude_source": false,
                        "keywords": [
                            "Hexproof From Red"
                        ],
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "printed_only": false,
                        "schema_version": 7
                    },
                    {
                        "card": "$target.0",
                        "op": "grant_declaration_restriction_until_end_of_turn",
                        "restriction": {
                            "except_matching": false,
                            "kind": "color",
                            "quality": "R",
                            "schema_version": 3
                        }
                    }
                ],
                "U": [
                    {
                        "ability_fragments": [
                            {
                                "kind": "toxic",
                                "value": {
                                    "schema_version": 1,
                                    "value": 1
                                }
                            }
                        ],
                        "card": "$target.0",
                        "exclude_source": false,
                        "keywords": [
                            "Hexproof From Blue"
                        ],
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "printed_only": false,
                        "schema_version": 7
                    },
                    {
                        "card": "$target.0",
                        "op": "grant_declaration_restriction_until_end_of_turn",
                        "restriction": {
                            "except_matching": false,
                            "kind": "color",
                            "quality": "U",
                            "schema_version": 3
                        }
                    }
                ],
                "W": [
                    {
                        "ability_fragments": [
                            {
                                "kind": "toxic",
                                "value": {
                                    "schema_version": 1,
                                    "value": 1
                                }
                            }
                        ],
                        "card": "$target.0",
                        "exclude_source": false,
                        "keywords": [
                            "Hexproof From White"
                        ],
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "printed_only": false,
                        "schema_version": 7
                    },
                    {
                        "card": "$target.0",
                        "op": "grant_declaration_restriction_until_end_of_turn",
                        "restriction": {
                            "except_matching": false,
                            "kind": "color",
                            "quality": "W",
                            "schema_version": 3
                        }
                    }
                ]
            }
        }
        );
        let s2 = parse_choose_option_spec(6, &n2).expect("choose_option");
        assert_eq!(s2.op, "choose_option");
        let n3 = json!(
        {
            "op": "end_combat"
        }
        );
        let s3 = parse_end_combat_spec(6, &n3).expect("end_combat");
        assert_eq!(s3.op, "end_combat");
        let n4 = json!(
        {
            "binding_id": "blink:047c9205ea60aa49d125af26",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 22,
                "tapped": false,
                "timing": "owner_next_end_step"
            }
        }
        );
        let s4 = parse_linked_exile_return_spec(6, &n4).expect("linked_exile_return");
        assert_eq!(s4.op, "linked_exile_return");
        let n5 = json!(
        {
            "delta": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": "damage_received",
                "kind": "scalar_effect_amount",
                "origin": "public_turn_history",
                "schema_version": 1
            },
            "op": "life",
            "player": "$controller"
        }
        );
        let s5 = parse_life_spec(6, &n5).expect("life");
        assert_eq!(s5.op, "life");
        let n6 = json!(
        {
            "amount": 5,
            "committed_excess_power_and_trample_version": 1,
            "op": "damage",
            "source": "$source",
            "target": "$target.0"
        }
        );
        let s6 = parse_damage_spec(6, &n6).expect("damage");
        assert_eq!(s6.op, "damage");
    }

    #[test]
    fn parses_group_07_to_12() {
        let n7 = json!(
        {
            "gy_free_spell_cast_exile_x_payment_version": 1,
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "reflexive_program": {
                "effects": [
                    {
                        "card": "$target.0",
                        "exile_on_graveyard": true,
                        "gy_free_spell_cast_exile": {
                            "bound_kind": "exact_paid_x",
                            "owner_relation": "any",
                            "subtype": null,
                            "targeted": true,
                            "types_any": [
                                "instant",
                                "sorcery"
                            ]
                        },
                        "gy_free_spell_cast_exile_version": 1,
                        "op": "cast_gy_free_spell_exile",
                        "player": "$controller"
                    }
                ],
                "kind": "reflexive_trigger_program",
                "mechanic_ids": [
                    "cr-115-targets",
                    "cr-608-resolving-spells-and-abilities",
                    "cr-614-replacement-effects",
                    "gy-free-spell-cast-exile"
                ],
                "schema_version": 2,
                "target_schema": {
                    "categories": [
                        "card"
                    ],
                    "count": 1,
                    "mana_value_eq": "$context.paid_x",
                    "owner_relation": "any",
                    "types_any": [
                        "instant",
                        "sorcery"
                    ],
                    "zones": [
                        "graveyard"
                    ]
                }
            },
            "schema_version": 4
        }
        );
        let s7 = parse_offer_optional_mana_payment_spec(6, &n7).expect("offer_optional_mana_payment");
        assert_eq!(s7.op, "offer_optional_mana_payment");
        let n8 = json!(
        {
            "count": 1,
            "op": "draw",
            "player": "$controller",
            "private": true
        }
        );
        let s8 = parse_draw_spec(6, &n8).expect("draw");
        assert_eq!(s8.op, "draw");
        let n9 = json!(
        {
            "cards": "$targets",
            "followup": {
                "outcome": "create_one_food",
                "schema_version": 1,
                "scope": "one"
            },
            "maximum_targets": 1,
            "op": "exile_public_graveyard_targets"
        }
        );
        let s9 = parse_exile_public_graveyard_targets_spec(6, &n9).expect("exile_public_graveyard_targets");
        assert_eq!(s9.op, "exile_public_graveyard_targets");
        let n10 = json!(
        {
            "counter_if_shares_color_with_controlled_creature_version": 1,
            "op": "counter_stack_target",
            "stack": "$target.0"
        }
        );
        let s10 = parse_counter_stack_target_spec(6, &n10).expect("counter_stack_target");
        assert_eq!(s10.op, "counter_stack_target");
        let n11 = json!(
        {
            "cards": "$targets",
            "maximum_targets": 2,
            "op": "exile_permanent_targets"
        }
        );
        let s11 = parse_exile_permanent_targets_24d194_spec(6, &n11).expect("exile_permanent_targets_24d194");
        assert_eq!(s11.op, "exile_permanent_targets");
        let n12 = json!(
        {
            "count": {
                "maximum": 2,
                "minimum": 0
            },
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "reveal": false,
            "schema_version": 2,
            "selector": {
                "supertypes": [
                    "basic"
                ],
                "types": [
                    "land"
                ]
            },
            "shared_land_type": true,
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "zone": "library"
        }
        );
        let s12 = parse_search_spec(6, &n12).expect("search");
        assert_eq!(s12.op, "search");
    }

    #[test]
    fn parses_group_13_to_18() {
        let n13 = json!(
        {
            "characteristics": {
                "ability_fragments": [
                    {
                        "kind": "granted_triggered",
                        "value": {
                            "ability_id": "trigger:front:n3:granted:token:1",
                            "event": "creature.dies.self",
                            "label": "When this token dies, you gain 1 life.",
                            "schema_version": 1,
                            "semantic_key": "25dce517-ac0a-4577-89ed-04296c7c4069:trigger:front:n3:granted:token:1"
                        }
                    }
                ],
                "colors": [
                    "B",
                    "G"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Pest"
            },
            "controller": "$controller",
            "name": "Pest Token",
            "op": "create_token",
            "quantity": 1
        }
        );
        let s13 = parse_create_token_spec(6, &n13).expect("create_token");
        assert_eq!(s13.op, "create_token");
        let n14 = json!(
        {
            "amount": 2,
            "op": "lose_life",
            "player": "$controller"
        }
        );
        let s14 = parse_lose_life_spec(6, &n14).expect("lose_life");
        assert_eq!(s14.op, "lose_life");
        let n15 = json!(
        {
            "amount": "$context.paid_library_top_exile_mana_value",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "op": "place_counters",
            "source": "$source",
            "use_paid_library_top_exile_mana_value": true
        }
        );
        let s15 = parse_place_counters_spec(6, &n15).expect("place_counters");
        assert_eq!(s15.op, "place_counters");
        let n16 = json!(
        {
            "counter_if_mana_value_equals_announced_x": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "op": "counter_stack_target",
            "stack": "$target.0"
        }
        );
        let s16 = parse_counter_stack_target_2912d9_spec(6, &n16).expect("counter_stack_target_2912d9");
        assert_eq!(s16.op, "counter_stack_target");
        let n17 = json!(
        {
            "binding_id": "blink:post-return-animalfolk-draw",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "immediate"
            }
        }
        );
        let s17 = parse_linked_exile_return_29b537_spec(6, &n17).expect("linked_exile_return_29b537");
        assert_eq!(s17.op, "linked_exile_return");
        let n18 = json!(
        {
            "combat_keyword_share_version": 3,
            "op": "choose_option",
            "options": [
                {
                    "id": "First Strike",
                    "label": "First Strike"
                },
                {
                    "id": "Vigilance",
                    "label": "Vigilance"
                },
                {
                    "id": "Lifelink",
                    "label": "Lifelink"
                }
            ],
            "player": "$controller",
            "prompt": "Choose an ability for creatures you control.",
            "then_by_choice": {
                "First Strike": [
                    {
                        "keywords": [
                            "First Strike"
                        ],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                            "types_all": [
                                "creature"
                            ],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "toughness": 0
                    }
                ],
                "Lifelink": [
                    {
                        "keywords": [
                            "Lifelink"
                        ],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                            "types_all": [
                                "creature"
                            ],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "toughness": 0
                    }
                ],
                "Vigilance": [
                    {
                        "keywords": [
                            "Vigilance"
                        ],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                            "types_all": [
                                "creature"
                            ],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "toughness": 0
                    }
                ]
            }
        }
        );
        let s18 = parse_choose_option_29e07d_spec(6, &n18).expect("choose_option_29e07d");
        assert_eq!(s18.op, "choose_option");
    }

    #[test]
    fn parses_group_19_to_24() {
        let n19 = json!(
        {
            "op": "destroy_all",
            "regeneration_prohibited": true,
            "set": {
                "controller_relation": "any",
                "exclude_source": false,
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
                    "types_all": [
                        "creature"
                    ],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "target_controller": null
            },
            "source": "$source"
        }
        );
        let s19 = parse_destroy_all_spec(6, &n19).expect("destroy_all");
        assert_eq!(s19.op, "destroy_all");
        let n20 = json!(
        {
            "amount": 2,
            "op": "lose_life",
            "players": "$targets"
        }
        );
        let s20 = parse_lose_life_2ad8ff_spec(6, &n20).expect("lose_life_2ad8ff");
        assert_eq!(s20.op, "lose_life");
        let n21 = json!(
        {
            "card": "$target.0",
            "op": "tap"
        }
        );
        let s21 = parse_tap_spec(6, &n21).expect("tap");
        assert_eq!(s21.op, "tap");
        let n22 = json!(
        {
            "cast_x_created_tokens_sweep": {
                "minimum": 5,
                "schema_version": 1
            },
            "characteristics": {
                "colors": [
                    "W"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Soldier"
            },
            "controller": "$controller",
            "name": "Soldier Token",
            "op": "create_token",
            "quantity": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        }
        );
        let s22 = parse_create_token_2b7c4d_spec(6, &n22).expect("create_token_2b7c4d");
        assert_eq!(s22.op, "create_token");
        let n23 = json!(
        {
            "amount": {
                "binding_id": null,
                "characteristic": "mana_value",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_cast_spell_mana_value",
                "schema_version": 8
            },
            "cast_amass_version": 1,
            "op": "amass",
            "subtype": "Orc"
        }
        );
        let s23 = parse_amass_spec(6, &n23).expect("amass");
        assert_eq!(s23.op, "amass");
        let n24 = json!(
        {
            "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "op": "lose_life",
            "player": "$target.0"
        }
        );
        let s24 = parse_lose_life_2c0de9_spec(6, &n24).expect("lose_life_2c0de9");
        assert_eq!(s24.op, "lose_life");
    }

    #[test]
    fn parses_group_25_to_30() {
        let n25 = json!(
        {
            "op": "transform",
            "subtype": "human",
            "subtype_transform_version": 1
        }
        );
        let s25 = parse_transform_spec(6, &n25).expect("transform");
        assert_eq!(s25.op, "transform");
        let n26 = json!(
        {
            "amount": 4,
            "op": "damage",
            "source": "$source",
            "target": "$target.0"
        }
        );
        let s26 = parse_damage_2c75b8_spec(6, &n26).expect("damage_2c75b8");
        assert_eq!(s26.op, "damage");
        let n27 = json!(
        {
            "controller": "$controller",
            "copy_batch": {
                "kind": "bounded_opposing_copies",
                "schema_version": 9
            },
            "op": "create_token_batch"
        }
        );
        let s27 = parse_create_token_batch_spec(6, &n27).expect("create_token_batch");
        assert_eq!(s27.op, "create_token_batch");
        let n28 = json!(
        {
            "actor": "$controller",
            "count": 1,
            "creature_planeswalker_discard_fallback": 1,
            "op": "choose_cards_apnap",
            "players": "all",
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
                "types_any": [
                    "creature",
                    "planeswalker"
                ],
                "zones": [
                    "battlefield"
                ]
            },
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        }
        );
        let s28 = parse_choose_cards_apnap_spec(6, &n28).expect("choose_cards_apnap");
        assert_eq!(s28.op, "choose_cards_apnap");
        let n29 = json!(
        {
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "point",
            "op": "place_counters",
            "source": "$source"
        }
        );
        let s29 = parse_place_counters_2ed0c6_spec(6, &n29).expect("place_counters_2ed0c6");
        assert_eq!(s29.op, "place_counters");
        let n30 = json!(
        {
            "actor": "$controller",
            "count": 3,
            "op": "choose_cards_apnap",
            "ordered_opponent_creature_sacrifice": 1,
            "players": "opponents",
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
                "types_all": [
                    "creature"
                ],
                "types_any": [],
                "zones": [
                    "battlefield"
                ]
            },
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        }
        );
        let s30 = parse_choose_cards_apnap_301d1d_spec(6, &n30).expect("choose_cards_apnap_301d1d");
        assert_eq!(s30.op, "choose_cards_apnap");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = json!(
        {
            "defender": "$context.defending_player",
            "defender_clash": 1,
            "op": "choose_cards_apnap",
            "player": "$controller"
        }
        );
        let s31 = parse_choose_cards_apnap_317ab0_spec(6, &n31).expect("choose_cards_apnap_317ab0");
        assert_eq!(s31.op, "choose_cards_apnap");
        let n32 = json!(
        {
            "count": 1,
            "op": "scry",
            "player": "$controller"
        }
        );
        let s32 = parse_scry_spec(6, &n32).expect("scry");
        assert_eq!(s32.op, "scry");
        let n33 = json!(
        {
            "effects": [
                {
                    "delta": {
                        "binding_id": null,
                        "characteristic": "mana_value",
                        "coefficient": 1,
                        "history_fact": null,
                        "kind": "scalar_effect_amount",
                        "origin": "committed_cast_spell_mana_value",
                        "schema_version": 8
                    },
                    "op": "life",
                    "player": "$controller"
                }
            ],
            "op": "offer_optional_effect",
            "player": "$controller"
        }
        );
        let s33 = parse_offer_optional_effect_spec(6, &n33).expect("offer_optional_effect");
        assert_eq!(s33.op, "offer_optional_effect");
        let n34 = json!(
        {
            "characteristics": {
                "colors": [
                    "G"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Insect"
            },
            "controlled_creature_counter_token_version": 1,
            "controller": "$controller",
            "name": "Insect Token",
            "op": "create_token",
            "quantity": 1
        }
        );
        let s34 = parse_create_token_327026_spec(6, &n34).expect("create_token_327026");
        assert_eq!(s34.op, "create_token");
        let n35 = json!(
        {
            "cast_spell_color_damage_version": 1,
            "op": "damage_each_opponent",
            "source": "$source"
        }
        );
        let s35 = parse_damage_each_opponent_spec(6, &n35).expect("damage_each_opponent");
        assert_eq!(s35.op, "damage_each_opponent");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = json!(
        {
            "amount": {
                "binding_id": null,
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 1
            },
            "counter": "+1/+1",
            "op": "place_counters_on_set",
            "set": {
                "controller_relation": "actor",
                "exclude_source": false,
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
                    "types_all": [
                        "creature"
                    ],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "target_controller": null
            },
            "source": "$source",
            "source_death_named_counters": "Gruff Triplets"
        }
        );
        let s36 = parse_place_counters_on_set_spec(6, &n36).expect("place_counters_on_set");
        assert_eq!(s36.op, "place_counters_on_set");
        let n37 = json!(
        {
            "amount": {
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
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
                        "types_all": [
                            "creature"
                        ],
                        "types_any": [],
                        "zones": [
                            "graveyard"
                        ]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 1
            },
            "op": "lose_life",
            "player": "$context.target"
        }
        );
        let s37 = parse_lose_life_33f29f_spec(6, &n37).expect("lose_life_33f29f");
        assert_eq!(s37.op, "lose_life");
        let n38 = json!(
        {
            "delta": 2,
            "op": "life",
            "player": "$controller"
        }
        );
        let s38 = parse_life_34242c_spec(6, &n38).expect("life_34242c");
        assert_eq!(s38.op, "life");
        let n39 = json!(
        {
            "fixed_copy_count": 3,
            "op": "copy_stack_item",
            "retain_targets_only": true,
            "stack": "$target.0"
        }
        );
        let s39 = parse_copy_stack_item_spec(6, &n39).expect("copy_stack_item");
        assert_eq!(s39.op, "copy_stack_item");
        let n40 = json!(
        {
            "card": "$event.permanent_object",
            "op": "bounce"
        }
        );
        let s40 = parse_bounce_spec(6, &n40).expect("bounce");
        assert_eq!(s40.op, "bounce");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = json!(
        {
            "amount": 1,
            "card": "$target.0",
            "counter": "+1/+2",
            "op": "place_counters",
            "source": "$source"
        }
        );
        let s41 = parse_place_counters_35453c_spec(6, &n41).expect("place_counters_35453c");
        assert_eq!(s41.op, "place_counters");
        let n42 = json!(
        {
            "characteristics": {
                "colors": [
                    "R"
                ],
                "keywords": [
                    "Trample",
                    "Haste"
                ],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature — Human Knight"
            },
            "controller": "$controller",
            "name": "Human Knight Token",
            "op": "create_token",
            "quantity": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        }
        );
        let s42 = parse_create_token_35807c_spec(6, &n42).expect("create_token_35807c");
        assert_eq!(s42.op, "create_token");
        let n43 = json!(
        {
            "op": "resolve_stack_counter_followup",
            "schema_version": 8,
            "stack": "$target.0"
        }
        );
        let s43 = parse_resolve_stack_counter_followup_spec(6, &n43).expect("resolve_stack_counter_followup");
        assert_eq!(s43.op, "resolve_stack_counter_followup");
        let n44 = json!(
        {
            "characteristics": {
                "colors": [
                    "W",
                    "G"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Citizen"
            },
            "controller": "$controller",
            "name": "Citizen Token",
            "op": "create_token",
            "quantity": 1
        }
        );
        let s44 = parse_create_token_36a9de_spec(6, &n44).expect("create_token_36a9de");
        assert_eq!(s44.op, "create_token");
        let n45 = json!(
        {
            "condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "controller_lands_entered_this_turn",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "effects": [
                {
                    "count": 3,
                    "op": "draw",
                    "player": "$controller",
                    "private": true
                }
            ],
            "mechanic_ids": [
                "cr-121-drawing-a-card"
            ],
            "op": "apply_if_public_condition",
            "otherwise_effects": [
                {
                    "count": 2,
                    "op": "draw",
                    "player": "$controller",
                    "private": true
                }
            ],
            "otherwise_mechanic_ids": [
                "cr-121-drawing-a-card"
            ],
            "player": "$controller",
            "prefix_mechanic_ids": [],
            "schema_version": 3
        }
        );
        let s45 = parse_apply_if_public_condition_spec(6, &n45).expect("apply_if_public_condition");
        assert_eq!(s45.op, "apply_if_public_condition");
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let n = json!({"announced_target_count": true, "cards": "$targets", "followup": {"schema_version": 1, "token": {"characteristics": {"colors": ["U"], "keywords": ["Flying"], "literal_token_name_version": 1, "power": "4", "toughness": "4", "type_line": "Token Creature — Sphinx"}, "controller": "$controller", "name": "Sphinx Token", "op": "create_token", "quantity": 1}}, "maximum_targets": {"kind": "selected_target_count", "schema_version": 1}, "op": "exile_permanent_targets"});
        assert!(parse_exile_permanent_targets_spec(5, &n).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let n = json!({"__unexpected_extra_field__": true, "announced_target_count": true, "cards": "$targets", "followup": {"schema_version": 1, "token": {"characteristics": {"colors": ["U"], "keywords": ["Flying"], "literal_token_name_version": 1, "power": "4", "toughness": "4", "type_line": "Token Creature — Sphinx"}, "controller": "$controller", "name": "Sphinx Token", "op": "create_token", "quantity": 1}}, "maximum_targets": {"kind": "selected_target_count", "schema_version": 1}, "op": "exile_permanent_targets"});
        assert!(parse_exile_permanent_targets_spec(6, &n).is_err());
    }
}
