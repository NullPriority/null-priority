//! W8_HOOKLIST:
//! Additive Wave 8W zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 16)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `2` or `3`,
//! sorted by `oracle_id` ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8w_12_bulk_2_9_16.json`).
//!
//! Covered families (45 total):
//!   1. `ability.activated.cycling.v1` (2227bab2-36a0-47f1-a797-7b82323eca9d) -> `AbilityActivatedCyclingV1Spec`
//!   2. `ability.activated.typecycling.v1` (222fd9fc-7af4-4269-bbb9-cd7b8ac029bd) -> `AbilityActivatedTypecyclingV1Spec`
//!   3. `create_token` (223504ba-174a-46f2-a4a2-5d663a82dfd3) -> `CreateTokenSpec`
//!   4. `etb_sacrifice_unless_random_discard` (22374ec2-61b3-46eb-82ed-93bbb42403c4) -> `EtbSacrificeUnlessRandomDiscardSpec`
//!   5. `ability.activated.typecycling.v1__223db021` (223db021-979f-4312-8cb5-169ae4bf17bc) -> `AbilityActivatedTypecyclingV1223db021Spec`
//!   6. `choose_cards_apnap` (2244bef9-1e4e-44ed-9b27-810f04f9e611) -> `ChooseCardsApnapSpec`
//!   7. `activation.catalog.pinned.v1` (22517690-3ec1-49c9-951f-93eb3114423a) -> `ActivationCatalogPinnedV1Spec`
//!   8. `activation.catalog.pinned.v1__22534fab` (22534fab-2c62-4113-bcea-f305ae9f664f) -> `ActivationCatalogPinnedV122534fabSpec`
//!   9. `choose_fixed_attacking_token_destinations` (22640b75-8db6-4264-a4aa-9174c159a228) -> `ChooseFixedAttackingTokenDestinationsSpec`
//!  10. `choose_eye_for_an_eye_source` (22647b1a-5a7c-41b5-b820-b2e9f49c7aad) -> `ChooseEyeForAnEyeSourceSpec`
//!  11. `grant_declaration_restriction_until_end_of_turn` (2279005d-5434-49ce-b16a-212759c5775a) -> `GrantDeclarationRestrictionUntilEndOfTurnSpec`
//!  12. `move_public_zone_set` (2283729c-11db-471c-9f63-46092c97bd00) -> `MovePublicZoneSetSpec`
//!  13. `activation.catalog.pinned.v1__228fbae1` (228fbae1-423e-461d-b8c3-55786938a3cb) -> `ActivationCatalogPinnedV1228fbae1Spec`
//!  14. `create_distributed_tokens` (228fe7f0-54ad-411b-bedb-65a1bc2a099b) -> `CreateDistributedTokensSpec`
//!  15. `ability.static.declaration-restriction.v1` (2296370c-fe34-4df6-92a5-260f1634bede) -> `AbilityStaticDeclarationRestrictionV1Spec`
//!  16. `choose_cards_apnap__22a189a9` (22a189a9-e755-4cbb-b419-5ba2e5acbe1b) -> `ChooseCardsApnap22a189a9Spec`
//!  17. `ability.static.enchant.v1` (22a23706-a5fe-46f3-b845-6f58d558c723) -> `AbilityStaticEnchantV1Spec`
//!  18. `schedule_fixed_object_action` (22b0de2d-47a8-4269-ba21-4bc2b4b10b40) -> `ScheduleFixedObjectActionSpec`
//!  19. `activation.catalog.pinned.v1__22b7975c` (22b7975c-37a5-4895-b209-bdeeec0c6aea) -> `ActivationCatalogPinnedV122b7975cSpec`
//!  20. `modification.cast-cost.fixed-query.v1` (22ba474e-f6e6-450d-a4cf-0739f0b51079) -> `ModificationCastCostFixedQueryV1Spec`
//!  21. `activation.catalog.pinned.v1__22c3b484` (22c3b484-0f96-4051-807c-fc0fcb7cd1a8) -> `ActivationCatalogPinnedV122c3b484Spec`
//!  22. `continuous.ability.fixed-query-keyword-grant.v1` (22c53662-51b9-4a8c-8ec7-e8b456a268b7) -> `ContinuousAbilityFixedQueryKeywordGrantV1Spec`
//!  23. `activation.catalog.pinned.v1__22c74e4b` (22c74e4b-b1fe-4a35-acd8-fa4840af3c06) -> `ActivationCatalogPinnedV122c74e4bSpec`
//!  24. `life` (22c8c952-2713-418e-8259-aea09b4e740b) -> `LifeSpec`
//!  25. `activation.catalog.pinned.v1__22e0e822` (22e0e822-c4aa-4ec1-b7e4-0c1c869ef71b) -> `ActivationCatalogPinnedV122e0e822Spec`
//!  26. `return_random_graveyard_cards` (22e36922-a81a-4a0c-b698-51b48bd91ce6) -> `ReturnRandomGraveyardCardsSpec`
//!  27. `create_token__22e70ad0` (22e70ad0-1a9c-4d9e-8cc1-ebea485282ca) -> `CreateToken22e70ad0Spec`
//!  28. `ability.static.battlefield-creature-activation-grant.v1` (22f0dbbb-9d8d-42bc-8903-fc0b65e00952) -> `AbilityStaticBattlefieldCreatureActivationGrantV1Spec`
//!  29. `fixed_impulse_access` (22f259b3-9de1-44a1-a89d-f2f1b1249d4d) -> `FixedImpulseAccessSpec`
//!  30. `damage` (22f5f39d-0898-4c47-8fa8-7d97102d3229) -> `DamageSpec`
//!  31. `place_counters` (22fa5324-ed3b-4b97-89b4-31c1f86d6ead) -> `PlaceCountersSpec`
//!  32. `ability.static.declaration-restriction.v1__22ff4e16` (22ff4e16-5c66-4076-94cc-32c281d42f03) -> `AbilityStaticDeclarationRestrictionV122ff4e16Spec`
//!  33. `ability.static.query-characteristic-modifier.v1` (230e0bf3-3f17-4968-8723-3fb6a0909816) -> `AbilityStaticQueryCharacteristicModifierV1Spec`
//!  34. `ability.static.query-power-toughness-definition.v1` (23140c6f-c674-4d13-9b78-bce0ffcb981f) -> `AbilityStaticQueryPowerToughnessDefinitionV1Spec`
//!  35. `apply_source_characteristics_until_end_of_turn` (2315b044-bfd2-40dd-a73e-4cf064b36999) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!  36. `activation.catalog.pinned.v1__2317a33f` (2317a33f-665e-4cbc-bb5c-16b912ac2eef) -> `ActivationCatalogPinnedV12317a33fSpec`
//!  37. `modify_stats_until_end_of_turn` (23195903-04e1-4461-a4ac-f0ce39f21c20) -> `ModifyStatsUntilEndOfTurnSpec`
//!  38. `return_graveyard_card_to_owner_hand` (231ca538-b277-4c12-979f-57640a0e87f0) -> `ReturnGraveyardCardToOwnerHandSpec`
//!  39. `destroy` (231f8edb-4ea1-44be-8794-b76a31462dfc) -> `DestroySpec`
//!  40. `ability.activated.mana.fixed-output.v1` (23216e59-f147-4bb7-a698-12777c2f8584) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  41. `continuous.characteristics.graveyard-public-state.v1` (232284f7-c623-4895-9ab9-8b1a39926830) -> `ContinuousCharacteristicsGraveyardPublicStateV1Spec`
//!  42. `activation.catalog.pinned.v1__23270e4a` (23270e4a-a222-4ffb-a946-d0e20d665187) -> `ActivationCatalogPinnedV123270e4aSpec`
//!  43. `ability.static.landwalk-block-permission.v1` (232d7613-4156-4bf5-9746-97fc79e4193d) -> `AbilityStaticLandwalkBlockPermissionV1Spec`
//!  44. `activation.catalog.pinned.v1__23320d55` (23320d55-80cb-4da3-a53c-8c75abdc8c8f) -> `ActivationCatalogPinnedV123320d55Spec`
//!  45. `replacement.zone.tribute-entry.v1` (2341b59b-ce46-4efe-be94-c3851d3cd9e8) -> `ReplacementZoneTributeEntryV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_16;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "ability.activated.cycling.v1" => super::w8_bulk_2_9_16::parse_ability_activated_cycling_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.typecycling.v1" => super::w8_bulk_2_9_16::parse_ability_activated_typecycling_v1_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_16::parse_create_token_spec(ctx.schema_version, node)
//!      - "etb_sacrifice_unless_random_discard" => super::w8_bulk_2_9_16::parse_etb_sacrifice_unless_random_discard_spec(ctx.schema_version, node)
//!      - "ability.activated.typecycling.v1__223db021" => super::w8_bulk_2_9_16::parse_ability_activated_typecycling_v1_223db021_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_16::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__22534fab" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_22534fab_spec(ctx.schema_version, node)
//!      - "choose_fixed_attacking_token_destinations" => super::w8_bulk_2_9_16::parse_choose_fixed_attacking_token_destinations_spec(ctx.schema_version, node)
//!      - "choose_eye_for_an_eye_source" => super::w8_bulk_2_9_16::parse_choose_eye_for_an_eye_source_spec(ctx.schema_version, node)
//!      - "grant_declaration_restriction_until_end_of_turn" => super::w8_bulk_2_9_16::parse_grant_declaration_restriction_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "move_public_zone_set" => super::w8_bulk_2_9_16::parse_move_public_zone_set_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__228fbae1" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_228fbae1_spec(ctx.schema_version, node)
//!      - "create_distributed_tokens" => super::w8_bulk_2_9_16::parse_create_distributed_tokens_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_16::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap__22a189a9" => super::w8_bulk_2_9_16::parse_choose_cards_apnap_22a189a9_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1" => super::w8_bulk_2_9_16::parse_ability_static_enchant_v1_spec(ctx.schema_version, node)
//!      - "schedule_fixed_object_action" => super::w8_bulk_2_9_16::parse_schedule_fixed_object_action_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__22b7975c" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_22b7975c_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.fixed-query.v1" => super::w8_bulk_2_9_16::parse_modification_cast_cost_fixed_query_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__22c3b484" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_22c3b484_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-keyword-grant.v1" => super::w8_bulk_2_9_16::parse_continuous_ability_fixed_query_keyword_grant_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__22c74e4b" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_22c74e4b_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_16::parse_life_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__22e0e822" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_22e0e822_spec(ctx.schema_version, node)
//!      - "return_random_graveyard_cards" => super::w8_bulk_2_9_16::parse_return_random_graveyard_cards_spec(ctx.schema_version, node)
//!      - "create_token__22e70ad0" => super::w8_bulk_2_9_16::parse_create_token_22e70ad0_spec(ctx.schema_version, node)
//!      - "ability.static.battlefield-creature-activation-grant.v1" => super::w8_bulk_2_9_16::parse_ability_static_battlefield_creature_activation_grant_v1_spec(ctx.schema_version, node)
//!      - "fixed_impulse_access" => super::w8_bulk_2_9_16::parse_fixed_impulse_access_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_16::parse_damage_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_16::parse_place_counters_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__22ff4e16" => super::w8_bulk_2_9_16::parse_ability_static_declaration_restriction_v1_22ff4e16_spec(ctx.schema_version, node)
//!      - "ability.static.query-characteristic-modifier.v1" => super::w8_bulk_2_9_16::parse_ability_static_query_characteristic_modifier_v1_spec(ctx.schema_version, node)
//!      - "ability.static.query-power-toughness-definition.v1" => super::w8_bulk_2_9_16::parse_ability_static_query_power_toughness_definition_v1_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_16::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__2317a33f" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_2317a33f_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_16::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "return_graveyard_card_to_owner_hand" => super::w8_bulk_2_9_16::parse_return_graveyard_card_to_owner_hand_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_16::parse_destroy_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_16::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.graveyard-public-state.v1" => super::w8_bulk_2_9_16::parse_continuous_characteristics_graveyard_public_state_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__23270e4a" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_23270e4a_spec(ctx.schema_version, node)
//!      - "ability.static.landwalk-block-permission.v1" => super::w8_bulk_2_9_16::parse_ability_static_landwalk_block_permission_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__23320d55" => super::w8_bulk_2_9_16::parse_activation_catalog_pinned_v1_23320d55_spec(ctx.schema_version, node)
//!      - "replacement.zone.tribute-entry.v1" => super::w8_bulk_2_9_16::parse_replacement_zone_tribute_entry_v1_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_16_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_16_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_16_SCHEMA_VERSION}, got {schema_version}"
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
const ABILITY_ACTIVATED_CYCLING_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_TYPECYCLING_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const ETB_SACRIFICE_UNLESS_RANDOM_DISCARD_KEYS: &[&str] = &["etb_sacrifice_unless_random_discard", "etb_sacrifice_unless_random_discard_version", "op"];
const ABILITY_ACTIVATED_TYPECYCLING_V1_223DB021_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "target", "target_sacrifice_toughness_life", "then", "zone"];
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_22534FAB_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_KEYS: &[&str] = &["characteristics", "name", "op", "opponent_scope", "player", "quantity", "tapped", "token_entry_version"];
const CHOOSE_EYE_FOR_AN_EYE_SOURCE_KEYS: &[&str] = &["op", "schema_version"];
const GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_KEYS: &[&str] = &["cards", "op", "restriction"];
const MOVE_PUBLIC_ZONE_SET_KEYS: &[&str] = &["op", "set", "source"];
const ACTIVATION_CATALOG_PINNED_V1_228FBAE1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CREATE_DISTRIBUTED_TOKENS_KEYS: &[&str] = &["controller", "op", "scope", "target", "token"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const CHOOSE_CARDS_APNAP_22A189A9_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const ABILITY_STATIC_ENCHANT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const SCHEDULE_FIXED_OBJECT_ACTION_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const ACTIVATION_CATALOG_PINNED_V1_22B7975C_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_22C3B484_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_22C74E4B_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const LIFE_KEYS: &[&str] = &["delta", "op", "public_life_gain_version", "scope"];
const ACTIVATION_CATALOG_PINNED_V1_22E0E822_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const RETURN_RANDOM_GRAVEYARD_CARDS_KEYS: &[&str] = &["actor", "count", "op", "selection"];
const CREATE_TOKEN_22E70AD0_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const ABILITY_STATIC_BATTLEFIELD_CREATURE_ACTIVATION_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const FIXED_IMPULSE_ACCESS_KEYS: &[&str] = &["count", "duration", "op", "player"];
const DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_22FF4E16_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_2317A33F_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_KEYS: &[&str] = &["card", "op"];
const DESTROY_KEYS: &[&str] = &["card", "op"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_GRAVEYARD_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const ACTIVATION_CATALOG_PINNED_V1_23270E4A_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_LANDWALK_BLOCK_PERMISSION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_23320D55_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_TRIBUTE_ENTRY_V1_KEYS: &[&str] = &["amount", "event", "handler_id", "link_id", "schema_version"];

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedCyclingV1SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedCyclingV1SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedCyclingV1SpecAbilityManaCost,
    pub oracle_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedCyclingV1Spec {
    pub ability: AbilityActivatedCyclingV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1SpecAbilitySearchSelector {
    pub subtypes_any: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub label: String,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedTypecyclingV1SpecAbilityManaCost,
    pub oracle_line: String,
    pub search_selector: AbilityActivatedTypecyclingV1SpecAbilitySearchSelector,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1Spec {
    pub ability: AbilityActivatedTypecyclingV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbSacrificeUnlessRandomDiscardSpecEtbSacrificeUnlessRandomDiscard {
    pub controller: String,
    pub discard_count: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbSacrificeUnlessRandomDiscardSpec {
    pub etb_sacrifice_unless_random_discard: EtbSacrificeUnlessRandomDiscardSpecEtbSacrificeUnlessRandomDiscard,
    pub etb_sacrifice_unless_random_discard_version: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1223db021SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1223db021SpecAbilitySearchSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1223db021SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub label: String,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedTypecyclingV1223db021SpecAbilityManaCost,
    pub oracle_line: String,
    pub search_selector: AbilityActivatedTypecyclingV1223db021SpecAbilitySearchSelector,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1223db021Spec {
    pub ability: AbilityActivatedTypecyclingV1223db021SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpecPredicateStatePredicate {
    pub attacking: bool,
    pub blocking: Option<Value>,
    pub counter_name: Option<Value>,
    pub enchanted: Option<Value>,
    pub entered_this_turn: bool,
    pub equipped: Option<Value>,
    pub minimum_counter_count: Option<Value>,
    pub modified: Option<Value>,
    pub monstrous: Option<Value>,
    pub tapped: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpecPredicate {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: ChooseCardsApnapSpecPredicateStatePredicate,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpecTargetSacrificeToughnessLife {
    pub recipient: String,
    pub relation: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub target: String,
    pub target_sacrifice_toughness_life: ChooseCardsApnapSpecTargetSacrificeToughnessLife,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV1SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: Option<Value>,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: ActivationCatalogPinnedV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122534fabSpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122534fabSpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV122534fabSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: Option<Value>,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122534fabSpec {
    pub ability: ActivationCatalogPinnedV122534fabSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseFixedAttackingTokenDestinationsSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseFixedAttackingTokenDestinationsSpecOpponentScope {
    pub destination: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseFixedAttackingTokenDestinationsSpec {
    pub characteristics: ChooseFixedAttackingTokenDestinationsSpecCharacteristics,
    pub name: String,
    pub op: String,
    pub opponent_scope: ChooseFixedAttackingTokenDestinationsSpecOpponentScope,
    pub player: String,
    pub quantity: i64,
    pub tapped: bool,
    pub token_entry_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseEyeForAnEyeSourceSpec {
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub cards: String,
    pub op: String,
    pub restriction: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSet {
    pub mixed_zone_exile: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpec {
    pub op: String,
    pub set: MovePublicZoneSetSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1228fbae1SpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1228fbae1SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV1228fbae1SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: Option<Value>,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1228fbae1Spec {
    pub ability: ActivationCatalogPinnedV1228fbae1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDistributedTokensSpecTokenCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDistributedTokensSpecToken {
    pub characteristics: CreateDistributedTokensSpecTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDistributedTokensSpec {
    pub controller: String,
    pub op: String,
    pub scope: String,
    pub target: String,
    pub token: CreateDistributedTokensSpecToken,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueMatching {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposing {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueSubject {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: Option<Value>,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV1SpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposing,
    pub option_relation: String,
    pub scope: String,
    pub subject: AbilityStaticDeclarationRestrictionV1SpecFragmentValueSubject,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRestrictionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRestrictionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap22a189a9SpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap22a189a9Spec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnap22a189a9SpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1SpecFragmentValue {
    pub controller_relation: String,
    pub object_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: AbilityStaticEnchantV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectActionSpec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122b7975cSpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122b7975cSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub source_exclusion: bool,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122b7975cSpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV122b7975cSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV122b7975cSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122b7975cSpec {
    pub ability: ActivationCatalogPinnedV122b7975cSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1SpecModifierManaAdjustment {
    #[serde(rename = "GENERIC")]
    pub generic: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1SpecModifierPredicatesAnyItem {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1SpecModifier {
    pub affected_controller: String,
    pub cast_origin_zones: Vec<Value>,
    pub excluded_cast_origin_zones: Vec<Value>,
    pub mana_adjustment: ModificationCastCostFixedQueryV1SpecModifierManaAdjustment,
    pub maximum_mana_value: Option<Value>,
    pub minimum_mana_value: Option<Value>,
    pub multiplier: Option<Value>,
    pub ordinal: String,
    pub predicates_any: Vec<ModificationCastCostFixedQueryV1SpecModifierPredicatesAnyItem>,
    pub schema_version: i64,
    pub turn_relation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ModificationCastCostFixedQueryV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c3b484SpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c3b484SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV122c3b484SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: Option<Value>,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c3b484Spec {
    pub ability: ActivationCatalogPinnedV122c3b484SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecModifierAddAbilityFragmentsItemValue {
    pub amount: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: ContinuousAbilityFixedQueryKeywordGrantV1SpecModifierAddAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub add_ability_fragments: Vec<ContinuousAbilityFixedQueryKeywordGrantV1SpecModifierAddAbilityFragmentsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1Spec {
    pub condition: ContinuousAbilityFixedQueryKeywordGrantV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryKeywordGrantV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c74e4bSpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c74e4bSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub owner_relation: String,
    pub same_owner: bool,
    pub up_to: i64,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c74e4bSpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV122c74e4bSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV122c74e4bSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122c74e4bSpec {
    pub ability: ActivationCatalogPinnedV122c74e4bSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecDelta {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: LifeSpecDelta,
    pub op: String,
    pub public_life_gain_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122e0e822SpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122e0e822SpecAbilitySourceCounterRemovalCost {
    pub amount: i64,
    pub counter_name: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122e0e822SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV122e0e822SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub source_counter_removal_cost: ActivationCatalogPinnedV122e0e822SpecAbilitySourceCounterRemovalCost,
    pub tap_source: bool,
    pub target_schema: Option<Value>,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122e0e822Spec {
    pub ability: ActivationCatalogPinnedV122e0e822SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnRandomGraveyardCardsSpecSelection {
    pub schema_version: i64,
    pub subject: String,
    pub subtype: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnRandomGraveyardCardsSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub selection: ReturnRandomGraveyardCardsSpecSelection,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken22e70ad0SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken22e70ad0Spec {
    pub characteristics: CreateToken22e70ad0SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBattlefieldCreatureActivationGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedImpulseAccessSpec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueConditionPredicatesAnyItem {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<String>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueCondition {
    pub compare_player: Option<Value>,
    pub exclude_source: bool,
    pub kind: String,
    pub maximum: Option<Value>,
    pub minimum: i64,
    pub player: String,
    pub predicates_any: Vec<AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueConditionPredicatesAnyItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueMatching {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueOpposing {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueSubject {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueCondition,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueOpposing,
    pub option_relation: Option<Value>,
    pub scope: String,
    pub subject: AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValueSubject,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRestrictionV122ff4e16SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV122ff4e16Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRestrictionV122ff4e16SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1SpecFragmentValueQuantityQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1SpecFragmentValueQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: AbilityStaticQueryCharacteristicModifierV1SpecFragmentValueQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1SpecFragmentValue {
    pub add_abilities: Vec<Value>,
    pub calculation: String,
    pub minimum_count: i64,
    pub power: i64,
    pub quantity: AbilityStaticQueryCharacteristicModifierV1SpecFragmentValueQuantity,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticQueryCharacteristicModifierV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1Spec {
    pub event: String,
    pub fragment: AbilityStaticQueryCharacteristicModifierV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValueQuantityQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: bool,
    pub types_all: Vec<Value>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValueQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValueQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValue {
    pub define_power: bool,
    pub define_toughness: bool,
    pub quantity: AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValueQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticQueryPowerToughnessDefinitionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecCharacteristicsSettings {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Vec<String>,
    pub colors: Option<Value>,
    pub creature_subtypes: Vec<String>,
    pub keywords: Vec<Value>,
    pub remove_all_abilities: bool,
    pub retain_creature_subtypes: bool,
    pub retain_types: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecCharacteristics {
    pub protection_color: Option<Value>,
    pub settings: ApplySourceCharacteristicsUntilEndOfTurnSpecCharacteristicsSettings,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: ApplySourceCharacteristicsUntilEndOfTurnSpecCharacteristics,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12317a33fSpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12317a33fSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub source_exclusion: bool,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12317a33fSpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV12317a33fSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV12317a33fSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12317a33fSpec {
    pub ability: ActivationCatalogPinnedV12317a33fSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantityQueryStatePredicate {
    pub attacking: bool,
    pub blocking: Option<Value>,
    pub counter_name: Option<Value>,
    pub enchanted: Option<Value>,
    pub entered_this_turn: bool,
    pub equipped: Option<Value>,
    pub minimum_counter_count: Option<Value>,
    pub modified: Option<Value>,
    pub monstrous: Option<Value>,
    pub tapped: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: ModifyStatsUntilEndOfTurnSpecPowerQuantityQueryStatePredicate,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyStatsUntilEndOfTurnSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecToughnessQuantityQueryStatePredicate {
    pub attacking: bool,
    pub blocking: Option<Value>,
    pub counter_name: Option<Value>,
    pub enchanted: Option<Value>,
    pub entered_this_turn: bool,
    pub equipped: Option<Value>,
    pub minimum_counter_count: Option<Value>,
    pub modified: Option<Value>,
    pub monstrous: Option<Value>,
    pub tapped: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecToughnessQuantityQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: ModifyStatsUntilEndOfTurnSpecToughnessQuantityQueryStatePredicate,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ModifyStatsUntilEndOfTurnSpecToughnessQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyStatsUntilEndOfTurnSpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: ModifyStatsUntilEndOfTurnSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV1SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: AbilityActivatedManaFixedOutputV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1SpecSourceConditionQuantityQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1SpecSourceConditionQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ContinuousCharacteristicsGraveyardPublicStateV1SpecSourceConditionQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1SpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: ContinuousCharacteristicsGraveyardPublicStateV1SpecSourceConditionQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1SpecTargetPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1SpecTarget {
    pub exclude_source: bool,
    pub kind: String,
    pub predicate: ContinuousCharacteristicsGraveyardPublicStateV1SpecTargetPredicate,
    pub target_controller: String,
    pub types_all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsGraveyardPublicStateV1SpecModifier,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsGraveyardPublicStateV1SpecSourceCondition,
    pub target: ContinuousCharacteristicsGraveyardPublicStateV1SpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123270e4aSpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123270e4aSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123270e4aSpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV123270e4aSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV123270e4aSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123270e4aSpec {
    pub ability: ActivationCatalogPinnedV123270e4aSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticLandwalkBlockPermissionV1SpecFragmentValue {
    pub keyword: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticLandwalkBlockPermissionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticLandwalkBlockPermissionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticLandwalkBlockPermissionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticLandwalkBlockPermissionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123320d55SpecAbilityMana {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123320d55SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub owner_relation: String,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123320d55SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivationCatalogPinnedV123320d55SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV123320d55SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123320d55Spec {
    pub ability: ActivationCatalogPinnedV123320d55SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneTributeEntryV1Spec {
    pub amount: i64,
    pub event: String,
    pub handler_id: String,
    pub link_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parser Entrypoints (45)
// ---------------------------------------------------------------------------

pub fn parse_ability_activated_cycling_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedCyclingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_CYCLING_V1_KEYS,
        ("handler_id", "ability.activated.cycling.v1"),
        "w8_bulk_2_9_16::ability.activated.cycling.v1",
    )
}

pub fn parse_ability_activated_typecycling_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedTypecyclingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_TYPECYCLING_V1_KEYS,
        ("handler_id", "ability.activated.typecycling.v1"),
        "w8_bulk_2_9_16::ability.activated.typecycling.v1",
    )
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
        "w8_bulk_2_9_16::create_token",
    )
}

pub fn parse_etb_sacrifice_unless_random_discard_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EtbSacrificeUnlessRandomDiscardSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ETB_SACRIFICE_UNLESS_RANDOM_DISCARD_KEYS,
        ("op", "etb_sacrifice_unless_random_discard"),
        "w8_bulk_2_9_16::etb_sacrifice_unless_random_discard",
    )
}

pub fn parse_ability_activated_typecycling_v1_223db021_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedTypecyclingV1223db021Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_TYPECYCLING_V1_223DB021_KEYS,
        ("handler_id", "ability.activated.typecycling.v1"),
        "w8_bulk_2_9_16::ability.activated.typecycling.v1__223db021",
    )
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
        "w8_bulk_2_9_16::choose_cards_apnap",
    )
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
        "w8_bulk_2_9_16::activation.catalog.pinned.v1",
    )
}

pub fn parse_activation_catalog_pinned_v1_22534fab_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV122534fabSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_22534FAB_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__22534fab",
    )
}

pub fn parse_choose_fixed_attacking_token_destinations_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseFixedAttackingTokenDestinationsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_KEYS,
        ("op", "choose_fixed_attacking_token_destinations"),
        "w8_bulk_2_9_16::choose_fixed_attacking_token_destinations",
    )
}

pub fn parse_choose_eye_for_an_eye_source_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseEyeForAnEyeSourceSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_EYE_FOR_AN_EYE_SOURCE_KEYS,
        ("op", "choose_eye_for_an_eye_source"),
        "w8_bulk_2_9_16::choose_eye_for_an_eye_source",
    )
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
        "w8_bulk_2_9_16::grant_declaration_restriction_until_end_of_turn",
    )
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVE_PUBLIC_ZONE_SET_KEYS,
        ("op", "move_public_zone_set"),
        "w8_bulk_2_9_16::move_public_zone_set",
    )
}

pub fn parse_activation_catalog_pinned_v1_228fbae1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1228fbae1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_228FBAE1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__228fbae1",
    )
}

pub fn parse_create_distributed_tokens_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateDistributedTokensSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_DISTRIBUTED_TOKENS_KEYS,
        ("op", "create_distributed_tokens"),
        "w8_bulk_2_9_16::create_distributed_tokens",
    )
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
        "w8_bulk_2_9_16::ability.static.declaration-restriction.v1",
    )
}

pub fn parse_choose_cards_apnap_22a189a9_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCardsApnap22a189a9Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_CARDS_APNAP_22A189A9_KEYS,
        ("op", "choose_cards_apnap"),
        "w8_bulk_2_9_16::choose_cards_apnap__22a189a9",
    )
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
        "w8_bulk_2_9_16::ability.static.enchant.v1",
    )
}

pub fn parse_schedule_fixed_object_action_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SCHEDULE_FIXED_OBJECT_ACTION_KEYS,
        ("op", "schedule_fixed_object_action"),
        "w8_bulk_2_9_16::schedule_fixed_object_action",
    )
}

pub fn parse_activation_catalog_pinned_v1_22b7975c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV122b7975cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_22B7975C_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__22b7975c",
    )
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
        "w8_bulk_2_9_16::modification.cast-cost.fixed-query.v1",
    )
}

pub fn parse_activation_catalog_pinned_v1_22c3b484_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV122c3b484Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_22C3B484_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__22c3b484",
    )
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
        "w8_bulk_2_9_16::continuous.ability.fixed-query-keyword-grant.v1",
    )
}

pub fn parse_activation_catalog_pinned_v1_22c74e4b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV122c74e4bSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_22C74E4B_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__22c74e4b",
    )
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
        "w8_bulk_2_9_16::life",
    )
}

pub fn parse_activation_catalog_pinned_v1_22e0e822_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV122e0e822Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_22E0E822_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__22e0e822",
    )
}

pub fn parse_return_random_graveyard_cards_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReturnRandomGraveyardCardsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETURN_RANDOM_GRAVEYARD_CARDS_KEYS,
        ("op", "return_random_graveyard_cards"),
        "w8_bulk_2_9_16::return_random_graveyard_cards",
    )
}

pub fn parse_create_token_22e70ad0_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateToken22e70ad0Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_22E70AD0_KEYS,
        ("op", "create_token"),
        "w8_bulk_2_9_16::create_token__22e70ad0",
    )
}

pub fn parse_ability_static_battlefield_creature_activation_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticBattlefieldCreatureActivationGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_BATTLEFIELD_CREATURE_ACTIVATION_GRANT_V1_KEYS,
        ("handler_id", "ability.static.battlefield-creature-activation-grant.v1"),
        "w8_bulk_2_9_16::ability.static.battlefield-creature-activation-grant.v1",
    )
}

pub fn parse_fixed_impulse_access_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedImpulseAccessSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_IMPULSE_ACCESS_KEYS,
        ("op", "fixed_impulse_access"),
        "w8_bulk_2_9_16::fixed_impulse_access",
    )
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
        "w8_bulk_2_9_16::damage",
    )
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
        "w8_bulk_2_9_16::place_counters",
    )
}

pub fn parse_ability_static_declaration_restriction_v1_22ff4e16_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV122ff4e16Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_22FF4E16_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "w8_bulk_2_9_16::ability.static.declaration-restriction.v1__22ff4e16",
    )
}

pub fn parse_ability_static_query_characteristic_modifier_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_KEYS,
        ("handler_id", "ability.static.query-characteristic-modifier.v1"),
        "w8_bulk_2_9_16::ability.static.query-characteristic-modifier.v1",
    )
}

pub fn parse_ability_static_query_power_toughness_definition_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryPowerToughnessDefinitionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS,
        ("handler_id", "ability.static.query-power-toughness-definition.v1"),
        "w8_bulk_2_9_16::ability.static.query-power-toughness-definition.v1",
    )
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
        "w8_bulk_2_9_16::apply_source_characteristics_until_end_of_turn",
    )
}

pub fn parse_activation_catalog_pinned_v1_2317a33f_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV12317a33fSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_2317A33F_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__2317a33f",
    )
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
        "w8_bulk_2_9_16::modify_stats_until_end_of_turn",
    )
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_KEYS,
        ("op", "return_graveyard_card_to_owner_hand"),
        "w8_bulk_2_9_16::return_graveyard_card_to_owner_hand",
    )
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
        "w8_bulk_2_9_16::destroy",
    )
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
        "w8_bulk_2_9_16::ability.activated.mana.fixed-output.v1",
    )
}

pub fn parse_continuous_characteristics_graveyard_public_state_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsGraveyardPublicStateV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_GRAVEYARD_PUBLIC_STATE_V1_KEYS,
        ("handler_id", "continuous.characteristics.graveyard-public-state.v1"),
        "w8_bulk_2_9_16::continuous.characteristics.graveyard-public-state.v1",
    )
}

pub fn parse_activation_catalog_pinned_v1_23270e4a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV123270e4aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_23270E4A_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__23270e4a",
    )
}

pub fn parse_ability_static_landwalk_block_permission_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticLandwalkBlockPermissionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_LANDWALK_BLOCK_PERMISSION_V1_KEYS,
        ("handler_id", "ability.static.landwalk-block-permission.v1"),
        "w8_bulk_2_9_16::ability.static.landwalk-block-permission.v1",
    )
}

pub fn parse_activation_catalog_pinned_v1_23320d55_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV123320d55Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_23320D55_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "w8_bulk_2_9_16::activation.catalog.pinned.v1__23320d55",
    )
}

pub fn parse_replacement_zone_tribute_entry_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneTributeEntryV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_TRIBUTE_ENTRY_V1_KEYS,
        ("handler_id", "replacement.zone.tribute-entry.v1"),
        "w8_bulk_2_9_16::replacement.zone.tribute-entry.v1",
    )
}

// ---------------------------------------------------------------------------
// Dispatcher Enum & Function
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2916Spec {
    AbilityActivatedCyclingV1(AbilityActivatedCyclingV1Spec),
    AbilityActivatedTypecyclingV1(AbilityActivatedTypecyclingV1Spec),
    CreateToken(CreateTokenSpec),
    EtbSacrificeUnlessRandomDiscard(EtbSacrificeUnlessRandomDiscardSpec),
    AbilityActivatedTypecyclingV1223db021(AbilityActivatedTypecyclingV1223db021Spec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    ActivationCatalogPinnedV122534fab(ActivationCatalogPinnedV122534fabSpec),
    ChooseFixedAttackingTokenDestinations(ChooseFixedAttackingTokenDestinationsSpec),
    ChooseEyeForAnEyeSource(ChooseEyeForAnEyeSourceSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    ActivationCatalogPinnedV1228fbae1(ActivationCatalogPinnedV1228fbae1Spec),
    CreateDistributedTokens(CreateDistributedTokensSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ChooseCardsApnap22a189a9(ChooseCardsApnap22a189a9Spec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    ScheduleFixedObjectAction(ScheduleFixedObjectActionSpec),
    ActivationCatalogPinnedV122b7975c(ActivationCatalogPinnedV122b7975cSpec),
    ModificationCastCostFixedQueryV1(ModificationCastCostFixedQueryV1Spec),
    ActivationCatalogPinnedV122c3b484(ActivationCatalogPinnedV122c3b484Spec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    ActivationCatalogPinnedV122c74e4b(ActivationCatalogPinnedV122c74e4bSpec),
    Life(LifeSpec),
    ActivationCatalogPinnedV122e0e822(ActivationCatalogPinnedV122e0e822Spec),
    ReturnRandomGraveyardCards(ReturnRandomGraveyardCardsSpec),
    CreateToken22e70ad0(CreateToken22e70ad0Spec),
    AbilityStaticBattlefieldCreatureActivationGrantV1(AbilityStaticBattlefieldCreatureActivationGrantV1Spec),
    FixedImpulseAccess(FixedImpulseAccessSpec),
    Damage(DamageSpec),
    PlaceCounters(PlaceCountersSpec),
    AbilityStaticDeclarationRestrictionV122ff4e16(AbilityStaticDeclarationRestrictionV122ff4e16Spec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    AbilityStaticQueryPowerToughnessDefinitionV1(AbilityStaticQueryPowerToughnessDefinitionV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ActivationCatalogPinnedV12317a33f(ActivationCatalogPinnedV12317a33fSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ReturnGraveyardCardToOwnerHand(ReturnGraveyardCardToOwnerHandSpec),
    Destroy(DestroySpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ContinuousCharacteristicsGraveyardPublicStateV1(ContinuousCharacteristicsGraveyardPublicStateV1Spec),
    ActivationCatalogPinnedV123270e4a(ActivationCatalogPinnedV123270e4aSpec),
    AbilityStaticLandwalkBlockPermissionV1(AbilityStaticLandwalkBlockPermissionV1Spec),
    ActivationCatalogPinnedV123320d55(ActivationCatalogPinnedV123320d55Spec),
    ReplacementZoneTributeEntryV1(ReplacementZoneTributeEntryV1Spec),
}

pub fn dispatch_w8_bulk_2_9_16(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2916Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_16")?;
    match family_key {
        "ability.activated.cycling.v1" => Ok(Some(W8Bulk2916Spec::AbilityActivatedCyclingV1(parse_ability_activated_cycling_v1_spec(schema_version, value)?))),
        "ability.activated.typecycling.v1" => Ok(Some(W8Bulk2916Spec::AbilityActivatedTypecyclingV1(parse_ability_activated_typecycling_v1_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2916Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "etb_sacrifice_unless_random_discard" => Ok(Some(W8Bulk2916Spec::EtbSacrificeUnlessRandomDiscard(parse_etb_sacrifice_unless_random_discard_spec(schema_version, value)?))),
        "ability.activated.typecycling.v1__223db021" => Ok(Some(W8Bulk2916Spec::AbilityActivatedTypecyclingV1223db021(parse_ability_activated_typecycling_v1_223db021_spec(schema_version, value)?))),
        "choose_cards_apnap" => Ok(Some(W8Bulk2916Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__22534fab" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV122534fab(parse_activation_catalog_pinned_v1_22534fab_spec(schema_version, value)?))),
        "choose_fixed_attacking_token_destinations" => Ok(Some(W8Bulk2916Spec::ChooseFixedAttackingTokenDestinations(parse_choose_fixed_attacking_token_destinations_spec(schema_version, value)?))),
        "choose_eye_for_an_eye_source" => Ok(Some(W8Bulk2916Spec::ChooseEyeForAnEyeSource(parse_choose_eye_for_an_eye_source_spec(schema_version, value)?))),
        "grant_declaration_restriction_until_end_of_turn" => Ok(Some(W8Bulk2916Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, value)?))),
        "move_public_zone_set" => Ok(Some(W8Bulk2916Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__228fbae1" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV1228fbae1(parse_activation_catalog_pinned_v1_228fbae1_spec(schema_version, value)?))),
        "create_distributed_tokens" => Ok(Some(W8Bulk2916Spec::CreateDistributedTokens(parse_create_distributed_tokens_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1" => Ok(Some(W8Bulk2916Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?))),
        "choose_cards_apnap__22a189a9" => Ok(Some(W8Bulk2916Spec::ChooseCardsApnap22a189a9(parse_choose_cards_apnap_22a189a9_spec(schema_version, value)?))),
        "ability.static.enchant.v1" => Ok(Some(W8Bulk2916Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, value)?))),
        "schedule_fixed_object_action" => Ok(Some(W8Bulk2916Spec::ScheduleFixedObjectAction(parse_schedule_fixed_object_action_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__22b7975c" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV122b7975c(parse_activation_catalog_pinned_v1_22b7975c_spec(schema_version, value)?))),
        "modification.cast-cost.fixed-query.v1" => Ok(Some(W8Bulk2916Spec::ModificationCastCostFixedQueryV1(parse_modification_cast_cost_fixed_query_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__22c3b484" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV122c3b484(parse_activation_catalog_pinned_v1_22c3b484_spec(schema_version, value)?))),
        "continuous.ability.fixed-query-keyword-grant.v1" => Ok(Some(W8Bulk2916Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__22c74e4b" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV122c74e4b(parse_activation_catalog_pinned_v1_22c74e4b_spec(schema_version, value)?))),
        "life" => Ok(Some(W8Bulk2916Spec::Life(parse_life_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__22e0e822" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV122e0e822(parse_activation_catalog_pinned_v1_22e0e822_spec(schema_version, value)?))),
        "return_random_graveyard_cards" => Ok(Some(W8Bulk2916Spec::ReturnRandomGraveyardCards(parse_return_random_graveyard_cards_spec(schema_version, value)?))),
        "create_token__22e70ad0" => Ok(Some(W8Bulk2916Spec::CreateToken22e70ad0(parse_create_token_22e70ad0_spec(schema_version, value)?))),
        "ability.static.battlefield-creature-activation-grant.v1" => Ok(Some(W8Bulk2916Spec::AbilityStaticBattlefieldCreatureActivationGrantV1(parse_ability_static_battlefield_creature_activation_grant_v1_spec(schema_version, value)?))),
        "fixed_impulse_access" => Ok(Some(W8Bulk2916Spec::FixedImpulseAccess(parse_fixed_impulse_access_spec(schema_version, value)?))),
        "damage" => Ok(Some(W8Bulk2916Spec::Damage(parse_damage_spec(schema_version, value)?))),
        "place_counters" => Ok(Some(W8Bulk2916Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1__22ff4e16" => Ok(Some(W8Bulk2916Spec::AbilityStaticDeclarationRestrictionV122ff4e16(parse_ability_static_declaration_restriction_v1_22ff4e16_spec(schema_version, value)?))),
        "ability.static.query-characteristic-modifier.v1" => Ok(Some(W8Bulk2916Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v1_spec(schema_version, value)?))),
        "ability.static.query-power-toughness-definition.v1" => Ok(Some(W8Bulk2916Spec::AbilityStaticQueryPowerToughnessDefinitionV1(parse_ability_static_query_power_toughness_definition_v1_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2916Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__2317a33f" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV12317a33f(parse_activation_catalog_pinned_v1_2317a33f_spec(schema_version, value)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2916Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?))),
        "return_graveyard_card_to_owner_hand" => Ok(Some(W8Bulk2916Spec::ReturnGraveyardCardToOwnerHand(parse_return_graveyard_card_to_owner_hand_spec(schema_version, value)?))),
        "destroy" => Ok(Some(W8Bulk2916Spec::Destroy(parse_destroy_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2916Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "continuous.characteristics.graveyard-public-state.v1" => Ok(Some(W8Bulk2916Spec::ContinuousCharacteristicsGraveyardPublicStateV1(parse_continuous_characteristics_graveyard_public_state_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__23270e4a" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV123270e4a(parse_activation_catalog_pinned_v1_23270e4a_spec(schema_version, value)?))),
        "ability.static.landwalk-block-permission.v1" => Ok(Some(W8Bulk2916Spec::AbilityStaticLandwalkBlockPermissionV1(parse_ability_static_landwalk_block_permission_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__23320d55" => Ok(Some(W8Bulk2916Spec::ActivationCatalogPinnedV123320d55(parse_activation_catalog_pinned_v1_23320d55_spec(schema_version, value)?))),
        "replacement.zone.tribute-entry.v1" => Ok(Some(W8Bulk2916Spec::ReplacementZoneTributeEntryV1(parse_replacement_zone_tribute_entry_v1_spec(schema_version, value)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering gates + all 45 corpus payloads)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded corpus JSON")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let payload = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}{B}{B}", "line_index": 1, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {1}{B}{B} ({1}{B}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        assert!(parse_ability_activated_cycling_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_16(5, "ability.activated.cycling.v1", &payload).is_err());
    }

    #[test]
    fn rejects_extra_and_missing_keys() {
        let mut extra = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}{B}{B}", "line_index": 1, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {1}{B}{B} ({1}{B}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        extra.as_object_mut().unwrap().insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_ability_activated_cycling_v1_spec(6, &extra).is_err());
        let mut missing = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}{B}{B}", "line_index": 1, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {1}{B}{B} ({1}{B}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        missing.as_object_mut().unwrap().remove("ability");
        assert!(parse_ability_activated_cycling_v1_spec(6, &missing).is_err());
    }

    #[test]
    fn rejects_wrong_tag_and_unknown_family() {
        let mut bad = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}{B}{B}", "line_index": 1, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {1}{B}{B} ({1}{B}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        bad.as_object_mut().unwrap().insert("handler_id".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_ability_activated_cycling_v1_spec(6, &bad).is_err());
        let ok = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}{B}{B}", "line_index": 1, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {1}{B}{B} ({1}{B}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        assert!(dispatch_w8_bulk_2_9_16(6, "unknown.family.v0", &ok).unwrap().is_none());
    }

    #[test]
    fn parses_group_01_to_07() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}{B}{B}", "line_index": 1, "mana_cost": {"B": 2, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {1}{B}{B} ({1}{B}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_cycling_v1_spec(6, &p).expect("ability.activated.cycling.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.activated.cycling.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityActivatedCyclingV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{1}", "label": "Swamp", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Swampcycling {1} ({1}, Discard this card: Search your library for a Swamp card, reveal it, put it into your hand, then shuffle.)", "search_selector": {"subtypes_any": ["swamp"], "types": ["land"]}}, "event": "activate", "handler_id": "ability.activated.typecycling.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_typecycling_v1_spec(6, &p).expect("ability.activated.typecycling.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.activated.typecycling.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityActivatedTypecyclingV1(spec));
        let p = sample_payload(r##"{"characteristics": {"activated_ability_profile": "tap_sac_any_color_mana_v1", "display_text": "{T}, Sacrifice this token: Add one mana of any color.", "literal_token_name_version": 1, "type_line": "Token Artifact — Treasure"}, "controller": "$controller", "name": "Treasure Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::CreateToken(spec));
        let p = sample_payload(r##"{"etb_sacrifice_unless_random_discard": {"controller": "$controller", "discard_count": 1}, "etb_sacrifice_unless_random_discard_version": 1, "op": "etb_sacrifice_unless_random_discard"}"##);
        let spec = parse_etb_sacrifice_unless_random_discard_spec(6, &p).expect("etb_sacrifice_unless_random_discard");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "etb_sacrifice_unless_random_discard", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::EtbSacrificeUnlessRandomDiscard(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{2}", "label": "basic land", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "oracle_line": "Basic landcycling {2} ({2}, Discard this card: Search your library for a basic land card, reveal it, put it into your hand, then shuffle.)", "search_selector": {"supertypes": ["basic"], "types": ["land"]}}, "event": "activate", "handler_id": "ability.activated.typecycling.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_typecycling_v1_223db021_spec(6, &p).expect("ability.activated.typecycling.v1__223db021");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.activated.typecycling.v1__223db021", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityActivatedTypecyclingV1223db021(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "op": "choose_cards_apnap", "players": ["$target.0"], "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to sacrifice.", "target": "$target.0", "target_sacrifice_toughness_life": {"recipient": "soldiers", "relation": "any", "schema_version": 1}, "then": "sacrifice", "zone": "battlefield"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ChooseCardsApnap(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "22517690-3ec1-49c9-951f-93eb3114423a:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{W}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature can block an additional creature this turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{W}: This creature can block an additional creature this turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV1(spec));
    }

    #[test]
    fn parses_group_08_to_14() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "22534fab-2c62-4113-bcea-f305ae9f664f:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{W}, {Q}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature gets +0/+2 until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{W}, {Q}: This creature gets +0/+2 until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": true, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_22534fab_spec(6, &p).expect("activation.catalog.pinned.v1__22534fab");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__22534fab", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV122534fab(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Creature — Boar"}, "name": "Boar Token", "op": "choose_fixed_attacking_token_destinations", "opponent_scope": {"destination": "opponent_player", "schema_version": 1}, "player": "$controller", "quantity": 1, "tapped": true, "token_entry_version": 3}"##);
        let spec = parse_choose_fixed_attacking_token_destinations_spec(6, &p).expect("choose_fixed_attacking_token_destinations");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "choose_fixed_attacking_token_destinations", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ChooseFixedAttackingTokenDestinations(spec));
        let p = sample_payload(r##"{"op": "choose_eye_for_an_eye_source", "schema_version": 1}"##);
        let spec = parse_choose_eye_for_an_eye_source_spec(6, &p).expect("choose_eye_for_an_eye_source");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "choose_eye_for_an_eye_source", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ChooseEyeForAnEyeSource(spec));
        let p = sample_payload(r##"{"cards": "$targets", "op": "grant_declaration_restriction_until_end_of_turn", "restriction": "cant_block"}"##);
        let spec = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &p).expect("grant_declaration_restriction_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "grant_declaration_restriction_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::GrantDeclarationRestrictionUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"op": "move_public_zone_set", "set": {"mixed_zone_exile": "controller_hand_draw_and_play", "schema_version": 2}, "source": "$source"}"##);
        let spec = parse_move_public_zone_set_spec(6, &p).expect("move_public_zone_set");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "move_public_zone_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::MovePublicZoneSet(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "228fbae1-423e-461d-b8c3-55786938a3cb:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals 1 damage to each opponent.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: This creature deals 1 damage to each opponent.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_228fbae1_spec(6, &p).expect("activation.catalog.pinned.v1__228fbae1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__228fbae1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV1228fbae1(spec));
        let p = sample_payload(r##"{"controller": "$controller", "op": "create_distributed_tokens", "scope": "controller_and_target_opponent", "target": "$target.0", "token": {"characteristics": {"activated_ability_profile": "two_tap_sac_gain_three_life_v1", "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.", "literal_token_name_version": 1, "type_line": "Token Artifact — Food"}, "controller": "$controller", "name": "Food Token", "op": "create_token", "quantity": 1}}"##);
        let spec = parse_create_distributed_tokens_spec(6, &p).expect("create_distributed_tokens");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "create_distributed_tokens", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::CreateDistributedTokens(spec));
    }

    #[test]
    fn parses_group_15_to_21() {
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 2, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "maximum_option_uses", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": "source_controller", "scope": "global", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "source-controller-attack-maximum-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "hidden": true, "op": "choose_cards_apnap", "players": ["$context.target"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "then": "discard", "zone": "hand"}"##);
        let spec = parse_choose_cards_apnap_22a189a9_spec(6, &p).expect("choose_cards_apnap__22a189a9");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "choose_cards_apnap__22a189a9", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ChooseCardsApnap22a189a9(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_spec(6, &p).expect("ability.static.enchant.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.enchant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticEnchantV1(spec));
        let p = sample_payload(r##"{"action": "bounce", "object": "$source.zone_object", "op": "schedule_fixed_object_action", "schema_version": 1, "timing": "end_of_combat"}"##);
        let spec = parse_schedule_fixed_object_action_spec(6, &p).expect("schedule_fixed_object_action");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "schedule_fixed_object_action", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ScheduleFixedObjectAction(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "22b7975c-37a5-4895-b209-bdeeec0c6aea:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Sacrifice this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Counter target instant or sorcery spell unless its controller pays {1}.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Sacrifice this creature: Counter target instant or sorcery spell unless its controller pays {1}.", "sacrifice_source": true, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["spell"], "count": 1, "source_exclusion": true, "types_any": ["instant", "sorcery"], "zones": ["stack"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_22b7975c_spec(6, &p).expect("activation.catalog.pinned.v1__22b7975c");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__22b7975c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV122b7975c(spec));
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.fixed-query.v1", "modifier": {"affected_controller": "all_players", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"GENERIC": 3}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "not_caster_turn"}, "schema_version": 3}"##);
        let spec = parse_modification_cast_cost_fixed_query_v1_spec(6, &p).expect("modification.cast-cost.fixed-query.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "modification.cast-cost.fixed-query.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ModificationCastCostFixedQueryV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "22c3b484-0f96-4051-807c-fc0fcb7cd1a8:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Draw a card, then discard a card. When you discard a nonland card this way, put two charge counters on up to one target artifact.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "That Is Irrelevant — {T}: Draw a card, then discard a card. When you discard a nonland card this way, put two charge counters on up to one target artifact.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_22c3b484_spec(6, &p).expect("activation.catalog.pinned.v1__22c3b484");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__22c3b484", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV122c3b484(spec));
    }

    #[test]
    fn parses_group_22_to_28() {
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-keyword-grant.v1", "modifier": {"add_abilities": ["Melee"], "add_ability_fragments": [{"kind": "combat_keyword_trigger", "value": {"amount": 1, "kind": "melee", "schema_version": 1}}]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &p).expect("continuous.ability.fixed-query-keyword-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "continuous.ability.fixed-query-keyword-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ContinuousAbilityFixedQueryKeywordGrantV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "22c74e4b-b1fe-4a35-acd8-fa4840af3c06:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{B}, Sacrifice this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Exile up to two target cards from a single graveyard.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 1, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{B}, Sacrifice this creature: Exile up to two target cards from a single graveyard.", "sacrifice_source": true, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["card"], "owner_relation": "any", "same_owner": true, "up_to": 2, "zones": ["graveyard"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_22c74e4b_spec(6, &p).expect("activation.catalog.pinned.v1__22c74e4b");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__22c74e4b", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV122c74e4b(spec));
        let p = sample_payload(r##"{"delta": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "op": "life", "public_life_gain_version": 1, "scope": "controller_opponents"}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::Life(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "22e0e822-c4aa-4ec1-b7e4-0c1c869ef71b:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}, {T}, Remove a suspect counter from this artifact", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Draw a card.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}, {T}, Remove a suspect counter from this artifact: Draw a card.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "source_counter_removal_cost": {"amount": 1, "counter_name": "suspect", "schema_version": 1}, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_22e0e822_spec(6, &p).expect("activation.catalog.pinned.v1__22e0e822");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__22e0e822", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV122e0e822(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "op": "return_random_graveyard_cards", "selection": {"schema_version": 1, "subject": "creature card", "subtype": null}}"##);
        let spec = parse_return_random_graveyard_cards_spec(6, &p).expect("return_random_graveyard_cards");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "return_random_graveyard_cards", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ReturnRandomGraveyardCards(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["R"], "literal_token_name_version": 1, "power": "3", "toughness": "3", "type_line": "Token Creature — Spawn"}, "controller": "$controller", "name": "Spawn Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_22e70ad0_spec(6, &p).expect("create_token__22e70ad0");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "create_token__22e70ad0", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::CreateToken22e70ad0(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "ability.static.battlefield-creature-activation-grant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_battlefield_creature_activation_grant_v1_spec(6, &p).expect("ability.static.battlefield-creature-activation-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.battlefield-creature-activation-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticBattlefieldCreatureActivationGrantV1(spec));
    }

    #[test]
    fn parses_group_29_to_35() {
        let p = sample_payload(r##"{"count": 2, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"}"##);
        let spec = parse_fixed_impulse_access_spec(6, &p).expect("fixed_impulse_access");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "fixed_impulse_access", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::FixedImpulseAccess(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "damage", "source": "$source", "target": "$target.0"}"##);
        let spec = parse_damage_spec(6, &p).expect("damage");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::Damage(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"compare_player": null, "exclude_source": false, "kind": "battlefield_count", "maximum": null, "minimum": 1, "player": "source_controller", "predicates_any": [{"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": ["Vampire"], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}]}, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-controller-battlefield-block-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_22ff4e16_spec(6, &p).expect("ability.static.declaration-restriction.v1__22ff4e16");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.declaration-restriction.v1__22ff4e16", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticDeclarationRestrictionV122ff4e16(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_characteristic_modifier", "value": {"add_abilities": [], "calculation": "per_matching_object", "minimum_count": 0, "power": 1, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1, "toughness": 0}}, "handler_id": "ability.static.query-characteristic-modifier.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_characteristic_modifier_v1_spec(6, &p).expect("ability.static.query-characteristic-modifier.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.query-characteristic-modifier.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticQueryCharacteristicModifierV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_power_toughness_definition", "value": {"define_power": true, "define_toughness": true, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 2, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["instant", "sorcery"], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1}}, "handler_id": "ability.static.query-power-toughness-definition.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_power_toughness_definition_v1_spec(6, &p).expect("ability.static.query-power-toughness-definition.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.query-power-toughness-definition.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticQueryPowerToughnessDefinitionV1(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 4, "base_toughness": 4, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Ape"], "keywords": [], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
    }

    #[test]
    fn parses_group_36_to_40() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "2317a33f-665e-4cbc-bb5c-16b912ac2eef:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{W}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Exile another target creature. Return that card to the battlefield under its owner's control at the beginning of the next end step.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{W}, {T}: Exile another target creature. Return that card to the battlefield under its owner's control at the beginning of the next end step.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "source_exclusion": true, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_2317a33f_spec(6, &p).expect("activation.catalog.pinned.v1__2317a33f");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__2317a33f", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV12317a33f(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "all_zones"}, "schema_version": 1}, "toughness": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "all_zones"}, "schema_version": 1}}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "return_graveyard_card_to_owner_hand"}"##);
        let spec = parse_return_graveyard_card_to_owner_hand_spec(6, &p).expect("return_graveyard_card_to_owner_hand");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "return_graveyard_card_to_owner_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ReturnGraveyardCardToOwnerHand(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::Destroy(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}, Sacrifice this artifact", "effect_text": "Add three mana of any one color. Spend this mana only to cast your commander.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 3}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 3, "W": 0}}, {"bundle": {"B": 3, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 3, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 3, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}, Sacrifice this artifact: Add three mana of any one color. Spend this mana only to cast your commander.", "sacrifice_source": true, "spend_restriction": "commander_spell_only", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityActivatedManaFixedOutputV1(spec));
    }

    #[test]
    fn parses_group_41_to_45() {
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Flying"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        let spec = parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &p).expect("continuous.characteristics.graveyard-public-state.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "continuous.characteristics.graveyard-public-state.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ContinuousCharacteristicsGraveyardPublicStateV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "23270e4a-a222-4ffb-a946-d0e20d665187:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{R}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Zacama deals 3 damage to target creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 1, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{R}: Zacama deals 3 damage to target creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_23270e4a_spec(6, &p).expect("activation.catalog.pinned.v1__23270e4a");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__23270e4a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV123270e4a(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "fragment": {"kind": "landwalk_block_permission", "value": {"keyword": "plainswalk", "schema_version": 1, "scope": "global"}}, "handler_id": "ability.static.landwalk-block-permission.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_landwalk_block_permission_v1_spec(6, &p).expect("ability.static.landwalk-block-permission.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "ability.static.landwalk-block-permission.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::AbilityStaticLandwalkBlockPermissionV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "23320d55-80cb-4da3-a53c-8c75abdc8c8f:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{G}{U}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Exile target card from a graveyard. If a creature card was exiled this way, create a Food token.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "I've Come Up with a New Recipe! — {1}{G}{U}, {T}: Exile target card from a graveyard. If a creature card was exiled this way, create a Food token.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["card"], "count": 1, "owner_relation": "any", "zones": ["graveyard"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_23320d55_spec(6, &p).expect("activation.catalog.pinned.v1__23320d55");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "activation.catalog.pinned.v1__23320d55", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ActivationCatalogPinnedV123320d55(spec));
        let p = sample_payload(r##"{"amount": 3, "event": "zone.change", "handler_id": "replacement.zone.tribute-entry.v1", "link_id": "tribute", "schema_version": 1}"##);
        let spec = parse_replacement_zone_tribute_entry_v1_spec(6, &p).expect("replacement.zone.tribute-entry.v1");
        let dispatched = dispatch_w8_bulk_2_9_16(6, "replacement.zone.tribute-entry.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2916Spec::ReplacementZoneTributeEntryV1(spec));
    }

}
