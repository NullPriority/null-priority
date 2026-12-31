//! W8_HOOKLIST:
//! Additive Wave 8Y-10 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 29)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `c` or `d`,
//! sorted by `oracle_id` ascending, slice `[135:180]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_10_bulk_2_9_29.json`).
//!
//! Covered families (45 total):
//!  1. `ability.static.enchant.v1` (`AbilityStaticEnchantV1Spec`) - Demotion (c333eb79-300e-4dc0-9126-8dca1bac6ef2)
//!  2. `exile_until_nonland_then_cast` (`ExileUntilNonlandThenCastSpec`) - Creative Technique (c336b735-3e6b-471e-be7a-84d7402ae2f5)
//!  3. `delayed_trigger` (`DelayedTriggerSpec`) - Rimefire Torque (c33e99c6-189e-4dcf-8b6a-64937dbad361)
//!  4. `draw_each_player` (`DrawEachPlayerSpec`) - Skyscribing (c3416e6c-ec46-410c-ab80-6e8fdb89f42d)
//!  5. `corrupted_opponent_reanimate` (`CorruptedOpponentReanimateSpec`) - Geth's Summons (c345be5e-243d-44c8-a7c7-280bdb235223)
//!  6. `create_token` (`CreateTokenSpec`) - Deviant Skytech (c34ba73f-9c9a-4f54-b0ad-3e3c12a27ea6)
//!  7. `sudden_reclamation_mill_and_regrow` (`SuddenReclamationMillAndRegrowSpec`) - Sudden Reclamation (c34dec60-031a-4cd3-b2e5-db7a02a34d96)
//!  8. `printed-keyword-list-v1__c35111ce` (`PrintedKeywordListV1C35111ceSpec`) - Mirozel (c35111ce-4325-4547-b954-08275a268060)
//!  9. `apply_source_characteristics_until_end_of_turn__c35540ad` (`ApplySourceCharacteristicsUntilEndOfTurnC35540adSpec`) - Verdant Rebirth (c35540ad-9ab1-4be9-b97d-603813394a26)
//! 10. `printed-keyword-list-v1__c357230a` (`PrintedKeywordListV1C357230aSpec`) - Scorpion, Seething Striker (c357230a-afde-4c2a-b390-9f6928599236)
//! 11. `ability.static.query-power-toughness-definition.v1` (`AbilityStaticQueryPowerToughnessDefinitionV1Spec`) - Serra Avatar (c363725f-15cf-4955-aaf1-536b1f8daaed)
//! 12. `printed-keyword-list-v1__c36f787e` (`PrintedKeywordListV1C36f787eSpec`) - Cryptid Inspector (c36f787e-d8d4-4bd5-9790-64766878fe46)
//! 13. `choose_cards_apnap__c37051cc` (`ChooseCardsApnapC37051ccSpec`) - Painful Quandary (c37051cc-6683-4dbb-b5ff-5c3a5bdab1df)
//! 14. `printed-keyword-list-v1__c3731735` (`PrintedKeywordListV1C3731735Spec`) - Sunset Saboteur (c3731735-2b78-4a15-bff4-4d8559401f68)
//! 15. `fixed-permanent-additional-cost-v1` (`FixedPermanentAdditionalCostV1Spec`) - Flamekin Bladewhirl (c37770aa-4770-4198-b6a6-f9ff86dbb06b)
//! 16. `apply_source_characteristics_until_end_of_turn__c37e69a7` (`ApplySourceCharacteristicsUntilEndOfTurnC37e69a7Spec`) - Grotesque Hybrid (c37e69a7-5596-4dce-a3c9-41f899e05f24)
//! 17. `move` (`MoveSpec`) - Unsubstantiate (c387f46f-ad91-4964-8dc6-acefe537fe3c)
//! 18. `apply_source_characteristics_until_end_of_turn__c38cc5fe` (`ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpec`) - Charix, the Raging Isle (c38cc5fe-936a-4d61-a816-9be773ae1d02)
//! 19. `ability.static.declaration-requirement-component.v1` (`AbilityStaticDeclarationRequirementComponentV1Spec`) - Stone-Tongue Basilisk (c38efbe5-7ace-41fa-b874-72e3702a833c)
//! 20. `choose_cards_apnap__c38f7447` (`ChooseCardsApnapC38f7447Spec`) - Ninja of the Hand (c38f7447-e646-438d-81bd-fe2a71c8a79c)
//! 21. `amass` (`AmassSpec`) - Misty Mountains Raider (c394b767-620c-4310-b78f-ece312259e46)
//! 22. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) - The Mightstone and Weakstone (c396db03-bf11-4e20-b630-4f9aa8fd78da)
//! 23. `casting.kicker.fixed-mana.v1` (`CastingKickerFixedManaV1Spec`) - Vodalian Serpent (c39c1604-3bae-454d-9985-85101e51ec6e)
//! 24. `destroy` (`DestroySpec`) - Vraska's Stoneglare (c39e2046-173a-44b6-8e93-b22ede35485d)
//! 25. `retarget_stack_item` (`RetargetStackItemSpec`) - Misdirection (c39e5fb0-6de3-4105-ad3c-0ecb8951a1d5)
//! 26. `place_counters` (`PlaceCountersSpec`) - Hercules, Prince of Power (c3a8cc79-3771-484d-84dd-1a97f8bd12c2)
//! 27. `ability.static.enlist.v1` (`AbilityStaticEnlistV1Spec`) - Linebreaker Baloth (c3b395b3-fea0-41d9-a3f2-6c90f89d8bdb)
//! 28. `offer_optional_effect` (`OfferOptionalEffectSpec`) - Rust Scarab (c3bd1d38-e73f-4e30-b22a-dca0a0e4d701)
//! 29. `fixed-choose-one-modal-65a616fb49d8ffc6-v1` (`FixedChooseOneModal65a616fb49d8ffc6V1Spec`) - Prismari Charm (c3c25a2c-f71c-4cb7-9117-0bcda9248bfd)
//! 30. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) - Jeskai Ascendancy (c3c802ba-dfbb-4f63-ae9a-e29c2e30013d)
//! 31. `surveil` (`SurveilSpec`) - Chandra, Chill of Compliance (c3dfa1e2-6785-49a0-a194-fb842a8eb63c)
//! 32. `unearth__c3e4a6ce` (`UnearthC3e4a6ceSpec`) - Solemn Doomguide (c3e4a6ce-4a36-43a4-8e80-3c16a9101b79)
//! 33. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) - Lazotep Chancellor (c3e67b8f-1c91-4a2f-b924-35bbaff4bab9)
//! 34. `damage` (`DamageSpec`) - Close Quarters (c3f841c4-6e12-46fc-802a-3025182e7ff4)
//! 35. `life` (`LifeSpec`) - Staff of the Death Magus (c3fda16e-fd56-434e-91ac-561ae0482f43)
//! 36. `replacement.zone.entry-designation.v1` (`ReplacementZoneEntryDesignationV1Spec`) - Reflections of Littjara (c3fdfb94-2d10-4743-864c-a59fdd57d8b7)
//! 37. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Caustic Exhale (c4023e1f-26e3-4225-98d0-3d33f6654616)
//! 38. `ability.static.enchant.typed.v2` (`AbilityStaticEnchantTypedV2Spec`) - Archnemesis (c408717c-e07b-484f-9c81-5666595adf81)
//! 39. `printed-keyword-list-v1__c40c823c` (`PrintedKeywordListV1C40c823cSpec`) - Szadek, Lord of Secrets (c40c823c-5954-457a-81a6-02683da57f7f)
//! 40. `unearth__c40e8d52` (`UnearthC40e8d52Spec`) - Skorpekh Lord (c40e8d52-d4cc-4502-8b51-a5612dbe1ada)
//! 41. `reanimate` (`ReanimateSpec`) - Restart Sequence (c415bfdd-3d42-4f94-9f93-7e310becbc8b)
//! 42. `ability.static.controller-player-target-protection.v1` (`AbilityStaticControllerPlayerTargetProtectionV1Spec`) - Orbs of Warding (c420d9c8-dc54-46b8-bd22-39c21019c3d7)
//! 43. `choose_damage_source` (`ChooseDamageSourceSpec`) - Charm Peddler (c425fe26-0027-4319-80a9-a053925651cb)
//! 44. `counter_stack_target` (`CounterStackTargetSpec`) - Hydromorph Guardian (c426c2b0-82fa-4ea0-bbdb-3a40e60c495e)
//! 45. `ability.static.crew-and-saddle-toughness-contribution.v1` (`AbilityStaticCrewAndSaddleToughnessContributionV1Spec`) - Interface Ace (c4272676-a38a-4b23-988e-9cdb2feb46c1)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_29;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_29_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_29::dispatch_w8_bulk_2_9_29`
//!      (or directly to `super::w8_bulk_2_9_29::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_29_SCHEMA_VERSION: u16 = 6;

const K01_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K02_EXILE_UNTIL_NONLAND_THEN_CAST_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K03_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const K04_DRAW_EACH_PLAYER_EXACT_KEYS: &[&str] = &["count", "op"];
const K05_CORRUPTED_OPPONENT_REANIMATE_EXACT_KEYS: &[&str] = &["corrupted_opponent_check_version", "corrupted_opponent_reanimate", "op", "targets"];
const K06_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K07_SUDDEN_RECLAMATION_MILL_AND_REGROW_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K08_PRINTED_KEYWORD_LIST_V1_C35111CE_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C35540AD_EXACT_KEYS: &[&str] = &["ability_fragments", "card", "exclude_source", "keywords", "op", "printed_only", "schema_version"];
const K10_PRINTED_KEYWORD_LIST_V1_C357230A_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K11_ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K12_PRINTED_KEYWORD_LIST_V1_C36F787E_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K13_CHOOSE_CARDS_APNAP_C37051CC_EXACT_KEYS: &[&str] = &["actor", "count", "declined_life_loss", "hidden", "op", "original_caster_discard_payment_version", "players", "predicate", "prompt", "then", "zone"];
const K14_PRINTED_KEYWORD_LIST_V1_C3731735_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K15_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K16_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C37E69A7_EXACT_KEYS: &[&str] = &["ability_fragments", "card", "exclude_source", "keywords", "op", "printed_only", "schema_version"];
const K17_MOVE_EXACT_KEYS: &[&str] = &["card", "destination", "op", "stack_spell_owner_hand_return"];
const K18_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C38CC5FE_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K19_ABILITY_STATIC_DECLARATION_REQUIREMENT_COMPONENT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K20_CHOOSE_CARDS_APNAP_C38F7447_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K21_AMASS_EXACT_KEYS: &[&str] = &["amount", "op", "subtype"];
const K22_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K23_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "kicker", "requires_complete_card_program", "schema_version"];
const K24_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K25_RETARGET_STACK_ITEM_EXACT_KEYS: &[&str] = &["mandatory_single_stack_target_change", "op", "stack"];
const K26_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K27_ABILITY_STATIC_ENLIST_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K28_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K29_FIXED_CHOOSE_ONE_MODAL_65A616FB49D8FFC6_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K30_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "player", "power", "target_player_stat_untap_version", "toughness"];
const K31_SURVEIL_EXACT_KEYS: &[&str] = &["count", "op", "player", "surveil_noncreature_nonland_return_version"];
const K32_UNEARTH_C3E4A6CE_EXACT_KEYS: &[&str] = &["action", "op"];
const K33_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "effects", "op", "player"];
const K34_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K35_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K36_REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_EXACT_KEYS: &[&str] = &["designation", "event", "handler_id", "schema_version"];
const K37_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K38_ABILITY_STATIC_ENCHANT_TYPED_V2_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K39_PRINTED_KEYWORD_LIST_V1_C40C823C_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K40_UNEARTH_C40E8D52_EXACT_KEYS: &[&str] = &["action", "op"];
const K41_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K42_ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "keyword", "schema_version"];
const K43_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K44_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K45_ABILITY_STATIC_CREW_AND_SADDLE_TOUGHNESS_CONTRIBUTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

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
pub struct ExileUntilNonlandThenCastSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpecNextCastCopy {
    pub copies: i64,
    pub maximum_mana_value: Option<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub controller: String,
    pub next_cast_copy: DelayedTriggerSpecNextCastCopy,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawEachPlayerSpec {
    pub count: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorruptedOpponentReanimateSpecCorruptedOpponentReanimate {
    pub card_types: Vec<String>,
    pub controller: String,
    pub include_self_graveyard: bool,
    pub poison_threshold: i64,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorruptedOpponentReanimateSpec {
    pub corrupted_opponent_check_version: i64,
    pub corrupted_opponent_reanimate: CorruptedOpponentReanimateSpecCorruptedOpponentReanimate,
    pub op: String,
    pub targets: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<Value>,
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
pub struct SuddenReclamationMillAndRegrowSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C35111ceSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C35111ceSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1C35111ceSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C35111ceSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1C35111ceSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C35111ceSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C35111ceSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C35111ceSpecTrustClosure {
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
pub struct PrintedKeywordListV1C35111ceSpec {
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
    pub runtime: PrintedKeywordListV1C35111ceSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1C35111ceSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1C35111ceSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1C35111ceSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC35540adSpecAbilityFragmentsItemValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC35540adSpecAbilityFragmentsItem {
    pub kind: String,
    pub value: ApplySourceCharacteristicsUntilEndOfTurnC35540adSpecAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC35540adSpec {
    pub ability_fragments: Vec<ApplySourceCharacteristicsUntilEndOfTurnC35540adSpecAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C357230aSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C357230aSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1C357230aSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C357230aSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1C357230aSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C357230aSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C357230aSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C357230aSpecTrustClosure {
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
pub struct PrintedKeywordListV1C357230aSpec {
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
    pub runtime: PrintedKeywordListV1C357230aSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1C357230aSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1C357230aSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1C357230aSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1SpecFragmentValueQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Option<Value>,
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
pub struct PrintedKeywordListV1C36f787eSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C36f787eSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1C36f787eSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C36f787eSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1C36f787eSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C36f787eSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C36f787eSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C36f787eSpecTrustClosure {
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
pub struct PrintedKeywordListV1C36f787eSpec {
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
    pub runtime: PrintedKeywordListV1C36f787eSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1C36f787eSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1C36f787eSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1C36f787eSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapC37051ccSpecPredicate {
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
pub struct ChooseCardsApnapC37051ccSpec {
    pub actor: String,
    pub count: i64,
    pub declined_life_loss: i64,
    pub hidden: bool,
    pub op: String,
    pub original_caster_discard_payment_version: i64,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnapC37051ccSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C3731735SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C3731735SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1C3731735SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C3731735SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1C3731735SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C3731735SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C3731735SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C3731735SpecTrustClosure {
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
pub struct PrintedKeywordListV1C3731735Spec {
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
    pub runtime: PrintedKeywordListV1C3731735SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1C3731735SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1C3731735SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1C3731735SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem {
    pub kind: String,
    pub options: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCosts {
    pub additional_costs: Vec<FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenanceCardProgramAdmission {
    pub material_residual_count: i64,
    pub oracle_ir_status: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: FixedPermanentAdditionalCostV1SpecRuntimeProvenanceCardProgramAdmission,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: FixedPermanentAdditionalCostV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedPermanentAdditionalCostV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecTrustClosure {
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
pub struct FixedPermanentAdditionalCostV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: FixedPermanentAdditionalCostV1SpecCosts,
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
    pub runtime: FixedPermanentAdditionalCostV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedPermanentAdditionalCostV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedPermanentAdditionalCostV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedPermanentAdditionalCostV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC37e69a7SpecAbilityFragmentsItemValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC37e69a7SpecAbilityFragmentsItem {
    pub kind: String,
    pub value: ApplySourceCharacteristicsUntilEndOfTurnC37e69a7SpecAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC37e69a7Spec {
    pub ability_fragments: Vec<ApplySourceCharacteristicsUntilEndOfTurnC37e69a7SpecAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<String>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub stack_spell_owner_hand_return: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecPowerQuantityQuery {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecPowerQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecToughnessQuantityQuery {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecToughnessQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementComponentV1SpecFragmentValueConditionQuantityQuery {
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
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementComponentV1SpecFragmentValueConditionQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: AbilityStaticDeclarationRequirementComponentV1SpecFragmentValueConditionQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementComponentV1SpecFragmentValueCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: AbilityStaticDeclarationRequirementComponentV1SpecFragmentValueConditionQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementComponentV1SpecFragmentValue {
    pub condition: AbilityStaticDeclarationRequirementComponentV1SpecFragmentValueCondition,
    pub declaration: String,
    pub kind: String,
    pub schema_version: i64,
    pub scope: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementComponentV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRequirementComponentV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementComponentV1Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRequirementComponentV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapC38f7447SpecPredicate {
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
pub struct ChooseCardsApnapC38f7447Spec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: String,
    pub predicate: ChooseCardsApnapC38f7447SpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AmassSpec {
    pub amount: i64,
    pub op: String,
    pub subtype: String,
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
pub struct CastingKickerFixedManaV1SpecKickerManaCost {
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
pub struct RetargetStackItemSpec {
    pub mandatory_single_stack_target_change: i64,
    pub op: String,
    pub stack: String,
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
pub struct OfferOptionalEffectSpecEffectsItem {
    pub card: String,
    pub op: String,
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
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItemGroupedDefinition {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItemTargetedDefinition {
    pub categories: Vec<String>,
    pub count: i64,
    pub effects: Vec<Value>,
    pub mechanics: Vec<String>,
    pub types_none: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItemDefinition {
    Grouped(FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItemGroupedDefinition),
    Targeted(FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItemTargetedDefinition),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItem {
    pub definition: FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItemDefinition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecRuntimeProvenance {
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
    pub source_span: FixedChooseOneModal65a616fb49d8ffc6V1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedChooseOneModal65a616fb49d8ffc6V1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode1 {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode2EffectsItemFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode2EffectsItem {
    pub amount: i64,
    pub fixed_target_role_damage: FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode2EffectsItemFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode2 {
    pub effects: Vec<FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode2EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode3EffectsItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode3 {
    pub categories: Vec<String>,
    pub count: i64,
    pub effects: Vec<FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode3EffectsItem>,
    pub mechanics: Vec<String>,
    pub types_none: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModes {
    pub mode_1: FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode1,
    pub mode_2: FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode2,
    pub mode_3: FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModesMode3,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTargets {
    pub mode_count: i64,
    pub modes: FixedChooseOneModal65a616fb49d8ffc6V1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal65a616fb49d8ffc6V1SpecTrustClosure {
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
pub struct FixedChooseOneModal65a616fb49d8ffc6V1Spec {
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
    pub modes: Vec<FixedChooseOneModal65a616fb49d8ffc6V1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedChooseOneModal65a616fb49d8ffc6V1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedChooseOneModal65a616fb49d8ffc6V1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedChooseOneModal65a616fb49d8ffc6V1SpecTargets,
    pub timing_permissions: FixedChooseOneModal65a616fb49d8ffc6V1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedChooseOneModal65a616fb49d8ffc6V1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub player: String,
    pub power: i64,
    pub target_player_stat_untap_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurveilSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub surveil_noncreature_nonland_return_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthC3e4a6ceSpec {
    pub action: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecCost {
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
pub struct OfferOptionalManaPaymentSpecEffectsItem {
    pub amount: i64,
    pub op: String,
    pub subtype: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: OfferOptionalManaPaymentSpecCost,
    pub effects: Vec<OfferOptionalManaPaymentSpecEffectsItem>,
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
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryDesignationV1Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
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
pub struct AbilityStaticEnchantTypedV2SpecFragmentValue {
    pub characteristic_forms_any: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub commander: Option<Value>,
    pub controller_relation: String,
    pub player_relation: String,
    pub schema_version: i64,
    pub subject: String,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantTypedV2SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantTypedV2SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantTypedV2Spec {
    pub event: String,
    pub fragment: AbilityStaticEnchantTypedV2SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C40c823cSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C40c823cSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1C40c823cSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C40c823cSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1C40c823cSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C40c823cSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C40c823cSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1C40c823cSpecTrustClosure {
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
pub struct PrintedKeywordListV1C40c823cSpec {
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
    pub runtime: PrintedKeywordListV1C40c823cSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1C40c823cSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1C40c823cSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1C40c823cSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthC40e8d52Spec {
    pub action: String,
    pub op: String,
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
pub struct AbilityStaticControllerPlayerTargetProtectionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub keyword: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpecShield {
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpecSourcePredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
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
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub shield: ChooseDamageSourceSpecShield,
    pub source_predicate: ChooseDamageSourceSpecSourcePredicate,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewAndSaddleToughnessContributionV1SpecFragmentValue {
    pub saddle_mounts: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewAndSaddleToughnessContributionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticCrewAndSaddleToughnessContributionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewAndSaddleToughnessContributionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticCrewAndSaddleToughnessContributionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Strict Schema-Gated Spec Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_ability_static_enchant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enchant.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.enchant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enchant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.enchant.v1: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enchant.v1: expected handler_id ability.static.enchant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.enchant.v1: invalid spec: {err}"))
    })
}

pub fn parse_exile_until_nonland_then_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileUntilNonlandThenCastSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::exile_until_nonland_then_cast: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::exile_until_nonland_then_cast: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_EXILE_UNTIL_NONLAND_THEN_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::exile_until_nonland_then_cast: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_EXILE_UNTIL_NONLAND_THEN_CAST_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::exile_until_nonland_then_cast: missing string op"))?;
    if tag_value != "exile_until_nonland_then_cast" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::exile_until_nonland_then_cast: expected op exile_until_nonland_then_cast, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExileUntilNonlandThenCastSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::exile_until_nonland_then_cast: invalid spec: {err}"))
    })
}

pub fn parse_delayed_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::delayed_trigger: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::delayed_trigger: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_DELAYED_TRIGGER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::delayed_trigger: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_DELAYED_TRIGGER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::delayed_trigger: missing string op"))?;
    if tag_value != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::delayed_trigger: expected op delayed_trigger, got {tag_value}"
        )));
    }
    serde_json::from_value::<DelayedTriggerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::delayed_trigger: invalid spec: {err}"))
    })
}

pub fn parse_draw_each_player_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawEachPlayerSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::draw_each_player: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::draw_each_player: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_DRAW_EACH_PLAYER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::draw_each_player: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_DRAW_EACH_PLAYER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::draw_each_player: missing string op"))?;
    if tag_value != "draw_each_player" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::draw_each_player: expected op draw_each_player, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawEachPlayerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::draw_each_player: invalid spec: {err}"))
    })
}

pub fn parse_corrupted_opponent_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CorruptedOpponentReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::corrupted_opponent_reanimate: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::corrupted_opponent_reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_CORRUPTED_OPPONENT_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::corrupted_opponent_reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_CORRUPTED_OPPONENT_REANIMATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::corrupted_opponent_reanimate: missing string op"))?;
    if tag_value != "corrupted_opponent_reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::corrupted_opponent_reanimate: expected op corrupted_opponent_reanimate, got {tag_value}"
        )));
    }
    serde_json::from_value::<CorruptedOpponentReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::corrupted_opponent_reanimate: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::create_token: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::create_token: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::create_token: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::create_token: invalid spec: {err}"))
    })
}

pub fn parse_sudden_reclamation_mill_and_regrow_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SuddenReclamationMillAndRegrowSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::sudden_reclamation_mill_and_regrow: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::sudden_reclamation_mill_and_regrow: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_SUDDEN_RECLAMATION_MILL_AND_REGROW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::sudden_reclamation_mill_and_regrow: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_SUDDEN_RECLAMATION_MILL_AND_REGROW_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::sudden_reclamation_mill_and_regrow: missing string op"))?;
    if tag_value != "sudden_reclamation_mill_and_regrow" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::sudden_reclamation_mill_and_regrow: expected op sudden_reclamation_mill_and_regrow, got {tag_value}"
        )));
    }
    serde_json::from_value::<SuddenReclamationMillAndRegrowSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::sudden_reclamation_mill_and_regrow: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_c35111ce_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1C35111ceSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c35111ce: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c35111ce: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_PRINTED_KEYWORD_LIST_V1_C35111CE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c35111ce: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_PRINTED_KEYWORD_LIST_V1_C35111CE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c35111ce: missing string semantic_key"))?;
    if tag_value != "c35111ce-4325-4547-b954-08275a268060:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c35111ce: expected semantic_key c35111ce-4325-4547-b954-08275a268060:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1C35111ceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::printed-keyword-list-v1__c35111ce: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_c35540ad_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnC35540adSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c35540ad: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c35540ad: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C35540AD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c35540ad: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C35540AD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c35540ad: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c35540ad: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnC35540adSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c35540ad: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_c357230a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1C357230aSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c357230a: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c357230a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_PRINTED_KEYWORD_LIST_V1_C357230A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c357230a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_PRINTED_KEYWORD_LIST_V1_C357230A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c357230a: missing string semantic_key"))?;
    if tag_value != "c357230a-afde-4c2a-b390-9f6928599236:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c357230a: expected semantic_key c357230a-afde-4c2a-b390-9f6928599236:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1C357230aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::printed-keyword-list-v1__c357230a: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_query_power_toughness_definition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticQueryPowerToughnessDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.query-power-toughness-definition.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.query-power-toughness-definition.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.query-power-toughness-definition.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.query-power-toughness-definition.v1: missing string handler_id"))?;
    if tag_value != "ability.static.query-power-toughness-definition.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.query-power-toughness-definition.v1: expected handler_id ability.static.query-power-toughness-definition.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticQueryPowerToughnessDefinitionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.query-power-toughness-definition.v1: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_c36f787e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1C36f787eSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c36f787e: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c36f787e: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_PRINTED_KEYWORD_LIST_V1_C36F787E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c36f787e: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_PRINTED_KEYWORD_LIST_V1_C36F787E_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c36f787e: missing string semantic_key"))?;
    if tag_value != "c36f787e-d8d4-4bd5-9790-64766878fe46:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c36f787e: expected semantic_key c36f787e-d8d4-4bd5-9790-64766878fe46:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1C36f787eSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::printed-keyword-list-v1__c36f787e: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_c37051cc_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapC37051ccSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_cards_apnap__c37051cc: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::choose_cards_apnap__c37051cc: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_CHOOSE_CARDS_APNAP_C37051CC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_cards_apnap__c37051cc: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_CHOOSE_CARDS_APNAP_C37051CC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::choose_cards_apnap__c37051cc: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_cards_apnap__c37051cc: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapC37051ccSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::choose_cards_apnap__c37051cc: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_c3731735_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1C3731735Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c3731735: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c3731735: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_PRINTED_KEYWORD_LIST_V1_C3731735_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c3731735: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_PRINTED_KEYWORD_LIST_V1_C3731735_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c3731735: missing string semantic_key"))?;
    if tag_value != "c3731735-2b78-4a15-bff4-4d8559401f68:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c3731735: expected semantic_key c3731735-2b78-4a15-bff4-4d8559401f68:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1C3731735Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::printed-keyword-list-v1__c3731735: invalid spec: {err}"))
    })
}

pub fn parse_fixed_permanent_additional_cost_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedPermanentAdditionalCostV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::fixed-permanent-additional-cost-v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::fixed-permanent-additional-cost-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::fixed-permanent-additional-cost-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::fixed-permanent-additional-cost-v1: missing string semantic_key"))?;
    if tag_value != "c37770aa-4770-4198-b6a6-f9ff86dbb06b:spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::fixed-permanent-additional-cost-v1: expected semantic_key c37770aa-4770-4198-b6a6-f9ff86dbb06b:spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedPermanentAdditionalCostV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::fixed-permanent-additional-cost-v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_c37e69a7_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnC37e69a7Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c37e69a7: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c37e69a7: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C37E69A7_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c37e69a7: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C37E69A7_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c37e69a7: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c37e69a7: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnC37e69a7Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c37e69a7: invalid spec: {err}"))
    })
}

pub fn parse_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::move: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_MOVE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::move: missing string op"))?;
    if tag_value != "move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::move: expected op move, got {tag_value}"
        )));
    }
    serde_json::from_value::<MoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::move: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_c38cc5fe_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c38cc5fe: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c38cc5fe: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C38CC5FE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c38cc5fe: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_C38CC5FE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c38cc5fe: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c38cc5fe: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::apply_source_characteristics_until_end_of_turn__c38cc5fe: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_requirement_component_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRequirementComponentV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.declaration-requirement-component.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.declaration-requirement-component.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_ABILITY_STATIC_DECLARATION_REQUIREMENT_COMPONENT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.declaration-requirement-component.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_ABILITY_STATIC_DECLARATION_REQUIREMENT_COMPONENT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.declaration-requirement-component.v1: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-requirement-component.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.declaration-requirement-component.v1: expected handler_id ability.static.declaration-requirement-component.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRequirementComponentV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.declaration-requirement-component.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_c38f7447_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapC38f7447Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_cards_apnap__c38f7447: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::choose_cards_apnap__c38f7447: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_CHOOSE_CARDS_APNAP_C38F7447_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_cards_apnap__c38f7447: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_CHOOSE_CARDS_APNAP_C38F7447_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::choose_cards_apnap__c38f7447: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_cards_apnap__c38f7447: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapC38f7447Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::choose_cards_apnap__c38f7447: invalid spec: {err}"))
    })
}

pub fn parse_amass_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AmassSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::amass: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::amass: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_AMASS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::amass: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_AMASS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::amass: missing string op"))?;
    if tag_value != "amass" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::amass: expected op amass, got {tag_value}"
        )));
    }
    serde_json::from_value::<AmassSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::amass: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_casting_kicker_fixed_mana_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingKickerFixedManaV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::casting.kicker.fixed-mana.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::casting.kicker.fixed-mana.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::casting.kicker.fixed-mana.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::casting.kicker.fixed-mana.v1: missing string handler_id"))?;
    if tag_value != "casting.kicker.fixed-mana.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::casting.kicker.fixed-mana.v1: expected handler_id casting.kicker.fixed-mana.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingKickerFixedManaV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::casting.kicker.fixed-mana.v1: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::destroy: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_DESTROY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::destroy: missing string op"))?;
    if tag_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::destroy: expected op destroy, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::destroy: invalid spec: {err}"))
    })
}

pub fn parse_retarget_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RetargetStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::retarget_stack_item: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::retarget_stack_item: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_RETARGET_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::retarget_stack_item: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_RETARGET_STACK_ITEM_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::retarget_stack_item: missing string op"))?;
    if tag_value != "retarget_stack_item" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::retarget_stack_item: expected op retarget_stack_item, got {tag_value}"
        )));
    }
    serde_json::from_value::<RetargetStackItemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::retarget_stack_item: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::place_counters: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::place_counters: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enlist_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnlistV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enlist.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.enlist.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_ABILITY_STATIC_ENLIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enlist.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_ABILITY_STATIC_ENLIST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.enlist.v1: missing string handler_id"))?;
    if tag_value != "ability.static.enlist.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enlist.v1: expected handler_id ability.static.enlist.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnlistV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.enlist.v1: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_fixed_choose_one_modal_65a616fb49d8ffc6_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedChooseOneModal65a616fb49d8ffc6V1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::fixed-choose-one-modal-65a616fb49d8ffc6-v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::fixed-choose-one-modal-65a616fb49d8ffc6-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_FIXED_CHOOSE_ONE_MODAL_65A616FB49D8FFC6_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::fixed-choose-one-modal-65a616fb49d8ffc6-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_FIXED_CHOOSE_ONE_MODAL_65A616FB49D8FFC6_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::fixed-choose-one-modal-65a616fb49d8ffc6-v1: missing string semantic_key"))?;
    if tag_value != "c3c25a2c-f71c-4cb7-9117-0bcda9248bfd:spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::fixed-choose-one-modal-65a616fb49d8ffc6-v1: expected semantic_key c3c25a2c-f71c-4cb7-9117-0bcda9248bfd:spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedChooseOneModal65a616fb49d8ffc6V1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::fixed-choose-one-modal-65a616fb49d8ffc6-v1: invalid spec: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::modify_all_matching_permanents_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::modify_all_matching_permanents_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::modify_all_matching_permanents_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::modify_all_matching_permanents_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::modify_all_matching_permanents_until_end_of_turn: expected op modify_all_matching_permanents_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyAllMatchingPermanentsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::modify_all_matching_permanents_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_surveil_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SurveilSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::surveil: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::surveil: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_SURVEIL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::surveil: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_SURVEIL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::surveil: missing string op"))?;
    if tag_value != "surveil" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::surveil: expected op surveil, got {tag_value}"
        )));
    }
    serde_json::from_value::<SurveilSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::surveil: invalid spec: {err}"))
    })
}

pub fn parse_unearth_c3e4a6ce_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UnearthC3e4a6ceSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::unearth__c3e4a6ce: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::unearth__c3e4a6ce: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_UNEARTH_C3E4A6CE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::unearth__c3e4a6ce: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_UNEARTH_C3E4A6CE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::unearth__c3e4a6ce: missing string op"))?;
    if tag_value != "unearth" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::unearth__c3e4a6ce: expected op unearth, got {tag_value}"
        )));
    }
    serde_json::from_value::<UnearthC3e4a6ceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::unearth__c3e4a6ce: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::damage: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::damage: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::life: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::life: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::life: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::life: invalid spec: {err}"))
    })
}

pub fn parse_replacement_zone_entry_designation_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneEntryDesignationV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::replacement.zone.entry-designation.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::replacement.zone.entry-designation.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::replacement.zone.entry-designation.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::replacement.zone.entry-designation.v1: missing string handler_id"))?;
    if tag_value != "replacement.zone.entry-designation.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::replacement.zone.entry-designation.v1: expected handler_id replacement.zone.entry-designation.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReplacementZoneEntryDesignationV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::replacement.zone.entry-designation.v1: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enchant_typed_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantTypedV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enchant.typed.v2: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.enchant.typed.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_ABILITY_STATIC_ENCHANT_TYPED_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enchant.typed.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_ABILITY_STATIC_ENCHANT_TYPED_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.enchant.typed.v2: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.typed.v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.enchant.typed.v2: expected handler_id ability.static.enchant.typed.v2, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantTypedV2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.enchant.typed.v2: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_c40c823c_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1C40c823cSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c40c823c: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c40c823c: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_PRINTED_KEYWORD_LIST_V1_C40C823C_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c40c823c: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_PRINTED_KEYWORD_LIST_V1_C40C823C_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::printed-keyword-list-v1__c40c823c: missing string semantic_key"))?;
    if tag_value != "c40c823c-5954-457a-81a6-02683da57f7f:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::printed-keyword-list-v1__c40c823c: expected semantic_key c40c823c-5954-457a-81a6-02683da57f7f:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1C40c823cSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::printed-keyword-list-v1__c40c823c: invalid spec: {err}"))
    })
}

pub fn parse_unearth_c40e8d52_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UnearthC40e8d52Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::unearth__c40e8d52: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::unearth__c40e8d52: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_UNEARTH_C40E8D52_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::unearth__c40e8d52: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_UNEARTH_C40E8D52_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::unearth__c40e8d52: missing string op"))?;
    if tag_value != "unearth" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::unearth__c40e8d52: expected op unearth, got {tag_value}"
        )));
    }
    serde_json::from_value::<UnearthC40e8d52Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::unearth__c40e8d52: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::reanimate: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_REANIMATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::reanimate: missing string op"))?;
    if tag_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::reanimate: expected op reanimate, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::reanimate: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_controller_player_target_protection_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticControllerPlayerTargetProtectionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.controller-player-target-protection.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.controller-player-target-protection.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.controller-player-target-protection.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.controller-player-target-protection.v1: missing string handler_id"))?;
    if tag_value != "ability.static.controller-player-target-protection.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.controller-player-target-protection.v1: expected handler_id ability.static.controller-player-target-protection.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticControllerPlayerTargetProtectionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.controller-player-target-protection.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_damage_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageSourceSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_damage_source: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::choose_damage_source: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_damage_source: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::choose_damage_source: missing string op"))?;
    if tag_value != "choose_damage_source" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::choose_damage_source: expected op choose_damage_source, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseDamageSourceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::choose_damage_source: invalid spec: {err}"))
    })
}

pub fn parse_counter_stack_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::counter_stack_target: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::counter_stack_target: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::counter_stack_target: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_COUNTER_STACK_TARGET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::counter_stack_target: missing string op"))?;
    if tag_value != "counter_stack_target" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::counter_stack_target: expected op counter_stack_target, got {tag_value}"
        )));
    }
    serde_json::from_value::<CounterStackTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::counter_stack_target: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_crew_and_saddle_toughness_contribution_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticCrewAndSaddleToughnessContributionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.crew-and-saddle-toughness-contribution.v1: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_29::ability.static.crew-and-saddle-toughness-contribution.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_ABILITY_STATIC_CREW_AND_SADDLE_TOUGHNESS_CONTRIBUTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.crew-and-saddle-toughness-contribution.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_ABILITY_STATIC_CREW_AND_SADDLE_TOUGHNESS_CONTRIBUTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_29::ability.static.crew-and-saddle-toughness-contribution.v1: missing string handler_id"))?;
    if tag_value != "ability.static.crew-and-saddle-toughness-contribution.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::ability.static.crew-and-saddle-toughness-contribution.v1: expected handler_id ability.static.crew-and-saddle-toughness-contribution.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticCrewAndSaddleToughnessContributionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_29::ability.static.crew-and-saddle-toughness-contribution.v1: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Dispatcher Enum & Router
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2929Spec {
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    ExileUntilNonlandThenCast(ExileUntilNonlandThenCastSpec),
    DelayedTrigger(DelayedTriggerSpec),
    DrawEachPlayer(DrawEachPlayerSpec),
    CorruptedOpponentReanimate(CorruptedOpponentReanimateSpec),
    CreateToken(CreateTokenSpec),
    SuddenReclamationMillAndRegrow(SuddenReclamationMillAndRegrowSpec),
    PrintedKeywordListV1C35111ce(PrintedKeywordListV1C35111ceSpec),
    ApplySourceCharacteristicsUntilEndOfTurnC35540ad(ApplySourceCharacteristicsUntilEndOfTurnC35540adSpec),
    PrintedKeywordListV1C357230a(PrintedKeywordListV1C357230aSpec),
    AbilityStaticQueryPowerToughnessDefinitionV1(AbilityStaticQueryPowerToughnessDefinitionV1Spec),
    PrintedKeywordListV1C36f787e(PrintedKeywordListV1C36f787eSpec),
    ChooseCardsApnapC37051cc(ChooseCardsApnapC37051ccSpec),
    PrintedKeywordListV1C3731735(PrintedKeywordListV1C3731735Spec),
    FixedPermanentAdditionalCostV1(FixedPermanentAdditionalCostV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurnC37e69a7(ApplySourceCharacteristicsUntilEndOfTurnC37e69a7Spec),
    Move(MoveSpec),
    ApplySourceCharacteristicsUntilEndOfTurnC38cc5fe(ApplySourceCharacteristicsUntilEndOfTurnC38cc5feSpec),
    AbilityStaticDeclarationRequirementComponentV1(AbilityStaticDeclarationRequirementComponentV1Spec),
    ChooseCardsApnapC38f7447(ChooseCardsApnapC38f7447Spec),
    Amass(AmassSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    CastingKickerFixedManaV1(CastingKickerFixedManaV1Spec),
    Destroy(DestroySpec),
    RetargetStackItem(RetargetStackItemSpec),
    PlaceCounters(PlaceCountersSpec),
    AbilityStaticEnlistV1(AbilityStaticEnlistV1Spec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    FixedChooseOneModal65a616fb49d8ffc6V1(FixedChooseOneModal65a616fb49d8ffc6V1Spec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    Surveil(SurveilSpec),
    UnearthC3e4a6ce(UnearthC3e4a6ceSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    Damage(DamageSpec),
    Life(LifeSpec),
    ReplacementZoneEntryDesignationV1(ReplacementZoneEntryDesignationV1Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    AbilityStaticEnchantTypedV2(AbilityStaticEnchantTypedV2Spec),
    PrintedKeywordListV1C40c823c(PrintedKeywordListV1C40c823cSpec),
    UnearthC40e8d52(UnearthC40e8d52Spec),
    Reanimate(ReanimateSpec),
    AbilityStaticControllerPlayerTargetProtectionV1(AbilityStaticControllerPlayerTargetProtectionV1Spec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    CounterStackTarget(CounterStackTargetSpec),
    AbilityStaticCrewAndSaddleToughnessContributionV1(AbilityStaticCrewAndSaddleToughnessContributionV1Spec),
}

pub fn dispatch_w8_bulk_2_9_29(
    schema_version: u16,
    family: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2929Spec>> {
    if schema_version < MIN_W8_BULK_2_9_29_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_29::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_29_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "ability.static.enchant.v1" => W8Bulk2929Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, value)?),
        "exile_until_nonland_then_cast" => W8Bulk2929Spec::ExileUntilNonlandThenCast(parse_exile_until_nonland_then_cast_spec(schema_version, value)?),
        "delayed_trigger" => W8Bulk2929Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, value)?),
        "draw_each_player" => W8Bulk2929Spec::DrawEachPlayer(parse_draw_each_player_spec(schema_version, value)?),
        "corrupted_opponent_reanimate" => W8Bulk2929Spec::CorruptedOpponentReanimate(parse_corrupted_opponent_reanimate_spec(schema_version, value)?),
        "create_token" => W8Bulk2929Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "sudden_reclamation_mill_and_regrow" => W8Bulk2929Spec::SuddenReclamationMillAndRegrow(parse_sudden_reclamation_mill_and_regrow_spec(schema_version, value)?),
        "printed-keyword-list-v1__c35111ce" => W8Bulk2929Spec::PrintedKeywordListV1C35111ce(parse_printed_keyword_list_v1_c35111ce_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__c35540ad" => W8Bulk2929Spec::ApplySourceCharacteristicsUntilEndOfTurnC35540ad(parse_apply_source_characteristics_until_end_of_turn_c35540ad_spec(schema_version, value)?),
        "printed-keyword-list-v1__c357230a" => W8Bulk2929Spec::PrintedKeywordListV1C357230a(parse_printed_keyword_list_v1_c357230a_spec(schema_version, value)?),
        "ability.static.query-power-toughness-definition.v1" => W8Bulk2929Spec::AbilityStaticQueryPowerToughnessDefinitionV1(parse_ability_static_query_power_toughness_definition_v1_spec(schema_version, value)?),
        "printed-keyword-list-v1__c36f787e" => W8Bulk2929Spec::PrintedKeywordListV1C36f787e(parse_printed_keyword_list_v1_c36f787e_spec(schema_version, value)?),
        "choose_cards_apnap__c37051cc" => W8Bulk2929Spec::ChooseCardsApnapC37051cc(parse_choose_cards_apnap_c37051cc_spec(schema_version, value)?),
        "printed-keyword-list-v1__c3731735" => W8Bulk2929Spec::PrintedKeywordListV1C3731735(parse_printed_keyword_list_v1_c3731735_spec(schema_version, value)?),
        "fixed-permanent-additional-cost-v1" => W8Bulk2929Spec::FixedPermanentAdditionalCostV1(parse_fixed_permanent_additional_cost_v1_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__c37e69a7" => W8Bulk2929Spec::ApplySourceCharacteristicsUntilEndOfTurnC37e69a7(parse_apply_source_characteristics_until_end_of_turn_c37e69a7_spec(schema_version, value)?),
        "move" => W8Bulk2929Spec::Move(parse_move_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__c38cc5fe" => W8Bulk2929Spec::ApplySourceCharacteristicsUntilEndOfTurnC38cc5fe(parse_apply_source_characteristics_until_end_of_turn_c38cc5fe_spec(schema_version, value)?),
        "ability.static.declaration-requirement-component.v1" => W8Bulk2929Spec::AbilityStaticDeclarationRequirementComponentV1(parse_ability_static_declaration_requirement_component_v1_spec(schema_version, value)?),
        "choose_cards_apnap__c38f7447" => W8Bulk2929Spec::ChooseCardsApnapC38f7447(parse_choose_cards_apnap_c38f7447_spec(schema_version, value)?),
        "amass" => W8Bulk2929Spec::Amass(parse_amass_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2929Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "casting.kicker.fixed-mana.v1" => W8Bulk2929Spec::CastingKickerFixedManaV1(parse_casting_kicker_fixed_mana_v1_spec(schema_version, value)?),
        "destroy" => W8Bulk2929Spec::Destroy(parse_destroy_spec(schema_version, value)?),
        "retarget_stack_item" => W8Bulk2929Spec::RetargetStackItem(parse_retarget_stack_item_spec(schema_version, value)?),
        "place_counters" => W8Bulk2929Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "ability.static.enlist.v1" => W8Bulk2929Spec::AbilityStaticEnlistV1(parse_ability_static_enlist_v1_spec(schema_version, value)?),
        "offer_optional_effect" => W8Bulk2929Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?),
        "fixed-choose-one-modal-65a616fb49d8ffc6-v1" => W8Bulk2929Spec::FixedChooseOneModal65a616fb49d8ffc6V1(parse_fixed_choose_one_modal_65a616fb49d8ffc6_v1_spec(schema_version, value)?),
        "modify_all_matching_permanents_until_end_of_turn" => W8Bulk2929Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, value)?),
        "surveil" => W8Bulk2929Spec::Surveil(parse_surveil_spec(schema_version, value)?),
        "unearth__c3e4a6ce" => W8Bulk2929Spec::UnearthC3e4a6ce(parse_unearth_c3e4a6ce_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2929Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "damage" => W8Bulk2929Spec::Damage(parse_damage_spec(schema_version, value)?),
        "life" => W8Bulk2929Spec::Life(parse_life_spec(schema_version, value)?),
        "replacement.zone.entry-designation.v1" => W8Bulk2929Spec::ReplacementZoneEntryDesignationV1(parse_replacement_zone_entry_designation_v1_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn" => W8Bulk2929Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?),
        "ability.static.enchant.typed.v2" => W8Bulk2929Spec::AbilityStaticEnchantTypedV2(parse_ability_static_enchant_typed_v2_spec(schema_version, value)?),
        "printed-keyword-list-v1__c40c823c" => W8Bulk2929Spec::PrintedKeywordListV1C40c823c(parse_printed_keyword_list_v1_c40c823c_spec(schema_version, value)?),
        "unearth__c40e8d52" => W8Bulk2929Spec::UnearthC40e8d52(parse_unearth_c40e8d52_spec(schema_version, value)?),
        "reanimate" => W8Bulk2929Spec::Reanimate(parse_reanimate_spec(schema_version, value)?),
        "ability.static.controller-player-target-protection.v1" => W8Bulk2929Spec::AbilityStaticControllerPlayerTargetProtectionV1(parse_ability_static_controller_player_target_protection_v1_spec(schema_version, value)?),
        "choose_damage_source" => W8Bulk2929Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, value)?),
        "counter_stack_target" => W8Bulk2929Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, value)?),
        "ability.static.crew-and-saddle-toughness-contribution.v1" => W8Bulk2929Spec::AbilityStaticCrewAndSaddleToughnessContributionV1(parse_ability_static_crew_and_saddle_toughness_contribution_v1_spec(schema_version, value)?),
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
        serde_json::from_str(raw).expect("valid sample corpus payload")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s01 = parse_ability_static_enchant_v1_spec(6, &n01).expect("ability.static.enchant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.enchant.v1", &n01).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticEnchantV1(ref d)) if d == &s01));
        let n02 = sample_payload("{\"op\": \"exile_until_nonland_then_cast\", \"player\": \"$controller\", \"schema_version\": 3}");
        let s02 = parse_exile_until_nonland_then_cast_spec(6, &n02).expect("exile_until_nonland_then_cast");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "exile_until_nonland_then_cast", &n02).expect("dispatch"), Some(W8Bulk2929Spec::ExileUntilNonlandThenCast(ref d)) if d == &s02));
        let n03 = sample_payload("{\"controller\": \"$controller\", \"next_cast_copy\": {\"copies\": 1, \"maximum_mana_value\": null, \"schema_version\": 1, \"scope\": \"instant_or_sorcery\"}, \"op\": \"delayed_trigger\"}");
        let s03 = parse_delayed_trigger_spec(6, &n03).expect("delayed_trigger");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "delayed_trigger", &n03).expect("dispatch"), Some(W8Bulk2929Spec::DelayedTrigger(ref d)) if d == &s03));
        let n04 = sample_payload("{\"count\": 1, \"op\": \"draw_each_player\"}");
        let s04 = parse_draw_each_player_spec(6, &n04).expect("draw_each_player");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "draw_each_player", &n04).expect("dispatch"), Some(W8Bulk2929Spec::DrawEachPlayer(ref d)) if d == &s04));
        let n05 = sample_payload("{\"corrupted_opponent_check_version\": 1, \"corrupted_opponent_reanimate\": {\"card_types\": [\"creature\"], \"controller\": \"$controller\", \"include_self_graveyard\": true, \"poison_threshold\": 3, \"tapped\": false}, \"op\": \"corrupted_opponent_reanimate\", \"targets\": \"$targets\"}");
        let s05 = parse_corrupted_opponent_reanimate_spec(6, &n05).expect("corrupted_opponent_reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "corrupted_opponent_reanimate", &n05).expect("dispatch"), Some(W8Bulk2929Spec::CorruptedOpponentReanimate(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"characteristics\": {\"colors\": [], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Artifact Creature \u{2014} Thopter\"}, \"controller\": \"$controller\", \"name\": \"Thopter Token\", \"op\": \"create_token\", \"quantity\": 2}");
        let s06 = parse_create_token_spec(6, &n06).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "create_token", &n06).expect("dispatch"), Some(W8Bulk2929Spec::CreateToken(ref d)) if d == &s06));
        let n07 = sample_payload("{\"op\": \"sudden_reclamation_mill_and_regrow\", \"player\": \"$controller\", \"version\": 1}");
        let s07 = parse_sudden_reclamation_mill_and_regrow_spec(6, &n07).expect("sudden_reclamation_mill_and_regrow");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "sudden_reclamation_mill_and_regrow", &n07).expect("dispatch"), Some(W8Bulk2929Spec::SuddenReclamationMillAndRegrow(ref d)) if d == &s07));
        let n08 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Mirozel \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"a8d44c4388e9b897fc40ad31ea5116e96bc2e4b2a79be6b7f1417ae6ff61dc60\", \"source_oracle_hash\": \"81cb45a8bfa61b452ccc36942057b61b286877663aca494521f75be7cd9167c7\", \"source_rulings_hash\": \"45b128cab66f4a104c60178ffff6023de2a80e89047a535ca09e295635223db1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c35111ce-4325-4547-b954-08275a268060:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s08 = parse_printed_keyword_list_v1_c35111ce_spec(6, &n08).expect("printed-keyword-list-v1__c35111ce");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "printed-keyword-list-v1__c35111ce", &n08).expect("dispatch"), Some(W8Bulk2929Spec::PrintedKeywordListV1C35111ce(ref d)) if d == &s08));
        let n09 = sample_payload("{\"ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted\", \"event\": \"creature.dies.self\", \"label\": \"When this creature dies, return it to its owner's hand.\", \"schema_version\": 1, \"semantic_key\": \"c35540ad-9ab1-4be9-b97d-603813394a26:trigger:front:n1:granted\"}}], \"card\": \"$target.0\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}");
        let s09 = parse_apply_source_characteristics_until_end_of_turn_c35540ad_spec(6, &n09).expect("apply_source_characteristics_until_end_of_turn__c35540ad");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "apply_source_characteristics_until_end_of_turn__c35540ad", &n09).expect("dispatch"), Some(W8Bulk2929Spec::ApplySourceCharacteristicsUntilEndOfTurnC35540ad(ref d)) if d == &s09));
        let n10 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.deathtouch\", \"damage.result.deathtouch\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Scorpion, Seething Striker \u{2014} Deathtouch\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"deathtouch\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f58449f5b40e1d0d3c0adfd94a4e27abcb4a92e0f0a0c8d2ba7e7488fc92b61d\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"7f0c177bc699964b1b7339c9c3ef7726feb4ad78bbc5cef94d27e3aab531b765\", \"source_oracle_hash\": \"c8f27e9ac47fbb21d21dd832b80ac4e028c3ab41ad5fc2870faaa6b9ea31c813\", \"source_rulings_hash\": \"ea8f2875f57ee3a8ed1607c6d002e75055208eddec4bbde65cca12969e49c630\", \"source_span\": {\"end\": 10, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c357230a-afde-4c2a-b390-9f6928599236:static:front:n1\", \"source_span\": {\"end\": 10, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f58449f5b40e1d0d3c0adfd94a4e27abcb4a92e0f0a0c8d2ba7e7488fc92b61d\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.participation.strike_steps\", \"damage.amount.positive\", \"damage.result.deathtouch\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.deathtouch\", \"damage.result.deathtouch\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s10 = parse_printed_keyword_list_v1_c357230a_spec(6, &n10).expect("printed-keyword-list-v1__c357230a");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "printed-keyword-list-v1__c357230a", &n10).expect("dispatch"), Some(W8Bulk2929Spec::PrintedKeywordListV1C357230a(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"query_power_toughness_definition\", \"value\": {\"define_power\": true, \"define_toughness\": true, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": null, \"schema_version\": 11, \"scope\": \"defining_life_total\"}, \"schema_version\": 1}}, \"handler_id\": \"ability.static.query-power-toughness-definition.v1\", \"schema_version\": 1}");
        let s11 = parse_ability_static_query_power_toughness_definition_v1_spec(6, &n11).expect("ability.static.query-power-toughness-definition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.query-power-toughness-definition.v1", &n11).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticQueryPowerToughnessDefinitionV1(ref d)) if d == &s11));
        let n12 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.attack.vigilance\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Cryptid Inspector \u{2014} Vigilance\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"vigilance\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"730451237c7676b81ba9cab0083c2b9429417abeee5ec0aea238f04b08ff664e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"cfad60f28b49d7d7bac8dcdc2431241c0b6b8884bbf0281b40368a5d5d67acac\", \"source_oracle_hash\": \"dab59e265cd750c2b36d87c5a218603ffc6bb4893e87d64fd7c1bd9c7f7171a2\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 9, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c36f787e-d8d4-4bd5-9790-64766878fe46:static:front:n1\", \"source_span\": {\"end\": 9, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"730451237c7676b81ba9cab0083c2b9429417abeee5ec0aea238f04b08ff664e\", \"profile\": \"commander_review\", \"reachable\": [\"combat.attack.vigilance\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.attack.vigilance\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s12 = parse_printed_keyword_list_v1_c36f787e_spec(6, &n12).expect("printed-keyword-list-v1__c36f787e");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "printed-keyword-list-v1__c36f787e", &n12).expect("dispatch"), Some(W8Bulk2929Spec::PrintedKeywordListV1C36f787e(ref d)) if d == &s12));
        let n13 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"declined_life_loss\": 5, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"original_caster_discard_payment_version\": 1, \"players\": [\"$context.controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose to discard a card or lose 5 life.\", \"then\": \"discard\", \"zone\": \"hand\"}");
        let s13 = parse_choose_cards_apnap_c37051cc_spec(6, &n13).expect("choose_cards_apnap__c37051cc");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "choose_cards_apnap__c37051cc", &n13).expect("dispatch"), Some(W8Bulk2929Spec::ChooseCardsApnapC37051cc(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.menace\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sunset Saboteur \u{2014} Menace\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"menace\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"0f611877ac284ca3b94d851f1cc351661039320dec3fd454ab62d163e88d251f\", \"source_oracle_hash\": \"563a00b9247ebe4736401ad582cc90e2e9be66d2621dd3fcf04364aafb92a308\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c3731735-2b78-4a15-bff4-4d8559401f68:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.menace\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.menace\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s14 = parse_printed_keyword_list_v1_c3731735_spec(6, &n14).expect("printed-keyword-list-v1__c3731735");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "printed-keyword-list-v1__c3731735", &n14).expect("dispatch"), Some(W8Bulk2929Spec::PrintedKeywordListV1C3731735(ref d)) if d == &s14));
        let n15 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_reveal\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"additional_costs\": [{\"kind\": \"alternative_additional_cost\", \"options\": [{\"kind\": \"reveal_from_hand\", \"schema_version\": 1, \"subtype\": \"elemental\"}, {\"kind\": \"fixed_mana_payment\", \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 1}], \"schema_version\": 1}]}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Flamekin Bladewhirl\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-permanent-additional-cost-declaration\", \"cr-601-casting-spells\"], \"destination\": \"battlefield\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f64e7d669fc7bde6ae93afdc091ecb6be8bf7ba3f9756a7284998a0cbd23519e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_program_admission\": {\"material_residual_count\": 0, \"oracle_ir_status\": \"exact\", \"schema_version\": 1}, \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"fd59b4765c749d1a6e4604b0ac576ff571b38983890089bf600031e8556eefce\", \"source_oracle_hash\": \"8d5baa5751bb7903f2a81910522325b74708fb7a79e1105d3108bf5702de7cf6\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 93, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-permanent-additional-cost-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-permanent-additional-cost-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c37770aa-4770-4198-b6a6-f9ff86dbb06b:spell:front\", \"source_span\": {\"end\": 93, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f64e7d669fc7bde6ae93afdc091ecb6be8bf7ba3f9756a7284998a0cbd23519e\", \"profile\": \"commander_review\", \"reachable\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_reveal\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_reveal\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s15 = parse_fixed_permanent_additional_cost_v1_spec(6, &n15).expect("fixed-permanent-additional-cost-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "fixed-permanent-additional-cost-v1", &n15).expect("dispatch"), Some(W8Bulk2929Spec::FixedPermanentAdditionalCostV1(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"G\", \"quality_kind\": \"color\", \"schema_version\": 1}}, {\"kind\": \"protection\", \"value\": {\"quality\": \"W\", \"quality_kind\": \"color\", \"schema_version\": 1}}], \"card\": \"$source.zone_object\", \"exclude_source\": false, \"keywords\": [\"Flying\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}");
        let s16 = parse_apply_source_characteristics_until_end_of_turn_c37e69a7_spec(6, &n16).expect("apply_source_characteristics_until_end_of_turn__c37e69a7");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "apply_source_characteristics_until_end_of_turn__c37e69a7", &n16).expect("dispatch"), Some(W8Bulk2929Spec::ApplySourceCharacteristicsUntilEndOfTurnC37e69a7(ref d)) if d == &s16));
        let n17 = sample_payload("{\"card\": \"$target.0\", \"destination\": \"hand\", \"op\": \"move\", \"stack_spell_owner_hand_return\": 2}");
        let s17 = parse_move_spec(6, &n17).expect("move");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "move", &n17).expect("dispatch"), Some(W8Bulk2929Spec::Move(ref d)) if d == &s17));
        let n18 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"island\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": {\"coefficient\": -1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"island\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}");
        let s18 = parse_apply_source_characteristics_until_end_of_turn_c38cc5fe_spec(6, &n18).expect("apply_source_characteristics_until_end_of_turn__c38cc5fe");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "apply_source_characteristics_until_end_of_turn__c38cc5fe", &n18).expect("dispatch"), Some(W8Bulk2929Spec::ApplySourceCharacteristicsUntilEndOfTurnC38cc5fe(ref d)) if d == &s18));
        let n19 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"declaration_requirement\", \"value\": {\"condition\": {\"amount\": 7, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"reduction\": \"object_count\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"declaration\": \"block\", \"kind\": \"all_able_blockers\", \"schema_version\": 2, \"scope\": \"self\", \"template_id\": \"intrinsic-all-able-blockers-v1\"}}, \"handler_id\": \"ability.static.declaration-requirement-component.v1\", \"schema_version\": 1}");
        let s19 = parse_ability_static_declaration_requirement_component_v1_spec(6, &n19).expect("ability.static.declaration-requirement-component.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.declaration-requirement-component.v1", &n19).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticDeclarationRequirementComponentV1(ref d)) if d == &s19));
        let n20 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": \"opponents\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}");
        let s20 = parse_choose_cards_apnap_c38f7447_spec(6, &n20).expect("choose_cards_apnap__c38f7447");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "choose_cards_apnap__c38f7447", &n20).expect("dispatch"), Some(W8Bulk2929Spec::ChooseCardsApnapC38f7447(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"amount\": 2, \"op\": \"amass\", \"subtype\": \"Goblin\"}");
        let s21 = parse_amass_spec(6, &n21).expect("amass");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "amass", &n21).expect("dispatch"), Some(W8Bulk2929Spec::Amass(ref d)) if d == &s21));
        let n22 = sample_payload("{\"ability\": {\"ability_id\": \"ab4\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {C}{C}. This mana can't be spent to cast nonartifact spells.\", \"life_payment\": 0, \"line_index\": 3, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 2, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {C}{C}. This mana can't be spent to cast nonartifact spells.\", \"sacrifice_source\": false, \"spend_restriction\": \"nonartifact_spell_prohibited\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s22 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n22).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.activated.mana.fixed-output.v1", &n22).expect("dispatch"), Some(W8Bulk2929Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s22));
        let n23 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.kicker.fixed-mana.v1\", \"kicker\": {\"ability_id\": \"ab1\", \"cost_text\": \"{2}\", \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"oracle_line\": \"Kicker {2} (You may pay an additional {2} as you cast this spell.)\", \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s23 = parse_casting_kicker_fixed_mana_v1_spec(6, &n23).expect("casting.kicker.fixed-mana.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "casting.kicker.fixed-mana.v1", &n23).expect("dispatch"), Some(W8Bulk2929Spec::CastingKickerFixedManaV1(ref d)) if d == &s23));
        let n24 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s24 = parse_destroy_spec(6, &n24).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "destroy", &n24).expect("dispatch"), Some(W8Bulk2929Spec::Destroy(ref d)) if d == &s24));
        let n25 = sample_payload("{\"mandatory_single_stack_target_change\": 1, \"op\": \"retarget_stack_item\", \"stack\": \"$target.0\"}");
        let s25 = parse_retarget_stack_item_spec(6, &n25).expect("retarget_stack_item");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "retarget_stack_item", &n25).expect("dispatch"), Some(W8Bulk2929Spec::RetargetStackItem(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s26 = parse_place_counters_spec(6, &n26).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "place_counters", &n26).expect("dispatch"), Some(W8Bulk2929Spec::PlaceCounters(ref d)) if d == &s26));
        let n27 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"enlist\", \"value\": {\"schema_version\": 1}}, \"handler_id\": \"ability.static.enlist.v1\", \"schema_version\": 1}");
        let s27 = parse_ability_static_enlist_v1_spec(6, &n27).expect("ability.static.enlist.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.enlist.v1", &n27).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticEnlistV1(ref d)) if d == &s27));
        let n28 = sample_payload("{\"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s28 = parse_offer_optional_effect_spec(6, &n28).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "offer_optional_effect", &n28).expect("dispatch"), Some(W8Bulk2929Spec::OfferOptionalEffect(ref d)) if d == &s28));
        let n29 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"choice.modal.fixed_one\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.batch.fixed_target_roles\", \"damage.result.multitype_permanent\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"library.surveil.fixed_controller\", \"permanent.return.owner_hand\", \"resolution.effect_sequence.fixed_clauses\", \"target.permanent.characteristic_predicate\", \"target.public.player_or_damageable_permanent\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Prismari Charm\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"count\": 2, \"op\": \"surveil\", \"player\": \"$controller\"}, {\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"groups\": [], \"mechanics\": [\"fixed-effect-clause-sequence\", \"surveil\", \"cr-121-drawing-a-card\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"amount\": 2, \"fixed_target_role_damage\": {\"amounts\": [1, 1], \"maximums\": [1, 1], \"minimums\": [1, 0], \"schema_version\": 1}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"id\": \"damage_role_0\", \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}, {\"categories\": [\"player\", \"permanent\"], \"different_from_groups\": [\"damage_role_0\"], \"id\": \"damage_role_1\", \"max\": 1, \"min\": 0, \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}], \"mechanics\": [\"cr-115-targets\", \"cr-120-damage\", \"fixed-target-role-damage\"]}, \"mode_id\": \"mode_2\"}, {\"definition\": {\"categories\": [\"permanent\"], \"count\": 1, \"effects\": [{\"card\": \"$target.0\", \"op\": \"bounce\"}], \"mechanics\": [\"return-to-owner-hand\", \"cr-115-targets\"], \"types_none\": [\"land\"], \"zones\": [\"battlefield\"]}, \"mode_id\": \"mode_3\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-choose-one-modal-spell\", \"fixed-effect-clause-sequence\", \"surveil\", \"cr-121-drawing-a-card\", \"cr-115-targets\", \"cr-120-damage\", \"fixed-target-role-damage\", \"return-to-owner-hand\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"6189bc3fa8e96eb19ed159d0dd3fbe81687fbe108d8380f89c529fdee5dd49d4\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"7bcc650f1c9a19ed464355e9845b5fbc8efaf210b5fc9119ba6d4e3308ed0ab8\", \"source_oracle_hash\": \"0bc5a08f985b6a067b7140d05726d38f11c0d71d7de82ce7f24ee181072294cc\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 161, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-choose-one-modal-65a616fb49d8ffc6-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-choose-one-modal-65a616fb49d8ffc6-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c3c25a2c-f71c-4cb7-9117-0bcda9248bfd:spell:front\", \"source_span\": {\"end\": 161, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"count\": 2, \"op\": \"surveil\", \"player\": \"$controller\"}, {\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"groups\": [], \"mechanics\": [\"fixed-effect-clause-sequence\", \"surveil\", \"cr-121-drawing-a-card\"]}, \"mode_2\": {\"effects\": [{\"amount\": 2, \"fixed_target_role_damage\": {\"amounts\": [1, 1], \"maximums\": [1, 1], \"minimums\": [1, 0], \"schema_version\": 1}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"id\": \"damage_role_0\", \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}, {\"categories\": [\"player\", \"permanent\"], \"different_from_groups\": [\"damage_role_0\"], \"id\": \"damage_role_1\", \"max\": 1, \"min\": 0, \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}], \"mechanics\": [\"cr-115-targets\", \"cr-120-damage\", \"fixed-target-role-damage\"]}, \"mode_3\": {\"categories\": [\"permanent\"], \"count\": 1, \"effects\": [{\"card\": \"$target.0\", \"op\": \"bounce\"}], \"mechanics\": [\"return-to-owner-hand\", \"cr-115-targets\"], \"types_none\": [\"land\"], \"zones\": [\"battlefield\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"6189bc3fa8e96eb19ed159d0dd3fbe81687fbe108d8380f89c529fdee5dd49d4\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_one\", \"counter.removal.rule_generated\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.batch.fixed_target_roles\", \"damage.result.battle_defense\", \"damage.result.creature_mark\", \"damage.result.multitype_permanent\", \"damage.result.planeswalker_loyalty\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"library.surveil.fixed_controller\", \"permanent.return.owner_hand\", \"resolution.effect_sequence.fixed_clauses\", \"target.permanent.characteristic_predicate\", \"target.public.player_or_damageable_permanent\", \"target.revalidate_resolution\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\", \"zone.draw.library_to_hand\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_one\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.batch.fixed_target_roles\", \"damage.result.multitype_permanent\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"library.surveil.fixed_controller\", \"permanent.return.owner_hand\", \"resolution.effect_sequence.fixed_clauses\", \"target.permanent.characteristic_predicate\", \"target.public.player_or_damageable_permanent\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s29 = parse_fixed_choose_one_modal_65a616fb49d8ffc6_v1_spec(6, &n29).expect("fixed-choose-one-modal-65a616fb49d8ffc6-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "fixed-choose-one-modal-65a616fb49d8ffc6-v1", &n29).expect("dispatch"), Some(W8Bulk2929Spec::FixedChooseOneModal65a616fb49d8ffc6V1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"player\": \"$controller\", \"power\": 1, \"target_player_stat_untap_version\": 3, \"toughness\": 1}");
        let s30 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n30).expect("modify_all_matching_permanents_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "modify_all_matching_permanents_until_end_of_turn", &n30).expect("dispatch"), Some(W8Bulk2929Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"count\": 1, \"op\": \"surveil\", \"player\": \"$controller\", \"surveil_noncreature_nonland_return_version\": 1}");
        let s31 = parse_surveil_spec(6, &n31).expect("surveil");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "surveil", &n31).expect("dispatch"), Some(W8Bulk2929Spec::Surveil(ref d)) if d == &s31));
        let n32 = sample_payload("{\"action\": \"return\", \"op\": \"unearth\"}");
        let s32 = parse_unearth_c3e4a6ce_spec(6, &n32).expect("unearth__c3e4a6ce");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "unearth__c3e4a6ce", &n32).expect("dispatch"), Some(W8Bulk2929Spec::UnearthC3e4a6ce(ref d)) if d == &s32));
        let n33 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"effects\": [{\"amount\": 2, \"op\": \"amass\", \"subtype\": \"Zombie\"}], \"op\": \"offer_optional_mana_payment\", \"player\": \"$controller\"}");
        let s33 = parse_offer_optional_mana_payment_spec(6, &n33).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "offer_optional_mana_payment", &n33).expect("dispatch"), Some(W8Bulk2929Spec::OfferOptionalManaPayment(ref d)) if d == &s33));
        let n34 = sample_payload("{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s34 = parse_damage_spec(6, &n34).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "damage", &n34).expect("dispatch"), Some(W8Bulk2929Spec::Damage(ref d)) if d == &s34));
        let n35 = sample_payload("{\"delta\": 1, \"op\": \"life\", \"player\": \"$controller\"}");
        let s35 = parse_life_spec(6, &n35).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "life", &n35).expect("dispatch"), Some(W8Bulk2929Spec::Life(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"designation\": \"creature_type\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-designation.v1\", \"schema_version\": 1}");
        let s36 = parse_replacement_zone_entry_designation_v1_spec(6, &n36).expect("replacement.zone.entry-designation.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "replacement.zone.entry-designation.v1", &n36).expect("dispatch"), Some(W8Bulk2929Spec::ReplacementZoneEntryDesignationV1(ref d)) if d == &s36));
        let n37 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -3, \"toughness\": -3}");
        let s37 = parse_modify_stats_until_end_of_turn_spec(6, &n37).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "modify_stats_until_end_of_turn", &n37).expect("dispatch"), Some(W8Bulk2929Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s37));
        let n38 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant_typed\", \"value\": {\"characteristic_forms_any\": [], \"colors_any\": [], \"colors_none\": [], \"commander\": null, \"controller_relation\": \"any\", \"player_relation\": \"opponent\", \"schema_version\": 2, \"subject\": \"player\", \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"types_all\": [], \"types_any\": [], \"types_none\": []}}, \"handler_id\": \"ability.static.enchant.typed.v2\", \"schema_version\": 1}");
        let s38 = parse_ability_static_enchant_typed_v2_spec(6, &n38).expect("ability.static.enchant.typed.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.enchant.typed.v2", &n38).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticEnchantTypedV2(ref d)) if d == &s38));
        let n39 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Szadek, Lord of Secrets \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"98cd48007a11ed215f2706b7e6e2f029325eeafa37bbe61b7920419ac9c81fb9\", \"source_oracle_hash\": \"afecabecf27b9274a3c924f1ed1a5b228c0e8b2080e8b37d796c83ac71e0e191\", \"source_rulings_hash\": \"3dc92f340fd14ff5848986c3811fdcb92f989d5b2b19d9751340f7bfc2ea8c00\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c40c823c-5954-457a-81a6-02683da57f7f:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s39 = parse_printed_keyword_list_v1_c40c823c_spec(6, &n39).expect("printed-keyword-list-v1__c40c823c");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "printed-keyword-list-v1__c40c823c", &n39).expect("dispatch"), Some(W8Bulk2929Spec::PrintedKeywordListV1C40c823c(ref d)) if d == &s39));
        let n40 = sample_payload("{\"action\": \"return\", \"op\": \"unearth\"}");
        let s40 = parse_unearth_c40e8d52_spec(6, &n40).expect("unearth__c40e8d52");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "unearth__c40e8d52", &n40).expect("dispatch"), Some(W8Bulk2929Spec::UnearthC40e8d52(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": false}");
        let s41 = parse_reanimate_spec(6, &n41).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "reanimate", &n41).expect("dispatch"), Some(W8Bulk2929Spec::Reanimate(ref d)) if d == &s41));
        let n42 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.controller-player-target-protection.v1\", \"keyword\": \"hexproof\", \"schema_version\": 1}");
        let s42 = parse_ability_static_controller_player_target_protection_v1_spec(6, &n42).expect("ability.static.controller-player-target-protection.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.controller-player-target-protection.v1", &n42).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticControllerPlayerTargetProtectionV1(ref d)) if d == &s42));
        let n43 = sample_payload("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"duration\": \"until_end_of_turn\", \"mode\": \"next_instance\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$target.0\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}");
        let s43 = parse_choose_damage_source_spec(6, &n43).expect("choose_damage_source");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "choose_damage_source", &n43).expect("dispatch"), Some(W8Bulk2929Spec::ChooseDamageSource(ref d)) if d == &s43));
        let n44 = sample_payload("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}");
        let s44 = parse_counter_stack_target_spec(6, &n44).expect("counter_stack_target");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "counter_stack_target", &n44).expect("dispatch"), Some(W8Bulk2929Spec::CounterStackTarget(ref d)) if d == &s44));
        let n45 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"crew_toughness_contribution\", \"value\": {\"saddle_mounts\": true, \"schema_version\": 1}}, \"handler_id\": \"ability.static.crew-and-saddle-toughness-contribution.v1\", \"schema_version\": 1}");
        let s45 = parse_ability_static_crew_and_saddle_toughness_contribution_v1_spec(6, &n45).expect("ability.static.crew-and-saddle-toughness-contribution.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_29(6, "ability.static.crew-and-saddle-toughness-contribution.v1", &n45).expect("dispatch"), Some(W8Bulk2929Spec::AbilityStaticCrewAndSaddleToughnessContributionV1(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        assert!(parse_ability_static_enchant_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_29(5, "ability.static.enchant.v1", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_ability_static_enchant_v1_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("event");
        assert!(parse_ability_static_enchant_v1_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_ability_static_enchant_v1_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_29(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
