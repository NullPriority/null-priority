//! W8_HOOKLIST:
//! Additive Wave 8X-1 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 19)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `8` or `9`,
//! sorted by `oracle_id` ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_01_bulk_2_9_19.json`).
//!
//! Covered families (45 total):
//!  1. `apply_source_characteristics_until_end_of_turn` (829d2e11-192f-4093-99f8-e13767b321a2) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!  2. `apply_source_characteristics_until_end_of_turn__829e121f` (829e121f-d2fa-40ef-afc7-9b2072a949d7) -> `ApplySourceCharacteristicsUntilEndOfTurn829e121fSpec`
//!  3. `create_token` (82a6fa6f-13c2-4ea3-bec2-c51b56b2783b) -> `CreateTokenSpec`
//!  4. `ability.static.declaration-restriction.v1` (82a70e4c-01ed-4280-80e4-86cb2bf6e63d) -> `AbilityStaticDeclarationRestrictionV1Spec`
//!  5. `ability.static.conditional-flash.v1` (82b0c006-bf58-4f05-8801-e5d2857a6fd6) -> `AbilityStaticConditionalFlashV1Spec`
//!  6. `ability.activated.mana.fixed-output.v1` (82b327c6-5cd9-4bee-bef4-860522bded9c) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  7. `offer_optional_mana_payment` (82b6a283-9897-4ce1-8de3-e7579cc9b75b) -> `OfferOptionalManaPaymentSpec`
//!  8. `replacement.zone.devour-entry.v1` (82bc2ee1-9b51-4b3b-804b-1b4e8aab9a4f) -> `ReplacementZoneDevourEntryV1Spec`
//!  9. `self_zone_move` (82bccc9f-f700-4f1f-b89e-bea63d973161) -> `SelfZoneMoveSpec`
//! 10. `modification.cast-cost.targeted-fixed.v1` (82bdf9cb-61fe-4eaf-8762-c32002403d96) -> `ModificationCastCostTargetedFixedV1Spec`
//! 11. `choose_option` (82c583ab-8158-4074-a3ff-b7a05ecc8ab1) -> `ChooseOptionSpec`
//! 12. `ability.activated.mana.fixed-output.v1__82ce3682` (82ce3682-0514-49a5-a330-2591e9789d36) -> `AbilityActivatedManaFixedOutputV182ce3682Spec`
//! 13. `tap` (82d4d70b-afb9-4ae7-8f30-16bc64dccf3e) -> `TapSpec`
//! 14. `graveyard_upkeep_die_roll_return` (82d51c8a-d42b-48b3-a726-3a8d28d057e5) -> `GraveyardUpkeepDieRollReturnSpec`
//! 15. `offer_optional_effect` (82d8732b-8246-4fbf-96aa-e192daf527f1) -> `OfferOptionalEffectSpec`
//! 16. `red_suns_zenith_damage_exile_shuffle` (82e61db8-4625-488f-8a5f-66ace9bbf34a) -> `RedSunsZenithDamageExileShuffleSpec`
//! 17. `offer_draw` (82e6da87-f8a4-4897-bf0f-c0f2cd06b8b1) -> `OfferDrawSpec`
//! 18. `continuous.characteristics.fixed-public-setting.v1` (82fa14d8-5019-4e1b-a86c-923d9292b87a) -> `ContinuousCharacteristicsFixedPublicSettingV1Spec`
//! 19. `place_counters` (82fefb82-a436-488d-8ecd-594686117e34) -> `PlaceCountersSpec`
//! 20. `drain_each_opponent` (8301de9f-3082-400f-92d4-553536f79f49) -> `DrainEachOpponentSpec`
//! 21. `creature_power_damage` (8307bfb0-3ab2-467f-b13c-ad4acadf319c) -> `CreaturePowerDamageSpec`
//! 22. `destroy` (83094dd2-b8e9-4753-a8a0-657b446def60) -> `DestroySpec`
//! 23. `apply_source_characteristics_until_end_of_turn__831273d4` (831273d4-ced3-4659-b1f6-d5a0aeed3421) -> `ApplySourceCharacteristicsUntilEndOfTurn831273d4Spec`
//! 24. `return_permanent_targets_to_owner_hand` (83134570-debe-4bc0-9656-2a16801a3592) -> `ReturnPermanentTargetsToOwnerHandSpec`
//! 25. `station` (83161d59-2520-4741-9328-e2a4a8b5d5bc) -> `StationSpec`
//! 26. `ability.static.declaration-restriction.v1__832f96a4` (832f96a4-0f4d-47bb-bc1c-3884e73feabc) -> `AbilityStaticDeclarationRestrictionV1832f96a4Spec`
//! 27. `modify_all_matching_permanents_until_end_of_turn` (832fbb1f-0ff5-4d6c-b1ee-2231923a6f64) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//! 28. `ability.activated.mana.public-quantity.v1` (8331d2ff-3729-4014-8dcb-278644d2632a) -> `AbilityActivatedManaPublicQuantityV1Spec`
//! 29. `fixed_hand_inspection` (8345187a-a210-49d7-bdce-10fb2909e050) -> `FixedHandInspectionSpec`
//! 30. `choose_cards_apnap` (83578de7-5488-4952-af47-8fe966897210) -> `ChooseCardsApnapSpec`
//! 31. `choose_cards_apnap__8358f65a` (8358f65a-7572-430d-b4f0-4fba7a372bd9) -> `ChooseCardsApnap8358f65aSpec`
//! 32. `continuous.anthem.fixed-query.v2` (836bd011-2da5-443a-a814-19a664b98a1a) -> `ContinuousAnthemFixedQueryV2Spec`
//! 33. `damage_each_opponent` (83798eb8-b14f-4620-bce2-1a6804a24dc7) -> `DamageEachOpponentSpec`
//! 34. `incubate` (837c5d0e-0a33-4f9d-ae25-68a687bdf640) -> `IncubateSpec`
//! 35. `offer_optional_effect__8381b04a` (8381b04a-666b-4e33-b277-6db39fdfe905) -> `OfferOptionalEffect8381b04aSpec`
//! 36. `place_counters__83860749` (83860749-1603-46e9-9065-e98001244193) -> `PlaceCounters83860749Spec`
//! 37. `connive` (838c4831-7d5c-4025-92b3-46eee59d6b34) -> `ConniveSpec`
//! 38. `apply_source_characteristics_until_end_of_turn__838eeca8` (838eeca8-02f9-44fa-8170-1426622adf30) -> `ApplySourceCharacteristicsUntilEndOfTurn838eeca8Spec`
//! 39. `offer_optional_mana_payment__83914a83` (83914a83-4de2-4d64-9770-f68a12014167) -> `OfferOptionalManaPayment83914a83Spec`
//! 40. `place_counters__83917116` (83917116-d2d8-4701-a79f-af17486706ae) -> `PlaceCounters83917116Spec`
//! 41. `cast_targeted_graveyard_spell` (839748e7-ccb4-421e-9626-b6d8be9390ab) -> `CastTargetedGraveyardSpellSpec`
//! 42. `casting.alternative-cost.fixed-public.v1` (83a71000-942b-4472-9521-0e1070a3343b) -> `CastingAlternativeCostFixedPublicV1Spec`
//! 43. `draw` (83abf1d0-04e4-49e5-bf63-59f77829ffd1) -> `DrawSpec`
//! 44. `create_token__83b43aba` (83b43aba-bf9c-4da2-967d-9daa632e97d2) -> `CreateToken83b43abaSpec`
//! 45. `draw__83c0c648` (83c0c648-f000-470d-bcc3-9ec81257d0cd) -> `Draw83c0c648Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_19;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_19::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn__829e121f" => super::w8_bulk_2_9_19::parse_apply_source_characteristics_until_end_of_turn_829e121f_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_19::parse_create_token_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_19::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "ability.static.conditional-flash.v1" => super::w8_bulk_2_9_19::parse_ability_static_conditional_flash_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_19::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_19::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "replacement.zone.devour-entry.v1" => super::w8_bulk_2_9_19::parse_replacement_zone_devour_entry_v1_spec(ctx.schema_version, node)
//!      - "self_zone_move" => super::w8_bulk_2_9_19::parse_self_zone_move_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.targeted-fixed.v1" => super::w8_bulk_2_9_19::parse_modification_cast_cost_targeted_fixed_v1_spec(ctx.schema_version, node)
//!      - "choose_option" => super::w8_bulk_2_9_19::parse_choose_option_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__82ce3682" => super::w8_bulk_2_9_19::parse_ability_activated_mana_fixed_output_v1_82ce3682_spec(ctx.schema_version, node)
//!      - "tap" => super::w8_bulk_2_9_19::parse_tap_spec(ctx.schema_version, node)
//!      - "graveyard_upkeep_die_roll_return" => super::w8_bulk_2_9_19::parse_graveyard_upkeep_die_roll_return_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_19::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "red_suns_zenith_damage_exile_shuffle" => super::w8_bulk_2_9_19::parse_red_suns_zenith_damage_exile_shuffle_spec(ctx.schema_version, node)
//!      - "offer_draw" => super::w8_bulk_2_9_19::parse_offer_draw_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-setting.v1" => super::w8_bulk_2_9_19::parse_continuous_characteristics_fixed_public_setting_v1_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_19::parse_place_counters_spec(ctx.schema_version, node)
//!      - "drain_each_opponent" => super::w8_bulk_2_9_19::parse_drain_each_opponent_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_2_9_19::parse_creature_power_damage_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_19::parse_destroy_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn__831273d4" => super::w8_bulk_2_9_19::parse_apply_source_characteristics_until_end_of_turn_831273d4_spec(ctx.schema_version, node)
//!      - "return_permanent_targets_to_owner_hand" => super::w8_bulk_2_9_19::parse_return_permanent_targets_to_owner_hand_spec(ctx.schema_version, node)
//!      - "station" => super::w8_bulk_2_9_19::parse_station_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__832f96a4" => super::w8_bulk_2_9_19::parse_ability_static_declaration_restriction_v1_832f96a4_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_2_9_19::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.public-quantity.v1" => super::w8_bulk_2_9_19::parse_ability_activated_mana_public_quantity_v1_spec(ctx.schema_version, node)
//!      - "fixed_hand_inspection" => super::w8_bulk_2_9_19::parse_fixed_hand_inspection_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_19::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap__8358f65a" => super::w8_bulk_2_9_19::parse_choose_cards_apnap_8358f65a_spec(ctx.schema_version, node)
//!      - "continuous.anthem.fixed-query.v2" => super::w8_bulk_2_9_19::parse_continuous_anthem_fixed_query_v2_spec(ctx.schema_version, node)
//!      - "damage_each_opponent" => super::w8_bulk_2_9_19::parse_damage_each_opponent_spec(ctx.schema_version, node)
//!      - "incubate" => super::w8_bulk_2_9_19::parse_incubate_spec(ctx.schema_version, node)
//!      - "offer_optional_effect__8381b04a" => super::w8_bulk_2_9_19::parse_offer_optional_effect_8381b04a_spec(ctx.schema_version, node)
//!      - "place_counters__83860749" => super::w8_bulk_2_9_19::parse_place_counters_83860749_spec(ctx.schema_version, node)
//!      - "connive" => super::w8_bulk_2_9_19::parse_connive_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn__838eeca8" => super::w8_bulk_2_9_19::parse_apply_source_characteristics_until_end_of_turn_838eeca8_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment__83914a83" => super::w8_bulk_2_9_19::parse_offer_optional_mana_payment_83914a83_spec(ctx.schema_version, node)
//!      - "place_counters__83917116" => super::w8_bulk_2_9_19::parse_place_counters_83917116_spec(ctx.schema_version, node)
//!      - "cast_targeted_graveyard_spell" => super::w8_bulk_2_9_19::parse_cast_targeted_graveyard_spell_spec(ctx.schema_version, node)
//!      - "casting.alternative-cost.fixed-public.v1" => super::w8_bulk_2_9_19::parse_casting_alternative_cost_fixed_public_v1_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_19::parse_draw_spec(ctx.schema_version, node)
//!      - "create_token__83b43aba" => super::w8_bulk_2_9_19::parse_create_token_83b43aba_spec(ctx.schema_version, node)
//!      - "draw__83c0c648" => super::w8_bulk_2_9_19::parse_draw_83c0c648_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_19_SCHEMA_VERSION: u16 = 6;
pub const W8_BULK_2_9_19_FAMILY_COUNT: usize = 45;

const K01_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K02_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_829E121F_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K03_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "departure_plus_counter_mutagen_version", "name", "op", "quantity"];
const K04_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K05_ABILITY_STATIC_CONDITIONAL_FLASH_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K07_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "reflexive_program", "schema_version"];
const K08_REPLACEMENT_ZONE_DEVOUR_ENTRY_V1_EXACT_KEYS: &[&str] = &["devour", "event", "handler_id", "schema_version"];
const K09_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "fixed_source_sacrifice_version", "op", "origin", "source_form", "tapped"];
const K10_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K11_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K12_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_82CE3682_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K13_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K14_GRAVEYARD_UPKEEP_DIE_ROLL_RETURN_EXACT_KEYS: &[&str] = &["destination", "graveyard_upkeep_die_roll_version", "op", "sides", "tapped", "target_results"];
const K15_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K16_RED_SUNS_ZENITH_DAMAGE_EXILE_SHUFFLE_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K17_OFFER_DRAW_EXACT_KEYS: &[&str] = &["cast_participant", "count", "event_optional_draw_version", "op", "private"];
const K18_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const K19_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K20_DRAIN_EACH_OPPONENT_EXACT_KEYS: &[&str] = &["amount", "op"];
const K21_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K22_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_831273D4_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness"];
const K24_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K25_STATION_EXACT_KEYS: &[&str] = &["amount", "card", "op", "source"];
const K26_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_832F96A4_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K27_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness", "until_controller_next_turn"];
const K28_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K29_FIXED_HAND_INSPECTION_EXACT_KEYS: &[&str] = &["action", "inspection", "op", "player", "predicate", "target"];
const K30_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K31_CHOOSE_CARDS_APNAP_8358F65A_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K32_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K33_DAMAGE_EACH_OPPONENT_EXACT_KEYS: &[&str] = &["amount", "op", "source"];
const K34_INCUBATE_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "repetitions", "schema_version", "source"];
const K35_OFFER_OPTIONAL_EFFECT_8381B04A_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K36_PLACE_COUNTERS_83860749_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K37_CONNIVE_EXACT_KEYS: &[&str] = &["card", "op", "player", "spec"];
const K38_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_838EECA8_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K39_OFFER_OPTIONAL_MANA_PAYMENT_83914A83_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "shared_type_return"];
const K40_PLACE_COUNTERS_83917116_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K41_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owner_relation", "player"];
const K42_CASTING_ALTERNATIVE_COST_FIXED_PUBLIC_V1_EXACT_KEYS: &[&str] = &["alternative_cost", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K43_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K44_CREATE_TOKEN_83B43ABA_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K45_DRAW_83C0C648_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn check_schema_version(schema_version: u16, family: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_19_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{family} requires schema_version >= {MIN_W8_BULK_2_9_19_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn validate_object_envelope<'a>(
    schema_version: u16,
    family: &str,
    raw: &'a Value,
    expected_keys: &[&str],
    tag_key: &str,
    expected_tag: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    check_schema_version(schema_version, family)?;
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{family}: expected JSON object")))?;
    if !has_exact_keys(map, expected_keys) {
        return Err(LoweringError::native(format!(
            "{family}: key set mismatch (expected {expected_keys:?})"
        )));
    }
    let tag = map
        .get(tag_key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{family}: missing string tag `{tag_key}`")))?;
    if tag != expected_tag {
        return Err(LoweringError::native(format!(
            "{family}: expected `{tag_key}` == `{expected_tag}`, got `{tag}`"
        )));
    }
    Ok(map)
}

// ---------------------------------------------------------------------------
// Typed Specs (45 families, strict deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Vec<String>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Vec<String>,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn829e121fSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Map<String, Value>,
    pub controller: String,
    pub departure_plus_counter_mutagen_version: i64,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Map<String, Value>,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticConditionalFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Map<String, Value>,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: Map<String, Value>,
    pub player: String,
    pub reflexive_program: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDevourEntryV1Spec {
    pub devour: Map<String, Value>,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub fixed_source_sacrifice_version: i64,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub options: Vec<Map<String, Value>>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV182ce3682Spec {
    pub ability: Map<String, Value>,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardUpkeepDieRollReturnSpec {
    pub destination: String,
    pub graveyard_upkeep_die_roll_version: i64,
    pub op: String,
    pub sides: i64,
    pub tapped: bool,
    pub target_results: Vec<i64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<Map<String, Value>>,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RedSunsZenithDamageExileShuffleSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferDrawSpec {
    pub cast_participant: String,
    pub count: i64,
    pub event_optional_draw_version: i64,
    pub op: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicSettingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Map<String, Value>,
    pub schema_version: i64,
    pub target: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrainEachOpponentSpec {
    pub amount: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn831273d4Spec {
    pub cards: String,
    pub keywords: Vec<Value>,
    pub maximum_targets: i64,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: Map<String, Value>,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StationSpec {
    pub amount: String,
    pub card: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1832f96a4Spec {
    pub event: String,
    pub fragment: Map<String, Value>,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub power: i64,
    pub predicate: Map<String, Value>,
    pub toughness: i64,
    pub until_controller_next_turn: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1Spec {
    pub ability: Map<String, Value>,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpec {
    pub action: String,
    pub inspection: String,
    pub op: String,
    pub player: String,
    pub predicate: Map<String, Value>,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Map<String, Value>,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap8358f65aSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Map<String, Value>,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2Spec {
    pub condition: Map<String, Value>,
    pub event: String,
    pub handler_id: String,
    pub modifier: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpec {
    pub amount: i64,
    pub op: String,
    pub source: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IncubateSpec {
    pub amount: Map<String, Value>,
    pub controller: String,
    pub op: String,
    pub repetitions: i64,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect8381b04aSpec {
    pub effects: Vec<Map<String, Value>>,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters83860749Spec {
    pub amount: Map<String, Value>,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpec {
    pub card: String,
    pub op: String,
    pub player: String,
    pub spec: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn838eeca8Spec {
    pub card: String,
    pub characteristics: Map<String, Value>,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment83914a83Spec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub shared_type_return: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters83917116Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owner_relation: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAlternativeCostFixedPublicV1Spec {
    pub alternative_cost: Map<String, Value>,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83b43abaSpec {
    pub controller: String,
    pub copy_spec: Map<String, Value>,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw83c0c648Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers (45 families)
// ---------------------------------------------------------------------------

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, raw: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "apply_source_characteristics_until_end_of_turn",
        raw,
        K01_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS,
        "op",
        "apply_source_characteristics_until_end_of_turn",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("apply_source_characteristics_until_end_of_turn: deserialization failed: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_829e121f_spec(schema_version: u16, raw: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn829e121fSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "apply_source_characteristics_until_end_of_turn__829e121f",
        raw,
        K02_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_829E121F_EXACT_KEYS,
        "op",
        "apply_source_characteristics_until_end_of_turn",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("apply_source_characteristics_until_end_of_turn__829e121f: deserialization failed: {err}"))
    })
}

pub fn parse_create_token_spec(schema_version: u16, raw: &Value) -> LoweringResult<CreateTokenSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "create_token",
        raw,
        K03_CREATE_TOKEN_EXACT_KEYS,
        "op",
        "create_token",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("create_token: deserialization failed: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "ability.static.declaration-restriction.v1",
        raw,
        K04_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS,
        "handler_id",
        "ability.static.declaration-restriction.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("ability.static.declaration-restriction.v1: deserialization failed: {err}"))
    })
}

pub fn parse_ability_static_conditional_flash_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<AbilityStaticConditionalFlashV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "ability.static.conditional-flash.v1",
        raw,
        K05_ABILITY_STATIC_CONDITIONAL_FLASH_V1_EXACT_KEYS,
        "handler_id",
        "ability.static.conditional-flash.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("ability.static.conditional-flash.v1: deserialization failed: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "ability.activated.mana.fixed-output.v1",
        raw,
        K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS,
        "handler_id",
        "ability.activated.mana.fixed-output.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("ability.activated.mana.fixed-output.v1: deserialization failed: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, raw: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "offer_optional_mana_payment",
        raw,
        K07_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS,
        "op",
        "offer_optional_mana_payment",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("offer_optional_mana_payment: deserialization failed: {err}"))
    })
}

pub fn parse_replacement_zone_devour_entry_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<ReplacementZoneDevourEntryV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "replacement.zone.devour-entry.v1",
        raw,
        K08_REPLACEMENT_ZONE_DEVOUR_ENTRY_V1_EXACT_KEYS,
        "handler_id",
        "replacement.zone.devour-entry.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("replacement.zone.devour-entry.v1: deserialization failed: {err}"))
    })
}

pub fn parse_self_zone_move_spec(schema_version: u16, raw: &Value) -> LoweringResult<SelfZoneMoveSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "self_zone_move",
        raw,
        K09_SELF_ZONE_MOVE_EXACT_KEYS,
        "op",
        "self_zone_move",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("self_zone_move: deserialization failed: {err}"))
    })
}

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "modification.cast-cost.targeted-fixed.v1",
        raw,
        K10_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS,
        "handler_id",
        "modification.cast-cost.targeted-fixed.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("modification.cast-cost.targeted-fixed.v1: deserialization failed: {err}"))
    })
}

pub fn parse_choose_option_spec(schema_version: u16, raw: &Value) -> LoweringResult<ChooseOptionSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "choose_option",
        raw,
        K11_CHOOSE_OPTION_EXACT_KEYS,
        "op",
        "choose_option",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("choose_option: deserialization failed: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_82ce3682_spec(schema_version: u16, raw: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV182ce3682Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "ability.activated.mana.fixed-output.v1__82ce3682",
        raw,
        K12_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_82CE3682_EXACT_KEYS,
        "handler_id",
        "ability.activated.mana.fixed-output.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("ability.activated.mana.fixed-output.v1__82ce3682: deserialization failed: {err}"))
    })
}

pub fn parse_tap_spec(schema_version: u16, raw: &Value) -> LoweringResult<TapSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "tap",
        raw,
        K13_TAP_EXACT_KEYS,
        "op",
        "tap",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("tap: deserialization failed: {err}"))
    })
}

pub fn parse_graveyard_upkeep_die_roll_return_spec(schema_version: u16, raw: &Value) -> LoweringResult<GraveyardUpkeepDieRollReturnSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "graveyard_upkeep_die_roll_return",
        raw,
        K14_GRAVEYARD_UPKEEP_DIE_ROLL_RETURN_EXACT_KEYS,
        "op",
        "graveyard_upkeep_die_roll_return",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("graveyard_upkeep_die_roll_return: deserialization failed: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, raw: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "offer_optional_effect",
        raw,
        K15_OFFER_OPTIONAL_EFFECT_EXACT_KEYS,
        "op",
        "offer_optional_effect",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("offer_optional_effect: deserialization failed: {err}"))
    })
}

pub fn parse_red_suns_zenith_damage_exile_shuffle_spec(schema_version: u16, raw: &Value) -> LoweringResult<RedSunsZenithDamageExileShuffleSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "red_suns_zenith_damage_exile_shuffle",
        raw,
        K16_RED_SUNS_ZENITH_DAMAGE_EXILE_SHUFFLE_EXACT_KEYS,
        "op",
        "red_suns_zenith_damage_exile_shuffle",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("red_suns_zenith_damage_exile_shuffle: deserialization failed: {err}"))
    })
}

pub fn parse_offer_draw_spec(schema_version: u16, raw: &Value) -> LoweringResult<OfferDrawSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "offer_draw",
        raw,
        K17_OFFER_DRAW_EXACT_KEYS,
        "op",
        "offer_draw",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("offer_draw: deserialization failed: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_public_setting_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicSettingV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "continuous.characteristics.fixed-public-setting.v1",
        raw,
        K18_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V1_EXACT_KEYS,
        "handler_id",
        "continuous.characteristics.fixed-public-setting.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("continuous.characteristics.fixed-public-setting.v1: deserialization failed: {err}"))
    })
}

pub fn parse_place_counters_spec(schema_version: u16, raw: &Value) -> LoweringResult<PlaceCountersSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "place_counters",
        raw,
        K19_PLACE_COUNTERS_EXACT_KEYS,
        "op",
        "place_counters",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("place_counters: deserialization failed: {err}"))
    })
}

pub fn parse_drain_each_opponent_spec(schema_version: u16, raw: &Value) -> LoweringResult<DrainEachOpponentSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "drain_each_opponent",
        raw,
        K20_DRAIN_EACH_OPPONENT_EXACT_KEYS,
        "op",
        "drain_each_opponent",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("drain_each_opponent: deserialization failed: {err}"))
    })
}

pub fn parse_creature_power_damage_spec(schema_version: u16, raw: &Value) -> LoweringResult<CreaturePowerDamageSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "creature_power_damage",
        raw,
        K21_CREATURE_POWER_DAMAGE_EXACT_KEYS,
        "op",
        "creature_power_damage",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("creature_power_damage: deserialization failed: {err}"))
    })
}

pub fn parse_destroy_spec(schema_version: u16, raw: &Value) -> LoweringResult<DestroySpec> {
    let _ = validate_object_envelope(
        schema_version,
        "destroy",
        raw,
        K22_DESTROY_EXACT_KEYS,
        "op",
        "destroy",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("destroy: deserialization failed: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_831273d4_spec(schema_version: u16, raw: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn831273d4Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "apply_source_characteristics_until_end_of_turn__831273d4",
        raw,
        K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_831273D4_EXACT_KEYS,
        "op",
        "apply_source_characteristics_until_end_of_turn",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("apply_source_characteristics_until_end_of_turn__831273d4: deserialization failed: {err}"))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(schema_version: u16, raw: &Value) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "return_permanent_targets_to_owner_hand",
        raw,
        K24_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS,
        "op",
        "return_permanent_targets_to_owner_hand",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("return_permanent_targets_to_owner_hand: deserialization failed: {err}"))
    })
}

pub fn parse_station_spec(schema_version: u16, raw: &Value) -> LoweringResult<StationSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "station",
        raw,
        K25_STATION_EXACT_KEYS,
        "op",
        "station",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("station: deserialization failed: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_832f96a4_spec(schema_version: u16, raw: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV1832f96a4Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "ability.static.declaration-restriction.v1__832f96a4",
        raw,
        K26_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_832F96A4_EXACT_KEYS,
        "handler_id",
        "ability.static.declaration-restriction.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("ability.static.declaration-restriction.v1__832f96a4: deserialization failed: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version: u16, raw: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "modify_all_matching_permanents_until_end_of_turn",
        raw,
        K27_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS,
        "op",
        "modify_all_matching_permanents_until_end_of_turn",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("modify_all_matching_permanents_until_end_of_turn: deserialization failed: {err}"))
    })
}

pub fn parse_ability_activated_mana_public_quantity_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "ability.activated.mana.public-quantity.v1",
        raw,
        K28_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS,
        "handler_id",
        "ability.activated.mana.public-quantity.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("ability.activated.mana.public-quantity.v1: deserialization failed: {err}"))
    })
}

pub fn parse_fixed_hand_inspection_spec(schema_version: u16, raw: &Value) -> LoweringResult<FixedHandInspectionSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "fixed_hand_inspection",
        raw,
        K29_FIXED_HAND_INSPECTION_EXACT_KEYS,
        "op",
        "fixed_hand_inspection",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("fixed_hand_inspection: deserialization failed: {err}"))
    })
}

pub fn parse_choose_cards_apnap_spec(schema_version: u16, raw: &Value) -> LoweringResult<ChooseCardsApnapSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "choose_cards_apnap",
        raw,
        K30_CHOOSE_CARDS_APNAP_EXACT_KEYS,
        "op",
        "choose_cards_apnap",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("choose_cards_apnap: deserialization failed: {err}"))
    })
}

pub fn parse_choose_cards_apnap_8358f65a_spec(schema_version: u16, raw: &Value) -> LoweringResult<ChooseCardsApnap8358f65aSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "choose_cards_apnap__8358f65a",
        raw,
        K31_CHOOSE_CARDS_APNAP_8358F65A_EXACT_KEYS,
        "op",
        "choose_cards_apnap",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("choose_cards_apnap__8358f65a: deserialization failed: {err}"))
    })
}

pub fn parse_continuous_anthem_fixed_query_v2_spec(schema_version: u16, raw: &Value) -> LoweringResult<ContinuousAnthemFixedQueryV2Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "continuous.anthem.fixed-query.v2",
        raw,
        K32_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS,
        "handler_id",
        "continuous.anthem.fixed-query.v2",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("continuous.anthem.fixed-query.v2: deserialization failed: {err}"))
    })
}

pub fn parse_damage_each_opponent_spec(schema_version: u16, raw: &Value) -> LoweringResult<DamageEachOpponentSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "damage_each_opponent",
        raw,
        K33_DAMAGE_EACH_OPPONENT_EXACT_KEYS,
        "op",
        "damage_each_opponent",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("damage_each_opponent: deserialization failed: {err}"))
    })
}

pub fn parse_incubate_spec(schema_version: u16, raw: &Value) -> LoweringResult<IncubateSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "incubate",
        raw,
        K34_INCUBATE_EXACT_KEYS,
        "op",
        "incubate",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("incubate: deserialization failed: {err}"))
    })
}

pub fn parse_offer_optional_effect_8381b04a_spec(schema_version: u16, raw: &Value) -> LoweringResult<OfferOptionalEffect8381b04aSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "offer_optional_effect__8381b04a",
        raw,
        K35_OFFER_OPTIONAL_EFFECT_8381B04A_EXACT_KEYS,
        "op",
        "offer_optional_effect",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("offer_optional_effect__8381b04a: deserialization failed: {err}"))
    })
}

pub fn parse_place_counters_83860749_spec(schema_version: u16, raw: &Value) -> LoweringResult<PlaceCounters83860749Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "place_counters__83860749",
        raw,
        K36_PLACE_COUNTERS_83860749_EXACT_KEYS,
        "op",
        "place_counters",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("place_counters__83860749: deserialization failed: {err}"))
    })
}

pub fn parse_connive_spec(schema_version: u16, raw: &Value) -> LoweringResult<ConniveSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "connive",
        raw,
        K37_CONNIVE_EXACT_KEYS,
        "op",
        "connive",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("connive: deserialization failed: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_838eeca8_spec(schema_version: u16, raw: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn838eeca8Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "apply_source_characteristics_until_end_of_turn__838eeca8",
        raw,
        K38_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_838EECA8_EXACT_KEYS,
        "op",
        "apply_source_characteristics_until_end_of_turn",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("apply_source_characteristics_until_end_of_turn__838eeca8: deserialization failed: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_83914a83_spec(schema_version: u16, raw: &Value) -> LoweringResult<OfferOptionalManaPayment83914a83Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "offer_optional_mana_payment__83914a83",
        raw,
        K39_OFFER_OPTIONAL_MANA_PAYMENT_83914A83_EXACT_KEYS,
        "op",
        "offer_optional_mana_payment",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("offer_optional_mana_payment__83914a83: deserialization failed: {err}"))
    })
}

pub fn parse_place_counters_83917116_spec(schema_version: u16, raw: &Value) -> LoweringResult<PlaceCounters83917116Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "place_counters__83917116",
        raw,
        K40_PLACE_COUNTERS_83917116_EXACT_KEYS,
        "op",
        "place_counters",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("place_counters__83917116: deserialization failed: {err}"))
    })
}

pub fn parse_cast_targeted_graveyard_spell_spec(schema_version: u16, raw: &Value) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "cast_targeted_graveyard_spell",
        raw,
        K41_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS,
        "op",
        "cast_targeted_graveyard_spell",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("cast_targeted_graveyard_spell: deserialization failed: {err}"))
    })
}

pub fn parse_casting_alternative_cost_fixed_public_v1_spec(schema_version: u16, raw: &Value) -> LoweringResult<CastingAlternativeCostFixedPublicV1Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "casting.alternative-cost.fixed-public.v1",
        raw,
        K42_CASTING_ALTERNATIVE_COST_FIXED_PUBLIC_V1_EXACT_KEYS,
        "handler_id",
        "casting.alternative-cost.fixed-public.v1",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("casting.alternative-cost.fixed-public.v1: deserialization failed: {err}"))
    })
}

pub fn parse_draw_spec(schema_version: u16, raw: &Value) -> LoweringResult<DrawSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "draw",
        raw,
        K43_DRAW_EXACT_KEYS,
        "op",
        "draw",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("draw: deserialization failed: {err}"))
    })
}

pub fn parse_create_token_83b43aba_spec(schema_version: u16, raw: &Value) -> LoweringResult<CreateToken83b43abaSpec> {
    let _ = validate_object_envelope(
        schema_version,
        "create_token__83b43aba",
        raw,
        K44_CREATE_TOKEN_83B43ABA_EXACT_KEYS,
        "op",
        "create_token",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("create_token__83b43aba: deserialization failed: {err}"))
    })
}

pub fn parse_draw_83c0c648_spec(schema_version: u16, raw: &Value) -> LoweringResult<Draw83c0c648Spec> {
    let _ = validate_object_envelope(
        schema_version,
        "draw__83c0c648",
        raw,
        K45_DRAW_83C0C648_EXACT_KEYS,
        "op",
        "draw",
    )?;
    serde_json::from_value(raw.clone()).map_err(|err| {
        LoweringError::native(format!("draw__83c0c648: deserialization failed: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unified Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2919Spec {
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurn829e121f(ApplySourceCharacteristicsUntilEndOfTurn829e121fSpec),
    CreateToken(CreateTokenSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    AbilityStaticConditionalFlashV1(AbilityStaticConditionalFlashV1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ReplacementZoneDevourEntryV1(ReplacementZoneDevourEntryV1Spec),
    SelfZoneMove(SelfZoneMoveSpec),
    ModificationCastCostTargetedFixedV1(ModificationCastCostTargetedFixedV1Spec),
    ChooseOption(ChooseOptionSpec),
    AbilityActivatedManaFixedOutputV182ce3682(AbilityActivatedManaFixedOutputV182ce3682Spec),
    Tap(TapSpec),
    GraveyardUpkeepDieRollReturn(GraveyardUpkeepDieRollReturnSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    RedSunsZenithDamageExileShuffle(RedSunsZenithDamageExileShuffleSpec),
    OfferDraw(OfferDrawSpec),
    ContinuousCharacteristicsFixedPublicSettingV1(ContinuousCharacteristicsFixedPublicSettingV1Spec),
    PlaceCounters(PlaceCountersSpec),
    DrainEachOpponent(DrainEachOpponentSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    Destroy(DestroySpec),
    ApplySourceCharacteristicsUntilEndOfTurn831273d4(ApplySourceCharacteristicsUntilEndOfTurn831273d4Spec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    Station(StationSpec),
    AbilityStaticDeclarationRestrictionV1832f96a4(AbilityStaticDeclarationRestrictionV1832f96a4Spec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    AbilityActivatedManaPublicQuantityV1(AbilityActivatedManaPublicQuantityV1Spec),
    FixedHandInspection(FixedHandInspectionSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    ChooseCardsApnap8358f65a(ChooseCardsApnap8358f65aSpec),
    ContinuousAnthemFixedQueryV2(ContinuousAnthemFixedQueryV2Spec),
    DamageEachOpponent(DamageEachOpponentSpec),
    Incubate(IncubateSpec),
    OfferOptionalEffect8381b04a(OfferOptionalEffect8381b04aSpec),
    PlaceCounters83860749(PlaceCounters83860749Spec),
    Connive(ConniveSpec),
    ApplySourceCharacteristicsUntilEndOfTurn838eeca8(ApplySourceCharacteristicsUntilEndOfTurn838eeca8Spec),
    OfferOptionalManaPayment83914a83(OfferOptionalManaPayment83914a83Spec),
    PlaceCounters83917116(PlaceCounters83917116Spec),
    CastTargetedGraveyardSpell(CastTargetedGraveyardSpellSpec),
    CastingAlternativeCostFixedPublicV1(CastingAlternativeCostFixedPublicV1Spec),
    Draw(DrawSpec),
    CreateToken83b43aba(CreateToken83b43abaSpec),
    Draw83c0c648(Draw83c0c648Spec),
}

pub fn dispatch_w8_bulk_2_9_19(
    schema_version: u16,
    family: &str,
    raw: &Value,
) -> LoweringResult<Option<W8Bulk2919Spec>> {
    check_schema_version(schema_version, "w8_bulk_2_9_19")?;
    let spec = match family {
        "apply_source_characteristics_until_end_of_turn" => Some(W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, raw)?)),
        "apply_source_characteristics_until_end_of_turn__829e121f" => Some(W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn829e121f(parse_apply_source_characteristics_until_end_of_turn_829e121f_spec(schema_version, raw)?)),
        "create_token" => Some(W8Bulk2919Spec::CreateToken(parse_create_token_spec(schema_version, raw)?)),
        "ability.static.declaration-restriction.v1" => Some(W8Bulk2919Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, raw)?)),
        "ability.static.conditional-flash.v1" => Some(W8Bulk2919Spec::AbilityStaticConditionalFlashV1(parse_ability_static_conditional_flash_v1_spec(schema_version, raw)?)),
        "ability.activated.mana.fixed-output.v1" => Some(W8Bulk2919Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, raw)?)),
        "offer_optional_mana_payment" => Some(W8Bulk2919Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, raw)?)),
        "replacement.zone.devour-entry.v1" => Some(W8Bulk2919Spec::ReplacementZoneDevourEntryV1(parse_replacement_zone_devour_entry_v1_spec(schema_version, raw)?)),
        "self_zone_move" => Some(W8Bulk2919Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, raw)?)),
        "modification.cast-cost.targeted-fixed.v1" => Some(W8Bulk2919Spec::ModificationCastCostTargetedFixedV1(parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version, raw)?)),
        "choose_option" => Some(W8Bulk2919Spec::ChooseOption(parse_choose_option_spec(schema_version, raw)?)),
        "ability.activated.mana.fixed-output.v1__82ce3682" => Some(W8Bulk2919Spec::AbilityActivatedManaFixedOutputV182ce3682(parse_ability_activated_mana_fixed_output_v1_82ce3682_spec(schema_version, raw)?)),
        "tap" => Some(W8Bulk2919Spec::Tap(parse_tap_spec(schema_version, raw)?)),
        "graveyard_upkeep_die_roll_return" => Some(W8Bulk2919Spec::GraveyardUpkeepDieRollReturn(parse_graveyard_upkeep_die_roll_return_spec(schema_version, raw)?)),
        "offer_optional_effect" => Some(W8Bulk2919Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, raw)?)),
        "red_suns_zenith_damage_exile_shuffle" => Some(W8Bulk2919Spec::RedSunsZenithDamageExileShuffle(parse_red_suns_zenith_damage_exile_shuffle_spec(schema_version, raw)?)),
        "offer_draw" => Some(W8Bulk2919Spec::OfferDraw(parse_offer_draw_spec(schema_version, raw)?)),
        "continuous.characteristics.fixed-public-setting.v1" => Some(W8Bulk2919Spec::ContinuousCharacteristicsFixedPublicSettingV1(parse_continuous_characteristics_fixed_public_setting_v1_spec(schema_version, raw)?)),
        "place_counters" => Some(W8Bulk2919Spec::PlaceCounters(parse_place_counters_spec(schema_version, raw)?)),
        "drain_each_opponent" => Some(W8Bulk2919Spec::DrainEachOpponent(parse_drain_each_opponent_spec(schema_version, raw)?)),
        "creature_power_damage" => Some(W8Bulk2919Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, raw)?)),
        "destroy" => Some(W8Bulk2919Spec::Destroy(parse_destroy_spec(schema_version, raw)?)),
        "apply_source_characteristics_until_end_of_turn__831273d4" => Some(W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn831273d4(parse_apply_source_characteristics_until_end_of_turn_831273d4_spec(schema_version, raw)?)),
        "return_permanent_targets_to_owner_hand" => Some(W8Bulk2919Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, raw)?)),
        "station" => Some(W8Bulk2919Spec::Station(parse_station_spec(schema_version, raw)?)),
        "ability.static.declaration-restriction.v1__832f96a4" => Some(W8Bulk2919Spec::AbilityStaticDeclarationRestrictionV1832f96a4(parse_ability_static_declaration_restriction_v1_832f96a4_spec(schema_version, raw)?)),
        "modify_all_matching_permanents_until_end_of_turn" => Some(W8Bulk2919Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, raw)?)),
        "ability.activated.mana.public-quantity.v1" => Some(W8Bulk2919Spec::AbilityActivatedManaPublicQuantityV1(parse_ability_activated_mana_public_quantity_v1_spec(schema_version, raw)?)),
        "fixed_hand_inspection" => Some(W8Bulk2919Spec::FixedHandInspection(parse_fixed_hand_inspection_spec(schema_version, raw)?)),
        "choose_cards_apnap" => Some(W8Bulk2919Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, raw)?)),
        "choose_cards_apnap__8358f65a" => Some(W8Bulk2919Spec::ChooseCardsApnap8358f65a(parse_choose_cards_apnap_8358f65a_spec(schema_version, raw)?)),
        "continuous.anthem.fixed-query.v2" => Some(W8Bulk2919Spec::ContinuousAnthemFixedQueryV2(parse_continuous_anthem_fixed_query_v2_spec(schema_version, raw)?)),
        "damage_each_opponent" => Some(W8Bulk2919Spec::DamageEachOpponent(parse_damage_each_opponent_spec(schema_version, raw)?)),
        "incubate" => Some(W8Bulk2919Spec::Incubate(parse_incubate_spec(schema_version, raw)?)),
        "offer_optional_effect__8381b04a" => Some(W8Bulk2919Spec::OfferOptionalEffect8381b04a(parse_offer_optional_effect_8381b04a_spec(schema_version, raw)?)),
        "place_counters__83860749" => Some(W8Bulk2919Spec::PlaceCounters83860749(parse_place_counters_83860749_spec(schema_version, raw)?)),
        "connive" => Some(W8Bulk2919Spec::Connive(parse_connive_spec(schema_version, raw)?)),
        "apply_source_characteristics_until_end_of_turn__838eeca8" => Some(W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn838eeca8(parse_apply_source_characteristics_until_end_of_turn_838eeca8_spec(schema_version, raw)?)),
        "offer_optional_mana_payment__83914a83" => Some(W8Bulk2919Spec::OfferOptionalManaPayment83914a83(parse_offer_optional_mana_payment_83914a83_spec(schema_version, raw)?)),
        "place_counters__83917116" => Some(W8Bulk2919Spec::PlaceCounters83917116(parse_place_counters_83917116_spec(schema_version, raw)?)),
        "cast_targeted_graveyard_spell" => Some(W8Bulk2919Spec::CastTargetedGraveyardSpell(parse_cast_targeted_graveyard_spell_spec(schema_version, raw)?)),
        "casting.alternative-cost.fixed-public.v1" => Some(W8Bulk2919Spec::CastingAlternativeCostFixedPublicV1(parse_casting_alternative_cost_fixed_public_v1_spec(schema_version, raw)?)),
        "draw" => Some(W8Bulk2919Spec::Draw(parse_draw_spec(schema_version, raw)?)),
        "create_token__83b43aba" => Some(W8Bulk2919Spec::CreateToken83b43aba(parse_create_token_83b43aba_spec(schema_version, raw)?)),
        "draw__83c0c648" => Some(W8Bulk2919Spec::Draw83c0c648(parse_draw_83c0c648_spec(schema_version, raw)?)),
        _ => None,
    };
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering schema gate, keys, tags, and all 45 families)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw_json: &str) -> Value {
        serde_json::from_str(raw_json).expect("valid corpus JSON fixture")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let p = sample_payload(r##"{"base_power": 2, "base_toughness": 2, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": ["Artifact", "Creature"], "set_colors": null, "set_subtypes": ["Golem"], "toughness": 0}"##);
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(5, &p).is_err());
        assert!(dispatch_w8_bulk_2_9_19(5, "apply_source_characteristics_until_end_of_turn", &p).is_err());
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(0, &p).is_err());
    }

    #[test]
    fn rejects_extra_unknown_key() {
        let mut p = sample_payload(r##"{"base_power": 2, "base_toughness": 2, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": ["Artifact", "Creature"], "set_colors": null, "set_subtypes": ["Golem"], "toughness": 0}"##);
        p.as_object_mut().unwrap().insert("__unexpected__".to_string(), Value::Bool(true));
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).is_err());
        assert!(dispatch_w8_bulk_2_9_19(6, "apply_source_characteristics_until_end_of_turn", &p).is_err());
    }

    #[test]
    fn rejects_missing_required_key() {
        let mut p = sample_payload(r##"{"base_power": 2, "base_toughness": 2, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": ["Artifact", "Creature"], "set_colors": null, "set_subtypes": ["Golem"], "toughness": 0}"##);
        p.as_object_mut().unwrap().remove("op");
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).is_err());
    }

    #[test]
    fn rejects_wrong_tag_value() {
        let mut p = sample_payload(r##"{"base_power": 2, "base_toughness": 2, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": ["Artifact", "Creature"], "set_colors": null, "set_subtypes": ["Golem"], "toughness": 0}"##);
        p.as_object_mut().unwrap().insert(
            "op".to_string(),
            Value::String("__wrong_tag__".to_string()),
        );
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).is_err());
    }

    #[test]
    fn unknown_family_returns_none_and_non_object_errors() {
        let p = sample_payload(r##"{"base_power": 2, "base_toughness": 2, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": ["Artifact", "Creature"], "set_colors": null, "set_subtypes": ["Golem"], "toughness": 0}"##);
        assert!(dispatch_w8_bulk_2_9_19(6, "__unknown_family__", &p).unwrap().is_none());
        let arr = Value::Array(vec![]);
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &arr).is_err());
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"base_power": 2, "base_toughness": 2, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": ["Artifact", "Creature"], "set_colors": null, "set_subtypes": ["Golem"], "toughness": 0}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"base_power": null, "base_toughness": null, "card": "$event.power_cost_permanent", "keywords": ["Flying"], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": 0}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_829e121f_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn__829e121f");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "apply_source_characteristics_until_end_of_turn__829e121f", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn829e121f(spec));
        let p = sample_payload(r##"{"characteristics": {"activated_ability_profile": "one_tap_sac_target_counter_v1", "display_text": "{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.", "literal_token_name_version": 1, "type_line": "Token Artifact — Mutagen"}, "controller": "$controller", "departure_plus_counter_mutagen_version": 1, "name": "Mutagen Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::CreateToken(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": "source_controller", "scope": "global", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "global-source-controller-attack-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"event": "cast.permission", "handler_id": "ability.static.conditional-flash.v1", "schema_version": 1, "source_condition": {"amount": 2, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["instant", "sorcery"], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}}"##);
        let spec = parse_ability_static_conditional_flash_v1_spec(6, &p).expect("ability.static.conditional-flash.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "ability.static.conditional-flash.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::AbilityStaticConditionalFlashV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}{C}. Spend this mana only to cast Myr spells or activate abilities of Myr.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 2, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}{C}. Spend this mana only to cast Myr spells or activate abilities of Myr.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|ability.subtypes_any=myr|spell.subtypes_any=myr", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "sacrifice", "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": "$source.zone_object", "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["battlefield"]}, "requirements": null, "schema_version": 6}, "player": "$controller", "reflexive_program": {"effects": [{"card": "$target.0", "op": "destroy"}], "kind": "reflexive_trigger_program", "mechanic_ids": ["destroy", "cr-115-targets"], "schema_version": 1, "target_schema": {"categories": ["permanent"], "count": 1, "types_none": ["land"], "zones": ["battlefield"]}}, "schema_version": 4}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"devour": {"multiplier": 2, "quality": "creature", "schema_version": 1}, "event": "zone.change", "handler_id": "replacement.zone.devour-entry.v1", "schema_version": 1}"##);
        let spec = parse_replacement_zone_devour_entry_v1_spec(6, &p).expect("replacement.zone.devour-entry.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "replacement.zone.devour-entry.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ReplacementZoneDevourEntryV1(spec));
        let p = sample_payload(r##"{"destination": "graveyard", "fixed_source_sacrifice_version": 1, "op": "self_zone_move", "origin": "battlefield", "source_form": "permanent", "tapped": false}"##);
        let spec = parse_self_zone_move_spec(6, &p).expect("self_zone_move");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "self_zone_move", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::SelfZoneMove(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1", "modifier": {"generic": -3, "schema_version": 2, "subject": "spell_target", "target_schema": {"categories": ["permanent"], "count": 1, "state_predicate": {"counter_name": null, "entered_this_turn": false, "minimum_counter_count": null, "tapped": true}, "types_any": ["creature"], "zones": ["battlefield"]}}, "schema_version": 1}"##);
        let spec = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &p).expect("modification.cast-cost.targeted-fixed.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "modification.cast-cost.targeted-fixed.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ModificationCastCostTargetedFixedV1(spec));
        let p = sample_payload(r##"{"op": "choose_option", "options": [{"id": "W", "label": "White"}, {"id": "U", "label": "Blue"}, {"id": "B", "label": "Black"}, {"id": "R", "label": "Red"}, {"id": "G", "label": "Green"}], "player": "$controller", "prompt": "Choose a color.", "then_by_choice": {"B": [{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": ["B"], "set_subtypes": null, "toughness": 0}], "G": [{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": ["G"], "set_subtypes": null, "toughness": 0}], "R": [{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": ["R"], "set_subtypes": null, "toughness": 0}], "U": [{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": ["U"], "set_subtypes": null, "toughness": 0}], "W": [{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": ["W"], "set_subtypes": null, "toughness": 0}]}}"##);
        let spec = parse_choose_option_spec(6, &p).expect("choose_option");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "choose_option", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ChooseOption(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "Sacrifice this creature", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "Sacrifice this creature: Add {C}.", "sacrifice_source": true, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_82ce3682_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__82ce3682");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "ability.activated.mana.fixed-output.v1__82ce3682", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::AbilityActivatedManaFixedOutputV182ce3682(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "tap"}"##);
        let spec = parse_tap_spec(6, &p).expect("tap");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "tap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Tap(spec));
        let p = sample_payload(r##"{"destination": "battlefield", "graveyard_upkeep_die_roll_version": 1, "op": "graveyard_upkeep_die_roll_return", "sides": 4, "tapped": false, "target_results": [1]}"##);
        let spec = parse_graveyard_upkeep_die_roll_return_spec(6, &p).expect("graveyard_upkeep_die_roll_return");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "graveyard_upkeep_die_roll_return", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::GraveyardUpkeepDieRollReturn(spec));
        let p = sample_payload(r##"{"effects": [{"count": {"binding_id": "front:front:n2:scalar:x:3c14195f3ea33c2b6e3142e2", "characteristic": "mana_value", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_cast_spell_mana_value", "schema_version": 8}, "op": "mill", "player": "$target.0"}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"op": "red_suns_zenith_damage_exile_shuffle", "player": "$controller", "version": 1}"##);
        let spec = parse_red_suns_zenith_damage_exile_shuffle_spec(6, &p).expect("red_suns_zenith_damage_exile_shuffle");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "red_suns_zenith_damage_exile_shuffle", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::RedSunsZenithDamageExileShuffle(spec));
        let p = sample_payload(r##"{"cast_participant": "$context.player", "count": 1, "event_optional_draw_version": 4, "op": "offer_draw", "private": true}"##);
        let spec = parse_offer_draw_spec(6, &p).expect("offer_draw");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "offer_draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::OfferDraw(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-setting.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": true, "toughness": 0, "type_operations": []}, "schema_version": 1, "target": {"controller": null, "exclude_source": false, "kind": "attached", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}}}"##);
        let spec = parse_continuous_characteristics_fixed_public_setting_v1_spec(6, &p).expect("continuous.characteristics.fixed-public-setting.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "continuous.characteristics.fixed-public-setting.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ContinuousCharacteristicsFixedPublicSettingV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "drain_each_opponent"}"##);
        let spec = parse_drain_each_opponent_spec(6, &p).expect("drain_each_opponent");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "drain_each_opponent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::DrainEachOpponent(spec));
        let p = sample_payload(r##"{"kind": "bite", "op": "creature_power_damage", "source": "$source", "source_lki": "$context.creature_power_damage_source_lki", "target": "$target.0", "target_must_be_creature": false}"##);
        let spec = parse_creature_power_damage_spec(6, &p).expect("creature_power_damage");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "creature_power_damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::CreaturePowerDamage(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Destroy(spec));
        let p = sample_payload(r##"{"cards": "$targets", "keywords": [], "maximum_targets": 2, "op": "apply_source_characteristics_until_end_of_turn", "power": 4, "schema_version": 6, "toughness": 4}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_831273d4_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn__831273d4");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "apply_source_characteristics_until_end_of_turn__831273d4", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn831273d4(spec));
        let p = sample_payload(r##"{"announced_target_count": true, "cards": "$targets", "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "op": "return_permanent_targets_to_owner_hand"}"##);
        let spec = parse_return_permanent_targets_to_owner_hand_spec(6, &p).expect("return_permanent_targets_to_owner_hand");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "return_permanent_targets_to_owner_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ReturnPermanentTargetsToOwnerHand(spec));
        let p = sample_payload(r##"{"amount": "$station.power", "card": "$source.zone_object", "op": "station", "source": "$source"}"##);
        let spec = parse_station_spec(6, &p).expect("station");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "station", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Station(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": {"operand": "fixed", "operator": "le", "stat": "power", "value": 2}, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-fixed-power-block-prohibition-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_832f96a4_spec(6, &p).expect("ability.static.declaration-restriction.v1__832f96a4");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "ability.static.declaration-restriction.v1__832f96a4", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::AbilityStaticDeclarationRestrictionV1832f96a4(spec));
        let p = sample_payload(r##"{"op": "modify_all_matching_permanents_until_end_of_turn", "power": -3, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_controllers": ["$controller"], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "toughness": 0, "until_controller_next_turn": true}"##);
        let spec = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &p).expect("modify_all_matching_permanents_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "modify_all_matching_permanents_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"ability": {"costs": {"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add X mana of any one color, where X is the number of soul counters on this artifact. Spend this mana only to cast instant, sorcery, Demon, and Spirit spells.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add X mana of any one color, where X is the number of soul counters on this artifact. Spend this mana only to cast instant, sorcery, Demon, and Spirit spells.", "sacrifice_source": false, "tap_source": true}, "output": {"amount": {"counter_name": "soul", "exclude_attached_object": false, "exclude_source": false, "query": null, "schema_version": 1, "scope": "source_counter"}, "colors": ["B", "G", "R", "U", "W"], "kind": "public_quantity_mana", "restriction": "mana-restriction-v1|spell.subtypes_any=demon,spirit|spell.types_any=instant,sorcery", "schema_version": 1, "selection": "choose_one"}}, "event": "activate", "handler_id": "ability.activated.mana.public-quantity.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_public_quantity_v1_spec(6, &p).expect("ability.activated.mana.public-quantity.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "ability.activated.mana.public-quantity.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::AbilityActivatedManaPublicQuantityV1(spec));
        let p = sample_payload(r##"{"action": "discard_all", "inspection": "reveal", "op": "fixed_hand_inspection", "player": "$controller", "predicate": {"excluded_supertypes": [], "mana_value_max": null, "mana_value_min": null, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}}, "target": "$target.0"}"##);
        let spec = parse_fixed_hand_inspection_spec(6, &p).expect("fixed_hand_inspection");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "fixed_hand_inspection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::FixedHandInspection(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "hidden": true, "op": "choose_cards_apnap", "players": ["$context.target"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "then": "discard", "zone": "hand"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ChooseCardsApnap(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "op": "choose_cards_apnap", "players": ["$context.target"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to sacrifice.", "then": "sacrifice", "zone": "battlefield"}"##);
        let spec = parse_choose_cards_apnap_8358f65a_spec(6, &p).expect("choose_cards_apnap__8358f65a");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "choose_cards_apnap__8358f65a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ChooseCardsApnap8358f65a(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.anthem.fixed-query.v2", "modifier": {"power": 1, "toughness": 0}, "schema_version": 2}"##);
        let spec = parse_continuous_anthem_fixed_query_v2_spec(6, &p).expect("continuous.anthem.fixed-query.v2");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "continuous.anthem.fixed-query.v2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ContinuousAnthemFixedQueryV2(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "damage_each_opponent", "source": {"event": "permanent.tap", "kind": "event_damage_source", "schema_version": 1}}"##);
        let spec = parse_damage_each_opponent_spec(6, &p).expect("damage_each_opponent");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "damage_each_opponent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::DamageEachOpponent(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": "front:front:n2:scalar:x:04c7168cb4a244c7b5aef4bb", "characteristic": "mana_value", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_cast_spell_mana_value", "schema_version": 8}, "controller": "$controller", "op": "incubate", "repetitions": 1, "schema_version": 1, "source": "$source"}"##);
        let spec = parse_incubate_spec(6, &p).expect("incubate");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "incubate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Incubate(spec));
        let p = sample_payload(r##"{"effects": [{"destination": "hand", "op": "self_zone_move", "origin": "graveyard", "source_form": "card", "tapped": false, "triggered_graveyard_hand_version": 1}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_8381b04a_spec(6, &p).expect("offer_optional_effect__8381b04a");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "offer_optional_effect__8381b04a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::OfferOptionalEffect8381b04a(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_83860749_spec(6, &p).expect("place_counters__83860749");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "place_counters__83860749", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::PlaceCounters83860749(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"card": "$source", "op": "connive", "player": "$source.connive_controller", "spec": {"count": 1, "schema_version": 1}}"##);
        let spec = parse_connive_spec(6, &p).expect("connive");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "connive", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Connive(spec));
        let p = sample_payload(r##"{"card": "$target.0", "characteristics": {"base_power": 4, "base_toughness": 4, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Elemental"], "keywords": ["Haste"], "remove_all_abilities": false, "retain_creature_subtypes": true, "retain_types": true, "schema_version": 2}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 2}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_838eeca8_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn__838eeca8");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "apply_source_characteristics_until_end_of_turn__838eeca8", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::ApplySourceCharacteristicsUntilEndOfTurn838eeca8(spec));
        let p = sample_payload(r##"{"op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 1, "shared_type_return": "$target.0"}"##);
        let spec = parse_offer_optional_mana_payment_83914a83_spec(6, &p).expect("offer_optional_mana_payment__83914a83");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "offer_optional_mana_payment__83914a83", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::OfferOptionalManaPayment83914a83(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_83917116_spec(6, &p).expect("place_counters__83917116");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "place_counters__83917116", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::PlaceCounters83917116(spec));
        let p = sample_payload(r##"{"card": "$target.0", "exile_on_graveyard": true, "op": "cast_targeted_graveyard_spell", "owner_relation": "opponent", "player": "$controller"}"##);
        let spec = parse_cast_targeted_graveyard_spell_spec(6, &p).expect("cast_targeted_graveyard_spell");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "cast_targeted_graveyard_spell", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::CastTargetedGraveyardSpell(spec));
        let p = sample_payload(r##"{"alternative_cost": {"ability_id": "ab1", "additional_costs": [], "condition": {"basic_land_type": null, "kind": "damaged_by_two_creatures", "schema_version": 6}, "cost_text": "{R}", "kind": "plain", "line_index": 0, "mana_requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 0, "W": 0}, "oracle_line": "If you've been dealt damage by two or more creatures this turn, you may pay {R} rather than pay this spell's mana cost.", "schema_version": 1}, "event": "cast.cost", "handler_id": "casting.alternative-cost.fixed-public.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_alternative_cost_fixed_public_v1_spec(6, &p).expect("casting.alternative-cost.fixed-public.v1");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "casting.alternative-cost.fixed-public.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::CastingAlternativeCostFixedPublicV1(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Draw(spec));
        let p = sample_payload(r##"{"controller": "$controller", "copy_spec": {"attachment_kind": "equipped", "attachment_reference": {"kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2}, "cleanup": "none", "exception": {"add_ability_fragments": [], "add_card_types": [], "add_keywords": [], "add_subtypes": [], "colors": null, "creature_subtypes": null, "power": null, "remove_legendary": true, "schema_version": 1, "toughness": null}, "keyword_duration": "zone_object", "origin": "source_attachment", "schema_version": 7, "temporary_keywords": ["Haste"]}, "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_83b43aba_spec(6, &p).expect("create_token__83b43aba");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "create_token__83b43aba", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::CreateToken83b43aba(spec));
        let p = sample_payload(r##"{"count": 2, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_83c0c648_spec(6, &p).expect("draw__83c0c648");
        let dispatched = dispatch_w8_bulk_2_9_19(6, "draw__83c0c648", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2919Spec::Draw83c0c648(spec));
    }

}
