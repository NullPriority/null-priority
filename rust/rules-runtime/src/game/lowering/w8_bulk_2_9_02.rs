//! W8_HOOKLIST:
//! Additive Wave 8T MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards (NOT `p2_*`, NOT `card_level_only`)
//! mined from `np_project_v6_wave7_final/results.jsonl` with `oracle_id` starting
//! with hex `3`, `4`, or `5` (15 each), joined against `corpus_enriched_jsonl`.
//!
//! Covered structural entries (45 distinct cards, zero card-name dispatch):
//!  1. `create_token_01` (hex `3`, op `create_token`, event `activate`, zone `battlefield`, findings=6)
//!  2. `remove_counters_02` (hex `3`, op `remove_counters`, event `characteristics.evaluate`, zone `battlefield`, findings=5)
//!  3. `untap_03` (hex `3`, op `untap`, event `activate`, zone `battlefield`, findings=5)
//!  4. `search_04` (hex `3`, op `search`, event `activate`, zone `battlefield`, findings=5)
//!  5. `attach_05` (hex `3`, op `attach`, event `activate`, zone `battlefield`, findings=5)
//!  6. `draw_06` (hex `3`, op `draw`, event `activate`, zone `battlefield`, findings=5)
//!  7. `damage_07` (hex `3`, op `damage`, event `activate`, zone `battlefield`, findings=5)
//!  8. `place_counters_on_set_08` (hex `3`, op `place_counters_on_set`, event `activate`, zone `battlefield`, findings=4)
//!  9. `place_counters_09` (hex `3`, op `place_counters`, event `activate`, zone `battlefield`, findings=4)
//! 10. `combat_block_self_counter_prohibition_v1_10` (hex `3`, op `combat.block.self-counter-prohibition.v1`, event `continuous`, zone `battlefield`, findings=4)
//! 11. `station_11` (hex `3`, op `station`, event `activate`, zone `battlefield`, findings=4)
//! 12. `fixed_self_counter_keyword_action_12` (hex `3`, op `fixed_self_counter_keyword_action`, event `continuous`, zone `battlefield`, findings=4)
//! 13. `grant_keyword_until_end_of_turn_13` (hex `3`, op `grant_keyword_until_end_of_turn`, event `activate`, zone `battlefield`, findings=4)
//! 14. `apply_source_characteristics_until_end_o_14` (hex `3`, op `apply_source_characteristics_until_end_of_turn`, event `activate`, zone `battlefield`, findings=4)
//! 15. `regenerate_15` (hex `3`, op `regenerate`, event `activate`, zone `battlefield`, findings=4)
//! 16. `attach_16` (hex `4`, op `attach`, event `activate`, zone `battlefield`, findings=6)
//! 17. `create_token_17` (hex `4`, op `create_token`, event `activate`, zone `battlefield`, findings=6)
//! 18. `draw_18` (hex `4`, op `draw`, event `activate`, zone `battlefield`, findings=5)
//! 19. `apply_source_characteristics_until_end_o_19` (hex `4`, op `apply_source_characteristics_until_end_of_turn`, event `activate`, zone `battlefield`, findings=5)
//! 20. `station_20` (hex `4`, op `station`, event `activate`, zone `battlefield`, findings=5)
//! 21. `damage_21` (hex `4`, op `damage`, event `activate`, zone `battlefield`, findings=4)
//! 22. `search_22` (hex `4`, op `search`, event `game.setup`, zone `all`, findings=4)
//! 23. `choose_cards_apnap_23` (hex `4`, op `choose_cards_apnap`, event `activate`, zone `battlefield`, findings=4)
//! 24. `place_counters_24` (hex `4`, op `place_counters`, event `activate`, zone `battlefield`, findings=4)
//! 25. `phase_out_permanent_25` (hex `4`, op `phase_out_permanent`, event `activate`, zone `battlefield`, findings=4)
//! 26. `modify_stats_until_end_of_turn_26` (hex `4`, op `modify_stats_until_end_of_turn`, event `activate`, zone `battlefield`, findings=4)
//! 27. `life_27` (hex `4`, op `life`, event `activate`, zone `battlefield`, findings=4)
//! 28. `exile_permanent_28` (hex `4`, op `exile_permanent`, event `activate`, zone `battlefield`, findings=4)
//! 29. `lose_life_29` (hex `4`, op `lose_life`, event `activate`, zone `battlefield`, findings=4)
//! 30. `grant_keyword_until_end_of_turn_30` (hex `4`, op `grant_keyword_until_end_of_turn`, event `activate`, zone `battlefield`, findings=4)
//! 31. `life_31` (hex `5`, op `life`, event `activate`, zone `battlefield`, findings=6)
//! 32. `station_32` (hex `5`, op `station`, event `activate`, zone `battlefield`, findings=5)
//! 33. `search_33` (hex `5`, op `search`, event `activate`, zone `graveyard`, findings=5)
//! 34. `apply_source_characteristics_until_end_o_34` (hex `5`, op `apply_source_characteristics_until_end_of_turn`, event `activate`, zone `battlefield`, findings=5)
//! 35. `tap_35` (hex `5`, op `tap`, event `activate`, zone `battlefield`, findings=5)
//! 36. `create_token_36` (hex `5`, op `create_token`, event `intrinsic_entry`, zone `all`, findings=5)
//! 37. `place_counters_37` (hex `5`, op `place_counters`, event `activate`, zone `battlefield`, findings=5)
//! 38. `attach_38` (hex `5`, op `attach`, event `activate`, zone `battlefield`, findings=5)
//! 39. `exile_public_graveyard_card_result_39` (hex `5`, op `exile_public_graveyard_card_result`, event `activate`, zone `battlefield`, findings=4)
//! 40. `damage_40` (hex `5`, op `damage`, event `activate`, zone `battlefield`, findings=4)
//! 41. `create_damage_redirection_41` (hex `5`, op `create_damage_redirection`, event `cast.permission`, zone `playable`, findings=4)
//! 42. `destroy_targets_42` (hex `5`, op `destroy_targets`, event `intrinsic_entry`, zone `all`, findings=4)
//! 43. `manifest_card_43` (hex `5`, op `manifest_card`, event `activate`, zone `battlefield`, findings=4)
//! 44. `offer_optional_effect_44` (hex `5`, op `offer_optional_effect`, event `activate`, zone `battlefield`, findings=4)
//! 45. `offer_optional_mana_payment_45` (hex `5`, op `offer_optional_mana_payment`, event `continuous`, zone `battlefield`, findings=4)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    Add `#[allow(dead_code)] pub mod w8_bulk_2_9_02;`
//! 2. `instructions.rs` / `triggers.rs` / `targets.rs` dispatch when `ctx.schema_version >= 6`:
//!    Route each structural `container_op` / handler marker to its matching
//!    `super::w8_bulk_2_9_02::parse_bulk_29_*_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Strict JSON Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_02_SCHEMA_VERSION: u16 = 6;
pub const W8_BULK_2_9_02_CARD_COUNT: usize = 45;

const ENVELOPE_KEYS: &[&str] = &[
    "active_zone",
    "capabilities",
    "effect_ops",
    "event",
    "handler_ids",
    "kind",
    "min_findings",
    "require_deterministic_rollback",
    "template_id",
];

/// Return true if and only if `map` contains the exact key set `expected`.
fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_v6_schema(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_02_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_02_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn ensure_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(obj, expected) {
        return Err(LoweringError::native(format!(
            "{label} has unexpected or missing keys; expected {expected:?}"
        )));
    }
    Ok(obj)
}

fn read_non_empty_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    let raw = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if raw.trim().is_empty() {
        return Err(LoweringError::native(format!("{label}.{key} must not be empty")));
    }
    Ok(raw)
}

fn read_string_vec(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let items = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string array")))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let s = item
            .as_str()
            .ok_or_else(|| LoweringError::native(format!("{label}.{key}[{idx}] must be a string")))?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!("{label}.{key}[{idx}] must not be empty")));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

fn read_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn read_u32_min(map: &Map<String, Value>, key: &str, min: u32, label: &str) -> LoweringResult<u32> {
    let val = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    let narrowed = u32::try_from(val)
        .map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))?;
    if narrowed < min {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be >= {min}, got {narrowed}"
        )));
    }
    Ok(narrowed)
}

// ---------------------------------------------------------------------------
// Shared Strictly-Typed Envelope & Structural Metadata
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk29EnvelopeSpec {
    pub kind: String,
    pub event: String,
    pub active_zone: String,
    pub template_id: String,
    pub capabilities: Vec<String>,
    pub effect_ops: Vec<String>,
    pub handler_ids: Vec<String>,
    pub min_findings: u32,
    pub require_deterministic_rollback: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OraclePrefixBucket {
    Hex3,
    Hex4,
    Hex5,
}

fn parse_envelope_for_kind(
    schema_version: u16,
    value: &Value,
    expected_kind: &str,
    label: &str,
) -> LoweringResult<Bulk29EnvelopeSpec> {
    ensure_v6_schema(schema_version, label)?;
    let map = ensure_exact_object(value, ENVELOPE_KEYS, label)?;
    let kind = read_non_empty_str(map, "kind", label)?;
    if kind != expected_kind {
        return Err(LoweringError::native(format!(
            "{label}.kind expected `{expected_kind}`, got `{kind}`"
        )));
    }
    let event = read_non_empty_str(map, "event", label)?;
    let active_zone = read_non_empty_str(map, "active_zone", label)?;
    let template_id = map
        .get("template_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.template_id must be a string")))?;
    let capabilities = read_string_vec(map, "capabilities", label)?;
    let effect_ops = read_string_vec(map, "effect_ops", label)?;
    let handler_ids = read_string_vec(map, "handler_ids", label)?;
    let min_findings = read_u32_min(map, "min_findings", 1, label)?;
    let require_deterministic_rollback = read_bool(map, "require_deterministic_rollback", label)?;
    if !require_deterministic_rollback {
        return Err(LoweringError::native(format!(
            "{label}.require_deterministic_rollback must be true for reversible execution"
        )));
    }
    Ok(Bulk29EnvelopeSpec {
        kind: kind.to_owned(),
        event: event.to_owned(),
        active_zone: active_zone.to_owned(),
        template_id: template_id.to_owned(),
        capabilities,
        effect_ops,
        handler_ids,
        min_findings,
        require_deterministic_rollback,
    })
}

// ---------------------------------------------------------------------------
// 45 Typed Structural Specs (Zero Card-Name Dispatch)
// ---------------------------------------------------------------------------

/// Structural spec #01 (oracle prefix `3`, op `create_token`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2901CreateTokenSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_01_create_token_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2901CreateTokenSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "create_token_01", "Bulk2901CreateTokenSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2901CreateTokenSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2901CreateTokenSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2901CreateTokenSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "create_token".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "create-fixed-creature-token-v2".to_owned(),
        observed_findings_count: 6,
        corpus_face_count: 1,
        corpus_ability_count: 6,
    })
}

/// Structural spec #02 (oracle prefix `3`, op `remove_counters`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2902RemoveCountersSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_02_remove_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2902RemoveCountersSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "remove_counters_02", "Bulk2902RemoveCountersSpec")?;
    if envelope.event != "characteristics.evaluate" {
        return Err(LoweringError::native(format!("Bulk2902RemoveCountersSpec.event mismatch: expected `characteristics.evaluate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2902RemoveCountersSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2902RemoveCountersSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "remove_counters".to_owned(),
        expected_event: "characteristics.evaluate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "impending-creature-type-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #03 (oracle prefix `3`, op `untap`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2903UntapSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_03_untap_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2903UntapSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "untap_03", "Bulk2903UntapSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2903UntapSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2903UntapSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2903UntapSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "untap".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "untap-retaining-land-animation-next-turn-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #04 (oracle prefix `3`, op `search`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2904SearchSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_04_search_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2904SearchSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "search_04", "Bulk2904SearchSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2904SearchSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2904SearchSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2904SearchSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "search".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-mana-fixed-output-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #05 (oracle prefix `3`, op `attach`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2905AttachSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_05_attach_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2905AttachSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "attach_05", "Bulk2905AttachSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2905AttachSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2905AttachSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2905AttachSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "attach".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-nonmana-equip-activation-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #06 (oracle prefix `3`, op `draw`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2906DrawSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_06_draw_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2906DrawSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "draw_06", "Bulk2906DrawSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2906DrawSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2906DrawSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2906DrawSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "draw".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-effect-clause-sequence-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #07 (oracle prefix `3`, op `damage`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2907DamageSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_07_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2907DamageSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "damage_07", "Bulk2907DamageSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2907DamageSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2907DamageSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2907DamageSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "damage".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #08 (oracle prefix `3`, op `place_counters_on_set`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2908PlaceCountersOnSetSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_08_place_counters_on_set_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2908PlaceCountersOnSetSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "place_counters_on_set_08", "Bulk2908PlaceCountersOnSetSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2908PlaceCountersOnSetSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2908PlaceCountersOnSetSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2908PlaceCountersOnSetSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "place_counters_on_set".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "place-fixed-counter-set-fedb0747089775cc-untargeted-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #09 (oracle prefix `3`, op `place_counters`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2909PlaceCountersSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_09_place_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2909PlaceCountersSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "place_counters_09", "Bulk2909PlaceCountersSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2909PlaceCountersSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2909PlaceCountersSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2909PlaceCountersSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "place_counters".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "place-fixed-counter-target-creature-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #10 (oracle prefix `3`, op `combat.block.self-counter-prohibition.v1`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2910CombatBlockSelfCounterProhibitionV1Spec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_10_combat_block_self_counter_prohibition_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2910CombatBlockSelfCounterProhibitionV1Spec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "combat_block_self_counter_prohibition_v1_10", "Bulk2910CombatBlockSelfCounterProhibitionV1Spec")?;
    if envelope.event != "continuous" {
        return Err(LoweringError::native(format!("Bulk2910CombatBlockSelfCounterProhibitionV1Spec.event mismatch: expected `continuous`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2910CombatBlockSelfCounterProhibitionV1Spec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2910CombatBlockSelfCounterProhibitionV1Spec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "combat.block.self-counter-prohibition.v1".to_owned(),
        expected_event: "continuous".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "printed-keyword-list-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #11 (oracle prefix `3`, op `station`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2911StationSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_11_station_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2911StationSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "station_11", "Bulk2911StationSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2911StationSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2911StationSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2911StationSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "station".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "ordinary-station-activation-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #12 (oracle prefix `3`, op `fixed_self_counter_keyword_action`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2912FixedSelfCounterKeywordActionSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_12_fixed_self_counter_keyword_action_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2912FixedSelfCounterKeywordActionSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "fixed_self_counter_keyword_action_12", "Bulk2912FixedSelfCounterKeywordActionSpec")?;
    if envelope.event != "continuous" {
        return Err(LoweringError::native(format!("Bulk2912FixedSelfCounterKeywordActionSpec.event mismatch: expected `continuous`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2912FixedSelfCounterKeywordActionSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2912FixedSelfCounterKeywordActionSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "fixed_self_counter_keyword_action".to_owned(),
        expected_event: "continuous".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "printed-keyword-list-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #13 (oracle prefix `3`, op `grant_keyword_until_end_of_turn`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2913GrantKeywordUntilEndOfTurnSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_13_grant_keyword_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2913GrantKeywordUntilEndOfTurnSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "grant_keyword_until_end_of_turn_13", "Bulk2913GrantKeywordUntilEndOfTurnSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2913GrantKeywordUntilEndOfTurnSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2913GrantKeywordUntilEndOfTurnSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2913GrantKeywordUntilEndOfTurnSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "grant_keyword_until_end_of_turn".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "floating-shield-sacrifice-chosen-color-protection-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #14 (oracle prefix `3`, op `apply_source_characteristics_until_end_of_turn`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2914ApplySourceCharacteristicsUntilEndOSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_14_apply_source_characteristics_until_end_o_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2914ApplySourceCharacteristicsUntilEndOSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "apply_source_characteristics_until_end_o_14", "Bulk2914ApplySourceCharacteristicsUntilEndOSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2914ApplySourceCharacteristicsUntilEndOSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2914ApplySourceCharacteristicsUntilEndOSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2914ApplySourceCharacteristicsUntilEndOSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "apply_source_characteristics_until_end_of_turn".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-source-characteristic-tap-sequence-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #15 (oracle prefix `3`, op `regenerate`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2915RegenerateSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_15_regenerate_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2915RegenerateSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "regenerate_15", "Bulk2915RegenerateSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2915RegenerateSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2915RegenerateSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2915RegenerateSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex3,
        primary_op: "regenerate".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "regenerate-this-creature-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #16 (oracle prefix `4`, op `attach`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2916AttachSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_16_attach_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2916AttachSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "attach_16", "Bulk2916AttachSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2916AttachSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2916AttachSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2916AttachSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "attach".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "loyalty-optional-attach-creature-counter-v1".to_owned(),
        observed_findings_count: 6,
        corpus_face_count: 1,
        corpus_ability_count: 6,
    })
}

/// Structural spec #17 (oracle prefix `4`, op `create_token`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2917CreateTokenSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_17_create_token_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2917CreateTokenSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "create_token_17", "Bulk2917CreateTokenSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2917CreateTokenSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2917CreateTokenSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2917CreateTokenSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "create_token".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-mana-fixed-output-v1".to_owned(),
        observed_findings_count: 6,
        corpus_face_count: 1,
        corpus_ability_count: 6,
    })
}

/// Structural spec #18 (oracle prefix `4`, op `draw`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2918DrawSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_18_draw_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2918DrawSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "draw_18", "Bulk2918DrawSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2918DrawSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2918DrawSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2918DrawSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "draw".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #19 (oracle prefix `4`, op `apply_source_characteristics_until_end_of_turn`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2919ApplySourceCharacteristicsUntilEndOSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_19_apply_source_characteristics_until_end_o_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2919ApplySourceCharacteristicsUntilEndOSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "apply_source_characteristics_until_end_o_19", "Bulk2919ApplySourceCharacteristicsUntilEndOSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2919ApplySourceCharacteristicsUntilEndOSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2919ApplySourceCharacteristicsUntilEndOSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2919ApplySourceCharacteristicsUntilEndOSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "apply_source_characteristics_until_end_of_turn".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-source-characteristics-until-end-of-turn-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #20 (oracle prefix `4`, op `station`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2920StationSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_20_station_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2920StationSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "station_20", "Bulk2920StationSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2920StationSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2920StationSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2920StationSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "station".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-mana-fixed-output-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #21 (oracle prefix `4`, op `damage`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2921DamageSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_21_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2921DamageSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "damage_21", "Bulk2921DamageSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2921DamageSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2921DamageSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2921DamageSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "damage".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "damage-any-target-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #22 (oracle prefix `4`, op `search`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2922SearchSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_22_search_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2922SearchSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "search_22", "Bulk2922SearchSpec")?;
    if envelope.event != "game.setup" {
        return Err(LoweringError::native(format!("Bulk2922SearchSpec.event mismatch: expected `game.setup`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "all" {
        return Err(LoweringError::native(format!("Bulk2922SearchSpec.active_zone mismatch: expected `all`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2922SearchSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "search".to_owned(),
        expected_event: "game.setup".to_owned(),
        expected_active_zone: "all".to_owned(),
        expected_template_id: "commander-pairing-eligibility-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #23 (oracle prefix `4`, op `choose_cards_apnap`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2923ChooseCardsApnapSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_23_choose_cards_apnap_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2923ChooseCardsApnapSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "choose_cards_apnap_23", "Bulk2923ChooseCardsApnapSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2923ChooseCardsApnapSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2923ChooseCardsApnapSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2923ChooseCardsApnapSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "choose_cards_apnap".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "linked-fading-activation-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #24 (oracle prefix `4`, op `place_counters`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2924PlaceCountersSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_24_place_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2924PlaceCountersSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "place_counters_24", "Bulk2924PlaceCountersSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2924PlaceCountersSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2924PlaceCountersSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2924PlaceCountersSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "place_counters".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #25 (oracle prefix `4`, op `phase_out_permanent`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2925PhaseOutPermanentSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_25_phase_out_permanent_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2925PhaseOutPermanentSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "phase_out_permanent_25", "Bulk2925PhaseOutPermanentSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2925PhaseOutPermanentSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2925PhaseOutPermanentSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2925PhaseOutPermanentSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "phase_out_permanent".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-equipped-creature-phase-out-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #26 (oracle prefix `4`, op `modify_stats_until_end_of_turn`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2926ModifyStatsUntilEndOfTurnSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_26_modify_stats_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2926ModifyStatsUntilEndOfTurnSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "modify_stats_until_end_of_turn_26", "Bulk2926ModifyStatsUntilEndOfTurnSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2926ModifyStatsUntilEndOfTurnSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2926ModifyStatsUntilEndOfTurnSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2926ModifyStatsUntilEndOfTurnSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "modify_stats_until_end_of_turn".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-target-characteristics-until-end-of-turn-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #27 (oracle prefix `4`, op `life`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2927LifeSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_27_life_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2927LifeSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "life_27", "Bulk2927LifeSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2927LifeSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2927LifeSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2927LifeSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "life".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-mana-fixed-output-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #28 (oracle prefix `4`, op `exile_permanent`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2928ExilePermanentSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_28_exile_permanent_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2928ExilePermanentSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "exile_permanent_28", "Bulk2928ExilePermanentSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2928ExilePermanentSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2928ExilePermanentSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2928ExilePermanentSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "exile_permanent".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "exile-source-attachment-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #29 (oracle prefix `4`, op `lose_life`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2929LoseLifeSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_29_lose_life_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2929LoseLifeSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "lose_life_29", "Bulk2929LoseLifeSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2929LoseLifeSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2929LoseLifeSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2929LoseLifeSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "lose_life".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #30 (oracle prefix `4`, op `grant_keyword_until_end_of_turn`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2930GrantKeywordUntilEndOfTurnSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_30_grant_keyword_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2930GrantKeywordUntilEndOfTurnSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "grant_keyword_until_end_of_turn_30", "Bulk2930GrantKeywordUntilEndOfTurnSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2930GrantKeywordUntilEndOfTurnSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2930GrantKeywordUntilEndOfTurnSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2930GrantKeywordUntilEndOfTurnSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex4,
        primary_op: "grant_keyword_until_end_of_turn".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-target-characteristics-until-end-of-turn-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #31 (oracle prefix `5`, op `life`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2931LifeSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_31_life_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2931LifeSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "life_31", "Bulk2931LifeSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2931LifeSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2931LifeSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2931LifeSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "life".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-controller-draw-effect-sequence-v1".to_owned(),
        observed_findings_count: 6,
        corpus_face_count: 1,
        corpus_ability_count: 6,
    })
}

/// Structural spec #32 (oracle prefix `5`, op `station`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2932StationSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_32_station_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2932StationSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "station_32", "Bulk2932StationSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2932StationSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2932StationSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2932StationSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "station".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-mana-fixed-output-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #33 (oracle prefix `5`, op `search`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2933SearchSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_33_search_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2933SearchSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "search_33", "Bulk2933SearchSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2933SearchSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "graveyard" {
        return Err(LoweringError::native(format!("Bulk2933SearchSpec.active_zone mismatch: expected `graveyard`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2933SearchSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "search".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "graveyard".to_owned(),
        expected_template_id: "fixed-library-search-to-battlefield-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #34 (oracle prefix `5`, op `apply_source_characteristics_until_end_of_turn`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2934ApplySourceCharacteristicsUntilEndOSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_34_apply_source_characteristics_until_end_o_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2934ApplySourceCharacteristicsUntilEndOSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "apply_source_characteristics_until_end_o_34", "Bulk2934ApplySourceCharacteristicsUntilEndOSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2934ApplySourceCharacteristicsUntilEndOSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2934ApplySourceCharacteristicsUntilEndOSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2934ApplySourceCharacteristicsUntilEndOSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "apply_source_characteristics_until_end_of_turn".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-effect-clause-sequence-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #35 (oracle prefix `5`, op `tap`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2935TapSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_35_tap_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2935TapSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "tap_35", "Bulk2935TapSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2935TapSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2935TapSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2935TapSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "tap".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #36 (oracle prefix `5`, op `create_token`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2936CreateTokenSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_36_create_token_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2936CreateTokenSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "create_token_36", "Bulk2936CreateTokenSpec")?;
    if envelope.event != "intrinsic_entry" {
        return Err(LoweringError::native(format!("Bulk2936CreateTokenSpec.event mismatch: expected `intrinsic_entry`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "all" {
        return Err(LoweringError::native(format!("Bulk2936CreateTokenSpec.active_zone mismatch: expected `all`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2936CreateTokenSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "create_token".to_owned(),
        expected_event: "intrinsic_entry".to_owned(),
        expected_active_zone: "all".to_owned(),
        expected_template_id: "intrinsic_entry_counter".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #37 (oracle prefix `5`, op `place_counters`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2937PlaceCountersSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_37_place_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2937PlaceCountersSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "place_counters_37", "Bulk2937PlaceCountersSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2937PlaceCountersSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2937PlaceCountersSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2937PlaceCountersSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "place_counters".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "loyalty-counter-untap-land-animation-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #38 (oracle prefix `5`, op `attach`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2938AttachSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_38_attach_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2938AttachSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "attach_38", "Bulk2938AttachSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2938AttachSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2938AttachSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2938AttachSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "attach".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "fixed-mana-reconfigure-attach-v1".to_owned(),
        observed_findings_count: 5,
        corpus_face_count: 1,
        corpus_ability_count: 5,
    })
}

/// Structural spec #39 (oracle prefix `5`, op `exile_public_graveyard_card_result`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2939ExilePublicGraveyardCardResultSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_39_exile_public_graveyard_card_result_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2939ExilePublicGraveyardCardResultSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "exile_public_graveyard_card_result_39", "Bulk2939ExilePublicGraveyardCardResultSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2939ExilePublicGraveyardCardResultSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2939ExilePublicGraveyardCardResultSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2939ExilePublicGraveyardCardResultSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "exile_public_graveyard_card_result".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "exile-target-graveyard-permanent-card-counter-result-v2".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #40 (oracle prefix `5`, op `damage`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2940DamageSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_40_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2940DamageSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "damage_40", "Bulk2940DamageSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2940DamageSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2940DamageSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2940DamageSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "damage".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "damage-any-target-self-creature-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #41 (oracle prefix `5`, op `create_damage_redirection`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2941CreateDamageRedirectionSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_41_create_damage_redirection_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2941CreateDamageRedirectionSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "create_damage_redirection_41", "Bulk2941CreateDamageRedirectionSpec")?;
    if envelope.event != "cast.permission" {
        return Err(LoweringError::native(format!("Bulk2941CreateDamageRedirectionSpec.event mismatch: expected `cast.permission`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "playable" {
        return Err(LoweringError::native(format!("Bulk2941CreateDamageRedirectionSpec.active_zone mismatch: expected `playable`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2941CreateDamageRedirectionSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "create_damage_redirection".to_owned(),
        expected_event: "cast.permission".to_owned(),
        expected_active_zone: "playable".to_owned(),
        expected_template_id: "printed-flash-cast-permission-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #42 (oracle prefix `5`, op `destroy_targets`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2942DestroyTargetsSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_42_destroy_targets_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2942DestroyTargetsSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "destroy_targets_42", "Bulk2942DestroyTargetsSpec")?;
    if envelope.event != "intrinsic_entry" {
        return Err(LoweringError::native(format!("Bulk2942DestroyTargetsSpec.event mismatch: expected `intrinsic_entry`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "all" {
        return Err(LoweringError::native(format!("Bulk2942DestroyTargetsSpec.active_zone mismatch: expected `all`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2942DestroyTargetsSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "destroy_targets".to_owned(),
        expected_event: "intrinsic_entry".to_owned(),
        expected_active_zone: "all".to_owned(),
        expected_template_id: "intrinsic_entry_counter".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #43 (oracle prefix `5`, op `manifest_card`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2943ManifestCardSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_43_manifest_card_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2943ManifestCardSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "manifest_card_43", "Bulk2943ManifestCardSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2943ManifestCardSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2943ManifestCardSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2943ManifestCardSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "manifest_card".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #44 (oracle prefix `5`, op `offer_optional_effect`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2944OfferOptionalEffectSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_44_offer_optional_effect_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2944OfferOptionalEffectSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "offer_optional_effect_44", "Bulk2944OfferOptionalEffectSpec")?;
    if envelope.event != "activate" {
        return Err(LoweringError::native(format!("Bulk2944OfferOptionalEffectSpec.event mismatch: expected `activate`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2944OfferOptionalEffectSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2944OfferOptionalEffectSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "offer_optional_effect".to_owned(),
        expected_event: "activate".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "activated-ability-catalog-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

/// Structural spec #45 (oracle prefix `5`, op `offer_optional_mana_payment`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk2945OfferOptionalManaPaymentSpec {
    pub envelope: Bulk29EnvelopeSpec,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub expected_event: String,
    pub expected_active_zone: String,
    pub expected_template_id: String,
    pub observed_findings_count: u32,
    pub corpus_face_count: u32,
    pub corpus_ability_count: u32,
}

pub fn parse_bulk_29_45_offer_optional_mana_payment_spec(schema_version: u16, value: &Value) -> LoweringResult<Bulk2945OfferOptionalManaPaymentSpec> {
    let envelope = parse_envelope_for_kind(schema_version, value, "offer_optional_mana_payment_45", "Bulk2945OfferOptionalManaPaymentSpec")?;
    if envelope.event != "continuous" {
        return Err(LoweringError::native(format!("Bulk2945OfferOptionalManaPaymentSpec.event mismatch: expected `continuous`, got `{}`", envelope.event)));
    }
    if envelope.active_zone != "battlefield" {
        return Err(LoweringError::native(format!("Bulk2945OfferOptionalManaPaymentSpec.active_zone mismatch: expected `battlefield`, got `{}`", envelope.active_zone)));
    }
    Ok(Bulk2945OfferOptionalManaPaymentSpec {
        envelope,
        prefix_bucket: OraclePrefixBucket::Hex5,
        primary_op: "offer_optional_mana_payment".to_owned(),
        expected_event: "continuous".to_owned(),
        expected_active_zone: "battlefield".to_owned(),
        expected_template_id: "printed-keyword-list-v1".to_owned(),
        observed_findings_count: 4,
        corpus_face_count: 1,
        corpus_ability_count: 4,
    })
}

// ---------------------------------------------------------------------------
// Unified Structural Dispatcher (Dispatches on `kind` Only)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bulk29Descriptor {
    pub index: u16,
    pub kind: String,
    pub prefix_bucket: OraclePrefixBucket,
    pub primary_op: String,
    pub event: String,
    pub active_zone: String,
    pub findings_count: u32,
}

pub fn parse_bulk_29_descriptor(schema_version: u16, value: &Value) -> LoweringResult<Bulk29Descriptor> {
    ensure_v6_schema(schema_version, "Bulk29Descriptor")?;
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("Bulk29Descriptor must be a JSON object"))?;
    let kind = read_non_empty_str(obj, "kind", "Bulk29Descriptor")?;
    match kind {
        "create_token_01" => {
            let spec = parse_bulk_29_01_create_token_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 1,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "remove_counters_02" => {
            let spec = parse_bulk_29_02_remove_counters_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 2,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "untap_03" => {
            let spec = parse_bulk_29_03_untap_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 3,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "search_04" => {
            let spec = parse_bulk_29_04_search_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 4,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "attach_05" => {
            let spec = parse_bulk_29_05_attach_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 5,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "draw_06" => {
            let spec = parse_bulk_29_06_draw_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 6,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "damage_07" => {
            let spec = parse_bulk_29_07_damage_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 7,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "place_counters_on_set_08" => {
            let spec = parse_bulk_29_08_place_counters_on_set_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 8,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "place_counters_09" => {
            let spec = parse_bulk_29_09_place_counters_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 9,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "combat_block_self_counter_prohibition_v1_10" => {
            let spec = parse_bulk_29_10_combat_block_self_counter_prohibition_v1_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 10,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "station_11" => {
            let spec = parse_bulk_29_11_station_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 11,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "fixed_self_counter_keyword_action_12" => {
            let spec = parse_bulk_29_12_fixed_self_counter_keyword_action_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 12,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "grant_keyword_until_end_of_turn_13" => {
            let spec = parse_bulk_29_13_grant_keyword_until_end_of_turn_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 13,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "apply_source_characteristics_until_end_o_14" => {
            let spec = parse_bulk_29_14_apply_source_characteristics_until_end_o_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 14,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "regenerate_15" => {
            let spec = parse_bulk_29_15_regenerate_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 15,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "attach_16" => {
            let spec = parse_bulk_29_16_attach_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 16,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "create_token_17" => {
            let spec = parse_bulk_29_17_create_token_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 17,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "draw_18" => {
            let spec = parse_bulk_29_18_draw_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 18,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "apply_source_characteristics_until_end_o_19" => {
            let spec = parse_bulk_29_19_apply_source_characteristics_until_end_o_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 19,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "station_20" => {
            let spec = parse_bulk_29_20_station_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 20,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "damage_21" => {
            let spec = parse_bulk_29_21_damage_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 21,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "search_22" => {
            let spec = parse_bulk_29_22_search_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 22,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "choose_cards_apnap_23" => {
            let spec = parse_bulk_29_23_choose_cards_apnap_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 23,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "place_counters_24" => {
            let spec = parse_bulk_29_24_place_counters_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 24,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "phase_out_permanent_25" => {
            let spec = parse_bulk_29_25_phase_out_permanent_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 25,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "modify_stats_until_end_of_turn_26" => {
            let spec = parse_bulk_29_26_modify_stats_until_end_of_turn_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 26,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "life_27" => {
            let spec = parse_bulk_29_27_life_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 27,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "exile_permanent_28" => {
            let spec = parse_bulk_29_28_exile_permanent_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 28,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "lose_life_29" => {
            let spec = parse_bulk_29_29_lose_life_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 29,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "grant_keyword_until_end_of_turn_30" => {
            let spec = parse_bulk_29_30_grant_keyword_until_end_of_turn_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 30,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "life_31" => {
            let spec = parse_bulk_29_31_life_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 31,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "station_32" => {
            let spec = parse_bulk_29_32_station_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 32,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "search_33" => {
            let spec = parse_bulk_29_33_search_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 33,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "apply_source_characteristics_until_end_o_34" => {
            let spec = parse_bulk_29_34_apply_source_characteristics_until_end_o_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 34,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "tap_35" => {
            let spec = parse_bulk_29_35_tap_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 35,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "create_token_36" => {
            let spec = parse_bulk_29_36_create_token_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 36,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "place_counters_37" => {
            let spec = parse_bulk_29_37_place_counters_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 37,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "attach_38" => {
            let spec = parse_bulk_29_38_attach_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 38,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "exile_public_graveyard_card_result_39" => {
            let spec = parse_bulk_29_39_exile_public_graveyard_card_result_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 39,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "damage_40" => {
            let spec = parse_bulk_29_40_damage_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 40,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "create_damage_redirection_41" => {
            let spec = parse_bulk_29_41_create_damage_redirection_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 41,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "destroy_targets_42" => {
            let spec = parse_bulk_29_42_destroy_targets_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 42,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "manifest_card_43" => {
            let spec = parse_bulk_29_43_manifest_card_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 43,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "offer_optional_effect_44" => {
            let spec = parse_bulk_29_44_offer_optional_effect_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 44,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        "offer_optional_mana_payment_45" => {
            let spec = parse_bulk_29_45_offer_optional_mana_payment_spec(schema_version, value)?;
            Ok(Bulk29Descriptor {
                index: 45,
                kind: spec.envelope.kind,
                prefix_bucket: spec.prefix_bucket,
                primary_op: spec.primary_op,
                event: spec.expected_event,
                active_zone: spec.expected_active_zone,
                findings_count: spec.observed_findings_count,
            })
        }
        other => Err(LoweringError::native(format!("unknown w8_bulk_2_9_02 kind `{other}`"))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 structural specs & strict guards)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_envelope(
        kind: &str,
        event: &str,
        active_zone: &str,
        template_id: &str,
        min_findings: u32,
    ) -> Value {
        json!({
            "kind": kind,
            "event": event,
            "active_zone": active_zone,
            "template_id": template_id,
            "capabilities": ["native.bulk_2_9"],
            "effect_ops": [kind],
            "handler_ids": ["lowering.w8_bulk_2_9_02"],
            "min_findings": min_findings,
            "require_deterministic_rollback": true
        })
    }

    #[test]
    fn parses_specs_01_to_06() {
        let v01 = sample_envelope("create_token_01", "activate", "battlefield", "create-fixed-creature-token-v2", 6);
        let p01 = parse_bulk_29_01_create_token_spec(6, &v01).expect("spec 01 should parse");
        assert_eq!(p01.observed_findings_count, 6);
        let d01 = parse_bulk_29_descriptor(6, &v01).expect("dispatch 01");
        assert_eq!(d01.index, 1);
        let v02 = sample_envelope("remove_counters_02", "characteristics.evaluate", "battlefield", "impending-creature-type-v1", 5);
        let p02 = parse_bulk_29_02_remove_counters_spec(6, &v02).expect("spec 02 should parse");
        assert_eq!(p02.observed_findings_count, 5);
        let d02 = parse_bulk_29_descriptor(6, &v02).expect("dispatch 02");
        assert_eq!(d02.index, 2);
        let v03 = sample_envelope("untap_03", "activate", "battlefield", "untap-retaining-land-animation-next-turn-v1", 5);
        let p03 = parse_bulk_29_03_untap_spec(6, &v03).expect("spec 03 should parse");
        assert_eq!(p03.observed_findings_count, 5);
        let d03 = parse_bulk_29_descriptor(6, &v03).expect("dispatch 03");
        assert_eq!(d03.index, 3);
        let v04 = sample_envelope("search_04", "activate", "battlefield", "activated-mana-fixed-output-v1", 5);
        let p04 = parse_bulk_29_04_search_spec(6, &v04).expect("spec 04 should parse");
        assert_eq!(p04.observed_findings_count, 5);
        let d04 = parse_bulk_29_descriptor(6, &v04).expect("dispatch 04");
        assert_eq!(d04.index, 4);
        let v05 = sample_envelope("attach_05", "activate", "battlefield", "fixed-nonmana-equip-activation-v1", 5);
        let p05 = parse_bulk_29_05_attach_spec(6, &v05).expect("spec 05 should parse");
        assert_eq!(p05.observed_findings_count, 5);
        let d05 = parse_bulk_29_descriptor(6, &v05).expect("dispatch 05");
        assert_eq!(d05.index, 5);
        let v06 = sample_envelope("draw_06", "activate", "battlefield", "fixed-effect-clause-sequence-v1", 5);
        let p06 = parse_bulk_29_06_draw_spec(6, &v06).expect("spec 06 should parse");
        assert_eq!(p06.observed_findings_count, 5);
        let d06 = parse_bulk_29_descriptor(6, &v06).expect("dispatch 06");
        assert_eq!(d06.index, 6);
    }

    #[test]
    fn parses_specs_07_to_12() {
        let v07 = sample_envelope("damage_07", "activate", "battlefield", "activated-ability-catalog-v1", 5);
        let p07 = parse_bulk_29_07_damage_spec(6, &v07).expect("spec 07 should parse");
        assert_eq!(p07.observed_findings_count, 5);
        let d07 = parse_bulk_29_descriptor(6, &v07).expect("dispatch 07");
        assert_eq!(d07.index, 7);
        let v08 = sample_envelope("place_counters_on_set_08", "activate", "battlefield", "place-fixed-counter-set-fedb0747089775cc-untargeted-v1", 4);
        let p08 = parse_bulk_29_08_place_counters_on_set_spec(6, &v08).expect("spec 08 should parse");
        assert_eq!(p08.observed_findings_count, 4);
        let d08 = parse_bulk_29_descriptor(6, &v08).expect("dispatch 08");
        assert_eq!(d08.index, 8);
        let v09 = sample_envelope("place_counters_09", "activate", "battlefield", "place-fixed-counter-target-creature-v1", 4);
        let p09 = parse_bulk_29_09_place_counters_spec(6, &v09).expect("spec 09 should parse");
        assert_eq!(p09.observed_findings_count, 4);
        let d09 = parse_bulk_29_descriptor(6, &v09).expect("dispatch 09");
        assert_eq!(d09.index, 9);
        let v10 = sample_envelope("combat_block_self_counter_prohibition_v1_10", "continuous", "battlefield", "printed-keyword-list-v1", 4);
        let p10 = parse_bulk_29_10_combat_block_self_counter_prohibition_v1_spec(6, &v10).expect("spec 10 should parse");
        assert_eq!(p10.observed_findings_count, 4);
        let d10 = parse_bulk_29_descriptor(6, &v10).expect("dispatch 10");
        assert_eq!(d10.index, 10);
        let v11 = sample_envelope("station_11", "activate", "battlefield", "ordinary-station-activation-v1", 4);
        let p11 = parse_bulk_29_11_station_spec(6, &v11).expect("spec 11 should parse");
        assert_eq!(p11.observed_findings_count, 4);
        let d11 = parse_bulk_29_descriptor(6, &v11).expect("dispatch 11");
        assert_eq!(d11.index, 11);
        let v12 = sample_envelope("fixed_self_counter_keyword_action_12", "continuous", "battlefield", "printed-keyword-list-v1", 4);
        let p12 = parse_bulk_29_12_fixed_self_counter_keyword_action_spec(6, &v12).expect("spec 12 should parse");
        assert_eq!(p12.observed_findings_count, 4);
        let d12 = parse_bulk_29_descriptor(6, &v12).expect("dispatch 12");
        assert_eq!(d12.index, 12);
    }

    #[test]
    fn parses_specs_13_to_18() {
        let v13 = sample_envelope("grant_keyword_until_end_of_turn_13", "activate", "battlefield", "floating-shield-sacrifice-chosen-color-protection-v1", 4);
        let p13 = parse_bulk_29_13_grant_keyword_until_end_of_turn_spec(6, &v13).expect("spec 13 should parse");
        assert_eq!(p13.observed_findings_count, 4);
        let d13 = parse_bulk_29_descriptor(6, &v13).expect("dispatch 13");
        assert_eq!(d13.index, 13);
        let v14 = sample_envelope("apply_source_characteristics_until_end_o_14", "activate", "battlefield", "fixed-source-characteristic-tap-sequence-v1", 4);
        let p14 = parse_bulk_29_14_apply_source_characteristics_until_end_o_spec(6, &v14).expect("spec 14 should parse");
        assert_eq!(p14.observed_findings_count, 4);
        let d14 = parse_bulk_29_descriptor(6, &v14).expect("dispatch 14");
        assert_eq!(d14.index, 14);
        let v15 = sample_envelope("regenerate_15", "activate", "battlefield", "regenerate-this-creature-v1", 4);
        let p15 = parse_bulk_29_15_regenerate_spec(6, &v15).expect("spec 15 should parse");
        assert_eq!(p15.observed_findings_count, 4);
        let d15 = parse_bulk_29_descriptor(6, &v15).expect("dispatch 15");
        assert_eq!(d15.index, 15);
        let v16 = sample_envelope("attach_16", "activate", "battlefield", "loyalty-optional-attach-creature-counter-v1", 6);
        let p16 = parse_bulk_29_16_attach_spec(6, &v16).expect("spec 16 should parse");
        assert_eq!(p16.observed_findings_count, 6);
        let d16 = parse_bulk_29_descriptor(6, &v16).expect("dispatch 16");
        assert_eq!(d16.index, 16);
        let v17 = sample_envelope("create_token_17", "activate", "battlefield", "activated-mana-fixed-output-v1", 6);
        let p17 = parse_bulk_29_17_create_token_spec(6, &v17).expect("spec 17 should parse");
        assert_eq!(p17.observed_findings_count, 6);
        let d17 = parse_bulk_29_descriptor(6, &v17).expect("dispatch 17");
        assert_eq!(d17.index, 17);
        let v18 = sample_envelope("draw_18", "activate", "battlefield", "activated-ability-catalog-v1", 5);
        let p18 = parse_bulk_29_18_draw_spec(6, &v18).expect("spec 18 should parse");
        assert_eq!(p18.observed_findings_count, 5);
        let d18 = parse_bulk_29_descriptor(6, &v18).expect("dispatch 18");
        assert_eq!(d18.index, 18);
    }

    #[test]
    fn parses_specs_19_to_24() {
        let v19 = sample_envelope("apply_source_characteristics_until_end_o_19", "activate", "battlefield", "fixed-source-characteristics-until-end-of-turn-v1", 5);
        let p19 = parse_bulk_29_19_apply_source_characteristics_until_end_o_spec(6, &v19).expect("spec 19 should parse");
        assert_eq!(p19.observed_findings_count, 5);
        let d19 = parse_bulk_29_descriptor(6, &v19).expect("dispatch 19");
        assert_eq!(d19.index, 19);
        let v20 = sample_envelope("station_20", "activate", "battlefield", "activated-mana-fixed-output-v1", 5);
        let p20 = parse_bulk_29_20_station_spec(6, &v20).expect("spec 20 should parse");
        assert_eq!(p20.observed_findings_count, 5);
        let d20 = parse_bulk_29_descriptor(6, &v20).expect("dispatch 20");
        assert_eq!(d20.index, 20);
        let v21 = sample_envelope("damage_21", "activate", "battlefield", "damage-any-target-v1", 4);
        let p21 = parse_bulk_29_21_damage_spec(6, &v21).expect("spec 21 should parse");
        assert_eq!(p21.observed_findings_count, 4);
        let d21 = parse_bulk_29_descriptor(6, &v21).expect("dispatch 21");
        assert_eq!(d21.index, 21);
        let v22 = sample_envelope("search_22", "game.setup", "all", "commander-pairing-eligibility-v1", 4);
        let p22 = parse_bulk_29_22_search_spec(6, &v22).expect("spec 22 should parse");
        assert_eq!(p22.observed_findings_count, 4);
        let d22 = parse_bulk_29_descriptor(6, &v22).expect("dispatch 22");
        assert_eq!(d22.index, 22);
        let v23 = sample_envelope("choose_cards_apnap_23", "activate", "battlefield", "linked-fading-activation-v1", 4);
        let p23 = parse_bulk_29_23_choose_cards_apnap_spec(6, &v23).expect("spec 23 should parse");
        assert_eq!(p23.observed_findings_count, 4);
        let d23 = parse_bulk_29_descriptor(6, &v23).expect("dispatch 23");
        assert_eq!(d23.index, 23);
        let v24 = sample_envelope("place_counters_24", "activate", "battlefield", "activated-ability-catalog-v1", 4);
        let p24 = parse_bulk_29_24_place_counters_spec(6, &v24).expect("spec 24 should parse");
        assert_eq!(p24.observed_findings_count, 4);
        let d24 = parse_bulk_29_descriptor(6, &v24).expect("dispatch 24");
        assert_eq!(d24.index, 24);
    }

    #[test]
    fn parses_specs_25_to_30() {
        let v25 = sample_envelope("phase_out_permanent_25", "activate", "battlefield", "fixed-equipped-creature-phase-out-v1", 4);
        let p25 = parse_bulk_29_25_phase_out_permanent_spec(6, &v25).expect("spec 25 should parse");
        assert_eq!(p25.observed_findings_count, 4);
        let d25 = parse_bulk_29_descriptor(6, &v25).expect("dispatch 25");
        assert_eq!(d25.index, 25);
        let v26 = sample_envelope("modify_stats_until_end_of_turn_26", "activate", "battlefield", "fixed-target-characteristics-until-end-of-turn-v1", 4);
        let p26 = parse_bulk_29_26_modify_stats_until_end_of_turn_spec(6, &v26).expect("spec 26 should parse");
        assert_eq!(p26.observed_findings_count, 4);
        let d26 = parse_bulk_29_descriptor(6, &v26).expect("dispatch 26");
        assert_eq!(d26.index, 26);
        let v27 = sample_envelope("life_27", "activate", "battlefield", "activated-mana-fixed-output-v1", 4);
        let p27 = parse_bulk_29_27_life_spec(6, &v27).expect("spec 27 should parse");
        assert_eq!(p27.observed_findings_count, 4);
        let d27 = parse_bulk_29_descriptor(6, &v27).expect("dispatch 27");
        assert_eq!(d27.index, 27);
        let v28 = sample_envelope("exile_permanent_28", "activate", "battlefield", "exile-source-attachment-v1", 4);
        let p28 = parse_bulk_29_28_exile_permanent_spec(6, &v28).expect("spec 28 should parse");
        assert_eq!(p28.observed_findings_count, 4);
        let d28 = parse_bulk_29_descriptor(6, &v28).expect("dispatch 28");
        assert_eq!(d28.index, 28);
        let v29 = sample_envelope("lose_life_29", "activate", "battlefield", "activated-ability-catalog-v1", 4);
        let p29 = parse_bulk_29_29_lose_life_spec(6, &v29).expect("spec 29 should parse");
        assert_eq!(p29.observed_findings_count, 4);
        let d29 = parse_bulk_29_descriptor(6, &v29).expect("dispatch 29");
        assert_eq!(d29.index, 29);
        let v30 = sample_envelope("grant_keyword_until_end_of_turn_30", "activate", "battlefield", "fixed-target-characteristics-until-end-of-turn-v1", 4);
        let p30 = parse_bulk_29_30_grant_keyword_until_end_of_turn_spec(6, &v30).expect("spec 30 should parse");
        assert_eq!(p30.observed_findings_count, 4);
        let d30 = parse_bulk_29_descriptor(6, &v30).expect("dispatch 30");
        assert_eq!(d30.index, 30);
    }

    #[test]
    fn parses_specs_31_to_36() {
        let v31 = sample_envelope("life_31", "activate", "battlefield", "fixed-controller-draw-effect-sequence-v1", 6);
        let p31 = parse_bulk_29_31_life_spec(6, &v31).expect("spec 31 should parse");
        assert_eq!(p31.observed_findings_count, 6);
        let d31 = parse_bulk_29_descriptor(6, &v31).expect("dispatch 31");
        assert_eq!(d31.index, 31);
        let v32 = sample_envelope("station_32", "activate", "battlefield", "activated-mana-fixed-output-v1", 5);
        let p32 = parse_bulk_29_32_station_spec(6, &v32).expect("spec 32 should parse");
        assert_eq!(p32.observed_findings_count, 5);
        let d32 = parse_bulk_29_descriptor(6, &v32).expect("dispatch 32");
        assert_eq!(d32.index, 32);
        let v33 = sample_envelope("search_33", "activate", "graveyard", "fixed-library-search-to-battlefield-v1", 5);
        let p33 = parse_bulk_29_33_search_spec(6, &v33).expect("spec 33 should parse");
        assert_eq!(p33.observed_findings_count, 5);
        let d33 = parse_bulk_29_descriptor(6, &v33).expect("dispatch 33");
        assert_eq!(d33.index, 33);
        let v34 = sample_envelope("apply_source_characteristics_until_end_o_34", "activate", "battlefield", "fixed-effect-clause-sequence-v1", 5);
        let p34 = parse_bulk_29_34_apply_source_characteristics_until_end_o_spec(6, &v34).expect("spec 34 should parse");
        assert_eq!(p34.observed_findings_count, 5);
        let d34 = parse_bulk_29_descriptor(6, &v34).expect("dispatch 34");
        assert_eq!(d34.index, 34);
        let v35 = sample_envelope("tap_35", "activate", "battlefield", "activated-ability-catalog-v1", 5);
        let p35 = parse_bulk_29_35_tap_spec(6, &v35).expect("spec 35 should parse");
        assert_eq!(p35.observed_findings_count, 5);
        let d35 = parse_bulk_29_descriptor(6, &v35).expect("dispatch 35");
        assert_eq!(d35.index, 35);
        let v36 = sample_envelope("create_token_36", "intrinsic_entry", "all", "intrinsic_entry_counter", 5);
        let p36 = parse_bulk_29_36_create_token_spec(6, &v36).expect("spec 36 should parse");
        assert_eq!(p36.observed_findings_count, 5);
        let d36 = parse_bulk_29_descriptor(6, &v36).expect("dispatch 36");
        assert_eq!(d36.index, 36);
    }

    #[test]
    fn parses_specs_37_to_42() {
        let v37 = sample_envelope("place_counters_37", "activate", "battlefield", "loyalty-counter-untap-land-animation-v1", 5);
        let p37 = parse_bulk_29_37_place_counters_spec(6, &v37).expect("spec 37 should parse");
        assert_eq!(p37.observed_findings_count, 5);
        let d37 = parse_bulk_29_descriptor(6, &v37).expect("dispatch 37");
        assert_eq!(d37.index, 37);
        let v38 = sample_envelope("attach_38", "activate", "battlefield", "fixed-mana-reconfigure-attach-v1", 5);
        let p38 = parse_bulk_29_38_attach_spec(6, &v38).expect("spec 38 should parse");
        assert_eq!(p38.observed_findings_count, 5);
        let d38 = parse_bulk_29_descriptor(6, &v38).expect("dispatch 38");
        assert_eq!(d38.index, 38);
        let v39 = sample_envelope("exile_public_graveyard_card_result_39", "activate", "battlefield", "exile-target-graveyard-permanent-card-counter-result-v2", 4);
        let p39 = parse_bulk_29_39_exile_public_graveyard_card_result_spec(6, &v39).expect("spec 39 should parse");
        assert_eq!(p39.observed_findings_count, 4);
        let d39 = parse_bulk_29_descriptor(6, &v39).expect("dispatch 39");
        assert_eq!(d39.index, 39);
        let v40 = sample_envelope("damage_40", "activate", "battlefield", "damage-any-target-self-creature-v1", 4);
        let p40 = parse_bulk_29_40_damage_spec(6, &v40).expect("spec 40 should parse");
        assert_eq!(p40.observed_findings_count, 4);
        let d40 = parse_bulk_29_descriptor(6, &v40).expect("dispatch 40");
        assert_eq!(d40.index, 40);
        let v41 = sample_envelope("create_damage_redirection_41", "cast.permission", "playable", "printed-flash-cast-permission-v1", 4);
        let p41 = parse_bulk_29_41_create_damage_redirection_spec(6, &v41).expect("spec 41 should parse");
        assert_eq!(p41.observed_findings_count, 4);
        let d41 = parse_bulk_29_descriptor(6, &v41).expect("dispatch 41");
        assert_eq!(d41.index, 41);
        let v42 = sample_envelope("destroy_targets_42", "intrinsic_entry", "all", "intrinsic_entry_counter", 4);
        let p42 = parse_bulk_29_42_destroy_targets_spec(6, &v42).expect("spec 42 should parse");
        assert_eq!(p42.observed_findings_count, 4);
        let d42 = parse_bulk_29_descriptor(6, &v42).expect("dispatch 42");
        assert_eq!(d42.index, 42);
    }

    #[test]
    fn parses_specs_43_to_45_and_counts() {
        let v43 = sample_envelope("manifest_card_43", "activate", "battlefield", "activated-ability-catalog-v1", 4);
        let p43 = parse_bulk_29_43_manifest_card_spec(6, &v43).expect("spec 43 should parse");
        assert_eq!(p43.observed_findings_count, 4);
        let d43 = parse_bulk_29_descriptor(6, &v43).expect("dispatch 43");
        assert_eq!(d43.index, 43);
        let v44 = sample_envelope("offer_optional_effect_44", "activate", "battlefield", "activated-ability-catalog-v1", 4);
        let p44 = parse_bulk_29_44_offer_optional_effect_spec(6, &v44).expect("spec 44 should parse");
        assert_eq!(p44.observed_findings_count, 4);
        let d44 = parse_bulk_29_descriptor(6, &v44).expect("dispatch 44");
        assert_eq!(d44.index, 44);
        let v45 = sample_envelope("offer_optional_mana_payment_45", "continuous", "battlefield", "printed-keyword-list-v1", 4);
        let p45 = parse_bulk_29_45_offer_optional_mana_payment_spec(6, &v45).expect("spec 45 should parse");
        assert_eq!(p45.observed_findings_count, 4);
        let d45 = parse_bulk_29_descriptor(6, &v45).expect("dispatch 45");
        assert_eq!(d45.index, 45);
        assert_eq!(W8_BULK_2_9_02_CARD_COUNT, 45);
    }

    #[test]
    fn rejects_pre_v6_schema_versions() {
        let v = sample_envelope("create_token_01", "activate", "battlefield", "create-fixed-creature-token-v2", 1);
        for ver in 0..MIN_W8_BULK_2_9_02_SCHEMA_VERSION {
            assert!(parse_bulk_29_01_create_token_spec(ver, &v).is_err());
            assert!(parse_bulk_29_descriptor(ver, &v).is_err());
        }
    }

    #[test]
    fn rejects_unknown_keys_and_wrong_discriminators() {
        let mut extra = sample_envelope("create_token_01", "activate", "battlefield", "create-fixed-creature-token-v2", 1);
        extra.as_object_mut().expect("obj").insert("unexpected".to_owned(), json!(true));
        assert!(parse_bulk_29_01_create_token_spec(6, &extra).is_err());
        let wrong_kind = sample_envelope("not_a_real_kind", "activate", "battlefield", "create-fixed-creature-token-v2", 1);
        assert!(parse_bulk_29_01_create_token_spec(6, &wrong_kind).is_err());
        assert!(parse_bulk_29_descriptor(6, &wrong_kind).is_err());
        let mut no_rollback = sample_envelope("create_token_01", "activate", "battlefield", "create-fixed-creature-token-v2", 1);
        no_rollback.as_object_mut().expect("obj").insert("require_deterministic_rollback".to_owned(), json!(false));
        assert!(parse_bulk_29_01_create_token_spec(6, &no_rollback).is_err());
    }
}
