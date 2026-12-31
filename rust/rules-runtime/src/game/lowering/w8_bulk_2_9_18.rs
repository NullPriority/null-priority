//! W8_HOOKLIST:
//! Additive Wave 8W zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 18)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `6` or `7`,
//! sorted by `oracle_id` ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8w_14_bulk_2_9_18.json`).
//!
//! Covered families (45 total):
//!  1. `ability.static.enchant.v1` (622d783d-4201-4769-8a0f-442b358d8bf1) -> `AbilityStaticEnchantV1Spec`
//!  2. `ability.activated.mana.fixed-output.v1` (622e2561-48b1-4aca-9abb-9a3c284dcceb) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  3. `casting.lifecycle.fixed-public.v1` (622fbc01-9099-4b6c-b2ce-e41247fc7355) -> `CastingLifecycleFixedPublicV1Spec`
//!  4. `linked_exile_return` (6230c179-0263-4fa4-b0ff-f2cb621de147) -> `LinkedExileReturnSpec`
//!  5. `life` (6237896e-f033-41b2-9943-670f1becb582) -> `LifeSpec`
//!  6. `damage` (623c1873-cd83-4a5f-b391-fd0d2bb89061) -> `DamageSpec`
//!  7. `apply_source_characteristics_until_end_of_turn` (623d9db1-a3af-4a1c-9643-975de364e073) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!  8. `life__62511d43` (62511d43-8eaf-405a-9c81-7bd593d3a01e) -> `Life62511d43Spec`
//!  9. `combat_damage_zone_result` (626b85f8-8889-46e6-9659-460bac79ae9b) -> `CombatDamageZoneResultSpec`
//! 10. `set_life_total` (62705a41-7c4d-4e6c-85b0-36a9d27ab5ae) -> `SetLifeTotalSpec`
//! 11. `ability.activated.mana.fixed-output.v1__6276a985` (6276a985-7630-476d-a94f-6c6adc88f6c4) -> `AbilityActivatedManaFixedOutputV16276a985Spec`
//! 12. `give_control` (627c9546-85b0-4b4d-93c6-e2ca8c3adf4f) -> `GiveControlSpec`
//! 13. `lose_life` (627e9668-5e1c-4ab6-83f4-612a42d0afce) -> `LoseLifeSpec`
//! 14. `ability.static.declaration-restriction.v1` (6283e5ca-9924-478b-89a5-36924accb9aa) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 15. `return_cycling_permanent_cards_from_graveyard` (62855d00-4a6b-45a5-a1c0-2e7699e821cb) -> `ReturnCyclingPermanentCardsFromGraveyardSpec`
//! 16. `damage_fixed_set` (62879f3d-ed6d-4004-8196-f3fd7f614695) -> `DamageFixedSetSpec`
//! 17. `apply_source_characteristics_until_end_of_turn__6288865d` (6288865d-7f64-411f-a044-ca350cf6fb8d) -> `ApplySourceCharacteristicsUntilEndOfTurn6288865dSpec`
//! 18. `continuous.anthem.live-quantity.v1` (6288c0cb-cf32-4ae9-abf0-104ec71654fa) -> `ContinuousAnthemLiveQuantityV1Spec`
//! 19. `exile` (629133e2-af20-4107-bc82-11ba32d5e2a6) -> `ExileSpec`
//! 20. `continuous.ability.fixed-query-grant.v1` (6299d18e-a6a7-414c-85c0-d57a8e7d2627) -> `ContinuousAbilityFixedQueryGrantV1Spec`
//! 21. `reveal_until_library_selection` (62ad15f1-ee51-4991-8e52-06a3cbd8f395) -> `RevealUntilLibrarySelectionSpec`
//! 22. `modify_stats_until_end_of_turn` (62aedf66-1fac-450c-a05e-01015543458e) -> `ModifyStatsUntilEndOfTurnSpec`
//! 23. `exile_permanent` (62ca69ed-ebd3-4e84-b17a-4bcc9488f8b3) -> `ExilePermanentSpec`
//! 24. `life__62d1300f` (62d1300f-2b76-42b9-8e6c-f920712cd547) -> `Life62d1300fSpec`
//! 25. `spell` (62d18d2b-fa68-49cd-b62d-803728ddfa8b) -> `SpellSpec`
//! 26. `active_opponent_graveyard_entry` (62d394e1-6e7d-4703-8fd8-494f0f043876) -> `ActiveOpponentGraveyardEntrySpec`
//! 27. `ability.static.enchant.v1__62d8c8c8` (62d8c8c8-bc24-42f2-9e2e-9efd08e47bb1) -> `AbilityStaticEnchantV162d8c8c8Spec`
//! 28. `destroy_all` (62e44e0d-eda0-4275-8367-49dab9a087c3) -> `DestroyAllSpec`
//! 29. `place_counters` (62e7e7b1-9887-4d15-b0e5-a8ddc711bd88) -> `PlaceCountersSpec`
//! 30. `untap` (62f6baba-da3b-45b8-a3c1-efb75763cca8) -> `UntapSpec`
//! 31. `fixed_library_selection` (6307ec34-bef6-4ac6-a363-f9bef0d03b3b) -> `FixedLibrarySelectionSpec`
//! 32. `put_card_from_hand` (630eab2b-c1fd-46bb-8ae0-ff837e46db1c) -> `PutCardFromHandSpec`
//! 33. `damage__63136274` (63136274-df97-49ae-9efe-1385410e744b) -> `Damage63136274Spec`
//! 34. `grant_target_graveyard_escape` (6316158c-2f66-4dc4-b78c-c6ff7c39bb77) -> `GrantTargetGraveyardEscapeSpec`
//! 35. `draw` (63193ad4-bbd2-4cc3-98e2-9f6b985e8ae7) -> `DrawSpec`
//! 36. `draw__631eb3e9` (631eb3e9-a3e0-4341-ad2d-e79142ce537d) -> `Draw631eb3e9Spec`
//! 37. `offer_optional_effect` (633849f6-fad7-49d7-8bf5-2a3a4510965f) -> `OfferOptionalEffectSpec`
//! 38. `continuous.characteristics.fixed-public-state.v2` (63394e24-a456-4cc6-9885-8c62447b050a) -> `ContinuousCharacteristicsFixedPublicStateV2Spec`
//! 39. `damage__633a0919` (633a0919-9ac3-4645-8f0b-3f00c198db79) -> `Damage633a0919Spec`
//! 40. `damage__633ad9e2` (633ad9e2-9f55-4a1c-9248-661ad4b0e1dc) -> `Damage633ad9e2Spec`
//! 41. `modification.activation-cost.fixed-generic.v1` (63439f19-01e5-4ae1-9841-90493d62d0c8) -> `ModificationActivationCostFixedGenericV1Spec`
//! 42. `offer_optional_counter_placement` (6343cf6f-b1e3-49ce-8933-8fe6c9dc83f3) -> `OfferOptionalCounterPlacementSpec`
//! 43. `ability.activated.mana.fixed-output.v1__634a61a1` (634a61a1-47a4-4a23-b138-fb487e6a7cba) -> `AbilityActivatedManaFixedOutputV1634a61a1Spec`
//! 44. `ability.static.enchant.v1__634d0256` (634d0256-849d-4ef7-b070-b6b8f3242e00) -> `AbilityStaticEnchantV1634d0256Spec`
//! 45. `activation.catalog.pinned.v1` (634d5009-cbf3-44cb-8c15-7057f501a210) -> `ActivationCatalogPinnedV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_18;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "ability.static.enchant.v1" => super::w8_bulk_2_9_18::parse_ability_static_enchant_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_18::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "casting.lifecycle.fixed-public.v1" => super::w8_bulk_2_9_18::parse_casting_lifecycle_fixed_public_v1_spec(ctx.schema_version, node)
//!      - "linked_exile_return" => super::w8_bulk_2_9_18::parse_linked_exile_return_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_18::parse_life_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_18::parse_damage_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_18::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "life__62511d43" => super::w8_bulk_2_9_18::parse_life_62511d43_spec(ctx.schema_version, node)
//!      - "combat_damage_zone_result" => super::w8_bulk_2_9_18::parse_combat_damage_zone_result_spec(ctx.schema_version, node)
//!      - "set_life_total" => super::w8_bulk_2_9_18::parse_set_life_total_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__6276a985" => super::w8_bulk_2_9_18::parse_ability_activated_mana_fixed_output_v1_6276a985_spec(ctx.schema_version, node)
//!      - "give_control" => super::w8_bulk_2_9_18::parse_give_control_spec(ctx.schema_version, node)
//!      - "lose_life" => super::w8_bulk_2_9_18::parse_lose_life_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_18::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "return_cycling_permanent_cards_from_graveyard" => super::w8_bulk_2_9_18::parse_return_cycling_permanent_cards_from_graveyard_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_2_9_18::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn__6288865d" => super::w8_bulk_2_9_18::parse_apply_source_characteristics_until_end_of_turn_6288865d_spec(ctx.schema_version, node)
//!      - "continuous.anthem.live-quantity.v1" => super::w8_bulk_2_9_18::parse_continuous_anthem_live_quantity_v1_spec(ctx.schema_version, node)
//!      - "exile" => super::w8_bulk_2_9_18::parse_exile_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-grant.v1" => super::w8_bulk_2_9_18::parse_continuous_ability_fixed_query_grant_v1_spec(ctx.schema_version, node)
//!      - "reveal_until_library_selection" => super::w8_bulk_2_9_18::parse_reveal_until_library_selection_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_18::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "exile_permanent" => super::w8_bulk_2_9_18::parse_exile_permanent_spec(ctx.schema_version, node)
//!      - "life__62d1300f" => super::w8_bulk_2_9_18::parse_life_62d1300f_spec(ctx.schema_version, node)
//!      - "spell" => super::w8_bulk_2_9_18::parse_spell_spec(ctx.schema_version, node)
//!      - "active_opponent_graveyard_entry" => super::w8_bulk_2_9_18::parse_active_opponent_graveyard_entry_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1__62d8c8c8" => super::w8_bulk_2_9_18::parse_ability_static_enchant_v1_62d8c8c8_spec(ctx.schema_version, node)
//!      - "destroy_all" => super::w8_bulk_2_9_18::parse_destroy_all_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_18::parse_place_counters_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_2_9_18::parse_untap_spec(ctx.schema_version, node)
//!      - "fixed_library_selection" => super::w8_bulk_2_9_18::parse_fixed_library_selection_spec(ctx.schema_version, node)
//!      - "put_card_from_hand" => super::w8_bulk_2_9_18::parse_put_card_from_hand_spec(ctx.schema_version, node)
//!      - "damage__63136274" => super::w8_bulk_2_9_18::parse_damage_63136274_spec(ctx.schema_version, node)
//!      - "grant_target_graveyard_escape" => super::w8_bulk_2_9_18::parse_grant_target_graveyard_escape_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_18::parse_draw_spec(ctx.schema_version, node)
//!      - "draw__631eb3e9" => super::w8_bulk_2_9_18::parse_draw_631eb3e9_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_18::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-state.v2" => super::w8_bulk_2_9_18::parse_continuous_characteristics_fixed_public_state_v2_spec(ctx.schema_version, node)
//!      - "damage__633a0919" => super::w8_bulk_2_9_18::parse_damage_633a0919_spec(ctx.schema_version, node)
//!      - "damage__633ad9e2" => super::w8_bulk_2_9_18::parse_damage_633ad9e2_spec(ctx.schema_version, node)
//!      - "modification.activation-cost.fixed-generic.v1" => super::w8_bulk_2_9_18::parse_modification_activation_cost_fixed_generic_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_counter_placement" => super::w8_bulk_2_9_18::parse_offer_optional_counter_placement_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__634a61a1" => super::w8_bulk_2_9_18::parse_ability_activated_mana_fixed_output_v1_634a61a1_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1__634d0256" => super::w8_bulk_2_9_18::parse_ability_static_enchant_v1_634d0256_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_18::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_18_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_18_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_18_SCHEMA_VERSION}, got {schema_version}"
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
            "{label} keys mismatch: expected {exp:?}, got {got:?}"
        )));
    }
    Ok(map)
}

fn parse_strict_typed<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    expected_keys: &[&str],
    expected_tag: (&str, &str),
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    let tag_val = map
        .get(expected_tag.0)
        .and_then(Value::as_str)
        .unwrap_or_default();
    if tag_val != expected_tag.1 {
        return Err(LoweringError::native(format!(
            "{label} expected {}={:?}, got {tag_val:?}",
            expected_tag.0, expected_tag.1
        )));
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const ABILITY_STATIC_ENCHANT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CASTING_LIFECYCLE_FIXED_PUBLIC_V1_KEYS: &[&str] = &["event", "handler_id", "lifecycle", "requires_complete_card_program", "schema_version"];
const LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const LIFE_KEYS: &[&str] = &["delta", "op", "player"];
const DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "schema_version"];
const LIFE_62511D43_KEYS: &[&str] = &["delta", "op", "player"];
const COMBAT_DAMAGE_ZONE_RESULT_KEYS: &[&str] = &["action", "count", "op"];
const SET_LIFE_TOTAL_KEYS: &[&str] = &["op", "schema_version", "scope", "value"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_6276A985_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const GIVE_CONTROL_KEYS: &[&str] = &["card", "controller", "op", "schema_version", "source"];
const LOSE_LIFE_KEYS: &[&str] = &["amount", "op", "player"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const RETURN_CYCLING_PERMANENT_CARDS_FROM_GRAVEYARD_KEYS: &[&str] = &["cycling_gy_batch_return", "cycling_gy_batch_return_version", "op"];
const DAMAGE_FIXED_SET_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_6288865D_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const CONTINUOUS_ANTHEM_LIVE_QUANTITY_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const EXILE_KEYS: &[&str] = &["card", "cast_spell_suspend_version", "op"];
const CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const REVEAL_UNTIL_LIBRARY_SELECTION_KEYS: &[&str] = &["entry_tapped", "op", "player", "predicate_groups", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selection", "stop_count"];
const MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const EXILE_PERMANENT_KEYS: &[&str] = &["card", "op"];
const LIFE_62D1300F_KEYS: &[&str] = &["delta", "op", "player"];
const SPELL_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const ACTIVE_OPPONENT_GRAVEYARD_ENTRY_KEYS: &[&str] = &["active_opponent_graveyard_entry_version", "card", "controller", "exile_at_next_end_step", "goad", "grant_haste", "op", "opponent", "tapped"];
const ABILITY_STATIC_ENCHANT_V1_62D8C8C8_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const DESTROY_ALL_KEYS: &[&str] = &["op", "set", "source"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const UNTAP_KEYS: &[&str] = &["card", "op"];
const FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const PUT_CARD_FROM_HAND_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const DAMAGE_63136274_KEYS: &[&str] = &["amount", "op", "source", "target"];
const GRANT_TARGET_GRAVEYARD_ESCAPE_KEYS: &[&str] = &["card", "op", "schema_version"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const DRAW_631EB3E9_KEYS: &[&str] = &["count", "op", "player", "private"];
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V2_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const DAMAGE_633A0919_KEYS: &[&str] = &["amount", "op", "source", "target"];
const DAMAGE_633AD9E2_KEYS: &[&str] = &["amount", "op", "source", "target"];
const MODIFICATION_ACTIVATION_COST_FIXED_GENERIC_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const OFFER_OPTIONAL_COUNTER_PLACEMENT_KEYS: &[&str] = &["effect", "op", "player"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_634A61A1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_ENCHANT_V1_634D0256_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `ability.static.enchant.v1` (622d783d-4201-4769-8a0f-442b358d8bf1, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_ENCHANT_V1_KEYS,
        ("handler_id", "ability.static.enchant.v1"),
        "ability.static.enchant.v1",
    )
}

//  2. `ability.activated.mana.fixed-output.v1` (622e2561-48b1-4aca-9abb-9a3c284dcceb, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

//  3. `casting.lifecycle.fixed-public.v1` (622fbc01-9099-4b6c-b2ce-e41247fc7355, `static:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingLifecycleFixedPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub lifecycle: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_lifecycle_fixed_public_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingLifecycleFixedPublicV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_LIFECYCLE_FIXED_PUBLIC_V1_KEYS,
        ("handler_id", "casting.lifecycle.fixed-public.v1"),
        "casting.lifecycle.fixed-public.v1",
    )
}

//  4. `linked_exile_return` (6230c179-0263-4fa4-b0ff-f2cb621de147, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

pub fn parse_linked_exile_return_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LinkedExileReturnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LINKED_EXILE_RETURN_KEYS,
        ("op", "linked_exile_return"),
        "linked_exile_return",
    )
}

//  5. `life` (6237896e-f033-41b2-9943-670f1becb582, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LifeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LIFE_KEYS,
        ("op", "life"),
        "life",
    )
}

//  6. `damage` (623c1873-cd83-4a5f-b391-fd0d2bb89061, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_KEYS,
        ("op", "damage"),
        "damage",
    )
}

//  7. `apply_source_characteristics_until_end_of_turn` (623d9db1-a3af-4a1c-9643-975de364e073, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn",
    )
}

//  8. `life__62511d43` (62511d43-8eaf-405a-9c81-7bd593d3a01e, `ability:granted:front:n2:quote:1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life62511d43Spec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_life_62511d43_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Life62511d43Spec> {
    parse_strict_typed(
        schema_version,
        value,
        LIFE_62511D43_KEYS,
        ("op", "life"),
        "life__62511d43",
    )
}

//  9. `combat_damage_zone_result` (626b85f8-8889-46e6-9659-460bac79ae9b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageZoneResultSpec {
    pub action: String,
    pub count: i64,
    pub op: String,
}

pub fn parse_combat_damage_zone_result_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CombatDamageZoneResultSpec> {
    parse_strict_typed(
        schema_version,
        value,
        COMBAT_DAMAGE_ZONE_RESULT_KEYS,
        ("op", "combat_damage_zone_result"),
        "combat_damage_zone_result",
    )
}

// 10. `set_life_total` (62705a41-7c4d-4e6c-85b0-36a9d27ab5ae, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetLifeTotalSpec {
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
    pub value: Value,
}

pub fn parse_set_life_total_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SetLifeTotalSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SET_LIFE_TOTAL_KEYS,
        ("op", "set_life_total"),
        "set_life_total",
    )
}

// 11. `ability.activated.mana.fixed-output.v1__6276a985` (6276a985-7630-476d-a94f-6c6adc88f6c4, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV16276a985Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_6276a985_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV16276a985Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_6276A985_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1__6276a985",
    )
}

// 12. `give_control` (627c9546-85b0-4b4d-93c6-e2ca8c3adf4f, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiveControlSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_give_control_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GiveControlSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GIVE_CONTROL_KEYS,
        ("op", "give_control"),
        "give_control",
    )
}

// 13. `lose_life` (627e9668-5e1c-4ab6-83f4-612a42d0afce, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LoseLifeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LOSE_LIFE_KEYS,
        ("op", "lose_life"),
        "lose_life",
    )
}

// 14. `ability.static.declaration-restriction.v1` (6283e5ca-9924-478b-89a5-36924accb9aa, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1",
    )
}

// 15. `return_cycling_permanent_cards_from_graveyard` (62855d00-4a6b-45a5-a1c0-2e7699e821cb, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnCyclingPermanentCardsFromGraveyardSpec {
    pub cycling_gy_batch_return: Value,
    pub cycling_gy_batch_return_version: i64,
    pub op: String,
}

pub fn parse_return_cycling_permanent_cards_from_graveyard_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReturnCyclingPermanentCardsFromGraveyardSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETURN_CYCLING_PERMANENT_CARDS_FROM_GRAVEYARD_KEYS,
        ("op", "return_cycling_permanent_cards_from_graveyard"),
        "return_cycling_permanent_cards_from_graveyard",
    )
}

// 16. `damage_fixed_set` (62879f3d-ed6d-4004-8196-f3fd7f614695, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_role_damage: Value,
    pub op: String,
    pub source: String,
}

pub fn parse_damage_fixed_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFixedSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_FIXED_SET_KEYS,
        ("op", "damage_fixed_set"),
        "damage_fixed_set",
    )
}

// 17. `apply_source_characteristics_until_end_of_turn__6288865d` (6288865d-7f64-411f-a044-ca350cf6fb8d, `ability:ab4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn6288865dSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub power: i64,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_6288865d_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn6288865dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_6288865D_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn__6288865d",
    )
}

// 18. `continuous.anthem.live-quantity.v1` (6288c0cb-cf32-4ae9-abf0-104ec71654fa, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemLiveQuantityV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_anthem_live_quantity_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAnthemLiveQuantityV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ANTHEM_LIVE_QUANTITY_V1_KEYS,
        ("handler_id", "continuous.anthem.live-quantity.v1"),
        "continuous.anthem.live-quantity.v1",
    )
}

// 19. `exile` (629133e2-af20-4107-bc82-11ba32d5e2a6, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSpec {
    pub card: String,
    pub cast_spell_suspend_version: i64,
    pub op: String,
}

pub fn parse_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_KEYS,
        ("op", "exile"),
        "exile",
    )
}

// 20. `continuous.ability.fixed-query-grant.v1` (6299d18e-a6a7-414c-85c0-d57a8e7d2627, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_KEYS,
        ("handler_id", "continuous.ability.fixed-query-grant.v1"),
        "continuous.ability.fixed-query-grant.v1",
    )
}

// 21. `reveal_until_library_selection` (62ad15f1-ee51-4991-8e52-06a3cbd8f395, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub op: String,
    pub player: String,
    pub predicate_groups: Value,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selection: String,
    pub stop_count: i64,
}

pub fn parse_reveal_until_library_selection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealUntilLibrarySelectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REVEAL_UNTIL_LIBRARY_SELECTION_KEYS,
        ("op", "reveal_until_library_selection"),
        "reveal_until_library_selection",
    )
}

// 22. `modify_stats_until_end_of_turn` (62aedf66-1fac-450c-a05e-01015543458e, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: Value,
    pub toughness: i64,
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFY_STATS_UNTIL_END_OF_TURN_KEYS,
        ("op", "modify_stats_until_end_of_turn"),
        "modify_stats_until_end_of_turn",
    )
}

// 23. `exile_permanent` (62ca69ed-ebd3-4e84-b17a-4bcc9488f8b3, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_exile_permanent_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExilePermanentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_PERMANENT_KEYS,
        ("op", "exile_permanent"),
        "exile_permanent",
    )
}

// 24. `life__62d1300f` (62d1300f-2b76-42b9-8e6c-f920712cd547, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life62d1300fSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_life_62d1300f_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Life62d1300fSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LIFE_62D1300F_KEYS,
        ("op", "life"),
        "life__62d1300f",
    )
}

// 25. `spell` (62d18d2b-fa68-49cd-b62d-803728ddfa8b, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellSpec {
    pub ability_id: String,
    pub active_zones: Value,
    pub capability_dependencies: Value,
    pub choices: Value,
    pub continuous_effects: Value,
    pub copy_behavior: Value,
    pub costs: Value,
    pub delayed_effects: Value,
    pub durations: Value,
    pub effect_nodes: Value,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Value,
    pub modes: Value,
    pub prevention_effects: Value,
    pub replacement_effects: Value,
    pub residual_ids: Value,
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Value,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Value,
    pub trust_closure: Value,
    pub zone_permissions: Value,
}

pub fn parse_spell_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SpellSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SPELL_KEYS,
        ("kind", "spell"),
        "spell",
    )
}

// 26. `active_opponent_graveyard_entry` (62d394e1-6e7d-4703-8fd8-494f0f043876, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActiveOpponentGraveyardEntrySpec {
    pub active_opponent_graveyard_entry_version: i64,
    pub card: String,
    pub controller: String,
    pub exile_at_next_end_step: bool,
    pub goad: bool,
    pub grant_haste: bool,
    pub op: String,
    pub opponent: String,
    pub tapped: bool,
}

pub fn parse_active_opponent_graveyard_entry_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActiveOpponentGraveyardEntrySpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVE_OPPONENT_GRAVEYARD_ENTRY_KEYS,
        ("op", "active_opponent_graveyard_entry"),
        "active_opponent_graveyard_entry",
    )
}

// 27. `ability.static.enchant.v1__62d8c8c8` (62d8c8c8-bc24-42f2-9e2e-9efd08e47bb1, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV162d8c8c8Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_62d8c8c8_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV162d8c8c8Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_ENCHANT_V1_62D8C8C8_KEYS,
        ("handler_id", "ability.static.enchant.v1"),
        "ability.static.enchant.v1__62d8c8c8",
    )
}

// 28. `destroy_all` (62e44e0d-eda0-4275-8367-49dab9a087c3, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroyAllSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_ALL_KEYS,
        ("op", "destroy_all"),
        "destroy_all",
    )
}

// 29. `place_counters` (62e7e7b1-9887-4d15-b0e5-a8ddc711bd88, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 30. `untap` (62f6baba-da3b-45b8-a3c1-efb75763cca8, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_untap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UntapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        UNTAP_KEYS,
        ("op", "untap"),
        "untap",
    )
}

// 31. `fixed_library_selection` (6307ec34-bef6-4ac6-a363-f9bef0d03b3b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Value,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_LIBRARY_SELECTION_KEYS,
        ("op", "fixed_library_selection"),
        "fixed_library_selection",
    )
}

// 32. `put_card_from_hand` (630eab2b-c1fd-46bb-8ae0-ff837e46db1c, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpec {
    pub op: String,
    pub player: String,
    pub query: Value,
    pub tapped: bool,
}

pub fn parse_put_card_from_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PutCardFromHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PUT_CARD_FROM_HAND_KEYS,
        ("op", "put_card_from_hand"),
        "put_card_from_hand",
    )
}

// 33. `damage__63136274` (63136274-df97-49ae-9efe-1385410e744b, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage63136274Spec {
    pub amount: Value,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_63136274_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Damage63136274Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_63136274_KEYS,
        ("op", "damage"),
        "damage__63136274",
    )
}

// 34. `grant_target_graveyard_escape` (6316158c-2f66-4dc4-b78c-c6ff7c39bb77, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardEscapeSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_grant_target_graveyard_escape_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantTargetGraveyardEscapeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GRANT_TARGET_GRAVEYARD_ESCAPE_KEYS,
        ("op", "grant_target_graveyard_escape"),
        "grant_target_graveyard_escape",
    )
}

// 35. `draw` (63193ad4-bbd2-4cc3-98e2-9f6b985e8ae7, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_KEYS,
        ("op", "draw"),
        "draw",
    )
}

// 36. `draw__631eb3e9` (631eb3e9-a3e0-4341-ad2d-e79142ce537d, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw631eb3e9Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_631eb3e9_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Draw631eb3e9Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_631EB3E9_KEYS,
        ("op", "draw"),
        "draw__631eb3e9",
    )
}

// 37. `offer_optional_effect` (633849f6-fad7-49d7-8bf5-2a3a4510965f, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

// 38. `continuous.characteristics.fixed-public-state.v2` (63394e24-a456-4cc6-9885-8c62447b050a, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_state_v2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V2_KEYS,
        ("handler_id", "continuous.characteristics.fixed-public-state.v2"),
        "continuous.characteristics.fixed-public-state.v2",
    )
}

// 39. `damage__633a0919` (633a0919-9ac3-4645-8f0b-3f00c198db79, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage633a0919Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_633a0919_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Damage633a0919Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_633A0919_KEYS,
        ("op", "damage"),
        "damage__633a0919",
    )
}

// 40. `damage__633ad9e2` (633ad9e2-9f55-4a1c-9248-661ad4b0e1dc, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage633ad9e2Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_633ad9e2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Damage633ad9e2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_633AD9E2_KEYS,
        ("op", "damage"),
        "damage__633ad9e2",
    )
}

// 41. `modification.activation-cost.fixed-generic.v1` (63439f19-01e5-4ae1-9841-90493d62d0c8, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostFixedGenericV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_modification_activation_cost_fixed_generic_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModificationActivationCostFixedGenericV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFICATION_ACTIVATION_COST_FIXED_GENERIC_V1_KEYS,
        ("handler_id", "modification.activation-cost.fixed-generic.v1"),
        "modification.activation-cost.fixed-generic.v1",
    )
}

// 42. `offer_optional_counter_placement` (6343cf6f-b1e3-49ce-8933-8fe6c9dc83f3, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalCounterPlacementSpec {
    pub effect: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_counter_placement_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalCounterPlacementSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_COUNTER_PLACEMENT_KEYS,
        ("op", "offer_optional_counter_placement"),
        "offer_optional_counter_placement",
    )
}

// 43. `ability.activated.mana.fixed-output.v1__634a61a1` (634a61a1-47a4-4a23-b138-fb487e6a7cba, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1634a61a1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_634a61a1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1634a61a1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_634A61A1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1__634a61a1",
    )
}

// 44. `ability.static.enchant.v1__634d0256` (634d0256-849d-4ef7-b070-b6b8f3242e00, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1634d0256Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_634d0256_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV1634d0256Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_ENCHANT_V1_634D0256_KEYS,
        ("handler_id", "ability.static.enchant.v1"),
        "ability.static.enchant.v1__634d0256",
    )
}

// 45. `activation.catalog.pinned.v1` (634d5009-cbf3-44cb-8c15-7057f501a210, `ability:catalog:front:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// ---------------------------------------------------------------------------
// Unified Family Dispatch (45 families)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2918Spec {
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    CastingLifecycleFixedPublicV1(CastingLifecycleFixedPublicV1Spec),
    LinkedExileReturn(LinkedExileReturnSpec),
    Life(LifeSpec),
    Damage(DamageSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    Life62511d43(Life62511d43Spec),
    CombatDamageZoneResult(CombatDamageZoneResultSpec),
    SetLifeTotal(SetLifeTotalSpec),
    AbilityActivatedManaFixedOutputV16276a985(AbilityActivatedManaFixedOutputV16276a985Spec),
    GiveControl(GiveControlSpec),
    LoseLife(LoseLifeSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ReturnCyclingPermanentCardsFromGraveyard(ReturnCyclingPermanentCardsFromGraveyardSpec),
    DamageFixedSet(DamageFixedSetSpec),
    ApplySourceCharacteristicsUntilEndOfTurn6288865d(ApplySourceCharacteristicsUntilEndOfTurn6288865dSpec),
    ContinuousAnthemLiveQuantityV1(ContinuousAnthemLiveQuantityV1Spec),
    Exile(ExileSpec),
    ContinuousAbilityFixedQueryGrantV1(ContinuousAbilityFixedQueryGrantV1Spec),
    RevealUntilLibrarySelection(RevealUntilLibrarySelectionSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ExilePermanent(ExilePermanentSpec),
    Life62d1300f(Life62d1300fSpec),
    Spell(SpellSpec),
    ActiveOpponentGraveyardEntry(ActiveOpponentGraveyardEntrySpec),
    AbilityStaticEnchantV162d8c8c8(AbilityStaticEnchantV162d8c8c8Spec),
    DestroyAll(DestroyAllSpec),
    PlaceCounters(PlaceCountersSpec),
    Untap(UntapSpec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    PutCardFromHand(PutCardFromHandSpec),
    Damage63136274(Damage63136274Spec),
    GrantTargetGraveyardEscape(GrantTargetGraveyardEscapeSpec),
    Draw(DrawSpec),
    Draw631eb3e9(Draw631eb3e9Spec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ContinuousCharacteristicsFixedPublicStateV2(ContinuousCharacteristicsFixedPublicStateV2Spec),
    Damage633a0919(Damage633a0919Spec),
    Damage633ad9e2(Damage633ad9e2Spec),
    ModificationActivationCostFixedGenericV1(ModificationActivationCostFixedGenericV1Spec),
    OfferOptionalCounterPlacement(OfferOptionalCounterPlacementSpec),
    AbilityActivatedManaFixedOutputV1634a61a1(AbilityActivatedManaFixedOutputV1634a61a1Spec),
    AbilityStaticEnchantV1634d0256(AbilityStaticEnchantV1634d0256Spec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
}

pub fn dispatch_w8_bulk_2_9_18(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2918Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_18")?;
    match family_key {
        "ability.static.enchant.v1" => Ok(Some(W8Bulk2918Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2918Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "casting.lifecycle.fixed-public.v1" => Ok(Some(W8Bulk2918Spec::CastingLifecycleFixedPublicV1(parse_casting_lifecycle_fixed_public_v1_spec(schema_version, value)?))),
        "linked_exile_return" => Ok(Some(W8Bulk2918Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, value)?))),
        "life" => Ok(Some(W8Bulk2918Spec::Life(parse_life_spec(schema_version, value)?))),
        "damage" => Ok(Some(W8Bulk2918Spec::Damage(parse_damage_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2918Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "life__62511d43" => Ok(Some(W8Bulk2918Spec::Life62511d43(parse_life_62511d43_spec(schema_version, value)?))),
        "combat_damage_zone_result" => Ok(Some(W8Bulk2918Spec::CombatDamageZoneResult(parse_combat_damage_zone_result_spec(schema_version, value)?))),
        "set_life_total" => Ok(Some(W8Bulk2918Spec::SetLifeTotal(parse_set_life_total_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1__6276a985" => Ok(Some(W8Bulk2918Spec::AbilityActivatedManaFixedOutputV16276a985(parse_ability_activated_mana_fixed_output_v1_6276a985_spec(schema_version, value)?))),
        "give_control" => Ok(Some(W8Bulk2918Spec::GiveControl(parse_give_control_spec(schema_version, value)?))),
        "lose_life" => Ok(Some(W8Bulk2918Spec::LoseLife(parse_lose_life_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1" => Ok(Some(W8Bulk2918Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?))),
        "return_cycling_permanent_cards_from_graveyard" => Ok(Some(W8Bulk2918Spec::ReturnCyclingPermanentCardsFromGraveyard(parse_return_cycling_permanent_cards_from_graveyard_spec(schema_version, value)?))),
        "damage_fixed_set" => Ok(Some(W8Bulk2918Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn__6288865d" => Ok(Some(W8Bulk2918Spec::ApplySourceCharacteristicsUntilEndOfTurn6288865d(parse_apply_source_characteristics_until_end_of_turn_6288865d_spec(schema_version, value)?))),
        "continuous.anthem.live-quantity.v1" => Ok(Some(W8Bulk2918Spec::ContinuousAnthemLiveQuantityV1(parse_continuous_anthem_live_quantity_v1_spec(schema_version, value)?))),
        "exile" => Ok(Some(W8Bulk2918Spec::Exile(parse_exile_spec(schema_version, value)?))),
        "continuous.ability.fixed-query-grant.v1" => Ok(Some(W8Bulk2918Spec::ContinuousAbilityFixedQueryGrantV1(parse_continuous_ability_fixed_query_grant_v1_spec(schema_version, value)?))),
        "reveal_until_library_selection" => Ok(Some(W8Bulk2918Spec::RevealUntilLibrarySelection(parse_reveal_until_library_selection_spec(schema_version, value)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2918Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?))),
        "exile_permanent" => Ok(Some(W8Bulk2918Spec::ExilePermanent(parse_exile_permanent_spec(schema_version, value)?))),
        "life__62d1300f" => Ok(Some(W8Bulk2918Spec::Life62d1300f(parse_life_62d1300f_spec(schema_version, value)?))),
        "spell" => Ok(Some(W8Bulk2918Spec::Spell(parse_spell_spec(schema_version, value)?))),
        "active_opponent_graveyard_entry" => Ok(Some(W8Bulk2918Spec::ActiveOpponentGraveyardEntry(parse_active_opponent_graveyard_entry_spec(schema_version, value)?))),
        "ability.static.enchant.v1__62d8c8c8" => Ok(Some(W8Bulk2918Spec::AbilityStaticEnchantV162d8c8c8(parse_ability_static_enchant_v1_62d8c8c8_spec(schema_version, value)?))),
        "destroy_all" => Ok(Some(W8Bulk2918Spec::DestroyAll(parse_destroy_all_spec(schema_version, value)?))),
        "place_counters" => Ok(Some(W8Bulk2918Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?))),
        "untap" => Ok(Some(W8Bulk2918Spec::Untap(parse_untap_spec(schema_version, value)?))),
        "fixed_library_selection" => Ok(Some(W8Bulk2918Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, value)?))),
        "put_card_from_hand" => Ok(Some(W8Bulk2918Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, value)?))),
        "damage__63136274" => Ok(Some(W8Bulk2918Spec::Damage63136274(parse_damage_63136274_spec(schema_version, value)?))),
        "grant_target_graveyard_escape" => Ok(Some(W8Bulk2918Spec::GrantTargetGraveyardEscape(parse_grant_target_graveyard_escape_spec(schema_version, value)?))),
        "draw" => Ok(Some(W8Bulk2918Spec::Draw(parse_draw_spec(schema_version, value)?))),
        "draw__631eb3e9" => Ok(Some(W8Bulk2918Spec::Draw631eb3e9(parse_draw_631eb3e9_spec(schema_version, value)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2918Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?))),
        "continuous.characteristics.fixed-public-state.v2" => Ok(Some(W8Bulk2918Spec::ContinuousCharacteristicsFixedPublicStateV2(parse_continuous_characteristics_fixed_public_state_v2_spec(schema_version, value)?))),
        "damage__633a0919" => Ok(Some(W8Bulk2918Spec::Damage633a0919(parse_damage_633a0919_spec(schema_version, value)?))),
        "damage__633ad9e2" => Ok(Some(W8Bulk2918Spec::Damage633ad9e2(parse_damage_633ad9e2_spec(schema_version, value)?))),
        "modification.activation-cost.fixed-generic.v1" => Ok(Some(W8Bulk2918Spec::ModificationActivationCostFixedGenericV1(parse_modification_activation_cost_fixed_generic_v1_spec(schema_version, value)?))),
        "offer_optional_counter_placement" => Ok(Some(W8Bulk2918Spec::OfferOptionalCounterPlacement(parse_offer_optional_counter_placement_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1__634a61a1" => Ok(Some(W8Bulk2918Spec::AbilityActivatedManaFixedOutputV1634a61a1(parse_ability_activated_mana_fixed_output_v1_634a61a1_spec(schema_version, value)?))),
        "ability.static.enchant.v1__634d0256" => Ok(Some(W8Bulk2918Spec::AbilityStaticEnchantV1634d0256(parse_ability_static_enchant_v1_634d0256_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2918Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 total)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded sample JSON")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let payload = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        assert!(parse_ability_static_enchant_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_18(0, "ability.static.enchant.v1", &payload).is_err());
    }

    #[test]
    fn has_exact_keys_checks_exact_arity_and_membership() {
        let exact: Map<String, Value> = serde_json::from_value(json!({"a": 1, "b": 2})).unwrap();
        assert!(has_exact_keys(&exact, &["a", "b"]));
        assert!(!has_exact_keys(&exact, &["a"]));
        assert!(!has_exact_keys(&exact, &["a", "c"]));
        assert!(!has_exact_keys(&exact, &["a", "b", "c"]));
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut payload = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_ability_static_enchant_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_missing_required_field() {
        let mut payload = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().remove("event");
        assert!(parse_ability_static_enchant_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_ability_static_enchant_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_ability_static_enchant_v1_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_18(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_12() {
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_spec(6, &p).expect("ability.static.enchant.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.static.enchant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityStaticEnchantV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.lifecycle.fixed-public.v1", "lifecycle": {"ability_id": "ab3", "cost_text": "{3}{B}{B}", "counter_count": null, "exile_count": null, "kind": "mayhem", "line_index": 2, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "oracle_line": "Mayhem {3}{B}{B} (You may cast this card from your graveyard for {3}{B}{B} if you discarded it this turn. Timing rules still apply.)", "schema_version": 4}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_lifecycle_fixed_public_v1_spec(6, &p).expect("casting.lifecycle.fixed-public.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "casting.lifecycle.fixed-public.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::CastingLifecycleFixedPublicV1(spec));
        let p = sample_payload(r##"{"binding_id": "blink:103e6d66de26e61137a1e97b", "cards": "$event.permanent_object", "op": "linked_exile_return", "phase": "exile", "spec": {"controller": "owner", "entry_counters": [], "keywords": [], "schema_version": 2, "tapped": false, "timing": "source_departure"}}"##);
        let spec = parse_linked_exile_return_spec(6, &p).expect("linked_exile_return");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "linked_exile_return", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::LinkedExileReturn(spec));
        let p = sample_payload(r##"{"delta": {"amount": {"coefficient": 3, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": ["B"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}, "kind": "target_player_public_query_amount", "schema_version": 1, "target_index": 0}, "op": "life", "player": "$controller"}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Life(spec));
        let p = sample_payload(r##"{"amount": 2, "op": "damage", "source": "$source", "target": "$target.0"}"##);
        let spec = parse_damage_spec(6, &p).expect("damage");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Damage(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 12}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"delta": 3, "op": "life", "player": "$controller"}"##);
        let spec = parse_life_62511d43_spec(6, &p).expect("life__62511d43");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "life__62511d43", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Life62511d43(spec));
        let p = sample_payload(r##"{"action": "recruit", "count": 7, "op": "combat_damage_zone_result"}"##);
        let spec = parse_combat_damage_zone_result_spec(6, &p).expect("combat_damage_zone_result");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "combat_damage_zone_result", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::CombatDamageZoneResult(spec));
        let p = sample_payload(r##"{"op": "set_life_total", "schema_version": 1, "scope": "all_active_players", "value": {"kind": "highest", "schema_version": 1}}"##);
        let spec = parse_set_life_total_spec(6, &p).expect("set_life_total");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "set_life_total", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::SetLifeTotal(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_6276a985_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__6276a985");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.activated.mana.fixed-output.v1__6276a985", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityActivatedManaFixedOutputV16276a985(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "controller": "$target.0", "op": "give_control", "schema_version": 1, "source": "$source"}"##);
        let spec = parse_give_control_spec(6, &p).expect("give_control");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "give_control", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::GiveControl(spec));
    }

    #[test]
    fn parses_and_dispatches_families_13_to_24() {
        let p = sample_payload(r##"{"amount": 1, "op": "lose_life", "player": "$context.defending_player"}"##);
        let spec = parse_lose_life_spec(6, &p).expect("lose_life");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "lose_life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::LoseLife(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "source_option", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": ["Token"], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-blocker-subtype-evasion-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"cycling_gy_batch_return": {"controller": "$controller", "destination": "battlefield", "min_targets": 0, "owner_relation": "you", "require_cast": true}, "cycling_gy_batch_return_version": 1, "op": "return_cycling_permanent_cards_from_graveyard"}"##);
        let spec = parse_return_cycling_permanent_cards_from_graveyard_spec(6, &p).expect("return_cycling_permanent_cards_from_graveyard");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "return_cycling_permanent_cards_from_graveyard", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ReturnCyclingPermanentCardsFromGraveyard(spec));
        let p = sample_payload(r##"{"amount": 6, "fixed_target_role_damage": {"amounts": [1, 2, 3], "maximums": [1, 1, 1], "minimums": [1, 1, 1], "schema_version": 1}, "op": "damage_fixed_set", "source": "$source"}"##);
        let spec = parse_damage_fixed_set_spec(6, &p).expect("damage_fixed_set");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "damage_fixed_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::DamageFixedSet(spec));
        let p = sample_payload(r##"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 1, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": 0}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_6288865d_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn__6288865d");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "apply_source_characteristics_until_end_of_turn__6288865d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ApplySourceCharacteristicsUntilEndOfTurn6288865d(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.anthem.live-quantity.v1", "modifier": {"power": 1, "recipient_attack_history": {"kind": "creature_attacked", "schema_version": 1}, "toughness": 0}, "schema_version": 1}"##);
        let spec = parse_continuous_anthem_live_quantity_v1_spec(6, &p).expect("continuous.anthem.live-quantity.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "continuous.anthem.live-quantity.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ContinuousAnthemLiveQuantityV1(spec));
        let p = sample_payload(r##"{"card": "$card", "cast_spell_suspend_version": 2, "op": "exile"}"##);
        let spec = parse_exile_spec(6, &p).expect("exile");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "exile", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Exile(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "commander": true, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_owner"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-grant.v1", "modifier": {"add_ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Whenever you cast a spell from exile, this creature deals damage equal to that spell's mana value to target opponent.", "schema_version": 1, "semantic_key": "6299d18e-a6a7-414c-85c0-d57a8e7d2627:trigger:front:n1:granted"}}]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_fixed_query_grant_v1_spec(6, &p).expect("continuous.ability.fixed-query-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "continuous.ability.fixed-query-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ContinuousAbilityFixedQueryGrantV1(spec));
        let p = sample_payload(r##"{"entry_tapped": false, "op": "reveal_until_library_selection", "player": "$controller", "predicate_groups": [[{"colorless": null, "colors_all": [], "colors_any": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": ["legendary"], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["library"]}]], "remainder_destination": "library_bottom", "remainder_order": "random", "schema_version": 1, "selected_destination": "battlefield", "selection": "matching", "stop_count": 1}"##);
        let spec = parse_reveal_until_library_selection_spec(6, &p).expect("reveal_until_library_selection");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "reveal_until_library_selection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::RevealUntilLibrarySelection(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}, "toughness": 0}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "exile_permanent"}"##);
        let spec = parse_exile_permanent_spec(6, &p).expect("exile_permanent");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "exile_permanent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ExilePermanent(spec));
        let p = sample_payload(r##"{"delta": 3, "op": "life", "player": "$controller"}"##);
        let spec = parse_life_62d1300f_spec(6, &p).expect("life__62d1300f");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "life__62d1300f", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Life62d1300f(spec));
    }

    #[test]
    fn parses_and_dispatches_families_25_to_36() {
        let p = sample_payload(r##"{"ability_id": "spell:front", "active_zones": ["stack"], "capability_dependencies": ["casting.additional_cost.fixed_alternative", "casting.additional_cost.zone_change.fixed_exile"], "choices": [], "continuous_effects": [], "copy_behavior": [], "costs": {"additional_costs": [{"kind": "alternative_additional_cost", "options": [{"choice_field": "exile_cards", "count": 2, "kind": "zone_change", "operation": "exile_one_from_graveyard", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": "$actor", "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["graveyard"]}, "schema_version": 1}, {"kind": "fixed_mana_payment", "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "schema_version": 1}], "schema_version": 1}]}, "delayed_effects": [], "durations": [], "effect_nodes": [], "face_id": "front", "kind": "spell", "label": "Soaring Stoneglider", "linked_ability_ids": [], "modes": [], "prevention_effects": [], "replacement_effects": [], "residual_ids": [], "runtime": {"coverage": ["generated_oracle_ir", "spell_resolution", "fixed-permanent-additional-cost-declaration", "cr-601-casting-spells"], "destination": "battlefield", "event_condition": null, "handlers": [], "notes": "", "provenance": {"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "691b2fe61f39fbc33f02fca81d76834936ee5fb8c97f16e6a33424e8d0907935", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "card_program_admission": {"material_residual_count": 0, "oracle_ir_status": "exact", "schema_version": 1}, "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "d4ad00d273821c9f281e13ec50768e249af5ed3840f8bc59157e0761ce8c211c", "source_oracle_hash": "39d03013e540d4278b9caf8a4a0f51a0ac6fc7326af6aa1cc8f5a46281a42816", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 92, "line": 1, "start": 0}, "template_id": "fixed-permanent-additional-cost-v1"}, "requires_arbiter": false, "semantic_schema_version": 3, "tests": ["oracle_template:fixed-permanent-additional-cost-v1"], "trust_level": "trusted", "version": 1}, "semantic_key": "62d18d2b-fa68-49cd-b62d-803728ddfa8b:spell:front", "source_span": {"end": 92, "line": 1, "start": 0}, "static_effects": [], "targets": null, "timing_permissions": {"event": "resolve"}, "triggers": [], "trust_closure": {"blockers": [], "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9", "fingerprint": "691b2fe61f39fbc33f02fca81d76834936ee5fb8c97f16e6a33424e8d0907935", "profile": "commander_review", "reachable": ["casting.additional_cost.fixed_alternative", "casting.additional_cost.zone_change.fixed_exile", "trigger.event.normalized_zone_change", "zone.change.destination_replacement"], "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "requested": ["casting.additional_cost.fixed_alternative", "casting.additional_cost.zone_change.fixed_exile"], "trusted": true}, "zone_permissions": []}"##);
        let spec = parse_spell_spec(6, &p).expect("spell");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "spell", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Spell(spec));
        let p = sample_payload(r##"{"active_opponent_graveyard_entry_version": 1, "card": "$target_group.target_1.0", "controller": "$controller", "exile_at_next_end_step": true, "goad": true, "grant_haste": true, "op": "active_opponent_graveyard_entry", "opponent": "$target_group.target_0.0", "tapped": false}"##);
        let spec = parse_active_opponent_graveyard_entry_spec(6, &p).expect("active_opponent_graveyard_entry");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "active_opponent_graveyard_entry", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ActiveOpponentGraveyardEntry(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_62d8c8c8_spec(6, &p).expect("ability.static.enchant.v1__62d8c8c8");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.static.enchant.v1__62d8c8c8", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityStaticEnchantV162d8c8c8(spec));
        let p = sample_payload(r##"{"op": "destroy_all", "set": {"controller_relation": "any", "exclude_source": false, "mana_value_filter": {"comparison": "at_most", "schema_version": 1, "value": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}}, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "creature", "enchantment"], "zones": ["battlefield"]}, "target_controller": null}, "source": "$source"}"##);
        let spec = parse_destroy_all_spec(6, &p).expect("destroy_all");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "destroy_all", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::DestroyAll(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"card": "$event.entry_object", "op": "untap"}"##);
        let spec = parse_untap_spec(6, &p).expect("untap");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "untap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Untap(spec));
        let p = sample_payload(r##"{"look_count": 6, "maximum": 3, "minimum": 0, "op": "fixed_library_selection", "player": "$controller", "predicate_groups": [[{"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["angel"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}], [{"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["demon"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}], [{"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["dragon"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}]], "public_reveal": false, "remainder_destination": "library_bottom", "remainder_order": "random", "selected_reveal": true, "selection_policy": "optional_slots"}"##);
        let spec = parse_fixed_library_selection_spec(6, &p).expect("fixed_library_selection");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "fixed_library_selection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::FixedLibrarySelection(spec));
        let p = sample_payload(r##"{"op": "put_card_from_hand", "player": "$controller", "query": {"kind": "permanent_subtype_hand_query", "schema_version": 1, "subtype": "faerie"}, "tapped": false}"##);
        let spec = parse_put_card_from_hand_spec(6, &p).expect("put_card_from_hand");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "put_card_from_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::PutCardFromHand(spec));
        let p = sample_payload(r##"{"amount": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colorless": null, "colors_all": [], "colors_any": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": ["basic"], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}, "op": "damage", "source": "$source", "target": "$context.player"}"##);
        let spec = parse_damage_63136274_spec(6, &p).expect("damage__63136274");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "damage__63136274", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Damage63136274(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "grant_target_graveyard_escape", "schema_version": 1}"##);
        let spec = parse_grant_target_graveyard_escape_spec(6, &p).expect("grant_target_graveyard_escape");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "grant_target_graveyard_escape", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::GrantTargetGraveyardEscape(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Draw(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_631eb3e9_spec(6, &p).expect("draw__631eb3e9");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "draw__631eb3e9", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Draw631eb3e9(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"effects": [{"keywords": ["First Strike"], "op": "modify_all_matching_permanents_until_end_of_turn", "power": 0, "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["ally"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "toughness": 0}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-state.v2", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n2:granted", "event": "creature.attacks", "label": "Whenever this creature attacks, it deals 7 damage to target creature defending player controls.", "schema_version": 1, "semantic_key": "63394e24-a456-4cc6-9885-8c62447b050a:trigger:front:n2:granted"}}], "power": 2, "toughness": 2}, "schema_version": 2, "source_condition": {"amount": 1, "counter_name": null, "fact": "controller_controls_own_commander", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}, "target": {"exclude_source": false, "kind": "source", "predicate": null, "target_controller": null, "types_all": []}}"##);
        let spec = parse_continuous_characteristics_fixed_public_state_v2_spec(6, &p).expect("continuous.characteristics.fixed-public-state.v2");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "continuous.characteristics.fixed-public-state.v2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ContinuousCharacteristicsFixedPublicStateV2(spec));
        let p = sample_payload(r##"{"amount": 2, "op": "damage", "source": "$source", "target": "$context.player"}"##);
        let spec = parse_damage_633a0919_spec(6, &p).expect("damage__633a0919");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "damage__633a0919", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Damage633a0919(spec));
        let p = sample_payload(r##"{"amount": 2, "op": "damage", "source": "$source", "target": "$context.previous_controller"}"##);
        let spec = parse_damage_633ad9e2_spec(6, &p).expect("damage__633ad9e2");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "damage__633ad9e2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::Damage633ad9e2(spec));
        let p = sample_payload(r##"{"event": "activation.mana_cost.modify", "handler_id": "modification.activation-cost.fixed-generic.v1", "modifier": {"ability_scope": "nonmana", "controller_relation": "any", "generic_adjustment": 2, "minimum_mana": 0, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}, "schema_version": 1, "subject_relation": "any"}, "schema_version": 1}"##);
        let spec = parse_modification_activation_cost_fixed_generic_v1_spec(6, &p).expect("modification.activation-cost.fixed-generic.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "modification.activation-cost.fixed-generic.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ModificationActivationCostFixedGenericV1(spec));
        let p = sample_payload(r##"{"effect": {"amount": {"binding_id": "front:front:n1:scalar:x:4ddceb6b462d226ce0ad5ee6", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "event_object_characteristic", "schema_version": 1}, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}, "op": "offer_optional_counter_placement", "player": "$controller"}"##);
        let spec = parse_offer_optional_counter_placement_spec(6, &p).expect("offer_optional_counter_placement");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "offer_optional_counter_placement", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::OfferOptionalCounterPlacement(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add one mana of any color.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_634a61a1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__634a61a1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.activated.mana.fixed-output.v1__634a61a1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityActivatedManaFixedOutputV1634a61a1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_634d0256_spec(6, &p).expect("ability.static.enchant.v1__634d0256");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "ability.static.enchant.v1__634d0256", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::AbilityStaticEnchantV1634d0256(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip {2}", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_18(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2918Spec::ActivationCatalogPinnedV1(spec));
    }

}
