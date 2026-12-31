//! W8_HOOKLIST:
//! Additive Wave 8V MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `0`..`7`,
//! sorted ascending by `oracle_id`, slice `[90:135]`, excluding previously
//! claimed `w8_reports` oracle IDs), joined against `corpus_enriched_jsonl`
//! (45/45 matched; see `w8_reports/w8v_14_bulk_sing_17.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `search` (oracle `1caa7fa2...`) -> `SearchSpec`
//!  2. `conditional-self-flash-v1` (oracle `1e83a750...`) -> `ConditionalSelfFlashV1Spec`
//!  3. `controller-graveyard-artifact-activation-grant-v1` (oracle `1ef3b48a...`) -> `ControllerGraveyardArtifactActivationGSpec`
//!  4. `offer_optional_effect` (oracle `1f101363...`) -> `OfferOptionalEffectSpec`
//!  5. `modify_all_matching_permanents_until_end_of_turn` (oracle `1f1f1ae7...`) -> `ModifyAllMatchingPermanentsUntilEndOfTSpec`
//!  6. `exile_public_graveyard_targets` (oracle `1f266fa4...`) -> `ExilePublicGraveyardTargetsSpec`
//!  7. `place_counters` (oracle `1f3c3365...`) -> `PlaceCountersSpec`
//!  8. `continuous-query-power-toughness-definition-v1` (oracle `2076b2a7...`) -> `ContinuousQueryPowerToughnessDefinitioSpec`
//!  9. `choose_eye_for_an_eye_source` (oracle `22647b1a...`) -> `ChooseEyeForAnEyeSourceSpec`
//! 10. `public-fixed-spell-cost-modifier-v1` (oracle `22ba474e...`) -> `PublicFixedSpellCostModifierV1Spec`
//! 11. `activated-mana-restricted-fixed-output-v1` (oracle `23216e59...`) -> `ActivatedManaRestrictedFixedOutputV1Spec`
//! 12. `cascade-land-tapped-v1` (oracle `23695bc2...`) -> `CascadeLandTappedV1Spec`
//! 13. `activated-mana-restricted-fixed-output-v1` (oracle `249fdd3e...`) -> `ActivatedManaRestrictedFixedOutputV113Spec`
//! 14. `dynamic-self-entry-counter-v1` (oracle `256e094a...`) -> `DynamicSelfEntryCounterV1Spec`
//! 15. `continuous-fixed-public-state-characteristics-v1` (oracle `2676d0c3...`) -> `ContinuousFixedPublicStateCharacteristSpec`
//! 16. `activated-mana-restricted-fixed-output-v1` (oracle `26e4b49e...`) -> `ActivatedManaRestrictedFixedOutputV116Spec`
//! 17. `continuous-fixed-query-anthem-v2-source-counter-v3` (oracle `288d5415...`) -> `ContinuousFixedQueryAnthemV2SourceCounSpec`
//! 18. `intrinsic-color-block-prohibition-v1` (oracle `2a073f00...`) -> `IntrinsicColorBlockProhibitionV1Spec`
//! 19. `rad_two_or_proliferate` (oracle `2b632e67...`) -> `RadTwoOrProliferateSpec`
//! 20. `activated-mana-restricted-fixed-output-v1` (oracle `2cdbfda3...`) -> `ActivatedManaRestrictedFixedOutputV120Spec`
//! 21. `schedule_fixed_object_action` (oracle `2cf5ce1f...`) -> `ScheduleFixedObjectActionSpec`
//! 22. `fixed-public-alternative-cost-plain-v1` (oracle `2faa8dc1...`) -> `FixedPublicAlternativeCostPlainV1Spec`
//! 23. `restore_owner_control` (oracle `2fb7f844...`) -> `RestoreOwnerControlSpec`
//! 24. `all-graveyards-creature-activation-grant-v1` (oracle `2fdeb920...`) -> `AllGraveyardsCreatureActivationGrantV1Spec`
//! 25. `dynamic-self-entry-counter-v1` (oracle `311e9368...`) -> `DynamicSelfEntryCounterV125Spec`
//! 26. `grant_zone_object_keyword` (oracle `324af60d...`) -> `GrantZoneObjectKeywordSpec`
//! 27. `activated-mana-restricted-fixed-output-v1` (oracle `32fe7ac4...`) -> `ActivatedManaRestrictedFixedOutputV127Spec`
//! 28. `opponent-keywordless-power-block-prohibition-v1` (oracle `331b6834...`) -> `OpponentKeywordlessPowerBlockProhibitiSpec`
//! 29. `fixed-nonrepeating-modal-c5c4b510978dadba-v1` (oracle `335a6c6a...`) -> `FixedNonrepeatingModalC5c4b510978dadbaSpec`
//! 30. `equipment-linked-block-capacity-v2` (oracle `338ad8c4...`) -> `EquipmentLinkedBlockCapacityV2Spec`
//! 31. `apply_source_characteristics_until_end_of_turn` (oracle `340de307...`) -> `ApplySourceCharacteristicsUntilEndOfTuSpec`
//! 32. `static-defender-permission-composition-v1` (oracle `354d9db1...`) -> `StaticDefenderPermissionCompositionV1Spec`
//! 33. `printed-keyword-list-v1` (oracle `35b3ae1c...`) -> `PrintedKeywordListV1Spec`
//! 34. `activated-mana-restricted-fixed-output-v1` (oracle `36937483...`) -> `ActivatedManaRestrictedFixedOutputV134Spec`
//! 35. `schedule_fixed_object_action` (oracle `36b19ec0...`) -> `ScheduleFixedObjectAction35Spec`
//! 36. `dynamic-self-entry-counter-v1` (oracle `36d641d4...`) -> `DynamicSelfEntryCounterV136Spec`
//! 37. `choose_objects` (oracle `370c5e5f...`) -> `ChooseObjectsSpec`
//! 38. `intrinsic-controller-battlefield-attack-block-unless-v1` (oracle `37165859...`) -> `IntrinsicControllerBattlefieldAttackBlSpec`
//! 39. `phase_out_permanent` (oracle `371c993a...`) -> `PhaseOutPermanentSpec`
//! 40. `damage_fixed_set` (oracle `37331d0e...`) -> `DamageFixedSetSpec`
//! 41. `place_counters` (oracle `37a40a53...`) -> `PlaceCounters41Spec`
//! 42. `creature_power_damage` (oracle `3836cf33...`) -> `CreaturePowerDamageSpec`
//! 43. `choose_cards_apnap` (oracle `3891a3b6...`) -> `ChooseCardsApnapSpec`
//! 44. `damage-prevention-fixed-all-scopes-static-v1` (oracle `38a71429...`) -> `DamagePreventionFixedAllScopesStaticV1Spec`
//! 45. `add_subtype` (oracle `38c83332...`) -> `AddSubtypeSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_17;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "search" => super::w8_bulk_sing_17::parse_search_spec(ctx.schema_version, node)
//!      - "conditional-self-flash-v1" => super::w8_bulk_sing_17::parse_conditional_self_flash_v1_spec(ctx.schema_version, node)
//!      - "controller-graveyard-artifact-activation-grant-v1" => super::w8_bulk_sing_17::parse_controller_graveyard_artifact_activati_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_sing_17::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_sing_17::parse_modify_all_matching_permanents_until_e_spec(ctx.schema_version, node)
//!      - (... remaining 40 entries in `w8_reports/w8v_14_bulk_sing_17.json`)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_17_SCHEMA_VERSION: u16 = 6;

const K01_SEARCH_KEYS: &[&str] = &["controller_black_devotion_mana_value_version", "count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K02_CONDITIONAL_SELF_FLASH_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K03_CONTROLLER_GRAVEYARD_ARTIFACT_ACTIVATION_G_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K04_OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const K05_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_O_KEYS: &[&str] = &["keywords", "op", "power", "predicate", "toughness", "until_controller_next_turn"];
const K06_EXILE_PUBLIC_GRAVEYARD_TARGETS_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const K07_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "sacrifice_source_power_counters", "source"];
const K08_CONTINUOUS_QUERY_POWER_TOUGHNESS_DEFINITIO_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K09_CHOOSE_EYE_FOR_AN_EYE_SOURCE_KEYS: &[&str] = &["op", "schema_version"];
const K10_PUBLIC_FIXED_SPELL_COST_MODIFIER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K11_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K12_CASCADE_LAND_TAPPED_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K13_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_13_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K14_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K15_CONTINUOUS_FIXED_PUBLIC_STATE_CHARACTERIST_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K16_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_16_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K17_CONTINUOUS_FIXED_QUERY_ANTHEM_V2_SOURCE_CO_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K18_INTRINSIC_COLOR_BLOCK_PROHIBITION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K19_RAD_TWO_OR_PROLIFERATE_KEYS: &[&str] = &["amount", "op", "player", "rad_or_proliferate_version"];
const K20_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_20_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K21_SCHEDULE_FIXED_OBJECT_ACTION_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K22_FIXED_PUBLIC_ALTERNATIVE_COST_PLAIN_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K23_RESTORE_OWNER_CONTROL_KEYS: &[&str] = &["op", "schema_version", "scope", "source"];
const K24_ALL_GRAVEYARDS_CREATURE_ACTIVATION_GRANT_V_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K25_DYNAMIC_SELF_ENTRY_COUNTER_V1_25_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K26_GRANT_ZONE_OBJECT_KEYWORD_KEYS: &[&str] = &["keyword", "op", "schema_version", "scope"];
const K27_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_27_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K28_OPPONENT_KEYWORDLESS_POWER_BLOCK_PROHIBITI_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K29_FIXED_NONREPEATING_MODAL_C5C4B510978DADBA_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K30_EQUIPMENT_LINKED_BLOCK_CAPACITY_V2_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K31_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K32_STATIC_DEFENDER_PERMISSION_COMPOSITION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K33_PRINTED_KEYWORD_LIST_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K34_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_34_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K35_SCHEDULE_FIXED_OBJECT_ACTION_35_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K36_DYNAMIC_SELF_ENTRY_COUNTER_V1_36_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K37_CHOOSE_OBJECTS_KEYS: &[&str] = &["card", "colored_hand_reveal_shrink", "colored_hand_reveal_shrink_version", "op"];
const K38_INTRINSIC_CONTROLLER_BATTLEFIELD_ATTACK_BL_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K39_PHASE_OUT_PERMANENT_KEYS: &[&str] = &["op", "schema_version", "subject"];
const K40_DAMAGE_FIXED_SET_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const K41_PLACE_COUNTERS_41_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K42_CREATURE_POWER_DAMAGE_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K43_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "grant_linked_normal_play", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const K44_DAMAGE_PREVENTION_FIXED_ALL_SCOPES_STATIC_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K45_ADD_SUBTYPE_KEYS: &[&str] = &["card", "op", "schema_version", "subtype"];

fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.len() == allowed.len() && allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub controller_black_devotion_mana_value_version: i64,
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConditionalSelfFlashV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerGraveyardArtifactActivationGSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTSpec {
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub predicate: Value,
    pub toughness: i64,
    pub until_controller_next_turn: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub followup: Value,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: Value,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub sacrifice_source_power_counters: i64,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousQueryPowerToughnessDefinitioSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseEyeForAnEyeSourceSpec {
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicFixedSpellCostModifierV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CascadeLandTappedV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV113Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicSelfEntryCounterV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedPublicStateCharacteristSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV116Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedQueryAnthemV2SourceCounSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicColorBlockProhibitionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RadTwoOrProliferateSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub rad_or_proliferate_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV120Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectActionSpec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPublicAlternativeCostPlainV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestoreOwnerControlSpec {
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AllGraveyardsCreatureActivationGrantV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicSelfEntryCounterV125Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantZoneObjectKeywordSpec {
    pub keyword: String,
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV127Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentKeywordlessPowerBlockProhibitiSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModalC5c4b510978dadbaSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EquipmentLinkedBlockCapacityV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTuSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: Value,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticDefenderPermissionCompositionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV134Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectAction35Spec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicSelfEntryCounterV136Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub card: String,
    pub colored_hand_reveal_shrink: Value,
    pub colored_hand_reveal_shrink_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicControllerBattlefieldAttackBlSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_controller_damage: Value,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters41Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: Value,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub grant_linked_normal_play: bool,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<Value>,
    pub predicate: Value,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionFixedAllScopesStaticV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddSubtypeSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
    pub subtype: String,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for search",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for search")
    })?;
    if !has_exact_keys(map, K01_SEARCH_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for search",
        ));
    }
    let spec: SearchSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid search spec: {err}"))
    })?;
    if spec.op != "search" {
        return Err(LoweringError::native(
            format!("unexpected op for search: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_conditional_self_flash_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ConditionalSelfFlashV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for conditional-self-flash-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for conditional-self-flash-v1")
    })?;
    if !has_exact_keys(map, K02_CONDITIONAL_SELF_FLASH_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for conditional-self-flash-v1",
        ));
    }
    let spec: ConditionalSelfFlashV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid conditional-self-flash-v1 spec: {err}"))
    })?;
    if spec.handler_id != "conditional-self-flash-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for conditional-self-flash-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_controller_graveyard_artifact_activati_spec(schema_version: u16, node: &Value) -> LoweringResult<ControllerGraveyardArtifactActivationGSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for controller-graveyard-artifact-activation-grant-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for controller-graveyard-artifact-activation-grant-v1")
    })?;
    if !has_exact_keys(map, K03_CONTROLLER_GRAVEYARD_ARTIFACT_ACTIVATION_G_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for controller-graveyard-artifact-activation-grant-v1",
        ));
    }
    let spec: ControllerGraveyardArtifactActivationGSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid controller-graveyard-artifact-activation-grant-v1 spec: {err}"))
    })?;
    if spec.handler_id != "controller-graveyard-artifact-activation-grant-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for controller-graveyard-artifact-activation-grant-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for offer_optional_effect",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_effect")
    })?;
    if !has_exact_keys(map, K04_OFFER_OPTIONAL_EFFECT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for offer_optional_effect",
        ));
    }
    let spec: OfferOptionalEffectSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_effect spec: {err}"))
    })?;
    if spec.op != "offer_optional_effect" {
        return Err(LoweringError::native(
            format!("unexpected op for offer_optional_effect: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_modify_all_matching_permanents_until_e_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for modify_all_matching_permanents_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for modify_all_matching_permanents_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K05_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_O_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for modify_all_matching_permanents_until_end_of_turn",
        ));
    }
    let spec: ModifyAllMatchingPermanentsUntilEndOfTSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid modify_all_matching_permanents_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for modify_all_matching_permanents_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_exile_public_graveyard_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<ExilePublicGraveyardTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile_public_graveyard_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_public_graveyard_targets")
    })?;
    if !has_exact_keys(map, K06_EXILE_PUBLIC_GRAVEYARD_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile_public_graveyard_targets",
        ));
    }
    let spec: ExilePublicGraveyardTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_public_graveyard_targets spec: {err}"))
    })?;
    if spec.op != "exile_public_graveyard_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for exile_public_graveyard_targets: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K07_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_query_power_toughness_defin_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousQueryPowerToughnessDefinitioSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous-query-power-toughness-definition-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-query-power-toughness-definition-v1")
    })?;
    if !has_exact_keys(map, K08_CONTINUOUS_QUERY_POWER_TOUGHNESS_DEFINITIO_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous-query-power-toughness-definition-v1",
        ));
    }
    let spec: ContinuousQueryPowerToughnessDefinitioSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-query-power-toughness-definition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-query-power-toughness-definition-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous-query-power-toughness-definition-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_eye_for_an_eye_source_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseEyeForAnEyeSourceSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_eye_for_an_eye_source",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_eye_for_an_eye_source")
    })?;
    if !has_exact_keys(map, K09_CHOOSE_EYE_FOR_AN_EYE_SOURCE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_eye_for_an_eye_source",
        ));
    }
    let spec: ChooseEyeForAnEyeSourceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_eye_for_an_eye_source spec: {err}"))
    })?;
    if spec.op != "choose_eye_for_an_eye_source" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_eye_for_an_eye_source: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_public_fixed_spell_cost_modifier_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PublicFixedSpellCostModifierV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for public-fixed-spell-cost-modifier-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for public-fixed-spell-cost-modifier-v1")
    })?;
    if !has_exact_keys(map, K10_PUBLIC_FIXED_SPELL_COST_MODIFIER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for public-fixed-spell-cost-modifier-v1",
        ));
    }
    let spec: PublicFixedSpellCostModifierV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid public-fixed-spell-cost-modifier-v1 spec: {err}"))
    })?;
    if spec.handler_id != "public-fixed-spell-cost-modifier-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for public-fixed-spell-cost-modifier-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K11_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_cascade_land_tapped_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CascadeLandTappedV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for cascade-land-tapped-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for cascade-land-tapped-v1")
    })?;
    if !has_exact_keys(map, K12_CASCADE_LAND_TAPPED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for cascade-land-tapped-v1",
        ));
    }
    let spec: CascadeLandTappedV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid cascade-land-tapped-v1 spec: {err}"))
    })?;
    if spec.handler_id != "cascade-land-tapped-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for cascade-land-tapped-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_13_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV113Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K13_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_13_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV113Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for dynamic-self-entry-counter-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for dynamic-self-entry-counter-v1")
    })?;
    if !has_exact_keys(map, K14_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for dynamic-self-entry-counter-v1",
        ));
    }
    let spec: DynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid dynamic-self-entry-counter-v1 spec: {err}"))
    })?;
    if spec.handler_id != "dynamic-self-entry-counter-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for dynamic-self-entry-counter-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_fixed_public_state_characte_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousFixedPublicStateCharacteristSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous-fixed-public-state-characteristics-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-fixed-public-state-characteristics-v1")
    })?;
    if !has_exact_keys(map, K15_CONTINUOUS_FIXED_PUBLIC_STATE_CHARACTERIST_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous-fixed-public-state-characteristics-v1",
        ));
    }
    let spec: ContinuousFixedPublicStateCharacteristSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-fixed-public-state-characteristics-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-fixed-public-state-characteristics-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous-fixed-public-state-characteristics-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_16_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV116Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K16_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_16_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV116Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_fixed_query_anthem_v2_sourc_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousFixedQueryAnthemV2SourceCounSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous-fixed-query-anthem-v2-source-counter-v3",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-fixed-query-anthem-v2-source-counter-v3")
    })?;
    if !has_exact_keys(map, K17_CONTINUOUS_FIXED_QUERY_ANTHEM_V2_SOURCE_CO_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous-fixed-query-anthem-v2-source-counter-v3",
        ));
    }
    let spec: ContinuousFixedQueryAnthemV2SourceCounSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-fixed-query-anthem-v2-source-counter-v3 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-fixed-query-anthem-v2-source-counter-v3" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous-fixed-query-anthem-v2-source-counter-v3: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_intrinsic_color_block_prohibition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicColorBlockProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for intrinsic-color-block-prohibition-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-color-block-prohibition-v1")
    })?;
    if !has_exact_keys(map, K18_INTRINSIC_COLOR_BLOCK_PROHIBITION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for intrinsic-color-block-prohibition-v1",
        ));
    }
    let spec: IntrinsicColorBlockProhibitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-color-block-prohibition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-color-block-prohibition-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for intrinsic-color-block-prohibition-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_rad_two_or_proliferate_spec(schema_version: u16, node: &Value) -> LoweringResult<RadTwoOrProliferateSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for rad_two_or_proliferate",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for rad_two_or_proliferate")
    })?;
    if !has_exact_keys(map, K19_RAD_TWO_OR_PROLIFERATE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for rad_two_or_proliferate",
        ));
    }
    let spec: RadTwoOrProliferateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid rad_two_or_proliferate spec: {err}"))
    })?;
    if spec.op != "rad_two_or_proliferate" {
        return Err(LoweringError::native(
            format!("unexpected op for rad_two_or_proliferate: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_20_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV120Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K20_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_20_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV120Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_schedule_fixed_object_action_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for schedule_fixed_object_action",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for schedule_fixed_object_action")
    })?;
    if !has_exact_keys(map, K21_SCHEDULE_FIXED_OBJECT_ACTION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for schedule_fixed_object_action",
        ));
    }
    let spec: ScheduleFixedObjectActionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid schedule_fixed_object_action spec: {err}"))
    })?;
    if spec.op != "schedule_fixed_object_action" {
        return Err(LoweringError::native(
            format!("unexpected op for schedule_fixed_object_action: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_public_alternative_cost_plain_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedPublicAlternativeCostPlainV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-public-alternative-cost-plain-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-public-alternative-cost-plain-v1")
    })?;
    if !has_exact_keys(map, K22_FIXED_PUBLIC_ALTERNATIVE_COST_PLAIN_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-public-alternative-cost-plain-v1",
        ));
    }
    let spec: FixedPublicAlternativeCostPlainV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-public-alternative-cost-plain-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-public-alternative-cost-plain-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for fixed-public-alternative-cost-plain-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_restore_owner_control_spec(schema_version: u16, node: &Value) -> LoweringResult<RestoreOwnerControlSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for restore_owner_control",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for restore_owner_control")
    })?;
    if !has_exact_keys(map, K23_RESTORE_OWNER_CONTROL_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for restore_owner_control",
        ));
    }
    let spec: RestoreOwnerControlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid restore_owner_control spec: {err}"))
    })?;
    if spec.op != "restore_owner_control" {
        return Err(LoweringError::native(
            format!("unexpected op for restore_owner_control: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_all_graveyards_creature_activation_gra_spec(schema_version: u16, node: &Value) -> LoweringResult<AllGraveyardsCreatureActivationGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for all-graveyards-creature-activation-grant-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for all-graveyards-creature-activation-grant-v1")
    })?;
    if !has_exact_keys(map, K24_ALL_GRAVEYARDS_CREATURE_ACTIVATION_GRANT_V_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for all-graveyards-creature-activation-grant-v1",
        ));
    }
    let spec: AllGraveyardsCreatureActivationGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid all-graveyards-creature-activation-grant-v1 spec: {err}"))
    })?;
    if spec.handler_id != "all-graveyards-creature-activation-grant-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for all-graveyards-creature-activation-grant-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_dynamic_self_entry_counter_v1_25_spec(schema_version: u16, node: &Value) -> LoweringResult<DynamicSelfEntryCounterV125Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for dynamic-self-entry-counter-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for dynamic-self-entry-counter-v1")
    })?;
    if !has_exact_keys(map, K25_DYNAMIC_SELF_ENTRY_COUNTER_V1_25_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for dynamic-self-entry-counter-v1",
        ));
    }
    let spec: DynamicSelfEntryCounterV125Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid dynamic-self-entry-counter-v1 spec: {err}"))
    })?;
    if spec.handler_id != "dynamic-self-entry-counter-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for dynamic-self-entry-counter-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_grant_zone_object_keyword_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantZoneObjectKeywordSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for grant_zone_object_keyword",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grant_zone_object_keyword")
    })?;
    if !has_exact_keys(map, K26_GRANT_ZONE_OBJECT_KEYWORD_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for grant_zone_object_keyword",
        ));
    }
    let spec: GrantZoneObjectKeywordSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid grant_zone_object_keyword spec: {err}"))
    })?;
    if spec.op != "grant_zone_object_keyword" {
        return Err(LoweringError::native(
            format!("unexpected op for grant_zone_object_keyword: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_27_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV127Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K27_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_27_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV127Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_opponent_keywordless_power_block_prohi_spec(schema_version: u16, node: &Value) -> LoweringResult<OpponentKeywordlessPowerBlockProhibitiSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for opponent-keywordless-power-block-prohibition-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for opponent-keywordless-power-block-prohibition-v1")
    })?;
    if !has_exact_keys(map, K28_OPPONENT_KEYWORDLESS_POWER_BLOCK_PROHIBITI_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for opponent-keywordless-power-block-prohibition-v1",
        ));
    }
    let spec: OpponentKeywordlessPowerBlockProhibitiSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid opponent-keywordless-power-block-prohibition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "opponent-keywordless-power-block-prohibition-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for opponent-keywordless-power-block-prohibition-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_nonrepeating_modal_c5c4b510978da_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedNonrepeatingModalC5c4b510978dadbaSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-nonrepeating-modal-c5c4b510978dadba-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-nonrepeating-modal-c5c4b510978dadba-v1")
    })?;
    if !has_exact_keys(map, K29_FIXED_NONREPEATING_MODAL_C5C4B510978DADBA_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-nonrepeating-modal-c5c4b510978dadba-v1",
        ));
    }
    let spec: FixedNonrepeatingModalC5c4b510978dadbaSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-nonrepeating-modal-c5c4b510978dadba-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-nonrepeating-modal-c5c4b510978dadba-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for fixed-nonrepeating-modal-c5c4b510978dadba-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_equipment_linked_block_capacity_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<EquipmentLinkedBlockCapacityV2Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for equipment-linked-block-capacity-v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for equipment-linked-block-capacity-v2")
    })?;
    if !has_exact_keys(map, K30_EQUIPMENT_LINKED_BLOCK_CAPACITY_V2_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for equipment-linked-block-capacity-v2",
        ));
    }
    let spec: EquipmentLinkedBlockCapacityV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid equipment-linked-block-capacity-v2 spec: {err}"))
    })?;
    if spec.handler_id != "equipment-linked-block-capacity-v2" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for equipment-linked-block-capacity-v2: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_apply_source_characteristics_until_end_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTuSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_source_characteristics_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K31_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let spec: ApplySourceCharacteristicsUntilEndOfTuSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid apply_source_characteristics_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for apply_source_characteristics_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_static_defender_permission_composition_spec(schema_version: u16, node: &Value) -> LoweringResult<StaticDefenderPermissionCompositionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for static-defender-permission-composition-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for static-defender-permission-composition-v1")
    })?;
    if !has_exact_keys(map, K32_STATIC_DEFENDER_PERMISSION_COMPOSITION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for static-defender-permission-composition-v1",
        ));
    }
    let spec: StaticDefenderPermissionCompositionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid static-defender-permission-composition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "static-defender-permission-composition-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for static-defender-permission-composition-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for printed-keyword-list-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for printed-keyword-list-v1")
    })?;
    if !has_exact_keys(map, K33_PRINTED_KEYWORD_LIST_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for printed-keyword-list-v1",
        ));
    }
    let spec: PrintedKeywordListV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid printed-keyword-list-v1 spec: {err}"))
    })?;
    if spec.handler_id != "printed-keyword-list-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for printed-keyword-list-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_34_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV134Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K34_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_34_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV134Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_schedule_fixed_object_action_35_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleFixedObjectAction35Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for schedule_fixed_object_action",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for schedule_fixed_object_action")
    })?;
    if !has_exact_keys(map, K35_SCHEDULE_FIXED_OBJECT_ACTION_35_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for schedule_fixed_object_action",
        ));
    }
    let spec: ScheduleFixedObjectAction35Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid schedule_fixed_object_action spec: {err}"))
    })?;
    if spec.op != "schedule_fixed_object_action" {
        return Err(LoweringError::native(
            format!("unexpected op for schedule_fixed_object_action: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_dynamic_self_entry_counter_v1_36_spec(schema_version: u16, node: &Value) -> LoweringResult<DynamicSelfEntryCounterV136Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for dynamic-self-entry-counter-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for dynamic-self-entry-counter-v1")
    })?;
    if !has_exact_keys(map, K36_DYNAMIC_SELF_ENTRY_COUNTER_V1_36_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for dynamic-self-entry-counter-v1",
        ));
    }
    let spec: DynamicSelfEntryCounterV136Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid dynamic-self-entry-counter-v1 spec: {err}"))
    })?;
    if spec.handler_id != "dynamic-self-entry-counter-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for dynamic-self-entry-counter-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_objects_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_objects",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K37_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_objects",
        ));
    }
    let spec: ChooseObjectsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_objects: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_intrinsic_controller_battlefield_attac_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicControllerBattlefieldAttackBlSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for intrinsic-controller-battlefield-attack-block-unless-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-controller-battlefield-attack-block-unless-v1")
    })?;
    if !has_exact_keys(map, K38_INTRINSIC_CONTROLLER_BATTLEFIELD_ATTACK_BL_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for intrinsic-controller-battlefield-attack-block-unless-v1",
        ));
    }
    let spec: IntrinsicControllerBattlefieldAttackBlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-controller-battlefield-attack-block-unless-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-controller-battlefield-attack-block-unless-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for intrinsic-controller-battlefield-attack-block-unless-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_phase_out_permanent_spec(schema_version: u16, node: &Value) -> LoweringResult<PhaseOutPermanentSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for phase_out_permanent",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for phase_out_permanent")
    })?;
    if !has_exact_keys(map, K39_PHASE_OUT_PERMANENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for phase_out_permanent",
        ));
    }
    let spec: PhaseOutPermanentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid phase_out_permanent spec: {err}"))
    })?;
    if spec.op != "phase_out_permanent" {
        return Err(LoweringError::native(
            format!("unexpected op for phase_out_permanent: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for damage_fixed_set",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_fixed_set")
    })?;
    if !has_exact_keys(map, K40_DAMAGE_FIXED_SET_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for damage_fixed_set",
        ));
    }
    let spec: DamageFixedSetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage_fixed_set spec: {err}"))
    })?;
    if spec.op != "damage_fixed_set" {
        return Err(LoweringError::native(
            format!("unexpected op for damage_fixed_set: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_41_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters41Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K41_PLACE_COUNTERS_41_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCounters41Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_creature_power_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for creature_power_damage",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for creature_power_damage")
    })?;
    if !has_exact_keys(map, K42_CREATURE_POWER_DAMAGE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for creature_power_damage",
        ));
    }
    let spec: CreaturePowerDamageSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid creature_power_damage spec: {err}"))
    })?;
    if spec.op != "creature_power_damage" {
        return Err(LoweringError::native(
            format!("unexpected op for creature_power_damage: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_cards_apnap",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K43_CHOOSE_CARDS_APNAP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_cards_apnap",
        ));
    }
    let spec: ChooseCardsApnapSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_cards_apnap spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_cards_apnap: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_damage_prevention_fixed_all_scopes_sta_spec(schema_version: u16, node: &Value) -> LoweringResult<DamagePreventionFixedAllScopesStaticV1Spec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for damage-prevention-fixed-all-scopes-static-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage-prevention-fixed-all-scopes-static-v1")
    })?;
    if !has_exact_keys(map, K44_DAMAGE_PREVENTION_FIXED_ALL_SCOPES_STATIC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for damage-prevention-fixed-all-scopes-static-v1",
        ));
    }
    let spec: DamagePreventionFixedAllScopesStaticV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage-prevention-fixed-all-scopes-static-v1 spec: {err}"))
    })?;
    if spec.handler_id != "damage-prevention-fixed-all-scopes-static-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for damage-prevention-fixed-all-scopes-static-v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_add_subtype_spec(schema_version: u16, node: &Value) -> LoweringResult<AddSubtypeSpec> {
    if schema_version < MIN_W8_BULK_SING_17_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for add_subtype",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for add_subtype")
    })?;
    if !has_exact_keys(map, K45_ADD_SUBTYPE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for add_subtype",
        ));
    }
    let spec: AddSubtypeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid add_subtype spec: {err}"))
    })?;
    if spec.op != "add_subtype" {
        return Err(LoweringError::native(
            format!("unexpected op for add_subtype: {}", spec.op),
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering schema gate, exact keys, round-trip groups)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6() {
        let node = json!({
        "controller_black_devotion_mana_value_version": 1,
        "count": {
                "maximum": 1,
                "minimum": 1
        },
        "destination": "hand",
        "op": "search",
        "reveal": true,
        "schema_version": 2,
        "selector": {
                "mana_value": {
                        "maximum": 0
                }
        },
        "shuffle_after": true,
        "shuffle_before_placement": false,
        "zone": "library"
});
        assert!(parse_search_spec(5, &node).is_err());
        assert!(parse_search_spec(0, &node).is_err());
    }

    #[test]
    fn rejects_unknown_extra_key() {
        let mut node = json!({
        "controller_black_devotion_mana_value_version": 1,
        "count": {
                "maximum": 1,
                "minimum": 1
        },
        "destination": "hand",
        "op": "search",
        "reveal": true,
        "schema_version": 2,
        "selector": {
                "mana_value": {
                        "maximum": 0
                }
        },
        "shuffle_after": true,
        "shuffle_before_placement": false,
        "zone": "library"
});
        node.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_search_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_missing_required_key() {
        let mut node = json!({
        "ability_id": "static:front:n1",
        "active_zone": "playable",
        "event": "cast.permission",
        "handler_id": "conditional-self-flash-v1",
        "template_id": "conditional-self-flash-v1"
});
        node.as_object_mut().unwrap().remove("ability_id");
        assert!(parse_conditional_self_flash_v1_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_search_spec(6, &json!("not-an-object")).is_err());
        assert!(parse_search_spec(6, &json!([1, 2, 3])).is_err());
    }

    #[test]
    fn rejects_wrong_discriminator_value() {
        let mut node = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "controller-graveyard-artifact-activation-grant-v1",
        "template_id": "controller-graveyard-artifact-activation-grant-v1"
});
        node.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_disc__"));
        assert!(parse_controller_graveyard_artifact_activati_spec(6, &node).is_err());
    }

    #[test]
    fn parses_group_01_to_09() {
        let n01 = json!({
        "controller_black_devotion_mana_value_version": 1,
        "count": {
                "maximum": 1,
                "minimum": 1
        },
        "destination": "hand",
        "op": "search",
        "reveal": true,
        "schema_version": 2,
        "selector": {
                "mana_value": {
                        "maximum": 0
                }
        },
        "shuffle_after": true,
        "shuffle_before_placement": false,
        "zone": "library"
});
        let s01 = parse_search_spec(6, &n01).expect("search");
        assert_eq!(s01.op, "search");
        let n02 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "playable",
        "event": "cast.permission",
        "handler_id": "conditional-self-flash-v1",
        "template_id": "conditional-self-flash-v1"
});
        let s02 = parse_conditional_self_flash_v1_spec(6, &n02).expect("conditional-self-flash-v1");
        assert_eq!(s02.handler_id, "conditional-self-flash-v1");
        let n03 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "controller-graveyard-artifact-activation-grant-v1",
        "template_id": "controller-graveyard-artifact-activation-grant-v1"
});
        let s03 = parse_controller_graveyard_artifact_activati_spec(6, &n03).expect("controller-graveyard-artifact-activation-grant-v1");
        assert_eq!(s03.handler_id, "controller-graveyard-artifact-activation-grant-v1");
        let n04 = json!({
        "effects": [
                {
                        "count": {
                                "maximum": 1,
                                "minimum": 1
                        },
                        "destination": "hand",
                        "op": "search",
                        "reveal": true,
                        "selector": {
                                "subtypes_any": [
                                        "equipment"
                                ],
                                "types": [
                                        "artifact"
                                ]
                        },
                        "shuffle_after": true,
                        "zone": "library"
                }
        ],
        "op": "offer_optional_effect",
        "player": "$controller"
});
        let s04 = parse_offer_optional_effect_spec(6, &n04).expect("offer_optional_effect");
        assert_eq!(s04.op, "offer_optional_effect");
        let n05 = json!({
        "keywords": [
                "Lifelink"
        ],
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "power": 1,
        "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$controller",
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "creature"
                ],
                "types_any": [],
                "zones": [
                        "battlefield"
                ]
        },
        "toughness": 0,
        "until_controller_next_turn": true
});
        let s05 = parse_modify_all_matching_permanents_until_e_spec(6, &n05).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s05.op, "modify_all_matching_permanents_until_end_of_turn");
        let n06 = json!({
        "cards": "$targets",
        "followup": {
                "outcome": "create_source_copy",
                "schema_version": 1,
                "scope": "up_to_one_opponent_creature"
        },
        "maximum_targets": 1,
        "op": "exile_public_graveyard_targets"
});
        let s06 = parse_exile_public_graveyard_targets_spec(6, &n06).expect("exile_public_graveyard_targets");
        assert_eq!(s06.op, "exile_public_graveyard_targets");
        let n07 = json!({
        "amount": {
                "binding_id": null,
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 1
        },
        "card": "$target.0",
        "counter": "+1/+1",
        "op": "place_counters",
        "sacrifice_source_power_counters": 1,
        "source": "$source"
});
        let s07 = parse_place_counters_spec(6, &n07).expect("place_counters");
        assert_eq!(s07.op, "place_counters");
        let n08 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "continuous",
        "handler_id": "continuous-query-power-toughness-definition-v1",
        "template_id": "continuous-query-power-toughness-definition-v1"
});
        let s08 = parse_continuous_query_power_toughness_defin_spec(6, &n08).expect("continuous-query-power-toughness-definition-v1");
        assert_eq!(s08.handler_id, "continuous-query-power-toughness-definition-v1");
        let n09 = json!({
        "op": "choose_eye_for_an_eye_source",
        "schema_version": 1
});
        let s09 = parse_choose_eye_for_an_eye_source_spec(6, &n09).expect("choose_eye_for_an_eye_source");
        assert_eq!(s09.op, "choose_eye_for_an_eye_source");
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "cast.cost.modify",
        "handler_id": "public-fixed-spell-cost-modifier-v1",
        "template_id": "public-fixed-spell-cost-modifier-v1"
});
        let s10 = parse_public_fixed_spell_cost_modifier_v1_spec(6, &n10).expect("public-fixed-spell-cost-modifier-v1");
        assert_eq!(s10.handler_id, "public-fixed-spell-cost-modifier-v1");
        let n11 = json!({
        "ability_id": "ability:ab1",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s11 = parse_activated_mana_restricted_fixed_output_spec(6, &n11).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s11.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n12 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "cascade.after-exile",
        "handler_id": "cascade-land-tapped-v1",
        "template_id": "cascade-land-tapped-v1"
});
        let s12 = parse_cascade_land_tapped_v1_spec(6, &n12).expect("cascade-land-tapped-v1");
        assert_eq!(s12.handler_id, "cascade-land-tapped-v1");
        let n13 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s13 = parse_activated_mana_restricted_fixed_output_13_spec(6, &n13).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s13.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n14 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "dynamic-self-entry-counter-v1",
        "template_id": "dynamic-self-entry-counter-v1"
});
        let s14 = parse_dynamic_self_entry_counter_v1_spec(6, &n14).expect("dynamic-self-entry-counter-v1");
        assert_eq!(s14.handler_id, "dynamic-self-entry-counter-v1");
        let n15 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-fixed-public-state-characteristics-v1",
        "template_id": "continuous-fixed-public-state-characteristics-v1"
});
        let s15 = parse_continuous_fixed_public_state_characte_spec(6, &n15).expect("continuous-fixed-public-state-characteristics-v1");
        assert_eq!(s15.handler_id, "continuous-fixed-public-state-characteristics-v1");
        let n16 = json!({
        "ability_id": "ability:ab3",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s16 = parse_activated_mana_restricted_fixed_output_16_spec(6, &n16).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s16.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n17 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-fixed-query-anthem-v2-source-counter-v3",
        "template_id": "continuous-fixed-query-anthem-v2-source-counter-v3"
});
        let s17 = parse_continuous_fixed_query_anthem_v2_sourc_spec(6, &n17).expect("continuous-fixed-query-anthem-v2-source-counter-v3");
        assert_eq!(s17.handler_id, "continuous-fixed-query-anthem-v2-source-counter-v3");
        let n18 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "intrinsic-color-block-prohibition-v1",
        "template_id": "intrinsic-color-block-prohibition-v1"
});
        let s18 = parse_intrinsic_color_block_prohibition_v1_spec(6, &n18).expect("intrinsic-color-block-prohibition-v1");
        assert_eq!(s18.handler_id, "intrinsic-color-block-prohibition-v1");
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
        "amount": 2,
        "op": "rad_two_or_proliferate",
        "player": "$context.player",
        "rad_or_proliferate_version": 1
});
        let s19 = parse_rad_two_or_proliferate_spec(6, &n19).expect("rad_two_or_proliferate");
        assert_eq!(s19.op, "rad_two_or_proliferate");
        let n20 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s20 = parse_activated_mana_restricted_fixed_output_20_spec(6, &n20).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s20.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n21 = json!({
        "action": "destroy",
        "object": "$event.block_counterpart",
        "op": "schedule_fixed_object_action",
        "schema_version": 1,
        "timing": "end_of_combat"
});
        let s21 = parse_schedule_fixed_object_action_spec(6, &n21).expect("schedule_fixed_object_action");
        assert_eq!(s21.op, "schedule_fixed_object_action");
        let n22 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "cast.cost",
        "handler_id": "fixed-public-alternative-cost-plain-v1",
        "template_id": "fixed-public-alternative-cost-plain-v1"
});
        let s22 = parse_fixed_public_alternative_cost_plain_v1_spec(6, &n22).expect("fixed-public-alternative-cost-plain-v1");
        assert_eq!(s22.handler_id, "fixed-public-alternative-cost-plain-v1");
        let n23 = json!({
        "op": "restore_owner_control",
        "schema_version": 1,
        "scope": "nontoken_permanents",
        "source": "$source"
});
        let s23 = parse_restore_owner_control_spec(6, &n23).expect("restore_owner_control");
        assert_eq!(s23.op, "restore_owner_control");
        let n24 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "all-graveyards-creature-activation-grant-v1",
        "template_id": "all-graveyards-creature-activation-grant-v1"
});
        let s24 = parse_all_graveyards_creature_activation_gra_spec(6, &n24).expect("all-graveyards-creature-activation-grant-v1");
        assert_eq!(s24.handler_id, "all-graveyards-creature-activation-grant-v1");
        let n25 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "dynamic-self-entry-counter-v1",
        "template_id": "dynamic-self-entry-counter-v1"
});
        let s25 = parse_dynamic_self_entry_counter_v1_25_spec(6, &n25).expect("dynamic-self-entry-counter-v1");
        assert_eq!(s25.handler_id, "dynamic-self-entry-counter-v1");
        let n26 = json!({
        "keyword": "indestructible",
        "op": "grant_zone_object_keyword",
        "schema_version": 2,
        "scope": "controlled_creature_set"
});
        let s26 = parse_grant_zone_object_keyword_spec(6, &n26).expect("grant_zone_object_keyword");
        assert_eq!(s26.op, "grant_zone_object_keyword");
        let n27 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s27 = parse_activated_mana_restricted_fixed_output_27_spec(6, &n27).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s27.handler_id, "activated-mana-restricted-fixed-output-v1");
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "opponent-keywordless-power-block-prohibition-v1",
        "template_id": "opponent-keywordless-power-block-prohibition-v1"
});
        let s28 = parse_opponent_keywordless_power_block_prohi_spec(6, &n28).expect("opponent-keywordless-power-block-prohibition-v1");
        assert_eq!(s28.handler_id, "opponent-keywordless-power-block-prohibition-v1");
        let n29 = json!({
        "ability_id": "spell:front",
        "active_zone": "stack",
        "event": "resolve",
        "handler_id": "fixed-nonrepeating-modal-c5c4b510978dadba-v1",
        "template_id": "fixed-nonrepeating-modal-c5c4b510978dadba-v1"
});
        let s29 = parse_fixed_nonrepeating_modal_c5c4b510978da_spec(6, &n29).expect("fixed-nonrepeating-modal-c5c4b510978dadba-v1");
        assert_eq!(s29.handler_id, "fixed-nonrepeating-modal-c5c4b510978dadba-v1");
        let n30 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "equipment-linked-block-capacity-v2",
        "template_id": "equipment-linked-block-capacity-v2"
});
        let s30 = parse_equipment_linked_block_capacity_v2_spec(6, &n30).expect("equipment-linked-block-capacity-v2");
        assert_eq!(s30.handler_id, "equipment-linked-block-capacity-v2");
        let n31 = json!({
        "base_power": null,
        "base_toughness": null,
        "card": "$source.zone_object",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "power": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
        },
        "set_card_types": null,
        "set_colors": null,
        "set_subtypes": null,
        "toughness": 0
});
        let s31 = parse_apply_source_characteristics_until_end_spec(6, &n31).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s31.op, "apply_source_characteristics_until_end_of_turn");
        let n32 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "static-defender-permission-composition-v1",
        "template_id": "static-defender-permission-composition-v1"
});
        let s32 = parse_static_defender_permission_composition_spec(6, &n32).expect("static-defender-permission-composition-v1");
        assert_eq!(s32.handler_id, "static-defender-permission-composition-v1");
        let n33 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "continuous",
        "handler_id": "printed-keyword-list-v1",
        "template_id": "printed-keyword-list-v1"
});
        let s33 = parse_printed_keyword_list_v1_spec(6, &n33).expect("printed-keyword-list-v1");
        assert_eq!(s33.handler_id, "printed-keyword-list-v1");
        let n34 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s34 = parse_activated_mana_restricted_fixed_output_34_spec(6, &n34).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s34.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n35 = json!({
        "action": "return_to_owner_hand",
        "object": "$target.0",
        "op": "schedule_fixed_object_action",
        "schema_version": 9,
        "timing": "if_target_dies_this_turn"
});
        let s35 = parse_schedule_fixed_object_action_35_spec(6, &n35).expect("schedule_fixed_object_action");
        assert_eq!(s35.op, "schedule_fixed_object_action");
        let n36 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "dynamic-self-entry-counter-v1",
        "template_id": "dynamic-self-entry-counter-v1"
});
        let s36 = parse_dynamic_self_entry_counter_v1_36_spec(6, &n36).expect("dynamic-self-entry-counter-v1");
        assert_eq!(s36.handler_id, "dynamic-self-entry-counter-v1");
    }

    #[test]
    fn parses_group_37_to_45() {
        let n37 = json!({
        "card": "$target.0",
        "colored_hand_reveal_shrink": {
                "color": "B",
                "controller": "$controller",
                "optional": true,
                "power_coeff": -1,
                "toughness_coeff": -1
        },
        "colored_hand_reveal_shrink_version": 1,
        "op": "choose_objects"
});
        let s37 = parse_choose_objects_spec(6, &n37).expect("choose_objects");
        assert_eq!(s37.op, "choose_objects");
        let n38 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "intrinsic-controller-battlefield-attack-block-unless-v1",
        "template_id": "intrinsic-controller-battlefield-attack-block-unless-v1"
});
        let s38 = parse_intrinsic_controller_battlefield_attac_spec(6, &n38).expect("intrinsic-controller-battlefield-attack-block-unless-v1");
        assert_eq!(s38.handler_id, "intrinsic-controller-battlefield-attack-block-unless-v1");
        let n39 = json!({
        "op": "phase_out_permanent",
        "schema_version": 4,
        "subject": "controlled_land_set"
});
        let s39 = parse_phase_out_permanent_spec(6, &n39).expect("phase_out_permanent");
        assert_eq!(s39.op, "phase_out_permanent");
        let n40 = json!({
        "amount": 6,
        "fixed_target_controller_damage": {
                "controller_amount": 3,
                "damaged_object": "$event.damaged_permanent",
                "recipient": "damaged_creature_controller",
                "schema_version": 3,
                "target_amount": 3
        },
        "op": "damage_fixed_set",
        "source": "$source"
});
        let s40 = parse_damage_fixed_set_spec(6, &n40).expect("damage_fixed_set");
        assert_eq!(s40.op, "damage_fixed_set");
        let n41 = json!({
        "amount": 1,
        "card": "$target.0",
        "counter": "+0/+1",
        "op": "place_counters",
        "source": "$source"
});
        let s41 = parse_place_counters_41_spec(6, &n41).expect("place_counters");
        assert_eq!(s41.op, "place_counters");
        let n42 = json!({
        "kind": "fight",
        "op": "creature_power_damage",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.1",
        "target_must_be_creature": true
});
        let s42 = parse_creature_power_damage_spec(6, &n42).expect("creature_power_damage");
        assert_eq!(s42.op, "creature_power_damage");
        let n43 = json!({
        "actor": "$controller",
        "count": 1,
        "grant_linked_normal_play": true,
        "hidden": true,
        "op": "choose_cards_apnap",
        "players": [
                "$context.target"
        ],
        "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": [
                        "hand"
                ]
        },
        "prompt": "Choose a card from your hand to exile.",
        "target": "$context.target",
        "then": "exile",
        "zone": "hand"
});
        let s43 = parse_choose_cards_apnap_spec(6, &n43).expect("choose_cards_apnap");
        assert_eq!(s43.op, "choose_cards_apnap");
        let n44 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "damage",
        "handler_id": "damage-prevention-fixed-all-scopes-static-v1",
        "template_id": "damage-prevention-fixed-all-scopes-static-v1"
});
        let s44 = parse_damage_prevention_fixed_all_scopes_sta_spec(6, &n44).expect("damage-prevention-fixed-all-scopes-static-v1");
        assert_eq!(s44.handler_id, "damage-prevention-fixed-all-scopes-static-v1");
        let n45 = json!({
        "card": "$target.0",
        "op": "add_subtype",
        "schema_version": 3,
        "subtype": "god"
});
        let s45 = parse_add_subtype_spec(6, &n45).expect("add_subtype");
        assert_eq!(s45.op, "add_subtype");
    }

}
