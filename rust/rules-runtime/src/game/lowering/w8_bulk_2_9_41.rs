//! W8_HOOKLIST:
//! Additive Wave 9A-7 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 41)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `4` or `5`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_07_bulk_2_9_41.json`).
//!
//! Covered families (45 total):
//!  1. `modification.cast-cost.self-public.v1` (`ModificationCastCostSelfPublicV1Spec`) — Shadow of Mortality (45378874-aa51-4bb6-a161-be336c164778)
//!  2. `choose_target_player_graveyard_exile` (`ChooseTargetPlayerGraveyardExileSpec`) — Scrabbling Claws (4538ec2c-867e-412b-b6e3-a57f8e29ba84)
//!  3. `draw` (`DrawSpec`) — Keeper of the Mind (45393fba-b1cc-4db7-b7e0-3851bf421a65)
//!  4. `counter_unless_pay` (`CounterUnlessPaySpec`) — Evasive Action (4543a99d-eefa-470d-976d-11250524ae28)
//!  5. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Proft, Consulting Detective (45473bdb-b96f-4213-a46d-b2dbdf6b5e56)
//!  6. `activation.catalog.pinned.v1` (`ActivationCatalogPinnedV1Spec`) — Strength-Testing Hammer (4548d471-e78a-473e-84d4-cd2af64c9d28)
//!  7. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Ring of Evos Isle (4548f379-2647-4446-9e56-e7ef0662793a)
//!  8. `ability.trigger.battle_cry.v1` (`AbilityTriggerBattleCryV1Spec`) — Hero of Bladehold (454a8902-8120-4373-96ee-bbf352b04e8d)
//!  9. `creature_power_damage` (`CreaturePowerDamageSpec`) — Punishing Punch (454c4e8b-e417-4381-a931-6a11356ef64e)
//!  10. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) — Sheltering Ancient (4554ce06-4992-4689-8a40-558a1545b968)
//!  11. `p2_b3_14_gandalf_reveal_copy` (`P2B314GandalfRevealCopySpec`) — Gandalf, Westward Voyager (4563ae4b-6226-4cc9-abde-582d0ab83433)
//!  12. `continuous.ability.fixed-query-keyword-grant.v1` (`ContinuousAbilityFixedQueryKeywordGrantV1Spec`) — Kolodin, Triumph Caster (45682055-d02a-450c-a41d-aa67162ff015)
//!  13. `place_player_counters` (`PlacePlayerCountersSpec`) — Crypt Cobra (456bbc0e-a648-481f-b37e-9996029556bd)
//!  14. `ability.activated.mana.spend-rule.v4` (`AbilityActivatedManaSpendRuleV4Spec`) — Interdimensional Web Watch (456dbec4-1b0e-48c4-abae-5c8205651872)
//!  15. `modify_pt_per_blocker_beyond_first_eot` (`ModifyPtPerBlockerBeyondFirstEotSpec`) — Jungle Wurm (457705c9-5b0c-4c3a-89dd-80286fac6a6c)
//!  16. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) — Q Continuum (457cf958-8129-4bf6-b4d5-211eb8c58763)
//!  17. `destroy_all` (`DestroyAllSpec`) — Forced March (457dc141-bc72-42ad-b482-c78183462e34)
//!  18. `become_saddled` (`BecomeSaddledSpec`) — Dracosaur Auxiliary (457e3218-b2ef-4280-931a-5320987b9657)
//!  19. `ability.static.flash.v1` (`AbilityStaticFlashV1Spec`) — Necron Deathmark (45866598-4ee4-46b6-ade2-ffcdbe98e58f)
//!  20. `gain_control` (`GainControlSpec`) — Aethersnatch (45892ec2-8996-444f-a61c-5151926baa0b)
//!  21. `counter_unless_pay__458ca9f4` (`CounterUnlessPay458ca9f4Spec`) — Diffusion Sliver (458ca9f4-4622-48e1-9ca1-6a8117188973)
//!  22. `intrinsic_entry_counter` (`IntrinsicEntryCounterSpec`) — Book of Mazarbul (4598c221-b111-4bde-b4dc-673186c4efe6)
//!  23. `activation.catalog.pinned.v1__459d7385` (`ActivationCatalogPinnedV1459d7385Spec`) — Dagger of the Worthy (459d7385-11b9-4f81-a6c1-0a77d163a0e5)
//!  24. `activation.catalog.pinned.v1__45a40b4c` (`ActivationCatalogPinnedV145a40b4cSpec`) — Balm of Restoration (45a40b4c-1d37-4d87-adf1-abf0ea4c86b4)
//!  25. `fixed_impulse_access` (`FixedImpulseAccessSpec`) — Escape to the Wilds (45a8c126-5396-4736-a37e-460a50706a98)
//!  26. `damage` (`DamageSpec`) — Khaaaaaaaaaaaannn! (45b1a19b-6a0c-4534-9106-99c2e5fc30d6)
//!  27. `printed-keyword-list-v1__45b34d33` (`PrintedKeywordListV145b34d33Spec`) — Merfolk Wayfinder (45b34d33-7d70-4308-8f07-bb044be891bb)
//!  28. `proliferate` (`ProliferateSpec`) — Ripples of Potential (45bcebd0-5e93-4433-b92f-b4c161d04bd6)
//!  29. `reveal_controller_library_top_for_placement` (`RevealControllerLibraryTopForPlacementSpec`) — Skyward Eye Prophets (45bef776-121b-4489-9c46-f7b4fd4c3c0d)
//!  30. `ability.activated.mana.fixed-output.v1__45bf09bb` (`AbilityActivatedManaFixedOutputV145bf09bbSpec`) — Ni'Var Science Academy (45bf09bb-4141-4166-bdae-6dac39e7f316)
//!  31. `apply_source_characteristics_until_end_of_turn__45c48bd8` (`ApplySourceCharacteristicsUntilEndOfTurn45c48bd8Spec`) — Pearlspear Courier (45c48bd8-9150-4699-a1eb-f4883165a4a0)
//!  32. `tap_targets` (`TapTargetsSpec`) — Chilling Grasp (45c517d4-944c-43f6-8ead-a47965377575)
//!  33. `apply_source_characteristics_until_end_of_turn__45ca8431` (`ApplySourceCharacteristicsUntilEndOfTurn45ca8431Spec`) — Gelid Shackles (45ca8431-befd-4542-9dd7-503bf1afaac5)
//!  34. `destroy` (`DestroySpec`) — Price of Fame (45d5cd4c-7285-4507-8cbf-eace7a734f41)
//!  35. `place_counters` (`PlaceCountersSpec`) — Bold Biochemist (45ddfa35-7b3c-4916-b231-dc721b7b56d9)
//!  36. `exploit` (`ExploitSpec`) — Sidisi's Faithful (45de1caf-46c2-4acc-8be2-08e1840a3b98)
//!  37. `life` (`LifeSpec`) — War Report (45dfb358-cd16-468e-bc89-ff17c6e244c1)
//!  38. `printed-keyword-list-v1__45ef5ea9` (`PrintedKeywordListV145ef5ea9Spec`) — Gravelighter (45ef5ea9-70a6-4999-8778-6a11cb97d28e)
//!  39. `counter_unless_pay__45f159dc` (`CounterUnlessPay45f159dcSpec`) — Geistlight Snare (45f159dc-a5f9-4335-896b-ad544c303801)
//!  40. `create_damage_redirection` (`CreateDamageRedirectionSpec`) — Daughter of Autumn (45f3b9f2-3fce-4f91-bcbd-de069e5f9e4c)
//!  41. `printed-keyword-list-v1__45f88a6a` (`PrintedKeywordListV145f88a6aSpec`) — Agent of the Fates (45f88a6a-ac8a-4a53-a96b-f09ca33c79ba)
//!  42. `p2_b5_45_joo_dee_one_of_many` (`P2B545JooDeeOneOfManySpec`) — Joo Dee, One of Many (4601ed7b-716e-4c89-b733-1eeabe8bf5a2)
//!  43. `printed-keyword-list-v1__461c0c37` (`PrintedKeywordListV1461c0c37Spec`) — Sandsteppe War Riders (461c0c37-7213-4ece-91f7-934e6a1a8d64)
//!  44. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) — Jaws of Defeat (46327e52-b04a-4155-bda6-9559e46fb9ed)
//!  45. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) — Red Alert! (4636afb5-453a-4f27-8916-1cbc32459ba6)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_41;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_41_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_41::dispatch_w8_bulk_2_9_41`
//!      (or directly to `super::w8_bulk_2_9_41::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_41_SCHEMA_VERSION: u16 = 6;

const K01_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K02_CHOOSE_TARGET_PLAYER_GRAVEYARD_EXILE_EXACT_KEYS: &[&str] = &["op", "player", "selection"];
const K03_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K04_COUNTER_UNLESS_PAY_EXACT_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const K05_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "effects", "op", "payment", "player", "schema_version"];
const K06_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K08_ABILITY_TRIGGER_BATTLE_CRY_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K09_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "power_multiplier", "schema_version", "source", "source_lki", "target", "target_must_be_creature"];
const K10_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K11_P2_B3_14_GANDALF_REVEAL_COPY_EXACT_KEYS: &[&str] = &["controller", "op", "p2_b3_14_version"];
const K12_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K13_PLACE_PLAYER_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "source", "subjects", "target"];
const K14_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K15_MODIFY_PT_PER_BLOCKER_BEYOND_FIRST_EOT_EXACT_KEYS: &[&str] = &["blocked_shrink_beyond_first", "blocked_shrink_beyond_first_version", "op"];
const K16_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K17_DESTROY_ALL_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K18_BECOME_SADDLED_EXACT_KEYS: &[&str] = &["card", "op"];
const K19_ABILITY_STATIC_FLASH_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K20_GAIN_CONTROL_EXACT_KEYS: &[&str] = &["controller", "op", "stack", "stack_spell_control"];
const K21_COUNTER_UNLESS_PAY_458CA9F4_EXACT_KEYS: &[&str] = &["cost", "op", "schema_version", "stack"];
const K22_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K23_ACTIVATION_CATALOG_PINNED_V1_459D7385_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K24_ACTIVATION_CATALOG_PINNED_V1_45A40B4C_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K25_FIXED_IMPULSE_ACCESS_EXACT_KEYS: &[&str] = &["count", "duration", "op", "player"];
const K26_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "death_exile_scope", "op", "source", "target"];
const K27_PRINTED_KEYWORD_LIST_V1_45B34D33_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K28_PROLIFERATE_EXACT_KEYS: &[&str] = &["op", "proliferate_phase_out_version"];
const K29_REVEAL_CONTROLLER_LIBRARY_TOP_FOR_PLACEMENT_EXACT_KEYS: &[&str] = &["entry_optional", "fallback", "op", "player", "required_type", "schema_version"];
const K30_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_45BF09BB_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K31_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_45C48BD8_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness", "while_source_remains_tapped"];
const K32_TAP_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op", "prohibit_next_untap"];
const K33_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_45CA8431_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K34_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K35_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K36_EXPLOIT_EXACT_KEYS: &[&str] = &["op", "player", "source"];
const K37_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K38_PRINTED_KEYWORD_LIST_V1_45EF5EA9_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K39_COUNTER_UNLESS_PAY_45F159DC_EXACT_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const K40_CREATE_DAMAGE_REDIRECTION_EXACT_KEYS: &[&str] = &["destination", "maximum_damage", "op", "source", "subject"];
const K41_PRINTED_KEYWORD_LIST_V1_45F88A6A_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K42_P2_B5_45_JOO_DEE_ONE_OF_MANY_EXACT_KEYS: &[&str] = &["op", "p2_b5_45_version", "player"];
const K43_PRINTED_KEYWORD_LIST_V1_461C0C37_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K44_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["entrant_power_branch_version", "op", "player", "target"];
const K45_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReduction {
    pub schema_version: i64,
    pub terms: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub reduction: ModificationCastCostSelfPublicV1SpecReduction,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseTargetPlayerGraveyardExileSpecSelection {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseTargetPlayerGraveyardExileSpec {
    pub op: String,
    pub player: String,
    pub selection: ChooseTargetPlayerGraveyardExileSpecSelection,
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
pub struct CounterUnlessPaySpecCostGENERICQuantityQuery {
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
pub struct CounterUnlessPaySpecCostGENERICQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: CounterUnlessPaySpecCostGENERICQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCostGENERIC {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: CounterUnlessPaySpecCostGENERICQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCost {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: CounterUnlessPaySpecCostGENERIC,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpec {
    pub cost: CounterUnlessPaySpecCost,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecCost {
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
pub struct OfferOptionalManaPaymentSpecPaymentRequirements {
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
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: OfferOptionalManaPaymentSpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: OfferOptionalManaPaymentSpecCost,
    pub effects: Vec<Value>,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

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
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: ApplySourceCharacteristicsUntilEndOfTurnSpecCard,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBattleCryV1SpecFragmentValue {
    pub amount: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBattleCryV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerBattleCryV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBattleCryV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerBattleCryV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub power_multiplier: i64,
    pub schema_version: i64,
    pub source: String,
    pub source_lki: Option<Value>,
    pub target: String,
    pub target_must_be_creature: bool,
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
pub struct P2B314GandalfRevealCopySpec {
    pub controller: String,
    pub op: String,
    pub p2_b3_14_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicate {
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
pub struct PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV4SpecAbilityManaCost {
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
pub struct AbilityActivatedManaSpendRuleV4SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSpendRuleV4SpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV4Spec {
    pub ability: AbilityActivatedManaSpendRuleV4SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyPtPerBlockerBeyondFirstEotSpecBlockedShrinkBeyondFirst {
    pub duration: String,
    pub power_delta: i64,
    pub toughness_delta: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyPtPerBlockerBeyondFirstEotSpec {
    pub blocked_shrink_beyond_first: ModifyPtPerBlockerBeyondFirstEotSpecBlockedShrinkBeyondFirst,
    pub blocked_shrink_beyond_first_version: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityManaCost {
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
pub struct DestroyAllSpecSetManaValueFilterValue {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSetManaValueFilter {
    pub comparison: String,
    pub schema_version: i64,
    pub value: DestroyAllSpecSetManaValueFilterValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSetQuery {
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
pub struct DestroyAllSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub mana_value_filter: DestroyAllSpecSetManaValueFilter,
    pub query: DestroyAllSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub op: String,
    pub set: DestroyAllSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeSaddledSpec {
    pub card: String,
    pub op: String,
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
pub struct GainControlSpec {
    pub controller: String,
    pub op: String,
    pub stack: String,
    pub stack_spell_control: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPay458ca9f4SpecCost {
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
pub struct CounterUnlessPay458ca9f4Spec {
    pub cost: CounterUnlessPay458ca9f4SpecCost,
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecRuntimeEventConditionCardFormRule {
    pub amount: i64,
    pub counter_name: String,
    pub kind: String,
    pub required_type: String,
    pub rule_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecRuntimeEventCondition {
    pub card_form_rule: IntrinsicEntryCounterSpecRuntimeEventConditionCardFormRule,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecRuntimeProvenanceCardFormDescriptor {
    pub amount: i64,
    pub counter_name: String,
    pub kind: String,
    pub required_type: String,
    pub rule_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_form_descriptor: IntrinsicEntryCounterSpecRuntimeProvenanceCardFormDescriptor,
    pub face_id: String,
    pub review_status: String,
    pub source_kind: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: IntrinsicEntryCounterSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: IntrinsicEntryCounterSpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: IntrinsicEntryCounterSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpecTrustClosure {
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
pub struct IntrinsicEntryCounterSpec {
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
    pub runtime: IntrinsicEntryCounterSpecRuntime,
    pub semantic_key: String,
    pub source_span: IntrinsicEntryCounterSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: IntrinsicEntryCounterSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: IntrinsicEntryCounterSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1459d7385SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV1459d7385SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller: String,
    pub count: i64,
    pub creature: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1459d7385SpecAbility {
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
    pub mana: ActivationCatalogPinnedV1459d7385SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV1459d7385SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1459d7385Spec {
    pub ability: ActivationCatalogPinnedV1459d7385SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV145a40b4cSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchemaModesMode1 {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchemaModesMode2 {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchemaModes {
    pub mode_1: ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchemaModesMode1,
    pub mode_2: ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchemaModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchema {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchemaModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV145a40b4cSpecAbility {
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
    pub mana: ActivationCatalogPinnedV145a40b4cSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV145a40b4cSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV145a40b4cSpec {
    pub ability: ActivationCatalogPinnedV145a40b4cSpecAbility,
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
pub struct DamageSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: DamageSpecAmount,
    pub death_exile_scope: String,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145b34d33SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145b34d33SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV145b34d33SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145b34d33SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV145b34d33SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145b34d33SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145b34d33SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145b34d33SpecTrustClosure {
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
pub struct PrintedKeywordListV145b34d33Spec {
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
    pub runtime: PrintedKeywordListV145b34d33SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV145b34d33SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV145b34d33SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV145b34d33SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateSpec {
    pub op: String,
    pub proliferate_phase_out_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealControllerLibraryTopForPlacementSpec {
    pub entry_optional: bool,
    pub fallback: String,
    pub op: String,
    pub player: String,
    pub required_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV145bf09bbSpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV145bf09bbSpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV145bf09bbSpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV145bf09bbSpec {
    pub ability: AbilityActivatedManaFixedOutputV145bf09bbSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn45c48bd8Spec {
    pub cards: String,
    pub keywords: Vec<String>,
    pub maximum_targets: i64,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
    pub while_source_remains_tapped: bool,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurn45ca8431SpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn45ca8431Spec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: ApplySourceCharacteristicsUntilEndOfTurn45ca8431SpecCard,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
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
pub struct ExploitSpec {
    pub op: String,
    pub player: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecDeltaQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: Option<Value>,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
    pub terms: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecDelta {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: LifeSpecDeltaQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: LifeSpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145ef5ea9SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145ef5ea9SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV145ef5ea9SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145ef5ea9SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV145ef5ea9SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145ef5ea9SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145ef5ea9SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145ef5ea9SpecTrustClosure {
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
pub struct PrintedKeywordListV145ef5ea9Spec {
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
    pub runtime: PrintedKeywordListV145ef5ea9SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV145ef5ea9SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV145ef5ea9SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV145ef5ea9SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPay45f159dcSpecCost {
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
pub struct CounterUnlessPay45f159dcSpec {
    pub cost: CounterUnlessPay45f159dcSpecCost,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamageRedirectionSpec {
    pub destination: String,
    pub maximum_damage: i64,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145f88a6aSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145f88a6aSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV145f88a6aSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145f88a6aSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV145f88a6aSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145f88a6aSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145f88a6aSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV145f88a6aSpecTrustClosure {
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
pub struct PrintedKeywordListV145f88a6aSpec {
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
    pub runtime: PrintedKeywordListV145f88a6aSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV145f88a6aSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV145f88a6aSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV145f88a6aSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B545JooDeeOneOfManySpec {
    pub op: String,
    pub p2_b5_45_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1461c0c37SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1461c0c37SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1461c0c37SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1461c0c37SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1461c0c37SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1461c0c37SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1461c0c37SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1461c0c37SpecTrustClosure {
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
pub struct PrintedKeywordListV1461c0c37Spec {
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
    pub runtime: PrintedKeywordListV1461c0c37SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1461c0c37SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1461c0c37SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1461c0c37SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub entrant_power_branch_version: i64,
    pub op: String,
    pub player: String,
    pub target: String,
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

// ---------------------------------------------------------------------------
// Unified Dispatch Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2941Spec {
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    ChooseTargetPlayerGraveyardExile(ChooseTargetPlayerGraveyardExileSpec),
    Draw(DrawSpec),
    CounterUnlessPay(CounterUnlessPaySpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    AbilityTriggerBattleCryV1(AbilityTriggerBattleCryV1Spec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    P2B314GandalfRevealCopy(P2B314GandalfRevealCopySpec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    PlacePlayerCounters(PlacePlayerCountersSpec),
    AbilityActivatedManaSpendRuleV4(AbilityActivatedManaSpendRuleV4Spec),
    ModifyPtPerBlockerBeyondFirstEot(ModifyPtPerBlockerBeyondFirstEotSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    DestroyAll(DestroyAllSpec),
    BecomeSaddled(BecomeSaddledSpec),
    AbilityStaticFlashV1(AbilityStaticFlashV1Spec),
    GainControl(GainControlSpec),
    CounterUnlessPay458ca9f4(CounterUnlessPay458ca9f4Spec),
    IntrinsicEntryCounter(IntrinsicEntryCounterSpec),
    ActivationCatalogPinnedV1459d7385(ActivationCatalogPinnedV1459d7385Spec),
    ActivationCatalogPinnedV145a40b4c(ActivationCatalogPinnedV145a40b4cSpec),
    FixedImpulseAccess(FixedImpulseAccessSpec),
    Damage(DamageSpec),
    PrintedKeywordListV145b34d33(PrintedKeywordListV145b34d33Spec),
    Proliferate(ProliferateSpec),
    RevealControllerLibraryTopForPlacement(RevealControllerLibraryTopForPlacementSpec),
    AbilityActivatedManaFixedOutputV145bf09bb(AbilityActivatedManaFixedOutputV145bf09bbSpec),
    ApplySourceCharacteristicsUntilEndOfTurn45c48bd8(ApplySourceCharacteristicsUntilEndOfTurn45c48bd8Spec),
    TapTargets(TapTargetsSpec),
    ApplySourceCharacteristicsUntilEndOfTurn45ca8431(ApplySourceCharacteristicsUntilEndOfTurn45ca8431Spec),
    Destroy(DestroySpec),
    PlaceCounters(PlaceCountersSpec),
    Exploit(ExploitSpec),
    Life(LifeSpec),
    PrintedKeywordListV145ef5ea9(PrintedKeywordListV145ef5ea9Spec),
    CounterUnlessPay45f159dc(CounterUnlessPay45f159dcSpec),
    CreateDamageRedirection(CreateDamageRedirectionSpec),
    PrintedKeywordListV145f88a6a(PrintedKeywordListV145f88a6aSpec),
    P2B545JooDeeOneOfMany(P2B545JooDeeOneOfManySpec),
    PrintedKeywordListV1461c0c37(PrintedKeywordListV1461c0c37Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
}

fn extract_tag<'a>(node: &'a Value, tag_path: &str) -> Option<&'a str> {
    let mut cur = node;
    for seg in tag_path.split('.') {
        cur = cur.as_object()?.get(seg)?;
    }
    cur.as_str()
}

// ---------------------------------------------------------------------------
// Schema-Gated Spec Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_modification_cast_cost_self_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modification.cast-cost.self-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::modification.cast-cost.self-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modification.cast-cost.self-public.v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::modification.cast-cost.self-public.v1: missing string tag handler_id")
    })?;
    if tag != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modification.cast-cost.self-public.v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::modification.cast-cost.self-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_target_player_graveyard_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseTargetPlayerGraveyardExileSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::choose_target_player_graveyard_exile: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::choose_target_player_graveyard_exile: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_CHOOSE_TARGET_PLAYER_GRAVEYARD_EXILE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::choose_target_player_graveyard_exile: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::choose_target_player_graveyard_exile: missing string tag op")
    })?;
    if tag != "choose_target_player_graveyard_exile" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::choose_target_player_graveyard_exile: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::choose_target_player_graveyard_exile: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::draw: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::draw: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::draw: missing string tag op")
    })?;
    if tag != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::draw: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::draw: invalid spec: {err}"))
    })
}

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::counter_unless_pay: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_COUNTER_UNLESS_PAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::counter_unless_pay: missing string tag op")
    })?;
    if tag != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::counter_unless_pay: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::offer_optional_mana_payment: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::offer_optional_mana_payment: missing string tag op")
    })?;
    if tag != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::offer_optional_mana_payment: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::activation.catalog.pinned.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::activation.catalog.pinned.v1: missing string tag handler_id")
    })?;
    if tag != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::activation.catalog.pinned.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn: missing string tag op")
    })?;
    if tag != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_ability_trigger_battle_cry_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityTriggerBattleCryV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.trigger.battle_cry.v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.trigger.battle_cry.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_ABILITY_TRIGGER_BATTLE_CRY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.trigger.battle_cry.v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.trigger.battle_cry.v1: missing string tag handler_id")
    })?;
    if tag != "ability.trigger.battle_cry.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.trigger.battle_cry.v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::ability.trigger.battle_cry.v1: invalid spec: {err}"))
    })
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::creature_power_damage: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::creature_power_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::creature_power_damage: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::creature_power_damage: missing string tag op")
    })?;
    if tag != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::creature_power_damage: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::creature_power_damage: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "runtime.provenance.template_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1: missing string tag runtime.provenance.template_id")
    })?;
    if tag != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::printed-keyword-list-v1: invalid spec: {err}"))
    })
}

pub fn parse_p2_b3_14_gandalf_reveal_copy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B314GandalfRevealCopySpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::p2_b3_14_gandalf_reveal_copy: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::p2_b3_14_gandalf_reveal_copy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_P2_B3_14_GANDALF_REVEAL_COPY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::p2_b3_14_gandalf_reveal_copy: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::p2_b3_14_gandalf_reveal_copy: missing string tag op")
    })?;
    if tag != "p2_b3_14_gandalf_reveal_copy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::p2_b3_14_gandalf_reveal_copy: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::p2_b3_14_gandalf_reveal_copy: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::continuous.ability.fixed-query-keyword-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::continuous.ability.fixed-query-keyword-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::continuous.ability.fixed-query-keyword-grant.v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::continuous.ability.fixed-query-keyword-grant.v1: missing string tag handler_id")
    })?;
    if tag != "continuous.ability.fixed-query-keyword-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::continuous.ability.fixed-query-keyword-grant.v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::continuous.ability.fixed-query-keyword-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_place_player_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlacePlayerCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::place_player_counters: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::place_player_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_PLACE_PLAYER_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::place_player_counters: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::place_player_counters: missing string tag op")
    })?;
    if tag != "place_player_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::place_player_counters: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::place_player_counters: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_spend_rule_v4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSpendRuleV4Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.spend-rule.v4: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.activated.mana.spend-rule.v4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.spend-rule.v4: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.activated.mana.spend-rule.v4: missing string tag handler_id")
    })?;
    if tag != "ability.activated.mana.spend-rule.v4" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.spend-rule.v4: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::ability.activated.mana.spend-rule.v4: invalid spec: {err}"))
    })
}

pub fn parse_modify_pt_per_blocker_beyond_first_eot_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyPtPerBlockerBeyondFirstEotSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modify_pt_per_blocker_beyond_first_eot: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::modify_pt_per_blocker_beyond_first_eot: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_MODIFY_PT_PER_BLOCKER_BEYOND_FIRST_EOT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modify_pt_per_blocker_beyond_first_eot: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::modify_pt_per_blocker_beyond_first_eot: missing string tag op")
    })?;
    if tag != "modify_pt_per_blocker_beyond_first_eot" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modify_pt_per_blocker_beyond_first_eot: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::modify_pt_per_blocker_beyond_first_eot: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1: missing string tag handler_id")
    })?;
    if tag != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::destroy_all: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::destroy_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::destroy_all: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::destroy_all: missing string tag op")
    })?;
    if tag != "destroy_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::destroy_all: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::destroy_all: invalid spec: {err}"))
    })
}

pub fn parse_become_saddled_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BecomeSaddledSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::become_saddled: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::become_saddled: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_BECOME_SADDLED_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::become_saddled: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::become_saddled: missing string tag op")
    })?;
    if tag != "become_saddled" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::become_saddled: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::become_saddled: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_flash_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticFlashV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.static.flash.v1: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.static.flash.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_ABILITY_STATIC_FLASH_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.static.flash.v1: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.static.flash.v1: missing string tag handler_id")
    })?;
    if tag != "ability.static.flash.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.static.flash.v1: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::ability.static.flash.v1: invalid spec: {err}"))
    })
}

pub fn parse_gain_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GainControlSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::gain_control: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::gain_control: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_GAIN_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::gain_control: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::gain_control: missing string tag op")
    })?;
    if tag != "gain_control" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::gain_control: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::gain_control: invalid spec: {err}"))
    })
}

pub fn parse_counter_unless_pay_458ca9f4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPay458ca9f4Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay__458ca9f4: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::counter_unless_pay__458ca9f4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_COUNTER_UNLESS_PAY_458CA9F4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay__458ca9f4: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::counter_unless_pay__458ca9f4: missing string tag op")
    })?;
    if tag != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay__458ca9f4: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::counter_unless_pay__458ca9f4: invalid spec: {err}"))
    })
}

pub fn parse_intrinsic_entry_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicEntryCounterSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::intrinsic_entry_counter: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::intrinsic_entry_counter: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::intrinsic_entry_counter: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "runtime.provenance.template_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::intrinsic_entry_counter: missing string tag runtime.provenance.template_id")
    })?;
    if tag != "intrinsic_entry_counter" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::intrinsic_entry_counter: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::intrinsic_entry_counter: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_459d7385_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1459d7385Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1__459d7385: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::activation.catalog.pinned.v1__459d7385: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_ACTIVATION_CATALOG_PINNED_V1_459D7385_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1__459d7385: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::activation.catalog.pinned.v1__459d7385: missing string tag handler_id")
    })?;
    if tag != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1__459d7385: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::activation.catalog.pinned.v1__459d7385: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_45a40b4c_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV145a40b4cSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1__45a40b4c: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::activation.catalog.pinned.v1__45a40b4c: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_ACTIVATION_CATALOG_PINNED_V1_45A40B4C_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1__45a40b4c: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::activation.catalog.pinned.v1__45a40b4c: missing string tag handler_id")
    })?;
    if tag != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::activation.catalog.pinned.v1__45a40b4c: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::activation.catalog.pinned.v1__45a40b4c: invalid spec: {err}"))
    })
}

pub fn parse_fixed_impulse_access_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedImpulseAccessSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::fixed_impulse_access: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::fixed_impulse_access: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_FIXED_IMPULSE_ACCESS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::fixed_impulse_access: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::fixed_impulse_access: missing string tag op")
    })?;
    if tag != "fixed_impulse_access" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::fixed_impulse_access: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::fixed_impulse_access: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::damage: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::damage: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::damage: missing string tag op")
    })?;
    if tag != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::damage: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::damage: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_45b34d33_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV145b34d33Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45b34d33: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__45b34d33: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_PRINTED_KEYWORD_LIST_V1_45B34D33_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45b34d33: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "runtime.provenance.template_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__45b34d33: missing string tag runtime.provenance.template_id")
    })?;
    if tag != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45b34d33: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::printed-keyword-list-v1__45b34d33: invalid spec: {err}"))
    })
}

pub fn parse_proliferate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProliferateSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::proliferate: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::proliferate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_PROLIFERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::proliferate: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::proliferate: missing string tag op")
    })?;
    if tag != "proliferate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::proliferate: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::proliferate: invalid spec: {err}"))
    })
}

pub fn parse_reveal_controller_library_top_for_placement_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealControllerLibraryTopForPlacementSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::reveal_controller_library_top_for_placement: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::reveal_controller_library_top_for_placement: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_REVEAL_CONTROLLER_LIBRARY_TOP_FOR_PLACEMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::reveal_controller_library_top_for_placement: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::reveal_controller_library_top_for_placement: missing string tag op")
    })?;
    if tag != "reveal_controller_library_top_for_placement" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::reveal_controller_library_top_for_placement: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::reveal_controller_library_top_for_placement: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_45bf09bb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV145bf09bbSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1__45bf09bb: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1__45bf09bb: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_45BF09BB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1__45bf09bb: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "handler_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1__45bf09bb: missing string tag handler_id")
    })?;
    if tag != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1__45bf09bb: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::ability.activated.mana.fixed-output.v1__45bf09bb: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_45c48bd8_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn45c48bd8Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45c48bd8: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45c48bd8: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_45C48BD8_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45c48bd8: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45c48bd8: missing string tag op")
    })?;
    if tag != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45c48bd8: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45c48bd8: invalid spec: {err}"))
    })
}

pub fn parse_tap_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::tap_targets: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::tap_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_TAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::tap_targets: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::tap_targets: missing string tag op")
    })?;
    if tag != "tap_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::tap_targets: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::tap_targets: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_45ca8431_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn45ca8431Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45ca8431: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45ca8431: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_45CA8431_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45ca8431: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45ca8431: missing string tag op")
    })?;
    if tag != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45ca8431: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::apply_source_characteristics_until_end_of_turn__45ca8431: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::destroy: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::destroy: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::destroy: missing string tag op")
    })?;
    if tag != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::destroy: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::destroy: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::place_counters: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::place_counters: missing string tag op")
    })?;
    if tag != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::place_counters: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_exploit_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExploitSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::exploit: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::exploit: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_EXPLOIT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::exploit: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::exploit: missing string tag op")
    })?;
    if tag != "exploit" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::exploit: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::exploit: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::life: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::life: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::life: missing string tag op")
    })?;
    if tag != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::life: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::life: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_45ef5ea9_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV145ef5ea9Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45ef5ea9: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__45ef5ea9: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_PRINTED_KEYWORD_LIST_V1_45EF5EA9_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45ef5ea9: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "runtime.provenance.template_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__45ef5ea9: missing string tag runtime.provenance.template_id")
    })?;
    if tag != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45ef5ea9: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::printed-keyword-list-v1__45ef5ea9: invalid spec: {err}"))
    })
}

pub fn parse_counter_unless_pay_45f159dc_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPay45f159dcSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay__45f159dc: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::counter_unless_pay__45f159dc: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_COUNTER_UNLESS_PAY_45F159DC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay__45f159dc: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::counter_unless_pay__45f159dc: missing string tag op")
    })?;
    if tag != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::counter_unless_pay__45f159dc: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::counter_unless_pay__45f159dc: invalid spec: {err}"))
    })
}

pub fn parse_create_damage_redirection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateDamageRedirectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::create_damage_redirection: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::create_damage_redirection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_CREATE_DAMAGE_REDIRECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::create_damage_redirection: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::create_damage_redirection: missing string tag op")
    })?;
    if tag != "create_damage_redirection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::create_damage_redirection: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::create_damage_redirection: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_45f88a6a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV145f88a6aSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45f88a6a: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__45f88a6a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_PRINTED_KEYWORD_LIST_V1_45F88A6A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45f88a6a: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "runtime.provenance.template_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__45f88a6a: missing string tag runtime.provenance.template_id")
    })?;
    if tag != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__45f88a6a: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::printed-keyword-list-v1__45f88a6a: invalid spec: {err}"))
    })
}

pub fn parse_p2_b5_45_joo_dee_one_of_many_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B545JooDeeOneOfManySpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::p2_b5_45_joo_dee_one_of_many: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::p2_b5_45_joo_dee_one_of_many: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_P2_B5_45_JOO_DEE_ONE_OF_MANY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::p2_b5_45_joo_dee_one_of_many: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::p2_b5_45_joo_dee_one_of_many: missing string tag op")
    })?;
    if tag != "p2_b5_45_joo_dee_one_of_many" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::p2_b5_45_joo_dee_one_of_many: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::p2_b5_45_joo_dee_one_of_many: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_461c0c37_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1461c0c37Spec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__461c0c37: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__461c0c37: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_PRINTED_KEYWORD_LIST_V1_461C0C37_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__461c0c37: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "runtime.provenance.template_id").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::printed-keyword-list-v1__461c0c37: missing string tag runtime.provenance.template_id")
    })?;
    if tag != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::printed-keyword-list-v1__461c0c37: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::printed-keyword-list-v1__461c0c37: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_if_public_condition: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::apply_if_public_condition: missing string tag op")
    })?;
    if tag != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::apply_if_public_condition: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modify_all_matching_permanents_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::modify_all_matching_permanents_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modify_all_matching_permanents_until_end_of_turn: unexpected key set"
        )));
    }
    let tag = extract_tag(node, "op").ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_41::modify_all_matching_permanents_until_end_of_turn: missing string tag op")
    })?;
    if tag != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::modify_all_matching_permanents_until_end_of_turn: unexpected tag {tag}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_41::modify_all_matching_permanents_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn dispatch_w8_bulk_2_9_41(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2941Spec>> {
    if schema_version < MIN_W8_BULK_2_9_41_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_41::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_41_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "modification.cast-cost.self-public.v1" => Some(W8Bulk2941Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, node)?)),
        "choose_target_player_graveyard_exile" => Some(W8Bulk2941Spec::ChooseTargetPlayerGraveyardExile(parse_choose_target_player_graveyard_exile_spec(schema_version, node)?)),
        "draw" => Some(W8Bulk2941Spec::Draw(parse_draw_spec(schema_version, node)?)),
        "counter_unless_pay" => Some(W8Bulk2941Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, node)?)),
        "offer_optional_mana_payment" => Some(W8Bulk2941Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1" => Some(W8Bulk2941Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, node)?)),
        "apply_source_characteristics_until_end_of_turn" => Some(W8Bulk2941Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?)),
        "ability.trigger.battle_cry.v1" => Some(W8Bulk2941Spec::AbilityTriggerBattleCryV1(parse_ability_trigger_battle_cry_v1_spec(schema_version, node)?)),
        "creature_power_damage" => Some(W8Bulk2941Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, node)?)),
        "printed-keyword-list-v1" => Some(W8Bulk2941Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?)),
        "p2_b3_14_gandalf_reveal_copy" => Some(W8Bulk2941Spec::P2B314GandalfRevealCopy(parse_p2_b3_14_gandalf_reveal_copy_spec(schema_version, node)?)),
        "continuous.ability.fixed-query-keyword-grant.v1" => Some(W8Bulk2941Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, node)?)),
        "place_player_counters" => Some(W8Bulk2941Spec::PlacePlayerCounters(parse_place_player_counters_spec(schema_version, node)?)),
        "ability.activated.mana.spend-rule.v4" => Some(W8Bulk2941Spec::AbilityActivatedManaSpendRuleV4(parse_ability_activated_mana_spend_rule_v4_spec(schema_version, node)?)),
        "modify_pt_per_blocker_beyond_first_eot" => Some(W8Bulk2941Spec::ModifyPtPerBlockerBeyondFirstEot(parse_modify_pt_per_blocker_beyond_first_eot_spec(schema_version, node)?)),
        "ability.activated.mana.fixed-output.v1" => Some(W8Bulk2941Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?)),
        "destroy_all" => Some(W8Bulk2941Spec::DestroyAll(parse_destroy_all_spec(schema_version, node)?)),
        "become_saddled" => Some(W8Bulk2941Spec::BecomeSaddled(parse_become_saddled_spec(schema_version, node)?)),
        "ability.static.flash.v1" => Some(W8Bulk2941Spec::AbilityStaticFlashV1(parse_ability_static_flash_v1_spec(schema_version, node)?)),
        "gain_control" => Some(W8Bulk2941Spec::GainControl(parse_gain_control_spec(schema_version, node)?)),
        "counter_unless_pay__458ca9f4" => Some(W8Bulk2941Spec::CounterUnlessPay458ca9f4(parse_counter_unless_pay_458ca9f4_spec(schema_version, node)?)),
        "intrinsic_entry_counter" => Some(W8Bulk2941Spec::IntrinsicEntryCounter(parse_intrinsic_entry_counter_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1__459d7385" => Some(W8Bulk2941Spec::ActivationCatalogPinnedV1459d7385(parse_activation_catalog_pinned_v1_459d7385_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1__45a40b4c" => Some(W8Bulk2941Spec::ActivationCatalogPinnedV145a40b4c(parse_activation_catalog_pinned_v1_45a40b4c_spec(schema_version, node)?)),
        "fixed_impulse_access" => Some(W8Bulk2941Spec::FixedImpulseAccess(parse_fixed_impulse_access_spec(schema_version, node)?)),
        "damage" => Some(W8Bulk2941Spec::Damage(parse_damage_spec(schema_version, node)?)),
        "printed-keyword-list-v1__45b34d33" => Some(W8Bulk2941Spec::PrintedKeywordListV145b34d33(parse_printed_keyword_list_v1_45b34d33_spec(schema_version, node)?)),
        "proliferate" => Some(W8Bulk2941Spec::Proliferate(parse_proliferate_spec(schema_version, node)?)),
        "reveal_controller_library_top_for_placement" => Some(W8Bulk2941Spec::RevealControllerLibraryTopForPlacement(parse_reveal_controller_library_top_for_placement_spec(schema_version, node)?)),
        "ability.activated.mana.fixed-output.v1__45bf09bb" => Some(W8Bulk2941Spec::AbilityActivatedManaFixedOutputV145bf09bb(parse_ability_activated_mana_fixed_output_v1_45bf09bb_spec(schema_version, node)?)),
        "apply_source_characteristics_until_end_of_turn__45c48bd8" => Some(W8Bulk2941Spec::ApplySourceCharacteristicsUntilEndOfTurn45c48bd8(parse_apply_source_characteristics_until_end_of_turn_45c48bd8_spec(schema_version, node)?)),
        "tap_targets" => Some(W8Bulk2941Spec::TapTargets(parse_tap_targets_spec(schema_version, node)?)),
        "apply_source_characteristics_until_end_of_turn__45ca8431" => Some(W8Bulk2941Spec::ApplySourceCharacteristicsUntilEndOfTurn45ca8431(parse_apply_source_characteristics_until_end_of_turn_45ca8431_spec(schema_version, node)?)),
        "destroy" => Some(W8Bulk2941Spec::Destroy(parse_destroy_spec(schema_version, node)?)),
        "place_counters" => Some(W8Bulk2941Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?)),
        "exploit" => Some(W8Bulk2941Spec::Exploit(parse_exploit_spec(schema_version, node)?)),
        "life" => Some(W8Bulk2941Spec::Life(parse_life_spec(schema_version, node)?)),
        "printed-keyword-list-v1__45ef5ea9" => Some(W8Bulk2941Spec::PrintedKeywordListV145ef5ea9(parse_printed_keyword_list_v1_45ef5ea9_spec(schema_version, node)?)),
        "counter_unless_pay__45f159dc" => Some(W8Bulk2941Spec::CounterUnlessPay45f159dc(parse_counter_unless_pay_45f159dc_spec(schema_version, node)?)),
        "create_damage_redirection" => Some(W8Bulk2941Spec::CreateDamageRedirection(parse_create_damage_redirection_spec(schema_version, node)?)),
        "printed-keyword-list-v1__45f88a6a" => Some(W8Bulk2941Spec::PrintedKeywordListV145f88a6a(parse_printed_keyword_list_v1_45f88a6a_spec(schema_version, node)?)),
        "p2_b5_45_joo_dee_one_of_many" => Some(W8Bulk2941Spec::P2B545JooDeeOneOfMany(parse_p2_b5_45_joo_dee_one_of_many_spec(schema_version, node)?)),
        "printed-keyword-list-v1__461c0c37" => Some(W8Bulk2941Spec::PrintedKeywordListV1461c0c37(parse_printed_keyword_list_v1_461c0c37_spec(schema_version, node)?)),
        "apply_if_public_condition" => Some(W8Bulk2941Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?)),
        "modify_all_matching_permanents_until_end_of_turn" => Some(W8Bulk2941Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, node)?)),
        _ => None,
    };
    Ok(parsed)
}

// ---------------------------------------------------------------------------
// Unit Tests (real corpus payloads, 10 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid sample json")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"counter_name\": null, \"kind\": \"life_difference\", \"maximum\": null, \"minimum\": null, \"queries\": [], \"require_all\": false, \"schema_version\": 2, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 1}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        let s01 = parse_modification_cast_cost_self_public_v1_spec(6, &n01).expect("modification.cast-cost.self-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "modification.cast-cost.self-public.v1", &n01).expect("dispatch"), Some(W8Bulk2941Spec::ModificationCastCostSelfPublicV1(ref d)) if d == &s01));
        let n02 = sample_payload("{\"op\": \"choose_target_player_graveyard_exile\", \"player\": \"$target.0\", \"selection\": {\"kind\": \"one_owned_graveyard_card\", \"schema_version\": 1}}");
        let s02 = parse_choose_target_player_graveyard_exile_spec(6, &n02).expect("choose_target_player_graveyard_exile");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "choose_target_player_graveyard_exile", &n02).expect("dispatch"), Some(W8Bulk2941Spec::ChooseTargetPlayerGraveyardExile(ref d)) if d == &s02));
        let n03 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s03 = parse_draw_spec(6, &n03).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "draw", &n03).expect("dispatch"), Some(W8Bulk2941Spec::Draw(ref d)) if d == &s03));
        let n04 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_basic_land_types\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"counter_unless_pay\", \"player\": \"$target.current_controller.0\", \"schema_version\": 3, \"stack\": \"$target.0\"}");
        let s04 = parse_counter_unless_pay_spec(6, &n04).expect("counter_unless_pay");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "counter_unless_pay", &n04).expect("dispatch"), Some(W8Bulk2941Spec::CounterUnlessPay(ref d)) if d == &s04));
        let n05 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"effects\": [{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, {\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}");
        let s05 = parse_offer_optional_mana_payment_spec(6, &n05).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "offer_optional_mana_payment", &n05).expect("dispatch"), Some(W8Bulk2941Spec::OfferOptionalManaPayment(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {3}\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s06 = parse_activation_catalog_pinned_v1_spec(6, &n06).expect("activation.catalog.pinned.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "activation.catalog.pinned.v1", &n06).expect("dispatch"), Some(W8Bulk2941Spec::ActivationCatalogPinnedV1(ref d)) if d == &s06));
        let n07 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": {\"kind\": \"source_attachment\", \"relation\": \"equipped_object\", \"required_card_type\": \"permanent\", \"schema_version\": 2}, \"keywords\": [\"Hexproof\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s07 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n07).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "apply_source_characteristics_until_end_of_turn", &n07).expect("dispatch"), Some(W8Bulk2941Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s07));
        let n08 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"combat_keyword_trigger\", \"value\": {\"amount\": 1, \"kind\": \"battle_cry\", \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.battle_cry.v1\", \"schema_version\": 1}");
        let s08 = parse_ability_trigger_battle_cry_v1_spec(6, &n08).expect("ability.trigger.battle_cry.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "ability.trigger.battle_cry.v1", &n08).expect("dispatch"), Some(W8Bulk2941Spec::AbilityTriggerBattleCryV1(ref d)) if d == &s08));
        let n09 = sample_payload("{\"kind\": \"bite\", \"op\": \"creature_power_damage\", \"power_multiplier\": 2, \"schema_version\": 2, \"source\": \"$target.0\", \"source_lki\": null, \"target\": \"$target.1\", \"target_must_be_creature\": true}");
        let s09 = parse_creature_power_damage_spec(6, &n09).expect("creature_power_damage");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "creature_power_damage", &n09).expect("dispatch"), Some(W8Bulk2941Spec::CreaturePowerDamage(ref d)) if d == &s09));
        let n10 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sheltering Ancient \u{2014} Trample\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"a8a276d9f08b8c0d2fb3b3f1a4060ee5a45ac034e1aeff9386e6e7bbf04d6ee5\", \"source_oracle_hash\": \"6709457ea2d503877b0fa11d9499c263b06bcf6ea51e364ba9a4a45289d2c238\", \"source_rulings_hash\": \"76108f0dcfb4e52a7cc6a986681461e7bcb8942311686a10c4eeb960fa386147\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"4554ce06-4992-4689-8a40-558a1545b968:static:front:n1\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s10 = parse_printed_keyword_list_v1_spec(6, &n10).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "printed-keyword-list-v1", &n10).expect("dispatch"), Some(W8Bulk2941Spec::PrintedKeywordListV1(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"controller\": \"$controller\", \"op\": \"p2_b3_14_gandalf_reveal_copy\", \"p2_b3_14_version\": 1}");
        let s11 = parse_p2_b3_14_gandalf_reveal_copy_spec(6, &n11).expect("p2_b3_14_gandalf_reveal_copy");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "p2_b3_14_gandalf_reveal_copy", &n11).expect("dispatch"), Some(W8Bulk2941Spec::P2B314GandalfRevealCopy(ref d)) if d == &s11));
        let n12 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [\"mount\", \"vehicle\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Haste\"]}, \"schema_version\": 1}");
        let s12 = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &n12).expect("continuous.ability.fixed-query-keyword-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "continuous.ability.fixed-query-keyword-grant.v1", &n12).expect("dispatch"), Some(W8Bulk2941Spec::ContinuousAbilityFixedQueryKeywordGrantV1(ref d)) if d == &s12));
        let n13 = sample_payload("{\"amount\": 1, \"counter\": \"poison\", \"op\": \"place_player_counters\", \"source\": \"$source\", \"subjects\": \"target\", \"target\": \"$context.defending_player\"}");
        let s13 = parse_place_player_counters_spec(6, &n13).expect("place_player_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "place_player_counters", &n13).expect("dispatch"), Some(W8Bulk2941Spec::PlacePlayerCounters(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add two mana in any combination of colors. Spend this mana only to cast spells from exile.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 2}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 1}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 2, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 2, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 2, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 2, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add two mana in any combination of colors. Spend this mana only to cast spells from exile.\", \"sacrifice_source\": false, \"spend_restriction\": \"mana-spend-rule-v2|cast_from_exile\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.spend-rule.v4\", \"schema_version\": 4}");
        let s14 = parse_ability_activated_mana_spend_rule_v4_spec(6, &n14).expect("ability.activated.mana.spend-rule.v4");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "ability.activated.mana.spend-rule.v4", &n14).expect("dispatch"), Some(W8Bulk2941Spec::AbilityActivatedManaSpendRuleV4(ref d)) if d == &s14));
        let n15 = sample_payload("{\"blocked_shrink_beyond_first\": {\"duration\": \"until_end_of_turn\", \"power_delta\": -1, \"toughness_delta\": -1}, \"blocked_shrink_beyond_first_version\": 1, \"op\": \"modify_pt_per_blocker_beyond_first_eot\"}");
        let s15 = parse_modify_pt_per_blocker_beyond_first_eot_spec(6, &n15).expect("modify_pt_per_blocker_beyond_first_eot");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "modify_pt_per_blocker_beyond_first_eot", &n15).expect("dispatch"), Some(W8Bulk2941Spec::ModifyPtPerBlockerBeyondFirstEot(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability\": {\"ability_id\": \"ab5\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {G}.\", \"life_payment\": 0, \"line_index\": 4, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {G}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s16 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n16).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "ability.activated.mana.fixed-output.v1", &n16).expect("dispatch"), Some(W8Bulk2941Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s16));
        let n17 = sample_payload("{\"op\": \"destroy_all\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"mana_value_filter\": {\"comparison\": \"at_most\", \"schema_version\": 1, \"value\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}}, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}");
        let s17 = parse_destroy_all_spec(6, &n17).expect("destroy_all");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "destroy_all", &n17).expect("dispatch"), Some(W8Bulk2941Spec::DestroyAll(ref d)) if d == &s17));
        let n18 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"become_saddled\"}");
        let s18 = parse_become_saddled_spec(6, &n18).expect("become_saddled");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "become_saddled", &n18).expect("dispatch"), Some(W8Bulk2941Spec::BecomeSaddled(ref d)) if d == &s18));
        let n19 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s19 = parse_ability_static_flash_v1_spec(6, &n19).expect("ability.static.flash.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "ability.static.flash.v1", &n19).expect("dispatch"), Some(W8Bulk2941Spec::AbilityStaticFlashV1(ref d)) if d == &s19));
        let n20 = sample_payload("{\"controller\": \"$controller\", \"op\": \"gain_control\", \"stack\": \"$target.0\", \"stack_spell_control\": 1}");
        let s20 = parse_gain_control_spec(6, &n20).expect("gain_control");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "gain_control", &n20).expect("dispatch"), Some(W8Bulk2941Spec::GainControl(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"counter_unless_pay\", \"schema_version\": 6, \"stack\": \"$context.stack\"}");
        let s21 = parse_counter_unless_pay_458ca9f4_spec(6, &n21).expect("counter_unless_pay__458ca9f4");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "counter_unless_pay__458ca9f4", &n21).expect("dispatch"), Some(W8Bulk2941Spec::CounterUnlessPay458ca9f4(ref d)) if d == &s21));
        let n22 = sample_payload("{\"ability_id\": \"static:front:intrinsic-entry-lore\", \"active_zones\": [\"all\"], \"capability_dependencies\": [\"counter.producer.saga_lore\", \"state_based.saga_final_chapter\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Book of Mazarbul \u{2014} intrinsic lore entry counters\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_card_form_rule\", \"intrinsic_entry_counter\", \"saga_entry_counter\"], \"destination\": null, \"event_condition\": {\"card_form_rule\": {\"amount\": 1, \"counter_name\": \"lore\", \"kind\": \"intrinsic_entry_counter\", \"required_type\": \"saga\", \"rule_id\": \"714.3a\"}}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"card-form-rule-compiler-v3\", \"capability_closure_fingerprint\": \"b9a56f1b75d27b9a33c7f0092923ec9f21823f1f0689674a96a7983965e4d353\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_form_descriptor\": {\"amount\": 1, \"counter_name\": \"lore\", \"kind\": \"intrinsic_entry_counter\", \"required_type\": \"saga\", \"rule_id\": \"714.3a\"}, \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"source_kind\": \"type_line\", \"source_oracle_hash\": \"eb2184525169bf03ee25c6661200adaeac4f132de39810a126a8ad2ad4b099c0\", \"source_rulings_hash\": \"bc70f6a395148442f214042c60638a3b4b10abb63e589ce69d76a87292c1d1ae\", \"source_span\": {\"end\": 18, \"line\": 1, \"start\": 0}, \"template_id\": \"intrinsic_entry_counter\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"card_form_rule:intrinsic_entry_counter\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"4598c221-b111-4bde-b4dc-673186c4efe6:static:front:intrinsic-entry-lore\", \"source_span\": {\"end\": 18, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"intrinsic_entry\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"b9a56f1b75d27b9a33c7f0092923ec9f21823f1f0689674a96a7983965e4d353\", \"profile\": \"commander_review\", \"reachable\": [\"counter.placement.quantity_replacement\", \"counter.producer.saga_lore\", \"state_based.saga_final_chapter\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"counter.producer.saga_lore\", \"state_based.saga_final_chapter\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s22 = parse_intrinsic_entry_counter_spec(6, &n22).expect("intrinsic_entry_counter");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "intrinsic_entry_counter", &n22).expect("dispatch"), Some(W8Bulk2941Spec::IntrinsicEntryCounter(ref d)) if d == &s22));
        let n23 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {2} ({2}: Attach to target creature you control. Equip only as a sorcery.)\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s23 = parse_activation_catalog_pinned_v1_459d7385_spec(6, &n23).expect("activation.catalog.pinned.v1__459d7385");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "activation.catalog.pinned.v1__459d7385", &n23).expect("dispatch"), Some(W8Bulk2941Spec::ActivationCatalogPinnedV1459d7385(ref d)) if d == &s23));
        let n24 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"45a40b4c-1d37-4d87-adf1-abf0ea4c86b4:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}, {T}, Sacrifice this artifact\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Choose one \u{2014}\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}, {T}, Sacrifice this artifact: Choose one \u{2014}\", \"sacrifice_source\": true, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"delta\": 2, \"op\": \"life\", \"player\": \"$controller\"}], \"groups\": [], \"mechanics\": [\"cr-119-life\"]}, \"mode_2\": {\"effects\": [{\"amount\": 2, \"duration\": \"until_end_of_turn\", \"mode\": \"amount\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$target.0\"}], \"groups\": [{\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}], \"mechanics\": [\"cr-615-prevention-effects\", \"cr-115-targets\"]}}}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s24 = parse_activation_catalog_pinned_v1_45a40b4c_spec(6, &n24).expect("activation.catalog.pinned.v1__45a40b4c");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "activation.catalog.pinned.v1__45a40b4c", &n24).expect("dispatch"), Some(W8Bulk2941Spec::ActivationCatalogPinnedV145a40b4c(ref d)) if d == &s24));
        let n25 = sample_payload("{\"count\": 5, \"duration\": \"until_end_of_next_turn\", \"op\": \"fixed_impulse_access\", \"player\": \"$controller\"}");
        let s25 = parse_fixed_impulse_access_spec(6, &n25).expect("fixed_impulse_access");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "fixed_impulse_access", &n25).expect("dispatch"), Some(W8Bulk2941Spec::FixedImpulseAccess(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"amount\": {\"coefficient\": 2, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 2}, \"death_exile_scope\": \"target_incarnation\", \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s26 = parse_damage_spec(6, &n26).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "damage", &n26).expect("dispatch"), Some(W8Bulk2941Spec::Damage(ref d)) if d == &s26));
        let n27 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Merfolk Wayfinder \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"19ed2de06f0663359a525164ba16b16562111772e12f9f2aeb7b2e3c71296d24\", \"source_oracle_hash\": \"55f6993dc4969c44d3aecfe4358278a408ad7a517e522a88f16800b558649b18\", \"source_rulings_hash\": \"8a04c00f2befdbe56c250329edecbd4e49027335a78365631f3301fd21b0eaff\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"45b34d33-7d70-4308-8f07-bb044be891bb:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s27 = parse_printed_keyword_list_v1_45b34d33_spec(6, &n27).expect("printed-keyword-list-v1__45b34d33");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "printed-keyword-list-v1__45b34d33", &n27).expect("dispatch"), Some(W8Bulk2941Spec::PrintedKeywordListV145b34d33(ref d)) if d == &s27));
        let n28 = sample_payload("{\"op\": \"proliferate\", \"proliferate_phase_out_version\": 1}");
        let s28 = parse_proliferate_spec(6, &n28).expect("proliferate");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "proliferate", &n28).expect("dispatch"), Some(W8Bulk2941Spec::Proliferate(ref d)) if d == &s28));
        let n29 = sample_payload("{\"entry_optional\": false, \"fallback\": \"hand\", \"op\": \"reveal_controller_library_top_for_placement\", \"player\": \"$controller\", \"required_type\": \"land\", \"schema_version\": 2}");
        let s29 = parse_reveal_controller_library_top_for_placement_spec(6, &n29).expect("reveal_controller_library_top_for_placement");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "reveal_controller_library_top_for_placement", &n29).expect("dispatch"), Some(W8Bulk2941Spec::RevealControllerLibraryTopForPlacement(ref d)) if d == &s29));
        let n30 = sample_payload("{\"ability\": {\"ability_id\": \"ab5\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {U}.\", \"life_payment\": 0, \"line_index\": 4, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}], \"oracle_line\": \"{T}: Add {U}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s30 = parse_ability_activated_mana_fixed_output_v1_45bf09bb_spec(6, &n30).expect("ability.activated.mana.fixed-output.v1__45bf09bb");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "ability.activated.mana.fixed-output.v1__45bf09bb", &n30).expect("dispatch"), Some(W8Bulk2941Spec::AbilityActivatedManaFixedOutputV145bf09bb(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"cards\": \"$targets\", \"keywords\": [\"Vigilance\"], \"maximum_targets\": 1, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 2, \"schema_version\": 6, \"toughness\": 2, \"while_source_remains_tapped\": true}");
        let s31 = parse_apply_source_characteristics_until_end_of_turn_45c48bd8_spec(6, &n31).expect("apply_source_characteristics_until_end_of_turn__45c48bd8");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "apply_source_characteristics_until_end_of_turn__45c48bd8", &n31).expect("dispatch"), Some(W8Bulk2941Spec::ApplySourceCharacteristicsUntilEndOfTurn45c48bd8(ref d)) if d == &s31));
        let n32 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"tap_targets\", \"prohibit_next_untap\": true}");
        let s32 = parse_tap_targets_spec(6, &n32).expect("tap_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "tap_targets", &n32).expect("dispatch"), Some(W8Bulk2941Spec::TapTargets(ref d)) if d == &s32));
        let n33 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"permanent\", \"schema_version\": 2}, \"keywords\": [\"Defender\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s33 = parse_apply_source_characteristics_until_end_of_turn_45ca8431_spec(6, &n33).expect("apply_source_characteristics_until_end_of_turn__45ca8431");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "apply_source_characteristics_until_end_of_turn__45ca8431", &n33).expect("dispatch"), Some(W8Bulk2941Spec::ApplySourceCharacteristicsUntilEndOfTurn45ca8431(ref d)) if d == &s33));
        let n34 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s34 = parse_destroy_spec(6, &n34).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "destroy", &n34).expect("dispatch"), Some(W8Bulk2941Spec::Destroy(ref d)) if d == &s34));
        let n35 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s35 = parse_place_counters_spec(6, &n35).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "place_counters", &n35).expect("dispatch"), Some(W8Bulk2941Spec::PlaceCounters(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"op\": \"exploit\", \"player\": \"$controller\", \"source\": \"$source\"}");
        let s36 = parse_exploit_spec(6, &n36).expect("exploit");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "exploit", &n36).expect("dispatch"), Some(W8Bulk2941Spec::Exploit(ref d)) if d == &s36));
        let n37 = sample_payload("{\"delta\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": null, \"reduction\": \"sum_quantities\", \"schema_version\": 3, \"scope\": \"controller_zone\", \"terms\": [{\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"all_zones\"}, {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"all_zones\"}]}, \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s37 = parse_life_spec(6, &n37).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "life", &n37).expect("dispatch"), Some(W8Bulk2941Spec::Life(ref d)) if d == &s37));
        let n38 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Gravelighter \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"cad55098c39fbabcd206c574c3e4f23da325308db14426c5a985091baf887f6f\", \"source_oracle_hash\": \"b502ee3d228bcb2b3a519d80856b0166d079198014cd1f7f2f08ce1b6f36bbc0\", \"source_rulings_hash\": \"e6a0e1fa8483f334eb7db35a3ac53f273ee969a95c40a619d9d4a8e26d6b28fe\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"45ef5ea9-70a6-4999-8778-6a11cb97d28e:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s38 = parse_printed_keyword_list_v1_45ef5ea9_spec(6, &n38).expect("printed-keyword-list-v1__45ef5ea9");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "printed-keyword-list-v1__45ef5ea9", &n38).expect("dispatch"), Some(W8Bulk2941Spec::PrintedKeywordListV145ef5ea9(ref d)) if d == &s38));
        let n39 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"counter_unless_pay\", \"player\": \"$target.current_controller.0\", \"schema_version\": 2, \"stack\": \"$target.0\"}");
        let s39 = parse_counter_unless_pay_45f159dc_spec(6, &n39).expect("counter_unless_pay__45f159dc");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "counter_unless_pay__45f159dc", &n39).expect("dispatch"), Some(W8Bulk2941Spec::CounterUnlessPay45f159dc(ref d)) if d == &s39));
        let n40 = sample_payload("{\"destination\": \"$source\", \"maximum_damage\": 1, \"op\": \"create_damage_redirection\", \"source\": \"$source\", \"subject\": \"$target.0\"}");
        let s40 = parse_create_damage_redirection_spec(6, &n40).expect("create_damage_redirection");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "create_damage_redirection", &n40).expect("dispatch"), Some(W8Bulk2941Spec::CreateDamageRedirection(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.deathtouch\", \"damage.result.deathtouch\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Agent of the Fates \u{2014} Deathtouch\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"deathtouch\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f58449f5b40e1d0d3c0adfd94a4e27abcb4a92e0f0a0c8d2ba7e7488fc92b61d\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"f5df7b8c54ddcba80ca894f1dd8c8e4b7b19b31fc935260373ef815af3636832\", \"source_oracle_hash\": \"eb7a35ac89156516d368607b29e0427e3580bc0d6eb26b559d8fc80b375a21d2\", \"source_rulings_hash\": \"66b0cc45761800235c5a62b40f65af374c3d6ffc9766b5c63cd69433225c8dbb\", \"source_span\": {\"end\": 10, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"45f88a6a-ac8a-4a53-a96b-f09ca33c79ba:static:front:n1\", \"source_span\": {\"end\": 10, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f58449f5b40e1d0d3c0adfd94a4e27abcb4a92e0f0a0c8d2ba7e7488fc92b61d\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.participation.strike_steps\", \"damage.amount.positive\", \"damage.result.deathtouch\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.deathtouch\", \"damage.result.deathtouch\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s41 = parse_printed_keyword_list_v1_45f88a6a_spec(6, &n41).expect("printed-keyword-list-v1__45f88a6a");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "printed-keyword-list-v1__45f88a6a", &n41).expect("dispatch"), Some(W8Bulk2941Spec::PrintedKeywordListV145f88a6a(ref d)) if d == &s41));
        let n42 = sample_payload("{\"op\": \"p2_b5_45_joo_dee_one_of_many\", \"p2_b5_45_version\": 1, \"player\": \"$controller\"}");
        let s42 = parse_p2_b5_45_joo_dee_one_of_many_spec(6, &n42).expect("p2_b5_45_joo_dee_one_of_many");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "p2_b5_45_joo_dee_one_of_many", &n42).expect("dispatch"), Some(W8Bulk2941Spec::P2B545JooDeeOneOfMany(ref d)) if d == &s42));
        let n43 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sandsteppe War Riders \u{2014} Trample\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"60f7a7ae43e4e1dcee29694073a8b32a51eff1ac579e2b55f320c07125394683\", \"source_oracle_hash\": \"4a7092f98196453003288c0118ab926fccdaec017de3caa2493efda7f35740e3\", \"source_rulings_hash\": \"999eea4e12222b11bc4ef291f47da9fedce92ff6bcd9bd9be269604c6f6b49af\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"461c0c37-7213-4ece-91f7-934e6a1a8d64:static:front:n1\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s43 = parse_printed_keyword_list_v1_461c0c37_spec(6, &n43).expect("printed-keyword-list-v1__461c0c37");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "printed-keyword-list-v1__461c0c37", &n43).expect("dispatch"), Some(W8Bulk2941Spec::PrintedKeywordListV1461c0c37(ref d)) if d == &s43));
        let n44 = sample_payload("{\"entrant_power_branch_version\": 3, \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"target\": \"$target.0\"}");
        let s44 = parse_apply_if_public_condition_spec(6, &n44).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "apply_if_public_condition", &n44).expect("dispatch"), Some(W8Bulk2941Spec::ApplyIfPublicCondition(ref d)) if d == &s44));
        let n45 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 2, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 0}");
        let s45 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n45).expect("modify_all_matching_permanents_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_41(6, "modify_all_matching_permanents_until_end_of_turn", &n45).expect("dispatch"), Some(W8Bulk2941Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"counter_name\": null, \"kind\": \"life_difference\", \"maximum\": null, \"minimum\": null, \"queries\": [], \"require_all\": false, \"schema_version\": 2, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 1}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        assert!(parse_modification_cast_cost_self_public_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_41(5, "modification.cast-cost.self-public.v1", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_modification_cast_cost_self_public_v1_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("event");
        assert!(parse_modification_cast_cost_self_public_v1_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_modification_cast_cost_self_public_v1_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_41(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
