//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 13)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `c` or `d`, sorted
//! ascending slice `[45:90]`, mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_12_bulk_2_9_13.json`).
//!
//! Covered families (45 total):
//!  1. `ability.enchant.linked_graveyard_creature.v1` (c0d8fef4-65f4-4769-982d-b397d2b7e977) -> `AbilityEnchantLinkedGraveyardCreatureV1Spec`
//!  2. `ascend` (c0dda0d0-1fae-4777-ba86-9fe7990bf3a8) -> `AscendSpec`
//!  3. `activation.catalog.pinned.v1` (c0ebc1df-51ea-413b-bb88-7666a53ad783) -> `ActivationCatalogPinnedV1Spec`
//!  4. `lose_life` (c111703f-e37a-4eaf-b6e1-708a448e61aa) -> `LoseLifeSpec`
//!  5. `destroy` (c1157d79-38ea-4a88-b346-7b12614ff78a) -> `DestroySpec`
//!  6. `draw` (c11e84a1-dbda-429b-8cd6-fd0deaefc689) -> `DrawSpec`
//!  7. `grant_declaration_restriction_until_end_of_turn` (c11fef0f-972d-4756-9902-fd3e3af00707) -> `GrantDeclarationRestrictionUntilEndOfTurnSpec`
//!  8. `choose_objects` (c12b8e31-5702-4d3c-80c9-56c87e50679d) -> `ChooseObjectsSpec`
//!  9. `grant_declaration_restriction_until_end_of_turn#c1346677` (c1346677-d89e-49d0-9819-08805f00bb64) -> `GrantDeclarationRestrictionUntilEndOfTurnC1346677Spec`
//! 10. `search` (c13da0f4-917f-4e07-b484-21cb4bec4da6) -> `SearchSpec`
//! 11. `choose_champion_exile` (c1409a11-3780-40e4-abe6-df53d26b2dd6) -> `ChooseChampionExileSpec`
//! 12. `activation.catalog.pinned.v1#c14bcef2` (c14bcef2-6d49-4430-86d0-e5a87ba442d9) -> `ActivationCatalogPinnedV1C14bcef2Spec`
//! 13. `activation.catalog.pinned.v1#c14bd133` (c14bd133-ff17-48b3-a1c8-56c93d8c6e43) -> `ActivationCatalogPinnedV1C14bd133Spec`
//! 14. `activation.catalog.pinned.v1#c151e8b7` (c151e8b7-4b28-4f03-8a81-9bf623f893d7) -> `ActivationCatalogPinnedV1C151e8b7Spec`
//! 15. `discard_random_cards` (c152b677-5e75-43da-be1d-876b7b83e2f4) -> `DiscardRandomCardsSpec`
//! 16. `continuous.ability.fixed-query-keyword-grant.v1` (c153e202-1d93-4044-b457-b8ebd5b36ec3) -> `ContinuousAbilityFixedQueryKeywordGrantV1Spec`
//! 17. `permission.cast.mana-surcharge-flash.v1` (c15ae9d8-b423-4628-ad88-3f44515e0c77) -> `PermissionCastManaSurchargeFlashV1Spec`
//! 18. `activation.catalog.pinned.v1#c15c13d2` (c15c13d2-8db9-4801-a1f0-f087f2551c92) -> `ActivationCatalogPinnedV1C15c13d2Spec`
//! 19. `modify_all_matching_permanents_until_end_of_turn` (c15e5cb8-b94c-4157-9327-410e66606b82) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//! 20. `ability.static.start-your-engines.v1` (c163a95e-9414-4b8c-b5a2-1e7674530404) -> `AbilityStaticStartYourEnginesV1Spec`
//! 21. `ability.static.declaration-restriction.v1` (c16495fc-784d-4bac-9a68-ed437008df73) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 22. `move_if_in_zone` (c171065f-7947-4161-a481-1ea2d3ce8422) -> `MoveIfInZoneSpec`
//! 23. `choose_cards_apnap` (c1795e9c-31c9-4892-a796-7656e09257b3) -> `ChooseCardsApnapSpec`
//! 24. `place_counters` (c17d4818-5825-4bff-8fc5-5fd740cc0c70) -> `PlaceCountersSpec`
//! 25. `ability.activated.mana.selected-cost.v3` (c18013e4-0b99-44e3-a2b2-027ace68723a) -> `AbilityActivatedManaSelectedCostV3Spec`
//! 26. `activation.catalog.pinned.v1#c180f21b` (c180f21b-f553-4839-80c7-a3ce2fae9b5a) -> `ActivationCatalogPinnedV1C180f21bSpec`
//! 27. `ability.activated.self-zone-move.v1` (c183186b-d92c-45a2-92d1-42e0df2b441f) -> `AbilityActivatedSelfZoneMoveV1Spec`
//! 28. `choose_option` (c1882cb4-f69e-441e-8871-743ed636cad0) -> `ChooseOptionSpec`
//! 29. `choose_option#c1909d70` (c1909d70-d8f4-4c54-8587-0a910f123238) -> `ChooseOptionC1909d70Spec`
//! 30. `apply_if_public_condition` (c1972a20-5308-4ee4-b234-751b805d30e4) -> `ApplyIfPublicConditionSpec`
//! 31. `activation.catalog.pinned.v1#c19aaf86` (c19aaf86-b098-4e7d-af50-9e02ae3cda55) -> `ActivationCatalogPinnedV1C19aaf86Spec`
//! 32. `offer_optional_mana_payment` (c1a3eeef-7ea5-4d58-9e6f-91bbf1c2cc8c) -> `OfferOptionalManaPaymentSpec`
//! 33. `apply_source_characteristics_until_end_of_turn` (c1a7d108-8073-42a5-ade0-a0643d078268) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 34. `modification.cast-cost.fixed-query.v1` (c1aba8c7-d940-4d5d-a176-68cc226906de) -> `ModificationCastCostFixedQueryV1Spec`
//! 35. `continuous.characteristics.type-replacement-grant.v2` (c1ad6624-ec54-48ce-b874-528a62e593a9) -> `ContinuousCharacteristicsTypeReplacementGrantV2Spec`
//! 36. `ability.activated.mana.fixed-output.v1` (c1b276b7-f1b3-4f6f-b6a2-1315d805e0f2) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 37. `tap` (c1b8cfe9-e8fc-4321-94ce-86ab1f1ae2d0) -> `TapSpec`
//! 38. `create_token` (c1b9475e-a272-4820-b5f0-25f7a94ff834) -> `CreateTokenSpec`
//! 39. `untap` (c1c78144-b335-4d22-a668-9173ab6a0d04) -> `UntapSpec`
//! 40. `create_token#c1d9c41a` (c1d9c41a-0941-4b7e-b8a6-890d30386458) -> `CreateTokenC1d9c41aSpec`
//! 41. `ability.activated.mana.fixed-output.v1#c1e456b6` (c1e456b6-5d2b-4c42-9464-54a8f9f8f3ba) -> `AbilityActivatedManaFixedOutputV1C1e456b6Spec`
//! 42. `fixed_self_counter_keyword_action` (c1ebe189-db71-47cd-a763-8cb8c305383a) -> `FixedSelfCounterKeywordActionSpec`
//! 43. `place_counters#c1f1ba17` (c1f1ba17-b5e8-4bb3-a767-befd52e2db72) -> `PlaceCountersC1f1ba17Spec`
//! 44. `choose_mana` (c1fc5923-c3cd-448a-98d1-c154661c2812) -> `ChooseManaSpec`
//! 45. `life` (c20635d2-20e9-48f7-88f0-6de0f953bb08) -> `LifeSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! deny_unknown_fields on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_13;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "ability.enchant.linked_graveyard_creature.v1" => super::w8_bulk_2_9_13::parse_ability_enchant_linked_graveyard_creature_v1_spec(ctx.schema_version, node)
//!      - "ascend" => super::w8_bulk_2_9_13::parse_ascend_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "lose_life" => super::w8_bulk_2_9_13::parse_lose_life_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_13::parse_destroy_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_13::parse_draw_spec(ctx.schema_version, node)
//!      - "grant_declaration_restriction_until_end_of_turn" => super::w8_bulk_2_9_13::parse_grant_declaration_restriction_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_2_9_13::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "grant_declaration_restriction_until_end_of_turn#c1346677" (alt for "grant_declaration_restriction_until_end_of_turn") => super::w8_bulk_2_9_13::parse_grant_declaration_restriction_until_end_of_turn_c1346677_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_13::parse_search_spec(ctx.schema_version, node)
//!      - "choose_champion_exile" => super::w8_bulk_2_9_13::parse_choose_champion_exile_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#c14bcef2" (alt for "activation.catalog.pinned.v1") => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_c14bcef2_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#c14bd133" (alt for "activation.catalog.pinned.v1") => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_c14bd133_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#c151e8b7" (alt for "activation.catalog.pinned.v1") => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_c151e8b7_spec(ctx.schema_version, node)
//!      - "discard_random_cards" => super::w8_bulk_2_9_13::parse_discard_random_cards_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-keyword-grant.v1" => super::w8_bulk_2_9_13::parse_continuous_ability_fixed_query_keyword_grant_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.mana-surcharge-flash.v1" => super::w8_bulk_2_9_13::parse_permission_cast_mana_surcharge_flash_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#c15c13d2" (alt for "activation.catalog.pinned.v1") => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_c15c13d2_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_2_9_13::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "ability.static.start-your-engines.v1" => super::w8_bulk_2_9_13::parse_ability_static_start_your_engines_v1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_13::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "move_if_in_zone" => super::w8_bulk_2_9_13::parse_move_if_in_zone_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_13::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_13::parse_place_counters_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.selected-cost.v3" => super::w8_bulk_2_9_13::parse_ability_activated_mana_selected_cost_v3_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#c180f21b" (alt for "activation.catalog.pinned.v1") => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_c180f21b_spec(ctx.schema_version, node)
//!      - "ability.activated.self-zone-move.v1" => super::w8_bulk_2_9_13::parse_ability_activated_self_zone_move_v1_spec(ctx.schema_version, node)
//!      - "choose_option" => super::w8_bulk_2_9_13::parse_choose_option_spec(ctx.schema_version, node)
//!      - "choose_option#c1909d70" (alt for "choose_option") => super::w8_bulk_2_9_13::parse_choose_option_c1909d70_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_2_9_13::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#c19aaf86" (alt for "activation.catalog.pinned.v1") => super::w8_bulk_2_9_13::parse_activation_catalog_pinned_v1_c19aaf86_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_13::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_13::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.fixed-query.v1" => super::w8_bulk_2_9_13::parse_modification_cast_cost_fixed_query_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.type-replacement-grant.v2" => super::w8_bulk_2_9_13::parse_continuous_characteristics_type_replacement_grant_v2_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_13::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "tap" => super::w8_bulk_2_9_13::parse_tap_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_13::parse_create_token_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_2_9_13::parse_untap_spec(ctx.schema_version, node)
//!      - "create_token#c1d9c41a" (alt for "create_token") => super::w8_bulk_2_9_13::parse_create_token_c1d9c41a_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#c1e456b6" (alt for "ability.activated.mana.fixed-output.v1") => super::w8_bulk_2_9_13::parse_ability_activated_mana_fixed_output_v1_c1e456b6_spec(ctx.schema_version, node)
//!      - "fixed_self_counter_keyword_action" => super::w8_bulk_2_9_13::parse_fixed_self_counter_keyword_action_spec(ctx.schema_version, node)
//!      - "place_counters#c1f1ba17" (alt for "place_counters") => super::w8_bulk_2_9_13::parse_place_counters_c1f1ba17_spec(ctx.schema_version, node)
//!      - "choose_mana" => super::w8_bulk_2_9_13::parse_choose_mana_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_13::parse_life_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_13_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_13_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_13_SCHEMA_VERSION}, got {schema_version}"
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
const ABILITY_ENCHANT_LINKED_GRAVEYARD_CREATURE_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ASCEND_KEYS: &[&str] = &["op", "player"];
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const LOSE_LIFE_KEYS: &[&str] = &["amount", "op", "player"];
const DESTROY_KEYS: &[&str] = &["card", "op"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "restriction"];
const CHOOSE_OBJECTS_KEYS: &[&str] = &["exile_donate_source", "exile_donate_source_version", "op"];
const GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_C1346677_KEYS: &[&str] = &["cards", "op", "restriction"];
const SEARCH_KEYS: &[&str] = &["any_number", "name_target", "op", "schema_version", "searching_player", "target_qualifier"];
const CHOOSE_CHAMPION_EXILE_KEYS: &[&str] = &["ability_pair", "op", "spec"];
const ACTIVATION_CATALOG_PINNED_V1_C14BCEF2_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C14BD133_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C151E8B7_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DISCARD_RANDOM_CARDS_KEYS: &[&str] = &["actor", "count", "op", "players"];
const CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const PERMISSION_CAST_MANA_SURCHARGE_FLASH_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "surcharge"];
const ACTIVATION_CATALOG_PINNED_V1_C15C13D2_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const ABILITY_STATIC_START_YOUR_ENGINES_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const MOVE_IF_IN_ZONE_KEYS: &[&str] = &["card", "op", "permanent_haunt_version"];
const CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C180F21B_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_KEYS: &[&str] = &["event", "handler_id", "move", "requires_complete_card_program", "schema_version"];
const CHOOSE_OPTION_KEYS: &[&str] = &["op", "player", "take_initiative"];
const CHOOSE_OPTION_C1909D70_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const APPLY_IF_PUBLIC_CONDITION_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const ACTIVATION_CATALOG_PINNED_V1_C19AAF86_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["ability_fragments", "card", "op", "power", "schema_version", "toughness"];
const MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_TYPE_REPLACEMENT_GRANT_V2_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const TAP_KEYS: &[&str] = &["card", "op"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const UNTAP_KEYS: &[&str] = &["card", "op"];
const CREATE_TOKEN_C1D9C41A_KEYS: &[&str] = &["characteristics", "name", "op", "quantity", "target"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_C1E456B6_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const FIXED_SELF_COUNTER_KEYWORD_ACTION_KEYS: &[&str] = &["action", "amount", "op", "source"];
const PLACE_COUNTERS_C1F1BA17_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const CHOOSE_MANA_KEYS: &[&str] = &["amount", "op", "player", "schema_version", "selection", "source"];
const LIFE_KEYS: &[&str] = &["delta", "op", "player"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `ability.enchant.linked_graveyard_creature.v1` (c0d8fef4-65f4-4769-982d-b397d2b7e977, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityEnchantLinkedGraveyardCreatureV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_enchant_linked_graveyard_creature_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityEnchantLinkedGraveyardCreatureV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ENCHANT_LINKED_GRAVEYARD_CREATURE_V1_KEYS,
        ("handler_id", "ability.enchant.linked_graveyard_creature.v1"),
        "ability.enchant.linked_graveyard_creature.v1",
    )
}

//  2. `ascend` (c0dda0d0-1fae-4777-ba86-9fe7990bf3a8, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AscendSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_ascend_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AscendSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ASCEND_KEYS,
        ("op", "ascend"),
        "ascend",
    )
}

//  3. `activation.catalog.pinned.v1` (c0ebc1df-51ea-413b-bb88-7666a53ad783, `ability:ab3`)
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

//  4. `lose_life` (c111703f-e37a-4eaf-b6e1-708a448e61aa, `trigger:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: Value,
    pub op: String,
    pub player: Value,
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

//  5. `destroy` (c1157d79-38ea-4a88-b346-7b12614ff78a, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

pub fn parse_destroy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroySpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_KEYS,
        ("op", "destroy"),
        "destroy",
    )
}

//  6. `draw` (c11e84a1-dbda-429b-8cd6-fd0deaefc689, `spell:front`)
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

//  7. `grant_declaration_restriction_until_end_of_turn` (c11fef0f-972d-4756-9902-fd3e3af00707, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub restriction: String,
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_KEYS,
        ("op", "grant_declaration_restriction_until_end_of_turn"),
        "grant_declaration_restriction_until_end_of_turn",
    )
}

//  8. `choose_objects` (c12b8e31-5702-4d3c-80c9-56c87e50679d, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub exile_donate_source: Value,
    pub exile_donate_source_version: i64,
    pub op: String,
}

pub fn parse_choose_objects_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseObjectsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_OBJECTS_KEYS,
        ("op", "choose_objects"),
        "choose_objects",
    )
}

//  9. `grant_declaration_restriction_until_end_of_turn#c1346677` (c1346677-d89e-49d0-9819-08805f00bb64, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnC1346677Spec {
    pub cards: String,
    pub op: String,
    pub restriction: String,
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_c1346677_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnC1346677Spec> {
    parse_strict_typed(
        schema_version,
        value,
        GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_C1346677_KEYS,
        ("op", "grant_declaration_restriction_until_end_of_turn"),
        "grant_declaration_restriction_until_end_of_turn#c1346677",
    )
}

// 10. `search` (c13da0f4-917f-4e07-b484-21cb4bec4da6, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub any_number: bool,
    pub name_target: String,
    pub op: String,
    pub schema_version: i64,
    pub searching_player: String,
    pub target_qualifier: String,
}

pub fn parse_search_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_KEYS,
        ("op", "search"),
        "search",
    )
}

// 11. `choose_champion_exile` (c1409a11-3780-40e4-abe6-df53d26b2dd6, `trigger:front:n2:champion:enter`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseChampionExileSpec {
    pub ability_pair: String,
    pub op: String,
    pub spec: Value,
}

pub fn parse_choose_champion_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseChampionExileSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_CHAMPION_EXILE_KEYS,
        ("op", "choose_champion_exile"),
        "choose_champion_exile",
    )
}

// 12. `activation.catalog.pinned.v1#c14bcef2` (c14bcef2-6d49-4430-86d0-e5a87ba442d9, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C14bcef2Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c14bcef2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C14bcef2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C14BCEF2_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1#c14bcef2",
    )
}

// 13. `activation.catalog.pinned.v1#c14bd133` (c14bd133-ff17-48b3-a1c8-56c93d8c6e43, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C14bd133Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c14bd133_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C14bd133Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C14BD133_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1#c14bd133",
    )
}

// 14. `activation.catalog.pinned.v1#c151e8b7` (c151e8b7-4b28-4f03-8a81-9bf623f893d7, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C151e8b7Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c151e8b7_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C151e8b7Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C151E8B7_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1#c151e8b7",
    )
}

// 15. `discard_random_cards` (c152b677-5e75-43da-be1d-876b7b83e2f4, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardRandomCardsSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<Value>,
}

pub fn parse_discard_random_cards_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DiscardRandomCardsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DISCARD_RANDOM_CARDS_KEYS,
        ("op", "discard_random_cards"),
        "discard_random_cards",
    )
}

// 16. `continuous.ability.fixed-query-keyword-grant.v1` (c153e202-1d93-4044-b457-b8ebd5b36ec3, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_KEYS,
        ("handler_id", "continuous.ability.fixed-query-keyword-grant.v1"),
        "continuous.ability.fixed-query-keyword-grant.v1",
    )
}

// 17. `permission.cast.mana-surcharge-flash.v1` (c15ae9d8-b423-4628-ad88-3f44515e0c77, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastManaSurchargeFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub surcharge: Value,
}

pub fn parse_permission_cast_mana_surcharge_flash_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionCastManaSurchargeFlashV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_CAST_MANA_SURCHARGE_FLASH_V1_KEYS,
        ("handler_id", "permission.cast.mana-surcharge-flash.v1"),
        "permission.cast.mana-surcharge-flash.v1",
    )
}

// 18. `activation.catalog.pinned.v1#c15c13d2` (c15c13d2-8db9-4801-a1f0-f087f2551c92, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C15c13d2Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c15c13d2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C15c13d2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C15C13D2_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1#c15c13d2",
    )
}

// 19. `modify_all_matching_permanents_until_end_of_turn` (c15e5cb8-b94c-4157-9327-410e66606b82, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub power: i64,
    pub predicate: Value,
    pub toughness: i64,
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_KEYS,
        ("op", "modify_all_matching_permanents_until_end_of_turn"),
        "modify_all_matching_permanents_until_end_of_turn",
    )
}

// 20. `ability.static.start-your-engines.v1` (c163a95e-9414-4b8c-b5a2-1e7674530404, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticStartYourEnginesV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_start_your_engines_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticStartYourEnginesV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_START_YOUR_ENGINES_V1_KEYS,
        ("handler_id", "ability.static.start-your-engines.v1"),
        "ability.static.start-your-engines.v1",
    )
}

// 21. `ability.static.declaration-restriction.v1` (c16495fc-784d-4bac-9a68-ed437008df73, `static:front:n1`)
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

// 22. `move_if_in_zone` (c171065f-7947-4161-a481-1ea2d3ce8422, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveIfInZoneSpec {
    pub card: String,
    pub op: String,
    pub permanent_haunt_version: i64,
}

pub fn parse_move_if_in_zone_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MoveIfInZoneSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVE_IF_IN_ZONE_KEYS,
        ("op", "move_if_in_zone"),
        "move_if_in_zone",
    )
}

// 23. `choose_cards_apnap` (c1795e9c-31c9-4892-a796-7656e09257b3, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<Value>,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_CARDS_APNAP_KEYS,
        ("op", "choose_cards_apnap"),
        "choose_cards_apnap",
    )
}

// 24. `place_counters` (c17d4818-5825-4bff-8fc5-5fd740cc0c70, `trigger:front:n1:backup:1`)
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

// 25. `ability.activated.mana.selected-cost.v3` (c18013e4-0b99-44e3-a2b2-027ace68723a, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_selected_cost_v3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_KEYS,
        ("handler_id", "ability.activated.mana.selected-cost.v3"),
        "ability.activated.mana.selected-cost.v3",
    )
}

// 26. `activation.catalog.pinned.v1#c180f21b` (c180f21b-f553-4839-80c7-a3ce2fae9b5a, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C180f21bSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c180f21b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C180f21bSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C180F21B_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1#c180f21b",
    )
}

// 27. `ability.activated.self-zone-move.v1` (c183186b-d92c-45a2-92d1-42e0df2b441f, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1Spec {
    pub event: String,
    pub handler_id: String,
    #[serde(rename = "move")]
    pub move_val: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_ability_activated_self_zone_move_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedSelfZoneMoveV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_KEYS,
        ("handler_id", "ability.activated.self-zone-move.v1"),
        "ability.activated.self-zone-move.v1",
    )
}

// 28. `choose_option` (c1882cb4-f69e-441e-8871-743ed636cad0, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub player: String,
    pub take_initiative: Value,
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_OPTION_KEYS,
        ("op", "choose_option"),
        "choose_option",
    )
}

// 29. `choose_option#c1909d70` (c1909d70-d8f4-4c54-8587-0a910f123238, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionC1909d70Spec {
    pub op: String,
    pub options: Vec<Value>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: Value,
}

pub fn parse_choose_option_c1909d70_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseOptionC1909d70Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_OPTION_C1909D70_KEYS,
        ("op", "choose_option"),
        "choose_option#c1909d70",
    )
}

// 30. `apply_if_public_condition` (c1972a20-5308-4ee4-b234-751b805d30e4, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: Value,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<Value>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<Value>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
    pub target_binding: Value,
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_IF_PUBLIC_CONDITION_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition",
    )
}

// 31. `activation.catalog.pinned.v1#c19aaf86` (c19aaf86-b098-4e7d-af50-9e02ae3cda55, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C19aaf86Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c19aaf86_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C19aaf86Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C19AAF86_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1#c19aaf86",
    )
}

// 32. `offer_optional_mana_payment` (c1a3eeef-7ea5-4d58-9e6f-91bbf1c2cc8c, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment",
    )
}

// 33. `apply_source_characteristics_until_end_of_turn` (c1a7d108-8073-42a5-ade0-a0643d078268, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub ability_fragments: Vec<Value>,
    pub card: String,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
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

// 34. `modification.cast-cost.fixed-query.v1` (c1aba8c7-d940-4d5d-a176-68cc226906de, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_modification_cast_cost_fixed_query_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModificationCastCostFixedQueryV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS,
        ("handler_id", "modification.cast-cost.fixed-query.v1"),
        "modification.cast-cost.fixed-query.v1",
    )
}

// 35. `continuous.characteristics.type-replacement-grant.v2` (c1ad6624-ec54-48ce-b874-528a62e593a9, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsTypeReplacementGrantV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_type_replacement_grant_v2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsTypeReplacementGrantV2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_TYPE_REPLACEMENT_GRANT_V2_KEYS,
        ("handler_id", "continuous.characteristics.type-replacement-grant.v2"),
        "continuous.characteristics.type-replacement-grant.v2",
    )
}

// 36. `ability.activated.mana.fixed-output.v1` (c1b276b7-f1b3-4f6f-b6a2-1315d805e0f2, `ability:granted:front:n3:token:1`)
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

// 37. `tap` (c1b8cfe9-e8fc-4321-94ce-86ab1f1ae2d0, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_tap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        TAP_KEYS,
        ("op", "tap"),
        "tap",
    )
}

// 38. `create_token` (c1b9475e-a272-4820-b5f0-25f7a94ff834, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

// 39. `untap` (c1c78144-b335-4d22-a668-9173ab6a0d04, `trigger:front:n3`)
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

// 40. `create_token#c1d9c41a` (c1d9c41a-0941-4b7e-b8a6-890d30386458, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenC1d9c41aSpec {
    pub characteristics: Value,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub target: String,
}

pub fn parse_create_token_c1d9c41a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenC1d9c41aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_C1D9C41A_KEYS,
        ("op", "create_token"),
        "create_token#c1d9c41a",
    )
}

// 41. `ability.activated.mana.fixed-output.v1#c1e456b6` (c1e456b6-5d2b-4c42-9464-54a8f9f8f3ba, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1C1e456b6Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_c1e456b6_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1C1e456b6Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_C1E456B6_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1#c1e456b6",
    )
}

// 42. `fixed_self_counter_keyword_action` (c1ebe189-db71-47cd-a763-8cb8c305383a, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

pub fn parse_fixed_self_counter_keyword_action_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_SELF_COUNTER_KEYWORD_ACTION_KEYS,
        ("op", "fixed_self_counter_keyword_action"),
        "fixed_self_counter_keyword_action",
    )
}

// 43. `place_counters#c1f1ba17` (c1f1ba17-b5e8-4bb3-a767-befd52e2db72, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersC1f1ba17Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_c1f1ba17_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersC1f1ba17Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_C1F1BA17_KEYS,
        ("op", "place_counters"),
        "place_counters#c1f1ba17",
    )
}

// 44. `choose_mana` (c1fc5923-c3cd-448a-98d1-c154661c2812, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseManaSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub selection: String,
    pub source: String,
}

pub fn parse_choose_mana_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseManaSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_MANA_KEYS,
        ("op", "choose_mana"),
        "choose_mana",
    )
}

// 45. `life` (c20635d2-20e9-48f7-88f0-6de0f953bb08, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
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

// ---------------------------------------------------------------------------
// Unified Dispatch Enum & Entry Point
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2913Spec {
    AbilityEnchantLinkedGraveyardCreatureV1(AbilityEnchantLinkedGraveyardCreatureV1Spec),
    Ascend(AscendSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    LoseLife(LoseLifeSpec),
    Destroy(DestroySpec),
    Draw(DrawSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    ChooseObjects(ChooseObjectsSpec),
    GrantDeclarationRestrictionUntilEndOfTurnC1346677(GrantDeclarationRestrictionUntilEndOfTurnC1346677Spec),
    Search(SearchSpec),
    ChooseChampionExile(ChooseChampionExileSpec),
    ActivationCatalogPinnedV1C14bcef2(ActivationCatalogPinnedV1C14bcef2Spec),
    ActivationCatalogPinnedV1C14bd133(ActivationCatalogPinnedV1C14bd133Spec),
    ActivationCatalogPinnedV1C151e8b7(ActivationCatalogPinnedV1C151e8b7Spec),
    DiscardRandomCards(DiscardRandomCardsSpec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    PermissionCastManaSurchargeFlashV1(PermissionCastManaSurchargeFlashV1Spec),
    ActivationCatalogPinnedV1C15c13d2(ActivationCatalogPinnedV1C15c13d2Spec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    AbilityStaticStartYourEnginesV1(AbilityStaticStartYourEnginesV1Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    MoveIfInZone(MoveIfInZoneSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    PlaceCounters(PlaceCountersSpec),
    AbilityActivatedManaSelectedCostV3(AbilityActivatedManaSelectedCostV3Spec),
    ActivationCatalogPinnedV1C180f21b(ActivationCatalogPinnedV1C180f21bSpec),
    AbilityActivatedSelfZoneMoveV1(AbilityActivatedSelfZoneMoveV1Spec),
    ChooseOption(ChooseOptionSpec),
    ChooseOptionC1909d70(ChooseOptionC1909d70Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    ActivationCatalogPinnedV1C19aaf86(ActivationCatalogPinnedV1C19aaf86Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ModificationCastCostFixedQueryV1(ModificationCastCostFixedQueryV1Spec),
    ContinuousCharacteristicsTypeReplacementGrantV2(ContinuousCharacteristicsTypeReplacementGrantV2Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    Tap(TapSpec),
    CreateToken(CreateTokenSpec),
    Untap(UntapSpec),
    CreateTokenC1d9c41a(CreateTokenC1d9c41aSpec),
    AbilityActivatedManaFixedOutputV1C1e456b6(AbilityActivatedManaFixedOutputV1C1e456b6Spec),
    FixedSelfCounterKeywordAction(FixedSelfCounterKeywordActionSpec),
    PlaceCountersC1f1ba17(PlaceCountersC1f1ba17Spec),
    ChooseMana(ChooseManaSpec),
    Life(LifeSpec),
}

pub fn dispatch_w8_bulk_2_9_13(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2913Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_13")?;
    let spec = match key {
        "ability.enchant.linked_graveyard_creature.v1" => W8Bulk2913Spec::AbilityEnchantLinkedGraveyardCreatureV1(parse_ability_enchant_linked_graveyard_creature_v1_spec(schema_version, value)?),
        "ascend" => W8Bulk2913Spec::Ascend(parse_ascend_spec(schema_version, value)?),
        "activation.catalog.pinned.v1" => W8Bulk2913Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?),
        "lose_life" => W8Bulk2913Spec::LoseLife(parse_lose_life_spec(schema_version, value)?),
        "destroy" => W8Bulk2913Spec::Destroy(parse_destroy_spec(schema_version, value)?),
        "draw" => W8Bulk2913Spec::Draw(parse_draw_spec(schema_version, value)?),
        "grant_declaration_restriction_until_end_of_turn" => W8Bulk2913Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, value)?),
        "choose_objects" => W8Bulk2913Spec::ChooseObjects(parse_choose_objects_spec(schema_version, value)?),
        "grant_declaration_restriction_until_end_of_turn#c1346677" => W8Bulk2913Spec::GrantDeclarationRestrictionUntilEndOfTurnC1346677(parse_grant_declaration_restriction_until_end_of_turn_c1346677_spec(schema_version, value)?),
        "search" => W8Bulk2913Spec::Search(parse_search_spec(schema_version, value)?),
        "choose_champion_exile" => W8Bulk2913Spec::ChooseChampionExile(parse_choose_champion_exile_spec(schema_version, value)?),
        "activation.catalog.pinned.v1#c14bcef2" => W8Bulk2913Spec::ActivationCatalogPinnedV1C14bcef2(parse_activation_catalog_pinned_v1_c14bcef2_spec(schema_version, value)?),
        "activation.catalog.pinned.v1#c14bd133" => W8Bulk2913Spec::ActivationCatalogPinnedV1C14bd133(parse_activation_catalog_pinned_v1_c14bd133_spec(schema_version, value)?),
        "activation.catalog.pinned.v1#c151e8b7" => W8Bulk2913Spec::ActivationCatalogPinnedV1C151e8b7(parse_activation_catalog_pinned_v1_c151e8b7_spec(schema_version, value)?),
        "discard_random_cards" => W8Bulk2913Spec::DiscardRandomCards(parse_discard_random_cards_spec(schema_version, value)?),
        "continuous.ability.fixed-query-keyword-grant.v1" => W8Bulk2913Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, value)?),
        "permission.cast.mana-surcharge-flash.v1" => W8Bulk2913Spec::PermissionCastManaSurchargeFlashV1(parse_permission_cast_mana_surcharge_flash_v1_spec(schema_version, value)?),
        "activation.catalog.pinned.v1#c15c13d2" => W8Bulk2913Spec::ActivationCatalogPinnedV1C15c13d2(parse_activation_catalog_pinned_v1_c15c13d2_spec(schema_version, value)?),
        "modify_all_matching_permanents_until_end_of_turn" => W8Bulk2913Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, value)?),
        "ability.static.start-your-engines.v1" => W8Bulk2913Spec::AbilityStaticStartYourEnginesV1(parse_ability_static_start_your_engines_v1_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2913Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?),
        "move_if_in_zone" => W8Bulk2913Spec::MoveIfInZone(parse_move_if_in_zone_spec(schema_version, value)?),
        "choose_cards_apnap" => W8Bulk2913Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?),
        "place_counters" => W8Bulk2913Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "ability.activated.mana.selected-cost.v3" => W8Bulk2913Spec::AbilityActivatedManaSelectedCostV3(parse_ability_activated_mana_selected_cost_v3_spec(schema_version, value)?),
        "activation.catalog.pinned.v1#c180f21b" => W8Bulk2913Spec::ActivationCatalogPinnedV1C180f21b(parse_activation_catalog_pinned_v1_c180f21b_spec(schema_version, value)?),
        "ability.activated.self-zone-move.v1" => W8Bulk2913Spec::AbilityActivatedSelfZoneMoveV1(parse_ability_activated_self_zone_move_v1_spec(schema_version, value)?),
        "choose_option" => W8Bulk2913Spec::ChooseOption(parse_choose_option_spec(schema_version, value)?),
        "choose_option#c1909d70" => W8Bulk2913Spec::ChooseOptionC1909d70(parse_choose_option_c1909d70_spec(schema_version, value)?),
        "apply_if_public_condition" => W8Bulk2913Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?),
        "activation.catalog.pinned.v1#c19aaf86" => W8Bulk2913Spec::ActivationCatalogPinnedV1C19aaf86(parse_activation_catalog_pinned_v1_c19aaf86_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2913Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2913Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "modification.cast-cost.fixed-query.v1" => W8Bulk2913Spec::ModificationCastCostFixedQueryV1(parse_modification_cast_cost_fixed_query_v1_spec(schema_version, value)?),
        "continuous.characteristics.type-replacement-grant.v2" => W8Bulk2913Spec::ContinuousCharacteristicsTypeReplacementGrantV2(parse_continuous_characteristics_type_replacement_grant_v2_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2913Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "tap" => W8Bulk2913Spec::Tap(parse_tap_spec(schema_version, value)?),
        "create_token" => W8Bulk2913Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "untap" => W8Bulk2913Spec::Untap(parse_untap_spec(schema_version, value)?),
        "create_token#c1d9c41a" => W8Bulk2913Spec::CreateTokenC1d9c41a(parse_create_token_c1d9c41a_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1#c1e456b6" => W8Bulk2913Spec::AbilityActivatedManaFixedOutputV1C1e456b6(parse_ability_activated_mana_fixed_output_v1_c1e456b6_spec(schema_version, value)?),
        "fixed_self_counter_keyword_action" => W8Bulk2913Spec::FixedSelfCounterKeywordAction(parse_fixed_self_counter_keyword_action_spec(schema_version, value)?),
        "place_counters#c1f1ba17" => W8Bulk2913Spec::PlaceCountersC1f1ba17(parse_place_counters_c1f1ba17_spec(schema_version, value)?),
        "choose_mana" => W8Bulk2913Spec::ChooseMana(parse_choose_mana_spec(schema_version, value)?),
        "life" => W8Bulk2913Spec::Life(parse_life_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(spec))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families & fail-closed invariants)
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
        let payload = sample_payload(r##"{"event": "resolve", "fragment": {"kind": "enchant_linked_graveyard_creature", "value": {"controller_relation": "any", "link_annotation": "linked_graveyard_aura_creature", "schema_version": 1}}, "handler_id": "ability.enchant.linked_graveyard_creature.v1", "schema_version": 1}"##);
        assert!(parse_ability_enchant_linked_graveyard_creature_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_13(0, "ability.enchant.linked_graveyard_creature.v1", &payload).is_err());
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
        let mut payload = sample_payload(r##"{"event": "resolve", "fragment": {"kind": "enchant_linked_graveyard_creature", "value": {"controller_relation": "any", "link_annotation": "linked_graveyard_aura_creature", "schema_version": 1}}, "handler_id": "ability.enchant.linked_graveyard_creature.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_ability_enchant_linked_graveyard_creature_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"event": "resolve", "fragment": {"kind": "enchant_linked_graveyard_creature", "value": {"controller_relation": "any", "link_annotation": "linked_graveyard_aura_creature", "schema_version": 1}}, "handler_id": "ability.enchant.linked_graveyard_creature.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_ability_enchant_linked_graveyard_creature_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_ability_enchant_linked_graveyard_creature_v1_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_13(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"event": "resolve", "fragment": {"kind": "enchant_linked_graveyard_creature", "value": {"controller_relation": "any", "link_annotation": "linked_graveyard_aura_creature", "schema_version": 1}}, "handler_id": "ability.enchant.linked_graveyard_creature.v1", "schema_version": 1}"##);
        let spec = parse_ability_enchant_linked_graveyard_creature_v1_spec(6, &p).expect("ability.enchant.linked_graveyard_creature.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.enchant.linked_graveyard_creature.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityEnchantLinkedGraveyardCreatureV1(spec));
        let p = sample_payload(r##"{"op": "ascend", "player": "$controller"}"##);
        let spec = parse_ascend_spec(6, &p).expect("ascend");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ascend", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Ascend(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c0ebc1df-51ea-413b-bb88-7666a53ad783:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}, {T}, Remove a charge counter from this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Destroy target creature that dealt damage to you this turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{W}, {T}, Remove a charge counter from this creature: Destroy target creature that dealt damage to you this turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "source_counter_removal_cost": {"amount": 1, "counter_name": "charge", "schema_version": 1}, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "damage_history": {"kind": "dealt_damage_to_actor"}, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "op": "lose_life", "player": {"kind": "occurrence_controller_information", "schema_version": 1}}"##);
        let spec = parse_lose_life_spec(6, &p).expect("lose_life");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "lose_life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::LoseLife(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Destroy(spec));
        let p = sample_payload(r##"{"count": 2, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Draw(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "grant_declaration_restriction_until_end_of_turn", "restriction": "block_this_turn"}"##);
        let spec = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &p).expect("grant_declaration_restriction_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "grant_declaration_restriction_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::GrantDeclarationRestrictionUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"exile_donate_source": {"controller": "$controller", "optional": true, "source": "$source.zone_object", "source_permanent_type": "enchantment", "target": "$target.0"}, "exile_donate_source_version": 1, "op": "choose_objects"}"##);
        let spec = parse_choose_objects_spec(6, &p).expect("choose_objects");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "choose_objects", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ChooseObjects(spec));
        let p = sample_payload(r##"{"cards": "$targets", "op": "grant_declaration_restriction_until_end_of_turn", "restriction": "cant_block"}"##);
        let spec = parse_grant_declaration_restriction_until_end_of_turn_c1346677_spec(6, &p).expect("grant_declaration_restriction_until_end_of_turn#c1346677");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "grant_declaration_restriction_until_end_of_turn#c1346677", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::GrantDeclarationRestrictionUntilEndOfTurnC1346677(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"any_number": true, "name_target": "$target.0", "op": "search", "schema_version": 19, "searching_player": "$controller", "target_qualifier": "nonbasic land"}"##);
        let spec = parse_search_spec(6, &p).expect("search");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "search", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Search(spec));
        let p = sample_payload(r##"{"ability_pair": "champion:c1409a11-3780-40e4-abe6-df53d26b2dd6:front:n2", "op": "choose_champion_exile", "spec": {"predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1}}"##);
        let spec = parse_choose_champion_exile_spec(6, &p).expect("choose_champion_exile");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "choose_champion_exile", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ChooseChampionExile(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "announced_x_symbols": 1, "builtin_semantic_key": "c14bcef2-6d49-4430-86d0-e5a87ba442d9:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{X}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Lazav becomes a copy of target creature card in your graveyard with mana value X, except its name is Lazav, the Multifarious, it's legendary in addition to its other types, and it has this ability.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{X}: Lazav becomes a copy of target creature card in your graveyard with mana value X, except its name is Lazav, the Multifarious, it's legendary in addition to its other types, and it has this ability.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["card"], "count": 1, "owner_relation": "you", "types_any": ["creature"], "zones": ["graveyard"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c14bcef2_spec(6, &p).expect("activation.catalog.pinned.v1#c14bcef2");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1#c14bcef2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1C14bcef2(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c14bd133-ff17-48b3-a1c8-56c93d8c6e43:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}, Exile this card from your graveyard", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Create a 1/1 white Spirit creature token with flying. Activate only as a sorcery.", "energy_payment": 0, "exile_source": true, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{W}, Exile this card from your graveyard: Create a 1/1 white Spirit creature token with flying. Activate only as a sorcery.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["graveyard"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c14bd133_spec(6, &p).expect("activation.catalog.pinned.v1#c14bd133");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1#c14bd133", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1C14bd133(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c151e8b7-4b28-4f03-8a81-9bf623f893d7:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "+2", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Sorin Markov deals 2 damage to any target and you gain 2 life.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": 2, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "+2: Sorin Markov deals 2 damage to any target and you gain 2 life.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c151e8b7_spec(6, &p).expect("activation.catalog.pinned.v1#c151e8b7");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1#c151e8b7", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1C151e8b7(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "op": "discard_random_cards", "players": ["$context.defending_player"]}"##);
        let spec = parse_discard_random_cards_spec(6, &p).expect("discard_random_cards");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "discard_random_cards", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::DiscardRandomCards(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"counter_name": "+1/+1", "entered_this_turn": false, "minimum_counter_count": 1, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-keyword-grant.v1", "modifier": {"add_abilities": ["Reach"]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &p).expect("continuous.ability.fixed-query-keyword-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "continuous.ability.fixed-query-keyword-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ContinuousAbilityFixedQueryKeywordGrantV1(spec));
        let p = sample_payload(r##"{"event": "cast.permission", "handler_id": "permission.cast.mana-surcharge-flash.v1", "schema_version": 1, "surcharge": {"generic": 2, "schema_version": 1}}"##);
        let spec = parse_permission_cast_mana_surcharge_flash_v1_spec(6, &p).expect("permission.cast.mana-surcharge-flash.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "permission.cast.mana-surcharge-flash.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::PermissionCastManaSurchargeFlashV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c15c13d2-8db9-4801-a1f0-f087f2551c92:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Manifest a card from your hand.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Manifest a card from your hand.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c15c13d2_spec(6, &p).expect("activation.catalog.pinned.v1#c15c13d2");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1#c15c13d2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1C15c13d2(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"op": "modify_all_matching_permanents_until_end_of_turn", "power": -2, "predicate": {"colors_all": [], "colors_any": [], "controller": "$target.0", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "toughness": -2}"##);
        let spec = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &p).expect("modify_all_matching_permanents_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "modify_all_matching_permanents_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "ability.static.start-your-engines.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_start_your_engines_v1_spec(6, &p).expect("ability.static.start-your-engines.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.static.start-your-engines.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityStaticStartYourEnginesV1(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"compare_player": null, "exclude_source": false, "kind": "battlefield_count", "maximum": null, "minimum": 1, "player": "defending_player", "predicates_any": [{"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": ["Island"], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}]}, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-defending-player-battlefield-attack-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "move_if_in_zone", "permanent_haunt_version": 1}"##);
        let spec = parse_move_if_in_zone_spec(6, &p).expect("move_if_in_zone");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "move_if_in_zone", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::MoveIfInZone(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "hidden": true, "op": "choose_cards_apnap", "players": ["$context.target"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "then": "discard", "zone": "hand"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ChooseCardsApnap(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "choices": [{"another": false, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": ["goblin"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "zone": "battlefield"}], "cost_text": "Sacrifice a Goblin", "effect_text": "Add {R}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}], "oracle_line": "Sacrifice a Goblin: Add {R}.", "sacrifice_source": false, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.selected-cost.v3", "schema_version": 3}"##);
        let spec = parse_ability_activated_mana_selected_cost_v3_spec(6, &p).expect("ability.activated.mana.selected-cost.v3");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.activated.mana.selected-cost.v3", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityActivatedManaSelectedCostV3(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c180f21b-f553-4839-80c7-a3ce2fae9b5a:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": ["X", "B/P"], "cost_text": "{X}{B/P}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Remove up to X counters from target permanent. For each counter removed this way, this creature gets +1/+0 until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{X}{B/P}: Remove up to X counters from target permanent. For each counter removed this way, this creature gets +1/+0 until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c180f21b_spec(6, &p).expect("activation.catalog.pinned.v1#c180f21b");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1#c180f21b", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1C180f21b(spec));
        let p = sample_payload(r##"{"event": "activate", "handler_id": "ability.activated.self-zone-move.v1", "move": {"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": null, "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{B}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Return this card from your graveyard to your hand.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 1, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{B}: Return this card from your graveyard to your hand.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["graveyard"]}, "destination": "hand", "origin": "graveyard", "requires_complete_card_program": false, "schema_version": 1, "source_form": "card", "tapped": false}, "requires_complete_card_program": false, "schema_version": 1}"##);
        let spec = parse_ability_activated_self_zone_move_v1_spec(6, &p).expect("ability.activated.self-zone-move.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.activated.self-zone-move.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityActivatedSelfZoneMoveV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"op": "choose_option", "player": "$controller", "take_initiative": {"schema_version": 1}}"##);
        let spec = parse_choose_option_spec(6, &p).expect("choose_option");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "choose_option", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ChooseOption(spec));
        let p = sample_payload(r##"{"op": "choose_option", "options": [{"id": "W", "label": "White"}, {"id": "U", "label": "Blue"}, {"id": "B", "label": "Black"}, {"id": "R", "label": "Red"}, {"id": "G", "label": "Green"}], "player": "$controller", "prompt": "Choose a protection color.", "then_by_choice": {"B": [{"ability_fragment": {"kind": "protection", "value": {"quality": "B", "quality_kind": "color", "schema_version": 1}}, "card": "$target.0", "keyword": "Protection", "op": "grant_keyword_until_end_of_turn"}], "G": [{"ability_fragment": {"kind": "protection", "value": {"quality": "G", "quality_kind": "color", "schema_version": 1}}, "card": "$target.0", "keyword": "Protection", "op": "grant_keyword_until_end_of_turn"}], "R": [{"ability_fragment": {"kind": "protection", "value": {"quality": "R", "quality_kind": "color", "schema_version": 1}}, "card": "$target.0", "keyword": "Protection", "op": "grant_keyword_until_end_of_turn"}], "U": [{"ability_fragment": {"kind": "protection", "value": {"quality": "U", "quality_kind": "color", "schema_version": 1}}, "card": "$target.0", "keyword": "Protection", "op": "grant_keyword_until_end_of_turn"}], "W": [{"ability_fragment": {"kind": "protection", "value": {"quality": "W", "quality_kind": "color", "schema_version": 1}}, "card": "$target.0", "keyword": "Protection", "op": "grant_keyword_until_end_of_turn"}]}}"##);
        let spec = parse_choose_option_c1909d70_spec(6, &p).expect("choose_option#c1909d70");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "choose_option#c1909d70", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ChooseOptionC1909d70(spec));
        let p = sample_payload(r##"{"condition": {"amount": 7, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": [], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}, "effects": [{"card": "$target.0", "op": "destroy"}, {"amount": 1, "groups": [{"controller_relation": "any", "kind": "permanents", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}, {"kind": "players", "relation": "all"}], "op": "damage_fixed_set", "source": "$source"}], "mechanic_ids": ["destroy", "cr-115-targets", "cr-120-damage"], "op": "apply_if_public_condition", "otherwise_effects": [{"card": "$target.0", "op": "destroy"}], "otherwise_mechanic_ids": ["destroy", "cr-115-targets"], "player": "$controller", "prefix_mechanic_ids": [], "schema_version": 8, "target_binding": {"categories": ["permanent"], "count": 1, "types_any": ["land"], "zones": ["battlefield"]}}"##);
        let spec = parse_apply_if_public_condition_spec(6, &p).expect("apply_if_public_condition");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "apply_if_public_condition", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ApplyIfPublicCondition(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "source_attacked_this_turn", "minimum": null}], "activation_limit": "once_per_turn", "boast": true, "builtin_semantic_key": "c19aaf86-b098-4e7d-af50-9e02ae3cda55:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{R}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals 1 damage to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 1, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Boast — {1}{R}: This creature deals 1 damage to any target.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c19aaf86_spec(6, &p).expect("activation.catalog.pinned.v1#c19aaf86");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "activation.catalog.pinned.v1#c19aaf86", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ActivationCatalogPinnedV1C19aaf86(spec));
        let p = sample_payload(r##"{"effects": [{"card": "$target.0", "keyword": "Indestructible", "op": "grant_keyword_until_end_of_turn"}], "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "energy", "predicate": null, "requirements": null, "schema_version": 2}, "player": "$controller", "schema_version": 2}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n1:granted", "event": "permanent.leave", "label": "When this creature dies or is put into exile from the battlefield, return it to its owner's hand.", "schema_version": 1, "semantic_key": "c1a7d108-8073-42a5-ade0-a0643d078268:trigger:front:n1:granted"}}], "card": "$target.0", "op": "apply_source_characteristics_until_end_of_turn", "power": 2, "schema_version": 9, "toughness": 0}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.fixed-query.v1", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": ["hand"], "mana_adjustment": {"GENERIC": -1}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 3}"##);
        let spec = parse_modification_cast_cost_fixed_query_v1_spec(6, &p).expect("modification.cast-cost.fixed-query.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "modification.cast-cost.fixed-query.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ModificationCastCostFixedQueryV1(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.type-replacement-grant.v2", "modifier": {"add_abilities": [], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 0, "type_operations": [{"field": "card_types", "op": "set_types", "values": ["Enchantment"]}]}, "schema_version": 2, "target": {"controller": null, "exclude_source": false, "kind": "attached", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}}}"##);
        let spec = parse_continuous_characteristics_type_replacement_grant_v2_spec(6, &p).expect("continuous.characteristics.type-replacement-grant.v2");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "continuous.characteristics.type-replacement-grant.v2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ContinuousCharacteristicsTypeReplacementGrantV2(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "cost_text": "Sacrifice this creature", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "Sacrifice this creature: Add {C}.", "sacrifice_source": true, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityActivatedManaFixedOutputV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"card": "$event.block_counterpart", "op": "tap"}"##);
        let spec = parse_tap_spec(6, &p).expect("tap");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "tap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Tap(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["W"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Soldier"}, "controller": "$controller", "name": "Soldier Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::CreateToken(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "op": "untap"}"##);
        let spec = parse_untap_spec(6, &p).expect("untap");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "untap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Untap(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["W"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Dog"}, "name": "Dog Token", "op": "create_token", "quantity": 2, "target": "$target.0"}"##);
        let spec = parse_create_token_c1d9c41a_spec(6, &p).expect("create_token#c1d9c41a");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "create_token#c1d9c41a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::CreateTokenC1d9c41a(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {G}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {G}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_c1e456b6_spec(6, &p).expect("ability.activated.mana.fixed-output.v1#c1e456b6");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "ability.activated.mana.fixed-output.v1#c1e456b6", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::AbilityActivatedManaFixedOutputV1C1e456b6(spec));
        let p = sample_payload(r##"{"action": "fading", "amount": 1, "op": "fixed_self_counter_keyword_action", "source": "$source"}"##);
        let spec = parse_fixed_self_counter_keyword_action_spec(6, &p).expect("fixed_self_counter_keyword_action");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "fixed_self_counter_keyword_action", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::FixedSelfCounterKeywordAction(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_c1f1ba17_spec(6, &p).expect("place_counters#c1f1ba17");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "place_counters#c1f1ba17", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::PlaceCountersC1f1ba17(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "choose_mana", "player": "$controller", "schema_version": 2, "selection": "one_color", "source": "$source"}"##);
        let spec = parse_choose_mana_spec(6, &p).expect("choose_mana");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "choose_mana", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::ChooseMana(spec));
        let p = sample_payload(r##"{"delta": 8, "op": "life", "player": "$target.0"}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_13(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2913Spec::Life(spec));
    }

}
