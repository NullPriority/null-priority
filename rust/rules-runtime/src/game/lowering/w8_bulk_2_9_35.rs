//! W8_HOOKLIST:
//! Additive Wave 8Z-7 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 35)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `8` or `9`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8z_07_bulk_2_9_35.json`).
//!
//! Covered families (45 total):
//!  1. `offer_optional_mana_payment__846887e4` (`OfferOptionalManaPayment846887e4Spec`) - Tolarian Kraken (846887e4-744f-44ce-9110-d09680b11e95)
//!  2. `mill` (`MillSpec`) - Tyvar, Jubilant Brawler (848c2b8f-8086-4047-8ad0-24b701dc4d0d)
//!  3. `continuous.basic_land_type.fixed-setting.v1` (`ContinuousBasicLandTypeFixedSettingV1Spec`) - Harbinger of the Seas (84910453-e5dc-4bff-8554-86a5f4ab2746)
//!  4. `phase_out_permanent` (`PhaseOutPermanentSpec`) - Out of Time (8491de1e-dc37-4a89-b4f7-56a2c668f0fc)
//!  5. `hand_library_redraw` (`HandLibraryRedrawSpec`) - Credit Voucher (8496a8f1-f505-403a-8007-c35aedb90e2d)
//!  6. `casting.casualty.fixed-sacrifice.v1` (`CastingCasualtyFixedSacrificeV1Spec`) - Join the Maestros (849a7ae8-2b4e-4fa5-9607-2bfc961fee40)
//!  7. `life__84a2a592` (`Life84a2a592Spec`) - Cleric of the Forward Order (84a2a592-0e31-434f-b3b4-f2013d86f29d)
//!  8. `offer_optional_effect__84a3ebc2` (`OfferOptionalEffect84a3ebc2Spec`) - Jund Sojourners (84a3ebc2-5c38-40ef-b5f4-62a92cbca493)
//!  9. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) - Skyshroud Elf (84a666a0-e453-4b34-815c-48dbfc9b4f4b)
//! 10. `ability.static.query-characteristic-modifier.v1` (`AbilityStaticQueryCharacteristicModifierV1Spec`) - Skycat Sovereign (84adce5c-39c7-425e-b163-4a1a3977364b)
//! 11. `draw` (`DrawSpec`) - Bandit's Haul (84b08b55-0623-4202-98c6-1756d3c1bb8f)
//! 12. `casting.conspire.fixed-tap.v1` (`CastingConspireFixedTapV1Spec`) - Rally the Galadhrim (84b2d0f6-ad98-4a71-a3d5-645b0f2db6c6)
//! 13. `schedule_fixed_object_action` (`ScheduleFixedObjectActionSpec`) - Saffi Eriksdotter (84ba3e2c-ea96-470b-92c6-b937dc87549b)
//! 14. `reanimate` (`ReanimateSpec`) - Carmen, Cruel Skymarcher (84c24e62-26bd-4ca4-b6b9-d31e2065f13b)
//! 15. `create_token` (`CreateTokenSpec`) - Carrion (84ca8d74-95ec-4a9c-8793-7a195ad28be9)
//! 16. `life__84cef34a` (`Life84cef34aSpec`) - Diamond Valley (84cef34a-c3e1-4059-b4cd-c481938a53a5)
//! 17. `set_public_tap_state` (`SetPublicTapStateSpec`) - Kiora Bests the Sea God (84d0c616-2fce-47f4-bfdd-783741a63fd2)
//! 18. `restriction.activation.fixed-public.v1` (`RestrictionActivationFixedPublicV1Spec`) - Stuck in Summoner's Sanctum (84d308ce-c3c5-4612-accc-6e6cc68a33be)
//! 19. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Irradiate (84d45389-a085-44bc-a3fb-1a5f7cc6cbe0)
//! 20. `damage` (`DamageSpec`) - Bloodshot Cyclops (84d47913-53ac-4d4d-bac3-bc0306d43e12)
//! 21. `ability.static.enlist.v1` (`AbilityStaticEnlistV1Spec`) - Coalition Warbrute (84d67d87-2696-4c2f-9f10-29d5832bfbb6)
//! 22. `replacement.token.quantity.v1` (`ReplacementTokenQuantityV1Spec`) - Parallel Lives (84dc94b2-95fb-4d53-aaa2-191cb645639f)
//! 23. `untap` (`UntapSpec`) - Lobber Crew (84dffb4b-02d7-48e4-9a95-43f88cd52bf3)
//! 24. `continuous.characteristics.fixed-query-grant.v1` (`ContinuousCharacteristicsFixedQueryGrantV1Spec`) - Murmuration (84e7be36-b8cd-4111-a91b-3628f421d5d5)
//! 25. `offer_optional_mana_payment__84eaac2e` (`OfferOptionalManaPayment84eaac2eSpec`) - Winter, Tormented Loner (84eaac2e-74ce-4a16-9faa-409df7c58eb3)
//! 26. `prevention.damage.all.v1__84ee74e9` (`PreventionDamageAllV184ee74e9Spec`) - Seraph of the Sword (84ee74e9-b3e3-4f47-8b3c-5c1a70f5cad6)
//! 27. `counter` (`CounterSpec`) - Overseer of Vault 76 (84f32a1d-3861-418e-a3c2-7e731a2cd55c)
//! 28. `ninjutsu_entry` (`NinjutsuEntrySpec`) - Blade-Blizzard Kitsune (84fb1c2f-cf1b-4166-834f-a887aa182d09)
//! 29. `offer_optional_effect__84fe1c59` (`OfferOptionalEffect84fe1c59Spec`) - Sandstorm Eidolon (84fe1c59-3f7b-4c1c-9bc4-78a185cfcc0c)
//! 30. `choose_option__850e2dbd` (`ChooseOption850e2dbdSpec`) - Sandstone Oracle (850e2dbd-b904-41b9-8ffe-0aa562837bde)
//! 31. `modification.activation-cost.targeted-generic.v2` (`ModificationActivationCostTargetedGenericV2Spec`) - Cloud, Planet's Champion (8512bd08-ecba-4e0e-b65c-8209764a65e5)
//! 32. `fixed_hand_inspection` (`FixedHandInspectionSpec`) - Clairvoyance (851333be-d7d5-472a-95cb-0a28da09ce24)
//! 33. `offer_optional_mana_payment__8517e5f4` (`OfferOptionalManaPayment8517e5f4Spec`) - Aetherstream Leopard (8517e5f4-89c5-4879-9b4f-b35e268798df)
//! 34. `life__851be993` (`Life851be993Spec`) - Sanguine Sacrament (851be993-35d7-4566-96a0-3fe84d17979e)
//! 35. `place_counters` (`PlaceCountersSpec`) - Experiment One (8520ee67-439b-4f15-838b-420bacbb8b13)
//! 36. `choose_option__8524a6a9` (`ChooseOption8524a6a9Spec`) - Moonlit Strider (8524a6a9-4d4c-4796-aad3-0f08f825a239)
//! 37. `offer_optional_effect__852621bf` (`OfferOptionalEffect852621bfSpec`) - Sage of the Falls (852621bf-9ab7-4027-89fb-b438e4080684)
//! 38. `offer_optional_effect__85271333` (`OfferOptionalEffect85271333Spec`) - Dragon Wings (85271333-af96-447a-8a16-9fadf0eaedb2)
//! 39. `continuous.characteristics.fixed-public-state.v1` (`ContinuousCharacteristicsFixedPublicStateV1Spec`) - Omenport Vigilante (852e3d89-64a0-4b32-be2b-b1d6cd7c2f64)
//! 40. `p2_b4_56_widespread_panic` (`P2B456WidespreadPanicSpec`) - Widespread Panic (853a3c2b-3d37-453a-8a77-4d90bd3a1cb7)
//! 41. `offer_optional_effect__853ef032` (`OfferOptionalEffect853ef032Spec`) - Hoverguard Sweepers (853ef032-a2f7-4e6b-a210-03e96855d062)
//! 42. `prevention.damage.all.v1__854ef7c2` (`PreventionDamageAllV1854ef7c2Spec`) - Statecraft (854ef7c2-52e9-486a-aab6-7e3b3a6185ea)
//! 43. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - Shivan Fire (854fd120-9a51-4d37-9922-7e4b0464e0f5)
//! 44. `ability.activated.mana.selected-cost.v3` (`AbilityActivatedManaSelectedCostV3Spec`) - Bog Witch (85573cba-07ae-4421-a167-a8569f85c0f7)
//! 45. `amass` (`AmassSpec`) - Lazotep Reaver (85643f9b-49ea-434b-9f27-c1431064345e)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_35;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_35_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_35::dispatch_w8_bulk_2_9_35`
//!      (or directly to `super::w8_bulk_2_9_35::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_35_SCHEMA_VERSION: u16 = 6;

const K01_OFFER_OPTIONAL_MANA_PAYMENT_846887E4_EXACT_KEYS: &[&str] = &["cost", "op", "payment", "player", "reflexive_program", "schema_version"];
const K02_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K03_CONTINUOUS_BASIC_LAND_TYPE_FIXED_SETTING_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "setting"];
const K04_PHASE_OUT_PERMANENT_EXACT_KEYS: &[&str] = &["op", "schema_version", "subject"];
const K05_HAND_LIBRARY_REDRAW_EXACT_KEYS: &[&str] = &["actor", "op", "player", "redraw"];
const K06_CASTING_CASUALTY_FIXED_SACRIFICE_V1_EXACT_KEYS: &[&str] = &["casualty", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K07_LIFE_84A2A592_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K08_OFFER_OPTIONAL_EFFECT_84A3EBC2_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K09_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K10_ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K11_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K12_CASTING_CONSPIRE_FIXED_TAP_V1_EXACT_KEYS: &[&str] = &["conspire", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K13_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K14_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K15_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K16_LIFE_84CEF34A_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K17_SET_PUBLIC_TAP_STATE_EXACT_KEYS: &[&str] = &["op", "set", "source", "tapped", "target_opponent_nonland_untap_snapshot_version"];
const K18_RESTRICTION_ACTIVATION_FIXED_PUBLIC_V1_EXACT_KEYS: &[&str] = &["ability_scope", "controller_relation", "event", "handler_id", "predicate", "prevents_untap", "schema_version", "subject_relation"];
const K19_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K20_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K21_ABILITY_STATIC_ENLIST_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K22_REPLACEMENT_TOKEN_QUANTITY_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "multiplier", "schema_version"];
const K23_UNTAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K24_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K25_OFFER_OPTIONAL_MANA_PAYMENT_84EAAC2E_EXACT_KEYS: &[&str] = &["op", "payment", "player", "reflexive_program", "schema_version"];
const K26_PREVENTION_DAMAGE_ALL_V1_84EE74E9_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K27_COUNTER_EXACT_KEYS: &[&str] = &["card", "counter", "delta", "op", "overseer_quest_reflexive_version", "source"];
const K28_NINJUTSU_ENTRY_EXACT_KEYS: &[&str] = &["attack_target", "op"];
const K29_OFFER_OPTIONAL_EFFECT_84FE1C59_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K30_CHOOSE_OPTION_850E2DBD_EXACT_KEYS: &[&str] = &["chosen_opponent_hand_surplus_version", "op", "player"];
const K31_MODIFICATION_ACTIVATION_COST_TARGETED_GENERIC_V2_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K32_FIXED_HAND_INSPECTION_EXACT_KEYS: &[&str] = &["action", "inspection", "op", "player", "predicate", "target"];
const K33_OFFER_OPTIONAL_MANA_PAYMENT_8517E5F4_EXACT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const K34_LIFE_851BE993_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K35_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K36_CHOOSE_OPTION_8524A6A9_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K37_OFFER_OPTIONAL_EFFECT_852621BF_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K38_OFFER_OPTIONAL_EFFECT_85271333_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K39_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K40_P2_B4_56_WIDESPREAD_PANIC_EXACT_KEYS: &[&str] = &["op", "p2_b4_56_version", "player"];
const K41_OFFER_OPTIONAL_EFFECT_853EF032_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K42_PREVENTION_DAMAGE_ALL_V1_854EF7C2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K43_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K44_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K45_AMASS_EXACT_KEYS: &[&str] = &["amount", "op", "subtype"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecCost {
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
pub struct OfferOptionalManaPayment846887e4SpecPaymentRequirements {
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
pub struct OfferOptionalManaPayment846887e4SpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: OfferOptionalManaPayment846887e4SpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemThenByChoiceTapItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemThenByChoiceUntapItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemThenByChoice {
    pub decline: Vec<Value>,
    pub tap: Vec<OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemThenByChoiceTapItem>,
    pub untap: Vec<OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemThenByChoiceUntapItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItem {
    pub op: String,
    pub options: Vec<OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItemThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgramTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4SpecReflexiveProgram {
    pub effects: Vec<OfferOptionalManaPayment846887e4SpecReflexiveProgramEffectsItem>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: OfferOptionalManaPayment846887e4SpecReflexiveProgramTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment846887e4Spec {
    pub cost: OfferOptionalManaPayment846887e4SpecCost,
    pub op: String,
    pub payment: OfferOptionalManaPayment846887e4SpecPayment,
    pub player: String,
    pub reflexive_program: OfferOptionalManaPayment846887e4SpecReflexiveProgram,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousBasicLandTypeFixedSettingV1SpecSetting {
    pub basic_types: Vec<String>,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousBasicLandTypeFixedSettingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub setting: ContinuousBasicLandTypeFixedSettingV1SpecSetting,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandLibraryRedrawSpecRedraw {
    pub draw_offset: i64,
    pub placement: String,
    pub schema_version: i64,
    pub scope: String,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandLibraryRedrawSpec {
    pub actor: String,
    pub op: String,
    pub player: String,
    pub redraw: HandLibraryRedrawSpecRedraw,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCasualtyFixedSacrificeV1SpecCasualty {
    pub instance_id: String,
    pub minimum_power: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCasualtyFixedSacrificeV1Spec {
    pub casualty: CastingCasualtyFixedSacrificeV1SpecCasualty,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life84a2a592SpecDeltaQuantityQuery {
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
pub struct Life84a2a592SpecDeltaQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub literal_name: String,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: Life84a2a592SpecDeltaQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life84a2a592SpecDelta {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Life84a2a592SpecDeltaQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life84a2a592Spec {
    pub delta: Life84a2a592SpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect84a3ebc2SpecEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect84a3ebc2Spec {
    pub effects: Vec<OfferOptionalEffect84a3ebc2SpecEffectsItem>,
    pub op: String,
    pub player: String,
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1SpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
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
pub struct AbilityStaticQueryCharacteristicModifierV1SpecFragmentValueQuantityQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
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
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: AbilityStaticQueryCharacteristicModifierV1SpecFragmentValueQuantityQuery,
    pub reduction: String,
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
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingConspireFixedTapV1SpecConspire {
    pub instance_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingConspireFixedTapV1Spec {
    pub conspire: CastingConspireFixedTapV1SpecConspire,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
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
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecQuantity {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: CreateTokenSpecQuantity,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life84cef34aSpecDelta {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life84cef34aSpec {
    pub delta: Life84cef34aSpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetPublicTapStateSpecSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<String>,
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
pub struct SetPublicTapStateSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: SetPublicTapStateSpecSetQuery,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetPublicTapStateSpec {
    pub op: String,
    pub set: SetPublicTapStateSpecSet,
    pub source: String,
    pub tapped: bool,
    pub target_opponent_nonland_untap_snapshot_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictionActivationFixedPublicV1SpecPredicate {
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
pub struct RestrictionActivationFixedPublicV1Spec {
    pub ability_scope: String,
    pub controller_relation: String,
    pub event: String,
    pub handler_id: String,
    pub predicate: RestrictionActivationFixedPublicV1SpecPredicate,
    pub prevents_untap: bool,
    pub schema_version: i64,
    pub subject_relation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery {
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
pub struct ModifyStatsUntilEndOfTurnSpecToughnessQuantityQuery {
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
pub struct DamageSpecAmount {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: DamageSpecAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnlistV1SpecFragmentValue {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnlistV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnlistV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnlistV1Spec {
    pub event: String,
    pub fragment: AbilityStaticEnlistV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementTokenQuantityV1SpecCondition {
    pub effect_generated: bool,
    pub event_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementTokenQuantityV1Spec {
    pub condition: ReplacementTokenQuantityV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub multiplier: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1SpecConditionPredicate {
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousCharacteristicsFixedQueryGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1Spec {
    pub condition: ContinuousCharacteristicsFixedQueryGrantV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedQueryGrantV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment84eaac2eSpecPaymentPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment84eaac2eSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: OfferOptionalManaPayment84eaac2eSpecPaymentPredicate,
    pub requirements: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment84eaac2eSpecReflexiveProgramEffectsItemPredicate {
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
pub struct OfferOptionalManaPayment84eaac2eSpecReflexiveProgramEffectsItem {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: String,
    pub predicate: OfferOptionalManaPayment84eaac2eSpecReflexiveProgramEffectsItemPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment84eaac2eSpecReflexiveProgram {
    pub effects: Vec<OfferOptionalManaPayment84eaac2eSpecReflexiveProgramEffectsItem>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment84eaac2eSpec {
    pub op: String,
    pub payment: OfferOptionalManaPayment84eaac2eSpecPayment,
    pub player: String,
    pub reflexive_program: OfferOptionalManaPayment84eaac2eSpecReflexiveProgram,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV184ee74e9SpecConditionScopesItemScope {
    pub excluded_source_ref: Option<Value>,
    pub excluded_target_ref: Option<Value>,
    pub source_characteristics_all: Vec<Value>,
    pub source_characteristics_any: Vec<Value>,
    pub source_characteristics_none: Vec<Value>,
    pub source_colors_any: Vec<Value>,
    pub source_colors_none: Vec<Value>,
    pub source_controller_relation: String,
    pub source_ref: Option<Value>,
    pub target_characteristics_all: Vec<Value>,
    pub target_characteristics_any: Vec<Value>,
    pub target_characteristics_none: Vec<Value>,
    pub target_controller_relation: String,
    pub target_kinds: Vec<Value>,
    pub target_ref: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV184ee74e9SpecConditionScopesItem {
    pub damage_kind: String,
    pub scope: PreventionDamageAllV184ee74e9SpecConditionScopesItemScope,
    pub source_controller_turn_only: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV184ee74e9SpecCondition {
    pub scopes: Vec<PreventionDamageAllV184ee74e9SpecConditionScopesItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV184ee74e9SpecModification {
    pub amount: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV184ee74e9Spec {
    pub condition: PreventionDamageAllV184ee74e9SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: PreventionDamageAllV184ee74e9SpecModification,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterSpec {
    pub card: String,
    pub counter: String,
    pub delta: i64,
    pub op: String,
    pub overseer_quest_reflexive_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NinjutsuEntrySpec {
    pub attack_target: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect84fe1c59SpecEffectsItem {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
    pub triggered_graveyard_hand_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect84fe1c59Spec {
    pub effects: Vec<OfferOptionalEffect84fe1c59SpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption850e2dbdSpec {
    pub chosen_opponent_hand_surplus_version: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostTargetedGenericV2SpecModifierPredicate {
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
pub struct ModificationActivationCostTargetedGenericV2SpecModifierTargetConditionPredicate {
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
pub struct ModificationActivationCostTargetedGenericV2SpecModifierTargetCondition {
    pub controller_relation: String,
    pub predicate: ModificationActivationCostTargetedGenericV2SpecModifierTargetConditionPredicate,
    pub relation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostTargetedGenericV2SpecModifier {
    pub ability_scope: String,
    pub controller_relation: String,
    pub generic_adjustment: i64,
    pub minimum_mana: i64,
    pub predicate: ModificationActivationCostTargetedGenericV2SpecModifierPredicate,
    pub schema_version: i64,
    pub source_is_provider: bool,
    pub subject_relation: String,
    pub target_condition: ModificationActivationCostTargetedGenericV2SpecModifierTargetCondition,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostTargetedGenericV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ModificationActivationCostTargetedGenericV2SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpec {
    pub action: String,
    pub inspection: String,
    pub op: String,
    pub player: String,
    pub predicate: Option<Value>,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment8517e5f4SpecEffectsItem {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment8517e5f4SpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment8517e5f4Spec {
    pub effects: Vec<OfferOptionalManaPayment8517e5f4SpecEffectsItem>,
    pub op: String,
    pub payment: OfferOptionalManaPayment8517e5f4SpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life851be993SpecDelta {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life851be993Spec {
    pub delta: Life851be993SpecDelta,
    pub op: String,
    pub player: String,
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
pub struct ChooseOption8524a6a9SpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceBItemAbilityFragmentValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceBItemAbilityFragment {
    pub kind: String,
    pub value: ChooseOption8524a6a9SpecThenByChoiceBItemAbilityFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceBItem {
    pub ability_fragment: ChooseOption8524a6a9SpecThenByChoiceBItemAbilityFragment,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceGItemAbilityFragmentValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceGItemAbilityFragment {
    pub kind: String,
    pub value: ChooseOption8524a6a9SpecThenByChoiceGItemAbilityFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceGItem {
    pub ability_fragment: ChooseOption8524a6a9SpecThenByChoiceGItemAbilityFragment,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceRItemAbilityFragmentValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceRItemAbilityFragment {
    pub kind: String,
    pub value: ChooseOption8524a6a9SpecThenByChoiceRItemAbilityFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceRItem {
    pub ability_fragment: ChooseOption8524a6a9SpecThenByChoiceRItemAbilityFragment,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceUItemAbilityFragmentValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceUItemAbilityFragment {
    pub kind: String,
    pub value: ChooseOption8524a6a9SpecThenByChoiceUItemAbilityFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceUItem {
    pub ability_fragment: ChooseOption8524a6a9SpecThenByChoiceUItemAbilityFragment,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceWItemAbilityFragmentValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceWItemAbilityFragment {
    pub kind: String,
    pub value: ChooseOption8524a6a9SpecThenByChoiceWItemAbilityFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoiceWItem {
    pub ability_fragment: ChooseOption8524a6a9SpecThenByChoiceWItemAbilityFragment,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9SpecThenByChoice {
    #[serde(rename = "B")]
    pub b: Vec<ChooseOption8524a6a9SpecThenByChoiceBItem>,
    #[serde(rename = "G")]
    pub g: Vec<ChooseOption8524a6a9SpecThenByChoiceGItem>,
    #[serde(rename = "R")]
    pub r: Vec<ChooseOption8524a6a9SpecThenByChoiceRItem>,
    #[serde(rename = "U")]
    pub u: Vec<ChooseOption8524a6a9SpecThenByChoiceUItem>,
    #[serde(rename = "W")]
    pub w: Vec<ChooseOption8524a6a9SpecThenByChoiceWItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption8524a6a9Spec {
    pub op: String,
    pub options: Vec<ChooseOption8524a6a9SpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: ChooseOption8524a6a9SpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect852621bfSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect85271333SpecEffectsItemGraveyardAuraEntry {
    pub logical_object_id: String,
    #[serde(rename = "ref")]
    pub ref_val: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect85271333SpecEffectsItem {
    pub destination: String,
    pub graveyard_aura_entry: OfferOptionalEffect85271333SpecEffectsItemGraveyardAuraEntry,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect85271333Spec {
    pub effects: Vec<OfferOptionalEffect85271333SpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub fact: String,
    pub fact_parameter: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecTarget {
    pub exclude_source: bool,
    pub kind: String,
    pub predicate: Option<Value>,
    pub target_controller: Option<Value>,
    pub types_all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedPublicStateV1SpecModifier,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsFixedPublicStateV1SpecSourceCondition,
    pub target: ContinuousCharacteristicsFixedPublicStateV1SpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B456WidespreadPanicSpec {
    pub op: String,
    pub p2_b4_56_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect853ef032SpecEffectsItem {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect853ef032Spec {
    pub effects: Vec<OfferOptionalEffect853ef032SpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1854ef7c2SpecCondition {
    pub scopes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1854ef7c2SpecModification {
    pub amount: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1854ef7c2Spec {
    pub condition: PreventionDamageAllV1854ef7c2SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: PreventionDamageAllV1854ef7c2SpecModification,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<ApplyIfPublicConditionSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicConditionSpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItemPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: String,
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItemPredicate,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityManaCost {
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityModesItemBundle {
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaSelectedCostV3SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbility {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSelectedCostV3SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaSelectedCostV3SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3Spec {
    pub ability: AbilityActivatedManaSelectedCostV3SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AmassSpec {
    pub amount: i64,
    pub op: String,
    pub subtype: String,
}

// ---------------------------------------------------------------------------
// Schema-Gated Spec Parsers (45 total)
// ---------------------------------------------------------------------------

pub fn parse_offer_optional_mana_payment_846887e4_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment846887e4Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_mana_payment__846887e4: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_mana_payment__846887e4: expected JSON object"))?;
    if !has_exact_keys(obj, K01_OFFER_OPTIONAL_MANA_PAYMENT_846887E4_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_mana_payment__846887e4: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_mana_payment__846887e4: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_mana_payment__846887e4: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPayment846887e4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_mana_payment__846887e4: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(schema_version: u16, node: &Value) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::mill: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::mill: expected JSON object"))?;
    if !has_exact_keys(obj, K02_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::mill: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::mill: invalid spec: {err}"))
    })
}

pub fn parse_continuous_basic_land_type_fixed_setting_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousBasicLandTypeFixedSettingV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::continuous.basic_land_type.fixed-setting.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::continuous.basic_land_type.fixed-setting.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K03_CONTINUOUS_BASIC_LAND_TYPE_FIXED_SETTING_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::continuous.basic_land_type.fixed-setting.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::continuous.basic_land_type.fixed-setting.v1: missing string handler_id"))?;
    if tag_value != "continuous.basic_land_type.fixed-setting.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::continuous.basic_land_type.fixed-setting.v1: expected handler_id continuous.basic_land_type.fixed-setting.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousBasicLandTypeFixedSettingV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::continuous.basic_land_type.fixed-setting.v1: invalid spec: {err}"))
    })
}

pub fn parse_phase_out_permanent_spec(schema_version: u16, node: &Value) -> LoweringResult<PhaseOutPermanentSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::phase_out_permanent: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::phase_out_permanent: expected JSON object"))?;
    if !has_exact_keys(obj, K04_PHASE_OUT_PERMANENT_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::phase_out_permanent: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::phase_out_permanent: missing string op"))?;
    if tag_value != "phase_out_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::phase_out_permanent: expected op phase_out_permanent, got {tag_value}"
        )));
    }
    serde_json::from_value::<PhaseOutPermanentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::phase_out_permanent: invalid spec: {err}"))
    })
}

pub fn parse_hand_library_redraw_spec(schema_version: u16, node: &Value) -> LoweringResult<HandLibraryRedrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::hand_library_redraw: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::hand_library_redraw: expected JSON object"))?;
    if !has_exact_keys(obj, K05_HAND_LIBRARY_REDRAW_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::hand_library_redraw: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::hand_library_redraw: missing string op"))?;
    if tag_value != "hand_library_redraw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::hand_library_redraw: expected op hand_library_redraw, got {tag_value}"
        )));
    }
    serde_json::from_value::<HandLibraryRedrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::hand_library_redraw: invalid spec: {err}"))
    })
}

pub fn parse_casting_casualty_fixed_sacrifice_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CastingCasualtyFixedSacrificeV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::casting.casualty.fixed-sacrifice.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::casting.casualty.fixed-sacrifice.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K06_CASTING_CASUALTY_FIXED_SACRIFICE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::casting.casualty.fixed-sacrifice.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::casting.casualty.fixed-sacrifice.v1: missing string handler_id"))?;
    if tag_value != "casting.casualty.fixed-sacrifice.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::casting.casualty.fixed-sacrifice.v1: expected handler_id casting.casualty.fixed-sacrifice.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingCasualtyFixedSacrificeV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::casting.casualty.fixed-sacrifice.v1: invalid spec: {err}"))
    })
}

pub fn parse_life_84a2a592_spec(schema_version: u16, node: &Value) -> LoweringResult<Life84a2a592Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::life__84a2a592: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::life__84a2a592: expected JSON object"))?;
    if !has_exact_keys(obj, K07_LIFE_84A2A592_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::life__84a2a592: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::life__84a2a592: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::life__84a2a592: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<Life84a2a592Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::life__84a2a592: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_84a3ebc2_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect84a3ebc2Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__84a3ebc2: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__84a3ebc2: expected JSON object"))?;
    if !has_exact_keys(obj, K08_OFFER_OPTIONAL_EFFECT_84A3EBC2_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_effect__84a3ebc2: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__84a3ebc2: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__84a3ebc2: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffect84a3ebc2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_effect__84a3ebc2: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.activated.mana.fixed-output.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K09_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::ability.activated.mana.fixed-output.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_query_characteristic_modifier_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.static.query-characteristic-modifier.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.static.query-characteristic-modifier.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K10_ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::ability.static.query-characteristic-modifier.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.static.query-characteristic-modifier.v1: missing string handler_id"))?;
    if tag_value != "ability.static.query-characteristic-modifier.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.static.query-characteristic-modifier.v1: expected handler_id ability.static.query-characteristic-modifier.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticQueryCharacteristicModifierV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::ability.static.query-characteristic-modifier.v1: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::draw: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::draw: expected JSON object"))?;
    if !has_exact_keys(obj, K11_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::draw: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::draw: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::draw: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::draw: invalid spec: {err}"))
    })
}

pub fn parse_casting_conspire_fixed_tap_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CastingConspireFixedTapV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::casting.conspire.fixed-tap.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::casting.conspire.fixed-tap.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K12_CASTING_CONSPIRE_FIXED_TAP_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::casting.conspire.fixed-tap.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::casting.conspire.fixed-tap.v1: missing string handler_id"))?;
    if tag_value != "casting.conspire.fixed-tap.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::casting.conspire.fixed-tap.v1: expected handler_id casting.conspire.fixed-tap.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingConspireFixedTapV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::casting.conspire.fixed-tap.v1: invalid spec: {err}"))
    })
}

pub fn parse_schedule_fixed_object_action_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::schedule_fixed_object_action: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::schedule_fixed_object_action: expected JSON object"))?;
    if !has_exact_keys(obj, K13_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::schedule_fixed_object_action: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::schedule_fixed_object_action: missing string op"))?;
    if tag_value != "schedule_fixed_object_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::schedule_fixed_object_action: expected op schedule_fixed_object_action, got {tag_value}"
        )));
    }
    serde_json::from_value::<ScheduleFixedObjectActionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::schedule_fixed_object_action: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::reanimate: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::reanimate: expected JSON object"))?;
    if !has_exact_keys(obj, K14_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::reanimate: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::reanimate: missing string op"))?;
    if tag_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::reanimate: expected op reanimate, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::reanimate: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::create_token: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::create_token: expected JSON object"))?;
    if !has_exact_keys(obj, K15_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::create_token: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::create_token: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::create_token: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::create_token: invalid spec: {err}"))
    })
}

pub fn parse_life_84cef34a_spec(schema_version: u16, node: &Value) -> LoweringResult<Life84cef34aSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::life__84cef34a: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::life__84cef34a: expected JSON object"))?;
    if !has_exact_keys(obj, K16_LIFE_84CEF34A_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::life__84cef34a: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::life__84cef34a: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::life__84cef34a: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<Life84cef34aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::life__84cef34a: invalid spec: {err}"))
    })
}

pub fn parse_set_public_tap_state_spec(schema_version: u16, node: &Value) -> LoweringResult<SetPublicTapStateSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::set_public_tap_state: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::set_public_tap_state: expected JSON object"))?;
    if !has_exact_keys(obj, K17_SET_PUBLIC_TAP_STATE_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::set_public_tap_state: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::set_public_tap_state: missing string op"))?;
    if tag_value != "set_public_tap_state" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::set_public_tap_state: expected op set_public_tap_state, got {tag_value}"
        )));
    }
    serde_json::from_value::<SetPublicTapStateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::set_public_tap_state: invalid spec: {err}"))
    })
}

pub fn parse_restriction_activation_fixed_public_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RestrictionActivationFixedPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::restriction.activation.fixed-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::restriction.activation.fixed-public.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K18_RESTRICTION_ACTIVATION_FIXED_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::restriction.activation.fixed-public.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::restriction.activation.fixed-public.v1: missing string handler_id"))?;
    if tag_value != "restriction.activation.fixed-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::restriction.activation.fixed-public.v1: expected handler_id restriction.activation.fixed-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<RestrictionActivationFixedPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::restriction.activation.fixed-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::modify_stats_until_end_of_turn: expected JSON object"))?;
    if !has_exact_keys(obj, K19_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::modify_stats_until_end_of_turn: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::damage: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::damage: expected JSON object"))?;
    if !has_exact_keys(obj, K20_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::damage: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::damage: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enlist_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticEnlistV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.static.enlist.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.static.enlist.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K21_ABILITY_STATIC_ENLIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::ability.static.enlist.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.static.enlist.v1: missing string handler_id"))?;
    if tag_value != "ability.static.enlist.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.static.enlist.v1: expected handler_id ability.static.enlist.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnlistV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::ability.static.enlist.v1: invalid spec: {err}"))
    })
}

pub fn parse_replacement_token_quantity_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementTokenQuantityV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::replacement.token.quantity.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::replacement.token.quantity.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K22_REPLACEMENT_TOKEN_QUANTITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::replacement.token.quantity.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::replacement.token.quantity.v1: missing string handler_id"))?;
    if tag_value != "replacement.token.quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::replacement.token.quantity.v1: expected handler_id replacement.token.quantity.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReplacementTokenQuantityV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::replacement.token.quantity.v1: invalid spec: {err}"))
    })
}

pub fn parse_untap_spec(schema_version: u16, node: &Value) -> LoweringResult<UntapSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::untap: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::untap: expected JSON object"))?;
    if !has_exact_keys(obj, K23_UNTAP_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::untap: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::untap: missing string op"))?;
    if tag_value != "untap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::untap: expected op untap, got {tag_value}"
        )));
    }
    serde_json::from_value::<UntapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::untap: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_query_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedQueryGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::continuous.characteristics.fixed-query-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::continuous.characteristics.fixed-query-grant.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K24_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::continuous.characteristics.fixed-query-grant.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::continuous.characteristics.fixed-query-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-query-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::continuous.characteristics.fixed-query-grant.v1: expected handler_id continuous.characteristics.fixed-query-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedQueryGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::continuous.characteristics.fixed-query-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_84eaac2e_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment84eaac2eSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_mana_payment__84eaac2e: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_mana_payment__84eaac2e: expected JSON object"))?;
    if !has_exact_keys(obj, K25_OFFER_OPTIONAL_MANA_PAYMENT_84EAAC2E_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_mana_payment__84eaac2e: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_mana_payment__84eaac2e: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_mana_payment__84eaac2e: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPayment84eaac2eSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_mana_payment__84eaac2e: invalid spec: {err}"))
    })
}

pub fn parse_prevention_damage_all_v1_84ee74e9_spec(schema_version: u16, node: &Value) -> LoweringResult<PreventionDamageAllV184ee74e9Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::prevention.damage.all.v1__84ee74e9: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::prevention.damage.all.v1__84ee74e9: expected JSON object"))?;
    if !has_exact_keys(obj, K26_PREVENTION_DAMAGE_ALL_V1_84EE74E9_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::prevention.damage.all.v1__84ee74e9: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::prevention.damage.all.v1__84ee74e9: missing string handler_id"))?;
    if tag_value != "prevention.damage.all.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::prevention.damage.all.v1__84ee74e9: expected handler_id prevention.damage.all.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PreventionDamageAllV184ee74e9Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::prevention.damage.all.v1__84ee74e9: invalid spec: {err}"))
    })
}

pub fn parse_counter_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::counter: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::counter: expected JSON object"))?;
    if !has_exact_keys(obj, K27_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::counter: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::counter: missing string op"))?;
    if tag_value != "counter" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::counter: expected op counter, got {tag_value}"
        )));
    }
    serde_json::from_value::<CounterSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::counter: invalid spec: {err}"))
    })
}

pub fn parse_ninjutsu_entry_spec(schema_version: u16, node: &Value) -> LoweringResult<NinjutsuEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ninjutsu_entry: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ninjutsu_entry: expected JSON object"))?;
    if !has_exact_keys(obj, K28_NINJUTSU_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::ninjutsu_entry: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ninjutsu_entry: missing string op"))?;
    if tag_value != "ninjutsu_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ninjutsu_entry: expected op ninjutsu_entry, got {tag_value}"
        )));
    }
    serde_json::from_value::<NinjutsuEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::ninjutsu_entry: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_84fe1c59_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect84fe1c59Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__84fe1c59: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__84fe1c59: expected JSON object"))?;
    if !has_exact_keys(obj, K29_OFFER_OPTIONAL_EFFECT_84FE1C59_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_effect__84fe1c59: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__84fe1c59: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__84fe1c59: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffect84fe1c59Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_effect__84fe1c59: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_850e2dbd_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOption850e2dbdSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::choose_option__850e2dbd: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::choose_option__850e2dbd: expected JSON object"))?;
    if !has_exact_keys(obj, K30_CHOOSE_OPTION_850E2DBD_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::choose_option__850e2dbd: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::choose_option__850e2dbd: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::choose_option__850e2dbd: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOption850e2dbdSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::choose_option__850e2dbd: invalid spec: {err}"))
    })
}

pub fn parse_modification_activation_cost_targeted_generic_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ModificationActivationCostTargetedGenericV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::modification.activation-cost.targeted-generic.v2: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::modification.activation-cost.targeted-generic.v2: expected JSON object"))?;
    if !has_exact_keys(obj, K31_MODIFICATION_ACTIVATION_COST_TARGETED_GENERIC_V2_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::modification.activation-cost.targeted-generic.v2: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::modification.activation-cost.targeted-generic.v2: missing string handler_id"))?;
    if tag_value != "modification.activation-cost.targeted-generic.v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::modification.activation-cost.targeted-generic.v2: expected handler_id modification.activation-cost.targeted-generic.v2, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModificationActivationCostTargetedGenericV2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::modification.activation-cost.targeted-generic.v2: invalid spec: {err}"))
    })
}

pub fn parse_fixed_hand_inspection_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedHandInspectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::fixed_hand_inspection: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::fixed_hand_inspection: expected JSON object"))?;
    if !has_exact_keys(obj, K32_FIXED_HAND_INSPECTION_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::fixed_hand_inspection: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::fixed_hand_inspection: missing string op"))?;
    if tag_value != "fixed_hand_inspection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::fixed_hand_inspection: expected op fixed_hand_inspection, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedHandInspectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::fixed_hand_inspection: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_8517e5f4_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment8517e5f4Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_mana_payment__8517e5f4: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_mana_payment__8517e5f4: expected JSON object"))?;
    if !has_exact_keys(obj, K33_OFFER_OPTIONAL_MANA_PAYMENT_8517E5F4_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_mana_payment__8517e5f4: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_mana_payment__8517e5f4: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_mana_payment__8517e5f4: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPayment8517e5f4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_mana_payment__8517e5f4: invalid spec: {err}"))
    })
}

pub fn parse_life_851be993_spec(schema_version: u16, node: &Value) -> LoweringResult<Life851be993Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::life__851be993: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::life__851be993: expected JSON object"))?;
    if !has_exact_keys(obj, K34_LIFE_851BE993_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::life__851be993: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::life__851be993: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::life__851be993: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<Life851be993Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::life__851be993: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::place_counters: expected JSON object"))?;
    if !has_exact_keys(obj, K35_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::place_counters: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::place_counters: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::place_counters: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_8524a6a9_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOption8524a6a9Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::choose_option__8524a6a9: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::choose_option__8524a6a9: expected JSON object"))?;
    if !has_exact_keys(obj, K36_CHOOSE_OPTION_8524A6A9_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::choose_option__8524a6a9: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::choose_option__8524a6a9: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::choose_option__8524a6a9: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOption8524a6a9Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::choose_option__8524a6a9: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_852621bf_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect852621bfSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__852621bf: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__852621bf: expected JSON object"))?;
    if !has_exact_keys(obj, K37_OFFER_OPTIONAL_EFFECT_852621BF_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_effect__852621bf: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__852621bf: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__852621bf: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffect852621bfSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_effect__852621bf: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_85271333_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect85271333Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__85271333: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__85271333: expected JSON object"))?;
    if !has_exact_keys(obj, K38_OFFER_OPTIONAL_EFFECT_85271333_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_effect__85271333: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__85271333: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__85271333: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffect85271333Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_effect__85271333: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::continuous.characteristics.fixed-public-state.v1: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::continuous.characteristics.fixed-public-state.v1: expected JSON object"))?;
    if !has_exact_keys(obj, K39_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::continuous.characteristics.fixed-public-state.v1: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::continuous.characteristics.fixed-public-state.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::continuous.characteristics.fixed-public-state.v1: expected handler_id continuous.characteristics.fixed-public-state.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedPublicStateV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::continuous.characteristics.fixed-public-state.v1: invalid spec: {err}"))
    })
}

pub fn parse_p2_b4_56_widespread_panic_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B456WidespreadPanicSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::p2_b4_56_widespread_panic: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::p2_b4_56_widespread_panic: expected JSON object"))?;
    if !has_exact_keys(obj, K40_P2_B4_56_WIDESPREAD_PANIC_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::p2_b4_56_widespread_panic: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::p2_b4_56_widespread_panic: missing string op"))?;
    if tag_value != "p2_b4_56_widespread_panic" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::p2_b4_56_widespread_panic: expected op p2_b4_56_widespread_panic, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B456WidespreadPanicSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::p2_b4_56_widespread_panic: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_853ef032_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect853ef032Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__853ef032: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__853ef032: expected JSON object"))?;
    if !has_exact_keys(obj, K41_OFFER_OPTIONAL_EFFECT_853EF032_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::offer_optional_effect__853ef032: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::offer_optional_effect__853ef032: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::offer_optional_effect__853ef032: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffect853ef032Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::offer_optional_effect__853ef032: invalid spec: {err}"))
    })
}

pub fn parse_prevention_damage_all_v1_854ef7c2_spec(schema_version: u16, node: &Value) -> LoweringResult<PreventionDamageAllV1854ef7c2Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::prevention.damage.all.v1__854ef7c2: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::prevention.damage.all.v1__854ef7c2: expected JSON object"))?;
    if !has_exact_keys(obj, K42_PREVENTION_DAMAGE_ALL_V1_854EF7C2_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::prevention.damage.all.v1__854ef7c2: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::prevention.damage.all.v1__854ef7c2: missing string handler_id"))?;
    if tag_value != "prevention.damage.all.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::prevention.damage.all.v1__854ef7c2: expected handler_id prevention.damage.all.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PreventionDamageAllV1854ef7c2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::prevention.damage.all.v1__854ef7c2: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::apply_if_public_condition: expected JSON object"))?;
    if !has_exact_keys(obj, K43_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::apply_if_public_condition: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::apply_if_public_condition: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::apply_if_public_condition: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_selected_cost_v3_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaSelectedCostV3Spec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.activated.mana.selected-cost.v3: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.activated.mana.selected-cost.v3: expected JSON object"))?;
    if !has_exact_keys(obj, K44_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::ability.activated.mana.selected-cost.v3: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::ability.activated.mana.selected-cost.v3: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.selected-cost.v3" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::ability.activated.mana.selected-cost.v3: expected handler_id ability.activated.mana.selected-cost.v3, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSelectedCostV3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::ability.activated.mana.selected-cost.v3: invalid spec: {err}"))
    })
}

pub fn parse_amass_spec(schema_version: u16, node: &Value) -> LoweringResult<AmassSpec> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::amass: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::amass: expected JSON object"))?;
    if !has_exact_keys(obj, K45_AMASS_EXACT_KEYS) {
        return Err(LoweringError::native(
            "w8_bulk_2_9_35::amass: unexpected or missing keys"
        ));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_35::amass: missing string op"))?;
    if tag_value != "amass" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::amass: expected op amass, got {tag_value}"
        )));
    }
    serde_json::from_value::<AmassSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_35::amass: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2935Spec {
    OfferOptionalManaPayment846887e4(OfferOptionalManaPayment846887e4Spec),
    Mill(MillSpec),
    ContinuousBasicLandTypeFixedSettingV1(ContinuousBasicLandTypeFixedSettingV1Spec),
    PhaseOutPermanent(PhaseOutPermanentSpec),
    HandLibraryRedraw(HandLibraryRedrawSpec),
    CastingCasualtyFixedSacrificeV1(CastingCasualtyFixedSacrificeV1Spec),
    Life84a2a592(Life84a2a592Spec),
    OfferOptionalEffect84a3ebc2(OfferOptionalEffect84a3ebc2Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    Draw(DrawSpec),
    CastingConspireFixedTapV1(CastingConspireFixedTapV1Spec),
    ScheduleFixedObjectAction(ScheduleFixedObjectActionSpec),
    Reanimate(ReanimateSpec),
    CreateToken(CreateTokenSpec),
    Life84cef34a(Life84cef34aSpec),
    SetPublicTapState(SetPublicTapStateSpec),
    RestrictionActivationFixedPublicV1(RestrictionActivationFixedPublicV1Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    Damage(DamageSpec),
    AbilityStaticEnlistV1(AbilityStaticEnlistV1Spec),
    ReplacementTokenQuantityV1(ReplacementTokenQuantityV1Spec),
    Untap(UntapSpec),
    ContinuousCharacteristicsFixedQueryGrantV1(ContinuousCharacteristicsFixedQueryGrantV1Spec),
    OfferOptionalManaPayment84eaac2e(OfferOptionalManaPayment84eaac2eSpec),
    PreventionDamageAllV184ee74e9(PreventionDamageAllV184ee74e9Spec),
    Counter(CounterSpec),
    NinjutsuEntry(NinjutsuEntrySpec),
    OfferOptionalEffect84fe1c59(OfferOptionalEffect84fe1c59Spec),
    ChooseOption850e2dbd(ChooseOption850e2dbdSpec),
    ModificationActivationCostTargetedGenericV2(ModificationActivationCostTargetedGenericV2Spec),
    FixedHandInspection(FixedHandInspectionSpec),
    OfferOptionalManaPayment8517e5f4(OfferOptionalManaPayment8517e5f4Spec),
    Life851be993(Life851be993Spec),
    PlaceCounters(PlaceCountersSpec),
    ChooseOption8524a6a9(ChooseOption8524a6a9Spec),
    OfferOptionalEffect852621bf(OfferOptionalEffect852621bfSpec),
    OfferOptionalEffect85271333(OfferOptionalEffect85271333Spec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    P2B456WidespreadPanic(P2B456WidespreadPanicSpec),
    OfferOptionalEffect853ef032(OfferOptionalEffect853ef032Spec),
    PreventionDamageAllV1854ef7c2(PreventionDamageAllV1854ef7c2Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    AbilityActivatedManaSelectedCostV3(AbilityActivatedManaSelectedCostV3Spec),
    Amass(AmassSpec),
}

pub fn dispatch_w8_bulk_2_9_35(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2935Spec>> {
    if schema_version < MIN_W8_BULK_2_9_35_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_35::{key}: requires schema_version >= {MIN_W8_BULK_2_9_35_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "offer_optional_mana_payment__846887e4" => W8Bulk2935Spec::OfferOptionalManaPayment846887e4(parse_offer_optional_mana_payment_846887e4_spec(schema_version, value)?),
        "mill" => W8Bulk2935Spec::Mill(parse_mill_spec(schema_version, value)?),
        "continuous.basic_land_type.fixed-setting.v1" => W8Bulk2935Spec::ContinuousBasicLandTypeFixedSettingV1(parse_continuous_basic_land_type_fixed_setting_v1_spec(schema_version, value)?),
        "phase_out_permanent" => W8Bulk2935Spec::PhaseOutPermanent(parse_phase_out_permanent_spec(schema_version, value)?),
        "hand_library_redraw" => W8Bulk2935Spec::HandLibraryRedraw(parse_hand_library_redraw_spec(schema_version, value)?),
        "casting.casualty.fixed-sacrifice.v1" => W8Bulk2935Spec::CastingCasualtyFixedSacrificeV1(parse_casting_casualty_fixed_sacrifice_v1_spec(schema_version, value)?),
        "life__84a2a592" => W8Bulk2935Spec::Life84a2a592(parse_life_84a2a592_spec(schema_version, value)?),
        "offer_optional_effect__84a3ebc2" => W8Bulk2935Spec::OfferOptionalEffect84a3ebc2(parse_offer_optional_effect_84a3ebc2_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2935Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "ability.static.query-characteristic-modifier.v1" => W8Bulk2935Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v1_spec(schema_version, value)?),
        "draw" => W8Bulk2935Spec::Draw(parse_draw_spec(schema_version, value)?),
        "casting.conspire.fixed-tap.v1" => W8Bulk2935Spec::CastingConspireFixedTapV1(parse_casting_conspire_fixed_tap_v1_spec(schema_version, value)?),
        "schedule_fixed_object_action" => W8Bulk2935Spec::ScheduleFixedObjectAction(parse_schedule_fixed_object_action_spec(schema_version, value)?),
        "reanimate" => W8Bulk2935Spec::Reanimate(parse_reanimate_spec(schema_version, value)?),
        "create_token" => W8Bulk2935Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "life__84cef34a" => W8Bulk2935Spec::Life84cef34a(parse_life_84cef34a_spec(schema_version, value)?),
        "set_public_tap_state" => W8Bulk2935Spec::SetPublicTapState(parse_set_public_tap_state_spec(schema_version, value)?),
        "restriction.activation.fixed-public.v1" => W8Bulk2935Spec::RestrictionActivationFixedPublicV1(parse_restriction_activation_fixed_public_v1_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn" => W8Bulk2935Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?),
        "damage" => W8Bulk2935Spec::Damage(parse_damage_spec(schema_version, value)?),
        "ability.static.enlist.v1" => W8Bulk2935Spec::AbilityStaticEnlistV1(parse_ability_static_enlist_v1_spec(schema_version, value)?),
        "replacement.token.quantity.v1" => W8Bulk2935Spec::ReplacementTokenQuantityV1(parse_replacement_token_quantity_v1_spec(schema_version, value)?),
        "untap" => W8Bulk2935Spec::Untap(parse_untap_spec(schema_version, value)?),
        "continuous.characteristics.fixed-query-grant.v1" => W8Bulk2935Spec::ContinuousCharacteristicsFixedQueryGrantV1(parse_continuous_characteristics_fixed_query_grant_v1_spec(schema_version, value)?),
        "offer_optional_mana_payment__84eaac2e" => W8Bulk2935Spec::OfferOptionalManaPayment84eaac2e(parse_offer_optional_mana_payment_84eaac2e_spec(schema_version, value)?),
        "prevention.damage.all.v1__84ee74e9" => W8Bulk2935Spec::PreventionDamageAllV184ee74e9(parse_prevention_damage_all_v1_84ee74e9_spec(schema_version, value)?),
        "counter" => W8Bulk2935Spec::Counter(parse_counter_spec(schema_version, value)?),
        "ninjutsu_entry" => W8Bulk2935Spec::NinjutsuEntry(parse_ninjutsu_entry_spec(schema_version, value)?),
        "offer_optional_effect__84fe1c59" => W8Bulk2935Spec::OfferOptionalEffect84fe1c59(parse_offer_optional_effect_84fe1c59_spec(schema_version, value)?),
        "choose_option__850e2dbd" => W8Bulk2935Spec::ChooseOption850e2dbd(parse_choose_option_850e2dbd_spec(schema_version, value)?),
        "modification.activation-cost.targeted-generic.v2" => W8Bulk2935Spec::ModificationActivationCostTargetedGenericV2(parse_modification_activation_cost_targeted_generic_v2_spec(schema_version, value)?),
        "fixed_hand_inspection" => W8Bulk2935Spec::FixedHandInspection(parse_fixed_hand_inspection_spec(schema_version, value)?),
        "offer_optional_mana_payment__8517e5f4" => W8Bulk2935Spec::OfferOptionalManaPayment8517e5f4(parse_offer_optional_mana_payment_8517e5f4_spec(schema_version, value)?),
        "life__851be993" => W8Bulk2935Spec::Life851be993(parse_life_851be993_spec(schema_version, value)?),
        "place_counters" => W8Bulk2935Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "choose_option__8524a6a9" => W8Bulk2935Spec::ChooseOption8524a6a9(parse_choose_option_8524a6a9_spec(schema_version, value)?),
        "offer_optional_effect__852621bf" => W8Bulk2935Spec::OfferOptionalEffect852621bf(parse_offer_optional_effect_852621bf_spec(schema_version, value)?),
        "offer_optional_effect__85271333" => W8Bulk2935Spec::OfferOptionalEffect85271333(parse_offer_optional_effect_85271333_spec(schema_version, value)?),
        "continuous.characteristics.fixed-public-state.v1" => W8Bulk2935Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, value)?),
        "p2_b4_56_widespread_panic" => W8Bulk2935Spec::P2B456WidespreadPanic(parse_p2_b4_56_widespread_panic_spec(schema_version, value)?),
        "offer_optional_effect__853ef032" => W8Bulk2935Spec::OfferOptionalEffect853ef032(parse_offer_optional_effect_853ef032_spec(schema_version, value)?),
        "prevention.damage.all.v1__854ef7c2" => W8Bulk2935Spec::PreventionDamageAllV1854ef7c2(parse_prevention_damage_all_v1_854ef7c2_spec(schema_version, value)?),
        "apply_if_public_condition" => W8Bulk2935Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?),
        "ability.activated.mana.selected-cost.v3" => W8Bulk2935Spec::AbilityActivatedManaSelectedCostV3(parse_ability_activated_mana_selected_cost_v3_spec(schema_version, value)?),
        "amass" => W8Bulk2935Spec::Amass(parse_amass_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded corpus JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n1 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"reflexive_program\": {\"effects\": [{\"op\": \"choose_option\", \"options\": [{\"id\": \"tap\", \"label\": \"Tap\"}, {\"id\": \"untap\", \"label\": \"Untap\"}, {\"id\": \"decline\", \"label\": \"Leave unchanged\"}], \"player\": \"$controller\", \"prompt\": \"Tap, untap, or leave the target unchanged.\", \"then_by_choice\": {\"decline\": [], \"tap\": [{\"card\": \"$target.0\", \"op\": \"tap\"}], \"untap\": [{\"card\": \"$target.0\", \"op\": \"untap\"}]}}], \"kind\": \"reflexive_trigger_program\", \"mechanic_ids\": [\"tap-and-untap\", \"cr-115-targets\"], \"schema_version\": 1, \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}, \"schema_version\": 4}");
        let s1 = parse_offer_optional_mana_payment_846887e4_spec(6, &n1).expect("offer_optional_mana_payment__846887e4");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_mana_payment__846887e4", &n1).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalManaPayment846887e4(ref d)) if d == &s1));
        let n2 = sample_payload("{\"count\": 3, \"op\": \"mill\", \"player\": \"$controller\"}");
        let s2 = parse_mill_spec(6, &n2).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "mill", &n2).expect("dispatch"), Some(W8Bulk2935Spec::Mill(ref d)) if d == &s2));
        let n3 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.basic_land_type.fixed-setting.v1\", \"schema_version\": 1, \"setting\": {\"basic_types\": [\"island\"], \"scope\": \"nonbasic_lands\"}}");
        let s3 = parse_continuous_basic_land_type_fixed_setting_v1_spec(6, &n3).expect("continuous.basic_land_type.fixed-setting.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "continuous.basic_land_type.fixed-setting.v1", &n3).expect("dispatch"), Some(W8Bulk2935Spec::ContinuousBasicLandTypeFixedSettingV1(ref d)) if d == &s3));
        let n4 = sample_payload("{\"op\": \"phase_out_permanent\", \"schema_version\": 11, \"subject\": \"untap_and_count_held_creatures\"}");
        let s4 = parse_phase_out_permanent_spec(6, &n4).expect("phase_out_permanent");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "phase_out_permanent", &n4).expect("dispatch"), Some(W8Bulk2935Spec::PhaseOutPermanent(ref d)) if d == &s4));
        let n5 = sample_payload("{\"actor\": \"$controller\", \"op\": \"hand_library_redraw\", \"player\": \"$controller\", \"redraw\": {\"draw_offset\": 0, \"placement\": \"shuffle\", \"schema_version\": 1, \"scope\": \"controller\", \"selection\": \"any\"}}");
        let s5 = parse_hand_library_redraw_spec(6, &n5).expect("hand_library_redraw");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "hand_library_redraw", &n5).expect("dispatch"), Some(W8Bulk2935Spec::HandLibraryRedraw(ref d)) if d == &s5));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = sample_payload("{\"casualty\": {\"instance_id\": \"front:casualty:line:1\", \"minimum_power\": 2, \"schema_version\": 1}, \"event\": \"cast.cost\", \"handler_id\": \"casting.casualty.fixed-sacrifice.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s6 = parse_casting_casualty_fixed_sacrifice_v1_spec(6, &n6).expect("casting.casualty.fixed-sacrifice.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "casting.casualty.fixed-sacrifice.v1", &n6).expect("dispatch"), Some(W8Bulk2935Spec::CastingCasualtyFixedSacrificeV1(ref d)) if d == &s6));
        let n7 = sample_payload("{\"delta\": {\"coefficient\": 2, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"literal_name\": \"Cleric of the Forward Order\", \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"object_count\", \"schema_version\": 7, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s7 = parse_life_84a2a592_spec(6, &n7).expect("life__84a2a592");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "life__84a2a592", &n7).expect("dispatch"), Some(W8Bulk2935Spec::Life84a2a592(ref d)) if d == &s7));
        let n8 = sample_payload("{\"effects\": [{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s8 = parse_offer_optional_effect_84a3ebc2_spec(6, &n8).expect("offer_optional_effect__84a3ebc2");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_effect__84a3ebc2", &n8).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalEffect84a3ebc2(ref d)) if d == &s8));
        let n9 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{1}\", \"effect_text\": \"Add {R} or {W}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}], \"oracle_line\": \"{1}: Add {R} or {W}.\", \"sacrifice_source\": false, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s9 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n9).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "ability.activated.mana.fixed-output.v1", &n9).expect("dispatch"), Some(W8Bulk2935Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s9));
        let n10 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"query_characteristic_modifier\", \"value\": {\"add_abilities\": [], \"calculation\": \"per_matching_object\", \"minimum_count\": 0, \"power\": 1, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": true, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [\"flying\"], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"object_count\", \"schema_version\": 6, \"scope\": \"controller_zone\"}, \"schema_version\": 1, \"toughness\": 1}}, \"handler_id\": \"ability.static.query-characteristic-modifier.v1\", \"schema_version\": 1}");
        let s10 = parse_ability_static_query_characteristic_modifier_v1_spec(6, &n10).expect("ability.static.query-characteristic-modifier.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "ability.static.query-characteristic-modifier.v1", &n10).expect("dispatch"), Some(W8Bulk2935Spec::AbilityStaticQueryCharacteristicModifierV1(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s11 = parse_draw_spec(6, &n11).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "draw", &n11).expect("dispatch"), Some(W8Bulk2935Spec::Draw(ref d)) if d == &s11));
        let n12 = sample_payload("{\"conspire\": {\"instance_id\": \"front:conspire:line:2\", \"schema_version\": 1}, \"event\": \"cast.cost\", \"handler_id\": \"casting.conspire.fixed-tap.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s12 = parse_casting_conspire_fixed_tap_v1_spec(6, &n12).expect("casting.conspire.fixed-tap.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "casting.conspire.fixed-tap.v1", &n12).expect("dispatch"), Some(W8Bulk2935Spec::CastingConspireFixedTapV1(ref d)) if d == &s12));
        let n13 = sample_payload("{\"action\": \"return_to_owner_battlefield\", \"object\": \"$target.0\", \"op\": \"schedule_fixed_object_action\", \"schema_version\": 13, \"timing\": \"if_target_dies_this_turn\"}");
        let s13 = parse_schedule_fixed_object_action_spec(6, &n13).expect("schedule_fixed_object_action");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "schedule_fixed_object_action", &n13).expect("dispatch"), Some(W8Bulk2935Spec::ScheduleFixedObjectAction(ref d)) if d == &s13));
        let n14 = sample_payload("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": false}");
        let s14 = parse_reanimate_spec(6, &n14).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "reanimate", &n14).expect("dispatch"), Some(W8Bulk2935Spec::Reanimate(ref d)) if d == &s14));
        let n15 = sample_payload("{\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"0\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Insect\"}, \"controller\": \"$controller\", \"name\": \"Insect Token\", \"op\": \"create_token\", \"quantity\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_sacrifice_creature_stat\", \"schema_version\": 9}}");
        let s15 = parse_create_token_spec(6, &n15).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "create_token", &n15).expect("dispatch"), Some(W8Bulk2935Spec::CreateToken(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": \"toughness\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_activation_creature_stat\", \"schema_version\": 13}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s16 = parse_life_84cef34a_spec(6, &n16).expect("life__84cef34a");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "life__84cef34a", &n16).expect("dispatch"), Some(W8Bulk2935Spec::Life84cef34a(ref d)) if d == &s16));
        let n17 = sample_payload("{\"op\": \"set_public_tap_state\", \"set\": {\"controller_relation\": \"target_player\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"$target.0\"}, \"source\": \"$source\", \"tapped\": true, \"target_opponent_nonland_untap_snapshot_version\": 1}");
        let s17 = parse_set_public_tap_state_spec(6, &n17).expect("set_public_tap_state");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "set_public_tap_state", &n17).expect("dispatch"), Some(W8Bulk2935Spec::SetPublicTapState(ref d)) if d == &s17));
        let n18 = sample_payload("{\"ability_scope\": \"all\", \"controller_relation\": \"any\", \"event\": \"activation.permission\", \"handler_id\": \"restriction.activation.fixed-public.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"prevents_untap\": true, \"schema_version\": 1, \"subject_relation\": \"enchanted_object\"}");
        let s18 = parse_restriction_activation_fixed_public_v1_spec(6, &n18).expect("restriction.activation.fixed-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "restriction.activation.fixed-public.v1", &n18).expect("dispatch"), Some(W8Bulk2935Spec::RestrictionActivationFixedPublicV1(ref d)) if d == &s18));
        let n19 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": -1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"toughness\": {\"coefficient\": -1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}");
        let s19 = parse_modify_stats_until_end_of_turn_spec(6, &n19).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "modify_stats_until_end_of_turn", &n19).expect("dispatch"), Some(W8Bulk2935Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s19));
        let n20 = sample_payload("{\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_activation_creature_stat\", \"schema_version\": 13}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s20 = parse_damage_spec(6, &n20).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "damage", &n20).expect("dispatch"), Some(W8Bulk2935Spec::Damage(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"enlist\", \"value\": {\"schema_version\": 1}}, \"handler_id\": \"ability.static.enlist.v1\", \"schema_version\": 1}");
        let s21 = parse_ability_static_enlist_v1_spec(6, &n21).expect("ability.static.enlist.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "ability.static.enlist.v1", &n21).expect("dispatch"), Some(W8Bulk2935Spec::AbilityStaticEnlistV1(ref d)) if d == &s21));
        let n22 = sample_payload("{\"condition\": {\"effect_generated\": true, \"event_controller\": \"source_controller\"}, \"event\": \"token.create\", \"handler_id\": \"replacement.token.quantity.v1\", \"multiplier\": 2, \"schema_version\": 1}");
        let s22 = parse_replacement_token_quantity_v1_spec(6, &n22).expect("replacement.token.quantity.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "replacement.token.quantity.v1", &n22).expect("dispatch"), Some(W8Bulk2935Spec::ReplacementTokenQuantityV1(ref d)) if d == &s22));
        let n23 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"untap\"}");
        let s23 = parse_untap_spec(6, &n23).expect("untap");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "untap", &n23).expect("dispatch"), Some(W8Bulk2935Spec::Untap(ref d)) if d == &s23));
        let n24 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"bird\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-query-grant.v1\", \"modifier\": {\"add_abilities\": [\"Vigilance\"], \"power\": 1, \"toughness\": 1}, \"schema_version\": 1}");
        let s24 = parse_continuous_characteristics_fixed_query_grant_v1_spec(6, &n24).expect("continuous.characteristics.fixed-query-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "continuous.characteristics.fixed-query-grant.v1", &n24).expect("dispatch"), Some(W8Bulk2935Spec::ContinuousCharacteristicsFixedQueryGrantV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"sacrifice\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\", \"planeswalker\"], \"zones\": [\"battlefield\"]}, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"reflexive_program\": {\"effects\": [{\"actor\": \"$controller\", \"count\": 1, \"op\": \"choose_cards_apnap\", \"players\": \"opponents\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"prompt\": \"Choose the required permanent(s) to sacrifice.\", \"then\": \"sacrifice\", \"zone\": \"battlefield\"}], \"kind\": \"reflexive_trigger_program\", \"mechanic_ids\": [\"fixed-affected-player-sacrifice\", \"sacrifice\"], \"schema_version\": 1, \"target_schema\": null}, \"schema_version\": 4}");
        let s25 = parse_offer_optional_mana_payment_84eaac2e_spec(6, &n25).expect("offer_optional_mana_payment__84eaac2e");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_mana_payment__84eaac2e", &n25).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalManaPayment84eaac2e(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"condition\": {\"scopes\": [{\"damage_kind\": \"combat\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"any\", \"source_ref\": null, \"target_characteristics_all\": [], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"any\", \"target_kinds\": [], \"target_ref\": \"$source\"}, \"source_controller_turn_only\": false}]}, \"event\": \"damage\", \"handler_id\": \"prevention.damage.all.v1\", \"modification\": {\"amount\": \"all\"}, \"schema_version\": 1}");
        let s26 = parse_prevention_damage_all_v1_84ee74e9_spec(6, &n26).expect("prevention.damage.all.v1__84ee74e9");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "prevention.damage.all.v1__84ee74e9", &n26).expect("dispatch"), Some(W8Bulk2935Spec::PreventionDamageAllV184ee74e9(ref d)) if d == &s26));
        let n27 = sample_payload("{\"card\": \"$source.zone_object\", \"counter\": \"quest\", \"delta\": -3, \"op\": \"counter\", \"overseer_quest_reflexive_version\": 1, \"source\": \"$source\"}");
        let s27 = parse_counter_spec(6, &n27).expect("counter");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "counter", &n27).expect("dispatch"), Some(W8Bulk2935Spec::Counter(ref d)) if d == &s27));
        let n28 = sample_payload("{\"attack_target\": \"$context.fixed_combat_return\", \"op\": \"ninjutsu_entry\"}");
        let s28 = parse_ninjutsu_entry_spec(6, &n28).expect("ninjutsu_entry");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "ninjutsu_entry", &n28).expect("dispatch"), Some(W8Bulk2935Spec::NinjutsuEntry(ref d)) if d == &s28));
        let n29 = sample_payload("{\"effects\": [{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s29 = parse_offer_optional_effect_84fe1c59_spec(6, &n29).expect("offer_optional_effect__84fe1c59");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_effect__84fe1c59", &n29).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalEffect84fe1c59(ref d)) if d == &s29));
        let n30 = sample_payload("{\"chosen_opponent_hand_surplus_version\": 1, \"op\": \"choose_option\", \"player\": \"$controller\"}");
        let s30 = parse_choose_option_850e2dbd_spec(6, &n30).expect("choose_option__850e2dbd");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "choose_option__850e2dbd", &n30).expect("dispatch"), Some(W8Bulk2935Spec::ChooseOption850e2dbd(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"event\": \"activation.mana_cost.modify\", \"handler_id\": \"modification.activation-cost.targeted-generic.v2\", \"modifier\": {\"ability_scope\": \"equip\", \"controller_relation\": \"source_controller\", \"generic_adjustment\": -2, \"minimum_mana\": 0, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"schema_version\": 2, \"source_is_provider\": false, \"subject_relation\": \"any\", \"target_condition\": {\"controller_relation\": \"any\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"relation\": \"source\"}}, \"schema_version\": 2}");
        let s31 = parse_modification_activation_cost_targeted_generic_v2_spec(6, &n31).expect("modification.activation-cost.targeted-generic.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "modification.activation-cost.targeted-generic.v2", &n31).expect("dispatch"), Some(W8Bulk2935Spec::ModificationActivationCostTargetedGenericV2(ref d)) if d == &s31));
        let n32 = sample_payload("{\"action\": \"observe\", \"inspection\": \"look\", \"op\": \"fixed_hand_inspection\", \"player\": \"$controller\", \"predicate\": null, \"target\": \"$target.0\"}");
        let s32 = parse_fixed_hand_inspection_spec(6, &n32).expect("fixed_hand_inspection");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "fixed_hand_inspection", &n32).expect("dispatch"), Some(W8Bulk2935Spec::FixedHandInspection(ref d)) if d == &s32));
        let n33 = sample_payload("{\"effects\": [{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 2, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"energy\", \"predicate\": null, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}");
        let s33 = parse_offer_optional_mana_payment_8517e5f4_spec(6, &n33).expect("offer_optional_mana_payment__8517e5f4");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_mana_payment__8517e5f4", &n33).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalManaPayment8517e5f4(ref d)) if d == &s33));
        let n34 = sample_payload("{\"delta\": {\"coefficient\": 2, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 2}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s34 = parse_life_851be993_spec(6, &n34).expect("life__851be993");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "life__851be993", &n34).expect("dispatch"), Some(W8Bulk2935Spec::Life851be993(ref d)) if d == &s34));
        let n35 = sample_payload("{\"amount\": 1, \"card\": \"$source\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s35 = parse_place_counters_spec(6, &n35).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "place_counters", &n35).expect("dispatch"), Some(W8Bulk2935Spec::PlaceCounters(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"op\": \"choose_option\", \"options\": [{\"id\": \"W\", \"label\": \"White\"}, {\"id\": \"U\", \"label\": \"Blue\"}, {\"id\": \"B\", \"label\": \"Black\"}, {\"id\": \"R\", \"label\": \"Red\"}, {\"id\": \"G\", \"label\": \"Green\"}], \"player\": \"$controller\", \"prompt\": \"Choose a protection color.\", \"then_by_choice\": {\"B\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"B\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"G\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"G\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"R\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"R\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"U\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"U\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"W\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"W\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}]}}");
        let s36 = parse_choose_option_8524a6a9_spec(6, &n36).expect("choose_option__8524a6a9");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "choose_option__8524a6a9", &n36).expect("dispatch"), Some(W8Bulk2935Spec::ChooseOption8524a6a9(ref d)) if d == &s36));
        let n37 = sample_payload("{\"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}, {\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s37 = parse_offer_optional_effect_852621bf_spec(6, &n37).expect("offer_optional_effect__852621bf");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_effect__852621bf", &n37).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalEffect852621bf(ref d)) if d == &s37));
        let n38 = sample_payload("{\"effects\": [{\"destination\": \"battlefield\", \"graveyard_aura_entry\": {\"logical_object_id\": \"$context.card_object_identity\", \"ref\": \"$context.card\"}, \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s38 = parse_offer_optional_effect_85271333_spec(6, &n38).expect("offer_optional_effect__85271333");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_effect__85271333", &n38).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalEffect85271333(ref d)) if d == &s38));
        let n39 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [\"Double Strike\"], \"power\": 0, \"toughness\": 0}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"controller_committed_crime_this_turn\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}");
        let s39 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n39).expect("continuous.characteristics.fixed-public-state.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "continuous.characteristics.fixed-public-state.v1", &n39).expect("dispatch"), Some(W8Bulk2935Spec::ContinuousCharacteristicsFixedPublicStateV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"op\": \"p2_b4_56_widespread_panic\", \"p2_b4_56_version\": 1, \"player\": \"$controller\"}");
        let s40 = parse_p2_b4_56_widespread_panic_spec(6, &n40).expect("p2_b4_56_widespread_panic");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "p2_b4_56_widespread_panic", &n40).expect("dispatch"), Some(W8Bulk2935Spec::P2B456WidespreadPanic(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"effects\": [{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"return_permanent_targets_to_owner_hand\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s41 = parse_offer_optional_effect_853ef032_spec(6, &n41).expect("offer_optional_effect__853ef032");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "offer_optional_effect__853ef032", &n41).expect("dispatch"), Some(W8Bulk2935Spec::OfferOptionalEffect853ef032(ref d)) if d == &s41));
        let n42 = sample_payload("{\"condition\": {\"scopes\": [{\"application_group\": \"dealt_to_and_by\", \"damage_kind\": \"combat\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"any\", \"source_ref\": null, \"target_characteristics_all\": [\"creature\"], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"source_controller\", \"target_kinds\": [\"permanent\"], \"target_ref\": null}, \"source_controller_turn_only\": false}, {\"application_group\": \"dealt_to_and_by\", \"damage_kind\": \"combat\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [\"creature\"], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"source_controller\", \"source_ref\": null, \"target_characteristics_all\": [], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"any\", \"target_kinds\": [], \"target_ref\": null}, \"source_controller_turn_only\": false}]}, \"event\": \"damage\", \"handler_id\": \"prevention.damage.all.v1\", \"modification\": {\"amount\": \"all\"}, \"schema_version\": 1}");
        let s42 = parse_prevention_damage_all_v1_854ef7c2_spec(6, &n42).expect("prevention.damage.all.v1__854ef7c2");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "prevention.damage.all.v1__854ef7c2", &n42).expect("dispatch"), Some(W8Bulk2935Spec::PreventionDamageAllV1854ef7c2(ref d)) if d == &s42));
        let n43 = sample_payload("{\"cast_fact\": \"$context.kicked\", \"condition\": {\"kind\": \"kicked_cast\", \"schema_version\": 1}, \"effects\": [{\"amount\": 4, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"mechanic_ids\": [\"cr-120-damage\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"otherwise_mechanic_ids\": [\"cr-120-damage\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 5}");
        let s43 = parse_apply_if_public_condition_spec(6, &n43).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "apply_if_public_condition", &n43).expect("dispatch"), Some(W8Bulk2935Spec::ApplyIfPublicCondition(ref d)) if d == &s43));
        let n44 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 1, \"kind\": \"discard_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": \"$actor\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"zone\": \"hand\"}], \"cost_text\": \"{B}, {T}, Discard a card\", \"effect_text\": \"Add {B}{B}{B}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 3, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{B}, {T}, Discard a card: Add {B}{B}{B}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.selected-cost.v3\", \"schema_version\": 3}");
        let s44 = parse_ability_activated_mana_selected_cost_v3_spec(6, &n44).expect("ability.activated.mana.selected-cost.v3");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "ability.activated.mana.selected-cost.v3", &n44).expect("dispatch"), Some(W8Bulk2935Spec::AbilityActivatedManaSelectedCostV3(ref d)) if d == &s44));
        let n45 = sample_payload("{\"amount\": 1, \"op\": \"amass\", \"subtype\": \"Zombie\"}");
        let s45 = parse_amass_spec(6, &n45).expect("amass");
        assert!(matches!(dispatch_w8_bulk_2_9_35(6, "amass", &n45).expect("dispatch"), Some(W8Bulk2935Spec::Amass(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"reflexive_program\": {\"effects\": [{\"op\": \"choose_option\", \"options\": [{\"id\": \"tap\", \"label\": \"Tap\"}, {\"id\": \"untap\", \"label\": \"Untap\"}, {\"id\": \"decline\", \"label\": \"Leave unchanged\"}], \"player\": \"$controller\", \"prompt\": \"Tap, untap, or leave the target unchanged.\", \"then_by_choice\": {\"decline\": [], \"tap\": [{\"card\": \"$target.0\", \"op\": \"tap\"}], \"untap\": [{\"card\": \"$target.0\", \"op\": \"untap\"}]}}], \"kind\": \"reflexive_trigger_program\", \"mechanic_ids\": [\"tap-and-untap\", \"cr-115-targets\"], \"schema_version\": 1, \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}, \"schema_version\": 4}");
        assert!(parse_offer_optional_mana_payment_846887e4_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_35(5, "offer_optional_mana_payment__846887e4", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_offer_optional_mana_payment_846887e4_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("cost");
        assert!(parse_offer_optional_mana_payment_846887e4_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_offer_optional_mana_payment_846887e4_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_35(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
