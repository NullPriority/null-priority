//! W8_HOOKLIST:
//! Additive Wave 8X-3 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 21)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `c` or `d`,
//! sorted by `oracle_id` ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_03_bulk_2_9_21.json`).
//!
//! Covered families (45 total):
//!  1. `activation.catalog.pinned.v1` (c2153f2b-4a9f-40b6-8862-0e4143686c8c) -> `ActivationCatalogPinnedV1Spec`
//!  2. `extra_turn` (c216b924-88ac-4853-9e95-0c345c09eeb6) -> `ExtraTurnSpec`
//!  3. `mill` (c21fafaf-4510-4752-a501-606ae68e6699) -> `MillSpec`
//!  4. `casting.bargain.optional-sacrifice.v1` (c2283655-f6b8-4399-ba1f-68a7107f9485) -> `CastingBargainOptionalSacrificeV1Spec`
//!  5. `reveal_colored_hand_then_effect` (c22b5968-adea-4f74-877d-8ac2ee452769) -> `RevealColoredHandThenEffectSpec`
//!  6. `activation.catalog.pinned.v1__c22e5fc6` (c22e5fc6-9b4e-4197-b472-70d168eb4330) -> `ActivationCatalogPinnedV1C22e5fc6Spec`
//!  7. `activation.catalog.pinned.v1__c231698b` (c231698b-c584-4047-9668-5322e4b0065b) -> `ActivationCatalogPinnedV1C231698bSpec`
//!  8. `choose_cards_apnap` (c235015e-a7a9-4f8d-bf4a-cf68b3847f83) -> `ChooseCardsApnapSpec`
//!  9. `offer_optional_effect` (c235fda2-1a8d-4ac7-9a23-784529a520f0) -> `OfferOptionalEffectSpec`
//! 10. `destroy_all` (c23aaf6d-151e-481a-a345-ca00c14940d1) -> `DestroyAllSpec`
//! 11. `activation.catalog.pinned.v1__c23ecf92` (c23ecf92-eda4-43b3-a5e7-7235b936b02b) -> `ActivationCatalogPinnedV1C23ecf92Spec`
//! 12. `offer_optional_mana_payment` (c2459c41-82b4-4ca2-b634-11b55ddb63d9) -> `OfferOptionalManaPaymentSpec`
//! 13. `place_player_counters` (c246cdb4-2fd8-487e-944e-3e52fbd1bbaa) -> `PlacePlayerCountersSpec`
//! 14. `offer_optional_effect__c24b0c7d` (c24b0c7d-1a4b-4eca-8d83-9e81ed3b3b27) -> `OfferOptionalEffectC24b0c7dSpec`
//! 15. `activation.catalog.pinned.v1__c24b3135` (c24b3135-5f23-461c-9e57-de747ca8978a) -> `ActivationCatalogPinnedV1C24b3135Spec`
//! 16. `activation.catalog.pinned.v1__c2508190` (c2508190-5aca-4511-adc8-2072cd228119) -> `ActivationCatalogPinnedV1C2508190Spec`
//! 17. `ability.static.declaration-restriction.v1` (c2679c32-a23d-4953-bb48-b46580439ce2) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 18. `discard_hands_then_draw` (c26964c7-4259-4281-b450-f0c2ed34b37c) -> `DiscardHandsThenDrawSpec`
//! 19. `activation.catalog.pinned.v1__c2878f4e` (c2878f4e-3044-4d60-8ec1-b325edfca397) -> `ActivationCatalogPinnedV1C2878f4eSpec`
//! 20. `continuous.characteristics.fixed-public-setting.v1` (c288f184-0beb-4cc9-9b0a-5f3c4b9e70d7) -> `ContinuousCharacteristicsFixedPublicSettingV1Spec`
//! 21. `activation.catalog.pinned.v1__c292d5cc` (c292d5cc-b6f4-4bb5-bc74-ff67e0643293) -> `ActivationCatalogPinnedV1C292d5ccSpec`
//! 22. `look_top_shared_type_reveal` (c29724c7-dc2e-4a66-8371-449fd012d429) -> `LookTopSharedTypeRevealSpec`
//! 23. `draw` (c29b592c-7115-4464-beba-e79f62691593) -> `DrawSpec`
//! 24. `place_counters` (c2a4066a-f911-4622-beb2-683e7e10822f) -> `PlaceCountersSpec`
//! 25. `offer_optional_mana_payment__c2affd47` (c2affd47-2404-44b0-a571-e64e948130eb) -> `OfferOptionalManaPaymentC2affd47Spec`
//! 26. `ability.activated.mana.land-potential.v1` (c2b4f43a-6609-43ca-ad0d-897b6f8cb22f) -> `AbilityActivatedManaLandPotentialV1Spec`
//! 27. `choose_myriad_token_destinations` (c2bd0c24-3973-48bc-a591-3779e3640c5d) -> `ChooseMyriadTokenDestinationsSpec`
//! 28. `activation.catalog.pinned.v1__c2c1e44c` (c2c1e44c-2a19-466f-a6d5-4cb71a940b86) -> `ActivationCatalogPinnedV1C2c1e44cSpec`
//! 29. `search` (c2c9dbd0-2062-4ee1-b32e-8eeacd95589c) -> `SearchSpec`
//! 30. `activation.catalog.pinned.v1__c2cc67bf` (c2cc67bf-59c5-4e06-93a3-dcaa1bf276ba) -> `ActivationCatalogPinnedV1C2cc67bfSpec`
//! 31. `ability.static.exert-as-attacks.v1` (c2d258be-8634-4534-bb09-c064329f0940) -> `AbilityStaticExertAsAttacksV1Spec`
//! 32. `continuous.characteristics.conditional-creature-type-removal.v1` (c2db05e0-879b-43e4-9009-37a95fd848dc) -> `ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec`
//! 33. `earthbend_land` (c2df54f1-a2db-4de3-bc96-5c07f4594752) -> `EarthbendLandSpec`
//! 34. `create_token` (c2e2f21a-0338-44d7-96a5-5a277f0ec419) -> `CreateTokenSpec`
//! 35. `lose_life` (c2f6ddc2-86bc-43da-9bdd-0c2af79c62fd) -> `LoseLifeSpec`
//! 36. `activation.catalog.pinned.v1__c3039d19` (c3039d19-8c98-4953-8943-9922b6ab45ef) -> `ActivationCatalogPinnedV1C3039d19Spec`
//! 37. `offer_optional_mana_payment__c304777a` (c304777a-39a9-4a2a-8cec-8116afb34c5b) -> `OfferOptionalManaPaymentC304777aSpec`
//! 38. `prohibit_casting_until_end_of_turn` (c309ec42-34a0-4083-a36c-7814643d7960) -> `ProhibitCastingUntilEndOfTurnSpec`
//! 39. `modify_all_matching_permanents_until_end_of_turn` (c3162232-b713-44be-b2af-29d801279ab2) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//! 40. `activation.catalog.pinned.v1__c32f282f` (c32f282f-c9c6-48f2-b226-f0f9e851c69c) -> `ActivationCatalogPinnedV1C32f282fSpec`
//! 41. `ability.static.declaration-restriction-component.v1` (c333eb79-300e-4dc0-9126-8dca1bac6ef2) -> `AbilityStaticDeclarationRestrictionComponentV1Spec`
//! 42. `exile_until_nonland_then_cast` (c336b735-3e6b-471e-be7a-84d7402ae2f5) -> `ExileUntilNonlandThenCastSpec`
//! 43. `activation.catalog.pinned.v1__c33e99c6` (c33e99c6-189e-4dcf-8b6a-64937dbad361) -> `ActivationCatalogPinnedV1C33e99c6Spec`
//! 44. `activation.catalog.pinned.v1__c3416e6c` (c3416e6c-ec46-410c-ab80-6e8fdb89f42d) -> `ActivationCatalogPinnedV1C3416e6cSpec`
//! 45. `corrupted_opponent_reanimate` (c345be5e-243d-44c8-a7c7-280bdb235223) -> `CorruptedOpponentReanimateSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_21;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "extra_turn" => super::w8_bulk_2_9_21::parse_extra_turn_spec(ctx.schema_version, node)
//!      - "mill" => super::w8_bulk_2_9_21::parse_mill_spec(ctx.schema_version, node)
//!      - "casting.bargain.optional-sacrifice.v1" => super::w8_bulk_2_9_21::parse_casting_bargain_optional_sacrifice_v1_spec(ctx.schema_version, node)
//!      - "reveal_colored_hand_then_effect" => super::w8_bulk_2_9_21::parse_reveal_colored_hand_then_effect_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c22e5fc6" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c22e5fc6_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c231698b" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c231698b_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_21::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_21::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "destroy_all" => super::w8_bulk_2_9_21::parse_destroy_all_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c23ecf92" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c23ecf92_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_21::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "place_player_counters" => super::w8_bulk_2_9_21::parse_place_player_counters_spec(ctx.schema_version, node)
//!      - "offer_optional_effect__c24b0c7d" => super::w8_bulk_2_9_21::parse_offer_optional_effect_c24b0c7d_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c24b3135" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c24b3135_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c2508190" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c2508190_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_21::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "discard_hands_then_draw" => super::w8_bulk_2_9_21::parse_discard_hands_then_draw_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c2878f4e" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c2878f4e_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-setting.v1" => super::w8_bulk_2_9_21::parse_continuous_characteristics_fixed_public_setting_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c292d5cc" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c292d5cc_spec(ctx.schema_version, node)
//!      - "look_top_shared_type_reveal" => super::w8_bulk_2_9_21::parse_look_top_shared_type_reveal_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_21::parse_draw_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_21::parse_place_counters_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment__c2affd47" => super::w8_bulk_2_9_21::parse_offer_optional_mana_payment_c2affd47_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.land-potential.v1" => super::w8_bulk_2_9_21::parse_ability_activated_mana_land_potential_v1_spec(ctx.schema_version, node)
//!      - "choose_myriad_token_destinations" => super::w8_bulk_2_9_21::parse_choose_myriad_token_destinations_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c2c1e44c" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c2c1e44c_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_21::parse_search_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c2cc67bf" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c2cc67bf_spec(ctx.schema_version, node)
//!      - "ability.static.exert-as-attacks.v1" => super::w8_bulk_2_9_21::parse_ability_static_exert_as_attacks_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.conditional-creature-type-removal.v1" => super::w8_bulk_2_9_21::parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(ctx.schema_version, node)
//!      - "earthbend_land" => super::w8_bulk_2_9_21::parse_earthbend_land_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_21::parse_create_token_spec(ctx.schema_version, node)
//!      - "lose_life" => super::w8_bulk_2_9_21::parse_lose_life_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c3039d19" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c3039d19_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment__c304777a" => super::w8_bulk_2_9_21::parse_offer_optional_mana_payment_c304777a_spec(ctx.schema_version, node)
//!      - "prohibit_casting_until_end_of_turn" => super::w8_bulk_2_9_21::parse_prohibit_casting_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_2_9_21::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c32f282f" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c32f282f_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction-component.v1" => super::w8_bulk_2_9_21::parse_ability_static_declaration_restriction_component_v1_spec(ctx.schema_version, node)
//!      - "exile_until_nonland_then_cast" => super::w8_bulk_2_9_21::parse_exile_until_nonland_then_cast_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c33e99c6" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c33e99c6_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__c3416e6c" => super::w8_bulk_2_9_21::parse_activation_catalog_pinned_v1_c3416e6c_spec(ctx.schema_version, node)
//!      - "corrupted_opponent_reanimate" => super::w8_bulk_2_9_21::parse_corrupted_opponent_reanimate_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_21_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_21_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_21_SCHEMA_VERSION}, got {schema_version}"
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
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const EXTRA_TURN_KEYS: &[&str] = &["op", "player", "source"];
const MILL_KEYS: &[&str] = &["count", "followup", "op", "player"];
const CASTING_BARGAIN_OPTIONAL_SACRIFICE_V1_KEYS: &[&str] = &["bargain", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const REVEAL_COLORED_HAND_THEN_EFFECT_KEYS: &[&str] = &["op", "player", "reveal"];
const ACTIVATION_CATALOG_PINNED_V1_C22E5FC6_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C231698B_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "any_number_sacrifice_result", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const DESTROY_ALL_KEYS: &[&str] = &["kicked_entry_destruction", "op", "set", "source"];
const ACTIVATION_CATALOG_PINNED_V1_C23ECF92_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["cost", "effects", "op", "player"];
const PLACE_PLAYER_COUNTERS_KEYS: &[&str] = &["amount", "counter", "op", "source", "subjects"];
const OFFER_OPTIONAL_EFFECT_C24B0C7D_KEYS: &[&str] = &["effects", "op", "player"];
const ACTIVATION_CATALOG_PINNED_V1_C24B3135_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C2508190_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const DISCARD_HANDS_THEN_DRAW_KEYS: &[&str] = &["actor", "offset", "op", "players", "reduction", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C2878F4E_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const ACTIVATION_CATALOG_PINNED_V1_C292D5CC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const LOOK_TOP_SHARED_TYPE_REVEAL_KEYS: &[&str] = &["op", "player", "result"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const OFFER_OPTIONAL_MANA_PAYMENT_C2AFFD47_KEYS: &[&str] = &["cumulative_payment", "op", "player", "schema_version", "source"];
const ABILITY_ACTIVATED_MANA_LAND_POTENTIAL_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CHOOSE_MYRIAD_TOKEN_DESTINATIONS_KEYS: &[&str] = &["copy_of", "copy_snapshot", "defending_player", "op", "player"];
const ACTIVATION_CATALOG_PINNED_V1_C2C1E44C_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const SEARCH_KEYS: &[&str] = &["count", "destination", "different_names", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const ACTIVATION_CATALOG_PINNED_V1_C2CC67BF_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const ABILITY_STATIC_EXERT_AS_ATTACKS_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const EARTHBEND_LAND_KEYS: &[&str] = &["amount", "op", "target"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const LOSE_LIFE_KEYS: &[&str] = &["amount", "op", "player"];
const ACTIVATION_CATALOG_PINNED_V1_C3039D19_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_C304777A_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const PROHIBIT_CASTING_UNTIL_END_OF_TURN_KEYS: &[&str] = &["actor", "op", "player", "restriction"];
const MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["keywords", "op", "power", "predicate", "toughness"];
const ACTIVATION_CATALOG_PINNED_V1_C32F282F_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_COMPONENT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const EXILE_UNTIL_NONLAND_THEN_CAST_KEYS: &[&str] = &["op", "player", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C33E99C6_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_C3416E6C_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CORRUPTED_OPPONENT_REANIMATE_KEYS: &[&str] = &["corrupted_opponent_check_version", "corrupted_opponent_reanimate", "op", "targets"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `activation.catalog.pinned.v1` (c2153f2b-4a9f-40b6-8862-0e4143686c8c, `ability:ab1`)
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

//  2. `extra_turn` (c216b924-88ac-4853-9e95-0c345c09eeb6, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtraTurnSpec {
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_extra_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExtraTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXTRA_TURN_KEYS,
        ("op", "extra_turn"),
        "extra_turn",
    )
}

//  3. `mill` (c21fafaf-4510-4752-a501-606ae68e6699, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub followup: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_mill_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MillSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MILL_KEYS,
        ("op", "mill"),
        "mill",
    )
}

//  4. `casting.bargain.optional-sacrifice.v1` (c2283655-f6b8-4399-ba1f-68a7107f9485, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingBargainOptionalSacrificeV1Spec {
    pub bargain: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_bargain_optional_sacrifice_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingBargainOptionalSacrificeV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_BARGAIN_OPTIONAL_SACRIFICE_V1_KEYS,
        ("handler_id", "casting.bargain.optional-sacrifice.v1"),
        "casting.bargain.optional-sacrifice.v1",
    )
}

//  5. `reveal_colored_hand_then_effect` (c22b5968-adea-4f74-877d-8ac2ee452769, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpec {
    pub op: String,
    pub player: String,
    pub reveal: Value,
}

pub fn parse_reveal_colored_hand_then_effect_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealColoredHandThenEffectSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REVEAL_COLORED_HAND_THEN_EFFECT_KEYS,
        ("op", "reveal_colored_hand_then_effect"),
        "reveal_colored_hand_then_effect",
    )
}

//  6. `activation.catalog.pinned.v1__c22e5fc6` (c22e5fc6-9b4e-4197-b472-70d168eb4330, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C22e5fc6Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c22e5fc6_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C22e5fc6Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C22E5FC6_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c22e5fc6",
    )
}

//  7. `activation.catalog.pinned.v1__c231698b` (c231698b-c584-4047-9668-5322e4b0065b, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C231698bSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c231698b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C231698bSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C231698B_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c231698b",
    )
}

//  8. `choose_cards_apnap` (c235015e-a7a9-4f8d-bf4a-cf68b3847f83, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub any_number_sacrifice_result: Value,
    pub count: Value,
    pub op: String,
    pub players: Value,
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

//  9. `offer_optional_effect` (c235fda2-1a8d-4ac7-9a23-784529a520f0, `trigger:front:n3`)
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

// 10. `destroy_all` (c23aaf6d-151e-481a-a345-ca00c14940d1, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub kicked_entry_destruction: i64,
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

// 11. `activation.catalog.pinned.v1__c23ecf92` (c23ecf92-eda4-43b3-a5e7-7235b936b02b, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C23ecf92Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c23ecf92_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C23ecf92Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C23ECF92_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c23ecf92",
    )
}

// 12. `offer_optional_mana_payment` (c2459c41-82b4-4ca2-b634-11b55ddb63d9, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: Value,
    pub effects: Value,
    pub op: String,
    pub player: String,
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

// 13. `place_player_counters` (c246cdb4-2fd8-487e-944e-3e52fbd1bbaa, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
}

pub fn parse_place_player_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlacePlayerCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_PLAYER_COUNTERS_KEYS,
        ("op", "place_player_counters"),
        "place_player_counters",
    )
}

// 14. `offer_optional_effect__c24b0c7d` (c24b0c7d-1a4b-4eca-8d83-9e81ed3b3b27, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectC24b0c7dSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_c24b0c7d_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectC24b0c7dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_C24B0C7D_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect__c24b0c7d",
    )
}

// 15. `activation.catalog.pinned.v1__c24b3135` (c24b3135-5f23-461c-9e57-de747ca8978a, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C24b3135Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c24b3135_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C24b3135Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C24B3135_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c24b3135",
    )
}

// 16. `activation.catalog.pinned.v1__c2508190` (c2508190-5aca-4511-adc8-2072cd228119, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C2508190Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c2508190_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C2508190Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C2508190_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c2508190",
    )
}

// 17. `ability.static.declaration-restriction.v1` (c2679c32-a23d-4953-bb48-b46580439ce2, `static:front:n2`)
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

// 18. `discard_hands_then_draw` (c26964c7-4259-4281-b450-f0c2ed34b37c, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardHandsThenDrawSpec {
    pub actor: String,
    pub offset: i64,
    pub op: String,
    pub players: Value,
    pub reduction: String,
    pub schema_version: i64,
}

pub fn parse_discard_hands_then_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DiscardHandsThenDrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DISCARD_HANDS_THEN_DRAW_KEYS,
        ("op", "discard_hands_then_draw"),
        "discard_hands_then_draw",
    )
}

// 19. `activation.catalog.pinned.v1__c2878f4e` (c2878f4e-3044-4d60-8ec1-b325edfca397, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C2878f4eSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c2878f4e_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C2878f4eSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C2878F4E_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c2878f4e",
    )
}

// 20. `continuous.characteristics.fixed-public-setting.v1` (c288f184-0beb-4cc9-9b0a-5f3c4b9e70d7, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicSettingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_setting_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicSettingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V1_KEYS,
        ("handler_id", "continuous.characteristics.fixed-public-setting.v1"),
        "continuous.characteristics.fixed-public-setting.v1",
    )
}

// 21. `activation.catalog.pinned.v1__c292d5cc` (c292d5cc-b6f4-4bb5-bc74-ff67e0643293, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C292d5ccSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c292d5cc_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C292d5ccSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C292D5CC_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c292d5cc",
    )
}

// 22. `look_top_shared_type_reveal` (c29724c7-dc2e-4a66-8371-449fd012d429, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LookTopSharedTypeRevealSpec {
    pub op: String,
    pub player: String,
    pub result: Value,
}

pub fn parse_look_top_shared_type_reveal_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LookTopSharedTypeRevealSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LOOK_TOP_SHARED_TYPE_REVEAL_KEYS,
        ("op", "look_top_shared_type_reveal"),
        "look_top_shared_type_reveal",
    )
}

// 23. `draw` (c29b592c-7115-4464-beba-e79f62691593, `trigger:front:n2`)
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

// 24. `place_counters` (c2a4066a-f911-4622-beb2-683e7e10822f, `trigger:front:n1`)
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

// 25. `offer_optional_mana_payment__c2affd47` (c2affd47-2404-44b0-a571-e64e948130eb, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentC2affd47Spec {
    pub cumulative_payment: Value,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_offer_optional_mana_payment_c2affd47_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentC2affd47Spec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_C2AFFD47_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment__c2affd47",
    )
}

// 26. `ability.activated.mana.land-potential.v1` (c2b4f43a-6609-43ca-ad0d-897b6f8cb22f, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaLandPotentialV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_land_potential_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaLandPotentialV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_LAND_POTENTIAL_V1_KEYS,
        ("handler_id", "ability.activated.mana.land-potential.v1"),
        "ability.activated.mana.land-potential.v1",
    )
}

// 27. `choose_myriad_token_destinations` (c2bd0c24-3973-48bc-a591-3779e3640c5d, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseMyriadTokenDestinationsSpec {
    pub copy_of: String,
    pub copy_snapshot: String,
    pub defending_player: String,
    pub op: String,
    pub player: String,
}

pub fn parse_choose_myriad_token_destinations_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseMyriadTokenDestinationsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_MYRIAD_TOKEN_DESTINATIONS_KEYS,
        ("op", "choose_myriad_token_destinations"),
        "choose_myriad_token_destinations",
    )
}

// 28. `activation.catalog.pinned.v1__c2c1e44c` (c2c1e44c-2a19-466f-a6d5-4cb71a940b86, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C2c1e44cSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c2c1e44c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C2c1e44cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C2C1E44C_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c2c1e44c",
    )
}

// 29. `search` (c2c9dbd0-2062-4ee1-b32e-8eeacd95589c, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: Value,
    pub destination: String,
    pub different_names: bool,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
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

// 30. `activation.catalog.pinned.v1__c2cc67bf` (c2cc67bf-59c5-4e06-93a3-dcaa1bf276ba, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C2cc67bfSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c2cc67bf_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C2cc67bfSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C2CC67BF_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c2cc67bf",
    )
}

// 31. `ability.static.exert-as-attacks.v1` (c2d258be-8634-4534-bb09-c064329f0940, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticExertAsAttacksV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_exert_as_attacks_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticExertAsAttacksV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_EXERT_AS_ATTACKS_V1_KEYS,
        ("handler_id", "ability.static.exert-as-attacks.v1"),
        "ability.static.exert-as-attacks.v1",
    )
}

// 32. `continuous.characteristics.conditional-creature-type-removal.v1` (c2db05e0-879b-43e4-9009-37a95fd848dc, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: Value,
}

pub fn parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_KEYS,
        ("handler_id", "continuous.characteristics.conditional-creature-type-removal.v1"),
        "continuous.characteristics.conditional-creature-type-removal.v1",
    )
}

// 33. `earthbend_land` (c2df54f1-a2db-4de3-bc96-5c07f4594752, `trigger:front:n4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EarthbendLandSpec {
    pub amount: i64,
    pub op: String,
    pub target: String,
}

pub fn parse_earthbend_land_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EarthbendLandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EARTHBEND_LAND_KEYS,
        ("op", "earthbend_land"),
        "earthbend_land",
    )
}

// 34. `create_token` (c2e2f21a-0338-44d7-96a5-5a277f0ec419, `trigger:front:n2`)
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

// 35. `lose_life` (c2f6ddc2-86bc-43da-9bdd-0c2af79c62fd, `trigger:front:n1`)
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

// 36. `activation.catalog.pinned.v1__c3039d19` (c3039d19-8c98-4953-8943-9922b6ab45ef, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C3039d19Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c3039d19_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C3039d19Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C3039D19_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c3039d19",
    )
}

// 37. `offer_optional_mana_payment__c304777a` (c304777a-39a9-4a2a-8cec-8116afb34c5b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentC304777aSpec {
    pub effects: Value,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_c304777a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentC304777aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_C304777A_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment__c304777a",
    )
}

// 38. `prohibit_casting_until_end_of_turn` (c309ec42-34a0-4083-a36c-7814643d7960, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProhibitCastingUntilEndOfTurnSpec {
    pub actor: String,
    pub op: String,
    pub player: Option<Value>,
    pub restriction: Value,
}

pub fn parse_prohibit_casting_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ProhibitCastingUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PROHIBIT_CASTING_UNTIL_END_OF_TURN_KEYS,
        ("op", "prohibit_casting_until_end_of_turn"),
        "prohibit_casting_until_end_of_turn",
    )
}

// 39. `modify_all_matching_permanents_until_end_of_turn` (c3162232-b713-44be-b2af-29d801279ab2, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub keywords: Value,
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

// 40. `activation.catalog.pinned.v1__c32f282f` (c32f282f-c9c6-48f2-b226-f0f9e851c69c, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C32f282fSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c32f282f_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C32f282fSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C32F282F_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c32f282f",
    )
}

// 41. `ability.static.declaration-restriction-component.v1` (c333eb79-300e-4dc0-9126-8dca1bac6ef2, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionComponentV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_component_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionComponentV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_COMPONENT_V1_KEYS,
        ("handler_id", "ability.static.declaration-restriction-component.v1"),
        "ability.static.declaration-restriction-component.v1",
    )
}

// 42. `exile_until_nonland_then_cast` (c336b735-3e6b-471e-be7a-84d7402ae2f5, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileUntilNonlandThenCastSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_exile_until_nonland_then_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileUntilNonlandThenCastSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_UNTIL_NONLAND_THEN_CAST_KEYS,
        ("op", "exile_until_nonland_then_cast"),
        "exile_until_nonland_then_cast",
    )
}

// 43. `activation.catalog.pinned.v1__c33e99c6` (c33e99c6-189e-4dcf-8b6a-64937dbad361, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C33e99c6Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c33e99c6_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C33e99c6Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C33E99C6_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c33e99c6",
    )
}

// 44. `activation.catalog.pinned.v1__c3416e6c` (c3416e6c-ec46-410c-ab80-6e8fdb89f42d, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1C3416e6cSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_c3416e6c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1C3416e6cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_C3416E6C_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__c3416e6c",
    )
}

// 45. `corrupted_opponent_reanimate` (c345be5e-243d-44c8-a7c7-280bdb235223, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorruptedOpponentReanimateSpec {
    pub corrupted_opponent_check_version: i64,
    pub corrupted_opponent_reanimate: Value,
    pub op: String,
    pub targets: String,
}

pub fn parse_corrupted_opponent_reanimate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CorruptedOpponentReanimateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CORRUPTED_OPPONENT_REANIMATE_KEYS,
        ("op", "corrupted_opponent_reanimate"),
        "corrupted_opponent_reanimate",
    )
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2921Spec {
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    ExtraTurn(ExtraTurnSpec),
    Mill(MillSpec),
    CastingBargainOptionalSacrificeV1(CastingBargainOptionalSacrificeV1Spec),
    RevealColoredHandThenEffect(RevealColoredHandThenEffectSpec),
    ActivationCatalogPinnedV1C22e5fc6(ActivationCatalogPinnedV1C22e5fc6Spec),
    ActivationCatalogPinnedV1C231698b(ActivationCatalogPinnedV1C231698bSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    DestroyAll(DestroyAllSpec),
    ActivationCatalogPinnedV1C23ecf92(ActivationCatalogPinnedV1C23ecf92Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    PlacePlayerCounters(PlacePlayerCountersSpec),
    OfferOptionalEffectC24b0c7d(OfferOptionalEffectC24b0c7dSpec),
    ActivationCatalogPinnedV1C24b3135(ActivationCatalogPinnedV1C24b3135Spec),
    ActivationCatalogPinnedV1C2508190(ActivationCatalogPinnedV1C2508190Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    DiscardHandsThenDraw(DiscardHandsThenDrawSpec),
    ActivationCatalogPinnedV1C2878f4e(ActivationCatalogPinnedV1C2878f4eSpec),
    ContinuousCharacteristicsFixedPublicSettingV1(ContinuousCharacteristicsFixedPublicSettingV1Spec),
    ActivationCatalogPinnedV1C292d5cc(ActivationCatalogPinnedV1C292d5ccSpec),
    LookTopSharedTypeReveal(LookTopSharedTypeRevealSpec),
    Draw(DrawSpec),
    PlaceCounters(PlaceCountersSpec),
    OfferOptionalManaPaymentC2affd47(OfferOptionalManaPaymentC2affd47Spec),
    AbilityActivatedManaLandPotentialV1(AbilityActivatedManaLandPotentialV1Spec),
    ChooseMyriadTokenDestinations(ChooseMyriadTokenDestinationsSpec),
    ActivationCatalogPinnedV1C2c1e44c(ActivationCatalogPinnedV1C2c1e44cSpec),
    Search(SearchSpec),
    ActivationCatalogPinnedV1C2cc67bf(ActivationCatalogPinnedV1C2cc67bfSpec),
    AbilityStaticExertAsAttacksV1(AbilityStaticExertAsAttacksV1Spec),
    ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec),
    EarthbendLand(EarthbendLandSpec),
    CreateToken(CreateTokenSpec),
    LoseLife(LoseLifeSpec),
    ActivationCatalogPinnedV1C3039d19(ActivationCatalogPinnedV1C3039d19Spec),
    OfferOptionalManaPaymentC304777a(OfferOptionalManaPaymentC304777aSpec),
    ProhibitCastingUntilEndOfTurn(ProhibitCastingUntilEndOfTurnSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    ActivationCatalogPinnedV1C32f282f(ActivationCatalogPinnedV1C32f282fSpec),
    AbilityStaticDeclarationRestrictionComponentV1(AbilityStaticDeclarationRestrictionComponentV1Spec),
    ExileUntilNonlandThenCast(ExileUntilNonlandThenCastSpec),
    ActivationCatalogPinnedV1C33e99c6(ActivationCatalogPinnedV1C33e99c6Spec),
    ActivationCatalogPinnedV1C3416e6c(ActivationCatalogPinnedV1C3416e6cSpec),
    CorruptedOpponentReanimate(CorruptedOpponentReanimateSpec),
}

pub fn dispatch_w8_bulk_2_9_21(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2921Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_21")?;
    match family_key {
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?))),
        "extra_turn" => Ok(Some(W8Bulk2921Spec::ExtraTurn(parse_extra_turn_spec(schema_version, value)?))),
        "mill" => Ok(Some(W8Bulk2921Spec::Mill(parse_mill_spec(schema_version, value)?))),
        "casting.bargain.optional-sacrifice.v1" => Ok(Some(W8Bulk2921Spec::CastingBargainOptionalSacrificeV1(parse_casting_bargain_optional_sacrifice_v1_spec(schema_version, value)?))),
        "reveal_colored_hand_then_effect" => Ok(Some(W8Bulk2921Spec::RevealColoredHandThenEffect(parse_reveal_colored_hand_then_effect_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c22e5fc6" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C22e5fc6(parse_activation_catalog_pinned_v1_c22e5fc6_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c231698b" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C231698b(parse_activation_catalog_pinned_v1_c231698b_spec(schema_version, value)?))),
        "choose_cards_apnap" => Ok(Some(W8Bulk2921Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2921Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?))),
        "destroy_all" => Ok(Some(W8Bulk2921Spec::DestroyAll(parse_destroy_all_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c23ecf92" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C23ecf92(parse_activation_catalog_pinned_v1_c23ecf92_spec(schema_version, value)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2921Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?))),
        "place_player_counters" => Ok(Some(W8Bulk2921Spec::PlacePlayerCounters(parse_place_player_counters_spec(schema_version, value)?))),
        "offer_optional_effect__c24b0c7d" => Ok(Some(W8Bulk2921Spec::OfferOptionalEffectC24b0c7d(parse_offer_optional_effect_c24b0c7d_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c24b3135" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C24b3135(parse_activation_catalog_pinned_v1_c24b3135_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c2508190" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C2508190(parse_activation_catalog_pinned_v1_c2508190_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1" => Ok(Some(W8Bulk2921Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?))),
        "discard_hands_then_draw" => Ok(Some(W8Bulk2921Spec::DiscardHandsThenDraw(parse_discard_hands_then_draw_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c2878f4e" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C2878f4e(parse_activation_catalog_pinned_v1_c2878f4e_spec(schema_version, value)?))),
        "continuous.characteristics.fixed-public-setting.v1" => Ok(Some(W8Bulk2921Spec::ContinuousCharacteristicsFixedPublicSettingV1(parse_continuous_characteristics_fixed_public_setting_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c292d5cc" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C292d5cc(parse_activation_catalog_pinned_v1_c292d5cc_spec(schema_version, value)?))),
        "look_top_shared_type_reveal" => Ok(Some(W8Bulk2921Spec::LookTopSharedTypeReveal(parse_look_top_shared_type_reveal_spec(schema_version, value)?))),
        "draw" => Ok(Some(W8Bulk2921Spec::Draw(parse_draw_spec(schema_version, value)?))),
        "place_counters" => Ok(Some(W8Bulk2921Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?))),
        "offer_optional_mana_payment__c2affd47" => Ok(Some(W8Bulk2921Spec::OfferOptionalManaPaymentC2affd47(parse_offer_optional_mana_payment_c2affd47_spec(schema_version, value)?))),
        "ability.activated.mana.land-potential.v1" => Ok(Some(W8Bulk2921Spec::AbilityActivatedManaLandPotentialV1(parse_ability_activated_mana_land_potential_v1_spec(schema_version, value)?))),
        "choose_myriad_token_destinations" => Ok(Some(W8Bulk2921Spec::ChooseMyriadTokenDestinations(parse_choose_myriad_token_destinations_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c2c1e44c" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C2c1e44c(parse_activation_catalog_pinned_v1_c2c1e44c_spec(schema_version, value)?))),
        "search" => Ok(Some(W8Bulk2921Spec::Search(parse_search_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c2cc67bf" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C2cc67bf(parse_activation_catalog_pinned_v1_c2cc67bf_spec(schema_version, value)?))),
        "ability.static.exert-as-attacks.v1" => Ok(Some(W8Bulk2921Spec::AbilityStaticExertAsAttacksV1(parse_ability_static_exert_as_attacks_v1_spec(schema_version, value)?))),
        "continuous.characteristics.conditional-creature-type-removal.v1" => Ok(Some(W8Bulk2921Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version, value)?))),
        "earthbend_land" => Ok(Some(W8Bulk2921Spec::EarthbendLand(parse_earthbend_land_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2921Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "lose_life" => Ok(Some(W8Bulk2921Spec::LoseLife(parse_lose_life_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c3039d19" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C3039d19(parse_activation_catalog_pinned_v1_c3039d19_spec(schema_version, value)?))),
        "offer_optional_mana_payment__c304777a" => Ok(Some(W8Bulk2921Spec::OfferOptionalManaPaymentC304777a(parse_offer_optional_mana_payment_c304777a_spec(schema_version, value)?))),
        "prohibit_casting_until_end_of_turn" => Ok(Some(W8Bulk2921Spec::ProhibitCastingUntilEndOfTurn(parse_prohibit_casting_until_end_of_turn_spec(schema_version, value)?))),
        "modify_all_matching_permanents_until_end_of_turn" => Ok(Some(W8Bulk2921Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c32f282f" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C32f282f(parse_activation_catalog_pinned_v1_c32f282f_spec(schema_version, value)?))),
        "ability.static.declaration-restriction-component.v1" => Ok(Some(W8Bulk2921Spec::AbilityStaticDeclarationRestrictionComponentV1(parse_ability_static_declaration_restriction_component_v1_spec(schema_version, value)?))),
        "exile_until_nonland_then_cast" => Ok(Some(W8Bulk2921Spec::ExileUntilNonlandThenCast(parse_exile_until_nonland_then_cast_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c33e99c6" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C33e99c6(parse_activation_catalog_pinned_v1_c33e99c6_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__c3416e6c" => Ok(Some(W8Bulk2921Spec::ActivationCatalogPinnedV1C3416e6c(parse_activation_catalog_pinned_v1_c3416e6c_spec(schema_version, value)?))),
        "corrupted_opponent_reanimate" => Ok(Some(W8Bulk2921Spec::CorruptedOpponentReanimate(parse_corrupted_opponent_reanimate_spec(schema_version, value)?))),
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
        let payload = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2153f2b-4a9f-40b6-8862-0e4143686c8c:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}{G}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Monstrosity 3.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 2, "GENERIC": 4, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}{G}{G}: Monstrosity 3.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        assert!(parse_activation_catalog_pinned_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_21(0, "activation.catalog.pinned.v1", &payload).is_err());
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
    fn rejects_unknown_extra_and_missing_fields() {
        let mut extra = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2153f2b-4a9f-40b6-8862-0e4143686c8c:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}{G}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Monstrosity 3.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 2, "GENERIC": 4, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}{G}{G}: Monstrosity 3.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        extra.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &extra).is_err());
        let mut missing = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2153f2b-4a9f-40b6-8862-0e4143686c8c:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}{G}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Monstrosity 3.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 2, "GENERIC": 4, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}{G}{G}: Monstrosity 3.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        missing.as_object_mut().unwrap().remove("ability");
        assert!(parse_activation_catalog_pinned_v1_spec(6, &missing).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2153f2b-4a9f-40b6-8862-0e4143686c8c:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}{G}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Monstrosity 3.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 2, "GENERIC": 4, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}{G}{G}: Monstrosity 3.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_activation_catalog_pinned_v1_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_21(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2153f2b-4a9f-40b6-8862-0e4143686c8c:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}{G}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Monstrosity 3.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 2, "GENERIC": 4, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}{G}{G}: Monstrosity 3.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"op": "extra_turn", "player": "$controller", "source": "$source"}"##);
        let spec = parse_extra_turn_spec(6, &p).expect("extra_turn");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "extra_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ExtraTurn(spec));
        let p = sample_payload(r##"{"count": 4, "followup": {"kind": "mill_land_return_reflexive", "reflexive_program": {"effects": [{"card": "$target.0", "controller": "$controller", "op": "reanimate", "tapped": true}], "kind": "reflexive_trigger_program", "mechanic_ids": ["fixed-target-reanimation", "cr-115-targets"], "schema_version": 2, "target_schema": {"categories": ["card"], "count": 1, "owner_relation": "you", "types_any": ["land"], "zones": ["graveyard"]}}, "schema_version": 1}, "op": "mill", "player": "$controller"}"##);
        let spec = parse_mill_spec(6, &p).expect("mill");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "mill", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::Mill(spec));
        let p = sample_payload(r##"{"bargain": {"instance_id": "front:bargain:1", "schema_version": 1}, "event": "cast.cost", "handler_id": "casting.bargain.optional-sacrifice.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_bargain_optional_sacrifice_v1_spec(6, &p).expect("casting.bargain.optional-sacrifice.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "casting.bargain.optional-sacrifice.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::CastingBargainOptionalSacrificeV1(spec));
        let p = sample_payload(r##"{"op": "reveal_colored_hand_then_effect", "player": "$controller", "reveal": {"color": "U", "result": {"effect": {"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": {"coefficient": 1, "kind": "selected_hand_reveal_count", "schema_version": 1}, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target.current_controller.0", "schema_version": 2, "stack": "$target.0"}, "kind": "colored_hand_result_template", "schema_version": 1, "target_schema": {"categories": ["spell"], "count": 1, "source_exclusion": true, "zones": ["stack"]}}, "schema_version": 1}}"##);
        let spec = parse_reveal_colored_hand_then_effect_spec(6, &p).expect("reveal_colored_hand_then_effect");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "reveal_colored_hand_then_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::RevealColoredHandThenEffect(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c22e5fc6-9b4e-4197-b472-70d168eb4330:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Exile enchanted creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{W}: Exile enchanted creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c22e5fc6_spec(6, &p).expect("activation.catalog.pinned.v1__c22e5fc6");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c22e5fc6", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C22e5fc6(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c231698b-c584-4047-9668-5322e4b0065b:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target land you control becomes the basic land type of your choice until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Target land you control becomes the basic land type of your choice until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "controller_relation": "you", "count": 1, "types_any": ["land"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c231698b_spec(6, &p).expect("activation.catalog.pinned.v1__c231698b");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c231698b", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C231698b(spec));
        let p = sample_payload(r##"{"actor": "$controller", "any_number_sacrifice_result": {"domain": "lands", "followup": {"count": {"maximum": null, "minimum": 0}, "destination": "battlefield", "enters_tapped_override": true, "op": "search", "player": "$controller", "reveal": false, "schema_version": 33, "selector": {"types": ["land"]}, "shuffle_after": true, "zone": "library"}, "schema_version": 5}, "count": {"kind": "any_number_sacrifice", "schema_version": 1}, "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose any number of permanents you control to sacrifice.", "then": "sacrifice", "zone": "battlefield"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ChooseCardsApnap(spec));
        let p = sample_payload(r##"{"effects": [{"amount": 1, "counter": "time", "event": "card.enter_graveyard", "op": "remove_counters", "suspended_time_removal": 1}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::OfferOptionalEffect(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"kicked_entry_destruction": 1, "op": "destroy_all", "set": {"controller_relation": "actor", "exclude_source": true, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}, "source": "$source.zone_object"}"##);
        let spec = parse_destroy_all_spec(6, &p).expect("destroy_all");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "destroy_all", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::DestroyAll(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [{"condition": {"amount": null, "counter_name": null, "kind": "source_matches_query", "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "minimum_color_count": null, "numeric_characteristic": {"characteristic": "power", "comparison": "at_least", "value": 4}, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "quantity": null, "schema_version": 2}, "kind": "fixed_public_state", "schema_version": 2}], "activation_limit": null, "builtin_semantic_key": "c23ecf92-eda4-43b3-a5e7-7235b936b02b:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Put a +1/+1 counter on each other creature you control. Activate only if Paul Atreides's power is 4 or greater.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Put a +1/+1 counter on each other creature you control. Activate only if Paul Atreides's power is 4 or greater.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c23ecf92_spec(6, &p).expect("activation.catalog.pinned.v1__c23ecf92");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c23ecf92", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C23ecf92(spec));
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 1, "U": 0, "W": 0}, "effects": [{"kind": "bite", "op": "creature_power_damage", "schema_version": 3, "source": "$context.card", "source_lki": "$context.occurrence_power_damage_lki", "target": "$target.0", "target_must_be_creature": false}], "op": "offer_optional_mana_payment", "player": "$controller"}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"amount": 4, "counter": "energy", "op": "place_player_counters", "source": "$source", "subjects": "controller"}"##);
        let spec = parse_place_player_counters_spec(6, &p).expect("place_player_counters");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "place_player_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::PlacePlayerCounters(spec));
        let p = sample_payload(r##"{"effects": [{"count": 1, "op": "draw", "player": "$controller", "private": true}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_c24b0c7d_spec(6, &p).expect("offer_optional_effect__c24b0c7d");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "offer_optional_effect__c24b0c7d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::OfferOptionalEffectC24b0c7d(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c24b3135-5f23-461c-9e57-de747ca8978a:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{U/R}{U/R}{U/R}{U/R}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "You may put a blue or red creature card from your hand onto the battlefield.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_cost_options": [{"id": "complex-1", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 4, "U": 0, "W": 0}, "schema_version": 1, "snow_payment": 0}, {"id": "complex-2", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 3, "U": 1, "W": 0}, "schema_version": 1, "snow_payment": 0}, {"id": "complex-3", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 2, "U": 2, "W": 0}, "schema_version": 1, "snow_payment": 0}, {"id": "complex-4", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 3, "W": 0}, "schema_version": 1, "snow_payment": 0}, {"id": "complex-5", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 4, "W": 0}, "schema_version": 1, "snow_payment": 0}], "mana_spend_restriction": null, "oracle_line": "{U/R}{U/R}{U/R}{U/R}: You may put a blue or red creature card from your hand onto the battlefield.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c24b3135_spec(6, &p).expect("activation.catalog.pinned.v1__c24b3135");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c24b3135", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C24b3135(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2508190-5aca-4511-adc8-2072cd228119:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target creature loses flying until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{G}: Target creature loses flying until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c2508190_spec(6, &p).expect("activation.catalog.pinned.v1__c2508190");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c2508190", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C2508190(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"fact": "creature_died_under_control", "kind": "turn_history", "player": "source_controller"}, "count": 0, "declarations": ["attack", "block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"actor": "$controller", "offset": 0, "op": "discard_hands_then_draw", "players": ["$controller"], "reduction": "own", "schema_version": 1}"##);
        let spec = parse_discard_hands_then_draw_spec(6, &p).expect("discard_hands_then_draw");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "discard_hands_then_draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::DiscardHandsThenDraw(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2878f4e-3044-4d60-8ec1-b325edfca397:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{G}{U}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Until end of turn, this land becomes a 3/3 green and blue Elemental creature with hexproof. It's still a land.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 2, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{G}{U}: Until end of turn, this land becomes a 3/3 green and blue Elemental creature with hexproof. It's still a land.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c2878f4e_spec(6, &p).expect("activation.catalog.pinned.v1__c2878f4e");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c2878f4e", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C2878f4e(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-setting.v1", "modifier": {"add_abilities": ["Flying", "Deathtouch"], "add_ability_fragments": [], "add_rules_text": [], "base_power": 4, "base_toughness": 2, "color_operations": [{"op": "set_colors", "values": ["B"]}], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 0, "type_operations": [{"field": "subtypes", "op": "remove_types", "values": ["Advisor", "Aenar", "Aetherborn", "Alien", "Ally", "Andorian", "Android", "Angel", "Antelope", "Ape", "Archer", "Archon", "Armadillo", "Army", "Artificer", "Assassin", "Assembly-Worker", "Astartes", "Atog", "Aurochs", "Avatar", "Azra", "Badger", "Bajoran", "Balloon", "Barbarian", "Bard", "Basilisk", "Bat", "Bear", "Beast", "Beaver", "Beeble", "Beholder", "Berserker", "Betazoid", "Bird", "Bison", "Blinkmoth", "Boar", "Bolian", "Borg", "Brikar", "Bringer", "Brushwagg", "C'Tan", "Caitian", "Camarid", "Camel", "Capybara", "Cardassian", "Caribou", "Carrier", "Cat", "Centaur", "Child", "Chimera", "Citizen", "Cleric", "Clown", "Cockatrice", "Construct", "Coward", "Coyote", "Crab", "Crocodile", "Custodes", "Cyberman", "Cyclops", "Dalek", "Dauthi", "Demigod", "Demon", "Denobulan", "Deserter", "Detective", "Devil", "Dinosaur", "Djinn", "Doctor", "Dog", "Dragon", "Drake", "Dreadnought", "Drix", "Drone", "Druid", "Dryad", "Dwarf", "Echidna", "Edosian", "Efreet", "Egg", "El-Aurian", "Elder", "Eldrazi", "Elemental", "Elephant", "Elf", "Elk", "Employee", "Eternal", "Excalbian", "Eye", "Faerie", "Ferengi", "Ferret", "Fish", "Flagbearer", "Fox", "Fractal", "Frog", "Fungus", "Gamer", "Gamma", "Gargoyle", "Germ", "Giant", "Giraffe", "Gith", "Glimmer", "Gnoll", "Gnome", "Goat", "Goblin", "God", "Golem", "Gorgon", "Gorn", "Graveborn", "Gremlin", "Griffin", "Guest", "Hag", "Halfling", "Hamster", "Harpy", "Hedgehog", "Hellion", "Hero", "Hippo", "Hippogriff", "Hirogen", "Homarid", "Homunculus", "Horror", "Horse", "Human", "Hydra", "Hyena", "Illusion", "Illyrian", "Imp", "Incarnation", "Inhuman", "Inkling", "Inquisitor", "Insect", "Jackal", "Jellyfish", "Jem'Hadar", "Juggernaut", "Kangaroo", "Kavu", "Kelpien", "Kirin", "Kithkin", "Klingon", "Knight", "Kobold", "Kor", "Kraken", "Kree", "Kwejian", "Lamia", "Lammasu", "Lanthanite", "Leech", "Lemur", "Leviathan", "Lhurgoyf", "Licid", "Lizard", "Llama", "Lobster", "Manticore", "Masticore", "Medusan", "Melkotian", "Mercenary", "Merfolk", "Metathran", "Minion", "Minotaur", "Mite", "Mole", "Monger", "Mongoose", "Monk", "Monkey", "Moogle", "Moonfolk", "Mount", "Mouse", "Mutant", "Myr", "Mystic", "Na'Kuhl", "Nautilus", "Necron", "Nephilim", "Nightmare", "Nightstalker", "Ninja", "Noble", "Noggle", "Nomad", "Nymph", "Ocampa", "Octopus", "Officer", "Ogre", "Ooze", "Orb", "Orc", "Orgg", "Orion", "Otter", "Ouphe", "Ox", "Oyster", "Pangolin", "Peasant", "Pegasus", "Pentavite", "Performer", "Pest", "Phelddagrif", "Phoenix", "Phyrexian", "Pilot", "Pincher", "Pirate", "Plant", "Platypus", "Porcupine", "Possum", "Praetor", "Primarch", "Prism", "Processor", "Q", "Qu", "Rabbit", "Raccoon", "Ranger", "Rat", "Rebel", "Reflection", "Rhino", "Rigger", "Robot", "Rogue", "Romulan", "Sable", "Salamander", "Samurai", "Sand", "Saproling", "Satyr", "Scarecrow", "Scientist", "Scion", "Scorpion", "Scout", "Sculpture", "Seal", "Serf", "Serpent", "Servo", "Shade", "Shaman", "Shapeshifter", "Shark", "Sheep", "Shi'Ar", "Siren", "Skeleton", "Skrull", "Skunk", "Slith", "Sliver", "Sloth", "Slug", "Snail", "Snake", "Soldier", "Soltari", "Sorcerer", "Spawn", "Specter", "Spellshaper", "Sphinx", "Spider", "Spike", "Spirit", "Splinter", "Sponge", "Spy", "Squid", "Squirrel", "Starfish", "Surrakar", "Survivor", "Symbiote", "Synth", "Talaxian", "Talosian", "Tamarian", "Tellarite", "Tentacle", "Tetravite", "Thalakos", "Tholian", "Thopter", "Thrull", "Tiefling", "Time Lord", "Tosk", "Toy", "Treefolk", "Tribble", "Trill", "Trilobite", "Triskelavite", "Troll", "Turtle", "Tyranid", "Unicorn", "Utrom", "Vampire", "Varmint", "Vau-N'Akat", "Vedalken", "Villain", "Volver", "Vorta", "Vulcan", "Wall", "Walrus", "Warlock", "Warrior", "Weasel", "Weird", "Werewolf", "Whale", "Wizard", "Wolf", "Wolverine", "Wombat", "Worm", "Wraith", "Wurm", "Xindi", "Yeti", "Zombie", "Zubera"]}, {"field": "subtypes", "op": "add_types", "values": ["Dragon"]}]}, "schema_version": 1, "target": {"controller": null, "exclude_source": false, "kind": "attached", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}}}"##);
        let spec = parse_continuous_characteristics_fixed_public_setting_v1_spec(6, &p).expect("continuous.characteristics.fixed-public-setting.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "continuous.characteristics.fixed-public-setting.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ContinuousCharacteristicsFixedPublicSettingV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c292d5cc-b6f4-4bb5-bc74-ff67e0643293:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature loses flying until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}: This creature loses flying until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c292d5cc_spec(6, &p).expect("activation.catalog.pinned.v1__c292d5cc");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c292d5cc", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C292d5cc(spec));
        let p = sample_payload(r##"{"op": "look_top_shared_type_reveal", "player": "$controller", "result": {"effects": [{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Creature — Wolf"}, "controller": "$controller", "name": "Wolf Token", "op": "create_token", "quantity": 1}], "mechanics": ["cr-111-tokens"], "schema_version": 1}}"##);
        let spec = parse_look_top_shared_type_reveal_spec(6, &p).expect("look_top_shared_type_reveal");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "look_top_shared_type_reveal", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::LookTopSharedTypeReveal(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::Draw(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"cumulative_payment": {"payment_per_age": {"amount": 1, "kind": "discard", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": "$controller", "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "requirements": null, "schema_version": 2}, "schema_version": 1}, "op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 7, "source": "$source.zone_object"}"##);
        let spec = parse_offer_optional_mana_payment_c2affd47_spec(6, &p).expect("offer_optional_mana_payment__c2affd47");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "offer_optional_mana_payment__c2affd47", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::OfferOptionalManaPaymentC2affd47(spec));
        let p = sample_payload(r##"{"ability": {"line_index": 0, "output": {"kind": "land_mana_potential", "schema_version": 1, "scope": "controlled_colors"}}, "event": "activate", "handler_id": "ability.activated.mana.land-potential.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_land_potential_v1_spec(6, &p).expect("ability.activated.mana.land-potential.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "ability.activated.mana.land-potential.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::AbilityActivatedManaLandPotentialV1(spec));
        let p = sample_payload(r##"{"copy_of": "$source", "copy_snapshot": "$context.myriad_copy_snapshot", "defending_player": "$context.defending_player", "op": "choose_myriad_token_destinations", "player": "$controller"}"##);
        let spec = parse_choose_myriad_token_destinations_spec(6, &p).expect("choose_myriad_token_destinations");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "choose_myriad_token_destinations", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ChooseMyriadTokenDestinations(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c2c1e44c-2a19-466f-a6d5-4cb71a940b86:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "−9", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Search your library for any number of Dragon creature cards, put them onto the battlefield, then shuffle.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": -9, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "−9: Search your library for any number of Dragon creature cards, put them onto the battlefield, then shuffle.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c2c1e44c_spec(6, &p).expect("activation.catalog.pinned.v1__c2c1e44c");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c2c1e44c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C2c1e44c(spec));
        let p = sample_payload(r##"{"count": {"maximum": 2, "minimum": 0}, "destination": "hand", "different_names": true, "op": "search", "reveal": true, "schema_version": 2, "selector": {"types": ["creature"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"}"##);
        let spec = parse_search_spec(6, &p).expect("search");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "search", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::Search(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "announced_x_symbols": 1, "builtin_semantic_key": "c2cc67bf-59c5-4e06-93a3-dcaa1bf276ba:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{X}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target player mills X cards.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{X}, {T}: Target player mills X cards.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["player"], "count": 1, "zones": ["player"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c2cc67bf_spec(6, &p).expect("activation.catalog.pinned.v1__c2cc67bf");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c2cc67bf", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C2cc67bf(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "fragment": {"kind": "exert_as_attacks", "value": {"result_semantic_key": "c2d258be-8634-4534-bb09-c064329f0940:trigger:front:n1", "schema_version": 1}}, "handler_id": "ability.static.exert-as-attacks.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_exert_as_attacks_v1_spec(6, &p).expect("ability.static.exert-as-attacks.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "ability.static.exert-as-attacks.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::AbilityStaticExertAsAttacksV1(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.conditional-creature-type-removal.v1", "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "fact": "source_paid_impending_with_time_counter", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}}"##);
        let spec = parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(6, &p).expect("continuous.characteristics.conditional-creature-type-removal.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "continuous.characteristics.conditional-creature-type-removal.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(spec));
        let p = sample_payload(r##"{"amount": 3, "op": "earthbend_land", "target": "$target.0"}"##);
        let spec = parse_earthbend_land_spec(6, &p).expect("earthbend_land");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "earthbend_land", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::EarthbendLand(spec));
        let p = sample_payload(r##"{"characteristics": {"ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n2:granted:token:1", "event": "creature.attacks", "label": "Whenever this token attacks, you gain 1 life.", "schema_version": 1, "semantic_key": "c2e2f21a-0338-44d7-96a5-5a277f0ec419:trigger:front:n2:granted:token:1"}}], "colors": ["B", "G"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Pest"}, "controller": "$controller", "name": "Pest Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::CreateToken(spec));
        let p = sample_payload(r##"{"amount": 3, "op": "lose_life", "player": "$context.defending_player"}"##);
        let spec = parse_lose_life_spec(6, &p).expect("lose_life");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "lose_life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::LoseLife(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c3039d19-8c98-4953-8943-9922b6ab45ef:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target land becomes a Swamp until its controller's next untap step.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Target land becomes a Swamp until its controller's next untap step.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["land"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c3039d19_spec(6, &p).expect("activation.catalog.pinned.v1__c3039d19");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c3039d19", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C3039d19(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"effects": [{"card": "$target.0", "controller": "$controller", "duration": "zone_object", "op": "gain_control", "source": "$source"}], "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "source_sacrifice", "predicate": null, "requirements": null, "schema_version": 7, "source_ref": "$source.zone_object"}, "player": "$controller", "schema_version": 2}"##);
        let spec = parse_offer_optional_mana_payment_c304777a_spec(6, &p).expect("offer_optional_mana_payment__c304777a");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "offer_optional_mana_payment__c304777a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::OfferOptionalManaPaymentC304777a(spec));
        let p = sample_payload(r##"{"actor": "$controller", "op": "prohibit_casting_until_end_of_turn", "player": null, "restriction": {"player_scope": "opponents", "schema_version": 1, "spell_kind": "any"}}"##);
        let spec = parse_prohibit_casting_until_end_of_turn_spec(6, &p).expect("prohibit_casting_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "prohibit_casting_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ProhibitCastingUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"keywords": ["Flying"], "op": "modify_all_matching_permanents_until_end_of_turn", "power": 0, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["wizard"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "toughness": 0}"##);
        let spec = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &p).expect("modify_all_matching_permanents_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "modify_all_matching_permanents_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c32f282f-c9c6-48f2-b226-f0f9e851c69c:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "You may put a creature card from your hand onto the battlefield.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 4, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}: You may put a creature card from your hand onto the battlefield.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c32f282f_spec(6, &p).expect("activation.catalog.pinned.v1__c32f282f");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c32f282f", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C32f282f(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "attached", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "attached-block-prohibition-v1"}}, "handler_id": "ability.static.declaration-restriction-component.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_component_v1_spec(6, &p).expect("ability.static.declaration-restriction-component.v1");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "ability.static.declaration-restriction-component.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::AbilityStaticDeclarationRestrictionComponentV1(spec));
        let p = sample_payload(r##"{"op": "exile_until_nonland_then_cast", "player": "$controller", "schema_version": 3}"##);
        let spec = parse_exile_until_nonland_then_cast_spec(6, &p).expect("exile_until_nonland_then_cast");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "exile_until_nonland_then_cast", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ExileUntilNonlandThenCast(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "c33e99c6-189e-4dcf-8b6a-64937dbad361:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}, Remove three charge counters from this artifact", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "When you next cast an instant or sorcery spell this turn, copy it. You may choose new targets for the copy.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}, Remove three charge counters from this artifact: When you next cast an instant or sorcery spell this turn, copy it. You may choose new targets for the copy.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "source_counter_removal_cost": {"amount": 3, "counter_name": "charge", "schema_version": 1}, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c33e99c6_spec(6, &p).expect("activation.catalog.pinned.v1__c33e99c6");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c33e99c6", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C33e99c6(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"card_type": null, "kind": "controllers_upkeep", "minimum": null}], "activation_limit": "once_per_turn", "builtin_semantic_key": "c3416e6c-ec46-410c-ab80-6e8fdb89f42d:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{U}, Reveal this card from your hand", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Each player draws a card.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "forecast": true, "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Forecast — {2}{U}, Reveal this card from your hand: Each player draws a card.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["hand"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_c3416e6c_spec(6, &p).expect("activation.catalog.pinned.v1__c3416e6c");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "activation.catalog.pinned.v1__c3416e6c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::ActivationCatalogPinnedV1C3416e6c(spec));
        let p = sample_payload(r##"{"corrupted_opponent_check_version": 1, "corrupted_opponent_reanimate": {"card_types": ["creature"], "controller": "$controller", "include_self_graveyard": true, "poison_threshold": 3, "tapped": false}, "op": "corrupted_opponent_reanimate", "targets": "$targets"}"##);
        let spec = parse_corrupted_opponent_reanimate_spec(6, &p).expect("corrupted_opponent_reanimate");
        let dispatched = dispatch_w8_bulk_2_9_21(6, "corrupted_opponent_reanimate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2921Spec::CorruptedOpponentReanimate(spec));
    }

}
