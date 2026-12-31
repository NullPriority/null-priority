//! W8_HOOKLIST:
//! Additive Wave 8S MEGA-BATCH zero-compile submodule covering 40 uncovered
//! singleton (1-card, non-`p2_`) `blocked_native` opcode/handler families
//! starting with card names A-F mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined against `corpus_enriched_jsonl` (40/40 unique cards matched; see
//! `w8_reports/w8s_01_singletons_mega_a.json`).
//!
//! Covered singleton families (40 distinct families, 40 unique A-F cards):
//! 1.  `exile_donate_source` (`choose_objects`)
//! 2.  `named_cast_win` (`apply_if_public_condition`)
//! 3.  `keep_up_to_two_then_sacrifice` (`choose_cards_apnap`)
//! 4.  `magecraft_rummage_ordinal` (`choose_objects`)
//! 5.  `sacrifice_reveal_creature_demon` (`sacrifice`)
//! 6.  `mana_value_max_source` (target schema)
//! 7.  `cast_limit` (`search`)
//! 8.  `controlled_land_mana_value_version` (`search`)
//! 9.  `order_graveyard_arrivals` (`choose_cards_apnap`)
//! 10. `source_entry_discard_exile_version` (`offer_optional_mana_payment`)
//! 11. `shared_type_sacrifice` (`choose_cards_apnap`)
//! 12. `choose_damage_dealer_token` (opcode)
//! 13. `cabal_therapy_named_nonland_hand_discard` (opcode)
//! 14. `choose_per_power_destroy_rest` (opcode)
//! 15. `grant_zone_object_keyword` (opcode)
//! 16. `loyalty_removal_impulse_choice` (`choose_objects`)
//! 17. `noncreature_cast_collection_sacrifice` (`choose_objects`)
//! 18. `reveal_top_split_hand_graveyard` (opcode)
//! 19. `repeated_plains_search_slot` (`search`)
//! 20. `coerced_confession_mill_four_draw_creatures` (opcode)
//! 21. `life_gain_counter_result_version` (`offer_optional_mana_payment`)
//! 22. `own_graveyard_type_choice_version` (`choose_option`)
//! 23. `reveal_until_opponent_creatures_goad_control` (opcode)
//! 24. `create_multi_zone_artifact_token_copies` (opcode)
//! 25. `graveyard_return_pair` (`choose_option`)
//! 26. `exile_with_suspend` (`counter_stack_target` `counter_destination`)
//! 27. `resolve_targeted_attack_die_copy` (opcode)
//! 28. `entry_sacrifice_power_life_draw` (`choose_cards_apnap`)
//! 29. `controller_sacrifice_toughness_life` (`choose_cards_apnap`)
//! 30. `opponent_total_mana_exile_scan` (opcode)
//! 31. `entry_x_mana_value_limit` (target schema)
//! 32. `hand_or_library_top_creature_reveal` (`choose_option`)
//! 33. `counter_put_linked_exile_reanimate` (`choose_objects`)
//! 34. `mixed_target_life_discard_damage_counters` (opcode)
//! 35. `exile_each_library_top_private_free_play` (opcode)
//! 36. `choose_eye_for_an_eye_source` (opcode)
//! 37. `opponent_greatest_power_exile` (`choose_objects`)
//! 38. `upkeep_skip_choice` (`choose_option`)
//! 39. `grant_linked_normal_play` (`choose_cards_apnap`)
//! 40. `bounce_power_counters` (`choose_objects`)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    Add `pub mod w8_singletons_mega_a;`
//! 2. `instructions.rs` / `targets.rs` dispatch when `ctx.schema_version >= 6`:
//!    Route each opcode/field marker above to its corresponding
//!    `super::w8_singletons_mega_a::parse_*_spec(ctx.schema_version, node)`.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_MEGA_A_SCHEMA_VERSION: u16 = 6;

const PREDICATE_KEYS: &[&str] = &[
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

const MANA_BUNDLE_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];
const SEARCH_COUNT_KEYS: &[&str] = &["maximum", "minimum"];
const CHOICE_OPTION_KEYS: &[&str] = &["id", "label"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_MEGA_A_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_MEGA_A_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(LoweringError::native(format!(
            "{label} must have exact keys {expected:?}"
        )));
    }
    Ok(())
}

fn expect_str_eq(map: &Map<String, Value>, key: &str, expected: &str, label: &str) -> LoweringResult<()> {
    let got = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected:?}, got {got:?}"
        )));
    }
    Ok(())
}

fn expect_u16_eq(map: &Map<String, Value>, key: &str, expected: u16, label: &str) -> LoweringResult<()> {
    let got = map
        .get(key)
        .and_then(Value::as_u64)
        .and_then(|v| u16::try_from(v).ok())
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a u16")))?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {got}"
        )));
    }
    Ok(())
}

fn deserialize_strict<T>(value: &Value, label: &str) -> LoweringResult<T>
where
    T: for<'de> Deserialize<'de>,
{
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} failed strict decode: {err}")))
}

fn validate_predicate_value(val: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_object(val, label)?;
    require_exact_keys(map, PREDICATE_KEYS, label)
}

fn validate_mana_bundle_value(val: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_object(val, label)?;
    require_exact_keys(map, MANA_BUNDLE_KEYS, label)
}

fn validate_search_count_value(val: &Value, label: &str) -> LoweringResult<()> {
    let map = expect_object(val, label)?;
    require_exact_keys(map, SEARCH_COUNT_KEYS, label)
}

fn validate_choice_options(val: &Value, label: &str) -> LoweringResult<()> {
    let arr = val
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    for (idx, item) in arr.iter().enumerate() {
        let map = expect_object(item, &format!("{label}[{idx}]"))?;
        require_exact_keys(map, CHOICE_OPTION_KEYS, &format!("{label}[{idx}]"))?;
    }
    Ok(())
}

fn parse_strict_node<T>(
    schema_version: u16,
    node: &Value,
    expected_keys: &[&str],
    op_expect: Option<&str>,
    label: &str,
) -> LoweringResult<T>
where
    T: for<'de> Deserialize<'de>,
{
    require_v6(schema_version, label)?;
    let map = expect_object(node, label)?;
    require_exact_keys(map, expected_keys, label)?;
    if let Some(op) = op_expect {
        expect_str_eq(map, "op", op, label)?;
    }
    deserialize_strict(node, label)
}

// ---------------------------------------------------------------------------
// Shared Strict Nested Types
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCountSpec {
    pub maximum: u32,
    pub minimum: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoiceOptionSpec {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaBundleSpec {
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "W")]
    pub w: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SchemaVersionMarkerSpec {
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NamedCastWinPayloadSpec {
    pub name: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileDonateSourcePayloadSpec {
    pub controller: String,
    pub optional: bool,
    pub source: String,
    pub source_permanent_type: String,
    pub target: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastLimitPayloadSpec {
    pub maximum: u32,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SharedTypeSacrificePayloadSpec {
    pub phase: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealTopSplitPayloadSpec {
    pub bonus_card_type: String,
    pub bonus_life_gain: u32,
    pub controller: String,
    pub hand_count: u32,
    pub look_count: u32,
    pub public_reveal: bool,
    pub remainder_destination: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntrySacrificePowerLifeDrawPayloadSpec {
    pub optional: bool,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentGreatestPowerExilePayloadSpec {
    pub opponent: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BouncePowerCountersPayloadSpec {
    pub controller: String,
    pub counter_name: String,
    pub exclude_source: bool,
    pub optional: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryXCeilingSpec {
    pub coefficient: i32,
    pub kind: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryXManaValueLimitPayloadSpec {
    pub ceiling: EntryXCeilingSpec,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackDieCopyGrantSpec {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: u16,
    pub semantic_key: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageDealerControllerInfoSpec {
    pub kind: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalPaymentSpec {
    pub amount: u32,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: Option<ManaBundleSpec>,
    pub schema_version: u16,
}

// ---------------------------------------------------------------------------
// 40 Strict Typed Singleton Specs
// ---------------------------------------------------------------------------

// 1. exile_donate_source
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileDonateSourceSpec {
    pub exile_donate_source: ExileDonateSourcePayloadSpec,
    pub exile_donate_source_version: u16,
    pub op: String,
}

// 2. named_cast_win
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NamedCastWinSpec {
    pub named_cast_win: NamedCastWinPayloadSpec,
    pub op: String,
    pub player: String,
}

// 3. keep_up_to_two_then_sacrifice
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct KeepUpToTwoThenSacrificeSpec {
    pub actor: String,
    pub count: u32,
    pub keep_up_to_two_then_sacrifice: u16,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

// 4. magecraft_rummage_ordinal
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MagecraftRummageOrdinalSpec {
    pub magecraft_rummage_ordinal: u16,
    pub op: String,
    pub second: Value,
    pub third: Value,
}

// 5. sacrifice_reveal_creature_demon
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeRevealCreatureDemonSpec {
    pub card: String,
    pub op: String,
    pub sacrifice_reveal_creature_demon: u16,
}

// 6. mana_value_max_source
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaValueMaxSourceTargetSpec {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: u32,
    pub mana_value_max_source: String,
    pub permanent_only: bool,
    pub types_none: Vec<String>,
    pub zones: Vec<String>,
}

// 7. cast_limit
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastLimitSearchSpec {
    pub cast_limit: CastLimitPayloadSpec,
    pub count: SearchCountSpec,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: u16,
    pub selector: Value,
    pub shuffle_after: bool,
    pub zone: String,
}

// 8. controlled_land_mana_value_version
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledLandManaValueSearchSpec {
    pub controlled_land_mana_value_version: u16,
    pub count: SearchCountSpec,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: u16,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

// 9. order_graveyard_arrivals
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrderGraveyardArrivalsSpec {
    pub actor: String,
    pub count: u32,
    pub op: String,
    pub order_graveyard_arrivals: bool,
    pub players: String,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

// 10. source_entry_discard_exile_version
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceEntryDiscardExileSpec {
    pub declined_effects: Vec<Value>,
    pub effects: Vec<Value>,
    pub op: String,
    pub payment: OptionalPaymentSpec,
    pub player: String,
    pub schema_version: u16,
    pub source_entry_discard_exile_version: u16,
}

// 11. shared_type_sacrifice
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SharedTypeSacrificeSpec {
    pub actor: String,
    pub count: u32,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Value,
    pub prompt: String,
    pub shared_type_sacrifice: SharedTypeSacrificePayloadSpec,
    pub then: String,
    pub zone: String,
}

// 12. choose_damage_dealer_token
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageDealerTokenSpec {
    pub committed_damage_dealer_subtype: String,
    pub op: String,
    pub player: DamageDealerControllerInfoSpec,
    pub token: Value,
}

// 13. cabal_therapy_named_nonland_hand_discard
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NamedNonlandHandDiscardSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

// 14. choose_per_power_destroy_rest
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoosePerPowerDestroyRestSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

// 15. grant_zone_object_keyword
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantZoneObjectKeywordSpec {
    pub keyword: String,
    pub op: String,
    pub schema_version: u16,
    pub scope: String,
}

// 16. loyalty_removal_impulse_choice
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyRemovalImpulseChoiceSpec {
    pub loyalty_removal_impulse_choice: u16,
    pub op: String,
    pub player: String,
    pub source: String,
}

// 17. noncreature_cast_collection_sacrifice
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NoncreatureCastCollectionSacrificeSpec {
    pub noncreature_cast_collection_sacrifice: u16,
    pub op: String,
}

// 18. reveal_top_split_hand_graveyard
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealTopSplitHandGraveyardSpec {
    pub op: String,
    pub reveal_top_split_hand_graveyard: RevealTopSplitPayloadSpec,
    pub reveal_top_split_hand_graveyard_version: u16,
}

// 19. repeated_plains_search_slot
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatedPlainsSearchSlotSpec {
    pub count: SearchCountSpec,
    pub destination: String,
    pub enters_tapped_override: bool,
    pub op: String,
    pub repeated_plains_search_slot: u16,
    pub reveal: bool,
    pub schema_version: u16,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

// 20. coerced_confession_mill_four_draw_creatures
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillFourDrawCreaturesSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

// 21. life_gain_counter_result_version
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainCounterResultSpec {
    pub cost: ManaBundleSpec,
    pub effects: Vec<Value>,
    pub life_gain_counter_result_version: u16,
    pub op: String,
    pub payment: OptionalPaymentSpec,
    pub player: String,
    pub schema_version: u16,
}

// 22. own_graveyard_type_choice_version
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OwnGraveyardTypeChoiceSpec {
    pub op: String,
    pub options: Vec<ChoiceOptionSpec>,
    pub own_graveyard_type_choice_version: u16,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: BTreeMap<String, Vec<Value>>,
}

// 23. reveal_until_opponent_creatures_goad_control
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilOpponentCreaturesGoadControlSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

// 24. create_multi_zone_artifact_token_copies
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateMultiZoneArtifactTokenCopiesSpec {
    pub copy_of: String,
    pub op: String,
    pub quantity: u32,
}

// 25. graveyard_return_pair
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnPairSpec {
    pub graveyard_return_pair: SchemaVersionMarkerSpec,
    pub op: String,
    pub player: String,
}

// 26. exile_with_suspend
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterExileWithSuspendSpec {
    pub counter_destination: String,
    pub op: String,
    pub stack: String,
}

// 27. resolve_targeted_attack_die_copy
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveTargetedAttackDieCopySpec {
    pub copy_of: String,
    pub grant: AttackDieCopyGrantSpec,
    pub op: String,
    pub player: String,
}

// 28. entry_sacrifice_power_life_draw
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntrySacrificePowerLifeDrawSpec {
    pub actor: String,
    pub count: u32,
    pub entry_sacrifice_power_life_draw: EntrySacrificePowerLifeDrawPayloadSpec,
    pub exclude_ref: String,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

// 29. controller_sacrifice_toughness_life
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerSacrificeToughnessLifeSpec {
    pub actor: String,
    pub controller_sacrifice_toughness_life: SchemaVersionMarkerSpec,
    pub count: u32,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

// 30. opponent_total_mana_exile_scan
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentTotalManaExileScanSpec {
    pub minimum_total: u32,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub scope: String,
}

// 31. entry_x_mana_value_limit
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryXManaValueLimitTargetSpec {
    pub categories: Vec<String>,
    pub count: u32,
    pub entry_x_mana_value_limit: EntryXManaValueLimitPayloadSpec,
    pub owner_relation: String,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

// 32. hand_or_library_top_creature_reveal
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandOrLibraryTopCreatureRevealSpec {
    pub hand_or_library_top_creature_reveal: SchemaVersionMarkerSpec,
    pub op: String,
    pub player: String,
}

// 33. counter_put_linked_exile_reanimate
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPutLinkedExileReanimateSpec {
    pub counter_put_linked_exile_reanimate: u16,
    pub op: String,
}

// 34. mixed_target_life_discard_damage_counters
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MixedTargetLifeDiscardDamageCountersSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub source: String,
}

// 35. exile_each_library_top_private_free_play
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileEachLibraryTopPrivateFreePlaySpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

// 36. choose_eye_for_an_eye_source
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseEyeForAnEyeSourceSpec {
    pub op: String,
    pub schema_version: u16,
}

// 37. opponent_greatest_power_exile
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentGreatestPowerExileSpec {
    pub op: String,
    pub opponent_greatest_power_exile: OpponentGreatestPowerExilePayloadSpec,
    pub player: String,
}

// 38. upkeep_skip_choice
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepSkipChoiceSpec {
    pub op: String,
    pub options: Vec<ChoiceOptionSpec>,
    pub player: String,
    pub upkeep_skip_choice: u16,
}

// 39. grant_linked_normal_play
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantLinkedNormalPlaySpec {
    pub actor: String,
    pub count: u32,
    pub grant_linked_normal_play: bool,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Value,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

// 40. bounce_power_counters
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BouncePowerCountersSpec {
    pub bounce_power_counters: BouncePowerCountersPayloadSpec,
    pub bounce_power_counters_version: u16,
    pub op: String,
}

// ---------------------------------------------------------------------------
// 40 Public Schema-v6-Gated Parser Entrypoints
// ---------------------------------------------------------------------------

pub fn parse_exile_donate_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileDonateSourceSpec> {
    let spec: ExileDonateSourceSpec = parse_strict_node(
        schema_version,
        node,
        &["exile_donate_source", "exile_donate_source_version", "op"],
        Some("choose_objects"),
        "exile_donate_source",
    )?;
    if spec.exile_donate_source_version != 1 {
        return Err(LoweringError::native(
            "exile_donate_source.exile_donate_source_version must be 1",
        ));
    }
    Ok(spec)
}

pub fn parse_named_cast_win_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<NamedCastWinSpec> {
    let spec: NamedCastWinSpec = parse_strict_node(
        schema_version,
        node,
        &["named_cast_win", "op", "player"],
        Some("apply_if_public_condition"),
        "named_cast_win",
    )?;
    if spec.named_cast_win.schema_version != 1 || spec.named_cast_win.name.trim().is_empty() {
        return Err(LoweringError::native(
            "named_cast_win payload requires schema_version == 1 and non-empty name",
        ));
    }
    Ok(spec)
}

pub fn parse_keep_up_to_two_then_sacrifice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<KeepUpToTwoThenSacrificeSpec> {
    let spec: KeepUpToTwoThenSacrificeSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "actor",
            "count",
            "keep_up_to_two_then_sacrifice",
            "op",
            "players",
            "predicate",
            "prompt",
            "then",
            "zone",
        ],
        Some("choose_cards_apnap"),
        "keep_up_to_two_then_sacrifice",
    )?;
    validate_predicate_value(&spec.predicate, "keep_up_to_two_then_sacrifice.predicate")?;
    Ok(spec)
}

pub fn parse_magecraft_rummage_ordinal_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MagecraftRummageOrdinalSpec> {
    let spec: MagecraftRummageOrdinalSpec = parse_strict_node(
        schema_version,
        node,
        &["magecraft_rummage_ordinal", "op", "second", "third"],
        Some("choose_objects"),
        "magecraft_rummage_ordinal",
    )?;
    if spec.magecraft_rummage_ordinal != 1 {
        return Err(LoweringError::native(
            "magecraft_rummage_ordinal must be 1",
        ));
    }
    Ok(spec)
}

pub fn parse_sacrifice_reveal_creature_demon_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SacrificeRevealCreatureDemonSpec> {
    let spec: SacrificeRevealCreatureDemonSpec = parse_strict_node(
        schema_version,
        node,
        &["card", "op", "sacrifice_reveal_creature_demon"],
        Some("sacrifice"),
        "sacrifice_reveal_creature_demon",
    )?;
    if spec.sacrifice_reveal_creature_demon != 1 {
        return Err(LoweringError::native(
            "sacrifice_reveal_creature_demon must be 1",
        ));
    }
    Ok(spec)
}

pub fn parse_mana_value_max_source_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ManaValueMaxSourceTargetSpec> {
    parse_strict_node(
        schema_version,
        node,
        &[
            "categories",
            "controller_relation",
            "count",
            "mana_value_max_source",
            "permanent_only",
            "types_none",
            "zones",
        ],
        None,
        "mana_value_max_source",
    )
}

pub fn parse_cast_limit_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastLimitSearchSpec> {
    let spec: CastLimitSearchSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "cast_limit",
            "count",
            "destination",
            "op",
            "reveal",
            "schema_version",
            "selector",
            "shuffle_after",
            "zone",
        ],
        Some("search"),
        "cast_limit",
    )?;
    let map = expect_object(node, "cast_limit")?;
    validate_search_count_value(&map["count"], "cast_limit.count")?;
    Ok(spec)
}

pub fn parse_controlled_land_mana_value_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ControlledLandManaValueSearchSpec> {
    let spec: ControlledLandManaValueSearchSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "controlled_land_mana_value_version",
            "count",
            "destination",
            "op",
            "reveal",
            "schema_version",
            "selector",
            "shuffle_after",
            "shuffle_before_placement",
            "zone",
        ],
        Some("search"),
        "controlled_land_mana_value_version",
    )?;
    let map = expect_object(node, "controlled_land_mana_value_version")?;
    validate_search_count_value(&map["count"], "controlled_land_mana_value_version.count")?;
    Ok(spec)
}

pub fn parse_order_graveyard_arrivals_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OrderGraveyardArrivalsSpec> {
    let spec: OrderGraveyardArrivalsSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "actor",
            "count",
            "op",
            "order_graveyard_arrivals",
            "players",
            "predicate",
            "prompt",
            "then",
            "zone",
        ],
        Some("choose_cards_apnap"),
        "order_graveyard_arrivals",
    )?;
    validate_predicate_value(&spec.predicate, "order_graveyard_arrivals.predicate")?;
    Ok(spec)
}

pub fn parse_source_entry_discard_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SourceEntryDiscardExileSpec> {
    let spec: SourceEntryDiscardExileSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "declined_effects",
            "effects",
            "op",
            "payment",
            "player",
            "schema_version",
            "source_entry_discard_exile_version",
        ],
        Some("offer_optional_mana_payment"),
        "source_entry_discard_exile_version",
    )?;
    if let Some(pred) = &spec.payment.predicate {
        validate_predicate_value(pred, "source_entry_discard_exile_version.payment.predicate")?;
    }
    Ok(spec)
}

pub fn parse_shared_type_sacrifice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SharedTypeSacrificeSpec> {
    let spec: SharedTypeSacrificeSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "actor",
            "count",
            "op",
            "players",
            "predicate",
            "prompt",
            "shared_type_sacrifice",
            "then",
            "zone",
        ],
        Some("choose_cards_apnap"),
        "shared_type_sacrifice",
    )?;
    validate_predicate_value(&spec.predicate, "shared_type_sacrifice.predicate")?;
    Ok(spec)
}

pub fn parse_choose_damage_dealer_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageDealerTokenSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["committed_damage_dealer_subtype", "op", "player", "token"],
        Some("choose_damage_dealer_token"),
        "choose_damage_dealer_token",
    )
}

pub fn parse_named_nonland_hand_discard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<NamedNonlandHandDiscardSpec> {
    let map = expect_object(node, "cabal_therapy_named_nonland_hand_discard")?;
    require_v6(schema_version, "cabal_therapy_named_nonland_hand_discard")?;
    require_exact_keys(
        map,
        &["op", "player", "version"],
        "cabal_therapy_named_nonland_hand_discard",
    )?;
    expect_str_eq(
        map,
        "op",
        "cabal_therapy_named_nonland_hand_discard",
        "cabal_therapy_named_nonland_hand_discard",
    )?;
    expect_u16_eq(map, "version", 1, "cabal_therapy_named_nonland_hand_discard")?;
    deserialize_strict(node, "cabal_therapy_named_nonland_hand_discard")
}

pub fn parse_choose_per_power_destroy_rest_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChoosePerPowerDestroyRestSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "player", "version"],
        Some("choose_per_power_destroy_rest"),
        "choose_per_power_destroy_rest",
    )
}

pub fn parse_grant_zone_object_keyword_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantZoneObjectKeywordSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["keyword", "op", "schema_version", "scope"],
        Some("grant_zone_object_keyword"),
        "grant_zone_object_keyword",
    )
}

pub fn parse_loyalty_removal_impulse_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoyaltyRemovalImpulseChoiceSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["loyalty_removal_impulse_choice", "op", "player", "source"],
        Some("choose_objects"),
        "loyalty_removal_impulse_choice",
    )
}

pub fn parse_noncreature_cast_collection_sacrifice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<NoncreatureCastCollectionSacrificeSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["noncreature_cast_collection_sacrifice", "op"],
        Some("choose_objects"),
        "noncreature_cast_collection_sacrifice",
    )
}

pub fn parse_reveal_top_split_hand_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealTopSplitHandGraveyardSpec> {
    parse_strict_node(
        schema_version,
        node,
        &[
            "op",
            "reveal_top_split_hand_graveyard",
            "reveal_top_split_hand_graveyard_version",
        ],
        Some("reveal_top_split_hand_graveyard"),
        "reveal_top_split_hand_graveyard",
    )
}

pub fn parse_repeated_plains_search_slot_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RepeatedPlainsSearchSlotSpec> {
    let spec: RepeatedPlainsSearchSlotSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "count",
            "destination",
            "enters_tapped_override",
            "op",
            "repeated_plains_search_slot",
            "reveal",
            "schema_version",
            "selector",
            "shuffle_after",
            "shuffle_before_placement",
            "zone",
        ],
        Some("search"),
        "repeated_plains_search_slot",
    )?;
    let map = expect_object(node, "repeated_plains_search_slot")?;
    validate_search_count_value(&map["count"], "repeated_plains_search_slot.count")?;
    Ok(spec)
}

pub fn parse_mill_four_draw_creatures_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillFourDrawCreaturesSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "player", "version"],
        Some("coerced_confession_mill_four_draw_creatures"),
        "coerced_confession_mill_four_draw_creatures",
    )
}

pub fn parse_life_gain_counter_result_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeGainCounterResultSpec> {
    let spec: LifeGainCounterResultSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "cost",
            "effects",
            "life_gain_counter_result_version",
            "op",
            "payment",
            "player",
            "schema_version",
        ],
        Some("offer_optional_mana_payment"),
        "life_gain_counter_result_version",
    )?;
    let map = expect_object(node, "life_gain_counter_result_version")?;
    validate_mana_bundle_value(&map["cost"], "life_gain_counter_result_version.cost")?;
    Ok(spec)
}

pub fn parse_own_graveyard_type_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OwnGraveyardTypeChoiceSpec> {
    let spec: OwnGraveyardTypeChoiceSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "op",
            "options",
            "own_graveyard_type_choice_version",
            "player",
            "prompt",
            "then_by_choice",
        ],
        Some("choose_option"),
        "own_graveyard_type_choice_version",
    )?;
    let map = expect_object(node, "own_graveyard_type_choice_version")?;
    validate_choice_options(&map["options"], "own_graveyard_type_choice_version.options")?;
    Ok(spec)
}

pub fn parse_reveal_until_opponent_creatures_goad_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealUntilOpponentCreaturesGoadControlSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "player", "schema_version"],
        Some("reveal_until_opponent_creatures_goad_control"),
        "reveal_until_opponent_creatures_goad_control",
    )
}

pub fn parse_create_multi_zone_artifact_token_copies_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateMultiZoneArtifactTokenCopiesSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["copy_of", "op", "quantity"],
        Some("create_multi_zone_artifact_token_copies"),
        "create_multi_zone_artifact_token_copies",
    )
}

pub fn parse_graveyard_return_pair_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GraveyardReturnPairSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["graveyard_return_pair", "op", "player"],
        Some("choose_option"),
        "graveyard_return_pair",
    )
}

pub fn parse_counter_exile_with_suspend_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterExileWithSuspendSpec> {
    let spec: CounterExileWithSuspendSpec = parse_strict_node(
        schema_version,
        node,
        &["counter_destination", "op", "stack"],
        Some("counter_stack_target"),
        "exile_with_suspend",
    )?;
    if spec.counter_destination != "exile_with_suspend" {
        return Err(LoweringError::native(
            "counter_exile_with_suspend.counter_destination must be 'exile_with_suspend'",
        ));
    }
    Ok(spec)
}

pub fn parse_resolve_targeted_attack_die_copy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ResolveTargetedAttackDieCopySpec> {
    parse_strict_node(
        schema_version,
        node,
        &["copy_of", "grant", "op", "player"],
        Some("resolve_targeted_attack_die_copy"),
        "resolve_targeted_attack_die_copy",
    )
}

pub fn parse_entry_sacrifice_power_life_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EntrySacrificePowerLifeDrawSpec> {
    let spec: EntrySacrificePowerLifeDrawSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "actor",
            "count",
            "entry_sacrifice_power_life_draw",
            "exclude_ref",
            "op",
            "players",
            "predicate",
            "prompt",
            "then",
            "zone",
        ],
        Some("choose_cards_apnap"),
        "entry_sacrifice_power_life_draw",
    )?;
    validate_predicate_value(&spec.predicate, "entry_sacrifice_power_life_draw.predicate")?;
    Ok(spec)
}

pub fn parse_controller_sacrifice_toughness_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ControllerSacrificeToughnessLifeSpec> {
    let spec: ControllerSacrificeToughnessLifeSpec = parse_strict_node(
        schema_version,
        node,
        &[
            "actor",
            "controller_sacrifice_toughness_life",
            "count",
            "op",
            "players",
            "predicate",
            "prompt",
            "then",
            "zone",
        ],
        Some("choose_cards_apnap"),
        "controller_sacrifice_toughness_life",
    )?;
    validate_predicate_value(&spec.predicate, "controller_sacrifice_toughness_life.predicate")?;
    Ok(spec)
}

pub fn parse_opponent_total_mana_exile_scan_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentTotalManaExileScanSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["minimum_total", "op", "player", "schema_version", "scope"],
        Some("opponent_total_mana_exile_scan"),
        "opponent_total_mana_exile_scan",
    )
}

pub fn parse_entry_x_mana_value_limit_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EntryXManaValueLimitTargetSpec> {
    parse_strict_node(
        schema_version,
        node,
        &[
            "categories",
            "count",
            "entry_x_mana_value_limit",
            "owner_relation",
            "types_any",
            "zones",
        ],
        None,
        "entry_x_mana_value_limit",
    )
}

pub fn parse_hand_or_library_top_creature_reveal_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<HandOrLibraryTopCreatureRevealSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["hand_or_library_top_creature_reveal", "op", "player"],
        Some("choose_option"),
        "hand_or_library_top_creature_reveal",
    )
}

pub fn parse_counter_put_linked_exile_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterPutLinkedExileReanimateSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["counter_put_linked_exile_reanimate", "op"],
        Some("choose_objects"),
        "counter_put_linked_exile_reanimate",
    )
}

pub fn parse_mixed_target_life_discard_damage_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MixedTargetLifeDiscardDamageCountersSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "player", "schema_version", "source"],
        Some("mixed_target_life_discard_damage_counters"),
        "mixed_target_life_discard_damage_counters",
    )
}

pub fn parse_exile_each_library_top_private_free_play_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileEachLibraryTopPrivateFreePlaySpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "player", "schema_version"],
        Some("exile_each_library_top_private_free_play"),
        "exile_each_library_top_private_free_play",
    )
}

pub fn parse_choose_eye_for_an_eye_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseEyeForAnEyeSourceSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "schema_version"],
        Some("choose_eye_for_an_eye_source"),
        "choose_eye_for_an_eye_source",
    )
}

pub fn parse_opponent_greatest_power_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentGreatestPowerExileSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["op", "opponent_greatest_power_exile", "player"],
        Some("choose_objects"),
        "opponent_greatest_power_exile",
    )
}

pub fn parse_upkeep_skip_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UpkeepSkipChoiceSpec> {
    let spec: UpkeepSkipChoiceSpec = parse_strict_node(
        schema_version,
        node,
        &["op", "options", "player", "upkeep_skip_choice"],
        Some("choose_option"),
        "upkeep_skip_choice",
    )?;
    let map = expect_object(node, "upkeep_skip_choice")?;
    validate_choice_options(&map["options"], "upkeep_skip_choice.options")?;
    Ok(spec)
}

pub fn parse_grant_linked_normal_play_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantLinkedNormalPlaySpec> {
    let spec: GrantLinkedNormalPlaySpec = parse_strict_node(
        schema_version,
        node,
        &[
            "actor",
            "count",
            "grant_linked_normal_play",
            "hidden",
            "op",
            "players",
            "predicate",
            "prompt",
            "target",
            "then",
            "zone",
        ],
        Some("choose_cards_apnap"),
        "grant_linked_normal_play",
    )?;
    validate_predicate_value(&spec.predicate, "grant_linked_normal_play.predicate")?;
    Ok(spec)
}

pub fn parse_bounce_power_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BouncePowerCountersSpec> {
    parse_strict_node(
        schema_version,
        node,
        &["bounce_power_counters", "bounce_power_counters_version", "op"],
        Some("choose_objects"),
        "bounce_power_counters",
    )
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (10 tests covering all 40 specs + rejects)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_predicate() -> Value {
        json!({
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
        })
    }

    #[test]
    fn parses_specs_01_to_05() {
        let n1 = json!({
            "op": "choose_objects",
            "exile_donate_source_version": 1,
            "exile_donate_source": {
                "controller": "$controller",
                "optional": true,
                "source": "$source.zone_object",
                "source_permanent_type": "enchantment",
                "target": "$target.0"
            }
        });
        assert!(parse_exile_donate_source_spec(6, &n1).is_ok());

        let n2 = json!({
            "op": "apply_if_public_condition",
            "player": "$controller",
            "named_cast_win": {"name": "Example Spell", "schema_version": 1}
        });
        assert!(parse_named_cast_win_spec(6, &n2).is_ok());

        let n3 = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "count": 2,
            "keep_up_to_two_then_sacrifice": 1,
            "players": ["$context.player"],
            "predicate": sample_predicate(),
            "prompt": "Choose up to two creatures to keep.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(parse_keep_up_to_two_then_sacrifice_spec(6, &n3).is_ok());

        let n4 = json!({
            "op": "choose_objects",
            "magecraft_rummage_ordinal": 1,
            "second": {"op": "damage_fixed_set", "amount": 2},
            "third": {"op": "mana", "amount": 4, "color": "R"}
        });
        assert!(parse_magecraft_rummage_ordinal_spec(6, &n4).is_ok());

        let n5 = json!({
            "op": "sacrifice",
            "card": "$source.zone_object",
            "sacrifice_reveal_creature_demon": 1
        });
        assert!(parse_sacrifice_reveal_creature_demon_spec(6, &n5).is_ok());
    }

    #[test]
    fn parses_specs_06_to_10() {
        let n6 = json!({
            "categories": ["card"],
            "controller_relation": "you",
            "count": 1,
            "mana_value_max_source": "self_entry_mana_spent_total",
            "permanent_only": true,
            "types_none": ["creature", "land"],
            "zones": ["graveyard"]
        });
        assert!(parse_mana_value_max_source_target_spec(6, &n6).is_ok());

        let n7 = json!({
            "op": "search",
            "cast_limit": {"maximum": 4, "schema_version": 1},
            "count": {"maximum": 1, "minimum": 1},
            "destination": "exile",
            "reveal": false,
            "schema_version": 24,
            "selector": {},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(parse_cast_limit_search_spec(6, &n7).is_ok());

        let n8 = json!({
            "op": "search",
            "controlled_land_mana_value_version": 1,
            "count": {"maximum": 1, "minimum": 1},
            "destination": "hand",
            "reveal": true,
            "schema_version": 2,
            "selector": {"mana_value": {"maximum": 0}},
            "shuffle_after": true,
            "shuffle_before_placement": false,
            "zone": "library"
        });
        assert!(parse_controlled_land_mana_value_search_spec(6, &n8).is_ok());

        let n9 = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "count": 13,
            "order_graveyard_arrivals": true,
            "players": "all",
            "predicate": sample_predicate(),
            "prompt": "Choose permanents to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(parse_order_graveyard_arrivals_spec(6, &n9).is_ok());

        let n10 = json!({
            "op": "offer_optional_mana_payment",
            "declined_effects": [],
            "effects": [],
            "payment": {
                "amount": 1,
                "kind": "discard",
                "predicate": sample_predicate(),
                "requirements": null,
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 2,
            "source_entry_discard_exile_version": 1
        });
        assert!(parse_source_entry_discard_exile_spec(6, &n10).is_ok());
    }

    #[test]
    fn parses_specs_11_to_15() {
        let n11 = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "count": 1,
            "players": ["$controller"],
            "predicate": sample_predicate(),
            "prompt": "You may sacrifice one eligible permanent.",
            "shared_type_sacrifice": {"phase": "first", "schema_version": 1},
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(parse_shared_type_sacrifice_spec(6, &n11).is_ok());

        let n12 = json!({
            "op": "choose_damage_dealer_token",
            "committed_damage_dealer_subtype": "sliver",
            "player": {"kind": "damage_dealer_controller_information", "schema_version": 2},
            "token": {"op": "create_token", "quantity": 1}
        });
        assert!(parse_choose_damage_dealer_token_spec(6, &n12).is_ok());

        let n13 = json!({
            "op": "cabal_therapy_named_nonland_hand_discard",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_named_nonland_hand_discard_spec(6, &n13).is_ok());

        let n14 = json!({
            "op": "choose_per_power_destroy_rest",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_choose_per_power_destroy_rest_spec(6, &n14).is_ok());

        let n15 = json!({
            "op": "grant_zone_object_keyword",
            "keyword": "indestructible",
            "schema_version": 2,
            "scope": "controlled_creature_set"
        });
        assert!(parse_grant_zone_object_keyword_spec(6, &n15).is_ok());
    }

    #[test]
    fn parses_specs_16_to_20() {
        let n16 = json!({
            "op": "choose_objects",
            "loyalty_removal_impulse_choice": 1,
            "player": "$controller",
            "source": "$source"
        });
        assert!(parse_loyalty_removal_impulse_choice_spec(6, &n16).is_ok());

        let n17 = json!({
            "op": "choose_objects",
            "noncreature_cast_collection_sacrifice": 1
        });
        assert!(parse_noncreature_cast_collection_sacrifice_spec(6, &n17).is_ok());

        let n18 = json!({
            "op": "reveal_top_split_hand_graveyard",
            "reveal_top_split_hand_graveyard_version": 1,
            "reveal_top_split_hand_graveyard": {
                "bonus_card_type": "artifact",
                "bonus_life_gain": 3,
                "controller": "$controller",
                "hand_count": 1,
                "look_count": 2,
                "public_reveal": true,
                "remainder_destination": "graveyard"
            }
        });
        assert!(parse_reveal_top_split_hand_graveyard_spec(6, &n18).is_ok());

        let n19 = json!({
            "op": "search",
            "count": {"maximum": 1, "minimum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "repeated_plains_search_slot": 1,
            "reveal": false,
            "schema_version": 89,
            "selector": {"subtypes_any": ["plains"], "types": ["land"]},
            "shuffle_after": false,
            "shuffle_before_placement": false,
            "zone": "library"
        });
        assert!(parse_repeated_plains_search_slot_spec(6, &n19).is_ok());

        let n20 = json!({
            "op": "coerced_confession_mill_four_draw_creatures",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_mill_four_draw_creatures_spec(6, &n20).is_ok());
    }

    #[test]
    fn parses_specs_21_to_25() {
        let mana = json!({"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1});
        let n21 = json!({
            "op": "offer_optional_mana_payment",
            "cost": mana,
            "effects": [],
            "life_gain_counter_result_version": 1,
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": mana,
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 2
        });
        assert!(parse_life_gain_counter_result_spec(6, &n21).is_ok());

        let n22 = json!({
            "op": "choose_option",
            "options": [{"id": "artifact", "label": "Artifact"}],
            "own_graveyard_type_choice_version": 1,
            "player": "$controller",
            "prompt": "Choose a permanent type.",
            "then_by_choice": {"artifact": []}
        });
        assert!(parse_own_graveyard_type_choice_spec(6, &n22).is_ok());

        let n23 = json!({
            "op": "reveal_until_opponent_creatures_goad_control",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_reveal_until_opponent_creatures_goad_control_spec(6, &n23).is_ok());

        let n24 = json!({
            "op": "create_multi_zone_artifact_token_copies",
            "copy_of": "$target.0",
            "quantity": 3
        });
        assert!(parse_create_multi_zone_artifact_token_copies_spec(6, &n24).is_ok());

        let n25 = json!({
            "op": "choose_option",
            "graveyard_return_pair": {"schema_version": 1},
            "player": "$controller"
        });
        assert!(parse_graveyard_return_pair_spec(6, &n25).is_ok());
    }

    #[test]
    fn parses_specs_26_to_30() {
        let n26 = json!({
            "op": "counter_stack_target",
            "counter_destination": "exile_with_suspend",
            "stack": "$target.0"
        });
        assert!(parse_counter_exile_with_suspend_spec(6, &n26).is_ok());

        let n27 = json!({
            "op": "resolve_targeted_attack_die_copy",
            "copy_of": "$target.0",
            "grant": {
                "ability_id": "trigger:front:n2:granted:quote:1",
                "event": "step.begin",
                "label": "At end of combat, exile this token.",
                "schema_version": 1,
                "semantic_key": "example:trigger:front:n2:granted:quote:1"
            },
            "player": "$controller"
        });
        assert!(parse_resolve_targeted_attack_die_copy_spec(6, &n27).is_ok());

        let n28 = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "count": 1,
            "entry_sacrifice_power_life_draw": {"optional": false, "schema_version": 1},
            "exclude_ref": "$source.zone_object",
            "players": ["$controller"],
            "predicate": sample_predicate(),
            "prompt": "Choose another creature you control to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(parse_entry_sacrifice_power_life_draw_spec(6, &n28).is_ok());

        let n29 = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "controller_sacrifice_toughness_life": {"schema_version": 1},
            "count": 1,
            "players": ["$controller"],
            "predicate": sample_predicate(),
            "prompt": "Choose one of your creatures to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(parse_controller_sacrifice_toughness_life_spec(6, &n29).is_ok());

        let n30 = json!({
            "op": "opponent_total_mana_exile_scan",
            "minimum_total": 5,
            "player": "$controller",
            "schema_version": 20,
            "scope": "opponents_total_mana_free_cast"
        });
        assert!(parse_opponent_total_mana_exile_scan_spec(6, &n30).is_ok());
    }

    #[test]
    fn parses_specs_31_to_35() {
        let n31 = json!({
            "categories": ["card"],
            "count": 1,
            "entry_x_mana_value_limit": {
                "ceiling": {
                    "coefficient": 1,
                    "kind": "source_entry_x_amount",
                    "schema_version": 1
                },
                "schema_version": 1
            },
            "owner_relation": "you",
            "types_any": ["artifact", "creature"],
            "zones": ["graveyard"]
        });
        assert!(parse_entry_x_mana_value_limit_target_spec(6, &n31).is_ok());

        let n32 = json!({
            "op": "choose_option",
            "hand_or_library_top_creature_reveal": {"schema_version": 1},
            "player": "$controller"
        });
        assert!(parse_hand_or_library_top_creature_reveal_spec(6, &n32).is_ok());

        let n33 = json!({
            "op": "choose_objects",
            "counter_put_linked_exile_reanimate": 1
        });
        assert!(parse_counter_put_linked_exile_reanimate_spec(6, &n33).is_ok());

        let n34 = json!({
            "op": "mixed_target_life_discard_damage_counters",
            "player": "$controller",
            "schema_version": 1,
            "source": "$source"
        });
        assert!(parse_mixed_target_life_discard_damage_counters_spec(6, &n34).is_ok());

        let n35 = json!({
            "op": "exile_each_library_top_private_free_play",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_exile_each_library_top_private_free_play_spec(6, &n35).is_ok());
    }

    #[test]
    fn parses_specs_36_to_40() {
        let n36 = json!({
            "op": "choose_eye_for_an_eye_source",
            "schema_version": 1
        });
        assert!(parse_choose_eye_for_an_eye_source_spec(6, &n36).is_ok());

        let n37 = json!({
            "op": "choose_objects",
            "opponent_greatest_power_exile": {"opponent": "$target.0", "schema_version": 1},
            "player": "$controller"
        });
        assert!(parse_opponent_greatest_power_exile_spec(6, &n37).is_ok());

        let n38 = json!({
            "op": "choose_option",
            "options": [
                {"id": "draw", "label": "Draw step"},
                {"id": "main", "label": "Main phase"},
                {"id": "combat", "label": "Combat phase"}
            ],
            "player": "$context.player",
            "upkeep_skip_choice": 1
        });
        assert!(parse_upkeep_skip_choice_spec(6, &n38).is_ok());

        let n39 = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "count": 1,
            "grant_linked_normal_play": true,
            "hidden": true,
            "players": ["$context.target"],
            "predicate": sample_predicate(),
            "prompt": "Choose a card from your hand to exile.",
            "target": "$context.target",
            "then": "exile",
            "zone": "hand"
        });
        assert!(parse_grant_linked_normal_play_spec(6, &n39).is_ok());

        let n40 = json!({
            "op": "choose_objects",
            "bounce_power_counters_version": 1,
            "bounce_power_counters": {
                "controller": "$controller",
                "counter_name": "+1/+1",
                "exclude_source": true,
                "optional": true
            }
        });
        assert!(parse_bounce_power_counters_spec(6, &n40).is_ok());
    }

    #[test]
    fn rejects_pre_v6_schema_versions() {
        let eye = json!({"op": "choose_eye_for_an_eye_source", "schema_version": 1});
        assert!(parse_choose_eye_for_an_eye_source_spec(5, &eye).is_err());

        let suspend = json!({
            "op": "counter_stack_target",
            "counter_destination": "exile_with_suspend",
            "stack": "$target.0"
        });
        assert!(parse_counter_exile_with_suspend_spec(5, &suspend).is_err());

        let therapy = json!({
            "op": "cabal_therapy_named_nonland_hand_discard",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_named_nonland_hand_discard_spec(0, &therapy).is_err());
    }

    #[test]
    fn rejects_unknown_keys_and_wrong_discriminators() {
        let extra = json!({
            "op": "choose_eye_for_an_eye_source",
            "schema_version": 1,
            "unexpected": true
        });
        assert!(parse_choose_eye_for_an_eye_source_spec(6, &extra).is_err());

        let bad_suspend = json!({
            "op": "counter_stack_target",
            "counter_destination": "graveyard",
            "stack": "$target.0"
        });
        assert!(parse_counter_exile_with_suspend_spec(6, &bad_suspend).is_err());

        let bad_op = json!({
            "op": "wrong_op",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_mill_four_draw_creatures_spec(6, &bad_op).is_err());
    }
}
