//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 08)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `2` or `3`, slice
//! `[45:90]` sorted ascending by `oracle_id`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_07_bulk_2_9_08.json`).
//!
//! Covered families (45 total):
//!  1. `ability.activated.mana.fixed-output.v1` (20f1bba5-d398-4d6e-a76a-75e29df42aec) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  2. `ability.static.flash.v1` (20f3388f-0931-4a09-bcda-96deb01e1787) -> `AbilityStaticFlashV1Spec`
//!  3. `ability.static.query-characteristic-modifier.v1` (20f3bc44-c7fa-4d5a-adb9-2dd1d2d66ffe) -> `AbilityStaticQueryCharacteristicModifierV1Spec`
//!  4. `continuous.ability.fixed-query-keyword-grant.v1` (21067a25-f749-4b79-bc6d-820a91af2834) -> `ContinuousAbilityFixedQueryKeywordGrantV1Spec`
//!  5. `offer_optional_mana_payment` (210d1077-6e60-4f06-a8a4-10b842979ac5) -> `OfferOptionalManaPaymentSpec`
//!  6. `ability.activated.mana.fixed-output.v1__211814a5` (211814a5-195d-41c6-b96c-4c26b2cbb33c) -> `AbilityActivatedManaFixedOutputV1211814a5Spec`
//!  7. `populate` (211868ca-662b-4054-bf50-c9e16bb58c49) -> `PopulateSpec`
//!  8. `apply_source_characteristics_until_end_of_turn` (211dca11-b633-4deb-9d51-210fd3843995) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!  9. `activation.catalog.pinned.v1` (2121bcb4-f5fe-447f-9112-c7e5b5c45baf) -> `ActivationCatalogPinnedV1Spec`
//! 10. `place_counters` (212fdb7c-1c7e-4eed-b1ed-bcc14a425da8) -> `PlaceCountersSpec`
//! 11. `place_counters__2130193c` (2130193c-3518-4a7d-9cb3-ea65aec845b4) -> `PlaceCounters2130193cSpec`
//! 12. `put_card_from_hand` (213fbbdd-f1bc-4bba-9124-7b26e9a706c8) -> `PutCardFromHandSpec`
//! 13. `death_return_with_counter` (2141b48d-5a04-40dd-a76b-457ac06b56c2) -> `DeathReturnWithCounterSpec`
//! 14. `create_token` (2143f413-7baa-4fd6-a7ca-32f52bfa553f) -> `CreateTokenSpec`
//! 15. `activation.catalog.pinned.v1__214562b1` (214562b1-fdf0-4d5d-93f0-594b31b80bb3) -> `ActivationCatalogPinnedV1214562b1Spec`
//! 16. `place_counters__2146fa14` (2146fa14-dc6a-4e13-bed0-dda235784ee6) -> `PlaceCounters2146fa14Spec`
//! 17. `move_public_zone_set` (2147101f-d24a-45bb-a141-b69ef7841f53) -> `MovePublicZoneSetSpec`
//! 18. `continuous.attached.fixed-characteristics.v1` (21486218-70ec-4c60-9844-8f7c80912333) -> `ContinuousAttachedFixedCharacteristicsV1Spec`
//! 19. `manifest_card` (214cfbc8-369e-4035-9b65-80d0e0024889) -> `ManifestCardSpec`
//! 20. `activation.catalog.pinned.v1__2158c73d` (2158c73d-421b-4c94-af06-dd89cb8d3126) -> `ActivationCatalogPinnedV12158c73dSpec`
//! 21. `modify_stats_until_end_of_turn` (2158fb0d-c199-4cb1-848c-077113348980) -> `ModifyStatsUntilEndOfTurnSpec`
//! 22. `ability.activated.mana.fixed-output.v1__215fd0b4` (215fd0b4-5817-4335-a0ed-1694e44bde41) -> `AbilityActivatedManaFixedOutputV1215fd0b4Spec`
//! 23. `damage_fixed_set` (2160aed4-5a7a-4eca-96b5-707204fa73bb) -> `DamageFixedSetSpec`
//! 24. `bounce` (2167ac25-d042-4b48-b770-8b94acc1a965) -> `BounceSpec`
//! 25. `exile_permanent` (21695c70-f746-4d77-b6d3-e2713a5c929e) -> `ExilePermanentSpec`
//! 26. `ability.static.enchant.v1` (2172b724-9004-488e-88d3-a5fc48c50e41) -> `AbilityStaticEnchantV1Spec`
//! 27. `move_public_zone_set__217e76ca` (217e76ca-ea94-417c-b5b0-82e2302eeee8) -> `MovePublicZoneSet217e76caSpec`
//! 28. `replacement.zone.entry-designation.v1` (2188c03f-11b6-4651-914a-b4fdd59127e3) -> `ReplacementZoneEntryDesignationV1Spec`
//! 29. `ability.static.exert-as-attacks.v1` (21932be9-cdfb-48d9-87c7-3d62eca98150) -> `AbilityStaticExertAsAttacksV1Spec`
//! 30. `apply_if_public_condition` (21989fad-9672-46d4-b7d5-101906e7aed2) -> `ApplyIfPublicConditionSpec`
//! 31. `activation.catalog.pinned.v1__21a86dcd` (21a86dcd-03e3-409b-b214-5feed07db584) -> `ActivationCatalogPinnedV121a86dcdSpec`
//! 32. `activation.catalog.pinned.v1__21ad7067` (21ad7067-3210-42d6-9009-0784b2834227) -> `ActivationCatalogPinnedV121ad7067Spec`
//! 33. `ability.static.declaration-restriction.v1` (21b07ce7-b4f9-438c-8c09-e624557d62d2) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 34. `activation.catalog.pinned.v1__21b41dd6` (21b41dd6-bff7-4e3d-aa28-551a30194225) -> `ActivationCatalogPinnedV121b41dd6Spec`
//! 35. `damage` (21b8192e-46a2-4a6a-abd5-3a074efa30a9) -> `DamageSpec`
//! 36. `return_permanent_targets_to_owner_hand` (21c768fa-4f1a-4a1a-abb9-e69e17426233) -> `ReturnPermanentTargetsToOwnerHandSpec`
//! 37. `activation.catalog.pinned.v1__21d269f2` (21d269f2-c11c-4094-b526-500f0785f483) -> `ActivationCatalogPinnedV121d269f2Spec`
//! 38. `ability.static.declaration-restriction.v1__21d9ce2c` (21d9ce2c-eb6a-4f43-a79b-0b99b3dc4a00) -> `AbilityStaticDeclarationRestrictionV121d9ce2cSpec`
//! 39. `apply_source_characteristics_until_end_of_turn__21e90420` (21e90420-aedb-4a84-ba57-d5eae497b09b) -> `ApplySourceCharacteristicsUntilEndOfTurn21e90420Spec`
//! 40. `activation.catalog.pinned.v1__21f1c6d7` (21f1c6d7-8289-44b2-b88f-c09e202be200) -> `ActivationCatalogPinnedV121f1c6d7Spec`
//! 41. `ability.activated.cycling.v1` (21f507fd-6a26-455c-879a-f838e0aa2a43) -> `AbilityActivatedCyclingV1Spec`
//! 42. `draw` (21fa2442-6eac-4dce-a9cc-76f0053fdb8f) -> `DrawSpec`
//! 43. `casting.lifecycle.fixed-public.v1` (22113051-c971-4108-953b-95356d21323a) -> `CastingLifecycleFixedPublicV1Spec`
//! 44. `create_token__221240c5` (221240c5-3c97-438c-b906-2508eacf190f) -> `CreateToken221240c5Spec`
//! 45. `modify_stats_until_end_of_turn__22196948` (22196948-9f30-4fcd-b43b-c7f81a0f4f36) -> `ModifyStatsUntilEndOfTurn22196948Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_08;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_08::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "ability.static.flash.v1" => super::w8_bulk_2_9_08::parse_ability_static_flash_v1_spec(ctx.schema_version, node)
//!      - "ability.static.query-characteristic-modifier.v1" => super::w8_bulk_2_9_08::parse_ability_static_query_characteristic_modifier_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-keyword-grant.v1" => super::w8_bulk_2_9_08::parse_continuous_ability_fixed_query_keyword_grant_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_08::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__211814a5" => super::w8_bulk_2_9_08::parse_ability_activated_mana_fixed_output_v1_211814a5_spec(ctx.schema_version, node)
//!      - "populate" => super::w8_bulk_2_9_08::parse_populate_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_08::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_08::parse_place_counters_spec(ctx.schema_version, node)
//!      - "place_counters__2130193c" => super::w8_bulk_2_9_08::parse_place_counters_2130193c_spec(ctx.schema_version, node)
//!      - "put_card_from_hand" => super::w8_bulk_2_9_08::parse_put_card_from_hand_spec(ctx.schema_version, node)
//!      - "death_return_with_counter" => super::w8_bulk_2_9_08::parse_death_return_with_counter_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_08::parse_create_token_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__214562b1" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_214562b1_spec(ctx.schema_version, node)
//!      - "place_counters__2146fa14" => super::w8_bulk_2_9_08::parse_place_counters_2146fa14_spec(ctx.schema_version, node)
//!      - "move_public_zone_set" => super::w8_bulk_2_9_08::parse_move_public_zone_set_spec(ctx.schema_version, node)
//!      - "continuous.attached.fixed-characteristics.v1" => super::w8_bulk_2_9_08::parse_continuous_attached_fixed_characteristics_v1_spec(ctx.schema_version, node)
//!      - "manifest_card" => super::w8_bulk_2_9_08::parse_manifest_card_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__2158c73d" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_2158c73d_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_08::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__215fd0b4" => super::w8_bulk_2_9_08::parse_ability_activated_mana_fixed_output_v1_215fd0b4_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_2_9_08::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "bounce" => super::w8_bulk_2_9_08::parse_bounce_spec(ctx.schema_version, node)
//!      - "exile_permanent" => super::w8_bulk_2_9_08::parse_exile_permanent_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1" => super::w8_bulk_2_9_08::parse_ability_static_enchant_v1_spec(ctx.schema_version, node)
//!      - "move_public_zone_set__217e76ca" => super::w8_bulk_2_9_08::parse_move_public_zone_set_217e76ca_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-designation.v1" => super::w8_bulk_2_9_08::parse_replacement_zone_entry_designation_v1_spec(ctx.schema_version, node)
//!      - "ability.static.exert-as-attacks.v1" => super::w8_bulk_2_9_08::parse_ability_static_exert_as_attacks_v1_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_2_9_08::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__21a86dcd" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_21a86dcd_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__21ad7067" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_21ad7067_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_08::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__21b41dd6" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_21b41dd6_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_08::parse_damage_spec(ctx.schema_version, node)
//!      - "return_permanent_targets_to_owner_hand" => super::w8_bulk_2_9_08::parse_return_permanent_targets_to_owner_hand_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__21d269f2" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_21d269f2_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__21d9ce2c" => super::w8_bulk_2_9_08::parse_ability_static_declaration_restriction_v1_21d9ce2c_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn__21e90420" => super::w8_bulk_2_9_08::parse_apply_source_characteristics_until_end_of_turn_21e90420_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__21f1c6d7" => super::w8_bulk_2_9_08::parse_activation_catalog_pinned_v1_21f1c6d7_spec(ctx.schema_version, node)
//!      - "ability.activated.cycling.v1" => super::w8_bulk_2_9_08::parse_ability_activated_cycling_v1_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_08::parse_draw_spec(ctx.schema_version, node)
//!      - "casting.lifecycle.fixed-public.v1" => super::w8_bulk_2_9_08::parse_casting_lifecycle_fixed_public_v1_spec(ctx.schema_version, node)
//!      - "create_token__221240c5" => super::w8_bulk_2_9_08::parse_create_token_221240c5_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn__22196948" => super::w8_bulk_2_9_08::parse_modify_stats_until_end_of_turn_22196948_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_08_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_08_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_08_SCHEMA_VERSION}, got {schema_version}"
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
const ABILITYACTIVATEDMANAFIXEDOUTPUTV1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITYSTATICFLASHV1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const ABILITYSTATICQUERYCHARACTERISTICMODIFIERV1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const CONTINUOUSABILITYFIXEDQUERYKEYWORDGRANTV1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const OFFEROPTIONALMANAPAYMENT_KEYS: &[&str] = &["gy_free_spell_cast_exile_x_payment_version", "op", "player", "reflexive_program", "schema_version"];
const ABILITYACTIVATEDMANAFIXEDOUTPUTV1211814A5_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const POPULATE_KEYS: &[&str] = &["op"];
const APPLYSOURCECHARACTERISTICSUNTILENDOFTURN_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const ACTIVATIONCATALOGPINNEDV1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PLACECOUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const PLACECOUNTERS2130193C_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const PUTCARDFROMHAND_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const DEATHRETURNWITHCOUNTER_KEYS: &[&str] = &["card", "departure_counters", "entry_counter", "expected_zone_change_counter", "op", "player", "prohibited_counter", "rule_id", "source"];
const CREATETOKEN_KEYS: &[&str] = &["characteristics", "distinct_player_pair_version", "name", "op", "quantity", "target"];
const ACTIVATIONCATALOGPINNEDV1214562B1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PLACECOUNTERS2146FA14_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const MOVEPUBLICZONESET_KEYS: &[&str] = &["op", "set", "source"];
const CONTINUOUSATTACHEDFIXEDCHARACTERISTICSV1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const MANIFESTCARD_KEYS: &[&str] = &["mode", "op", "player"];
const ACTIVATIONCATALOGPINNEDV12158C73D_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const MODIFYSTATSUNTILENDOFTURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const ABILITYACTIVATEDMANAFIXEDOUTPUTV1215FD0B4_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DAMAGEFIXEDSET_KEYS: &[&str] = &["amount", "announced_allocation", "op", "source"];
const BOUNCE_KEYS: &[&str] = &["card", "op"];
const EXILEPERMANENT_KEYS: &[&str] = &["card", "op"];
const ABILITYSTATICENCHANTV1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const MOVEPUBLICZONESET217E76CA_KEYS: &[&str] = &["op", "set", "source"];
const REPLACEMENTZONEENTRYDESIGNATIONV1_KEYS: &[&str] = &["designation", "event", "handler_id", "schema_version"];
const ABILITYSTATICEXERTASATTACKSV1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const APPLYIFPUBLICCONDITION_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const ACTIVATIONCATALOGPINNEDV121A86DCD_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATIONCATALOGPINNEDV121AD7067_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITYSTATICDECLARATIONRESTRICTIONV1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTIVATIONCATALOGPINNEDV121B41DD6_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const RETURNPERMANENTTARGETSTOOWNERHAND_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const ACTIVATIONCATALOGPINNEDV121D269F2_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITYSTATICDECLARATIONRESTRICTIONV121D9CE2C_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const APPLYSOURCECHARACTERISTICSUNTILENDOFTURN21E90420_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const ACTIVATIONCATALOGPINNEDV121F1C6D7_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITYACTIVATEDCYCLINGV1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const CASTINGLIFECYCLEFIXEDPUBLICV1_KEYS: &[&str] = &["event", "handler_id", "lifecycle", "requires_complete_card_program", "schema_version"];
const CREATETOKEN221240C5_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const MODIFYSTATSUNTILENDOFTURN22196948_KEYS: &[&str] = &["card", "op", "power", "toughness"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `ability.activated.mana.fixed-output.v1` (20f1bba5-d398-4d6e-a76a-75e29df42aec, `ability:ab1`)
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
        ABILITYACTIVATEDMANAFIXEDOUTPUTV1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

//  2. `ability.static.flash.v1` (20f3388f-0931-4a09-bcda-96deb01e1787, `static:front:n1:flash`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: Value,
    pub schema_version: i64,
}

pub fn parse_ability_static_flash_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticFlashV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITYSTATICFLASHV1_KEYS,
        ("handler_id", "ability.static.flash.v1"),
        "ability.static.flash.v1",
    )
}

//  3. `ability.static.query-characteristic-modifier.v1` (20f3bc44-c7fa-4d5a-adb9-2dd1d2d66ffe, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_query_characteristic_modifier_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITYSTATICQUERYCHARACTERISTICMODIFIERV1_KEYS,
        ("handler_id", "ability.static.query-characteristic-modifier.v1"),
        "ability.static.query-characteristic-modifier.v1",
    )
}

//  4. `continuous.ability.fixed-query-keyword-grant.v1` (21067a25-f749-4b79-bc6d-820a91af2834, `static:front:n2`)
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
        CONTINUOUSABILITYFIXEDQUERYKEYWORDGRANTV1_KEYS,
        ("handler_id", "continuous.ability.fixed-query-keyword-grant.v1"),
        "continuous.ability.fixed-query-keyword-grant.v1",
    )
}

//  5. `offer_optional_mana_payment` (210d1077-6e60-4f06-a8a4-10b842979ac5, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub gy_free_spell_cast_exile_x_payment_version: i64,
    pub op: String,
    pub player: String,
    pub reflexive_program: Value,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFEROPTIONALMANAPAYMENT_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment",
    )
}

//  6. `ability.activated.mana.fixed-output.v1__211814a5` (211814a5-195d-41c6-b96c-4c26b2cbb33c, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1211814a5Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_211814a5_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1211814a5Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITYACTIVATEDMANAFIXEDOUTPUTV1211814A5_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1__211814a5",
    )
}

//  7. `populate` (211868ca-662b-4054-bf50-c9e16bb58c49, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PopulateSpec {
    pub op: String,
}

pub fn parse_populate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PopulateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        POPULATE_KEYS,
        ("op", "populate"),
        "populate",
    )
}

//  8. `apply_source_characteristics_until_end_of_turn` (211dca11-b633-4deb-9d51-210fd3843995, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLYSOURCECHARACTERISTICSUNTILENDOFTURN_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn",
    )
}

//  9. `activation.catalog.pinned.v1` (2121bcb4-f5fe-447f-9112-c7e5b5c45baf, `ability:ab2`)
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
        ACTIVATIONCATALOGPINNEDV1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 10. `place_counters` (212fdb7c-1c7e-4eed-b1ed-bcc14a425da8, `trigger:front:n1`)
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
        PLACECOUNTERS_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 11. `place_counters__2130193c` (2130193c-3518-4a7d-9cb3-ea65aec845b4, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters2130193cSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_2130193c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCounters2130193cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACECOUNTERS2130193C_KEYS,
        ("op", "place_counters"),
        "place_counters__2130193c",
    )
}

// 12. `put_card_from_hand` (213fbbdd-f1bc-4bba-9124-7b26e9a706c8, `trigger:front:n1`)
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
        PUTCARDFROMHAND_KEYS,
        ("op", "put_card_from_hand"),
        "put_card_from_hand",
    )
}

// 13. `death_return_with_counter` (2141b48d-5a04-40dd-a76b-457ac06b56c2, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeathReturnWithCounterSpec {
    pub card: String,
    pub departure_counters: String,
    pub entry_counter: String,
    pub expected_zone_change_counter: String,
    pub op: String,
    pub player: String,
    pub prohibited_counter: String,
    pub rule_id: String,
    pub source: String,
}

pub fn parse_death_return_with_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DeathReturnWithCounterSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DEATHRETURNWITHCOUNTER_KEYS,
        ("op", "death_return_with_counter"),
        "death_return_with_counter",
    )
}

// 14. `create_token` (2143f413-7baa-4fd6-a7ca-32f52bfa553f, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub distinct_player_pair_version: i64,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub target: String,
}

pub fn parse_create_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATETOKEN_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

// 15. `activation.catalog.pinned.v1__214562b1` (214562b1-fdf0-4d5d-93f0-594b31b80bb3, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1214562b1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_214562b1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1214562b1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV1214562B1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__214562b1",
    )
}

// 16. `place_counters__2146fa14` (2146fa14-dc6a-4e13-bed0-dda235784ee6, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters2146fa14Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_2146fa14_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCounters2146fa14Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACECOUNTERS2146FA14_KEYS,
        ("op", "place_counters"),
        "place_counters__2146fa14",
    )
}

// 17. `move_public_zone_set` (2147101f-d24a-45bb-a141-b69ef7841f53, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVEPUBLICZONESET_KEYS,
        ("op", "move_public_zone_set"),
        "move_public_zone_set",
    )
}

// 18. `continuous.attached.fixed-characteristics.v1` (21486218-70ec-4c60-9844-8f7c80912333, `static:front:n1:role:1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUSATTACHEDFIXEDCHARACTERISTICSV1_KEYS,
        ("handler_id", "continuous.attached.fixed-characteristics.v1"),
        "continuous.attached.fixed-characteristics.v1",
    )
}

// 19. `manifest_card` (214cfbc8-369e-4035-9b65-80d0e0024889, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManifestCardSpec {
    pub mode: String,
    pub op: String,
    pub player: String,
}

pub fn parse_manifest_card_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ManifestCardSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MANIFESTCARD_KEYS,
        ("op", "manifest_card"),
        "manifest_card",
    )
}

// 20. `activation.catalog.pinned.v1__2158c73d` (2158c73d-421b-4c94-af06-dd89cb8d3126, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12158c73dSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_2158c73d_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV12158c73dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV12158C73D_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__2158c73d",
    )
}

// 21. `modify_stats_until_end_of_turn` (2158fb0d-c199-4cb1-848c-077113348980, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: Value,
    pub toughness: Value,
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFYSTATSUNTILENDOFTURN_KEYS,
        ("op", "modify_stats_until_end_of_turn"),
        "modify_stats_until_end_of_turn",
    )
}

// 22. `ability.activated.mana.fixed-output.v1__215fd0b4` (215fd0b4-5817-4335-a0ed-1694e44bde41, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1215fd0b4Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_215fd0b4_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1215fd0b4Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITYACTIVATEDMANAFIXEDOUTPUTV1215FD0B4_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1__215fd0b4",
    )
}

// 23. `damage_fixed_set` (2160aed4-5a7a-4eca-96b5-707204fa73bb, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub announced_allocation: bool,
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
        DAMAGEFIXEDSET_KEYS,
        ("op", "damage_fixed_set"),
        "damage_fixed_set",
    )
}

// 24. `bounce` (2167ac25-d042-4b48-b770-8b94acc1a965, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_bounce_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<BounceSpec> {
    parse_strict_typed(
        schema_version,
        value,
        BOUNCE_KEYS,
        ("op", "bounce"),
        "bounce",
    )
}

// 25. `exile_permanent` (21695c70-f746-4d77-b6d3-e2713a5c929e, `spell:front`)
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
        EXILEPERMANENT_KEYS,
        ("op", "exile_permanent"),
        "exile_permanent",
    )
}

// 26. `ability.static.enchant.v1` (2172b724-9004-488e-88d3-a5fc48c50e41, `static:front:n1`)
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
        ABILITYSTATICENCHANTV1_KEYS,
        ("handler_id", "ability.static.enchant.v1"),
        "ability.static.enchant.v1",
    )
}

// 27. `move_public_zone_set__217e76ca` (217e76ca-ea94-417c-b5b0-82e2302eeee8, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSet217e76caSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

pub fn parse_move_public_zone_set_217e76ca_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MovePublicZoneSet217e76caSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVEPUBLICZONESET217E76CA_KEYS,
        ("op", "move_public_zone_set"),
        "move_public_zone_set__217e76ca",
    )
}

// 28. `replacement.zone.entry-designation.v1` (2188c03f-11b6-4651-914a-b4fdd59127e3, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryDesignationV1Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_designation_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneEntryDesignationV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENTZONEENTRYDESIGNATIONV1_KEYS,
        ("handler_id", "replacement.zone.entry-designation.v1"),
        "replacement.zone.entry-designation.v1",
    )
}

// 29. `ability.static.exert-as-attacks.v1` (21932be9-cdfb-48d9-87c7-3d62eca98150, `static:front:n1`)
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
        ABILITYSTATICEXERTASATTACKSV1_KEYS,
        ("handler_id", "ability.static.exert-as-attacks.v1"),
        "ability.static.exert-as-attacks.v1",
    )
}

// 30. `apply_if_public_condition` (21989fad-9672-46d4-b7d5-101906e7aed2, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: Value,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<Value>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<Value>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLYIFPUBLICCONDITION_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition",
    )
}

// 31. `activation.catalog.pinned.v1__21a86dcd` (21a86dcd-03e3-409b-b214-5feed07db584, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV121a86dcdSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_21a86dcd_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV121a86dcdSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV121A86DCD_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__21a86dcd",
    )
}

// 32. `activation.catalog.pinned.v1__21ad7067` (21ad7067-3210-42d6-9009-0784b2834227, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV121ad7067Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_21ad7067_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV121ad7067Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV121AD7067_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__21ad7067",
    )
}

// 33. `ability.static.declaration-restriction.v1` (21b07ce7-b4f9-438c-8c09-e624557d62d2, `static:front:n1`)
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
        ABILITYSTATICDECLARATIONRESTRICTIONV1_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1",
    )
}

// 34. `activation.catalog.pinned.v1__21b41dd6` (21b41dd6-bff7-4e3d-aa28-551a30194225, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV121b41dd6Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_21b41dd6_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV121b41dd6Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV121B41DD6_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__21b41dd6",
    )
}

// 35. `damage` (21b8192e-46a2-4a6a-abd5-3a074efa30a9, `trigger:front:n1`)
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

// 36. `return_permanent_targets_to_owner_hand` (21c768fa-4f1a-4a1a-abb9-e69e17426233, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETURNPERMANENTTARGETSTOOWNERHAND_KEYS,
        ("op", "return_permanent_targets_to_owner_hand"),
        "return_permanent_targets_to_owner_hand",
    )
}

// 37. `activation.catalog.pinned.v1__21d269f2` (21d269f2-c11c-4094-b526-500f0785f483, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV121d269f2Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_21d269f2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV121d269f2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV121D269F2_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__21d269f2",
    )
}

// 38. `ability.static.declaration-restriction.v1__21d9ce2c` (21d9ce2c-eb6a-4f43-a79b-0b99b3dc4a00, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV121d9ce2cSpec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_21d9ce2c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV121d9ce2cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITYSTATICDECLARATIONRESTRICTIONV121D9CE2C_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1__21d9ce2c",
    )
}

// 39. `apply_source_characteristics_until_end_of_turn__21e90420` (21e90420-aedb-4a84-ba57-d5eae497b09b, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn21e90420Spec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_21e90420_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn21e90420Spec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLYSOURCECHARACTERISTICSUNTILENDOFTURN21E90420_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn__21e90420",
    )
}

// 40. `activation.catalog.pinned.v1__21f1c6d7` (21f1c6d7-8289-44b2-b88f-c09e202be200, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV121f1c6d7Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_21f1c6d7_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV121f1c6d7Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATIONCATALOGPINNEDV121F1C6D7_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__21f1c6d7",
    )
}

// 41. `ability.activated.cycling.v1` (21f507fd-6a26-455c-879a-f838e0aa2a43, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedCyclingV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_cycling_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedCyclingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITYACTIVATEDCYCLINGV1_KEYS,
        ("handler_id", "ability.activated.cycling.v1"),
        "ability.activated.cycling.v1",
    )
}

// 42. `draw` (21fa2442-6eac-4dce-a9cc-76f0053fdb8f, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: Value,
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

// 43. `casting.lifecycle.fixed-public.v1` (22113051-c971-4108-953b-95356d21323a, `static:front:n2`)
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
        CASTINGLIFECYCLEFIXEDPUBLICV1_KEYS,
        ("handler_id", "casting.lifecycle.fixed-public.v1"),
        "casting.lifecycle.fixed-public.v1",
    )
}

// 44. `create_token__221240c5` (221240c5-3c97-438c-b906-2508eacf190f, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken221240c5Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_221240c5_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateToken221240c5Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATETOKEN221240C5_KEYS,
        ("op", "create_token"),
        "create_token__221240c5",
    )
}

// 45. `modify_stats_until_end_of_turn__22196948` (22196948-9f30-4fcd-b43b-c7f81a0f4f36, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurn22196948Spec {
    pub card: String,
    pub op: String,
    pub power: String,
    pub toughness: i64,
}

pub fn parse_modify_stats_until_end_of_turn_22196948_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurn22196948Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFYSTATSUNTILENDOFTURN22196948_KEYS,
        ("op", "modify_stats_until_end_of_turn"),
        "modify_stats_until_end_of_turn__22196948",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2908Spec {
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    AbilityStaticFlashV1(AbilityStaticFlashV1Spec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    AbilityActivatedManaFixedOutputV1211814a5(AbilityActivatedManaFixedOutputV1211814a5Spec),
    Populate(PopulateSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    PlaceCounters(PlaceCountersSpec),
    PlaceCounters2130193c(PlaceCounters2130193cSpec),
    PutCardFromHand(PutCardFromHandSpec),
    DeathReturnWithCounter(DeathReturnWithCounterSpec),
    CreateToken(CreateTokenSpec),
    ActivationCatalogPinnedV1214562b1(ActivationCatalogPinnedV1214562b1Spec),
    PlaceCounters2146fa14(PlaceCounters2146fa14Spec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    ManifestCard(ManifestCardSpec),
    ActivationCatalogPinnedV12158c73d(ActivationCatalogPinnedV12158c73dSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    AbilityActivatedManaFixedOutputV1215fd0b4(AbilityActivatedManaFixedOutputV1215fd0b4Spec),
    DamageFixedSet(DamageFixedSetSpec),
    Bounce(BounceSpec),
    ExilePermanent(ExilePermanentSpec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    MovePublicZoneSet217e76ca(MovePublicZoneSet217e76caSpec),
    ReplacementZoneEntryDesignationV1(ReplacementZoneEntryDesignationV1Spec),
    AbilityStaticExertAsAttacksV1(AbilityStaticExertAsAttacksV1Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    ActivationCatalogPinnedV121a86dcd(ActivationCatalogPinnedV121a86dcdSpec),
    ActivationCatalogPinnedV121ad7067(ActivationCatalogPinnedV121ad7067Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ActivationCatalogPinnedV121b41dd6(ActivationCatalogPinnedV121b41dd6Spec),
    Damage(DamageSpec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    ActivationCatalogPinnedV121d269f2(ActivationCatalogPinnedV121d269f2Spec),
    AbilityStaticDeclarationRestrictionV121d9ce2c(AbilityStaticDeclarationRestrictionV121d9ce2cSpec),
    ApplySourceCharacteristicsUntilEndOfTurn21e90420(ApplySourceCharacteristicsUntilEndOfTurn21e90420Spec),
    ActivationCatalogPinnedV121f1c6d7(ActivationCatalogPinnedV121f1c6d7Spec),
    AbilityActivatedCyclingV1(AbilityActivatedCyclingV1Spec),
    Draw(DrawSpec),
    CastingLifecycleFixedPublicV1(CastingLifecycleFixedPublicV1Spec),
    CreateToken221240c5(CreateToken221240c5Spec),
    ModifyStatsUntilEndOfTurn22196948(ModifyStatsUntilEndOfTurn22196948Spec),
}

pub fn dispatch_w8_bulk_2_9_08(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2908Spec>> {
    require_schema_v6(schema_version, key)?;
    let parsed = match key {
        "ability.activated.mana.fixed-output.v1" => W8Bulk2908Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "ability.static.flash.v1" => W8Bulk2908Spec::AbilityStaticFlashV1(parse_ability_static_flash_v1_spec(schema_version, value)?),
        "ability.static.query-characteristic-modifier.v1" => W8Bulk2908Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v1_spec(schema_version, value)?),
        "continuous.ability.fixed-query-keyword-grant.v1" => W8Bulk2908Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2908Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__211814a5" => W8Bulk2908Spec::AbilityActivatedManaFixedOutputV1211814a5(parse_ability_activated_mana_fixed_output_v1_211814a5_spec(schema_version, value)?),
        "populate" => W8Bulk2908Spec::Populate(parse_populate_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2908Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "activation.catalog.pinned.v1" => W8Bulk2908Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?),
        "place_counters" => W8Bulk2908Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "place_counters__2130193c" => W8Bulk2908Spec::PlaceCounters2130193c(parse_place_counters_2130193c_spec(schema_version, value)?),
        "put_card_from_hand" => W8Bulk2908Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, value)?),
        "death_return_with_counter" => W8Bulk2908Spec::DeathReturnWithCounter(parse_death_return_with_counter_spec(schema_version, value)?),
        "create_token" => W8Bulk2908Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__214562b1" => W8Bulk2908Spec::ActivationCatalogPinnedV1214562b1(parse_activation_catalog_pinned_v1_214562b1_spec(schema_version, value)?),
        "place_counters__2146fa14" => W8Bulk2908Spec::PlaceCounters2146fa14(parse_place_counters_2146fa14_spec(schema_version, value)?),
        "move_public_zone_set" => W8Bulk2908Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, value)?),
        "continuous.attached.fixed-characteristics.v1" => W8Bulk2908Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, value)?),
        "manifest_card" => W8Bulk2908Spec::ManifestCard(parse_manifest_card_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__2158c73d" => W8Bulk2908Spec::ActivationCatalogPinnedV12158c73d(parse_activation_catalog_pinned_v1_2158c73d_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn" => W8Bulk2908Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__215fd0b4" => W8Bulk2908Spec::AbilityActivatedManaFixedOutputV1215fd0b4(parse_ability_activated_mana_fixed_output_v1_215fd0b4_spec(schema_version, value)?),
        "damage_fixed_set" => W8Bulk2908Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?),
        "bounce" => W8Bulk2908Spec::Bounce(parse_bounce_spec(schema_version, value)?),
        "exile_permanent" => W8Bulk2908Spec::ExilePermanent(parse_exile_permanent_spec(schema_version, value)?),
        "ability.static.enchant.v1" => W8Bulk2908Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, value)?),
        "move_public_zone_set__217e76ca" => W8Bulk2908Spec::MovePublicZoneSet217e76ca(parse_move_public_zone_set_217e76ca_spec(schema_version, value)?),
        "replacement.zone.entry-designation.v1" => W8Bulk2908Spec::ReplacementZoneEntryDesignationV1(parse_replacement_zone_entry_designation_v1_spec(schema_version, value)?),
        "ability.static.exert-as-attacks.v1" => W8Bulk2908Spec::AbilityStaticExertAsAttacksV1(parse_ability_static_exert_as_attacks_v1_spec(schema_version, value)?),
        "apply_if_public_condition" => W8Bulk2908Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__21a86dcd" => W8Bulk2908Spec::ActivationCatalogPinnedV121a86dcd(parse_activation_catalog_pinned_v1_21a86dcd_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__21ad7067" => W8Bulk2908Spec::ActivationCatalogPinnedV121ad7067(parse_activation_catalog_pinned_v1_21ad7067_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2908Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__21b41dd6" => W8Bulk2908Spec::ActivationCatalogPinnedV121b41dd6(parse_activation_catalog_pinned_v1_21b41dd6_spec(schema_version, value)?),
        "damage" => W8Bulk2908Spec::Damage(parse_damage_spec(schema_version, value)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2908Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__21d269f2" => W8Bulk2908Spec::ActivationCatalogPinnedV121d269f2(parse_activation_catalog_pinned_v1_21d269f2_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1__21d9ce2c" => W8Bulk2908Spec::AbilityStaticDeclarationRestrictionV121d9ce2c(parse_ability_static_declaration_restriction_v1_21d9ce2c_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__21e90420" => W8Bulk2908Spec::ApplySourceCharacteristicsUntilEndOfTurn21e90420(parse_apply_source_characteristics_until_end_of_turn_21e90420_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__21f1c6d7" => W8Bulk2908Spec::ActivationCatalogPinnedV121f1c6d7(parse_activation_catalog_pinned_v1_21f1c6d7_spec(schema_version, value)?),
        "ability.activated.cycling.v1" => W8Bulk2908Spec::AbilityActivatedCyclingV1(parse_ability_activated_cycling_v1_spec(schema_version, value)?),
        "draw" => W8Bulk2908Spec::Draw(parse_draw_spec(schema_version, value)?),
        "casting.lifecycle.fixed-public.v1" => W8Bulk2908Spec::CastingLifecycleFixedPublicV1(parse_casting_lifecycle_fixed_public_v1_spec(schema_version, value)?),
        "create_token__221240c5" => W8Bulk2908Spec::CreateToken221240c5(parse_create_token_221240c5_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn__22196948" => W8Bulk2908Spec::ModifyStatsUntilEndOfTurn22196948(parse_modify_stats_until_end_of_turn_22196948_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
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
        let payload = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_08(0, "ability.activated.mana.fixed-output.v1", &payload).is_err());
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
        let mut payload = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_08(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"event": "cast.permission", "handler_id": "ability.static.flash.v1", "permission": {"schema_version": 1, "scope": "this_face", "timing": "instant"}, "schema_version": 1}"##);
        let spec = parse_ability_static_flash_v1_spec(6, &p).expect("ability.static.flash.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.static.flash.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityStaticFlashV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_characteristic_modifier", "value": {"add_abilities": [], "calculation": "per_matching_object", "controller_turn_only": true, "minimum_count": 4, "power": 1, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["mountain"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2, "toughness": 0}}, "handler_id": "ability.static.query-characteristic-modifier.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_characteristic_modifier_v1_spec(6, &p).expect("ability.static.query-characteristic-modifier.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.static.query-characteristic-modifier.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityStaticQueryCharacteristicModifierV1(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": true, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"counter_name": "+1/+1", "entered_this_turn": false, "minimum_counter_count": 1, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-keyword-grant.v1", "modifier": {"add_abilities": ["Deathtouch"]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &p).expect("continuous.ability.fixed-query-keyword-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "continuous.ability.fixed-query-keyword-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ContinuousAbilityFixedQueryKeywordGrantV1(spec));
        let p = sample_payload(r##"{"gy_free_spell_cast_exile_x_payment_version": 1, "op": "offer_optional_mana_payment", "player": "$controller", "reflexive_program": {"effects": [{"card": "$target.0", "exile_on_graveyard": true, "gy_free_spell_cast_exile": {"bound_kind": "exact_paid_x", "owner_relation": "any", "subtype": null, "targeted": true, "types_any": ["instant", "sorcery"]}, "gy_free_spell_cast_exile_version": 1, "op": "cast_gy_free_spell_exile", "player": "$controller"}], "kind": "reflexive_trigger_program", "mechanic_ids": ["cr-115-targets", "cr-608-resolving-spells-and-abilities", "cr-614-replacement-effects", "gy-free-spell-cast-exile"], "schema_version": 2, "target_schema": {"categories": ["card"], "count": 1, "mana_value_eq": "$context.paid_x", "owner_relation": "any", "types_any": ["instant", "sorcery"], "zones": ["graveyard"]}}, "schema_version": 4}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}{C}. Spend this mana only to cast artifact spells or activate abilities of artifacts.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 2, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}{C}. Spend this mana only to cast artifact spells or activate abilities of artifacts.", "sacrifice_source": false, "spend_restriction": "artifact_spell_or_ability", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_211814a5_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__211814a5");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.activated.mana.fixed-output.v1__211814a5", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityActivatedManaFixedOutputV1211814a5(spec));
        let p = sample_payload(r##"{"op": "populate"}"##);
        let spec = parse_populate_spec(6, &p).expect("populate");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "populate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::Populate(spec));
        let p = sample_payload(r##"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": ["Lifelink"], "op": "apply_source_characteristics_until_end_of_turn", "power": 2, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": 0}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "2121bcb4-f5fe-447f-9112-c7e5b5c45baf:ability:ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}, Sacrifice another creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Dina gets +X/+0 until end of turn, where X is the sacrificed creature's power.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}, Sacrifice another creature: Dina gets +X/+0 until end of turn, where X is the sacrificed creature's power.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$event.counter_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_2130193c_spec(6, &p).expect("place_counters__2130193c");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "place_counters__2130193c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::PlaceCounters2130193c(spec));
        let p = sample_payload(r##"{"op": "put_card_from_hand", "player": "$controller", "query": {"kind": "permanent_subtype_hand_query", "schema_version": 1, "subtype": "goblin"}, "tapped": false}"##);
        let spec = parse_put_card_from_hand_spec(6, &p).expect("put_card_from_hand");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "put_card_from_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::PutCardFromHand(spec));
        let p = sample_payload(r##"{"card": "$source", "departure_counters": "$context.death_return_counter_snapshot", "entry_counter": "-1/-1", "expected_zone_change_counter": "$context.card_zone_change_counter", "op": "death_return_with_counter", "player": "$controller", "prohibited_counter": "-1/-1", "rule_id": "702.79a", "source": "$stack"}"##);
        let spec = parse_death_return_with_counter_spec(6, &p).expect("death_return_with_counter");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "death_return_with_counter", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::DeathReturnWithCounter(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["W", "B"], "keywords": ["Flying"], "literal_token_name_version": 1, "power": "2", "toughness": "1", "type_line": "Token Creature — Inkling"}, "distinct_player_pair_version": 1, "name": "Inkling Token", "op": "create_token", "quantity": 1, "target": "$target.0"}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::CreateToken(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "214562b1-fdf0-4d5d-93f0-594b31b80bb3:ability:ab1", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "tap", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": "$source", "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": ["rogue"], "supertypes_all": [], "tapped": false, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Tap another untapped Rogue you control", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature gains deathtouch until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Tap another untapped Rogue you control: This creature gains deathtouch until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_214562b1_spec(6, &p).expect("activation.catalog.pinned.v1__214562b1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__214562b1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV1214562b1(spec));
        let p = sample_payload(r##"{"amount": 2, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_2146fa14_spec(6, &p).expect("place_counters__2146fa14");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "place_counters__2146fa14", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::PlaceCounters2146fa14(spec));
        let p = sample_payload(r##"{"op": "move_public_zone_set", "set": {"battlefield_controller": "actor", "battlefield_tapped": false, "destination": "battlefield", "exclude_source": false, "origin": "graveyard", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["creature"], "zones": ["graveyard"]}, "relation_axis": "owner", "schema_version": 19, "seat_relation": "opponents", "target_refs": "$targets", "target_seat": null}, "source": "$source"}"##);
        let spec = parse_move_public_zone_set_spec(6, &p).expect("move_public_zone_set");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "move_public_zone_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::MovePublicZoneSet(spec));
        let p = sample_payload(r##"{"condition": {"relation": "source_attached_object", "types_all": ["creature"]}, "event": "characteristics.evaluate", "handler_id": "continuous.attached.fixed-characteristics.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n1:granted:token:2", "event": "creature.attacks", "label": "Whenever this creature attacks, scry 1.", "schema_version": 1, "semantic_key": "21486218-70ec-4c60-9844-8f7c80912333:trigger:front:n1:granted:token:2"}}, {"kind": "static_component", "value": {"schema_version": 1, "semantic_key": "21486218-70ec-4c60-9844-8f7c80912333:trigger:front:n1:granted:token:2"}}], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 1, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 1, "type_operations": []}, "schema_version": 1}"##);
        let spec = parse_continuous_attached_fixed_characteristics_v1_spec(6, &p).expect("continuous.attached.fixed-characteristics.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "continuous.attached.fixed-characteristics.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ContinuousAttachedFixedCharacteristicsV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"mode": "top", "op": "manifest_card", "player": "$controller"}"##);
        let spec = parse_manifest_card_spec(6, &p).expect("manifest_card");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "manifest_card", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ManifestCard(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": "exhaust_once", "builtin_semantic_key": "2158c73d-421b-4c94-af06-dd89cb8d3126:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Put a +1/+1 counter on Jeong Jeong. When you next cast a Lesson spell this turn, copy it and you may choose new targets for the copy.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Exhaust — {3}: Put a +1/+1 counter on Jeong Jeong. When you next cast a Lesson spell this turn, copy it and you may choose new targets for the copy.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_2158c73d_spec(6, &p).expect("activation.catalog.pinned.v1__2158c73d");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__2158c73d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV12158c73d(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": {"binding_id": "front:front:n1:scalar:x:99cd3ea29a58fc61e6968852", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "toughness": {"binding_id": "front:front:n1:scalar:x:99cd3ea29a58fc61e6968852", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}{U}. Spend this mana only to activate abilities.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 1, "W": 0}}], "oracle_line": "{T}: Add {C}{U}. Spend this mana only to activate abilities.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|ability.any=*", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_215fd0b4_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__215fd0b4");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.activated.mana.fixed-output.v1__215fd0b4", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityActivatedManaFixedOutputV1215fd0b4(spec));
        let p = sample_payload(r##"{"amount": 5, "announced_allocation": true, "op": "damage_fixed_set", "source": "$source"}"##);
        let spec = parse_damage_fixed_set_spec(6, &p).expect("damage_fixed_set");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "damage_fixed_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::DamageFixedSet(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "bounce"}"##);
        let spec = parse_bounce_spec(6, &p).expect("bounce");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "bounce", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::Bounce(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "exile_permanent"}"##);
        let spec = parse_exile_permanent_spec(6, &p).expect("exile_permanent");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "exile_permanent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ExilePermanent(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_spec(6, &p).expect("ability.static.enchant.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.static.enchant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityStaticEnchantV1(spec));
        let p = sample_payload(r##"{"op": "move_public_zone_set", "set": {"battlefield_controller": "owner", "battlefield_tapped": false, "destination": "battlefield", "exclude_source": false, "origin": "graveyard", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"], "zones": ["graveyard"]}, "relation_axis": "owner", "schema_version": 3, "seat_relation": "actor", "target_seat": null}, "source": "$source"}"##);
        let spec = parse_move_public_zone_set_217e76ca_spec(6, &p).expect("move_public_zone_set__217e76ca");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "move_public_zone_set__217e76ca", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::MovePublicZoneSet217e76ca(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"designation": "creature_type", "event": "zone.change", "handler_id": "replacement.zone.entry-designation.v1", "schema_version": 1}"##);
        let spec = parse_replacement_zone_entry_designation_v1_spec(6, &p).expect("replacement.zone.entry-designation.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "replacement.zone.entry-designation.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ReplacementZoneEntryDesignationV1(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "fragment": {"kind": "exert_as_attacks", "value": {"result_semantic_key": "21932be9-cdfb-48d9-87c7-3d62eca98150:trigger:front:n1", "schema_version": 1}}, "handler_id": "ability.static.exert-as-attacks.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_exert_as_attacks_v1_spec(6, &p).expect("ability.static.exert-as-attacks.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.static.exert-as-attacks.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityStaticExertAsAttacksV1(spec));
        let p = sample_payload(r##"{"cast_fact": "$context.kicked", "condition": {"kind": "kicked_cast", "schema_version": 1}, "effects": [{"card": "$target.0", "destination": "library", "op": "move", "position": "bottom"}], "mechanic_ids": ["fixed-owner-zone-move", "fixed-public-zone-move", "cr-115-targets"], "op": "apply_if_public_condition", "otherwise_effects": [{"card": "$target.0", "op": "bounce"}], "otherwise_mechanic_ids": ["return-to-owner-hand", "cr-115-targets"], "player": "$controller", "prefix_mechanic_ids": [], "schema_version": 5}"##);
        let spec = parse_apply_if_public_condition_spec(6, &p).expect("apply_if_public_condition");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "apply_if_public_condition", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ApplyIfPublicCondition(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "21a86dcd-03e3-409b-b214-5feed07db584:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{W}, Discard this card", "crew_threshold": null, "discard_source": true, "dynamic_mana_output": null, "effect_text": "Venture into the dungeon and you gain 3 life.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{W}, Discard this card: Venture into the dungeon and you gain 3 life.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["hand"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_21a86dcd_spec(6, &p).expect("activation.catalog.pinned.v1__21a86dcd");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__21a86dcd", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV121a86dcd(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "21ad7067-3210-42d6-9009-0784b2834227:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target player gains control of target artifact, creature, or land you control.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Target player gains control of target artifact, creature, or land you control.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"groups": [{"categories": ["player"], "count": 1, "id": "recipient", "player_relation": "any", "zones": ["player"]}, {"categories": ["permanent"], "controller_relation": "you", "count": 1, "id": "permanent", "types_any": ["artifact", "creature", "land"], "zones": ["battlefield"]}]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_21ad7067_spec(6, &p).expect("activation.catalog.pinned.v1__21ad7067");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__21ad7067", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV121ad7067(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"compare_player": null, "exclude_source": false, "kind": "battlefield_count", "maximum": null, "minimum": 1, "player": "defending_player", "predicates_any": [{"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": ["Island"], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}]}, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-defending-player-battlefield-attack-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [{"card_type": null, "kind": "controllers_upkeep", "minimum": null}], "activation_limit": "once_per_turn", "builtin_semantic_key": "21b41dd6-bff7-4e3d-aa28-551a30194225:ability:ab3", "choices": [{"another": false, "card_type": null, "count": 2, "kind": "tap", "predicate": {"colors_all": [], "colors_any": ["U", "W"], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": false, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Tap two untapped white and/or blue creatures you control, Reveal this card from your hand", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Draw a card.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "forecast": true, "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Forecast — Tap two untapped white and/or blue creatures you control, Reveal this card from your hand: Draw a card.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["hand"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_21b41dd6_spec(6, &p).expect("activation.catalog.pinned.v1__21b41dd6");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__21b41dd6", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV121b41dd6(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "damage", "source": "$source", "target": "$context.player"}"##);
        let spec = parse_damage_spec(6, &p).expect("damage");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::Damage(spec));
        let p = sample_payload(r##"{"cards": "$targets", "maximum_targets": 1, "op": "return_permanent_targets_to_owner_hand"}"##);
        let spec = parse_return_permanent_targets_to_owner_hand_spec(6, &p).expect("return_permanent_targets_to_owner_hand");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "return_permanent_targets_to_owner_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ReturnPermanentTargetsToOwnerHand(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "21d269f2-c11c-4094-b526-500f0785f483:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Regenerate target artifact creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{3}, {T}: Regenerate target artifact creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_all": ["artifact", "creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_21d269f2_spec(6, &p).expect("activation.catalog.pinned.v1__21d269f2");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__21d269f2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV121d269f2(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"compare_player": null, "exclude_source": false, "kind": "battlefield_count", "maximum": null, "minimum": 1, "player": "defending_player", "predicates_any": [{"additional_stats": [], "colors_any": ["U"], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}]}, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-defending-player-battlefield-attack-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_21d9ce2c_spec(6, &p).expect("ability.static.declaration-restriction.v1__21d9ce2c");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.static.declaration-restriction.v1__21d9ce2c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityStaticDeclarationRestrictionV121d9ce2c(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 3, "base_toughness": 2, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Phyrexian", "Imp"], "keywords": ["Flying"], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_21e90420_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn__21e90420");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "apply_source_characteristics_until_end_of_turn__21e90420", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ApplySourceCharacteristicsUntilEndOfTurn21e90420(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "21f1c6d7-8289-44b2-b88f-c09e202be200:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{G}, Remove a +1/+1 counter from this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target player searches their library for a basic land card, puts it onto the battlefield tapped, then shuffles.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{G}, Remove a +1/+1 counter from this creature: Target player searches their library for a basic land card, puts it onto the battlefield tapped, then shuffles.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "source_counter_removal_cost": {"amount": 1, "counter_name": "+1/+1", "schema_version": 1}, "tap_source": false, "target_schema": {"categories": ["player"], "count": 1, "player_relation": "any", "zones": ["player"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_21f1c6d7_spec(6, &p).expect("activation.catalog.pinned.v1__21f1c6d7");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "activation.catalog.pinned.v1__21f1c6d7", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ActivationCatalogPinnedV121f1c6d7(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{2}{B}", "line_index": 1, "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "oracle_line": "Cycling {2}{B} ({2}{B}, Discard this card: Draw a card.)"}, "event": "activate", "handler_id": "ability.activated.cycling.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_cycling_v1_spec(6, &p).expect("ability.activated.cycling.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "ability.activated.cycling.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::AbilityActivatedCyclingV1(spec));
        let p = sample_payload(r##"{"count": {"divisor": 2, "kind": "half_quantity", "rounding": "up", "schema_version": 1}, "op": "draw", "player": "$target.0", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::Draw(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.lifecycle.fixed-public.v1", "lifecycle": {"ability_id": "ab2", "cost_text": "{R}{R}", "counter_count": null, "exile_count": 8, "kind": "escape", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 2, "U": 0, "W": 0}, "oracle_line": "Escape—{R}{R}, Exile eight other cards from your graveyard. (You may cast this card from your graveyard for its escape cost.)", "schema_version": 3}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_lifecycle_fixed_public_v1_spec(6, &p).expect("casting.lifecycle.fixed-public.v1");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "casting.lifecycle.fixed-public.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::CastingLifecycleFixedPublicV1(spec));
        let p = sample_payload(r##"{"characteristics": {"activated_ability_profile": "two_sac_draw_card_v1", "display_text": "{2}, Sacrifice this token: Draw a card.", "literal_token_name_version": 1, "type_line": "Token Artifact — Clue"}, "controller": "$controller", "name": "Clue Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_221240c5_spec(6, &p).expect("create_token__221240c5");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "create_token__221240c5", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::CreateToken221240c5(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": "$x", "toughness": 0}"##);
        let spec = parse_modify_stats_until_end_of_turn_22196948_spec(6, &p).expect("modify_stats_until_end_of_turn__22196948");
        let dispatched = dispatch_w8_bulk_2_9_08(6, "modify_stats_until_end_of_turn__22196948", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2908Spec::ModifyStatsUntilEndOfTurn22196948(spec));
    }

}
