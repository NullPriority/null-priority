//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 09)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `4` or `5`, slice `[45:90]`,
//! mined from `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_08_bulk_2_9_09.json`).
//!
//! Covered families (45 total):
//!  1. `activation.catalog.pinned.v1` (41074ef0-8686-41b5-9b99-7103192da915) -> `ActivationCatalogPinnedV1Spec`
//!  2. `offer_optional_effect` (41087db6-34c4-4e2b-9f54-5e4488ca9c0b) -> `OfferOptionalEffectSpec`
//!  3. `activation.catalog.pinned.v1` (411137a5-7054-42bc-a731-88a15e5e6b9d) -> `ActivationCatalogPinnedV1Fam411137Spec`
//!  4. `continuous.characteristics.graveyard-public-state.v1` (411484ac-a87d-49e8-a7ef-0cd055a872b6) -> `ContinuousCharacteristicsGraveyardPublicStateV1Spec`
//!  5. `activation.catalog.pinned.v1` (411c3636-a5b3-42fa-8020-ceacf581a4f3) -> `ActivationCatalogPinnedV1Fam411c36Spec`
//!  6. `offer_optional_mana_payment` (411cf990-972c-4ee3-9ae4-98602f269407) -> `OfferOptionalManaPaymentSpec`
//!  7. `place_counters_on_targets` (4121b7d9-5fbe-40e2-a2a6-d7633f423b5f) -> `PlaceCountersOnTargetsSpec`
//!  8. `populate` (41236699-13c5-4d51-9265-2d24303bcc95) -> `PopulateSpec`
//!  9. `activation.catalog.pinned.v1` (4126bab7-6a2a-43b2-ba65-77299f9bb8cf) -> `ActivationCatalogPinnedV1Fam4126baSpec`
//! 10. `place_counters` (412eb5ec-bf13-45fb-94b3-c41e62b19d1d) -> `PlaceCountersSpec`
//! 11. `activation.catalog.pinned.v1` (412f57e8-76af-4636-bab0-e0940300ee2e) -> `ActivationCatalogPinnedV1Fam412f57Spec`
//! 12. `reveal_hand_draw_per_match` (4135131d-4653-4767-ad1d-68c9bf393c3a) -> `RevealHandDrawPerMatchSpec`
//! 13. `damage` (41353001-eba4-45b5-8dd2-09d49b63b6b1) -> `DamageSpec`
//! 14. `exile_permanent` (4137a22c-f793-4e27-a9b2-72740a6e2121) -> `ExilePermanentSpec`
//! 15. `activation.catalog.pinned.v1` (413bc18b-1579-41b5-a778-3a29def52bb0) -> `ActivationCatalogPinnedV1Fam413bc1Spec`
//! 16. `ability.activated.mana.fixed-output.v1` (41459587-7509-404e-bd7d-fb8831dee789) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 17. `activation.catalog.pinned.v1` (414f1c42-6b0e-49ce-8b44-17a75b996b68) -> `ActivationCatalogPinnedV1Fam414f1cSpec`
//! 18. `look_top_shared_type_reveal` (41618227-a1c9-41e2-b567-7dfb493974c4) -> `LookTopSharedTypeRevealSpec`
//! 19. `damage` (41699d92-c209-4fcb-bbd6-685b3437d0c2) -> `DamageFam41699dSpec`
//! 20. `place_counters` (416de3dd-c15d-4596-9386-5cac53302724) -> `PlaceCountersFam416de3Spec`
//! 21. `activation.catalog.pinned.v1` (416f49e2-feb1-43e7-befc-b0e02181b202) -> `ActivationCatalogPinnedV1Fam416f49Spec`
//! 22. `offer_optional_mana_payment` (4178ae56-2449-4617-aff8-f59d8fb96c66) -> `OfferOptionalManaPaymentFam4178aeSpec`
//! 23. `choose_cards_apnap` (41820f91-27cf-41c0-bb5e-9adf6845a6a4) -> `ChooseCardsApnapSpec`
//! 24. `modify_stats_until_end_of_turn` (418bc6c8-972b-4f07-aac0-8d003b9c1b17) -> `ModifyStatsUntilEndOfTurnSpec`
//! 25. `p2_b2_16_river_song_spoilers` (418ecbb7-b809-4639-a531-070b58b5b85e) -> `P2B216RiverSongSpoilersSpec`
//! 26. `activation.catalog.pinned.v1` (419a8ab2-cff6-4811-a559-8791c9bb3d8e) -> `ActivationCatalogPinnedV1Fam419a8aSpec`
//! 27. `etb_hand_exile_until_ltb` (419b5b4f-cac7-44bf-b1e2-655b5a5d37b1) -> `EtbHandExileUntilLtbSpec`
//! 28. `activation.catalog.pinned.v1` (41b0f347-1398-4778-bf3f-4007d8a77162) -> `ActivationCatalogPinnedV1Fam41b0f3Spec`
//! 29. `place_counters` (41b2876f-0217-4552-9fad-f12f1824d06f) -> `PlaceCountersFam41b287Spec`
//! 30. `offer_optional_effect` (41c765a4-a9c9-4169-a9f1-74ededeb793c) -> `OfferOptionalEffectFam41c765Spec`
//! 31. `adjust_time_counters` (41ccd197-aaec-45cb-9e8f-919c0fb54bb0) -> `AdjustTimeCountersSpec`
//! 32. `damage` (41d116d7-3b1e-4777-b3c0-54f8ca6b2785) -> `DamageFam41d116Spec`
//! 33. `destroy` (41d16975-d6c0-4343-bea2-4f360ead9a1c) -> `DestroySpec`
//! 34. `ability.static.partner-with.v1` (41d6cce0-b852-4d0e-aee2-081df13dd9b8) -> `AbilityStaticPartnerWithV1Spec`
//! 35. `replacement.zone.self-entry-counter.v1` (41dd7ec7-a238-4723-a244-9a112d4fbfd2) -> `ReplacementZoneSelfEntryCounterV1Spec`
//! 36. `activation.catalog.pinned.v1` (41e03224-bcdd-4127-a19a-fe66196339b9) -> `ActivationCatalogPinnedV1Fam41e032Spec`
//! 37. `create_token` (41e2790d-49f5-4e98-b8d9-04179f47f13a) -> `CreateTokenSpec`
//! 38. `hand_library_redraw` (41e4ba67-d038-4d0a-b740-709cb2350192) -> `HandLibraryRedrawSpec`
//! 39. `replacement.zone.self-entry-counter.v1` (41ee78ce-a5ef-4f88-b479-2eb6651123f7) -> `ReplacementZoneSelfEntryCounterV1Fam41ee78Spec`
//! 40. `create_token` (41f53bb5-8a62-4e6b-b9c3-5aa530a036bc) -> `CreateTokenFam41f53bSpec`
//! 41. `ability.activated.typecycling.v1` (41f6d6d9-3fe5-44b0-904d-1cb90d36f2b6) -> `AbilityActivatedTypecyclingV1Spec`
//! 42. `casting.multikicker.fixed-mana.v1` (41fb2b0e-d0a0-4e47-a6f3-fc9860ade65a) -> `CastingMultikickerFixedManaV1Spec`
//! 43. `ability.activated.mana.fixed-output.v1` (41fbf835-baee-4530-9155-e2c1b9045567) -> `AbilityActivatedManaFixedOutputV1Fam41fbf8Spec`
//! 44. `ability.activated.mana.fixed-output.v1` (420290d9-7bb9-4e5a-82ec-c777152ccc72) -> `AbilityActivatedManaFixedOutputV1Fam420290Spec`
//! 45. `draw` (42081a57-b521-45c2-928d-0a0a4641818d) -> `DrawSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_09;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_09::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_09::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.graveyard-public-state.v1" => super::w8_bulk_2_9_09::parse_continuous_characteristics_graveyard_public_state_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_09::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets" => super::w8_bulk_2_9_09::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "populate" => super::w8_bulk_2_9_09::parse_populate_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_09::parse_place_counters_spec(ctx.schema_version, node)
//!      - "reveal_hand_draw_per_match" => super::w8_bulk_2_9_09::parse_reveal_hand_draw_per_match_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_09::parse_damage_spec(ctx.schema_version, node)
//!      - "exile_permanent" => super::w8_bulk_2_9_09::parse_exile_permanent_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_09::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "look_top_shared_type_reveal" => super::w8_bulk_2_9_09::parse_look_top_shared_type_reveal_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_09::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_09::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "p2_b2_16_river_song_spoilers" => super::w8_bulk_2_9_09::parse_p2_b2_16_river_song_spoilers_spec(ctx.schema_version, node)
//!      - "etb_hand_exile_until_ltb" => super::w8_bulk_2_9_09::parse_etb_hand_exile_until_ltb_spec(ctx.schema_version, node)
//!      - "adjust_time_counters" => super::w8_bulk_2_9_09::parse_adjust_time_counters_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_09::parse_destroy_spec(ctx.schema_version, node)
//!      - "ability.static.partner-with.v1" => super::w8_bulk_2_9_09::parse_ability_static_partner_with_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.self-entry-counter.v1" => super::w8_bulk_2_9_09::parse_replacement_zone_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_09::parse_create_token_spec(ctx.schema_version, node)
//!      - "hand_library_redraw" => super::w8_bulk_2_9_09::parse_hand_library_redraw_spec(ctx.schema_version, node)
//!      - "ability.activated.typecycling.v1" => super::w8_bulk_2_9_09::parse_ability_activated_typecycling_v1_spec(ctx.schema_version, node)
//!      - "casting.multikicker.fixed-mana.v1" => super::w8_bulk_2_9_09::parse_casting_multikicker_fixed_mana_v1_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_09::parse_draw_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_09_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_09_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_09_SCHEMA_VERSION}, got {schema_version}"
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
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_411137_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_GRAVEYARD_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const ACTIVATION_CATALOG_PINNED_V1_411C36_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["cost", "effects", "op", "player"];
const PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const POPULATE_KEYS: &[&str] = &["op"];
const ACTIVATION_CATALOG_PINNED_V1_4126BA_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const ACTIVATION_CATALOG_PINNED_V1_412F57_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REVEAL_HAND_DRAW_PER_MATCH_KEYS: &[&str] = &["op", "reveal_hand_draw_per_match", "reveal_hand_draw_per_match_version", "target"];
const DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const EXILE_PERMANENT_KEYS: &[&str] = &["card", "op"];
const ACTIVATION_CATALOG_PINNED_V1_413BC1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_414F1C_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const LOOK_TOP_SHARED_TYPE_REVEAL_KEYS: &[&str] = &["op", "player", "result"];
const DAMAGE_41699D_KEYS: &[&str] = &["amount", "op", "source", "target"];
const PLACE_COUNTERS_416DE3_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const ACTIVATION_CATALOG_PINNED_V1_416F49_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_4178AE_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const P2_B2_16_RIVER_SONG_SPOILERS_KEYS: &[&str] = &["counter", "events", "op", "p2_b2_16_version"];
const ACTIVATION_CATALOG_PINNED_V1_419A8A_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ETB_HAND_EXILE_UNTIL_LTB_KEYS: &[&str] = &["etb_hand_exile_until_ltb", "etb_hand_exile_until_ltb_version", "op", "target"];
const ACTIVATION_CATALOG_PINNED_V1_41B0F3_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PLACE_COUNTERS_41B287_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const OFFER_OPTIONAL_EFFECT_41C765_KEYS: &[&str] = &["effects", "op", "player"];
const ADJUST_TIME_COUNTERS_KEYS: &[&str] = &["amount", "direction", "op", "schema_version", "scope", "source"];
const DAMAGE_41D116_KEYS: &[&str] = &["amount", "op", "source", "target"];
const DESTROY_KEYS: &[&str] = &["card", "followup", "op"];
const ABILITY_STATIC_PARTNER_WITH_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_41E032_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const HAND_LIBRARY_REDRAW_KEYS: &[&str] = &["actor", "op", "player", "redraw"];
const REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_41EE78_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const CREATE_TOKEN_41F53B_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const ABILITY_ACTIVATED_TYPECYCLING_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CASTING_MULTIKICKER_FIXED_MANA_V1_KEYS: &[&str] = &["event", "handler_id", "multikicker", "requires_complete_card_program", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_41FBF8_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_420290_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `activation.catalog.pinned.v1` (41074ef0-8686-41b5-9b99-7103192da915, `ability:catalog:front:ab2`)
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

//  2. `offer_optional_effect` (41087db6-34c4-4e2b-9f54-5e4488ca9c0b, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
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

//  3. `activation.catalog.pinned.v1` (411137a5-7054-42bc-a731-88a15e5e6b9d, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam411137Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_411137_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam411137Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_411137_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

//  4. `continuous.characteristics.graveyard-public-state.v1` (411484ac-a87d-49e8-a7ef-0cd055a872b6, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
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
        "continuous.characteristics.graveyard-public-state.v1",
    )
}

//  5. `activation.catalog.pinned.v1` (411c3636-a5b3-42fa-8020-ceacf581a4f3, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam411c36Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_411c36_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam411c36Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_411C36_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

//  6. `offer_optional_mana_payment` (411cf990-972c-4ee3-9ae4-98602f269407, `trigger:front:n1`)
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

//  7. `place_counters_on_targets` (4121b7d9-5fbe-40e2-a2a6-d7633f423b5f, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_on_targets_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_ON_TARGETS_KEYS,
        ("op", "place_counters_on_targets"),
        "place_counters_on_targets",
    )
}

//  8. `populate` (41236699-13c5-4d51-9265-2d24303bcc95, `spell:front`)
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

//  9. `activation.catalog.pinned.v1` (4126bab7-6a2a-43b2-ba65-77299f9bb8cf, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam4126baSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_4126ba_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam4126baSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_4126BA_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 10. `place_counters` (412eb5ec-bf13-45fb-94b3-c41e62b19d1d, `static:front:n1`)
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

// 11. `activation.catalog.pinned.v1` (412f57e8-76af-4636-bab0-e0940300ee2e, `ability:catalog:front:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam412f57Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_412f57_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam412f57Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_412F57_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 12. `reveal_hand_draw_per_match` (4135131d-4653-4767-ad1d-68c9bf393c3a, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealHandDrawPerMatchSpec {
    pub op: String,
    pub reveal_hand_draw_per_match: Value,
    pub reveal_hand_draw_per_match_version: i64,
    pub target: String,
}

pub fn parse_reveal_hand_draw_per_match_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealHandDrawPerMatchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REVEAL_HAND_DRAW_PER_MATCH_KEYS,
        ("op", "reveal_hand_draw_per_match"),
        "reveal_hand_draw_per_match",
    )
}

// 13. `damage` (41353001-eba4-45b5-8dd2-09d49b63b6b1, `trigger:front:n1`)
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

// 14. `exile_permanent` (4137a22c-f793-4e27-a9b2-72740a6e2121, `spell:front`)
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

// 15. `activation.catalog.pinned.v1` (413bc18b-1579-41b5-a778-3a29def52bb0, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam413bc1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_413bc1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam413bc1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_413BC1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 16. `ability.activated.mana.fixed-output.v1` (41459587-7509-404e-bd7d-fb8831dee789, `ability:ab1`)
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

// 17. `activation.catalog.pinned.v1` (414f1c42-6b0e-49ce-8b44-17a75b996b68, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam414f1cSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_414f1c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam414f1cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_414F1C_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 18. `look_top_shared_type_reveal` (41618227-a1c9-41e2-b567-7dfb493974c4, `trigger:front:n1`)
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

// 19. `damage` (41699d92-c209-4fcb-bbd6-685b3437d0c2, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFam41699dSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_41699d_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFam41699dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_41699D_KEYS,
        ("op", "damage"),
        "damage",
    )
}

// 20. `place_counters` (416de3dd-c15d-4596-9386-5cac53302724, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersFam416de3Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_416de3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersFam416de3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_416DE3_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 21. `activation.catalog.pinned.v1` (416f49e2-feb1-43e7-befc-b0e02181b202, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam416f49Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_416f49_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam416f49Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_416F49_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 22. `offer_optional_mana_payment` (4178ae56-2449-4617-aff8-f59d8fb96c66, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentFam4178aeSpec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_offer_optional_mana_payment_4178ae_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentFam4178aeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_4178AE_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment",
    )
}

// 23. `choose_cards_apnap` (41820f91-27cf-41c0-bb5e-9adf6845a6a4, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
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

// 24. `modify_stats_until_end_of_turn` (418bc6c8-972b-4f07-aac0-8d003b9c1b17, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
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

// 25. `p2_b2_16_river_song_spoilers` (418ecbb7-b809-4639-a531-070b58b5b85e, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B216RiverSongSpoilersSpec {
    pub counter: String,
    pub events: Value,
    pub op: String,
    pub p2_b2_16_version: i64,
}

pub fn parse_p2_b2_16_river_song_spoilers_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2B216RiverSongSpoilersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        P2_B2_16_RIVER_SONG_SPOILERS_KEYS,
        ("op", "p2_b2_16_river_song_spoilers"),
        "p2_b2_16_river_song_spoilers",
    )
}

// 26. `activation.catalog.pinned.v1` (419a8ab2-cff6-4811-a559-8791c9bb3d8e, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam419a8aSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_419a8a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam419a8aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_419A8A_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 27. `etb_hand_exile_until_ltb` (419b5b4f-cac7-44bf-b1e2-655b5a5d37b1, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbHandExileUntilLtbSpec {
    pub etb_hand_exile_until_ltb: Value,
    pub etb_hand_exile_until_ltb_version: i64,
    pub op: String,
    pub target: String,
}

pub fn parse_etb_hand_exile_until_ltb_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EtbHandExileUntilLtbSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ETB_HAND_EXILE_UNTIL_LTB_KEYS,
        ("op", "etb_hand_exile_until_ltb"),
        "etb_hand_exile_until_ltb",
    )
}

// 28. `activation.catalog.pinned.v1` (41b0f347-1398-4778-bf3f-4007d8a77162, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam41b0f3Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_41b0f3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam41b0f3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_41B0F3_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 29. `place_counters` (41b2876f-0217-4552-9fad-f12f1824d06f, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersFam41b287Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_41b287_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersFam41b287Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_41B287_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 30. `offer_optional_effect` (41c765a4-a9c9-4169-a9f1-74ededeb793c, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectFam41c765Spec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_41c765_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectFam41c765Spec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_41C765_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

// 31. `adjust_time_counters` (41ccd197-aaec-45cb-9e8f-919c0fb54bb0, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdjustTimeCountersSpec {
    pub amount: i64,
    pub direction: String,
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
    pub source: String,
}

pub fn parse_adjust_time_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AdjustTimeCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ADJUST_TIME_COUNTERS_KEYS,
        ("op", "adjust_time_counters"),
        "adjust_time_counters",
    )
}

// 32. `damage` (41d116d7-3b1e-4777-b3c0-54f8ca6b2785, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFam41d116Spec {
    pub amount: Value,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_41d116_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFam41d116Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_41D116_KEYS,
        ("op", "damage"),
        "damage",
    )
}

// 33. `destroy` (41d16975-d6c0-4343-bea2-4f360ead9a1c, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub followup: Value,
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

// 34. `ability.static.partner-with.v1` (41d6cce0-b852-4d0e-aee2-081df13dd9b8, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticPartnerWithV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_partner_with_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticPartnerWithV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_PARTNER_WITH_V1_KEYS,
        ("handler_id", "ability.static.partner-with.v1"),
        "ability.static.partner-with.v1",
    )
}

// 35. `replacement.zone.self-entry-counter.v1` (41dd7ec7-a238-4723-a244-9a112d4fbfd2, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneSelfEntryCounterV1Spec {
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub optional: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_self_entry_counter_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneSelfEntryCounterV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_KEYS,
        ("handler_id", "replacement.zone.self-entry-counter.v1"),
        "replacement.zone.self-entry-counter.v1",
    )
}

// 36. `activation.catalog.pinned.v1` (41e03224-bcdd-4127-a19a-fe66196339b9, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Fam41e032Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_41e032_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Fam41e032Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_41E032_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 37. `create_token` (41e2790d-49f5-4e98-b8d9-04179f47f13a, `static:front:n2`)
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

// 38. `hand_library_redraw` (41e4ba67-d038-4d0a-b740-709cb2350192, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandLibraryRedrawSpec {
    pub actor: String,
    pub op: String,
    pub player: String,
    pub redraw: Value,
}

pub fn parse_hand_library_redraw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<HandLibraryRedrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        HAND_LIBRARY_REDRAW_KEYS,
        ("op", "hand_library_redraw"),
        "hand_library_redraw",
    )
}

// 39. `replacement.zone.self-entry-counter.v1` (41ee78ce-a5ef-4f88-b479-2eb6651123f7, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneSelfEntryCounterV1Fam41ee78Spec {
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub optional: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_self_entry_counter_v1_41ee78_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneSelfEntryCounterV1Fam41ee78Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_41EE78_KEYS,
        ("handler_id", "replacement.zone.self-entry-counter.v1"),
        "replacement.zone.self-entry-counter.v1",
    )
}

// 40. `create_token` (41f53bb5-8a62-4e6b-b9c3-5aa530a036bc, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenFam41f53bSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_41f53b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenFam41f53bSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_41F53B_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

// 41. `ability.activated.typecycling.v1` (41f6d6d9-3fe5-44b0-904d-1cb90d36f2b6, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedTypecyclingV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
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
        "ability.activated.typecycling.v1",
    )
}

// 42. `casting.multikicker.fixed-mana.v1` (41fb2b0e-d0a0-4e47-a6f3-fc9860ade65a, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingMultikickerFixedManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub multikicker: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_multikicker_fixed_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingMultikickerFixedManaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_MULTIKICKER_FIXED_MANA_V1_KEYS,
        ("handler_id", "casting.multikicker.fixed-mana.v1"),
        "casting.multikicker.fixed-mana.v1",
    )
}

// 43. `ability.activated.mana.fixed-output.v1` (41fbf835-baee-4530-9155-e2c1b9045567, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Fam41fbf8Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_41fbf8_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Fam41fbf8Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_41FBF8_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

// 44. `ability.activated.mana.fixed-output.v1` (420290d9-7bb9-4e5a-82ec-c777152ccc72, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Fam420290Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_420290_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Fam420290Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_420290_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

// 45. `draw` (42081a57-b521-45c2-928d-0a0a4641818d, `trigger:front:n1`)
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

// ---------------------------------------------------------------------------
// Unified Dispatch Surface (non-invasive, schema_version >= 6)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2909Spec {
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ActivationCatalogPinnedV1Fam411137(ActivationCatalogPinnedV1Fam411137Spec),
    ContinuousCharacteristicsGraveyardPublicStateV1(ContinuousCharacteristicsGraveyardPublicStateV1Spec),
    ActivationCatalogPinnedV1Fam411c36(ActivationCatalogPinnedV1Fam411c36Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    Populate(PopulateSpec),
    ActivationCatalogPinnedV1Fam4126ba(ActivationCatalogPinnedV1Fam4126baSpec),
    PlaceCounters(PlaceCountersSpec),
    ActivationCatalogPinnedV1Fam412f57(ActivationCatalogPinnedV1Fam412f57Spec),
    RevealHandDrawPerMatch(RevealHandDrawPerMatchSpec),
    Damage(DamageSpec),
    ExilePermanent(ExilePermanentSpec),
    ActivationCatalogPinnedV1Fam413bc1(ActivationCatalogPinnedV1Fam413bc1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ActivationCatalogPinnedV1Fam414f1c(ActivationCatalogPinnedV1Fam414f1cSpec),
    LookTopSharedTypeReveal(LookTopSharedTypeRevealSpec),
    DamageFam41699d(DamageFam41699dSpec),
    PlaceCountersFam416de3(PlaceCountersFam416de3Spec),
    ActivationCatalogPinnedV1Fam416f49(ActivationCatalogPinnedV1Fam416f49Spec),
    OfferOptionalManaPaymentFam4178ae(OfferOptionalManaPaymentFam4178aeSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    P2B216RiverSongSpoilers(P2B216RiverSongSpoilersSpec),
    ActivationCatalogPinnedV1Fam419a8a(ActivationCatalogPinnedV1Fam419a8aSpec),
    EtbHandExileUntilLtb(EtbHandExileUntilLtbSpec),
    ActivationCatalogPinnedV1Fam41b0f3(ActivationCatalogPinnedV1Fam41b0f3Spec),
    PlaceCountersFam41b287(PlaceCountersFam41b287Spec),
    OfferOptionalEffectFam41c765(OfferOptionalEffectFam41c765Spec),
    AdjustTimeCounters(AdjustTimeCountersSpec),
    DamageFam41d116(DamageFam41d116Spec),
    Destroy(DestroySpec),
    AbilityStaticPartnerWithV1(AbilityStaticPartnerWithV1Spec),
    ReplacementZoneSelfEntryCounterV1(ReplacementZoneSelfEntryCounterV1Spec),
    ActivationCatalogPinnedV1Fam41e032(ActivationCatalogPinnedV1Fam41e032Spec),
    CreateToken(CreateTokenSpec),
    HandLibraryRedraw(HandLibraryRedrawSpec),
    ReplacementZoneSelfEntryCounterV1Fam41ee78(ReplacementZoneSelfEntryCounterV1Fam41ee78Spec),
    CreateTokenFam41f53b(CreateTokenFam41f53bSpec),
    AbilityActivatedTypecyclingV1(AbilityActivatedTypecyclingV1Spec),
    CastingMultikickerFixedManaV1(CastingMultikickerFixedManaV1Spec),
    AbilityActivatedManaFixedOutputV1Fam41fbf8(AbilityActivatedManaFixedOutputV1Fam41fbf8Spec),
    AbilityActivatedManaFixedOutputV1Fam420290(AbilityActivatedManaFixedOutputV1Fam420290Spec),
    Draw(DrawSpec),
}

pub fn dispatch_w8_bulk_2_9_09(
    schema_version: u16,
    tag: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2909Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_09")?;
    let parsed = match tag {
        "activation.catalog.pinned.v1" => Some(W8Bulk2909Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?)),
        "offer_optional_effect" => Some(W8Bulk2909Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?)),
        "continuous.characteristics.graveyard-public-state.v1" => Some(W8Bulk2909Spec::ContinuousCharacteristicsGraveyardPublicStateV1(parse_continuous_characteristics_graveyard_public_state_v1_spec(schema_version, value)?)),
        "offer_optional_mana_payment" => Some(W8Bulk2909Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?)),
        "place_counters_on_targets" => Some(W8Bulk2909Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, value)?)),
        "populate" => Some(W8Bulk2909Spec::Populate(parse_populate_spec(schema_version, value)?)),
        "place_counters" => Some(W8Bulk2909Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?)),
        "reveal_hand_draw_per_match" => Some(W8Bulk2909Spec::RevealHandDrawPerMatch(parse_reveal_hand_draw_per_match_spec(schema_version, value)?)),
        "damage" => Some(W8Bulk2909Spec::Damage(parse_damage_spec(schema_version, value)?)),
        "exile_permanent" => Some(W8Bulk2909Spec::ExilePermanent(parse_exile_permanent_spec(schema_version, value)?)),
        "ability.activated.mana.fixed-output.v1" => Some(W8Bulk2909Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?)),
        "look_top_shared_type_reveal" => Some(W8Bulk2909Spec::LookTopSharedTypeReveal(parse_look_top_shared_type_reveal_spec(schema_version, value)?)),
        "choose_cards_apnap" => Some(W8Bulk2909Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?)),
        "modify_stats_until_end_of_turn" => Some(W8Bulk2909Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?)),
        "p2_b2_16_river_song_spoilers" => Some(W8Bulk2909Spec::P2B216RiverSongSpoilers(parse_p2_b2_16_river_song_spoilers_spec(schema_version, value)?)),
        "etb_hand_exile_until_ltb" => Some(W8Bulk2909Spec::EtbHandExileUntilLtb(parse_etb_hand_exile_until_ltb_spec(schema_version, value)?)),
        "adjust_time_counters" => Some(W8Bulk2909Spec::AdjustTimeCounters(parse_adjust_time_counters_spec(schema_version, value)?)),
        "destroy" => Some(W8Bulk2909Spec::Destroy(parse_destroy_spec(schema_version, value)?)),
        "ability.static.partner-with.v1" => Some(W8Bulk2909Spec::AbilityStaticPartnerWithV1(parse_ability_static_partner_with_v1_spec(schema_version, value)?)),
        "replacement.zone.self-entry-counter.v1" => Some(W8Bulk2909Spec::ReplacementZoneSelfEntryCounterV1(parse_replacement_zone_self_entry_counter_v1_spec(schema_version, value)?)),
        "create_token" => Some(W8Bulk2909Spec::CreateToken(parse_create_token_spec(schema_version, value)?)),
        "hand_library_redraw" => Some(W8Bulk2909Spec::HandLibraryRedraw(parse_hand_library_redraw_spec(schema_version, value)?)),
        "ability.activated.typecycling.v1" => Some(W8Bulk2909Spec::AbilityActivatedTypecyclingV1(parse_ability_activated_typecycling_v1_spec(schema_version, value)?)),
        "casting.multikicker.fixed-mana.v1" => Some(W8Bulk2909Spec::CastingMultikickerFixedManaV1(parse_casting_multikicker_fixed_mana_v1_spec(schema_version, value)?)),
        "draw" => Some(W8Bulk2909Spec::Draw(parse_draw_spec(schema_version, value)?)),
        _ => None,
    };
    Ok(parsed)
}

// ---------------------------------------------------------------------------
// Unit Tests (10)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid sample json")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip {2}", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        assert!(parse_activation_catalog_pinned_v1_spec(5, &p).is_err());
        assert!(dispatch_w8_bulk_2_9_09(5, "activation.catalog.pinned.v1", &p).is_err());
    }

    #[test]
    fn has_exact_keys_checks_exact_arity_and_membership() {
        let p = sample_payload(r#"{"a": 1, "b": 2}"#);
        let map = p.as_object().unwrap();
        assert!(has_exact_keys(map, &["a", "b"]));
        assert!(!has_exact_keys(map, &["a"]));
        assert!(!has_exact_keys(map, &["a", "b", "c"]));
        assert!(!has_exact_keys(map, &["a", "c"]));
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip {2}", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        p.as_object_mut().unwrap().insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &p).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip {2}", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        p.as_object_mut().unwrap().insert("handler_id".to_string(), Value::String("not.this.family".to_string()));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &p).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        let p = sample_payload(r#"[1, 2, 3]"#);
        assert!(parse_activation_catalog_pinned_v1_spec(6, &p).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_09(6, "unknown.w8.family", &p).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip {2}", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"effects": [{"amount": 1, "op": "lose_life", "player": "$context.controller"}], "op": "offer_optional_effect", "player": "$controller", "schema_version": 11}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "411137a5-7054-42bc-a731-88a15e5e6b9d:ability:ab2", "choices": [{"another": false, "card_type": null, "count": 1, "kind": "return_one_to_owner_hand", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}, Return a land you control to its owner's hand", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target land becomes the basic land type of your choice until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}, Return a land you control to its owner's hand: Target land becomes the basic land type of your choice until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["land"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_411137_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Swampwalk"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["swamp"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        let spec = parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &p).expect("continuous.characteristics.graveyard-public-state.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "continuous.characteristics.graveyard-public-state.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::ContinuousCharacteristicsGraveyardPublicStateV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "411c3636-a5b3-42fa-8020-ceacf581a4f3:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}, Pay six {E}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Create a 6/12 colorless Construct artifact creature token with trample. Activate only as a sorcery.", "energy_payment": 6, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}, Pay six {E}: Create a 6/12 colorless Construct artifact creature token with trample. Activate only as a sorcery.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_411c36_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "effects": [{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Creature \u2014 Boar"}, "name": "Boar Token", "op": "choose_fixed_attacking_token_destinations", "player": "$controller", "quantity": 1, "tapped": true, "token_entry_version": 1}], "op": "offer_optional_mana_payment", "player": "$controller"}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"amount": 1, "cards": "$targets", "counter": "-1/-1", "maximum_targets": 1, "op": "place_counters_on_targets", "source": "$source"}"##);
        let spec = parse_place_counters_on_targets_spec(6, &p).expect("place_counters_on_targets");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "place_counters_on_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::PlaceCountersOnTargets(spec));
        let p = sample_payload(r##"{"op": "populate"}"##);
        let spec = parse_populate_spec(6, &p).expect("populate");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "populate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::Populate(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "4126bab7-6a2a-43b2-ba65-77299f9bb8cf:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "+1", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Draw a card.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": 1, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "+1: Draw a card.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_4126ba_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip {1} ({1}: Attach to target creature you control. Equip only as a sorcery.)", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_412f57_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"op": "reveal_hand_draw_per_match", "reveal_hand_draw_per_match": {"color": "R", "controller": "$controller", "land_subtype": "Mountain", "target": "$target.0"}, "reveal_hand_draw_per_match_version": 1, "target": "$target.0"}"##);
        let spec = parse_reveal_hand_draw_per_match_spec(6, &p).expect("reveal_hand_draw_per_match");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "reveal_hand_draw_per_match", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::RevealHandDrawPerMatch(spec));
        let p = sample_payload(r##"{"amount": 3, "op": "damage", "source": "$source", "target": "$context.controller"}"##);
        let spec = parse_damage_spec(6, &p).expect("damage");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::Damage(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "exile_permanent"}"##);
        let spec = parse_exile_permanent_spec(6, &p).expect("exile_permanent");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "exile_permanent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::ExilePermanent(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "413bc18b-1579-41b5-a778-3a29def52bb0:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{U}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target legendary creature can't be blocked this turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Affirmative \u2014 {1}{U}, {T}: Target legendary creature can't be blocked this turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "supertypes_any": ["legendary"], "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_413bc1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "builtin:equip", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Pay 3 life", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 3, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Equip\u2014Pay 3 life. (Pay 3 life: Attach to target creature you control. Equip only as a sorcery.)", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_414f1c_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"op": "look_top_shared_type_reveal", "player": "$controller", "result": {"effects": [{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}], "mechanics": ["cr-122-counters"], "schema_version": 1}}"##);
        let spec = parse_look_top_shared_type_reveal_spec(6, &p).expect("look_top_shared_type_reveal");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "look_top_shared_type_reveal", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::LookTopSharedTypeReveal(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"amount": 2, "op": "damage", "source": "$source", "target": "$target.0"}"##);
        let spec = parse_damage_41699d_spec(6, &p).expect("damage");
        let _ = spec;
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_416de3_spec(6, &p).expect("place_counters");
        let _ = spec;
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "416f49e2-feb1-43e7-befc-b0e02181b202:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Equipped creature phases out.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Astral Projection \u2014 {1}{W}: Equipped creature phases out.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_416f49_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"op": "offer_optional_mana_payment", "payment": null, "player": "$controller", "schema_version": 3, "source": "$source.zone_object"}"##);
        let spec = parse_offer_optional_mana_payment_4178ae_spec(6, &p).expect("offer_optional_mana_payment");
        let _ = spec;
        let p = sample_payload(r##"{"actor": "$controller", "count": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "op": "choose_cards_apnap", "players": [{"kind": "damage_dealer_controller_information", "schema_version": 2}], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to sacrifice.", "then": "sacrifice", "zone": "battlefield"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::ChooseCardsApnap(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": 1, "toughness": 1}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"counter": "+1/+1", "events": ["player.scried", "player.surveilled", "library.searched"], "op": "p2_b2_16_river_song_spoilers", "p2_b2_16_version": 1}"##);
        let spec = parse_p2_b2_16_river_song_spoilers_spec(6, &p).expect("p2_b2_16_river_song_spoilers");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "p2_b2_16_river_song_spoilers", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::P2B216RiverSongSpoilers(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "419a8ab2-cff6-4811-a559-8791c9bb3d8e:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}, Sacrifice this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target creature gets -X/-X until end of turn, where X is twice the number of Blood tokens you control. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}, Sacrifice this creature: Target creature gets -X/-X until end of turn, where X is twice the number of Blood tokens you control. Activate only as a sorcery.", "sacrifice_source": true, "schema_version": 1, "sorcery_speed": true, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_419a8a_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"etb_hand_exile_until_ltb": {"ability_pair": "etb-hand-exile-until-ltb:single-duration", "controller": "$controller", "mode": "single_duration", "quality": "nonland", "target": "$target.0"}, "etb_hand_exile_until_ltb_version": 1, "op": "etb_hand_exile_until_ltb", "target": "$target.0"}"##);
        let spec = parse_etb_hand_exile_until_ltb_spec(6, &p).expect("etb_hand_exile_until_ltb");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "etb_hand_exile_until_ltb", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::EtbHandExileUntilLtb(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "41b0f347-1398-4778-bf3f-4007d8a77162:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "The next time a green source of your choice would deal damage to you this turn, prevent that damage.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}: The next time a green source of your choice would deal damage to you this turn, prevent that damage.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_41b0f3_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
        let p = sample_payload(r##"{"amount": 1, "card": "$event.counter_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_41b287_spec(6, &p).expect("place_counters");
        let _ = spec;
        let p = sample_payload(r##"{"effects": [{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "reveal": false, "schema_version": 2, "selector": {"mana_value": {"maximum": {"coefficient": 1, "kind": "source_entry_x_amount", "schema_version": 1}}, "types": ["creature"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_41c765_spec(6, &p).expect("offer_optional_effect");
        let _ = spec;
        let p = sample_payload(r##"{"amount": 2, "direction": "remove", "op": "adjust_time_counters", "schema_version": 1, "scope": "each", "source": "$source"}"##);
        let spec = parse_adjust_time_counters_spec(6, &p).expect("adjust_time_counters");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "adjust_time_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::AdjustTimeCounters(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "hand_difference": {"constant": 3, "direction": "constant_minus_hand", "schema_version": 1}, "history_fact": null, "kind": "scalar_effect_amount", "origin": "upkeep_participant_hand_difference", "schema_version": 14}, "op": "damage", "source": "$source", "target": "$context.player"}"##);
        let spec = parse_damage_41d116_spec(6, &p).expect("damage");
        let _ = spec;
        let p = sample_payload(r##"{"card": "$target.0", "followup": {"kind": "target_controller_shared_type_library", "schema_version": 1}, "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::Destroy(spec));
        let p = sample_payload(r##"{"event": "game.setup", "fragment": {"kind": "partner_with", "value": {"partner_name": "Pir, Imaginative Rascal", "schema_version": 1}}, "handler_id": "ability.static.partner-with.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_partner_with_v1_spec(6, &p).expect("ability.static.partner-with.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "ability.static.partner-with.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::AbilityStaticPartnerWithV1(spec));
        let p = sample_payload(r##"{"amount": 2, "counter_name": "oil", "event": "zone.change", "handler_id": "replacement.zone.self-entry-counter.v1", "optional": false, "rule_id": "614.1c", "schema_version": 1}"##);
        let spec = parse_replacement_zone_self_entry_counter_v1_spec(6, &p).expect("replacement.zone.self-entry-counter.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "replacement.zone.self-entry-counter.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::ReplacementZoneSelfEntryCounterV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "41e03224-bcdd-4127-a19a-fe66196339b9:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{G}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Create a 1/1 colorless Servo artifact creature token.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{G}, {T}: Create a 1/1 colorless Servo artifact creature token.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_41e032_spec(6, &p).expect("activation.catalog.pinned.v1");
        let _ = spec;
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"characteristics": {"colors": ["B"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature \u2014 Vampire"}, "controller": "$controller", "name": "Vampire Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::CreateToken(spec));
        let p = sample_payload(r##"{"actor": "$controller", "op": "hand_library_redraw", "player": "$controller", "redraw": {"draw_offset": 0, "placement": "bottom", "schema_version": 1, "scope": "controller", "selection": "all"}}"##);
        let spec = parse_hand_library_redraw_spec(6, &p).expect("hand_library_redraw");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "hand_library_redraw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::HandLibraryRedraw(spec));
        let p = sample_payload(r##"{"amount": 2, "counter_name": "+1/+1", "event": "zone.change", "handler_id": "replacement.zone.self-entry-counter.v1", "optional": false, "rule_id": "614.1c", "schema_version": 1}"##);
        let spec = parse_replacement_zone_self_entry_counter_v1_41ee78_spec(6, &p).expect("replacement.zone.self-entry-counter.v1");
        let _ = spec;
        let p = sample_payload(r##"{"characteristics": {"activated_ability_profile": "two_tap_sac_gain_three_life_v1", "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.", "literal_token_name_version": 1, "type_line": "Token Artifact \u2014 Food"}, "controller": "$controller", "name": "Food Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_41f53b_spec(6, &p).expect("create_token");
        let _ = spec;
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{2}", "label": "Swamp", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "oracle_line": "Swampcycling {2} ({2}, Discard this card: Search your library for a Swamp card, reveal it, put it into your hand, then shuffle.)", "search_selector": {"subtypes_any": ["swamp"], "types": ["land"]}}, "event": "activate", "handler_id": "ability.activated.typecycling.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_typecycling_v1_spec(6, &p).expect("ability.activated.typecycling.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "ability.activated.typecycling.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::AbilityActivatedTypecyclingV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.multikicker.fixed-mana.v1", "multikicker": {"instance_id": "front:multikicker:line:1", "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_multikicker_fixed_mana_v1_spec(6, &p).expect("casting.multikicker.fixed-mana.v1");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "casting.multikicker.fixed-mana.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::CastingMultikickerFixedManaV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_41fbf8_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let _ = spec;
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{2}", "effect_text": "Add one mana of any color.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{2}: Add one mana of any color.", "sacrifice_source": false, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_420290_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let _ = spec;
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_09(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2909Spec::Draw(spec));
    }

}
