//! W8_HOOKLIST:
//! Additive Wave 8X-8 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 26)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `6` or `7`,
//! sorted by `oracle_id` ascending, slice `[135:180]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_08_bulk_2_9_26.json`).
//!
//! Covered families (45 total):
//!  1. `fixed_library_selection` (`FixedLibrarySelectionSpec`) — Kavu Howler (635c0a7d-d832-4c10-a5f0-9cde19152cbb)
//!  2. `printed-keyword-list-v1__635fe908` (`PrintedKeywordListV1635fe908Spec`) — Angel of Vitality (635fe908-6f58-4c9e-ac55-0775a7c6f278)
//!  3. `ability.static.enchant.v1__63625b26` (`AbilityStaticEnchantV163625b26Spec`) — Lignify (63625b26-3a19-4c3c-b18a-91247bb2a40c)
//!  4. `ability.static.declaration-cost.v1` (`AbilityStaticDeclarationCostV1Spec`) — Qal Sisma Behemoth (636e9863-29ac-476a-86db-d8f73b4adbf4)
//!  5. `modify_stats_until_end_of_turn__63701aa6` (`ModifyStatsUntilEndOfTurn63701aa6Spec`) — Unnatural Endurance (63701aa6-d3b8-4af2-96a4-2dec27d6a661)
//!  6. `ability.activated.mana.fixed-output.v1__63765157` (`AbilityActivatedManaFixedOutputV163765157Spec`) — Unfathomable Truths (63765157-e2ba-4cec-9501-8a405259de5b)
//!  7. `ability.static.declaration-restriction.v1__637a10e8` (`AbilityStaticDeclarationRestrictionV1637a10e8Spec`) — Armored Galleon (637a10e8-4384-49a0-ad78-03da8930811e)
//!  8. `fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1` (`FixedNonrepeatingModal64acd60cbc2fb5ddV1Spec`) — Klauth's Will (639926c1-c4b4-4a49-b125-0e1b584c5bb8)
//!  9. `continuous.ability.fixed-query-keyword-grant.v1` (`ContinuousAbilityFixedQueryKeywordGrantV1Spec`) — Darksteel Splicer (63a0f0a2-bafc-4cd0-a4ed-42ce58cd3e9b)
//! 10. `ability.static.colorless-characteristic-definition.v1` (`AbilityStaticColorlessCharacteristicDefinitionV1Spec`) — Sowing Mycospawn (63a19c7c-49d7-4b75-aac8-d0ff36c45fb8)
//! 11. `activation.catalog.pinned.v1__63a37c08` (`ActivationCatalogPinnedV163a37c08Spec`) — Ulvenwald Tracker (63a37c08-7e38-4fe2-9a71-cc4604c4f831)
//! 12. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) — Final Flourish (63a85361-56bc-4209-aea8-b49319bc7b92)
//! 13. `activation.catalog.pinned.v1__63afc3d1` (`ActivationCatalogPinnedV163afc3d1Spec`) — Mishra's Bauble (63afc3d1-7653-476e-838f-fc18d4a62a21)
//! 14. `damage` (`DamageSpec`) — Ankh of Mishra (63c1eda1-3e6f-4e9c-adf3-a43164df98bb)
//! 15. `ability.activated.mana.fixed-output.v1__63dfe794` (`AbilityActivatedManaFixedOutputV163dfe794Spec`) — Arena of Glory (63dfe794-5f56-41ec-9883-5523b41cc3e0)
//! 16. `activation.catalog.pinned.v1__63e0f03f` (`ActivationCatalogPinnedV163e0f03fSpec`) — Daughter of the Deep (63e0f03f-16da-4c09-ad03-8945f660942d)
//! 17. `create_token` (`CreateTokenSpec`) — Hermes, Overseer of Elpis (63e2cba7-ec1a-44bf-b915-d2ae75851430)
//! 18. `activation.catalog.pinned.v1__63e596a2` (`ActivationCatalogPinnedV163e596a2Spec`) — Heliod, Sun-Crowned (63e596a2-9126-4af6-8782-c38687d664ad)
//! 19. `activation.catalog.pinned.v1__63e6c80a` (`ActivationCatalogPinnedV163e6c80aSpec`) — Bride's Gown (63e6c80a-a7c7-4c98-b760-271c36425dd1)
//! 20. `printed-keyword-list-v1__63e6cb7d` (`PrintedKeywordListV163e6cb7dSpec`) — Massacre Girl (63e6cb7d-cc27-4200-85fc-ff6472318c1a)
//! 21. `activation.catalog.pinned.v1__63e86054` (`ActivationCatalogPinnedV163e86054Spec`) — Gilt-Blade Prowler (63e86054-5e9c-48fe-92a1-b71aeb6ee57f)
//! 22. `apply_source_characteristics_until_end_of_turn__63e8ac70` (`ApplySourceCharacteristicsUntilEndOfTurn63e8ac70Spec`) — Tuya Bearclaw (63e8ac70-0ec3-4bef-832f-e3f4c8a692ad)
//! 23. `activation.catalog.pinned.v1__63ec8167` (`ActivationCatalogPinnedV163ec8167Spec`) — Noble Vestige (63ec8167-2dc3-49a6-a7ed-6b1474bbda2c)
//! 24. `surveil` (`SurveilSpec`) — Wary Farmer (63eed1f5-442f-433d-989c-397b88543162)
//! 25. `ability.trigger.bushido.v1` (`AbilityTriggerBushidoV1Spec`) — Sokenzan Renegade (63f414ed-01f4-428a-b65f-5c640679d5ef)
//! 26. `ability.static.flash.v1__6401d0ae` (`AbilityStaticFlashV16401d0aeSpec`) — Accelerated Evolution (6401d0ae-4635-497d-91ef-ce2eabefb893)
//! 27. `delayed_trigger` (`DelayedTriggerSpec`) — Synthetic Destiny (640a7d2c-42c4-4ea7-bd5b-72f12a65785e)
//! 28. `ability.static.declaration-restriction.v1__6410e2bb` (`AbilityStaticDeclarationRestrictionV16410e2bbSpec`) — Steelclad Serpent (6410e2bb-5ae6-4190-8b4a-6b2d5c9dff8d)
//! 29. `p2_b7_40_savra_black_sacrifice` (`P2B740SavraBlackSacrificeSpec`) — Savra, Queen of the Golgari (641db975-cf94-44c6-a391-f540a952e0d8)
//! 30. `apply_source_characteristics_until_end_of_turn__64296644` (`ApplySourceCharacteristicsUntilEndOfTurn64296644Spec`) — Traitor's Clutch (64296644-70f3-4698-923f-0794fe5d0d2b)
//! 31. `activation.catalog.pinned.v1__642bbdf6` (`ActivationCatalogPinnedV1642bbdf6Spec`) — Nylea, Keen-Eyed (642bbdf6-9a8c-4158-83c8-d59feb49101b)
//! 32. `mill` (`MillSpec`) — Dread Summons (642fa01d-025e-44dd-8360-5325e5a28282)
//! 33. `exile_permanent` (`ExilePermanentSpec`) — Pillar of Light (643c1ee3-a653-4a6c-b705-a61f3b67e38c)
//! 34. `activation.catalog.pinned.v1__643ddf81` (`ActivationCatalogPinnedV1643ddf81Spec`) — Synod Sanctum (643ddf81-bbd3-4398-b5a7-1169c6e2b081)
//! 35. `ability.static.flash.v1__6441456a` (`AbilityStaticFlashV16441456aSpec`) — Triclopean Sight (6441456a-cc20-48bb-95e9-c981fea8ea98)
//! 36. `create_token_then_counters` (`CreateTokenThenCountersSpec`) — Fractal Anomaly (644379e7-782e-48e1-9b47-c4dc62e62d85)
//! 37. `modify_stats_until_end_of_turn__64446130` (`ModifyStatsUntilEndOfTurn64446130Spec`) — Darkblast (64446130-46d0-4129-a718-ed6a04218100)
//! 38. `choose_option` (`ChooseOptionSpec`) — Book Burning (644a8946-4890-4c2b-978f-02eedc95b5ad)
//! 39. `activation.catalog.pinned.v1__644b7aba` (`ActivationCatalogPinnedV1644b7abaSpec`) — Outrider en-Kor (644b7aba-a7b8-4861-9e83-73329cf85be2)
//! 40. `printed-keyword-list-v1__644c785d` (`PrintedKeywordListV1644c785dSpec`) — Bladegraft Aspirant (644c785d-3061-44bc-9f78-bc939c565bf4)
//! 41. `ability.static.trigger-participation.v2` (`AbilityStaticTriggerParticipationV2Spec`) — Teysa Karlov (644eeefd-e684-4ca8-8aef-a892ca130c07)
//! 42. `apply_source_characteristics_until_end_of_turn__6452b6a6` (`ApplySourceCharacteristicsUntilEndOfTurn6452b6a6Spec`) — Thoughtlace (6452b6a6-6235-46a3-a712-a26592450438)
//! 43. `ability.static.start-your-engines.v1` (`AbilityStaticStartYourEnginesV1Spec`) — Vnwxt, Verbose Host (6454c457-a278-431a-9e8d-bfd1a966bdde)
//! 44. `ability.static.enchant.v1__645a4dee` (`AbilityStaticEnchantV1645a4deeSpec`) — Glistening Oil (645a4dee-a4e0-4850-a781-522aa718827f)
//! 45. `ability.static.declaration-restriction.v1__645a5619` (`AbilityStaticDeclarationRestrictionV1645a5619Spec`) — Species 8472 (645a5619-d0b2-4153-aae0-ca2adc6f5e3d)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_26;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_26_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_26::dispatch_w8_bulk_2_9_26`
//!      (or directly to `super::w8_bulk_2_9_26::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_26_SCHEMA_VERSION: u16 = 6;

const K01_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const K02_PRINTED_KEYWORD_LIST_V1_635FE908_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K03_ABILITY_STATIC_ENCHANT_V1_63625B26_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K04_ABILITY_STATIC_DECLARATION_COST_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K05_MODIFY_STATS_UNTIL_END_OF_TURN_63701AA6_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_63765157_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K07_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_637A10E8_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K08_FIXED_NONREPEATING_MODAL_64ACD60CBC2FB5DD_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K09_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K10_ABILITY_STATIC_COLORLESS_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K11_ACTIVATION_CATALOG_PINNED_V1_63A37C08_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K12_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K13_ACTIVATION_CATALOG_PINNED_V1_63AFC3D1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K14_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K15_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_63DFE794_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K16_ACTIVATION_CATALOG_PINNED_V1_63E0F03F_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K17_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K18_ACTIVATION_CATALOG_PINNED_V1_63E596A2_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K19_ACTIVATION_CATALOG_PINNED_V1_63E6C80A_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K20_PRINTED_KEYWORD_LIST_V1_63E6CB7D_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K21_ACTIVATION_CATALOG_PINNED_V1_63E86054_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K22_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_63E8AC70_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K23_ACTIVATION_CATALOG_PINNED_V1_63EC8167_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K24_SURVEIL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K25_ABILITY_TRIGGER_BUSHIDO_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K26_ABILITY_STATIC_FLASH_V1_6401D0AE_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K27_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["exile_count_reveal_v1", "op"];
const K28_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_6410E2BB_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K29_P2_B7_40_SAVRA_BLACK_SACRIFICE_EXACT_KEYS: &[&str] = &["op", "p2_b7_40_version", "player"];
const K30_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_64296644_EXACT_KEYS: &[&str] = &["card", "color_mode", "colors", "duration", "op", "schema_version"];
const K31_ACTIVATION_CATALOG_PINNED_V1_642BBDF6_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K32_MILL_EXACT_KEYS: &[&str] = &["count", "followup", "op", "scope"];
const K33_EXILE_PERMANENT_EXACT_KEYS: &[&str] = &["card", "op"];
const K34_ACTIVATION_CATALOG_PINNED_V1_643DDF81_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K35_ABILITY_STATIC_FLASH_V1_6441456A_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K36_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "schema_version", "source", "token", "token_mechanics"];
const K37_MODIFY_STATS_UNTIL_END_OF_TURN_64446130_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K38_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["collective_source_damage", "op", "options", "player", "prompt", "result"];
const K39_ACTIVATION_CATALOG_PINNED_V1_644B7ABA_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K40_PRINTED_KEYWORD_LIST_V1_644C785D_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K41_ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K42_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_6452B6A6_EXACT_KEYS: &[&str] = &["card", "colors", "duration", "op", "schema_version"];
const K43_ABILITY_STATIC_START_YOUR_ENGINES_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K44_ABILITY_STATIC_ENCHANT_V1_645A4DEE_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K45_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_645A5619_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpecPredicateGroupsItemItem2 {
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
    pub state_predicate: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Vec<FixedLibrarySelectionSpecPredicateGroupsItemItem2>>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: PrintedKeywordListV1635fe908SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1635fe908SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1635fe908Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: PrintedKeywordListV1635fe908SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1635fe908SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1635fe908SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1635fe908SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV163625b26SpecFragmentValue {
    pub controller_relation: String,
    pub object_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV163625b26SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantV163625b26SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV163625b26Spec {
    pub event: String,
    pub fragment: AbilityStaticEnchantV163625b26SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationCostV1SpecFragmentValueMana {
    #[serde(rename = "GENERIC")]
    pub generic: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationCostV1SpecFragmentValue {
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub mana: AbilityStaticDeclarationCostV1SpecFragmentValueMana,
    pub printed_cost: String,
    pub scope: String,
    pub source_condition: Option<Value>,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationCostV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationCostV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationCostV1Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationCostV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurn63701aa6Spec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV163765157SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV163765157SpecAbilityModesItem2Bundle {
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
pub struct AbilityActivatedManaFixedOutputV163765157SpecAbilityModesItem2 {
    pub bundle: AbilityActivatedManaFixedOutputV163765157SpecAbilityModesItem2Bundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV163765157SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV163765157SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV163765157SpecAbilityModesItem2>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV163765157Spec {
    pub ability: AbilityActivatedManaFixedOutputV163765157SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueConditionPredicatesAnyItem2 {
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
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueCondition {
    pub compare_player: Option<Value>,
    pub exclude_source: bool,
    pub kind: String,
    pub maximum: Option<Value>,
    pub minimum: i64,
    pub player: String,
    pub predicates_any: Vec<AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueConditionPredicatesAnyItem2>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueMatching {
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
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueOpposing {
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
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueSubject {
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
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueCondition,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueOpposing,
    pub option_relation: Option<Value>,
    pub scope: String,
    pub subject: AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValueSubject,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1637a10e8SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRestrictionV1637a10e8SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1637a10e8Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRestrictionV1637a10e8SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2Amount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2GroupsItem2Query {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<String>,
    pub known_to_actor: Option<Value>,
    pub minimum_color_count: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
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
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2GroupsItem2 {
    pub controller_relation: String,
    pub kind: String,
    pub query: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2GroupsItem2Query,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2 {
    pub amount: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2Amount,
    pub groups: Vec<FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2DefinitionEffectsItem2GroupsItem2>,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2Definition {
    Mode1(FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1),
    Mode2(FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2 {
    pub definition: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2Definition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsCastModeLimit {
    pub condition: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2Amount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2GroupsItem2Query {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<String>,
    pub known_to_actor: Option<Value>,
    pub minimum_color_count: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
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
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2GroupsItem2 {
    pub controller_relation: String,
    pub kind: String,
    pub query: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2GroupsItem2Query,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2 {
    pub amount: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2Amount,
    pub groups: Vec<FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2GroupsItem2>,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1 {
    pub effects: Vec<FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1EffectsItem2>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2EffectsItem2MaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2EffectsItem2 {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2EffectsItem2MaximumTargets,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2GroupsItem2CountParameter {
    pub parameter: String,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2GroupsItem2 {
    pub categories: Vec<String>,
    pub count_parameter: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2GroupsItem2CountParameter,
    pub id: String,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2 {
    pub effects: Vec<FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2EffectsItem2>,
    pub group_scope: String,
    pub groups: Vec<FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2GroupsItem2>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModes {
    pub mode_1: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode1,
    pub mode_2: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargets {
    pub cast_mode_limit: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsCastModeLimit,
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal64acd60cbc2fb5ddV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecModesItem2>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTargets,
    pub timing_permissions: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedNonrepeatingModal64acd60cbc2fb5ddV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecModifier {
    pub add_abilities: Vec<String>,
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
pub struct AbilityStaticColorlessCharacteristicDefinitionV1SpecFragmentValue {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticColorlessCharacteristicDefinitionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticColorlessCharacteristicDefinitionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticColorlessCharacteristicDefinitionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticColorlessCharacteristicDefinitionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163a37c08SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163a37c08SpecAbilityTargetSchemaGroupsItem2 {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub id: String,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163a37c08SpecAbilityTargetSchema {
    pub globally_distinct: bool,
    pub groups: Vec<ActivationCatalogPinnedV163a37c08SpecAbilityTargetSchemaGroupsItem2>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163a37c08SpecAbility {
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
    pub mana: ActivationCatalogPinnedV163a37c08SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV163a37c08SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163a37c08Spec {
    pub ability: ActivationCatalogPinnedV163a37c08SpecAbility,
    pub event: String,
    pub handler_id: String,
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
pub struct ApplyIfPublicConditionSpecEffectsItem2 {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem2 {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<ApplyIfPublicConditionSpecEffectsItem2>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicConditionSpecOtherwiseEffectsItem2>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163afc3d1SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163afc3d1SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163afc3d1SpecAbility {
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
    pub mana: ActivationCatalogPinnedV163afc3d1SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV163afc3d1SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163afc3d1Spec {
    pub ability: ActivationCatalogPinnedV163afc3d1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecTarget {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: DamageSpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV163dfe794SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV163dfe794SpecAbilityModesItem2Bundle {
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
pub struct AbilityActivatedManaFixedOutputV163dfe794SpecAbilityModesItem2 {
    pub bundle: AbilityActivatedManaFixedOutputV163dfe794SpecAbilityModesItem2Bundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV163dfe794SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV163dfe794SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV163dfe794SpecAbilityModesItem2>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV163dfe794Spec {
    pub ability: AbilityActivatedManaFixedOutputV163dfe794SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e0f03fSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163e0f03fSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub subtypes_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e0f03fSpecAbility {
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
    pub mana: ActivationCatalogPinnedV163e0f03fSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV163e0f03fSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e0f03fSpec {
    pub ability: ActivationCatalogPinnedV163e0f03fSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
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
pub struct ActivationCatalogPinnedV163e596a2SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163e596a2SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub source_exclusion: bool,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e596a2SpecAbility {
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
    pub mana: ActivationCatalogPinnedV163e596a2SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV163e596a2SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e596a2Spec {
    pub ability: ActivationCatalogPinnedV163e596a2SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e6c80aSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163e6c80aSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller: String,
    pub count: i64,
    pub creature: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e6c80aSpecAbility {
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
    pub mana: ActivationCatalogPinnedV163e6c80aSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV163e6c80aSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e6c80aSpec {
    pub ability: ActivationCatalogPinnedV163e6c80aSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: PrintedKeywordListV163e6cb7dSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV163e6cb7dSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV163e6cb7dSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: PrintedKeywordListV163e6cb7dSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV163e6cb7dSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV163e6cb7dSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV163e6cb7dSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e86054SpecAbilityActivationConditionsItem2ConditionHistoryQuery {
    pub event: String,
    pub excluded_types: Vec<Value>,
    pub reduction: String,
    pub relation: String,
    pub schema_version: i64,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e86054SpecAbilityActivationConditionsItem2Condition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub history_query: ActivationCatalogPinnedV163e86054SpecAbilityActivationConditionsItem2ConditionHistoryQuery,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e86054SpecAbilityActivationConditionsItem2 {
    pub condition: ActivationCatalogPinnedV163e86054SpecAbilityActivationConditionsItem2Condition,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163e86054SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163e86054SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<ActivationCatalogPinnedV163e86054SpecAbilityActivationConditionsItem2>,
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
    pub mana: ActivationCatalogPinnedV163e86054SpecAbilityMana,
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
pub struct ActivationCatalogPinnedV163e86054Spec {
    pub ability: ActivationCatalogPinnedV163e86054SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecPowerAggregateQuery {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecPowerAggregate {
    pub characteristic: String,
    pub controller_relation: String,
    pub query: ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecPowerAggregateQuery,
    pub reduction: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecPower {
    pub aggregate: ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecPowerAggregate,
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecToughnessAggregateQuery {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecToughnessAggregate {
    pub characteristic: String,
    pub controller_relation: String,
    pub query: ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecToughnessAggregateQuery,
    pub reduction: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecToughness {
    pub aggregate: ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecToughnessAggregate,
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn63e8ac70Spec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurn63e8ac70SpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163ec8167SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV163ec8167SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub predicate: String,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163ec8167SpecAbility {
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
    pub mana: ActivationCatalogPinnedV163ec8167SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV163ec8167SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV163ec8167Spec {
    pub ability: ActivationCatalogPinnedV163ec8167SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurveilSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBushidoV1SpecFragmentValue {
    pub amount: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBushidoV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerBushidoV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBushidoV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerBushidoV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV16401d0aeSpecPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV16401d0aeSpec {
    pub event: String,
    pub handler_id: String,
    pub permission: AbilityStaticFlashV16401d0aeSpecPermission,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub exile_count_reveal_v1: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueConditionPredicatesAnyItem2 {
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
    pub types_any: Vec<String>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueCondition {
    pub compare_player: Option<Value>,
    pub exclude_source: bool,
    pub kind: String,
    pub maximum: Option<Value>,
    pub minimum: i64,
    pub player: String,
    pub predicates_any: Vec<AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueConditionPredicatesAnyItem2>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueMatching {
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
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueOpposing {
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
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueSubject {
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
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueCondition,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueOpposing,
    pub option_relation: Option<Value>,
    pub scope: String,
    pub subject: AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValueSubject,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRestrictionV16410e2bbSpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV16410e2bbSpec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRestrictionV16410e2bbSpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B740SavraBlackSacrificeSpec {
    pub op: String,
    pub p2_b7_40_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn64296644Spec {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1642bbdf6SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV1642bbdf6SpecAbility {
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
    pub mana: ActivationCatalogPinnedV1642bbdf6SpecAbilityMana,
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
pub struct ActivationCatalogPinnedV1642bbdf6Spec {
    pub ability: ActivationCatalogPinnedV1642bbdf6SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecCount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecFollowupTokenCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecFollowupToken {
    pub characteristics: MillSpecFollowupTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecFollowup {
    pub schema_version: i64,
    pub token: MillSpecFollowupToken,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: MillSpecCount,
    pub followup: MillSpecFollowup,
    pub op: String,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1643ddf81SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV1643ddf81SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1643ddf81SpecAbility {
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
    pub mana: ActivationCatalogPinnedV1643ddf81SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV1643ddf81SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1643ddf81Spec {
    pub ability: ActivationCatalogPinnedV1643ddf81SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV16441456aSpecPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV16441456aSpec {
    pub event: String,
    pub handler_id: String,
    pub permission: AbilityStaticFlashV16441456aSpecPermission,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecAmount {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: String,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecTokenCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecToken {
    pub characteristics: CreateTokenThenCountersSpecTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpec {
    pub amount: CreateTokenThenCountersSpecAmount,
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: CreateTokenThenCountersSpecToken,
    pub token_mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurn64446130Spec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecCollectiveSourceDamage {
    pub amount: i64,
    pub audience: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecOptionsItem2 {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecResult {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub collective_source_damage: ChooseOptionSpecCollectiveSourceDamage,
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem2>,
    pub player: String,
    pub prompt: String,
    pub result: ChooseOptionSpecResult,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1644b7abaSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV1644b7abaSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1644b7abaSpecAbility {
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
    pub mana: ActivationCatalogPinnedV1644b7abaSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV1644b7abaSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1644b7abaSpec {
    pub ability: ActivationCatalogPinnedV1644b7abaSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: PrintedKeywordListV1644c785dSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1644c785dSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1644c785dSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: PrintedKeywordListV1644c785dSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1644c785dSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1644c785dSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1644c785dSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2SpecFragmentValue {
    pub predicate: String,
    pub rule: String,
    pub schema_version: i64,
    pub subtype: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2SpecFragment {
    pub kind: String,
    pub value: AbilityStaticTriggerParticipationV2SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2Spec {
    pub event: String,
    pub fragment: AbilityStaticTriggerParticipationV2SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn6452b6a6Spec {
    pub card: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticStartYourEnginesV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1645a4deeSpecFragmentValue {
    pub controller_relation: String,
    pub object_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1645a4deeSpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantV1645a4deeSpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1645a4deeSpec {
    pub event: String,
    pub fragment: AbilityStaticEnchantV1645a4deeSpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValueMatching {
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
pub struct AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValueOpposing {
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
pub struct AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValueSubject {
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
    pub types_any: Vec<String>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: Option<Value>,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValueOpposing,
    pub option_relation: Option<Value>,
    pub scope: String,
    pub subject: AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValueSubject,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1645a5619SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRestrictionV1645a5619SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1645a5619Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRestrictionV1645a5619SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::fixed_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::fixed_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::fixed_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_FIXED_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::fixed_library_selection: missing string op"))?;
    if tag_value != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::fixed_library_selection: expected op fixed_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::fixed_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_635fe908_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1635fe908Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__635fe908: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::printed-keyword-list-v1__635fe908: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_PRINTED_KEYWORD_LIST_V1_635FE908_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__635fe908: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_PRINTED_KEYWORD_LIST_V1_635FE908_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::printed-keyword-list-v1__635fe908: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__635fe908: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1635fe908Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::printed-keyword-list-v1__635fe908: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enchant_v1_63625b26_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantV163625b26Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.enchant.v1__63625b26: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.enchant.v1__63625b26: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_ABILITY_STATIC_ENCHANT_V1_63625B26_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.enchant.v1__63625b26: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_ABILITY_STATIC_ENCHANT_V1_63625B26_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.enchant.v1__63625b26: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.enchant.v1__63625b26: expected handler_id ability.static.enchant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantV163625b26Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.enchant.v1__63625b26: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_cost_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationCostV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-cost.v1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-cost.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_ABILITY_STATIC_DECLARATION_COST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-cost.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_ABILITY_STATIC_DECLARATION_COST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-cost.v1: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-cost.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-cost.v1: expected handler_id ability.static.declaration-cost.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationCostV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.declaration-cost.v1: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_63701aa6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurn63701aa6Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::modify_stats_until_end_of_turn__63701aa6: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::modify_stats_until_end_of_turn__63701aa6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_MODIFY_STATS_UNTIL_END_OF_TURN_63701AA6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::modify_stats_until_end_of_turn__63701aa6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_MODIFY_STATS_UNTIL_END_OF_TURN_63701AA6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::modify_stats_until_end_of_turn__63701aa6: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::modify_stats_until_end_of_turn__63701aa6: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurn63701aa6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::modify_stats_until_end_of_turn__63701aa6: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_63765157_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV163765157Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63765157: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63765157: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_63765157_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63765157: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_63765157_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63765157: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63765157: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV163765157Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63765157: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_637a10e8_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1637a10e8Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__637a10e8: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__637a10e8: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_637A10E8_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__637a10e8: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_637A10E8_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__637a10e8: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__637a10e8: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1637a10e8Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__637a10e8: invalid spec: {err}"))
    })
}

pub fn parse_fixed_nonrepeating_modal_64acd60cbc2fb5dd_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedNonrepeatingModal64acd60cbc2fb5ddV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_FIXED_NONREPEATING_MODAL_64ACD60CBC2FB5DD_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_FIXED_NONREPEATING_MODAL_64ACD60CBC2FB5DD_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1: missing string ability_id"))?;
    if tag_value != "spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1: expected ability_id spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedNonrepeatingModal64acd60cbc2fb5ddV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::continuous.ability.fixed-query-keyword-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::continuous.ability.fixed-query-keyword-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::continuous.ability.fixed-query-keyword-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::continuous.ability.fixed-query-keyword-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-keyword-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::continuous.ability.fixed-query-keyword-grant.v1: expected handler_id continuous.ability.fixed-query-keyword-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryKeywordGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::continuous.ability.fixed-query-keyword-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_colorless_characteristic_definition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticColorlessCharacteristicDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.colorless-characteristic-definition.v1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.colorless-characteristic-definition.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_ABILITY_STATIC_COLORLESS_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.colorless-characteristic-definition.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_ABILITY_STATIC_COLORLESS_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.colorless-characteristic-definition.v1: missing string handler_id"))?;
    if tag_value != "ability.static.colorless-characteristic-definition.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.colorless-characteristic-definition.v1: expected handler_id ability.static.colorless-characteristic-definition.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticColorlessCharacteristicDefinitionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.colorless-characteristic-definition.v1: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63a37c08_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163a37c08Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63a37c08: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63a37c08: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_ACTIVATION_CATALOG_PINNED_V1_63A37C08_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63a37c08: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_ACTIVATION_CATALOG_PINNED_V1_63A37C08_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63a37c08: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63a37c08: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163a37c08Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63a37c08: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_if_public_condition: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::apply_if_public_condition: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_if_public_condition: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63afc3d1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163afc3d1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63afc3d1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63afc3d1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_ACTIVATION_CATALOG_PINNED_V1_63AFC3D1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63afc3d1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_ACTIVATION_CATALOG_PINNED_V1_63AFC3D1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63afc3d1: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63afc3d1: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163afc3d1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63afc3d1: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::damage: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::damage: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_63dfe794_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV163dfe794Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63dfe794: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63dfe794: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_63DFE794_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63dfe794: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_63DFE794_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63dfe794: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63dfe794: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV163dfe794Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.activated.mana.fixed-output.v1__63dfe794: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63e0f03f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163e0f03fSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e0f03f: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e0f03f: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_ACTIVATION_CATALOG_PINNED_V1_63E0F03F_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e0f03f: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_ACTIVATION_CATALOG_PINNED_V1_63E0F03F_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e0f03f: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e0f03f: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163e0f03fSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e0f03f: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::create_token: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::create_token: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::create_token: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::create_token: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63e596a2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163e596a2Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e596a2: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e596a2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_ACTIVATION_CATALOG_PINNED_V1_63E596A2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e596a2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_ACTIVATION_CATALOG_PINNED_V1_63E596A2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e596a2: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e596a2: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163e596a2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e596a2: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63e6c80a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163e6c80aSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e6c80a: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e6c80a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_ACTIVATION_CATALOG_PINNED_V1_63E6C80A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e6c80a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_ACTIVATION_CATALOG_PINNED_V1_63E6C80A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e6c80a: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e6c80a: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163e6c80aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e6c80a: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_63e6cb7d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV163e6cb7dSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__63e6cb7d: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::printed-keyword-list-v1__63e6cb7d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_PRINTED_KEYWORD_LIST_V1_63E6CB7D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__63e6cb7d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_PRINTED_KEYWORD_LIST_V1_63E6CB7D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::printed-keyword-list-v1__63e6cb7d: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__63e6cb7d: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV163e6cb7dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::printed-keyword-list-v1__63e6cb7d: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63e86054_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163e86054Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e86054: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e86054: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_ACTIVATION_CATALOG_PINNED_V1_63E86054_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e86054: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_ACTIVATION_CATALOG_PINNED_V1_63E86054_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e86054: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63e86054: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163e86054Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63e86054: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_63e8ac70_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn63e8ac70Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__63e8ac70: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__63e8ac70: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_63E8AC70_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__63e8ac70: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_63E8AC70_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__63e8ac70: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__63e8ac70: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn63e8ac70Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__63e8ac70: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_63ec8167_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV163ec8167Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63ec8167: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63ec8167: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_ACTIVATION_CATALOG_PINNED_V1_63EC8167_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63ec8167: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_ACTIVATION_CATALOG_PINNED_V1_63EC8167_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__63ec8167: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__63ec8167: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV163ec8167Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__63ec8167: invalid spec: {err}"))
    })
}

pub fn parse_surveil_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SurveilSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::surveil: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::surveil: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_SURVEIL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::surveil: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_SURVEIL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::surveil: missing string op"))?;
    if tag_value != "surveil" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::surveil: expected op surveil, got {tag_value}"
        )));
    }
    serde_json::from_value::<SurveilSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::surveil: invalid spec: {err}"))
    })
}

pub fn parse_ability_trigger_bushido_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityTriggerBushidoV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.trigger.bushido.v1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.trigger.bushido.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_ABILITY_TRIGGER_BUSHIDO_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.trigger.bushido.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_ABILITY_TRIGGER_BUSHIDO_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.trigger.bushido.v1: missing string handler_id"))?;
    if tag_value != "ability.trigger.bushido.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.trigger.bushido.v1: expected handler_id ability.trigger.bushido.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityTriggerBushidoV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.trigger.bushido.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_flash_v1_6401d0ae_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticFlashV16401d0aeSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.flash.v1__6401d0ae: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.flash.v1__6401d0ae: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_ABILITY_STATIC_FLASH_V1_6401D0AE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.flash.v1__6401d0ae: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_ABILITY_STATIC_FLASH_V1_6401D0AE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.flash.v1__6401d0ae: missing string handler_id"))?;
    if tag_value != "ability.static.flash.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.flash.v1__6401d0ae: expected handler_id ability.static.flash.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticFlashV16401d0aeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.flash.v1__6401d0ae: invalid spec: {err}"))
    })
}

pub fn parse_delayed_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::delayed_trigger: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::delayed_trigger: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_DELAYED_TRIGGER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::delayed_trigger: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_DELAYED_TRIGGER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::delayed_trigger: missing string op"))?;
    if tag_value != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::delayed_trigger: expected op delayed_trigger, got {tag_value}"
        )));
    }
    serde_json::from_value::<DelayedTriggerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::delayed_trigger: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_6410e2bb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV16410e2bbSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__6410e2bb: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__6410e2bb: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_6410E2BB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__6410e2bb: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_6410E2BB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__6410e2bb: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__6410e2bb: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV16410e2bbSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__6410e2bb: invalid spec: {err}"))
    })
}

pub fn parse_p2_b7_40_savra_black_sacrifice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B740SavraBlackSacrificeSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::p2_b7_40_savra_black_sacrifice: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::p2_b7_40_savra_black_sacrifice: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_P2_B7_40_SAVRA_BLACK_SACRIFICE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::p2_b7_40_savra_black_sacrifice: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_P2_B7_40_SAVRA_BLACK_SACRIFICE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::p2_b7_40_savra_black_sacrifice: missing string op"))?;
    if tag_value != "p2_b7_40_savra_black_sacrifice" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::p2_b7_40_savra_black_sacrifice: expected op p2_b7_40_savra_black_sacrifice, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B740SavraBlackSacrificeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::p2_b7_40_savra_black_sacrifice: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_64296644_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn64296644Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__64296644: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__64296644: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_64296644_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__64296644: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_64296644_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__64296644: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__64296644: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn64296644Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__64296644: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_642bbdf6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1642bbdf6Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__642bbdf6: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__642bbdf6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_ACTIVATION_CATALOG_PINNED_V1_642BBDF6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__642bbdf6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_ACTIVATION_CATALOG_PINNED_V1_642BBDF6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__642bbdf6: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__642bbdf6: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV1642bbdf6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__642bbdf6: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::mill: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::mill: invalid spec: {err}"))
    })
}

pub fn parse_exile_permanent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePermanentSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::exile_permanent: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::exile_permanent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_EXILE_PERMANENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::exile_permanent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_EXILE_PERMANENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::exile_permanent: missing string op"))?;
    if tag_value != "exile_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::exile_permanent: expected op exile_permanent, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExilePermanentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::exile_permanent: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_643ddf81_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1643ddf81Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__643ddf81: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__643ddf81: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_ACTIVATION_CATALOG_PINNED_V1_643DDF81_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__643ddf81: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_ACTIVATION_CATALOG_PINNED_V1_643DDF81_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__643ddf81: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__643ddf81: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV1643ddf81Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__643ddf81: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_flash_v1_6441456a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticFlashV16441456aSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.flash.v1__6441456a: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.flash.v1__6441456a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_ABILITY_STATIC_FLASH_V1_6441456A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.flash.v1__6441456a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_ABILITY_STATIC_FLASH_V1_6441456A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.flash.v1__6441456a: missing string handler_id"))?;
    if tag_value != "ability.static.flash.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.flash.v1__6441456a: expected handler_id ability.static.flash.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticFlashV16441456aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.flash.v1__6441456a: invalid spec: {err}"))
    })
}

pub fn parse_create_token_then_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenThenCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::create_token_then_counters: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::create_token_then_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::create_token_then_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::create_token_then_counters: missing string op"))?;
    if tag_value != "create_token_then_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::create_token_then_counters: expected op create_token_then_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenThenCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::create_token_then_counters: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_64446130_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurn64446130Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::modify_stats_until_end_of_turn__64446130: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::modify_stats_until_end_of_turn__64446130: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_MODIFY_STATS_UNTIL_END_OF_TURN_64446130_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::modify_stats_until_end_of_turn__64446130: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_MODIFY_STATS_UNTIL_END_OF_TURN_64446130_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::modify_stats_until_end_of_turn__64446130: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::modify_stats_until_end_of_turn__64446130: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurn64446130Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::modify_stats_until_end_of_turn__64446130: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::choose_option: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::choose_option: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_644b7aba_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1644b7abaSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__644b7aba: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__644b7aba: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_ACTIVATION_CATALOG_PINNED_V1_644B7ABA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__644b7aba: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_ACTIVATION_CATALOG_PINNED_V1_644B7ABA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::activation.catalog.pinned.v1__644b7aba: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::activation.catalog.pinned.v1__644b7aba: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV1644b7abaSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::activation.catalog.pinned.v1__644b7aba: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_644c785d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1644c785dSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__644c785d: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::printed-keyword-list-v1__644c785d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_PRINTED_KEYWORD_LIST_V1_644C785D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__644c785d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_PRINTED_KEYWORD_LIST_V1_644C785D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::printed-keyword-list-v1__644c785d: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::printed-keyword-list-v1__644c785d: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1644c785dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::printed-keyword-list-v1__644c785d: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_trigger_participation_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticTriggerParticipationV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.trigger-participation.v2: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.trigger-participation.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.trigger-participation.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.trigger-participation.v2: missing string handler_id"))?;
    if tag_value != "ability.static.trigger-participation.v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.trigger-participation.v2: expected handler_id ability.static.trigger-participation.v2, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticTriggerParticipationV2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.trigger-participation.v2: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_6452b6a6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn6452b6a6Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__6452b6a6: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__6452b6a6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_6452B6A6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__6452b6a6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_6452B6A6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__6452b6a6: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__6452b6a6: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn6452b6a6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::apply_source_characteristics_until_end_of_turn__6452b6a6: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_start_your_engines_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticStartYourEnginesV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.start-your-engines.v1: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.start-your-engines.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_ABILITY_STATIC_START_YOUR_ENGINES_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.start-your-engines.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_ABILITY_STATIC_START_YOUR_ENGINES_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.start-your-engines.v1: missing string handler_id"))?;
    if tag_value != "ability.static.start-your-engines.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.start-your-engines.v1: expected handler_id ability.static.start-your-engines.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticStartYourEnginesV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.start-your-engines.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enchant_v1_645a4dee_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantV1645a4deeSpec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.enchant.v1__645a4dee: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.enchant.v1__645a4dee: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_ABILITY_STATIC_ENCHANT_V1_645A4DEE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.enchant.v1__645a4dee: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_ABILITY_STATIC_ENCHANT_V1_645A4DEE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.enchant.v1__645a4dee: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.enchant.v1__645a4dee: expected handler_id ability.static.enchant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantV1645a4deeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.enchant.v1__645a4dee: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_645a5619_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1645a5619Spec> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__645a5619: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__645a5619: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_645A5619_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__645a5619: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_645A5619_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__645a5619: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::ability.static.declaration-restriction.v1__645a5619: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1645a5619Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_26::ability.static.declaration-restriction.v1__645a5619: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2926Spec {
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    PrintedKeywordListV1635fe908(PrintedKeywordListV1635fe908Spec),
    AbilityStaticEnchantV163625b26(AbilityStaticEnchantV163625b26Spec),
    AbilityStaticDeclarationCostV1(AbilityStaticDeclarationCostV1Spec),
    ModifyStatsUntilEndOfTurn63701aa6(ModifyStatsUntilEndOfTurn63701aa6Spec),
    AbilityActivatedManaFixedOutputV163765157(AbilityActivatedManaFixedOutputV163765157Spec),
    AbilityStaticDeclarationRestrictionV1637a10e8(AbilityStaticDeclarationRestrictionV1637a10e8Spec),
    FixedNonrepeatingModal64acd60cbc2fb5ddV1(FixedNonrepeatingModal64acd60cbc2fb5ddV1Spec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    AbilityStaticColorlessCharacteristicDefinitionV1(AbilityStaticColorlessCharacteristicDefinitionV1Spec),
    ActivationCatalogPinnedV163a37c08(ActivationCatalogPinnedV163a37c08Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    ActivationCatalogPinnedV163afc3d1(ActivationCatalogPinnedV163afc3d1Spec),
    Damage(DamageSpec),
    AbilityActivatedManaFixedOutputV163dfe794(AbilityActivatedManaFixedOutputV163dfe794Spec),
    ActivationCatalogPinnedV163e0f03f(ActivationCatalogPinnedV163e0f03fSpec),
    CreateToken(CreateTokenSpec),
    ActivationCatalogPinnedV163e596a2(ActivationCatalogPinnedV163e596a2Spec),
    ActivationCatalogPinnedV163e6c80a(ActivationCatalogPinnedV163e6c80aSpec),
    PrintedKeywordListV163e6cb7d(PrintedKeywordListV163e6cb7dSpec),
    ActivationCatalogPinnedV163e86054(ActivationCatalogPinnedV163e86054Spec),
    ApplySourceCharacteristicsUntilEndOfTurn63e8ac70(ApplySourceCharacteristicsUntilEndOfTurn63e8ac70Spec),
    ActivationCatalogPinnedV163ec8167(ActivationCatalogPinnedV163ec8167Spec),
    Surveil(SurveilSpec),
    AbilityTriggerBushidoV1(AbilityTriggerBushidoV1Spec),
    AbilityStaticFlashV16401d0ae(AbilityStaticFlashV16401d0aeSpec),
    DelayedTrigger(DelayedTriggerSpec),
    AbilityStaticDeclarationRestrictionV16410e2bb(AbilityStaticDeclarationRestrictionV16410e2bbSpec),
    P2B740SavraBlackSacrifice(P2B740SavraBlackSacrificeSpec),
    ApplySourceCharacteristicsUntilEndOfTurn64296644(ApplySourceCharacteristicsUntilEndOfTurn64296644Spec),
    ActivationCatalogPinnedV1642bbdf6(ActivationCatalogPinnedV1642bbdf6Spec),
    Mill(MillSpec),
    ExilePermanent(ExilePermanentSpec),
    ActivationCatalogPinnedV1643ddf81(ActivationCatalogPinnedV1643ddf81Spec),
    AbilityStaticFlashV16441456a(AbilityStaticFlashV16441456aSpec),
    CreateTokenThenCounters(CreateTokenThenCountersSpec),
    ModifyStatsUntilEndOfTurn64446130(ModifyStatsUntilEndOfTurn64446130Spec),
    ChooseOption(ChooseOptionSpec),
    ActivationCatalogPinnedV1644b7aba(ActivationCatalogPinnedV1644b7abaSpec),
    PrintedKeywordListV1644c785d(PrintedKeywordListV1644c785dSpec),
    AbilityStaticTriggerParticipationV2(AbilityStaticTriggerParticipationV2Spec),
    ApplySourceCharacteristicsUntilEndOfTurn6452b6a6(ApplySourceCharacteristicsUntilEndOfTurn6452b6a6Spec),
    AbilityStaticStartYourEnginesV1(AbilityStaticStartYourEnginesV1Spec),
    AbilityStaticEnchantV1645a4dee(AbilityStaticEnchantV1645a4deeSpec),
    AbilityStaticDeclarationRestrictionV1645a5619(AbilityStaticDeclarationRestrictionV1645a5619Spec),
}

pub fn dispatch_w8_bulk_2_9_26(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2926Spec>> {
    if schema_version < MIN_W8_BULK_2_9_26_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_26::{key}: requires schema_version >= {MIN_W8_BULK_2_9_26_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "fixed_library_selection" => W8Bulk2926Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, value)?),
        "printed-keyword-list-v1__635fe908" => W8Bulk2926Spec::PrintedKeywordListV1635fe908(parse_printed_keyword_list_v1_635fe908_spec(schema_version, value)?),
        "ability.static.enchant.v1__63625b26" => W8Bulk2926Spec::AbilityStaticEnchantV163625b26(parse_ability_static_enchant_v1_63625b26_spec(schema_version, value)?),
        "ability.static.declaration-cost.v1" => W8Bulk2926Spec::AbilityStaticDeclarationCostV1(parse_ability_static_declaration_cost_v1_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn__63701aa6" => W8Bulk2926Spec::ModifyStatsUntilEndOfTurn63701aa6(parse_modify_stats_until_end_of_turn_63701aa6_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__63765157" => W8Bulk2926Spec::AbilityActivatedManaFixedOutputV163765157(parse_ability_activated_mana_fixed_output_v1_63765157_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1__637a10e8" => W8Bulk2926Spec::AbilityStaticDeclarationRestrictionV1637a10e8(parse_ability_static_declaration_restriction_v1_637a10e8_spec(schema_version, value)?),
        "fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1" => W8Bulk2926Spec::FixedNonrepeatingModal64acd60cbc2fb5ddV1(parse_fixed_nonrepeating_modal_64acd60cbc2fb5dd_v1_spec(schema_version, value)?),
        "continuous.ability.fixed-query-keyword-grant.v1" => W8Bulk2926Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, value)?),
        "ability.static.colorless-characteristic-definition.v1" => W8Bulk2926Spec::AbilityStaticColorlessCharacteristicDefinitionV1(parse_ability_static_colorless_characteristic_definition_v1_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63a37c08" => W8Bulk2926Spec::ActivationCatalogPinnedV163a37c08(parse_activation_catalog_pinned_v1_63a37c08_spec(schema_version, value)?),
        "apply_if_public_condition" => W8Bulk2926Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63afc3d1" => W8Bulk2926Spec::ActivationCatalogPinnedV163afc3d1(parse_activation_catalog_pinned_v1_63afc3d1_spec(schema_version, value)?),
        "damage" => W8Bulk2926Spec::Damage(parse_damage_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__63dfe794" => W8Bulk2926Spec::AbilityActivatedManaFixedOutputV163dfe794(parse_ability_activated_mana_fixed_output_v1_63dfe794_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63e0f03f" => W8Bulk2926Spec::ActivationCatalogPinnedV163e0f03f(parse_activation_catalog_pinned_v1_63e0f03f_spec(schema_version, value)?),
        "create_token" => W8Bulk2926Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63e596a2" => W8Bulk2926Spec::ActivationCatalogPinnedV163e596a2(parse_activation_catalog_pinned_v1_63e596a2_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63e6c80a" => W8Bulk2926Spec::ActivationCatalogPinnedV163e6c80a(parse_activation_catalog_pinned_v1_63e6c80a_spec(schema_version, value)?),
        "printed-keyword-list-v1__63e6cb7d" => W8Bulk2926Spec::PrintedKeywordListV163e6cb7d(parse_printed_keyword_list_v1_63e6cb7d_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63e86054" => W8Bulk2926Spec::ActivationCatalogPinnedV163e86054(parse_activation_catalog_pinned_v1_63e86054_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__63e8ac70" => W8Bulk2926Spec::ApplySourceCharacteristicsUntilEndOfTurn63e8ac70(parse_apply_source_characteristics_until_end_of_turn_63e8ac70_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__63ec8167" => W8Bulk2926Spec::ActivationCatalogPinnedV163ec8167(parse_activation_catalog_pinned_v1_63ec8167_spec(schema_version, value)?),
        "surveil" => W8Bulk2926Spec::Surveil(parse_surveil_spec(schema_version, value)?),
        "ability.trigger.bushido.v1" => W8Bulk2926Spec::AbilityTriggerBushidoV1(parse_ability_trigger_bushido_v1_spec(schema_version, value)?),
        "ability.static.flash.v1__6401d0ae" => W8Bulk2926Spec::AbilityStaticFlashV16401d0ae(parse_ability_static_flash_v1_6401d0ae_spec(schema_version, value)?),
        "delayed_trigger" => W8Bulk2926Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1__6410e2bb" => W8Bulk2926Spec::AbilityStaticDeclarationRestrictionV16410e2bb(parse_ability_static_declaration_restriction_v1_6410e2bb_spec(schema_version, value)?),
        "p2_b7_40_savra_black_sacrifice" => W8Bulk2926Spec::P2B740SavraBlackSacrifice(parse_p2_b7_40_savra_black_sacrifice_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__64296644" => W8Bulk2926Spec::ApplySourceCharacteristicsUntilEndOfTurn64296644(parse_apply_source_characteristics_until_end_of_turn_64296644_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__642bbdf6" => W8Bulk2926Spec::ActivationCatalogPinnedV1642bbdf6(parse_activation_catalog_pinned_v1_642bbdf6_spec(schema_version, value)?),
        "mill" => W8Bulk2926Spec::Mill(parse_mill_spec(schema_version, value)?),
        "exile_permanent" => W8Bulk2926Spec::ExilePermanent(parse_exile_permanent_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__643ddf81" => W8Bulk2926Spec::ActivationCatalogPinnedV1643ddf81(parse_activation_catalog_pinned_v1_643ddf81_spec(schema_version, value)?),
        "ability.static.flash.v1__6441456a" => W8Bulk2926Spec::AbilityStaticFlashV16441456a(parse_ability_static_flash_v1_6441456a_spec(schema_version, value)?),
        "create_token_then_counters" => W8Bulk2926Spec::CreateTokenThenCounters(parse_create_token_then_counters_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn__64446130" => W8Bulk2926Spec::ModifyStatsUntilEndOfTurn64446130(parse_modify_stats_until_end_of_turn_64446130_spec(schema_version, value)?),
        "choose_option" => W8Bulk2926Spec::ChooseOption(parse_choose_option_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__644b7aba" => W8Bulk2926Spec::ActivationCatalogPinnedV1644b7aba(parse_activation_catalog_pinned_v1_644b7aba_spec(schema_version, value)?),
        "printed-keyword-list-v1__644c785d" => W8Bulk2926Spec::PrintedKeywordListV1644c785d(parse_printed_keyword_list_v1_644c785d_spec(schema_version, value)?),
        "ability.static.trigger-participation.v2" => W8Bulk2926Spec::AbilityStaticTriggerParticipationV2(parse_ability_static_trigger_participation_v2_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__6452b6a6" => W8Bulk2926Spec::ApplySourceCharacteristicsUntilEndOfTurn6452b6a6(parse_apply_source_characteristics_until_end_of_turn_6452b6a6_spec(schema_version, value)?),
        "ability.static.start-your-engines.v1" => W8Bulk2926Spec::AbilityStaticStartYourEnginesV1(parse_ability_static_start_your_engines_v1_spec(schema_version, value)?),
        "ability.static.enchant.v1__645a4dee" => W8Bulk2926Spec::AbilityStaticEnchantV1645a4dee(parse_ability_static_enchant_v1_645a4dee_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1__645a5619" => W8Bulk2926Spec::AbilityStaticDeclarationRestrictionV1645a5619(parse_ability_static_declaration_restriction_v1_645a5619_spec(schema_version, value)?),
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
        let n1 = sample_payload("{\"look_count\": 4, \"maximum\": 4, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [\"kavu\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"library\"]}]], \"public_reveal\": true, \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"chosen\", \"selected_reveal\": false, \"selection_policy\": \"all_matching\"}");
        let s1 = parse_fixed_library_selection_spec(6, &n1).expect("fixed_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "fixed_library_selection", &n1).expect("dispatch"), Some(W8Bulk2926Spec::FixedLibrarySelection(ref d)) if d == &s1));
        let n2 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Angel of Vitality — Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"adb833d78a579c2594e5908c1778ce3699954bd4ce738a845194ae6209caafe1\", \"source_oracle_hash\": \"5a523d8462f3fabb45ec4a89c826f7036510874649906603b77f04b16281637a\", \"source_rulings_hash\": \"3755d92c9e38fb2c2a0872a6465aedc852c7b16919d39a98e30bd335d540e183\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"635fe908-6f58-4c9e-ac55-0775a7c6f278:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s2 = parse_printed_keyword_list_v1_635fe908_spec(6, &n2).expect("printed-keyword-list-v1__635fe908");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "printed-keyword-list-v1__635fe908", &n2).expect("dispatch"), Some(W8Bulk2926Spec::PrintedKeywordListV1635fe908(ref d)) if d == &s2));
        let n3 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s3 = parse_ability_static_enchant_v1_63625b26_spec(6, &n3).expect("ability.static.enchant.v1__63625b26");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.enchant.v1__63625b26", &n3).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticEnchantV163625b26(ref d)) if d == &s3));
        let n4 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_cost\", \"value\": {\"declarations\": [\"attack\", \"block\"], \"includes_planeswalkers\": false, \"mana\": {\"GENERIC\": 2}, \"printed_cost\": \"{2}\", \"scope\": \"self\", \"source_condition\": null, \"template_id\": \"intrinsic-fixed-mana-attack-block-cost-v1\"}}, \"handler_id\": \"ability.static.declaration-cost.v1\", \"schema_version\": 1}");
        let s4 = parse_ability_static_declaration_cost_v1_spec(6, &n4).expect("ability.static.declaration-cost.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.declaration-cost.v1", &n4).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticDeclarationCostV1(ref d)) if d == &s4));
        let n5 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 2, \"toughness\": 0}");
        let s5 = parse_modify_stats_until_end_of_turn_63701aa6_spec(6, &n5).expect("modify_stats_until_end_of_turn__63701aa6");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "modify_stats_until_end_of_turn__63701aa6", &n5).expect("dispatch"), Some(W8Bulk2926Spec::ModifyStatsUntilEndOfTurn63701aa6(ref d)) if d == &s5));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"Sacrifice this creature\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Sacrifice this creature: Add {C}.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s6 = parse_ability_activated_mana_fixed_output_v1_63765157_spec(6, &n6).expect("ability.activated.mana.fixed-output.v1__63765157");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.activated.mana.fixed-output.v1__63765157", &n6).expect("dispatch"), Some(W8Bulk2926Spec::AbilityActivatedManaFixedOutputV163765157(ref d)) if d == &s6));
        let n7 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": false, \"condition\": {\"compare_player\": null, \"exclude_source\": false, \"kind\": \"battlefield_count\", \"maximum\": null, \"minimum\": 1, \"player\": \"defending_player\", \"predicates_any\": [{\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [\"Island\"], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}]}, \"count\": 0, \"declarations\": [\"attack\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"self\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-defending-player-battlefield-attack-unless-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s7 = parse_ability_static_declaration_restriction_v1_637a10e8_spec(6, &n7).expect("ability.static.declaration-restriction.v1__637a10e8");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.declaration-restriction.v1__637a10e8", &n7).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticDeclarationRestrictionV1637a10e8(ref d)) if d == &s7));
        let n8 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"choice.modal.commander_cast_both\", \"choice.modal.fixed_nonrepeating\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.result.multitype_permanent\", \"damage.source.stack_current_or_lki\", \"permanent.destroy.effect\", \"quantity_expression.declared_effect_amount\", \"resolution.effect.fixed_homogeneous_target_set\", \"target.cardinality.mana_announced_x\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Klauth's Will\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"amount\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"groups\": [{\"controller_relation\": \"any\", \"kind\": \"permanents\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"declared-effect-amount\", \"cr-120-damage\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"announced_target_count\": true, \"cards\": \"$target_group.target\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"destroy_targets\"}], \"group_scope\": \"mode\", \"groups\": [{\"categories\": [\"permanent\"], \"count_parameter\": {\"parameter\": \"x\", \"schema_version\": 1, \"selection\": \"up_to\"}, \"id\": \"target\", \"types_any\": [\"artifact\", \"enchantment\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"destroy\", \"cr-115-targets\", \"mana-announced-target-set\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-nonrepeating-modal\", \"declared-effect-amount\", \"cr-120-damage\", \"destroy\", \"cr-115-targets\", \"mana-announced-target-set\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f4109fbb569f723f9882f986c6eaab1999c2dba9e4a29ecc49aca6f2bf702aa7\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"10106b1e5ee797b5bdc5b26edf433a4a12537e205b90257d590c0ee95c7108e3\", \"source_oracle_hash\": \"dd640ea64d9634bd045de161f19fd2bdc64a06627bc6f5e56df5c67ba74601a3\", \"source_rulings_hash\": \"7d32f15bd26d5cfb85267e663874721d7786aabd19f664d6524e55214dc1bb0b\", \"source_span\": {\"end\": 242, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"639926c1-c4b4-4a49-b125-0e1b584c5bb8:spell:front\", \"source_span\": {\"end\": 242, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"cast_mode_limit\": {\"condition\": \"controls_commander\", \"schema_version\": 1}, \"max_modes\": 2, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"amount\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"groups\": [{\"controller_relation\": \"any\", \"kind\": \"permanents\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"declared-effect-amount\", \"cr-120-damage\"]}, \"mode_2\": {\"effects\": [{\"announced_target_count\": true, \"cards\": \"$target_group.target\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"destroy_targets\"}], \"group_scope\": \"mode\", \"groups\": [{\"categories\": [\"permanent\"], \"count_parameter\": {\"parameter\": \"x\", \"schema_version\": 1, \"selection\": \"up_to\"}, \"id\": \"target\", \"types_any\": [\"artifact\", \"enchantment\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"destroy\", \"cr-115-targets\", \"mana-announced-target-set\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f4109fbb569f723f9882f986c6eaab1999c2dba9e4a29ecc49aca6f2bf702aa7\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.commander_cast_both\", \"choice.modal.fixed_nonrepeating\", \"counter.removal.rule_generated\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.result.battle_defense\", \"damage.result.creature_mark\", \"damage.result.multitype_permanent\", \"damage.result.planeswalker_loyalty\", \"damage.source.stack_current_or_lki\", \"permanent.destroy.effect\", \"quantity_expression.declared_effect_amount\", \"resolution.effect.fixed_homogeneous_target_set\", \"state_query.commander.designation\", \"target.cardinality.mana_announced_x\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.commander_cast_both\", \"choice.modal.fixed_nonrepeating\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.result.multitype_permanent\", \"damage.source.stack_current_or_lki\", \"permanent.destroy.effect\", \"quantity_expression.declared_effect_amount\", \"resolution.effect.fixed_homogeneous_target_set\", \"target.cardinality.mana_announced_x\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s8 = parse_fixed_nonrepeating_modal_64acd60cbc2fb5dd_v1_spec(6, &n8).expect("fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "fixed-nonrepeating-modal-64acd60cbc2fb5dd-v1", &n8).expect("dispatch"), Some(W8Bulk2926Spec::FixedNonrepeatingModal64acd60cbc2fb5ddV1(ref d)) if d == &s8));
        let n9 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"golem\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Indestructible\"]}, \"schema_version\": 1}");
        let s9 = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &n9).expect("continuous.ability.fixed-query-keyword-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "continuous.ability.fixed-query-keyword-grant.v1", &n9).expect("dispatch"), Some(W8Bulk2926Spec::ContinuousAbilityFixedQueryKeywordGrantV1(ref d)) if d == &s9));
        let n10 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"colorless_characteristic_definition\", \"value\": {\"schema_version\": 1}}, \"handler_id\": \"ability.static.colorless-characteristic-definition.v1\", \"schema_version\": 1}");
        let s10 = parse_ability_static_colorless_characteristic_definition_v1_spec(6, &n10).expect("ability.static.colorless-characteristic-definition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.colorless-characteristic-definition.v1", &n10).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticColorlessCharacteristicDefinitionV1(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"63a37c08-7e38-4fe2-9a71-cc4604c4f831:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}{G}, {T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Target creature you control fights another target creature.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 1, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}{G}, {T}: Target creature you control fights another target creature.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"globally_distinct\": true, \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"fighter\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, {\"categories\": [\"permanent\"], \"controller_relation\": \"any\", \"count\": 1, \"id\": \"opponent\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s11 = parse_activation_catalog_pinned_v1_63a37c08_spec(6, &n11).expect("activation.catalog.pinned.v1__63a37c08");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63a37c08", &n11).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163a37c08(ref d)) if d == &s11));
        let n12 = sample_payload("{\"cast_fact\": \"$context.kicked\", \"condition\": {\"kind\": \"kicked_cast\", \"schema_version\": 1}, \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -6, \"toughness\": -6}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -2, \"toughness\": -2}], \"otherwise_mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 5}");
        let s12 = parse_apply_if_public_condition_spec(6, &n12).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "apply_if_public_condition", &n12).expect("dispatch"), Some(W8Bulk2926Spec::ApplyIfPublicCondition(ref d)) if d == &s12));
        let n13 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"63afc3d1-7653-476e-838f-fc18d4a62a21:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{T}, Sacrifice this artifact\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Look at the top card of target player's library. Draw a card at the beginning of the next turn's upkeep.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{T}, Sacrifice this artifact: Look at the top card of target player's library. Draw a card at the beginning of the next turn's upkeep.\", \"sacrifice_source\": true, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"categories\": [\"player\"], \"count\": 1, \"zones\": [\"player\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s13 = parse_activation_catalog_pinned_v1_63afc3d1_spec(6, &n13).expect("activation.catalog.pinned.v1__63afc3d1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63afc3d1", &n13).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163afc3d1(ref d)) if d == &s13));
        let n14 = sample_payload("{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}");
        let s14 = parse_damage_spec(6, &n14).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "damage", &n14).expect("dispatch"), Some(W8Bulk2926Spec::Damage(ref d)) if d == &s14));
        let n15 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {R}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {R}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s15 = parse_ability_activated_mana_fixed_output_v1_63dfe794_spec(6, &n15).expect("ability.activated.mana.fixed-output.v1__63dfe794");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.activated.mana.fixed-output.v1__63dfe794", &n15).expect("dispatch"), Some(W8Bulk2926Spec::AbilityActivatedManaFixedOutputV163dfe794(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"63e0f03f-16da-4c09-ad03-8945f660942d:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{U}, {T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Target Merfolk can't be blocked this turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 1, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{U}, {T}: Target Merfolk can't be blocked this turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"subtypes_any\": [\"merfolk\"], \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s16 = parse_activation_catalog_pinned_v1_63e0f03f_spec(6, &n16).expect("activation.catalog.pinned.v1__63e0f03f");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63e0f03f", &n16).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163e0f03f(ref d)) if d == &s16));
        let n17 = sample_payload("{\"characteristics\": {\"colors\": [\"U\"], \"keywords\": [\"Flying\", \"Vigilance\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Bird\"}, \"controller\": \"$controller\", \"name\": \"Bird Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s17 = parse_create_token_spec(6, &n17).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "create_token", &n17).expect("dispatch"), Some(W8Bulk2926Spec::CreateToken(ref d)) if d == &s17));
        let n18 = sample_payload("{\"ability\": {\"ability_id\": \"ab4\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"63e596a2-9126-4af6-8782-c38687d664ad:ability:ab4\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}{W}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Another target creature gains lifelink until end of turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 3, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 1}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}{W}: Another target creature gains lifelink until end of turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"source_exclusion\": true, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s18 = parse_activation_catalog_pinned_v1_63e596a2_spec(6, &n18).expect("activation.catalog.pinned.v1__63e596a2");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63e596a2", &n18).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163e596a2(ref d)) if d == &s18));
        let n19 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {2} ({2}: Attach to target creature you control. Equip only as a sorcery.)\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s19 = parse_activation_catalog_pinned_v1_63e6c80a_spec(6, &n19).expect("activation.catalog.pinned.v1__63e6c80a");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63e6c80a", &n19).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163e6c80a(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.menace\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Massacre Girl — Menace\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"menace\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"b20f3004e37706a60781a16a44397c571f0fabc4eaefa6ff871d790ee511180e\", \"source_oracle_hash\": \"39d844c19b48843cd8e0a15321e907e11e9ccb2429f4d6c6ea6d34fb23a059cc\", \"source_rulings_hash\": \"fda9f4db7b3db94e0344a990d7a48385e00c8502da7b4a79a525106cc236ba53\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"63e6cb7d-cc27-4200-85fc-ff6472318c1a:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.menace\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.menace\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s20 = parse_printed_keyword_list_v1_63e6cb7d_spec(6, &n20).expect("printed-keyword-list-v1__63e6cb7d");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "printed-keyword-list-v1__63e6cb7d", &n20).expect("dispatch"), Some(W8Bulk2926Spec::PrintedKeywordListV163e6cb7d(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [{\"condition\": {\"amount\": 1, \"counter_name\": null, \"history_query\": {\"event\": \"card_discarded\", \"excluded_types\": [], \"reduction\": \"count\", \"relation\": \"controller\", \"schema_version\": 1, \"types_all\": [], \"types_any\": []}, \"kind\": \"history_count_at_least\", \"schema_version\": 8}, \"kind\": \"fixed_public_state\", \"schema_version\": 2}], \"activation_limit\": null, \"builtin_semantic_key\": \"63e86054-5e9c-48fe-92a1-b71aeb6ee57f:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}, {T}, Pay 1 life\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Draw a card. Activate only if you've discarded a card this turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 1, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}, {T}, Pay 1 life: Draw a card. Activate only if you've discarded a card this turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s21 = parse_activation_catalog_pinned_v1_63e86054_spec(6, &n21).expect("activation.catalog.pinned.v1__63e86054");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63e86054", &n21).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163e86054(ref d)) if d == &s21));
        let n22 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"aggregate\": {\"characteristic\": \"power\", \"controller_relation\": \"source_controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"maximum\", \"schema_version\": 7}, \"binding_id\": \"front:front:n1:scalar:x:ff963cfc5e776e97df6b9c16\", \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"public_characteristic_aggregate\", \"schema_version\": 3}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": {\"aggregate\": {\"characteristic\": \"power\", \"controller_relation\": \"source_controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"maximum\", \"schema_version\": 7}, \"binding_id\": \"front:front:n1:scalar:x:ff963cfc5e776e97df6b9c16\", \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"public_characteristic_aggregate\", \"schema_version\": 3}}");
        let s22 = parse_apply_source_characteristics_until_end_of_turn_63e8ac70_spec(6, &n22).expect("apply_source_characteristics_until_end_of_turn__63e8ac70");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "apply_source_characteristics_until_end_of_turn__63e8ac70", &n22).expect("dispatch"), Some(W8Bulk2926Spec::ApplySourceCharacteristicsUntilEndOfTurn63e8ac70(ref d)) if d == &s22));
        let n23 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"63ec8167-2dc3-49a6-a7ed-6b1474bbda2c:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Prevent the next 1 damage that would be dealt to target player or planeswalker this turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{T}: Prevent the next 1 damage that would be dealt to target player or planeswalker this turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"predicate\": \"player_or_planeswalker\", \"zones\": [\"player\", \"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s23 = parse_activation_catalog_pinned_v1_63ec8167_spec(6, &n23).expect("activation.catalog.pinned.v1__63ec8167");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__63ec8167", &n23).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV163ec8167(ref d)) if d == &s23));
        let n24 = sample_payload("{\"count\": 1, \"op\": \"surveil\", \"player\": \"$controller\"}");
        let s24 = parse_surveil_spec(6, &n24).expect("surveil");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "surveil", &n24).expect("dispatch"), Some(W8Bulk2926Spec::Surveil(ref d)) if d == &s24));
        let n25 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"combat_keyword_trigger\", \"value\": {\"amount\": 1, \"kind\": \"bushido\", \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.bushido.v1\", \"schema_version\": 1}");
        let s25 = parse_ability_trigger_bushido_v1_spec(6, &n25).expect("ability.trigger.bushido.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.trigger.bushido.v1", &n25).expect("dispatch"), Some(W8Bulk2926Spec::AbilityTriggerBushidoV1(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s26 = parse_ability_static_flash_v1_6401d0ae_spec(6, &n26).expect("ability.static.flash.v1__6401d0ae");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.flash.v1__6401d0ae", &n26).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticFlashV16401d0ae(ref d)) if d == &s26));
        let n27 = sample_payload("{\"exile_count_reveal_v1\": \"schedule\", \"op\": \"delayed_trigger\"}");
        let s27 = parse_delayed_trigger_spec(6, &n27).expect("delayed_trigger");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "delayed_trigger", &n27).expect("dispatch"), Some(W8Bulk2926Spec::DelayedTrigger(ref d)) if d == &s27));
        let n28 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": false, \"condition\": {\"compare_player\": null, \"exclude_source\": true, \"kind\": \"battlefield_count\", \"maximum\": null, \"minimum\": 1, \"player\": \"source_controller\", \"predicates_any\": [{\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [\"Artifact\"], \"types_none\": []}]}, \"count\": 0, \"declarations\": [\"attack\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"self\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-controller-battlefield-attack-unless-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s28 = parse_ability_static_declaration_restriction_v1_6410e2bb_spec(6, &n28).expect("ability.static.declaration-restriction.v1__6410e2bb");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.declaration-restriction.v1__6410e2bb", &n28).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticDeclarationRestrictionV16410e2bb(ref d)) if d == &s28));
        let n29 = sample_payload("{\"op\": \"p2_b7_40_savra_black_sacrifice\", \"p2_b7_40_version\": 1, \"player\": \"$controller\"}");
        let s29 = parse_p2_b7_40_savra_black_sacrifice_spec(6, &n29).expect("p2_b7_40_savra_black_sacrifice");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "p2_b7_40_savra_black_sacrifice", &n29).expect("dispatch"), Some(W8Bulk2926Spec::P2B740SavraBlackSacrifice(ref d)) if d == &s29));
        let n30 = sample_payload("{\"card\": \"$target.0\", \"color_mode\": \"set\", \"colors\": [\"B\"], \"duration\": \"until_end_of_turn\", \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 22}");
        let s30 = parse_apply_source_characteristics_until_end_of_turn_64296644_spec(6, &n30).expect("apply_source_characteristics_until_end_of_turn__64296644");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "apply_source_characteristics_until_end_of_turn__64296644", &n30).expect("dispatch"), Some(W8Bulk2926Spec::ApplySourceCharacteristicsUntilEndOfTurn64296644(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"ability\": {\"ability_id\": \"ab4\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"642bbdf6-9a8c-4158-83c8-d59feb49101b:ability:ab4\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}{G}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Reveal the top card of your library. If it's a creature card, put it into your hand. Otherwise, you may put it into your graveyard.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 3, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 1, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{2}{G}: Reveal the top card of your library. If it's a creature card, put it into your hand. Otherwise, you may put it into your graveyard.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s31 = parse_activation_catalog_pinned_v1_642bbdf6_spec(6, &n31).expect("activation.catalog.pinned.v1__642bbdf6");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__642bbdf6", &n31).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV1642bbdf6(ref d)) if d == &s31));
        let n32 = sample_payload("{\"count\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"followup\": {\"schema_version\": 1, \"token\": {\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Zombie\"}, \"controller\": \"$controller\", \"name\": \"Zombie Token\", \"op\": \"create_token\", \"quantity\": 1, \"tapped\": true}}, \"op\": \"mill\", \"scope\": \"all_active_players\"}");
        let s32 = parse_mill_spec(6, &n32).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "mill", &n32).expect("dispatch"), Some(W8Bulk2926Spec::Mill(ref d)) if d == &s32));
        let n33 = sample_payload("{\"card\": \"$target.0\", \"op\": \"exile_permanent\"}");
        let s33 = parse_exile_permanent_spec(6, &n33).expect("exile_permanent");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "exile_permanent", &n33).expect("dispatch"), Some(W8Bulk2926Spec::ExilePermanent(ref d)) if d == &s33));
        let n34 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"643ddf81-bbd3-4398-b5a7-1169c6e2b081:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}, {T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Exile target permanent you control.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{2}, {T}: Exile target permanent you control.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s34 = parse_activation_catalog_pinned_v1_643ddf81_spec(6, &n34).expect("activation.catalog.pinned.v1__643ddf81");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__643ddf81", &n34).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV1643ddf81(ref d)) if d == &s34));
        let n35 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s35 = parse_ability_static_flash_v1_6441456a_spec(6, &n35).expect("ability.static.flash.v1__6441456a");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.flash.v1__6441456a", &n35).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticFlashV16441456a(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"amount\": {\"binding_id\": \"front:front:n1:scalar:x:35b9a49dab27cb739fc71b47\", \"characteristic\": null, \"coefficient\": 1, \"history_fact\": \"cards_drawn\", \"kind\": \"scalar_effect_amount\", \"origin\": \"public_turn_history\", \"schema_version\": 1}, \"controller\": \"$controller\", \"op\": \"create_token_then_counters\", \"schema_version\": 1, \"source\": \"$source\", \"token\": {\"characteristics\": {\"colors\": [\"U\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"0\", \"toughness\": \"0\", \"type_line\": \"Token Creature — Fractal\"}, \"controller\": \"$controller\", \"name\": \"Fractal Token\", \"op\": \"create_token\", \"quantity\": 1}, \"token_mechanics\": [\"cr-111-tokens\"]}");
        let s36 = parse_create_token_then_counters_spec(6, &n36).expect("create_token_then_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "create_token_then_counters", &n36).expect("dispatch"), Some(W8Bulk2926Spec::CreateTokenThenCounters(ref d)) if d == &s36));
        let n37 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -1, \"toughness\": -1}");
        let s37 = parse_modify_stats_until_end_of_turn_64446130_spec(6, &n37).expect("modify_stats_until_end_of_turn__64446130");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "modify_stats_until_end_of_turn__64446130", &n37).expect("dispatch"), Some(W8Bulk2926Spec::ModifyStatsUntilEndOfTurn64446130(ref d)) if d == &s37));
        let n38 = sample_payload("{\"collective_source_damage\": {\"amount\": 6, \"audience\": \"players\", \"schema_version\": 1}, \"op\": \"choose_option\", \"options\": [{\"id\": \"accept_damage\", \"label\": \"Allow 6 damage\"}, {\"id\": \"decline_damage\", \"label\": \"Decline damage\"}], \"player\": \"$controller\", \"prompt\": \"Allow this source to deal damage to you?\", \"result\": {\"count\": 6, \"op\": \"mill\", \"player\": \"$target.0\"}}");
        let s38 = parse_choose_option_spec(6, &n38).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "choose_option", &n38).expect("dispatch"), Some(W8Bulk2926Spec::ChooseOption(ref d)) if d == &s38));
        let n39 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"644b7aba-a7b8-4861-9e83-73329cf85be2:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{0}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"The next 1 damage that would be dealt to this creature this turn is dealt to target creature you control instead.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{0}: The next 1 damage that would be dealt to this creature this turn is dealt to target creature you control instead.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s39 = parse_activation_catalog_pinned_v1_644b7aba_spec(6, &n39).expect("activation.catalog.pinned.v1__644b7aba");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "activation.catalog.pinned.v1__644b7aba", &n39).expect("dispatch"), Some(W8Bulk2926Spec::ActivationCatalogPinnedV1644b7aba(ref d)) if d == &s39));
        let n40 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.menace\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Bladegraft Aspirant — Menace\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"menace\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"6c218dc4c85c318a43fd3d0cb18b0a3efb5460721d4448ac4575e4acde557d4d\", \"source_oracle_hash\": \"4e6f268ce676a587446ff58e3474ae5d180fd7374cd7ea58ddfe24dd10a11807\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"644c785d-3061-44bc-9f78-bc939c565bf4:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.menace\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.menace\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s40 = parse_printed_keyword_list_v1_644c785d_spec(6, &n40).expect("printed-keyword-list-v1__644c785d");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "printed-keyword-list-v1__644c785d", &n40).expect("dispatch"), Some(W8Bulk2926Spec::PrintedKeywordListV1644c785d(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"trigger_multiplier\", \"value\": {\"predicate\": \"typed_source_event\", \"rule\": \"creature_dies\", \"schema_version\": 2, \"subtype\": null}}, \"handler_id\": \"ability.static.trigger-participation.v2\", \"schema_version\": 1}");
        let s41 = parse_ability_static_trigger_participation_v2_spec(6, &n41).expect("ability.static.trigger-participation.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.trigger-participation.v2", &n41).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticTriggerParticipationV2(ref d)) if d == &s41));
        let n42 = sample_payload("{\"card\": \"$target.0\", \"colors\": [\"U\"], \"duration\": \"zone_object\", \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 14}");
        let s42 = parse_apply_source_characteristics_until_end_of_turn_6452b6a6_spec(6, &n42).expect("apply_source_characteristics_until_end_of_turn__6452b6a6");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "apply_source_characteristics_until_end_of_turn__6452b6a6", &n42).expect("dispatch"), Some(W8Bulk2926Spec::ApplySourceCharacteristicsUntilEndOfTurn6452b6a6(ref d)) if d == &s42));
        let n43 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.start-your-engines.v1\", \"schema_version\": 1}");
        let s43 = parse_ability_static_start_your_engines_v1_spec(6, &n43).expect("ability.static.start-your-engines.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.start-your-engines.v1", &n43).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticStartYourEnginesV1(ref d)) if d == &s43));
        let n44 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s44 = parse_ability_static_enchant_v1_645a4dee_spec(6, &n44).expect("ability.static.enchant.v1__645a4dee");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.enchant.v1__645a4dee", &n44).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticEnchantV1645a4dee(ref d)) if d == &s44));
        let n45 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": true, \"condition\": null, \"count\": 0, \"declarations\": [\"block\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"source_option\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [\"Artifact\"], \"types_none\": []}, \"template_id\": \"intrinsic-blocker-filter-evasion-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s45 = parse_ability_static_declaration_restriction_v1_645a5619_spec(6, &n45).expect("ability.static.declaration-restriction.v1__645a5619");
        assert!(matches!(dispatch_w8_bulk_2_9_26(6, "ability.static.declaration-restriction.v1__645a5619", &n45).expect("dispatch"), Some(W8Bulk2926Spec::AbilityStaticDeclarationRestrictionV1645a5619(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"look_count\": 4, \"maximum\": 4, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [\"kavu\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"library\"]}]], \"public_reveal\": true, \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"chosen\", \"selected_reveal\": false, \"selection_policy\": \"all_matching\"}");
        assert!(parse_fixed_library_selection_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_26(5, "fixed_library_selection", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_fixed_library_selection_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("look_count");
        assert!(parse_fixed_library_selection_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_fixed_library_selection_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_26(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
