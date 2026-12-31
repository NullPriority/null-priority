//! W8_HOOKLIST:
//! Additive Wave 9A-5 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 39)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `0` or `1`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_05_bulk_2_9_39.json`).
//!
//! Covered families (45 total):
//!  1. `p2_b7_12_karfell_harbinger` (`P2B712KarfellHarbingerSpec`) - Karfell Harbinger (0507a9d2-cbad-4a7b-b888-fbd5ac1ed02f)
//!  2. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) - Waterspout Djinn (050dac46-9ba0-4b8a-b61b-1c7ec6f3723a)
//!  3. `draw` (`DrawSpec`) - Up the Beanstalk (050f5733-7c0b-4991-9a6c-7ea12ccf0ca9)
//!  4. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) - Hag of Inner Weakness (051333e4-a826-46e8-a46e-1571078112fc)
//!  5. `ability.static.enchant.v1` (`AbilityStaticEnchantV1Spec`) - Endless Evil (05157e8e-4c8c-455e-a5a1-de8271951c51)
//!  6. `destroy_targets` (`DestroyTargetsSpec`) - Peace and Quiet (0517f736-e6eb-4fdb-8288-e0c8a9a44379)
//!  7. `fixed-typed-effect-source-combat-damage-player-trigger-v1` (`FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec`) - Bejeweled Warg (051ff7e0-dd00-4467-8796-a5d1c21934ed)
//!  8. `ability.static.flash.v1` (`AbilityStaticFlashV1Spec`) - Head of the Hunt (0523e271-5e0b-4e4b-9eac-86f915d18952)
//!  9. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Queen Brahne (0527b7b5-a55d-4720-af1f-17fc1178f4a6)
//! 10. `ability.trigger.ward.v1` (`AbilityTriggerWardV1Spec`) - Grey Host Reinforcements (053dff47-25df-424b-8328-3ee00739b4fd)
//! 11. `activation.catalog.pinned.v1` (`ActivationCatalogPinnedV1Spec`) - Lich's Relic (0540eaca-0e03-4831-955a-192ae2b87d35)
//! 12. `regenerate` (`RegenerateSpec`) - Death Ward (0544b707-ec67-43e3-a25d-fd7005ab673d)
//! 13. `replacement.zone.self-entry-counter.v1` (`ReplacementZoneSelfEntryCounterV1Spec`) - Soultether Golem (0544de10-b409-469b-ae96-b88e9452f26f)
//! 14. `fixed-temporary-defender-permission-v1` (`FixedTemporaryDefenderPermissionV1Spec`) - Mobile Fort (0547e426-e23e-4c60-ba6b-cfd4b5ff8485)
//! 15. `continuous.ability.fixed-query-keyword-grant.v1` (`ContinuousAbilityFixedQueryKeywordGrantV1Spec`) - Crested Sunmare (054fedbb-062e-491e-9a94-594fda33094f)
//! 16. `p2_b6_24_afterlife_insurance` (`P2B624AfterlifeInsuranceSpec`) - Afterlife Insurance (05501e88-d4c3-4474-92a9-c02ab15b107b)
//! 17. `place_counters` (`PlaceCountersSpec`) - Anim Pakal, Thousandth Moon (05551d91-50c6-46d1-86a4-cd3d177d0923)
//! 18. `casting.disguise.fixed-mana.v1` (`CastingDisguiseFixedManaV1Spec`) - Boltbender (055e1799-8188-48f4-854e-d3e28363084f)
//! 19. `offer_optional_effect` (`OfferOptionalEffectSpec`) - Perimeter Captain (05608055-d97a-4c8f-833d-47b3dd1ea255)
//! 20. `continuous-fixed-query-keyword-grant-v2` (`ContinuousFixedQueryKeywordGrantV2Spec`) - Phyrexian Awakening (0566ab5d-c804-4ac0-add2-87fc352b4c7e)
//! 21. `grant_target_graveyard_flashback` (`GrantTargetGraveyardFlashbackSpec`) - Stingcaster Mage (056b651e-e0e2-4333-9235-d1ffe8fcca29)
//! 22. `tap_targets` (`TapTargetsSpec`) - Snow Day (057729d0-f7ed-465b-91aa-fb2c6d6612b2)
//! 23. `put_card_from_hand` (`PutCardFromHandSpec`) - Minion of the Mighty (058062c7-071b-4b14-903d-ae8d2876b37f)
//! 24. `permission.attack.defender-current-numeric.v1` (`PermissionAttackDefenderCurrentNumericV1Spec`) - Bristlepack Sentry (05852d99-8f30-4318-913c-d0b1eaf8c222)
//! 25. `self_zone_move` (`SelfZoneMoveSpec`) - Shackles (05861ff2-ec85-43d1-b641-c5d2da819c03)
//! 26. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - Chart a Course (05878e49-93ad-4144-9c50-a0bb86126c2e)
//! 27. `fixed-typed-effect-placement-occurrence-trigger-v1` (`FixedTypedEffectPlacementOccurrenceTriggerV1Spec`) - Chekov and McCoy (058a5b8b-08bc-4021-8a8b-8e149941e775)
//! 28. `ability.activated.self-zone-move.v1` (`AbilityActivatedSelfZoneMoveV1Spec`) - Retrofitted Transmogrant (058dae67-807e-4542-ae51-f2b1216ffaed)
//! 29. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) - Inner-Flame Igniter (059788eb-2c55-4da2-bf54-aa2fa7954169)
//! 30. `search` (`SearchSpec`) - Infernal Rebirth (05a1e1ee-67f0-4158-a012-01612bc9cc70)
//! 31. `continuous.attached.fixed-characteristics.v1` (`ContinuousAttachedFixedCharacteristicsV1Spec`) - Darksteel Mutation (05a4f8ff-49da-42af-add5-6248c4b0644b)
//! 32. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) - Tar Pit Warrior (05a7ca83-e820-433f-b9e9-151e817d3708)
//! 33. `continuous.characteristics.fixed-public-state.v1` (`ContinuousCharacteristicsFixedPublicStateV1Spec`) - Isleback Spawn (05ad7ec4-f48d-4cbe-be58-f871dc19702b)
//! 34. `damage` (`DamageSpec`) - Viseling (05b9dccb-2364-4bca-a12e-8cb54a3f3a0b)
//! 35. `continuous-attached-fixed-characteristics-v1` (`ContinuousAttachedFixedCharacteristicsV105C5Spec`) - Colossification (05c5ee65-651b-4bfb-b57f-305026507135)
//! 36. `printed-flash-cast-permission-v1` (`PrintedFlashCastPermissionV1Spec`) - Tuvok, Chief Tactical Officer (05c5f17e-40f9-4259-9b03-03683e1c5ba6)
//! 37. `surveil` (`SurveilSpec`) - Twilight Diviner (05d7222b-cc08-4f1f-8e35-6058599572ba)
//! 38. `create_token` (`CreateTokenSpec`) - Elspeth, Sun's Champion (05e6b243-48a6-4a42-bc5f-413441de9c33)
//! 39. `casting.kicker.fixed-mana.v1` (`CastingKickerFixedManaV1Spec`) - Roost of Drakes (05e73886-8311-4a0d-9c8d-4a03c7f20ea2)
//! 40. `destroy` (`DestroySpec`) - Nicol Bolas, Planeswalker (05e9b55e-6329-48ec-b7d7-24c6b9692244)
//! 41. `continuous.characteristics.fixed-query-protection-grant.v2` (`ContinuousCharacteristicsFixedQueryProtectionGrantV2Spec`) - Feline Sovereign (05f0feb6-6783-49fd-acf6-68b44aaff846)
//! 42. `public_library_piles` (`PublicLibraryPilesSpec`) - Karn, Scion of Urza (060209fa-4b7d-4e08-bf8b-8759bba5641b)
//! 43. `fixed-typed-effect-step-trigger-v1` (`FixedTypedEffectStepTriggerV1Spec`) - Dawnhart Wardens (0604ed6c-a85f-41da-a163-0c414e57d133)
//! 44. `bounce` (`BounceSpec`) - Surging Aether (060b1a76-22a4-48a5-a353-4d0501367956)
//! 45. `tap` (`TapSpec`) - Fiend Binder (060c7999-ab81-4e37-af65-7cd219b693c8)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_39;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_39_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_39::dispatch_w8_bulk_2_9_39`
//!      (or directly to `super::w8_bulk_2_9_39::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_39_SCHEMA_VERSION: u16 = 6;

const K01_P2_B7_12_KARFELL_HARBINGER_EXACT_KEYS: &[&str] = &["op", "p2_b7_12_version", "player"];
const K02_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K03_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K04_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness", "until_controller_next_turn"];
const K05_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K06_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K07_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K08_ABILITY_STATIC_FLASH_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K09_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K10_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K11_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K12_REGENERATE_EXACT_KEYS: &[&str] = &["card", "op"];
const K13_REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_EXACT_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const K14_FIXED_TEMPORARY_DEFENDER_PERMISSION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K15_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K16_P2_B6_24_AFTERLIFE_INSURANCE_EXACT_KEYS: &[&str] = &["op", "p2_b6_24_version", "player"];
const K17_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K18_CASTING_DISGUISE_FIXED_MANA_V1_EXACT_KEYS: &[&str] = &["event", "face_down_method", "handler_id", "requires_complete_card_program", "schema_version"];
const K19_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K20_CONTINUOUS_FIXED_QUERY_KEYWORD_GRANT_V2_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K21_GRANT_TARGET_GRAVEYARD_FLASHBACK_EXACT_KEYS: &[&str] = &["card", "op", "schema_version"];
const K22_TAP_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op", "prohibit_next_untap"];
const K23_PUT_CARD_FROM_HAND_EXACT_KEYS: &[&str] = &["attacking_entry", "op", "player", "query", "schema_version", "tapped"];
const K24_PERMISSION_ATTACK_DEFENDER_CURRENT_NUMERIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version", "source_condition"];
const K25_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K26_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "player", "prefix_mechanic_ids"];
const K27_FIXED_TYPED_EFFECT_PLACEMENT_OCCURRENCE_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K28_ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "move", "requires_complete_card_program", "schema_version"];
const K29_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const K30_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K31_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K33_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K34_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K35_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_05C5_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K36_PRINTED_FLASH_CAST_PERMISSION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K37_SURVEIL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K38_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K39_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "kicker", "requires_complete_card_program", "schema_version"];
const K40_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K41_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_PROTECTION_GRANT_V2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K42_PUBLIC_LIBRARY_PILES_EXACT_KEYS: &[&str] = &["look_count", "op", "opponent_role", "player", "schema_version"];
const K43_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K44_BOUNCE_EXACT_KEYS: &[&str] = &["card", "op"];
const K45_TAP_EXACT_KEYS: &[&str] = &["card", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B712KarfellHarbingerSpec {
    pub op: String,
    pub p2_b7_12_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecTrustClosure {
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
pub struct PrintedKeywordListV1Spec {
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
    pub runtime: PrintedKeywordListV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub cards: String,
    pub keywords: Vec<Value>,
    pub maximum_targets: i64,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
    pub until_controller_next_turn: bool,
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
pub struct DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItem {
    pub definition: Value,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeEventConditionAllItem {
    pub field: String,
    pub op: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeEventCondition {
    pub all: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeEventConditionAllItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeProvenance {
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
    pub source_span: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1EffectsItem {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1GroupsItem {
    pub categories: Value,
    pub controller_relation: String,
    pub count: i64,
    pub id: String,
    pub subtypes_any: Value,
    pub zones: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1 {
    pub effects: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1EffectsItem>,
    pub groups: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1GroupsItem>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode2EffectsItem {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode2 {
    pub effects: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode2EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModes {
    pub mode_1: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1,
    pub mode_2: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTriggersItem {
    pub condition: Value,
    pub effect_nodes: Value,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTrustClosure {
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
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec {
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
    pub modes: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargets,
    pub timing_permissions: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTimingPermissions,
    pub triggers: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTriggersItem>,
    pub trust_closure: FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1SpecPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: AbilityStaticFlashV1SpecPermission,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1SpecFragmentValue {
    pub generic_cost: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerWardV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerWardV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[allow(non_snake_case)]
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbilityMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller: String,
    pub count: i64,
    pub creature: bool,
    pub zones: Vec<String>,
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
    pub target_schema: ActivationCatalogPinnedV1SpecAbilityTargetSchema,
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
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecContinuousEffectsItem {
    pub effect_nodes: Value,
}

#[allow(non_snake_case)]
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecCostsMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecCosts {
    pub activation_limit: String,
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: FixedTemporaryDefenderPermissionV1SpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecEffectNodesItem {
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub permission: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecRuntimeHandlersItem {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecRuntimeProvenance {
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
    pub source_span: FixedTemporaryDefenderPermissionV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<FixedTemporaryDefenderPermissionV1SpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: FixedTemporaryDefenderPermissionV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecTrustClosure {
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
pub struct FixedTemporaryDefenderPermissionV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<FixedTemporaryDefenderPermissionV1SpecContinuousEffectsItem>,
    pub copy_behavior: Vec<Value>,
    pub costs: FixedTemporaryDefenderPermissionV1SpecCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<FixedTemporaryDefenderPermissionV1SpecEffectNodesItem>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTemporaryDefenderPermissionV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTemporaryDefenderPermissionV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTemporaryDefenderPermissionV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedTemporaryDefenderPermissionV1SpecTrustClosure,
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
pub struct P2B624AfterlifeInsuranceSpec {
    pub op: String,
    pub p2_b6_24_version: i64,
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

#[allow(non_snake_case)]
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingDisguiseFixedManaV1SpecFaceDownMethodRequirements {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingDisguiseFixedManaV1SpecFaceDownMethod {
    pub method: String,
    pub requirements: CastingDisguiseFixedManaV1SpecFaceDownMethodRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingDisguiseFixedManaV1Spec {
    pub event: String,
    pub face_down_method: CastingDisguiseFixedManaV1SpecFaceDownMethod,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<OfferOptionalEffectSpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecContinuousEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecRuntimeHandlersItem {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecRuntimeProvenance {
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
    pub source_span: ContinuousFixedQueryKeywordGrantV2SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<ContinuousFixedQueryKeywordGrantV2SpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: ContinuousFixedQueryKeywordGrantV2SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecStaticEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryKeywordGrantV2SpecTrustClosure {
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
pub struct ContinuousFixedQueryKeywordGrantV2Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<ContinuousFixedQueryKeywordGrantV2SpecContinuousEffectsItem>,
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
    pub runtime: ContinuousFixedQueryKeywordGrantV2SpecRuntime,
    pub semantic_key: String,
    pub source_span: ContinuousFixedQueryKeywordGrantV2SpecSourceSpan,
    pub static_effects: Vec<ContinuousFixedQueryKeywordGrantV2SpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: ContinuousFixedQueryKeywordGrantV2SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ContinuousFixedQueryKeywordGrantV2SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardFlashbackSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub prohibit_next_untap: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpecQuery {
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
pub struct PutCardFromHandSpec {
    pub attacking_entry: bool,
    pub op: String,
    pub player: String,
    pub query: PutCardFromHandSpecQuery,
    pub schema_version: i64,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionAttackDefenderCurrentNumericV1SpecSourceConditionPredicateNumericCharacteristic {
    pub characteristic: String,
    pub comparison: String,
    pub value: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionAttackDefenderCurrentNumericV1SpecSourceConditionPredicate {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub commander: Option<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub minimum_color_count: Option<Value>,
    pub numeric_characteristic: PermissionAttackDefenderCurrentNumericV1SpecSourceConditionPredicateNumericCharacteristic,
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
pub struct PermissionAttackDefenderCurrentNumericV1SpecSourceCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: PermissionAttackDefenderCurrentNumericV1SpecSourceConditionPredicate,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionAttackDefenderCurrentNumericV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
    pub source_condition: PermissionAttackDefenderCurrentNumericV1SpecSourceCondition,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecConditionHistoryQuery {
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
pub struct ApplyIfPublicConditionSpecCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub history_query: ApplyIfPublicConditionSpecConditionHistoryQuery,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecEffectsItem {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Value,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<ApplyIfPublicConditionSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub player: String,
    pub prefix_mechanic_ids: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecEffectNodesItem {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeEventConditionAllItem {
    pub field: String,
    pub op: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeEventCondition {
    pub all: Vec<FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeEventConditionAllItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeProvenance {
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
    pub source_span: FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeTriggerLimit {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trigger_limit: FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntimeTriggerLimit,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecTriggersItem {
    pub condition: Value,
    pub effect_nodes: Value,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1SpecTrustClosure {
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
pub struct FixedTypedEffectPlacementOccurrenceTriggerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<FixedTypedEffectPlacementOccurrenceTriggerV1SpecEffectNodesItem>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectPlacementOccurrenceTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectPlacementOccurrenceTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTypedEffectPlacementOccurrenceTriggerV1SpecTimingPermissions,
    pub triggers: Vec<FixedTypedEffectPlacementOccurrenceTriggerV1SpecTriggersItem>,
    pub trust_closure: FixedTypedEffectPlacementOccurrenceTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[allow(non_snake_case)]
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1SpecMoveAbilityMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1SpecMoveAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: Option<Value>,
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
    pub mana: AbilityActivatedSelfZoneMoveV1SpecMoveAbilityMana,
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
pub struct AbilityActivatedSelfZoneMoveV1SpecMoveEntryCounter {
    pub amount: i64,
    pub counter_name: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1SpecMove {
    pub ability: AbilityActivatedSelfZoneMoveV1SpecMoveAbility,
    pub destination: String,
    pub entry_counter: AbilityActivatedSelfZoneMoveV1SpecMoveEntryCounter,
    pub origin: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1Spec {
    pub event: String,
    pub handler_id: String,
    pub r#move: AbilityActivatedSelfZoneMoveV1SpecMove,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub power: i64,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub selector: SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecCondition {
    pub relation: String,
    pub types_all: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifierTypeOperationsItem {
    pub field: String,
    pub op: String,
    pub values: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub add_ability_fragments: Vec<Value>,
    pub add_rules_text: Vec<Value>,
    pub base_power: i64,
    pub base_toughness: i64,
    pub color_operations: Vec<Value>,
    pub power: i64,
    pub quantity: Option<Value>,
    pub quantity_power: i64,
    pub quantity_toughness: i64,
    pub remove_abilities: Vec<Value>,
    pub remove_all_abilities: bool,
    pub toughness: i64,
    pub type_operations: Vec<ContinuousAttachedFixedCharacteristicsV1SpecModifierTypeOperationsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub condition: ContinuousAttachedFixedCharacteristicsV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAttachedFixedCharacteristicsV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: Option<Value>,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecModifier {
    pub add_abilities: Vec<Value>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub fact: String,
    pub fact_parameter: String,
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
pub struct DamageSpecAmountHandDifference {
    pub constant: i64,
    pub direction: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecAmount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub hand_difference: DamageSpecAmountHandDifference,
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
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecContinuousEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecRuntimeHandlersItem {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecRuntimeProvenance {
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
    pub source_span: ContinuousAttachedFixedCharacteristicsV105C5SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<ContinuousAttachedFixedCharacteristicsV105C5SpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: ContinuousAttachedFixedCharacteristicsV105C5SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecStaticEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV105C5SpecTrustClosure {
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
pub struct ContinuousAttachedFixedCharacteristicsV105C5Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<ContinuousAttachedFixedCharacteristicsV105C5SpecContinuousEffectsItem>,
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
    pub runtime: ContinuousAttachedFixedCharacteristicsV105C5SpecRuntime,
    pub semantic_key: String,
    pub source_span: ContinuousAttachedFixedCharacteristicsV105C5SpecSourceSpan,
    pub static_effects: Vec<ContinuousAttachedFixedCharacteristicsV105C5SpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: ContinuousAttachedFixedCharacteristicsV105C5SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ContinuousAttachedFixedCharacteristicsV105C5SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecContinuousEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecRuntimeHandlersItem {
    pub event: String,
    pub handler_id: String,
    pub permission: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecRuntimeProvenance {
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
    pub source_span: PrintedFlashCastPermissionV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<PrintedFlashCastPermissionV1SpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: PrintedFlashCastPermissionV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecStaticEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecTrustClosure {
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
pub struct PrintedFlashCastPermissionV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<PrintedFlashCastPermissionV1SpecContinuousEffectsItem>,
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
    pub runtime: PrintedFlashCastPermissionV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedFlashCastPermissionV1SpecSourceSpan,
    pub static_effects: Vec<PrintedFlashCastPermissionV1SpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedFlashCastPermissionV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedFlashCastPermissionV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<String>,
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

#[allow(non_snake_case)]
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerFixedManaV1SpecKickerManaCost {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerFixedManaV1SpecKicker {
    pub ability_id: String,
    pub cost_text: String,
    pub line_index: i64,
    pub mana_cost: CastingKickerFixedManaV1SpecKickerManaCost,
    pub oracle_line: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerFixedManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub kicker: CastingKickerFixedManaV1SpecKicker,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecConditionPredicate {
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
pub struct ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecModifier {
    pub add_abilities: Vec<String>,
    pub add_ability_fragments: Vec<ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecModifierAddAbilityFragmentsItem>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryProtectionGrantV2Spec {
    pub condition: ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedQueryProtectionGrantV2SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicLibraryPilesSpec {
    pub look_count: i64,
    pub op: String,
    pub opponent_role: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecContinuousEffectsItem {
    pub effect_nodes: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecEffectNodesItem {
    pub op: String,
    pub power: i64,
    pub predicate: Value,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeEventCondition {
    pub all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeProvenance {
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
    pub source_span: FixedTypedEffectStepTriggerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: FixedTypedEffectStepTriggerV1SpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedTypedEffectStepTriggerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTriggersItem {
    pub condition: Value,
    pub effect_nodes: Value,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTrustClosure {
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
pub struct FixedTypedEffectStepTriggerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<FixedTypedEffectStepTriggerV1SpecContinuousEffectsItem>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<FixedTypedEffectStepTriggerV1SpecEffectNodesItem>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectStepTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectStepTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTypedEffectStepTriggerV1SpecTimingPermissions,
    pub triggers: Vec<FixedTypedEffectStepTriggerV1SpecTriggersItem>,
    pub trust_closure: FixedTypedEffectStepTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

// ---------------------------------------------------------------------------
// Unified Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2939Spec {
    P2B712KarfellHarbinger(P2B712KarfellHarbingerSpec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    Draw(DrawSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    DestroyTargets(DestroyTargetsSpec),
    FixedTypedEffectSourceCombatDamagePlayerTriggerV1(FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec),
    AbilityStaticFlashV1(AbilityStaticFlashV1Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    AbilityTriggerWardV1(AbilityTriggerWardV1Spec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    Regenerate(RegenerateSpec),
    ReplacementZoneSelfEntryCounterV1(ReplacementZoneSelfEntryCounterV1Spec),
    FixedTemporaryDefenderPermissionV1(FixedTemporaryDefenderPermissionV1Spec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    P2B624AfterlifeInsurance(P2B624AfterlifeInsuranceSpec),
    PlaceCounters(PlaceCountersSpec),
    CastingDisguiseFixedManaV1(CastingDisguiseFixedManaV1Spec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ContinuousFixedQueryKeywordGrantV2(ContinuousFixedQueryKeywordGrantV2Spec),
    GrantTargetGraveyardFlashback(GrantTargetGraveyardFlashbackSpec),
    TapTargets(TapTargetsSpec),
    PutCardFromHand(PutCardFromHandSpec),
    PermissionAttackDefenderCurrentNumericV1(PermissionAttackDefenderCurrentNumericV1Spec),
    SelfZoneMove(SelfZoneMoveSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    FixedTypedEffectPlacementOccurrenceTriggerV1(FixedTypedEffectPlacementOccurrenceTriggerV1Spec),
    AbilityActivatedSelfZoneMoveV1(AbilityActivatedSelfZoneMoveV1Spec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    Search(SearchSpec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    Damage(DamageSpec),
    ContinuousAttachedFixedCharacteristicsV105C5(ContinuousAttachedFixedCharacteristicsV105C5Spec),
    PrintedFlashCastPermissionV1(PrintedFlashCastPermissionV1Spec),
    Surveil(SurveilSpec),
    CreateToken(CreateTokenSpec),
    CastingKickerFixedManaV1(CastingKickerFixedManaV1Spec),
    Destroy(DestroySpec),
    ContinuousCharacteristicsFixedQueryProtectionGrantV2(ContinuousCharacteristicsFixedQueryProtectionGrantV2Spec),
    PublicLibraryPiles(PublicLibraryPilesSpec),
    FixedTypedEffectStepTriggerV1(FixedTypedEffectStepTriggerV1Spec),
    Bounce(BounceSpec),
    Tap(TapSpec),
}

// ---------------------------------------------------------------------------
// Strict Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_p2_b7_12_karfell_harbinger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B712KarfellHarbingerSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "p2_b7_12_karfell_harbinger requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("p2_b7_12_karfell_harbinger spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K01_P2_B7_12_KARFELL_HARBINGER_EXACT_KEYS) {
        return Err(LoweringError::native("p2_b7_12_karfell_harbinger spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("p2_b7_12_karfell_harbinger") => {}
        _ => {
            return Err(LoweringError::native("p2_b7_12_karfell_harbinger spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("p2_b7_12_karfell_harbinger spec deserialize failed: {err}")))
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K02_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native("printed-keyword-list-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("printed-keyword-list-v1") => {}
        _ => {
            return Err(LoweringError::native("printed-keyword-list-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("printed-keyword-list-v1 spec deserialize failed: {err}")))
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K03_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("draw spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("draw") => {}
        _ => {
            return Err(LoweringError::native("draw spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("draw spec deserialize failed: {err}")))
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_source_characteristics_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_source_characteristics_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K04_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("apply_source_characteristics_until_end_of_turn spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("apply_source_characteristics_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("apply_source_characteristics_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_source_characteristics_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_ability_static_enchant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.enchant.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.enchant.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K05_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.enchant.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("ability.static.enchant.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.static.enchant.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.enchant.v1 spec deserialize failed: {err}")))
}

pub fn parse_destroy_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "destroy_targets requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("destroy_targets spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K06_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native("destroy_targets spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("destroy_targets") => {}
        _ => {
            return Err(LoweringError::native("destroy_targets spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("destroy_targets spec deserialize failed: {err}")))
}

pub fn parse_fixed_typed_effect_source_combat_damage_player_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-typed-effect-source-combat-damage-player-trigger-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-typed-effect-source-combat-damage-player-trigger-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K07_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-typed-effect-source-combat-damage-player-trigger-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("fixed-typed-effect-source-combat-damage-player-trigger-v1") => {}
        _ => {
            return Err(LoweringError::native("fixed-typed-effect-source-combat-damage-player-trigger-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-typed-effect-source-combat-damage-player-trigger-v1 spec deserialize failed: {err}")))
}

pub fn parse_ability_static_flash_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticFlashV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.flash.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.flash.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K08_ABILITY_STATIC_FLASH_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.flash.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("ability.static.flash.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.static.flash.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.flash.v1 spec deserialize failed: {err}")))
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_stats_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K09_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("modify_stats_until_end_of_turn spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("modify_stats_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("modify_stats_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modify_stats_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_ability_trigger_ward_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityTriggerWardV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.trigger.ward.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.trigger.ward.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K10_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.trigger.ward.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("ability.trigger.ward.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.trigger.ward.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.trigger.ward.v1 spec deserialize failed: {err}")))
}

pub fn parse_activation_catalog_pinned_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "activation.catalog.pinned.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("activation.catalog.pinned.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K11_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS) {
        return Err(LoweringError::native("activation.catalog.pinned.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("activation.catalog.pinned.v1") => {}
        _ => {
            return Err(LoweringError::native("activation.catalog.pinned.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("activation.catalog.pinned.v1 spec deserialize failed: {err}")))
}

pub fn parse_regenerate_spec(schema_version: u16, node: &Value) -> LoweringResult<RegenerateSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "regenerate requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("regenerate spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K12_REGENERATE_EXACT_KEYS) {
        return Err(LoweringError::native("regenerate spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("regenerate") => {}
        _ => {
            return Err(LoweringError::native("regenerate spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("regenerate spec deserialize failed: {err}")))
}

pub fn parse_replacement_zone_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.self-entry-counter.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.self-entry-counter.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K13_REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.zone.self-entry-counter.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("replacement.zone.self-entry-counter.v1") => {}
        _ => {
            return Err(LoweringError::native("replacement.zone.self-entry-counter.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("replacement.zone.self-entry-counter.v1 spec deserialize failed: {err}")))
}

pub fn parse_fixed_temporary_defender_permission_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTemporaryDefenderPermissionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-temporary-defender-permission-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-temporary-defender-permission-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K14_FIXED_TEMPORARY_DEFENDER_PERMISSION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-temporary-defender-permission-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("fixed-temporary-defender-permission-v1") => {}
        _ => {
            return Err(LoweringError::native("fixed-temporary-defender-permission-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-temporary-defender-permission-v1 spec deserialize failed: {err}")))
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.ability.fixed-query-keyword-grant.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.ability.fixed-query-keyword-grant.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K15_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.ability.fixed-query-keyword-grant.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("continuous.ability.fixed-query-keyword-grant.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.ability.fixed-query-keyword-grant.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.ability.fixed-query-keyword-grant.v1 spec deserialize failed: {err}")))
}

pub fn parse_p2_b6_24_afterlife_insurance_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B624AfterlifeInsuranceSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "p2_b6_24_afterlife_insurance requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("p2_b6_24_afterlife_insurance spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K16_P2_B6_24_AFTERLIFE_INSURANCE_EXACT_KEYS) {
        return Err(LoweringError::native("p2_b6_24_afterlife_insurance spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("p2_b6_24_afterlife_insurance") => {}
        _ => {
            return Err(LoweringError::native("p2_b6_24_afterlife_insurance spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("p2_b6_24_afterlife_insurance spec deserialize failed: {err}")))
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K17_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native("place_counters spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("place_counters") => {}
        _ => {
            return Err(LoweringError::native("place_counters spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("place_counters spec deserialize failed: {err}")))
}

pub fn parse_casting_disguise_fixed_mana_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CastingDisguiseFixedManaV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "casting.disguise.fixed-mana.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("casting.disguise.fixed-mana.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K18_CASTING_DISGUISE_FIXED_MANA_V1_EXACT_KEYS) {
        return Err(LoweringError::native("casting.disguise.fixed-mana.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("casting.disguise.fixed-mana.v1") => {}
        _ => {
            return Err(LoweringError::native("casting.disguise.fixed-mana.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("casting.disguise.fixed-mana.v1 spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_effect requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_effect spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K19_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_effect spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("offer_optional_effect") => {}
        _ => {
            return Err(LoweringError::native("offer_optional_effect spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_effect spec deserialize failed: {err}")))
}

pub fn parse_continuous_fixed_query_keyword_grant_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousFixedQueryKeywordGrantV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous-fixed-query-keyword-grant-v2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous-fixed-query-keyword-grant-v2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K20_CONTINUOUS_FIXED_QUERY_KEYWORD_GRANT_V2_EXACT_KEYS) {
        return Err(LoweringError::native("continuous-fixed-query-keyword-grant-v2 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("continuous-fixed-query-keyword-grant-v2") => {}
        _ => {
            return Err(LoweringError::native("continuous-fixed-query-keyword-grant-v2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous-fixed-query-keyword-grant-v2 spec deserialize failed: {err}")))
}

pub fn parse_grant_target_graveyard_flashback_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantTargetGraveyardFlashbackSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "grant_target_graveyard_flashback requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("grant_target_graveyard_flashback spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K21_GRANT_TARGET_GRAVEYARD_FLASHBACK_EXACT_KEYS) {
        return Err(LoweringError::native("grant_target_graveyard_flashback spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("grant_target_graveyard_flashback") => {}
        _ => {
            return Err(LoweringError::native("grant_target_graveyard_flashback spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("grant_target_graveyard_flashback spec deserialize failed: {err}")))
}

pub fn parse_tap_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<TapTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "tap_targets requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("tap_targets spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K22_TAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native("tap_targets spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("tap_targets") => {}
        _ => {
            return Err(LoweringError::native("tap_targets spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("tap_targets spec deserialize failed: {err}")))
}

pub fn parse_put_card_from_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<PutCardFromHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "put_card_from_hand requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("put_card_from_hand spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K23_PUT_CARD_FROM_HAND_EXACT_KEYS) {
        return Err(LoweringError::native("put_card_from_hand spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("put_card_from_hand") => {}
        _ => {
            return Err(LoweringError::native("put_card_from_hand spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("put_card_from_hand spec deserialize failed: {err}")))
}

pub fn parse_permission_attack_defender_current_numeric_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionAttackDefenderCurrentNumericV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "permission.attack.defender-current-numeric.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("permission.attack.defender-current-numeric.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K24_PERMISSION_ATTACK_DEFENDER_CURRENT_NUMERIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native("permission.attack.defender-current-numeric.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("permission.attack.defender-current-numeric.v1") => {}
        _ => {
            return Err(LoweringError::native("permission.attack.defender-current-numeric.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("permission.attack.defender-current-numeric.v1 spec deserialize failed: {err}")))
}

pub fn parse_self_zone_move_spec(schema_version: u16, node: &Value) -> LoweringResult<SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "self_zone_move requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("self_zone_move spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K25_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native("self_zone_move spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("self_zone_move") => {}
        _ => {
            return Err(LoweringError::native("self_zone_move spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("self_zone_move spec deserialize failed: {err}")))
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K26_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native("apply_if_public_condition spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("apply_if_public_condition") => {}
        _ => {
            return Err(LoweringError::native("apply_if_public_condition spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_if_public_condition spec deserialize failed: {err}")))
}

pub fn parse_fixed_typed_effect_placement_occurrence_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectPlacementOccurrenceTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-typed-effect-placement-occurrence-trigger-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-typed-effect-placement-occurrence-trigger-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K27_FIXED_TYPED_EFFECT_PLACEMENT_OCCURRENCE_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-typed-effect-placement-occurrence-trigger-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("fixed-typed-effect-placement-occurrence-trigger-v1") => {}
        _ => {
            return Err(LoweringError::native("fixed-typed-effect-placement-occurrence-trigger-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-typed-effect-placement-occurrence-trigger-v1 spec deserialize failed: {err}")))
}

pub fn parse_ability_activated_self_zone_move_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedSelfZoneMoveV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.activated.self-zone-move.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.activated.self-zone-move.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K28_ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.activated.self-zone-move.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("ability.activated.self-zone-move.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.activated.self-zone-move.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.activated.self-zone-move.v1 spec deserialize failed: {err}")))
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_all_matching_permanents_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_all_matching_permanents_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K29_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("modify_all_matching_permanents_until_end_of_turn spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("modify_all_matching_permanents_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("modify_all_matching_permanents_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modify_all_matching_permanents_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "search requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("search spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K30_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native("search spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("search") => {}
        _ => {
            return Err(LoweringError::native("search spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("search spec deserialize failed: {err}")))
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.attached.fixed-characteristics.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K31_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.attached.fixed-characteristics.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("continuous.attached.fixed-characteristics.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.attached.fixed-characteristics.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.attached.fixed-characteristics.v1 spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_mana_payment spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("offer_optional_mana_payment") => {}
        _ => {
            return Err(LoweringError::native("offer_optional_mana_payment spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_mana_payment spec deserialize failed: {err}")))
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.characteristics.fixed-public-state.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.characteristics.fixed-public-state.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K33_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.characteristics.fixed-public-state.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("continuous.characteristics.fixed-public-state.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.characteristics.fixed-public-state.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.characteristics.fixed-public-state.v1 spec deserialize failed: {err}")))
}

pub fn parse_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "damage requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K34_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native("damage spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("damage") => {}
        _ => {
            return Err(LoweringError::native("damage spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage spec deserialize failed: {err}")))
}

pub fn parse_continuous_attached_fixed_characteristics_v1_05c5_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV105C5Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous-attached-fixed-characteristics-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous-attached-fixed-characteristics-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K35_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_05C5_EXACT_KEYS) {
        return Err(LoweringError::native("continuous-attached-fixed-characteristics-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("continuous-attached-fixed-characteristics-v1") => {}
        _ => {
            return Err(LoweringError::native("continuous-attached-fixed-characteristics-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous-attached-fixed-characteristics-v1 spec deserialize failed: {err}")))
}

pub fn parse_printed_flash_cast_permission_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedFlashCastPermissionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-flash-cast-permission-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-flash-cast-permission-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K36_PRINTED_FLASH_CAST_PERMISSION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("printed-flash-cast-permission-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("printed-flash-cast-permission-v1") => {}
        _ => {
            return Err(LoweringError::native("printed-flash-cast-permission-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("printed-flash-cast-permission-v1 spec deserialize failed: {err}")))
}

pub fn parse_surveil_spec(schema_version: u16, node: &Value) -> LoweringResult<SurveilSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "surveil requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("surveil spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K37_SURVEIL_EXACT_KEYS) {
        return Err(LoweringError::native("surveil spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("surveil") => {}
        _ => {
            return Err(LoweringError::native("surveil spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("surveil spec deserialize failed: {err}")))
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "create_token requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("create_token spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K38_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native("create_token spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("create_token") => {}
        _ => {
            return Err(LoweringError::native("create_token spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token spec deserialize failed: {err}")))
}

pub fn parse_casting_kicker_fixed_mana_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CastingKickerFixedManaV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "casting.kicker.fixed-mana.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("casting.kicker.fixed-mana.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K39_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS) {
        return Err(LoweringError::native("casting.kicker.fixed-mana.v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("casting.kicker.fixed-mana.v1") => {}
        _ => {
            return Err(LoweringError::native("casting.kicker.fixed-mana.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("casting.kicker.fixed-mana.v1 spec deserialize failed: {err}")))
}

pub fn parse_destroy_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "destroy requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("destroy spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K40_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native("destroy spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("destroy") => {}
        _ => {
            return Err(LoweringError::native("destroy spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("destroy spec deserialize failed: {err}")))
}

pub fn parse_continuous_characteristics_fixed_query_protection_grant_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedQueryProtectionGrantV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.characteristics.fixed-query-protection-grant.v2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.characteristics.fixed-query-protection-grant.v2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K41_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_PROTECTION_GRANT_V2_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.characteristics.fixed-query-protection-grant.v2 spec has missing or unexpected keys"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    match tag {
        Some("continuous.characteristics.fixed-query-protection-grant.v2") => {}
        _ => {
            return Err(LoweringError::native("continuous.characteristics.fixed-query-protection-grant.v2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.characteristics.fixed-query-protection-grant.v2 spec deserialize failed: {err}")))
}

pub fn parse_public_library_piles_spec(schema_version: u16, node: &Value) -> LoweringResult<PublicLibraryPilesSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "public_library_piles requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("public_library_piles spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K42_PUBLIC_LIBRARY_PILES_EXACT_KEYS) {
        return Err(LoweringError::native("public_library_piles spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("public_library_piles") => {}
        _ => {
            return Err(LoweringError::native("public_library_piles spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("public_library_piles spec deserialize failed: {err}")))
}

pub fn parse_fixed_typed_effect_step_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectStepTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-typed-effect-step-trigger-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-typed-effect-step-trigger-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K43_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-typed-effect-step-trigger-v1 spec has missing or unexpected keys"));
    }
    let tag = map.get("runtime").and_then(Value::as_object).and_then(|rt| rt.get("provenance")).and_then(Value::as_object).and_then(|p| p.get("template_id")).and_then(Value::as_str);
    match tag {
        Some("fixed-typed-effect-step-trigger-v1") => {}
        _ => {
            return Err(LoweringError::native("fixed-typed-effect-step-trigger-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-typed-effect-step-trigger-v1 spec deserialize failed: {err}")))
}

pub fn parse_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "bounce requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("bounce spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K44_BOUNCE_EXACT_KEYS) {
        return Err(LoweringError::native("bounce spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("bounce") => {}
        _ => {
            return Err(LoweringError::native("bounce spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("bounce spec deserialize failed: {err}")))
}

pub fn parse_tap_spec(schema_version: u16, node: &Value) -> LoweringResult<TapSpec> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "tap requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("tap spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K45_TAP_EXACT_KEYS) {
        return Err(LoweringError::native("tap spec has missing or unexpected keys"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    match tag {
        Some("tap") => {}
        _ => {
            return Err(LoweringError::native("tap spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("tap spec deserialize failed: {err}")))
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_39(
    schema_version: u16,
    key: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2939Spec>> {
    if schema_version < MIN_W8_BULK_2_9_39_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_39 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_39_SCHEMA_VERSION,
            schema_version
        )));
    }
    match key {
        "p2_b7_12_karfell_harbinger" => Ok(Some(W8Bulk2939Spec::P2B712KarfellHarbinger(parse_p2_b7_12_karfell_harbinger_spec(schema_version, node)?))),
        "printed-keyword-list-v1" => Ok(Some(W8Bulk2939Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?))),
        "draw" => Ok(Some(W8Bulk2939Spec::Draw(parse_draw_spec(schema_version, node)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2939Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?))),
        "ability.static.enchant.v1" => Ok(Some(W8Bulk2939Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, node)?))),
        "destroy_targets" => Ok(Some(W8Bulk2939Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, node)?))),
        "fixed-typed-effect-source-combat-damage-player-trigger-v1" => Ok(Some(W8Bulk2939Spec::FixedTypedEffectSourceCombatDamagePlayerTriggerV1(parse_fixed_typed_effect_source_combat_damage_player_trigger_v1_spec(schema_version, node)?))),
        "ability.static.flash.v1" => Ok(Some(W8Bulk2939Spec::AbilityStaticFlashV1(parse_ability_static_flash_v1_spec(schema_version, node)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2939Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?))),
        "ability.trigger.ward.v1" => Ok(Some(W8Bulk2939Spec::AbilityTriggerWardV1(parse_ability_trigger_ward_v1_spec(schema_version, node)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2939Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, node)?))),
        "regenerate" => Ok(Some(W8Bulk2939Spec::Regenerate(parse_regenerate_spec(schema_version, node)?))),
        "replacement.zone.self-entry-counter.v1" => Ok(Some(W8Bulk2939Spec::ReplacementZoneSelfEntryCounterV1(parse_replacement_zone_self_entry_counter_v1_spec(schema_version, node)?))),
        "fixed-temporary-defender-permission-v1" => Ok(Some(W8Bulk2939Spec::FixedTemporaryDefenderPermissionV1(parse_fixed_temporary_defender_permission_v1_spec(schema_version, node)?))),
        "continuous.ability.fixed-query-keyword-grant.v1" => Ok(Some(W8Bulk2939Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, node)?))),
        "p2_b6_24_afterlife_insurance" => Ok(Some(W8Bulk2939Spec::P2B624AfterlifeInsurance(parse_p2_b6_24_afterlife_insurance_spec(schema_version, node)?))),
        "place_counters" => Ok(Some(W8Bulk2939Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?))),
        "casting.disguise.fixed-mana.v1" => Ok(Some(W8Bulk2939Spec::CastingDisguiseFixedManaV1(parse_casting_disguise_fixed_mana_v1_spec(schema_version, node)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2939Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?))),
        "continuous-fixed-query-keyword-grant-v2" => Ok(Some(W8Bulk2939Spec::ContinuousFixedQueryKeywordGrantV2(parse_continuous_fixed_query_keyword_grant_v2_spec(schema_version, node)?))),
        "grant_target_graveyard_flashback" => Ok(Some(W8Bulk2939Spec::GrantTargetGraveyardFlashback(parse_grant_target_graveyard_flashback_spec(schema_version, node)?))),
        "tap_targets" => Ok(Some(W8Bulk2939Spec::TapTargets(parse_tap_targets_spec(schema_version, node)?))),
        "put_card_from_hand" => Ok(Some(W8Bulk2939Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, node)?))),
        "permission.attack.defender-current-numeric.v1" => Ok(Some(W8Bulk2939Spec::PermissionAttackDefenderCurrentNumericV1(parse_permission_attack_defender_current_numeric_v1_spec(schema_version, node)?))),
        "self_zone_move" => Ok(Some(W8Bulk2939Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, node)?))),
        "apply_if_public_condition" => Ok(Some(W8Bulk2939Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?))),
        "fixed-typed-effect-placement-occurrence-trigger-v1" => Ok(Some(W8Bulk2939Spec::FixedTypedEffectPlacementOccurrenceTriggerV1(parse_fixed_typed_effect_placement_occurrence_trigger_v1_spec(schema_version, node)?))),
        "ability.activated.self-zone-move.v1" => Ok(Some(W8Bulk2939Spec::AbilityActivatedSelfZoneMoveV1(parse_ability_activated_self_zone_move_v1_spec(schema_version, node)?))),
        "modify_all_matching_permanents_until_end_of_turn" => Ok(Some(W8Bulk2939Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, node)?))),
        "search" => Ok(Some(W8Bulk2939Spec::Search(parse_search_spec(schema_version, node)?))),
        "continuous.attached.fixed-characteristics.v1" => Ok(Some(W8Bulk2939Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2939Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?))),
        "continuous.characteristics.fixed-public-state.v1" => Ok(Some(W8Bulk2939Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, node)?))),
        "damage" => Ok(Some(W8Bulk2939Spec::Damage(parse_damage_spec(schema_version, node)?))),
        "continuous-attached-fixed-characteristics-v1" => Ok(Some(W8Bulk2939Spec::ContinuousAttachedFixedCharacteristicsV105C5(parse_continuous_attached_fixed_characteristics_v1_05c5_spec(schema_version, node)?))),
        "printed-flash-cast-permission-v1" => Ok(Some(W8Bulk2939Spec::PrintedFlashCastPermissionV1(parse_printed_flash_cast_permission_v1_spec(schema_version, node)?))),
        "surveil" => Ok(Some(W8Bulk2939Spec::Surveil(parse_surveil_spec(schema_version, node)?))),
        "create_token" => Ok(Some(W8Bulk2939Spec::CreateToken(parse_create_token_spec(schema_version, node)?))),
        "casting.kicker.fixed-mana.v1" => Ok(Some(W8Bulk2939Spec::CastingKickerFixedManaV1(parse_casting_kicker_fixed_mana_v1_spec(schema_version, node)?))),
        "destroy" => Ok(Some(W8Bulk2939Spec::Destroy(parse_destroy_spec(schema_version, node)?))),
        "continuous.characteristics.fixed-query-protection-grant.v2" => Ok(Some(W8Bulk2939Spec::ContinuousCharacteristicsFixedQueryProtectionGrantV2(parse_continuous_characteristics_fixed_query_protection_grant_v2_spec(schema_version, node)?))),
        "public_library_piles" => Ok(Some(W8Bulk2939Spec::PublicLibraryPiles(parse_public_library_piles_spec(schema_version, node)?))),
        "fixed-typed-effect-step-trigger-v1" => Ok(Some(W8Bulk2939Spec::FixedTypedEffectStepTriggerV1(parse_fixed_typed_effect_step_trigger_v1_spec(schema_version, node)?))),
        "bounce" => Ok(Some(W8Bulk2939Spec::Bounce(parse_bounce_spec(schema_version, node)?))),
        "tap" => Ok(Some(W8Bulk2939Spec::Tap(parse_tap_spec(schema_version, node)?))),
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid sample JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"op\": \"p2_b7_12_karfell_harbinger\", \"p2_b7_12_version\": 1, \"player\": \"$controller\"}");
        let s01 = parse_p2_b7_12_karfell_harbinger_spec(6, &n01).expect("p2_b7_12_karfell_harbinger");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "p2_b7_12_karfell_harbinger", &n01).expect("dispatch"), Some(W8Bulk2939Spec::P2B712KarfellHarbinger(ref d)) if d == &s01));
        let n02 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Waterspout Djinn \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"cf91c5c2821d00c778c2a33289d8beb83624c6a27e3e0ed898a9d778ee606390\", \"source_oracle_hash\": \"218821852ec764febfc2d3a8ac6a435e79f1f9a6168c7e9d132bb36fb1ed97b3\", \"source_rulings_hash\": \"db0c718bdab0ee3a4ca5fa9ba2119ce853260c5beab5ca18f19398beec59de93\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"050dac46-9ba0-4b8a-b61b-1c7ec6f3723a:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s02 = parse_printed_keyword_list_v1_spec(6, &n02).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "printed-keyword-list-v1", &n02).expect("dispatch"), Some(W8Bulk2939Spec::PrintedKeywordListV1(ref d)) if d == &s02));
        let n03 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s03 = parse_draw_spec(6, &n03).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "draw", &n03).expect("dispatch"), Some(W8Bulk2939Spec::Draw(ref d)) if d == &s03));
        let n04 = sample_payload("{\"cards\": \"$targets\", \"keywords\": [], \"maximum_targets\": 1, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": -2, \"schema_version\": 6, \"toughness\": -1, \"until_controller_next_turn\": true}");
        let s04 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n04).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "apply_source_characteristics_until_end_of_turn", &n04).expect("dispatch"), Some(W8Bulk2939Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s04));
        let n05 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"you\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s05 = parse_ability_static_enchant_v1_spec(6, &n05).expect("ability.static.enchant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "ability.static.enchant.v1", &n05).expect("dispatch"), Some(W8Bulk2939Spec::AbilityStaticEnchantV1(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"destroy_targets\"}");
        let s06 = parse_destroy_targets_spec(6, &n06).expect("destroy_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "destroy_targets", &n06).expect("dispatch"), Some(W8Bulk2939Spec::DestroyTargets(ref d)) if d == &s06));
        let n07 = sample_payload("{\"ability_id\": \"trigger:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_effect\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_damage\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Bejeweled Warg \u{2014} Whenever this creature deals combat damage to a player, choose one \u{2014}\\n\u{2022} Put a +1/+1 counter on target Wolf you control.\\n\u{2022} Create a Treasure token. (It's an artifact with \\\"{T}, Sacrifice this token: Add one mana of any color.\\\")\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_1_target_1\", \"subtypes_any\": [\"wolf\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-122-counters\", \"cr-115-targets\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-damage\", \"fixed-nonrepeating-modal\", \"cr-122-counters\", \"cr-115-targets\", \"cr-111-tokens\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"target_kind\", \"op\": \"eq\", \"value\": \"player\"}, {\"field\": \"combat\", \"op\": \"truthy\", \"value\": true}, {\"field\": \"source_logical_object_id\", \"op\": \"eq\", \"value\": \"$source.logical_object_id\"}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"ed4386af7c26e30fbd028ccf93de75ed847d679ff95a02d67ede1a6c7db0e537\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"3ab4f866f22a0ec799a4bd57d27681c49ee2bee754707e1f9e1e9ce1a977f4e7\", \"source_oracle_hash\": \"d494b33b711e4ce8b76521652ce52ad56bd00fb8c60a6bc23f5a181d5ea6e2de\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 233, \"line\": 2, \"start\": 8}, \"template_id\": \"fixed-typed-effect-source-combat-damage-player-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-source-combat-damage-player-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"051ff7e0-dd00-4467-8796-a5d1c21934ed:trigger:front:n2\", \"source_span\": {\"end\": 233, \"line\": 2, \"start\": 8}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_1_target_1\", \"subtypes_any\": [\"wolf\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-122-counters\", \"cr-115-targets\"]}, \"mode_2\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}}}, \"timing_permissions\": {\"event\": \"damage.dealt.self\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"target_kind\", \"op\": \"eq\", \"value\": \"player\"}, {\"field\": \"combat\", \"op\": \"truthy\", \"value\": true}, {\"field\": \"source_logical_object_id\", \"op\": \"eq\", \"value\": \"$source.logical_object_id\"}]}, \"effect_nodes\": [], \"event\": \"damage.dealt.self\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"ed4386af7c26e30fbd028ccf93de75ed847d679ff95a02d67ede1a6c7db0e537\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_effect\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_damage\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_effect\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_damage\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s07 = parse_fixed_typed_effect_source_combat_damage_player_trigger_v1_spec(6, &n07).expect("fixed-typed-effect-source-combat-damage-player-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "fixed-typed-effect-source-combat-damage-player-trigger-v1", &n07).expect("dispatch"), Some(W8Bulk2939Spec::FixedTypedEffectSourceCombatDamagePlayerTriggerV1(ref d)) if d == &s07));
        let n08 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s08 = parse_ability_static_flash_v1_spec(6, &n08).expect("ability.static.flash.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "ability.static.flash.v1", &n08).expect("dispatch"), Some(W8Bulk2939Spec::AbilityStaticFlashV1(ref d)) if d == &s08));
        let n09 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 1, \"toughness\": 1}");
        let s09 = parse_modify_stats_until_end_of_turn_spec(6, &n09).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "modify_stats_until_end_of_turn", &n09).expect("dispatch"), Some(W8Bulk2939Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s09));
        let n10 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"ward\", \"value\": {\"generic_cost\": 3, \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.ward.v1\", \"schema_version\": 1}");
        let s10 = parse_ability_trigger_ward_v1_spec(6, &n10).expect("ability.trigger.ward.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "ability.trigger.ward.v1", &n10).expect("dispatch"), Some(W8Bulk2939Spec::AbilityTriggerWardV1(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"ability\": {\"ability_id\": \"ab3\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 2, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {2}\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s11 = parse_activation_catalog_pinned_v1_spec(6, &n11).expect("activation.catalog.pinned.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "activation.catalog.pinned.v1", &n11).expect("dispatch"), Some(W8Bulk2939Spec::ActivationCatalogPinnedV1(ref d)) if d == &s11));
        let n12 = sample_payload("{\"card\": \"$target.0\", \"op\": \"regenerate\"}");
        let s12 = parse_regenerate_spec(6, &n12).expect("regenerate");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "regenerate", &n12).expect("dispatch"), Some(W8Bulk2939Spec::Regenerate(ref d)) if d == &s12));
        let n13 = sample_payload("{\"amount\": 1, \"counter_name\": \"time\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.self-entry-counter.v1\", \"optional\": false, \"rule_id\": \"702.63a\", \"schema_version\": 1}");
        let s13 = parse_replacement_zone_self_entry_counter_v1_spec(6, &n13).expect("replacement.zone.self-entry-counter.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "replacement.zone.self-entry-counter.v1", &n13).expect("dispatch"), Some(W8Bulk2939Spec::ReplacementZoneSelfEntryCounterV1(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability_id\": \"ability:ab2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.usage.once_per_turn\", \"combat.attack.defender_permission\", \"combat.attack.defender_permission.temporary\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": {\"activation_limit\": \"once_per_turn\", \"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": false, \"text\": \"{3}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"permission\": \"ignore_defender\", \"power\": 3, \"schema_version\": 3, \"toughness\": -1}], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Mobile Fort \u{2014} {3}: This creature gets +3/-1 until end of turn and can attack this turn as though it didn't have defender. Activate only once each turn.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"fixed-temporary-defender-permission\", \"cr-611-continuous-effects\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": \"once_per_turn\", \"builtin_semantic_key\": \"0547e426-e23e-4c60-ba6b-cfd4b5ff8485:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"This creature gets +3/-1 until end of turn and can attack this turn as though it didn't have defender. Activate only once each turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{3}: This creature gets +3/-1 until end of turn and can attack this turn as though it didn't have defender. Activate only once each turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"97e8340b797fefb29d3eb451fe6ca11ef72530793db3824a1bd819288898bdd2\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"fa12868be15bb24c7a1dd994bde60480aaacf199fa557aaa78ed76eff3ec7001\", \"source_oracle_hash\": \"140b4958df9f0859ee8cbde494cf7f20deef8180ffb30a32aec0f348f2f89508\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 176, \"line\": 2, \"start\": 39}, \"template_id\": \"fixed-temporary-defender-permission-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-temporary-defender-permission-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"0547e426-e23e-4c60-ba6b-cfd4b5ff8485:ability:ab2\", \"source_span\": {\"end\": 176, \"line\": 2, \"start\": 39}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"97e8340b797fefb29d3eb451fe6ca11ef72530793db3824a1bd819288898bdd2\", \"profile\": \"commander_review\", \"reachable\": [\"activation.usage.once_per_turn\", \"combat.attack.defender\", \"combat.attack.defender_permission\", \"combat.attack.defender_permission.temporary\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"state_query.permanent.public_state_predicate\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.usage.once_per_turn\", \"combat.attack.defender_permission\", \"combat.attack.defender_permission.temporary\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s14 = parse_fixed_temporary_defender_permission_v1_spec(6, &n14).expect("fixed-temporary-defender-permission-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "fixed-temporary-defender-permission-v1", &n14).expect("dispatch"), Some(W8Bulk2939Spec::FixedTemporaryDefenderPermissionV1(ref d)) if d == &s14));
        let n15 = sample_payload("{\"condition\": {\"exclude_source\": true, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"horse\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Indestructible\"]}, \"schema_version\": 1}");
        let s15 = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &n15).expect("continuous.ability.fixed-query-keyword-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "continuous.ability.fixed-query-keyword-grant.v1", &n15).expect("dispatch"), Some(W8Bulk2939Spec::ContinuousAbilityFixedQueryKeywordGrantV1(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"op\": \"p2_b6_24_afterlife_insurance\", \"p2_b6_24_version\": 1, \"player\": \"$controller\"}");
        let s16 = parse_p2_b6_24_afterlife_insurance_spec(6, &n16).expect("p2_b6_24_afterlife_insurance");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "p2_b6_24_afterlife_insurance", &n16).expect("dispatch"), Some(W8Bulk2939Spec::P2B624AfterlifeInsurance(ref d)) if d == &s16));
        let n17 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s17 = parse_place_counters_spec(6, &n17).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "place_counters", &n17).expect("dispatch"), Some(W8Bulk2939Spec::PlaceCounters(ref d)) if d == &s17));
        let n18 = sample_payload("{\"event\": \"disguise.action\", \"face_down_method\": {\"method\": \"disguise\", \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 1, \"U\": 0, \"W\": 0}, \"schema_version\": 1}, \"handler_id\": \"casting.disguise.fixed-mana.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s18 = parse_casting_disguise_fixed_mana_v1_spec(6, &n18).expect("casting.disguise.fixed-mana.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "casting.disguise.fixed-mana.v1", &n18).expect("dispatch"), Some(W8Bulk2939Spec::CastingDisguiseFixedManaV1(ref d)) if d == &s18));
        let n19 = sample_payload("{\"effects\": [{\"delta\": 2, \"op\": \"life\", \"player\": \"$controller\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s19 = parse_offer_optional_effect_spec(6, &n19).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "offer_optional_effect", &n19).expect("dispatch"), Some(W8Bulk2939Spec::OfferOptionalEffect(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability_id\": \"static:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.attack.vigilance\", \"continuous.ability.fixed_query_keyword_grant\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Phyrexian Awakening \u{2014} Phyrexians you control have vigilance.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"phyrexian\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Vigilance\"]}, \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"55819827e1873850d27137628d60be561ac0ed337c01a217a28f9fcadafaa830\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"62abe6051f2279056c65fec32fd941b49c245ecdbca9d85be100a4666d206b16\", \"source_oracle_hash\": \"753fc70d627d5524394ac927af722c4dca2bd3cd988c53ba849c1a1906ae52bf\", \"source_rulings_hash\": \"ab351b82d69c938679bc77b0e1135ace68ba878ac828002e2434f95718adca61\", \"source_span\": {\"end\": 226, \"line\": 2, \"start\": 188}, \"template_id\": \"continuous-fixed-query-keyword-grant-v2\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:continuous-fixed-query-keyword-grant-v2\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"0566ab5d-c804-4ac0-add2-87fc352b4c7e:static:front:n2\", \"source_span\": {\"end\": 226, \"line\": 2, \"start\": 188}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"characteristics.evaluate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"55819827e1873850d27137628d60be561ac0ed337c01a217a28f9fcadafaa830\", \"profile\": \"commander_review\", \"reachable\": [\"combat.attack.vigilance\", \"continuous.ability.fixed_query_keyword_grant\", \"state_query.permanent.public_state_predicate\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.attack.vigilance\", \"continuous.ability.fixed_query_keyword_grant\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s20 = parse_continuous_fixed_query_keyword_grant_v2_spec(6, &n20).expect("continuous-fixed-query-keyword-grant-v2");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "continuous-fixed-query-keyword-grant-v2", &n20).expect("dispatch"), Some(W8Bulk2939Spec::ContinuousFixedQueryKeywordGrantV2(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"card\": \"$target.0\", \"op\": \"grant_target_graveyard_flashback\", \"schema_version\": 1}");
        let s21 = parse_grant_target_graveyard_flashback_spec(6, &n21).expect("grant_target_graveyard_flashback");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "grant_target_graveyard_flashback", &n21).expect("dispatch"), Some(W8Bulk2939Spec::GrantTargetGraveyardFlashback(ref d)) if d == &s21));
        let n22 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"tap_targets\", \"prohibit_next_untap\": true}");
        let s22 = parse_tap_targets_spec(6, &n22).expect("tap_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "tap_targets", &n22).expect("dispatch"), Some(W8Bulk2939Spec::TapTargets(ref d)) if d == &s22));
        let n23 = sample_payload("{\"attacking_entry\": true, \"op\": \"put_card_from_hand\", \"player\": \"$controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"dragon\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"hand\"]}, \"schema_version\": 3, \"tapped\": true}");
        let s23 = parse_put_card_from_hand_spec(6, &n23).expect("put_card_from_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "put_card_from_hand", &n23).expect("dispatch"), Some(W8Bulk2939Spec::PutCardFromHand(ref d)) if d == &s23));
        let n24 = sample_payload("{\"event\": \"combat.attack.permission\", \"handler_id\": \"permission.attack.defender-current-numeric.v1\", \"permission\": \"ignore_defender\", \"schema_version\": 1, \"source_condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"controller_creature_numeric_exists\", \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"commander\": null, \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [], \"known_to_actor\": null, \"minimum_color_count\": null, \"numeric_characteristic\": {\"characteristic\": \"power\", \"comparison\": \"at_least\", \"value\": 4}, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"quantity\": null, \"schema_version\": 5}}");
        let s24 = parse_permission_attack_defender_current_numeric_v1_spec(6, &n24).expect("permission.attack.defender-current-numeric.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "permission.attack.defender-current-numeric.v1", &n24).expect("dispatch"), Some(W8Bulk2939Spec::PermissionAttackDefenderCurrentNumericV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"battlefield\", \"source_form\": \"aura\", \"tapped\": false}");
        let s25 = parse_self_zone_move_spec(6, &n25).expect("self_zone_move");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "self_zone_move", &n25).expect("dispatch"), Some(W8Bulk2939Spec::SelfZoneMove(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"condition\": {\"amount\": 0, \"counter_name\": null, \"history_query\": {\"event\": \"creature_attacked\", \"excluded_types\": [], \"reduction\": \"count\", \"relation\": \"controller\", \"schema_version\": 1, \"types_all\": [], \"types_any\": []}, \"kind\": \"history_count_at_most\", \"schema_version\": 8}, \"effects\": [{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}], \"mechanic_ids\": [\"fixed-affected-player-discard\", \"cr-402-hand\", \"fixed-controller-card-discard\"], \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"prefix_mechanic_ids\": [\"cr-121-drawing-a-card\"]}");
        let s26 = parse_apply_if_public_condition_spec(6, &n26).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "apply_if_public_condition", &n26).expect("dispatch"), Some(W8Bulk2939Spec::ApplyIfPublicCondition(ref d)) if d == &s26));
        let n27 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"effect.choice.optional_fixed\", \"quantity_expression.declared_effect_amount\", \"quantity_expression.scalar_effect_amount\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_counter_placement\", \"trigger.placement.apnap\", \"trigger.usage.once_per_turn_optional_result\", \"zone.draw.library_to_hand\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"effects\": [{\"count\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Chekov and McCoy \u{2014} Whenever you put one or more +1/+1 counters on Chekov and McCoy, you may draw that many cards. Do this only once each turn.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-counter-placement\", \"fixed-optional-effect-choice\", \"declared-effect-amount\", \"cr-121-drawing-a-card\", \"scalar-effect-amount\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"placing_player\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"counter\", \"op\": \"eq\", \"value\": \"+1/+1\"}, {\"field\": \"card\", \"op\": \"eq\", \"value\": \"$source.ref\"}, {\"field\": \"amount\", \"op\": \"gte\", \"value\": 1}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"17fc0b6f7ebf9bad02283aa495ffd7183be26100fc44af4305bd66966d4dc342\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"7c6c488eb8a3269aa261df9c3c48fec3357fb66322b4ebe61c0c3fcb568ca1fc\", \"source_oracle_hash\": \"efb12f58a145742c3d00164c352a15fb71f08a7ea123a6f3e4c4e9e414b84683\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 123, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-placement-occurrence-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-placement-occurrence-trigger-v1\"], \"trigger_limit\": {\"kind\": \"optional_result_once_per_turn\", \"schema_version\": 3}, \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"058a5b8b-08bc-4021-8a8b-8e149941e775:trigger:front:n1\", \"source_span\": {\"end\": 123, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"counter.put\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"placing_player\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"counter\", \"op\": \"eq\", \"value\": \"+1/+1\"}, {\"field\": \"card\", \"op\": \"eq\", \"value\": \"$source.ref\"}, {\"field\": \"amount\", \"op\": \"gte\", \"value\": 1}]}, \"effect_nodes\": [0], \"event\": \"counter.put\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"17fc0b6f7ebf9bad02283aa495ffd7183be26100fc44af4305bd66966d4dc342\", \"profile\": \"commander_review\", \"reachable\": [\"counter.placement.quantity_replacement\", \"effect.choice.optional_fixed\", \"quantity_expression.declared_effect_amount\", \"quantity_expression.scalar_effect_amount\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_counter_placement\", \"trigger.placement.apnap\", \"trigger.usage.once_per_turn_optional_result\", \"zone.draw.library_to_hand\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"effect.choice.optional_fixed\", \"quantity_expression.declared_effect_amount\", \"quantity_expression.scalar_effect_amount\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_counter_placement\", \"trigger.placement.apnap\", \"trigger.usage.once_per_turn_optional_result\", \"zone.draw.library_to_hand\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s27 = parse_fixed_typed_effect_placement_occurrence_trigger_v1_spec(6, &n27).expect("fixed-typed-effect-placement-occurrence-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "fixed-typed-effect-placement-occurrence-trigger-v1", &n27).expect("dispatch"), Some(W8Bulk2939Spec::FixedTypedEffectPlacementOccurrenceTriggerV1(ref d)) if d == &s27));
        let n28 = sample_payload("{\"event\": \"activate\", \"handler_id\": \"ability.activated.self-zone-move.v1\", \"move\": {\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": null, \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}{B}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Return this card from your graveyard to the battlefield tapped with two +1/+1 counters on it.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{3}{B}: Return this card from your graveyard to the battlefield tapped with two +1/+1 counters on it.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"graveyard\"]}, \"destination\": \"battlefield\", \"entry_counter\": {\"amount\": 2, \"counter_name\": \"+1/+1\", \"version\": 1}, \"origin\": \"graveyard\", \"requires_complete_card_program\": true, \"schema_version\": 3, \"source_form\": \"card\", \"tapped\": true}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s28 = parse_ability_activated_self_zone_move_v1_spec(6, &n28).expect("ability.activated.self-zone-move.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "ability.activated.self-zone-move.v1", &n28).expect("dispatch"), Some(W8Bulk2939Spec::AbilityActivatedSelfZoneMoveV1(ref d)) if d == &s28));
        let n29 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 1, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 0}");
        let s29 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n29).expect("modify_all_matching_permanents_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "modify_all_matching_permanents_until_end_of_turn", &n29).expect("dispatch"), Some(W8Bulk2939Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(ref d)) if d == &s29));
        let n30 = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": true, \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s30 = parse_search_spec(6, &n30).expect("search");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "search", &n30).expect("dispatch"), Some(W8Bulk2939Spec::Search(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"condition\": {\"relation\": \"source_attached_object\", \"types_all\": [\"creature\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.fixed-characteristics.v1\", \"modifier\": {\"add_abilities\": [\"Indestructible\"], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": 0, \"base_toughness\": 1, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": true, \"toughness\": 0, \"type_operations\": [{\"field\": \"card_types\", \"op\": \"set_types\", \"values\": [\"Artifact\", \"Creature\"]}, {\"field\": \"subtypes\", \"op\": \"set_types\", \"values\": [\"Insect\"]}]}, \"schema_version\": 1}");
        let s31 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n31).expect("continuous.attached.fixed-characteristics.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "continuous.attached.fixed-characteristics.v1", &n31).expect("dispatch"), Some(W8Bulk2939Spec::ContinuousAttachedFixedCharacteristicsV1(ref d)) if d == &s31));
        let n32 = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"payment\": null, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}");
        let s32 = parse_offer_optional_mana_payment_spec(6, &n32).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "offer_optional_mana_payment", &n32).expect("dispatch"), Some(W8Bulk2939Spec::OfferOptionalManaPayment(ref d)) if d == &s32));
        let n33 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [], \"power\": 4, \"toughness\": 8}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"any_library_count_at_most\", \"fact_parameter\": \"20\", \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}");
        let s33 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n33).expect("continuous.characteristics.fixed-public-state.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "continuous.characteristics.fixed-public-state.v1", &n33).expect("dispatch"), Some(W8Bulk2939Spec::ContinuousCharacteristicsFixedPublicStateV1(ref d)) if d == &s33));
        let n34 = sample_payload("{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"hand_difference\": {\"constant\": 4, \"direction\": \"hand_minus_constant\", \"schema_version\": 1}, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"upkeep_participant_hand_difference\", \"schema_version\": 14}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$context.player\"}");
        let s34 = parse_damage_spec(6, &n34).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "damage", &n34).expect("dispatch"), Some(W8Bulk2939Spec::Damage(ref d)) if d == &s34));
        let n35 = sample_payload("{\"ability_id\": \"static:front:n3\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"continuous.attached.fixed_characteristics\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Colossification \u{2014} Enchanted creature gets +20/+20.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"condition\": {\"relation\": \"source_attached_object\", \"types_all\": [\"creature\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.fixed-characteristics.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 20, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 20, \"type_operations\": []}, \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f853ce67cf377baa3d1ef4ce5499f17619bae53291761ac94dde236dfd5524aa\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"f3603b8cc2d26a2af9d37f21d7ea8f4c777b86661714b2062300f8904ebfccf0\", \"source_oracle_hash\": \"127894a0e68166974f9b9315fc7068ac8b6767b00bb486fb703731e508986623\", \"source_rulings_hash\": \"256b6d0c66e84238a8560d75d2f281ceb7162229bb4bf12c1857ca2a4a3b9c7f\", \"source_span\": {\"end\": 96, \"line\": 3, \"start\": 64}, \"template_id\": \"continuous-attached-fixed-characteristics-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:continuous-attached-fixed-characteristics-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"05c5ee65-651b-4bfb-b57f-305026507135:static:front:n3\", \"source_span\": {\"end\": 96, \"line\": 3, \"start\": 64}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"characteristics.evaluate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f853ce67cf377baa3d1ef4ce5499f17619bae53291761ac94dde236dfd5524aa\", \"profile\": \"commander_review\", \"reachable\": [\"continuous.attached.fixed_characteristics\", \"continuous.characteristics.query_count_modifier\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"continuous.attached.fixed_characteristics\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s35 = parse_continuous_attached_fixed_characteristics_v1_05c5_spec(6, &n35).expect("continuous-attached-fixed-characteristics-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "continuous-attached-fixed-characteristics-v1", &n35).expect("dispatch"), Some(W8Bulk2939Spec::ContinuousAttachedFixedCharacteristicsV105C5(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"ability_id\": \"static:front:n1:flash\", \"active_zones\": [\"playable\"], \"capability_dependencies\": [\"timing.cast.printed_flash\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Tuvok, Chief Tactical Officer \u{2014} Flash\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\", \"flash\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"64bdef5546e90feb08d0f70b4e55926f32a91e27efbd35e4c9a69945f208d69f\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"a045a49f96675d4566410b893cd81aa00d3b2cc8c180799048b50c674b9c8bb2\", \"source_oracle_hash\": \"e97b2fafe4b047597e05496dfff19cfa8a5022284b424d75682aa755416a8a46\", \"source_rulings_hash\": \"27d073f037902320865606545e531a424a9733293bdbaae09c0b422fa90fb572\", \"source_span\": {\"end\": 5, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-flash-cast-permission-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-flash-cast-permission-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"05c5f17e-40f9-4259-9b03-03683e1c5ba6:static:front:n1:flash\", \"source_span\": {\"end\": 5, \"line\": 1, \"start\": 0}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"cast.permission\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"64bdef5546e90feb08d0f70b4e55926f32a91e27efbd35e4c9a69945f208d69f\", \"profile\": \"commander_review\", \"reachable\": [\"timing.cast.printed_flash\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"timing.cast.printed_flash\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s36 = parse_printed_flash_cast_permission_v1_spec(6, &n36).expect("printed-flash-cast-permission-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "printed-flash-cast-permission-v1", &n36).expect("dispatch"), Some(W8Bulk2939Spec::PrintedFlashCastPermissionV1(ref d)) if d == &s36));
        let n37 = sample_payload("{\"count\": 2, \"op\": \"surveil\", \"player\": \"$controller\"}");
        let s37 = parse_surveil_spec(6, &n37).expect("surveil");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "surveil", &n37).expect("dispatch"), Some(W8Bulk2939Spec::Surveil(ref d)) if d == &s37));
        let n38 = sample_payload("{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Soldier\"}, \"controller\": \"$controller\", \"name\": \"Soldier Token\", \"op\": \"create_token\", \"quantity\": 3}");
        let s38 = parse_create_token_spec(6, &n38).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "create_token", &n38).expect("dispatch"), Some(W8Bulk2939Spec::CreateToken(ref d)) if d == &s38));
        let n39 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.kicker.fixed-mana.v1\", \"kicker\": {\"ability_id\": \"ab1\", \"cost_text\": \"{2}{U}\", \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 1, \"W\": 0}, \"oracle_line\": \"Kicker {2}{U} (You may pay an additional {2}{U} as you cast this spell.)\", \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s39 = parse_casting_kicker_fixed_mana_v1_spec(6, &n39).expect("casting.kicker.fixed-mana.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "casting.kicker.fixed-mana.v1", &n39).expect("dispatch"), Some(W8Bulk2939Spec::CastingKickerFixedManaV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s40 = parse_destroy_spec(6, &n40).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "destroy", &n40).expect("dispatch"), Some(W8Bulk2939Spec::Destroy(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"condition\": {\"exclude_source\": true, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"cat\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-query-protection-grant.v2\", \"modifier\": {\"add_abilities\": [\"Protection\"], \"add_ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": null, \"quality_kind\": \"predicate\", \"schema_version\": 2, \"source_predicate\": {\"color_count\": null, \"excluded_subtypes\": [], \"minimum_mana_value\": null, \"subtypes_all\": [\"dog\"], \"supertypes_all\": [], \"types_all\": []}}}], \"power\": 1, \"toughness\": 1}, \"schema_version\": 2}");
        let s41 = parse_continuous_characteristics_fixed_query_protection_grant_v2_spec(6, &n41).expect("continuous.characteristics.fixed-query-protection-grant.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "continuous.characteristics.fixed-query-protection-grant.v2", &n41).expect("dispatch"), Some(W8Bulk2939Spec::ContinuousCharacteristicsFixedQueryProtectionGrantV2(ref d)) if d == &s41));
        let n42 = sample_payload("{\"look_count\": 2, \"op\": \"public_library_piles\", \"opponent_role\": \"chooser\", \"player\": \"$controller\", \"schema_version\": 2}");
        let s42 = parse_public_library_piles_spec(6, &n42).expect("public_library_piles");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "public_library_piles", &n42).expect("dispatch"), Some(W8Bulk2939Spec::PublicLibraryPiles(ref d)) if d == &s42));
        let n43 = sample_payload("{\"ability_id\": \"trigger:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"condition.characteristics.public_power_aggregate\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"quantity_expression.distinct_public_characteristic_count\", \"quantity_expression.public_characteristic_aggregate\", \"trigger.condition.fixed_public_state\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 1, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 0}], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Dawnhart Wardens \u{2014} Coven \u{2014} At the beginning of combat on your turn, if you control three or more creatures with different powers, creatures you control get +1/+0 until end of turn.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"intervening_condition\", \"fixed_public_state_intervening_condition\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"cr-611-continuous-effects\"], \"destination\": null, \"event_condition\": {\"all\": [{\"all\": [{\"field\": \"player\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"step\", \"op\": \"eq\", \"value\": \"beginning_combat\"}]}, {\"condition\": {\"aggregate\": {\"characteristic\": \"power\", \"controller_relation\": \"source_controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_count\", \"schema_version\": 2}, \"amount\": 3, \"counter_name\": null, \"kind\": \"public_power_aggregate_at_least\", \"schema_version\": 9}, \"field\": \"fixed_public_state_condition\", \"op\": \"truthy\", \"value\": true}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"64c203c5ccb242dec9a1d1e89733659369a32a749fd40f0ff27cbd7f36eab508\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"2efbb7af75b01a7e1ce24ec13976ecf5dec1b809c7731a7f8c7aad8161e30a81\", \"source_oracle_hash\": \"e096020561417cee9b761712268ededd34f4ac752f06256d39175c30be039526\", \"source_rulings_hash\": \"b5bfe3e87cdd4dcf2d6ef84e1746f528901caec25d8fadc713b6a6c97eed1843\", \"source_span\": {\"end\": 171, \"line\": 2, \"start\": 10}, \"template_id\": \"fixed-typed-effect-step-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-step-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"0604ed6c-a85f-41da-a163-0c414e57d133:trigger:front:n2\", \"source_span\": {\"end\": 171, \"line\": 2, \"start\": 10}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"step.begin\"}, \"triggers\": [{\"condition\": {\"all\": [{\"all\": [{\"field\": \"player\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"step\", \"op\": \"eq\", \"value\": \"beginning_combat\"}]}, {\"condition\": {\"aggregate\": {\"characteristic\": \"power\", \"controller_relation\": \"source_controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_count\", \"schema_version\": 2}, \"amount\": 3, \"counter_name\": null, \"kind\": \"public_power_aggregate_at_least\", \"schema_version\": 9}, \"field\": \"fixed_public_state_condition\", \"op\": \"truthy\", \"value\": true}]}, \"effect_nodes\": [0], \"event\": \"step.begin\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"64c203c5ccb242dec9a1d1e89733659369a32a749fd40f0ff27cbd7f36eab508\", \"profile\": \"commander_review\", \"reachable\": [\"condition.characteristics.public_power_aggregate\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"quantity_expression.distinct_public_characteristic_count\", \"quantity_expression.public_characteristic_aggregate\", \"quantity_expression.scalar_effect_amount\", \"state_query.permanent.public_state_predicate\", \"trigger.condition.fixed_public_state\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"condition.characteristics.public_power_aggregate\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"quantity_expression.distinct_public_characteristic_count\", \"quantity_expression.public_characteristic_aggregate\", \"trigger.condition.fixed_public_state\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s43 = parse_fixed_typed_effect_step_trigger_v1_spec(6, &n43).expect("fixed-typed-effect-step-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "fixed-typed-effect-step-trigger-v1", &n43).expect("dispatch"), Some(W8Bulk2939Spec::FixedTypedEffectStepTriggerV1(ref d)) if d == &s43));
        let n44 = sample_payload("{\"card\": \"$target.0\", \"op\": \"bounce\"}");
        let s44 = parse_bounce_spec(6, &n44).expect("bounce");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "bounce", &n44).expect("dispatch"), Some(W8Bulk2939Spec::Bounce(ref d)) if d == &s44));
        let n45 = sample_payload("{\"card\": \"$target.0\", \"op\": \"tap\"}");
        let s45 = parse_tap_spec(6, &n45).expect("tap");
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "tap", &n45).expect("dispatch"), Some(W8Bulk2939Spec::Tap(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_invalid_schema_keys_and_tags() {
        let valid = sample_payload("{\"op\": \"p2_b7_12_karfell_harbinger\", \"p2_b7_12_version\": 1, \"player\": \"$controller\"}");
        assert!(parse_p2_b7_12_karfell_harbinger_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_39(5, "p2_b7_12_karfell_harbinger", &valid).is_err());
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "unknown.family.v999", &valid).expect("dispatch"), None));
        let mut extra = valid.clone();
        extra.as_object_mut().expect("obj").insert("__unexpected__".to_string(), Value::Bool(true));
        assert!(parse_p2_b7_12_karfell_harbinger_spec(6, &extra).is_err());
        assert!(matches!(dispatch_w8_bulk_2_9_39(6, "", &Value::Null).expect("dispatch"), None));
    }
}
