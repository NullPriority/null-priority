//! W8_HOOKLIST:
//! Additive Wave 9A-8 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 42)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `6` or `7`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_08_bulk_2_9_42.json`).
//!
//! Covered families (45 total):
//!  1. `place_counters__652f049d` (`PlaceCounters652f049dSpec`) - Untethered Express (652f049d-770e-4bd7-b65f-fe56e618366a)
//!  2. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) - Haldir, Lórien Lieutenant (653217b1-1e92-49a7-81d9-fc4d70d4f27f)
//!  3. `schedule_turn_skip` (`ScheduleTurnSkipSpec`) - Stonehorn Dignitary (65368569-68bf-4498-9979-d2935942ca49)
//!  4. `intrinsic-already-attacked-player-this-turn-v1` (`IntrinsicAlreadyAttackedPlayerThisTurnV1Spec`) - Port Razer (653e4b68-3184-4352-ac91-127f7e6d7c12)
//!  5. `place_counters__65410f7a` (`PlaceCounters65410f7aSpec`) - Blur of Blades (65410f7a-c749-4b23-ad61-8a7136efcad2)
//!  6. `self_zone_move` (`SelfZoneMoveSpec`) - Cabaretti Courtyard (65424bea-fd53-4f85-9757-0b91a6d40ba4)
//!  7. `create_compiled_emblem` (`CreateCompiledEmblemSpec`) - Ob Nixilis Reignited (65481ae1-54b2-44d2-91e1-20cd486386da)
//!  8. `damage_fixed_set__654db13d` (`DamageFixedSet654db13dSpec`) - Daredevil's Billy Club (654db13d-c7e4-4ee0-a87a-3635467f2f19)
//!  9. `apply_source_characteristics_until_end_of_turn__65681a2a` (`ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpec`) - Octavia, Living Thesis (65681a2a-8395-4390-845f-9be974994dcb)
//! 10. `counter_unless_pay` (`CounterUnlessPaySpec`) - Spiketail Drake (6568859d-b96d-4015-84da-1a8960752737)
//! 11. `etb_look_top_keep_one_mill_rest` (`EtbLookTopKeepOneMillRestSpec`) - Sage of Days (656fc672-efa5-484a-b5e8-eac262331439)
//! 12. `apply_source_characteristics_until_end_of_turn__65756e6d` (`ApplySourceCharacteristicsUntilEndOfTurn65756e6dSpec`) - Supernatural Stamina (65756e6d-9825-4ed6-91c4-79f1e3bd4ae5)
//! 13. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - Sunset Revelry (65779f3b-7fc5-4847-99d7-78f697d34c3d)
//! 14. `damage__6579bb00` (`Damage6579bb00Spec`) - Spellshock (6579bb00-3886-447b-a265-3e72e98bbe2c)
//! 15. `cast_paid_attack_graveyard_spell` (`CastPaidAttackGraveyardSpellSpec`) - Helmut Zemo, Mastermind (657c5473-f153-4dd2-94a0-d477cbc2451d)
//! 16. `fixed_self_counter_keyword_action` (`FixedSelfCounterKeywordActionSpec`) - Sinuous Vermin (658f5cfb-326d-4da9-a39b-2ecd393a1f54)
//! 17. `return_random_graveyard_cards` (`ReturnRandomGraveyardCardsSpec`) - Exalted Flamer of Tzeentch (6591a589-deb4-462f-a4f1-f6261f3433c3)
//! 18. `reanimate` (`ReanimateSpec`) - Altanak, the Thrice-Called (6591f243-f94c-4a83-bb16-1fb838d9eb14)
//! 19. `fixed_library_selection` (`FixedLibrarySelectionSpec`) - Meletis Astronomer (6593a7c1-fb48-4e53-8e6a-339ad2cc4489)
//! 20. `printed-flash-cast-permission-v1` (`PrintedFlashCastPermissionV1Spec`) - Anafenza, Unyielding Lineage (659bc01c-fa60-4d00-bdad-5bca1d2a978f)
//! 21. `damage__65ad90f5` (`Damage65ad90f5Spec`) - Guerrilla Tactics (65ad90f5-4dae-494b-83fb-8052e77e0b12)
//! 22. `counter_stack_target` (`CounterStackTargetSpec`) - Jetting Glasskite (65b61373-835a-4b22-90d1-d019446e98f7)
//! 23. `apply_source_characteristics_until_end_of_turn__65b7a7ca` (`ApplySourceCharacteristicsUntilEndOfTurn65b7a7caSpec`) - Osai Vultures (65b7a7ca-0e39-4612-9bcd-743bf903544a)
//! 24. `incubate` (`IncubateSpec`) - Compleated Huntmaster (65b8bb9b-91f9-44e2-aa6e-e82e3760a4d9)
//! 25. `etb_each_may_discard_search_basic` (`EtbEachMayDiscardSearchBasicSpec`) - Borderland Explorer (65bc4f8a-3226-4648-862b-3f62736ff1ae)
//! 26. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Mantle of Leadership (65c0d59b-3a94-49af-94cd-2ab4820a51f3)
//! 27. `increment_each_counter_kind_on_target` (`IncrementEachCounterKindOnTargetSpec`) - Maulfist Revolutionary (65d41af0-978e-4071-9f64-0e3b5826763a)
//! 28. `create_token` (`CreateTokenSpec`) - Pia Nalaar, Consul of Revival (65d4ebdb-8757-4e5e-9411-d78597e20d57)
//! 29. `attached-instead-fixed-stats-v1` (`AttachedInsteadFixedStatsV1Spec`) - Mind Carver (65d6eae4-4318-4dbe-af7a-9f57bb587605)
//! 30. `self-spell-creature-type-count-discount-v1` (`SelfSpellCreatureTypeCountDiscountV1Spec`) - Valiant Changeling (65d9b8b6-5215-4037-8e50-e0ca80c5dc9e)
//! 31. `paid-entry-copy-cost-v1` (`PaidEntryCopyCostV1Spec`) - Sicarian Infiltrator (65db1ec4-70b9-45f9-a2c2-01f6c8e8fd89)
//! 32. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) - Peel from Reality (65dc05d0-f885-4fe5-9a23-d6b75185c179)
//! 33. `fixed-hand-historic-cycling-grant-v1` (`FixedHandHistoricCyclingGrantV1Spec`) - Jo Grant (65ea3638-1766-4096-88a8-662a0d6faf0c)
//! 34. `choose_fixed_attacking_token_destinations` (`ChooseFixedAttackingTokenDestinationsSpec`) - Soaring Lightbringer (65ea7eb1-751b-4ecd-83cb-e9b6015ec194)
//! 35. `lose_life` (`LoseLifeSpec`) - Liability (65f1bebb-6441-4189-b6de-993ec9d24a59)
//! 36. `return_graveyard_targets_to_owner_hand` (`ReturnGraveyardTargetsToOwnerHandSpec`) - Restless Dreams (65f1dd09-0640-47f8-8bfd-7aceaa5646a6)
//! 37. `create_token_then_counters` (`CreateTokenThenCountersSpec`) - Primo, the Unbounded (65fb0e20-61f8-4c61-bc08-7f6f718ee9ee)
//! 38. `draw` (`DrawSpec`) - Twinblade Assassins (66093486-c9c3-42c5-97d1-ec0fe54f65b0)
//! 39. `intrinsic-tapped-entry-color-composition-v1` (`IntrinsicTappedEntryColorCompositionV1Spec`) - Valgavoth's Lair (660d44a2-391a-416c-b46c-ddcc3739f527)
//! 40. `damage_fixed_set__660ef596` (`DamageFixedSet660ef596Spec`) - Char-Dog (660ef596-8a2d-4c66-a9d5-264401980244)
//! 41. `return_linked_exiled_objects` (`ReturnLinkedExiledObjectsSpec`) - The Darkness Crystal (660f370a-b25b-4ea5-b765-7abf96899c1c)
//! 42. `offer_optional_effect` (`OfferOptionalEffectSpec`) - Turntimber Basilisk (661a99ef-8d5b-4aac-98f6-52b17a8ecf52)
//! 43. `apply_source_characteristics_until_end_of_turn__661b2159` (`ApplySourceCharacteristicsUntilEndOfTurn661b2159Spec`) - Dream Trawler (661b2159-4040-4a44-b182-46085416ebd9)
//! 44. `resolve_stack_counter_name_scan` (`ResolveStackCounterNameScanSpec`) - Tibalt's Trickery (6623cb85-fb1e-4561-8b21-0977c25096c2)
//! 45. `copy_stack_item` (`CopyStackItemSpec`) - Double Vision (6629a48b-be9a-4636-8add-69d096a1ca7e)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_42;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_42_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_42::dispatch_w8_bulk_2_9_42`
//!      (or directly to `super::w8_bulk_2_9_42::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_42_SCHEMA_VERSION: u16 = 6;

const K01_PLACE_COUNTERS_652F049D_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K02_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["keywords", "op", "power", "predicate", "toughness"];
const K03_SCHEDULE_TURN_SKIP_EXACT_KEYS: &[&str] = &["op", "player", "spec"];
const K04_INTRINSIC_ALREADY_ATTACKED_PLAYER_THIS_TURN_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K05_PLACE_COUNTERS_65410F7A_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K06_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "fixed_source_sacrifice_version", "op", "origin", "source_form", "source_sacrifice_reflexive_search", "tapped"];
const K07_CREATE_COMPILED_EMBLEM_EXACT_KEYS: &[&str] = &["controller", "emblem", "op", "opponent_draw_loss_emblem_version"];
const K08_DAMAGE_FIXED_SET_654DB13D_EXACT_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_65681A2A_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K10_COUNTER_UNLESS_PAY_EXACT_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const K11_ETB_LOOK_TOP_KEEP_ONE_MILL_REST_EXACT_KEYS: &[&str] = &["etb_look_top_keep_one_mill_rest", "etb_look_top_keep_one_mill_rest_version", "op"];
const K12_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_65756E6D_EXACT_KEYS: &[&str] = &["ability_fragments", "card", "op", "power", "schema_version", "toughness"];
const K13_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "player", "prefix_mechanic_ids"];
const K14_DAMAGE_6579BB00_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K15_CAST_PAID_ATTACK_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owner_relation", "paid_relative_cast_counter_version", "player"];
const K16_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K17_RETURN_RANDOM_GRAVEYARD_CARDS_EXACT_KEYS: &[&str] = &["actor", "count", "op", "selection"];
const K18_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K19_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const K20_PRINTED_FLASH_CAST_PERMISSION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K21_DAMAGE_65AD90F5_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K22_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_65B7A7CA_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K24_INCUBATE_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "repetitions", "schema_version", "source"];
const K25_ETB_EACH_MAY_DISCARD_SEARCH_BASIC_EXACT_KEYS: &[&str] = &["etb_each_may_discard_search_basic", "etb_each_may_discard_search_basic_version", "op"];
const K26_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K27_INCREMENT_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];
const K28_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K29_ATTACHED_INSTEAD_FIXED_STATS_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K30_SELF_SPELL_CREATURE_TYPE_COUNT_DISCOUNT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K31_PAID_ENTRY_COPY_COST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K32_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op", "target_roles"];
const K33_FIXED_HAND_HISTORIC_CYCLING_GRANT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K34_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_EXACT_KEYS: &[&str] = &["characteristics", "declared_defender_token", "name", "op", "opponent_scope", "player", "quantity", "tapped", "token_entry_version"];
const K35_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K36_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K37_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "schema_version", "source", "token", "token_mechanics"];
const K38_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K39_INTRINSIC_TAPPED_ENTRY_COLOR_COMPOSITION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K40_DAMAGE_FIXED_SET_660EF596_EXACT_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const K41_RETURN_LINKED_EXILED_OBJECTS_EXACT_KEYS: &[&str] = &["ability_pair", "linked_death_exile_return_v1", "op", "target"];
const K42_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K43_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_661B2159_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K44_RESOLVE_STACK_COUNTER_NAME_SCAN_EXACT_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K45_COPY_STACK_ITEM_EXACT_KEYS: &[&str] = &["copy_source", "op", "stack"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters652f049dSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPower {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: String,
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecToughness {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub keywords: Vec<String>,
    pub op: String,
    pub power: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPower,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate,
    pub toughness: ModifyAllMatchingPermanentsUntilEndOfTurnSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnSkipSpecSpec {
    pub boundary: String,
    pub count: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnSkipSpec {
    pub op: String,
    pub player: String,
    pub spec: ScheduleTurnSkipSpecSpec,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicAlreadyAttackedPlayerThisTurnV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicAlreadyAttackedPlayerThisTurnV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicAlreadyAttackedPlayerThisTurnV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicAlreadyAttackedPlayerThisTurnV1SpecTrustClosure {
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
pub struct IntrinsicAlreadyAttackedPlayerThisTurnV1Spec {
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
    pub runtime: IntrinsicAlreadyAttackedPlayerThisTurnV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: IntrinsicAlreadyAttackedPlayerThisTurnV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: IntrinsicAlreadyAttackedPlayerThisTurnV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: IntrinsicAlreadyAttackedPlayerThisTurnV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters65410f7aSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpecSourceSacrificeReflexiveSearch {
    pub effects: Vec<Value>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub fixed_source_sacrifice_version: i64,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub source_sacrifice_reflexive_search: SelfZoneMoveSpecSourceSacrificeReflexiveSearch,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblemSpecEmblem {
    pub abilities: Vec<Value>,
    pub oracle_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblemSpec {
    pub controller: String,
    pub emblem: CreateCompiledEmblemSpecEmblem,
    pub op: String,
    pub opponent_draw_loss_emblem_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet654db13dSpecFixedTargetControllerDamage {
    pub controller_amount: i64,
    pub schema_version: i64,
    pub target_amount: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet654db13dSpec {
    pub amount: i64,
    pub fixed_target_controller_damage: DamageFixedSet654db13dSpecFixedTargetControllerDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpecCharacteristics {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Option<Value>,
    pub colors: Option<Value>,
    pub creature_subtypes: Option<Value>,
    pub keywords: Vec<Value>,
    pub remove_all_abilities: bool,
    pub retain_creature_subtypes: bool,
    pub retain_types: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpec {
    pub card: String,
    pub characteristics: ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpecCharacteristics,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCost {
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
pub struct CounterUnlessPaySpec {
    pub cost: CounterUnlessPaySpecCost,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbLookTopKeepOneMillRestSpecEtbLookTopKeepOneMillRest {
    pub controller: String,
    pub keep_count: i64,
    pub look_count: i64,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub selected_destination: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbLookTopKeepOneMillRestSpec {
    pub etb_look_top_keep_one_mill_rest: EtbLookTopKeepOneMillRestSpecEtbLookTopKeepOneMillRest,
    pub etb_look_top_keep_one_mill_rest_version: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn65756e6dSpec {
    pub ability_fragments: Vec<Value>,
    pub card: String,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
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
pub struct ApplyIfPublicConditionSpec {
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage6579bb00Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastPaidAttackGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owner_relation: String,
    pub paid_relative_cast_counter_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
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
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFlashCastPermissionV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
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
    pub runtime: PrintedFlashCastPermissionV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedFlashCastPermissionV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedFlashCastPermissionV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedFlashCastPermissionV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage65ad90f5Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn65b7a7caSpec {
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
pub struct IncubateSpec {
    pub amount: i64,
    pub controller: String,
    pub op: String,
    pub repetitions: i64,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachMayDiscardSearchBasicSpecEtbEachMayDiscardSearchBasic {
    pub card_filter: String,
    pub controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachMayDiscardSearchBasicSpec {
    pub etb_each_may_discard_search_basic: EtbEachMayDiscardSearchBasicSpecEtbEachMayDiscardSearchBasic,
    pub etb_each_may_discard_search_basic_version: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: ModifyStatsUntilEndOfTurnSpecCard,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IncrementEachCounterKindOnTargetSpec {
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub target: String,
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
pub struct AttachedInsteadFixedStatsV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedInsteadFixedStatsV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedInsteadFixedStatsV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedInsteadFixedStatsV1SpecTrustClosure {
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
pub struct AttachedInsteadFixedStatsV1Spec {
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
    pub runtime: AttachedInsteadFixedStatsV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: AttachedInsteadFixedStatsV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: AttachedInsteadFixedStatsV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: AttachedInsteadFixedStatsV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCreatureTypeCountDiscountV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCreatureTypeCountDiscountV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCreatureTypeCountDiscountV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCreatureTypeCountDiscountV1SpecTrustClosure {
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
pub struct SelfSpellCreatureTypeCountDiscountV1Spec {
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
    pub runtime: SelfSpellCreatureTypeCountDiscountV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: SelfSpellCreatureTypeCountDiscountV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: SelfSpellCreatureTypeCountDiscountV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: SelfSpellCreatureTypeCountDiscountV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyCostV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyCostV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyCostV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyCostV1SpecTrustClosure {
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
pub struct PaidEntryCopyCostV1Spec {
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
    pub runtime: PaidEntryCopyCostV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: PaidEntryCopyCostV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PaidEntryCopyCostV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PaidEntryCopyCostV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub target_roles: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandHistoricCyclingGrantV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandHistoricCyclingGrantV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandHistoricCyclingGrantV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandHistoricCyclingGrantV1SpecTrustClosure {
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
pub struct FixedHandHistoricCyclingGrantV1Spec {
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
    pub runtime: FixedHandHistoricCyclingGrantV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedHandHistoricCyclingGrantV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedHandHistoricCyclingGrantV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedHandHistoricCyclingGrantV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
    pub declared_defender_token: i64,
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
pub struct LoseLifeSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardTargetsToOwnerHandSpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardTargetsToOwnerHandSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: ReturnGraveyardTargetsToOwnerHandSpecMaximumTargets,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecAmount {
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
pub struct CreateTokenThenCountersSpecToken {
    pub characteristics: Value,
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
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicTappedEntryColorCompositionV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicTappedEntryColorCompositionV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicTappedEntryColorCompositionV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicTappedEntryColorCompositionV1SpecTrustClosure {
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
pub struct IntrinsicTappedEntryColorCompositionV1Spec {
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
    pub runtime: IntrinsicTappedEntryColorCompositionV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: IntrinsicTappedEntryColorCompositionV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: IntrinsicTappedEntryColorCompositionV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: IntrinsicTappedEntryColorCompositionV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet660ef596SpecFixedTargetControllerDamage {
    pub controller_amount: i64,
    pub schema_version: i64,
    pub target_amount: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet660ef596Spec {
    pub amount: i64,
    pub fixed_target_controller_damage: DamageFixedSet660ef596SpecFixedTargetControllerDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnLinkedExiledObjectsSpec {
    pub ability_pair: String,
    pub linked_death_exile_return_v1: i64,
    pub op: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn661b2159Spec {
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterNameScanSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyStackItemSpec {
    pub copy_source: String,
    pub op: String,
    pub stack: String,
}

// ---------------------------------------------------------------------------
// Unified Dispatch Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2942Spec {
    PlaceCounters652f049d(PlaceCounters652f049dSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    ScheduleTurnSkip(ScheduleTurnSkipSpec),
    IntrinsicAlreadyAttackedPlayerThisTurnV1(IntrinsicAlreadyAttackedPlayerThisTurnV1Spec),
    PlaceCounters65410f7a(PlaceCounters65410f7aSpec),
    SelfZoneMove(SelfZoneMoveSpec),
    CreateCompiledEmblem(CreateCompiledEmblemSpec),
    DamageFixedSet654db13d(DamageFixedSet654db13dSpec),
    ApplySourceCharacteristicsUntilEndOfTurn65681a2a(ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpec),
    CounterUnlessPay(CounterUnlessPaySpec),
    EtbLookTopKeepOneMillRest(EtbLookTopKeepOneMillRestSpec),
    ApplySourceCharacteristicsUntilEndOfTurn65756e6d(ApplySourceCharacteristicsUntilEndOfTurn65756e6dSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    Damage6579bb00(Damage6579bb00Spec),
    CastPaidAttackGraveyardSpell(CastPaidAttackGraveyardSpellSpec),
    FixedSelfCounterKeywordAction(FixedSelfCounterKeywordActionSpec),
    ReturnRandomGraveyardCards(ReturnRandomGraveyardCardsSpec),
    Reanimate(ReanimateSpec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    PrintedFlashCastPermissionV1(PrintedFlashCastPermissionV1Spec),
    Damage65ad90f5(Damage65ad90f5Spec),
    CounterStackTarget(CounterStackTargetSpec),
    ApplySourceCharacteristicsUntilEndOfTurn65b7a7ca(ApplySourceCharacteristicsUntilEndOfTurn65b7a7caSpec),
    Incubate(IncubateSpec),
    EtbEachMayDiscardSearchBasic(EtbEachMayDiscardSearchBasicSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    IncrementEachCounterKindOnTarget(IncrementEachCounterKindOnTargetSpec),
    CreateToken(CreateTokenSpec),
    AttachedInsteadFixedStatsV1(AttachedInsteadFixedStatsV1Spec),
    SelfSpellCreatureTypeCountDiscountV1(SelfSpellCreatureTypeCountDiscountV1Spec),
    PaidEntryCopyCostV1(PaidEntryCopyCostV1Spec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    FixedHandHistoricCyclingGrantV1(FixedHandHistoricCyclingGrantV1Spec),
    ChooseFixedAttackingTokenDestinations(ChooseFixedAttackingTokenDestinationsSpec),
    LoseLife(LoseLifeSpec),
    ReturnGraveyardTargetsToOwnerHand(ReturnGraveyardTargetsToOwnerHandSpec),
    CreateTokenThenCounters(CreateTokenThenCountersSpec),
    Draw(DrawSpec),
    IntrinsicTappedEntryColorCompositionV1(IntrinsicTappedEntryColorCompositionV1Spec),
    DamageFixedSet660ef596(DamageFixedSet660ef596Spec),
    ReturnLinkedExiledObjects(ReturnLinkedExiledObjectsSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ApplySourceCharacteristicsUntilEndOfTurn661b2159(ApplySourceCharacteristicsUntilEndOfTurn661b2159Spec),
    ResolveStackCounterNameScan(ResolveStackCounterNameScanSpec),
    CopyStackItem(CopyStackItemSpec),
}

// ---------------------------------------------------------------------------
// Strict Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_place_counters_652f049d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters652f049dSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_place_counters_652f049d_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_place_counters_652f049d_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K01_PLACE_COUNTERS_652F049D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_place_counters_652f049d_spec: unexpected keys (expected exact key set for place_counters__652f049d)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("place_counters") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_place_counters_652f049d_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<PlaceCounters652f049dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_place_counters_652f049d_spec: invalid payload: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_modify_all_matching_permanents_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_modify_all_matching_permanents_until_end_of_turn_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K02_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_modify_all_matching_permanents_until_end_of_turn_spec: unexpected keys (expected exact key set for modify_all_matching_permanents_until_end_of_turn)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("modify_all_matching_permanents_until_end_of_turn") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_modify_all_matching_permanents_until_end_of_turn_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ModifyAllMatchingPermanentsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_modify_all_matching_permanents_until_end_of_turn_spec: invalid payload: {err}"))
    })
}

pub fn parse_schedule_turn_skip_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScheduleTurnSkipSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_schedule_turn_skip_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_schedule_turn_skip_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K03_SCHEDULE_TURN_SKIP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_schedule_turn_skip_spec: unexpected keys (expected exact key set for schedule_turn_skip)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("schedule_turn_skip") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_schedule_turn_skip_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ScheduleTurnSkipSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_schedule_turn_skip_spec: invalid payload: {err}"))
    })
}

pub fn parse_intrinsic_already_attacked_player_this_turn_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicAlreadyAttackedPlayerThisTurnV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_intrinsic_already_attacked_player_this_turn_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_intrinsic_already_attacked_player_this_turn_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K04_INTRINSIC_ALREADY_ATTACKED_PLAYER_THIS_TURN_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_intrinsic_already_attacked_player_this_turn_v1_spec: unexpected keys (expected exact key set for intrinsic-already-attacked-player-this-turn-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n2") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_intrinsic_already_attacked_player_this_turn_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<IntrinsicAlreadyAttackedPlayerThisTurnV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_intrinsic_already_attacked_player_this_turn_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_place_counters_65410f7a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters65410f7aSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_place_counters_65410f7a_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_place_counters_65410f7a_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K05_PLACE_COUNTERS_65410F7A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_place_counters_65410f7a_spec: unexpected keys (expected exact key set for place_counters__65410f7a)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("place_counters") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_place_counters_65410f7a_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<PlaceCounters65410f7aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_place_counters_65410f7a_spec: invalid payload: {err}"))
    })
}

pub fn parse_self_zone_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_self_zone_move_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_self_zone_move_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K06_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_self_zone_move_spec: unexpected keys (expected exact key set for self_zone_move)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("self_zone_move") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_self_zone_move_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<SelfZoneMoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_self_zone_move_spec: invalid payload: {err}"))
    })
}

pub fn parse_create_compiled_emblem_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateCompiledEmblemSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_create_compiled_emblem_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_create_compiled_emblem_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K07_CREATE_COMPILED_EMBLEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_create_compiled_emblem_spec: unexpected keys (expected exact key set for create_compiled_emblem)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("create_compiled_emblem") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_create_compiled_emblem_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CreateCompiledEmblemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_create_compiled_emblem_spec: invalid payload: {err}"))
    })
}

pub fn parse_damage_fixed_set_654db13d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSet654db13dSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_fixed_set_654db13d_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_damage_fixed_set_654db13d_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K08_DAMAGE_FIXED_SET_654DB13D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_fixed_set_654db13d_spec: unexpected keys (expected exact key set for damage_fixed_set__654db13d)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("damage_fixed_set") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_damage_fixed_set_654db13d_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<DamageFixedSet654db13dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_damage_fixed_set_654db13d_spec: invalid payload: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_65681A2A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec: unexpected keys (expected exact key set for apply_source_characteristics_until_end_of_turn__65681a2a)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn65681a2aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec: invalid payload: {err}"))
    })
}

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_counter_unless_pay_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_counter_unless_pay_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K10_COUNTER_UNLESS_PAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_counter_unless_pay_spec: unexpected keys (expected exact key set for counter_unless_pay)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("counter_unless_pay") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_counter_unless_pay_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CounterUnlessPaySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_counter_unless_pay_spec: invalid payload: {err}"))
    })
}

pub fn parse_etb_look_top_keep_one_mill_rest_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbLookTopKeepOneMillRestSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_etb_look_top_keep_one_mill_rest_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_etb_look_top_keep_one_mill_rest_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K11_ETB_LOOK_TOP_KEEP_ONE_MILL_REST_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_etb_look_top_keep_one_mill_rest_spec: unexpected keys (expected exact key set for etb_look_top_keep_one_mill_rest)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("etb_look_top_keep_one_mill_rest") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_etb_look_top_keep_one_mill_rest_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<EtbLookTopKeepOneMillRestSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_etb_look_top_keep_one_mill_rest_spec: invalid payload: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn65756e6dSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K12_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_65756E6D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec: unexpected keys (expected exact key set for apply_source_characteristics_until_end_of_turn__65756e6d)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn65756e6dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec: invalid payload: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_if_public_condition_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_apply_if_public_condition_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K13_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_if_public_condition_spec: unexpected keys (expected exact key set for apply_if_public_condition)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("apply_if_public_condition") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_apply_if_public_condition_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_apply_if_public_condition_spec: invalid payload: {err}"))
    })
}

pub fn parse_damage_6579bb00_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage6579bb00Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_6579bb00_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_damage_6579bb00_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K14_DAMAGE_6579BB00_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_6579bb00_spec: unexpected keys (expected exact key set for damage__6579bb00)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("damage") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_damage_6579bb00_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<Damage6579bb00Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_damage_6579bb00_spec: invalid payload: {err}"))
    })
}

pub fn parse_cast_paid_attack_graveyard_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastPaidAttackGraveyardSpellSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_cast_paid_attack_graveyard_spell_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_cast_paid_attack_graveyard_spell_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K15_CAST_PAID_ATTACK_GRAVEYARD_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_cast_paid_attack_graveyard_spell_spec: unexpected keys (expected exact key set for cast_paid_attack_graveyard_spell)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("cast_paid_attack_graveyard_spell") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_cast_paid_attack_graveyard_spell_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CastPaidAttackGraveyardSpellSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_cast_paid_attack_graveyard_spell_spec: invalid payload: {err}"))
    })
}

pub fn parse_fixed_self_counter_keyword_action_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_fixed_self_counter_keyword_action_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_fixed_self_counter_keyword_action_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K16_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_fixed_self_counter_keyword_action_spec: unexpected keys (expected exact key set for fixed_self_counter_keyword_action)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("fixed_self_counter_keyword_action") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_fixed_self_counter_keyword_action_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<FixedSelfCounterKeywordActionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_fixed_self_counter_keyword_action_spec: invalid payload: {err}"))
    })
}

pub fn parse_return_random_graveyard_cards_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnRandomGraveyardCardsSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_random_graveyard_cards_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_return_random_graveyard_cards_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K17_RETURN_RANDOM_GRAVEYARD_CARDS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_random_graveyard_cards_spec: unexpected keys (expected exact key set for return_random_graveyard_cards)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("return_random_graveyard_cards") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_return_random_graveyard_cards_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ReturnRandomGraveyardCardsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_return_random_graveyard_cards_spec: invalid payload: {err}"))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_reanimate_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_reanimate_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K18_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_reanimate_spec: unexpected keys (expected exact key set for reanimate)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("reanimate") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_reanimate_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_reanimate_spec: invalid payload: {err}"))
    })
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_fixed_library_selection_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_fixed_library_selection_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K19_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_fixed_library_selection_spec: unexpected keys (expected exact key set for fixed_library_selection)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("fixed_library_selection") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_fixed_library_selection_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_fixed_library_selection_spec: invalid payload: {err}"))
    })
}

pub fn parse_printed_flash_cast_permission_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedFlashCastPermissionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_printed_flash_cast_permission_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_printed_flash_cast_permission_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K20_PRINTED_FLASH_CAST_PERMISSION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_printed_flash_cast_permission_v1_spec: unexpected keys (expected exact key set for printed-flash-cast-permission-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n1:flash") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_printed_flash_cast_permission_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<PrintedFlashCastPermissionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_printed_flash_cast_permission_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_damage_65ad90f5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage65ad90f5Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_65ad90f5_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_damage_65ad90f5_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K21_DAMAGE_65AD90F5_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_65ad90f5_spec: unexpected keys (expected exact key set for damage__65ad90f5)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("damage") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_damage_65ad90f5_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<Damage65ad90f5Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_damage_65ad90f5_spec: invalid payload: {err}"))
    })
}

pub fn parse_counter_stack_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_counter_stack_target_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_counter_stack_target_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K22_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_counter_stack_target_spec: unexpected keys (expected exact key set for counter_stack_target)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("counter_stack_target") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_counter_stack_target_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CounterStackTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_counter_stack_target_spec: invalid payload: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn65b7a7caSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_65B7A7CA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec: unexpected keys (expected exact key set for apply_source_characteristics_until_end_of_turn__65b7a7ca)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn65b7a7caSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec: invalid payload: {err}"))
    })
}

pub fn parse_incubate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IncubateSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_incubate_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_incubate_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K24_INCUBATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_incubate_spec: unexpected keys (expected exact key set for incubate)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("incubate") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_incubate_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<IncubateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_incubate_spec: invalid payload: {err}"))
    })
}

pub fn parse_etb_each_may_discard_search_basic_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbEachMayDiscardSearchBasicSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_etb_each_may_discard_search_basic_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_etb_each_may_discard_search_basic_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K25_ETB_EACH_MAY_DISCARD_SEARCH_BASIC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_etb_each_may_discard_search_basic_spec: unexpected keys (expected exact key set for etb_each_may_discard_search_basic)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("etb_each_may_discard_search_basic") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_etb_each_may_discard_search_basic_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<EtbEachMayDiscardSearchBasicSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_etb_each_may_discard_search_basic_spec: invalid payload: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_modify_stats_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_modify_stats_until_end_of_turn_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K26_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_modify_stats_until_end_of_turn_spec: unexpected keys (expected exact key set for modify_stats_until_end_of_turn)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("modify_stats_until_end_of_turn") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_modify_stats_until_end_of_turn_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_modify_stats_until_end_of_turn_spec: invalid payload: {err}"))
    })
}

pub fn parse_increment_each_counter_kind_on_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IncrementEachCounterKindOnTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_increment_each_counter_kind_on_target_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_increment_each_counter_kind_on_target_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K27_INCREMENT_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_increment_each_counter_kind_on_target_spec: unexpected keys (expected exact key set for increment_each_counter_kind_on_target)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("increment_each_counter_kind_on_target") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_increment_each_counter_kind_on_target_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<IncrementEachCounterKindOnTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_increment_each_counter_kind_on_target_spec: invalid payload: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_create_token_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_create_token_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K28_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_create_token_spec: unexpected keys (expected exact key set for create_token)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("create_token") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_create_token_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_create_token_spec: invalid payload: {err}"))
    })
}

pub fn parse_attached_instead_fixed_stats_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttachedInsteadFixedStatsV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_attached_instead_fixed_stats_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_attached_instead_fixed_stats_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K29_ATTACHED_INSTEAD_FIXED_STATS_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_attached_instead_fixed_stats_v1_spec: unexpected keys (expected exact key set for attached-instead-fixed-stats-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n2") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_attached_instead_fixed_stats_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<AttachedInsteadFixedStatsV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_attached_instead_fixed_stats_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_self_spell_creature_type_count_discount_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfSpellCreatureTypeCountDiscountV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_self_spell_creature_type_count_discount_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_self_spell_creature_type_count_discount_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K30_SELF_SPELL_CREATURE_TYPE_COUNT_DISCOUNT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_self_spell_creature_type_count_discount_v1_spec: unexpected keys (expected exact key set for self-spell-creature-type-count-discount-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n1") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_self_spell_creature_type_count_discount_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<SelfSpellCreatureTypeCountDiscountV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_self_spell_creature_type_count_discount_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_paid_entry_copy_cost_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PaidEntryCopyCostV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_paid_entry_copy_cost_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_paid_entry_copy_cost_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K31_PAID_ENTRY_COPY_COST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_paid_entry_copy_cost_v1_spec: unexpected keys (expected exact key set for paid-entry-copy-cost-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n2") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_paid_entry_copy_cost_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<PaidEntryCopyCostV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_paid_entry_copy_cost_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_permanent_targets_to_owner_hand_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_return_permanent_targets_to_owner_hand_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K32_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_permanent_targets_to_owner_hand_spec: unexpected keys (expected exact key set for return_permanent_targets_to_owner_hand)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("return_permanent_targets_to_owner_hand") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_return_permanent_targets_to_owner_hand_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ReturnPermanentTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_return_permanent_targets_to_owner_hand_spec: invalid payload: {err}"))
    })
}

pub fn parse_fixed_hand_historic_cycling_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedHandHistoricCyclingGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_fixed_hand_historic_cycling_grant_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_fixed_hand_historic_cycling_grant_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K33_FIXED_HAND_HISTORIC_CYCLING_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_fixed_hand_historic_cycling_grant_v1_spec: unexpected keys (expected exact key set for fixed-hand-historic-cycling-grant-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n1") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_fixed_hand_historic_cycling_grant_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<FixedHandHistoricCyclingGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_fixed_hand_historic_cycling_grant_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_choose_fixed_attacking_token_destinations_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseFixedAttackingTokenDestinationsSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_choose_fixed_attacking_token_destinations_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_choose_fixed_attacking_token_destinations_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K34_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_choose_fixed_attacking_token_destinations_spec: unexpected keys (expected exact key set for choose_fixed_attacking_token_destinations)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("choose_fixed_attacking_token_destinations") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_choose_fixed_attacking_token_destinations_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ChooseFixedAttackingTokenDestinationsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_choose_fixed_attacking_token_destinations_spec: invalid payload: {err}"))
    })
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_lose_life_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_lose_life_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K35_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_lose_life_spec: unexpected keys (expected exact key set for lose_life)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("lose_life") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_lose_life_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<LoseLifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_lose_life_spec: invalid payload: {err}"))
    })
}

pub fn parse_return_graveyard_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_graveyard_targets_to_owner_hand_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_return_graveyard_targets_to_owner_hand_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K36_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_graveyard_targets_to_owner_hand_spec: unexpected keys (expected exact key set for return_graveyard_targets_to_owner_hand)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("return_graveyard_targets_to_owner_hand") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_return_graveyard_targets_to_owner_hand_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ReturnGraveyardTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_return_graveyard_targets_to_owner_hand_spec: invalid payload: {err}"))
    })
}

pub fn parse_create_token_then_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenThenCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_create_token_then_counters_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_create_token_then_counters_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K37_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_create_token_then_counters_spec: unexpected keys (expected exact key set for create_token_then_counters)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("create_token_then_counters") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_create_token_then_counters_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CreateTokenThenCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_create_token_then_counters_spec: invalid payload: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_draw_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_draw_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K38_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_draw_spec: unexpected keys (expected exact key set for draw)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("draw") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_draw_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_draw_spec: invalid payload: {err}"))
    })
}

pub fn parse_intrinsic_tapped_entry_color_composition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicTappedEntryColorCompositionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_intrinsic_tapped_entry_color_composition_v1_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_intrinsic_tapped_entry_color_composition_v1_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K39_INTRINSIC_TAPPED_ENTRY_COLOR_COMPOSITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_intrinsic_tapped_entry_color_composition_v1_spec: unexpected keys (expected exact key set for intrinsic-tapped-entry-color-composition-v1)"
        )));
    }
    if map.get("ability_id").and_then(Value::as_str) != Some("static:front:n2") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_intrinsic_tapped_entry_color_composition_v1_spec: tag mismatch for ability_id"
        ));
    }
    serde_json::from_value::<IntrinsicTappedEntryColorCompositionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_intrinsic_tapped_entry_color_composition_v1_spec: invalid payload: {err}"))
    })
}

pub fn parse_damage_fixed_set_660ef596_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSet660ef596Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_fixed_set_660ef596_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_damage_fixed_set_660ef596_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K40_DAMAGE_FIXED_SET_660EF596_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_damage_fixed_set_660ef596_spec: unexpected keys (expected exact key set for damage_fixed_set__660ef596)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("damage_fixed_set") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_damage_fixed_set_660ef596_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<DamageFixedSet660ef596Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_damage_fixed_set_660ef596_spec: invalid payload: {err}"))
    })
}

pub fn parse_return_linked_exiled_objects_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnLinkedExiledObjectsSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_linked_exiled_objects_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_return_linked_exiled_objects_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K41_RETURN_LINKED_EXILED_OBJECTS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_return_linked_exiled_objects_spec: unexpected keys (expected exact key set for return_linked_exiled_objects)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("return_linked_exiled_objects") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_return_linked_exiled_objects_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ReturnLinkedExiledObjectsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_return_linked_exiled_objects_spec: invalid payload: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_offer_optional_effect_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_offer_optional_effect_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K42_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_offer_optional_effect_spec: unexpected keys (expected exact key set for offer_optional_effect)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("offer_optional_effect") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_offer_optional_effect_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_offer_optional_effect_spec: invalid payload: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_661b2159_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn661b2159Spec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_661b2159_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_661b2159_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K43_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_661B2159_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_661b2159_spec: unexpected keys (expected exact key set for apply_source_characteristics_until_end_of_turn__661b2159)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_661b2159_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn661b2159Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_apply_source_characteristics_until_end_of_turn_661b2159_spec: invalid payload: {err}"))
    })
}

pub fn parse_resolve_stack_counter_name_scan_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ResolveStackCounterNameScanSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_resolve_stack_counter_name_scan_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_resolve_stack_counter_name_scan_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K44_RESOLVE_STACK_COUNTER_NAME_SCAN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_resolve_stack_counter_name_scan_spec: unexpected keys (expected exact key set for resolve_stack_counter_name_scan)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("resolve_stack_counter_name_scan") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_resolve_stack_counter_name_scan_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<ResolveStackCounterNameScanSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_resolve_stack_counter_name_scan_spec: invalid payload: {err}"))
    })
}

pub fn parse_copy_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CopyStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_copy_stack_item_spec: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_42::parse_copy_stack_item_spec: payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K45_COPY_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::parse_copy_stack_item_spec: unexpected keys (expected exact key set for copy_stack_item)"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("copy_stack_item") {
        return Err(LoweringError::native(
            "w8_bulk_2_9_42::parse_copy_stack_item_spec: tag mismatch for op"
        ));
    }
    serde_json::from_value::<CopyStackItemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_42::parse_copy_stack_item_spec: invalid payload: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Family Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_42(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2942Spec>> {
    if schema_version < MIN_W8_BULK_2_9_42_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_42::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_42_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "place_counters__652f049d" => W8Bulk2942Spec::PlaceCounters652f049d(parse_place_counters_652f049d_spec(schema_version, node)?),
        "modify_all_matching_permanents_until_end_of_turn" => W8Bulk2942Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, node)?),
        "schedule_turn_skip" => W8Bulk2942Spec::ScheduleTurnSkip(parse_schedule_turn_skip_spec(schema_version, node)?),
        "intrinsic-already-attacked-player-this-turn-v1" => W8Bulk2942Spec::IntrinsicAlreadyAttackedPlayerThisTurnV1(parse_intrinsic_already_attacked_player_this_turn_v1_spec(schema_version, node)?),
        "place_counters__65410f7a" => W8Bulk2942Spec::PlaceCounters65410f7a(parse_place_counters_65410f7a_spec(schema_version, node)?),
        "self_zone_move" => W8Bulk2942Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, node)?),
        "create_compiled_emblem" => W8Bulk2942Spec::CreateCompiledEmblem(parse_create_compiled_emblem_spec(schema_version, node)?),
        "damage_fixed_set__654db13d" => W8Bulk2942Spec::DamageFixedSet654db13d(parse_damage_fixed_set_654db13d_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__65681a2a" => W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn65681a2a(parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec(schema_version, node)?),
        "counter_unless_pay" => W8Bulk2942Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, node)?),
        "etb_look_top_keep_one_mill_rest" => W8Bulk2942Spec::EtbLookTopKeepOneMillRest(parse_etb_look_top_keep_one_mill_rest_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__65756e6d" => W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn65756e6d(parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec(schema_version, node)?),
        "apply_if_public_condition" => W8Bulk2942Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?),
        "damage__6579bb00" => W8Bulk2942Spec::Damage6579bb00(parse_damage_6579bb00_spec(schema_version, node)?),
        "cast_paid_attack_graveyard_spell" => W8Bulk2942Spec::CastPaidAttackGraveyardSpell(parse_cast_paid_attack_graveyard_spell_spec(schema_version, node)?),
        "fixed_self_counter_keyword_action" => W8Bulk2942Spec::FixedSelfCounterKeywordAction(parse_fixed_self_counter_keyword_action_spec(schema_version, node)?),
        "return_random_graveyard_cards" => W8Bulk2942Spec::ReturnRandomGraveyardCards(parse_return_random_graveyard_cards_spec(schema_version, node)?),
        "reanimate" => W8Bulk2942Spec::Reanimate(parse_reanimate_spec(schema_version, node)?),
        "fixed_library_selection" => W8Bulk2942Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, node)?),
        "printed-flash-cast-permission-v1" => W8Bulk2942Spec::PrintedFlashCastPermissionV1(parse_printed_flash_cast_permission_v1_spec(schema_version, node)?),
        "damage__65ad90f5" => W8Bulk2942Spec::Damage65ad90f5(parse_damage_65ad90f5_spec(schema_version, node)?),
        "counter_stack_target" => W8Bulk2942Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__65b7a7ca" => W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn65b7a7ca(parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec(schema_version, node)?),
        "incubate" => W8Bulk2942Spec::Incubate(parse_incubate_spec(schema_version, node)?),
        "etb_each_may_discard_search_basic" => W8Bulk2942Spec::EtbEachMayDiscardSearchBasic(parse_etb_each_may_discard_search_basic_spec(schema_version, node)?),
        "modify_stats_until_end_of_turn" => W8Bulk2942Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?),
        "increment_each_counter_kind_on_target" => W8Bulk2942Spec::IncrementEachCounterKindOnTarget(parse_increment_each_counter_kind_on_target_spec(schema_version, node)?),
        "create_token" => W8Bulk2942Spec::CreateToken(parse_create_token_spec(schema_version, node)?),
        "attached-instead-fixed-stats-v1" => W8Bulk2942Spec::AttachedInsteadFixedStatsV1(parse_attached_instead_fixed_stats_v1_spec(schema_version, node)?),
        "self-spell-creature-type-count-discount-v1" => W8Bulk2942Spec::SelfSpellCreatureTypeCountDiscountV1(parse_self_spell_creature_type_count_discount_v1_spec(schema_version, node)?),
        "paid-entry-copy-cost-v1" => W8Bulk2942Spec::PaidEntryCopyCostV1(parse_paid_entry_copy_cost_v1_spec(schema_version, node)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2942Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, node)?),
        "fixed-hand-historic-cycling-grant-v1" => W8Bulk2942Spec::FixedHandHistoricCyclingGrantV1(parse_fixed_hand_historic_cycling_grant_v1_spec(schema_version, node)?),
        "choose_fixed_attacking_token_destinations" => W8Bulk2942Spec::ChooseFixedAttackingTokenDestinations(parse_choose_fixed_attacking_token_destinations_spec(schema_version, node)?),
        "lose_life" => W8Bulk2942Spec::LoseLife(parse_lose_life_spec(schema_version, node)?),
        "return_graveyard_targets_to_owner_hand" => W8Bulk2942Spec::ReturnGraveyardTargetsToOwnerHand(parse_return_graveyard_targets_to_owner_hand_spec(schema_version, node)?),
        "create_token_then_counters" => W8Bulk2942Spec::CreateTokenThenCounters(parse_create_token_then_counters_spec(schema_version, node)?),
        "draw" => W8Bulk2942Spec::Draw(parse_draw_spec(schema_version, node)?),
        "intrinsic-tapped-entry-color-composition-v1" => W8Bulk2942Spec::IntrinsicTappedEntryColorCompositionV1(parse_intrinsic_tapped_entry_color_composition_v1_spec(schema_version, node)?),
        "damage_fixed_set__660ef596" => W8Bulk2942Spec::DamageFixedSet660ef596(parse_damage_fixed_set_660ef596_spec(schema_version, node)?),
        "return_linked_exiled_objects" => W8Bulk2942Spec::ReturnLinkedExiledObjects(parse_return_linked_exiled_objects_spec(schema_version, node)?),
        "offer_optional_effect" => W8Bulk2942Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__661b2159" => W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn661b2159(parse_apply_source_characteristics_until_end_of_turn_661b2159_spec(schema_version, node)?),
        "resolve_stack_counter_name_scan" => W8Bulk2942Spec::ResolveStackCounterNameScan(parse_resolve_stack_counter_name_scan_spec(schema_version, node)?),
        "copy_stack_item" => W8Bulk2942Spec::CopyStackItem(parse_copy_stack_item_spec(schema_version, node)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (real corpus payloads)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid corpus payload JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"amount\":1,\"card\":\"$event.counter_object\",\"counter\":\"+1/+1\",\"op\":\"place_counters\",\"source\":\"$source\"}");
        let s01 = parse_place_counters_652f049d_spec(6, &n01).expect("place_counters__652f049d");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "place_counters__652f049d", &n01).expect("dispatch"), Some(W8Bulk2942Spec::PlaceCounters652f049d(ref d)) if d == &s01));
        let n02 = sample_payload("{\"keywords\":[\"Vigilance\"],\"op\":\"modify_all_matching_permanents_until_end_of_turn\",\"power\":{\"binding_id\":\"front:front:n3:scalar:x:1b2a95f98fdf740680389b2e\",\"characteristic\":null,\"coefficient\":1,\"counter_name\":\"+1/+1\",\"history_fact\":null,\"kind\":\"scalar_effect_amount\",\"origin\":\"source_characteristic\",\"schema_version\":2},\"predicate\":{\"colors_all\":[],\"colors_any\":[],\"controller\":\"$controller\",\"exclude_ref\":\"$source\",\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[\"elf\"],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[],\"types_any\":[],\"zones\":[\"battlefield\"]},\"toughness\":{\"binding_id\":\"front:front:n3:scalar:x:1b2a95f98fdf740680389b2e\",\"characteristic\":null,\"coefficient\":1,\"counter_name\":\"+1/+1\",\"history_fact\":null,\"kind\":\"scalar_effect_amount\",\"origin\":\"source_characteristic\",\"schema_version\":2}}");
        let s02 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n02).expect("modify_all_matching_permanents_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "modify_all_matching_permanents_until_end_of_turn", &n02).expect("dispatch"), Some(W8Bulk2942Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(ref d)) if d == &s02));
        let n03 = sample_payload("{\"op\":\"schedule_turn_skip\",\"player\":\"$target.0\",\"spec\":{\"boundary\":\"combat\",\"count\":1,\"scope\":\"next\"}}");
        let s03 = parse_schedule_turn_skip_spec(6, &n03).expect("schedule_turn_skip");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "schedule_turn_skip", &n03).expect("dispatch"), Some(W8Bulk2942Spec::ScheduleTurnSkip(ref d)) if d == &s03));
        let n04 = sample_payload("{\"ability_id\":\"static:front:n2\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"combat.declaration.typed_components\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Port Razer \u{2014} This creature can't attack a player it has already attacked this turn.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"cr-508-declare-attackers-step\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"event\":\"combat.declaration\",\"fragment\":{\"kind\":\"declaration_restriction\",\"value\":{\"applies_when_condition\":true,\"condition\":{\"fact\":\"attacked_player\",\"kind\":\"turn_history\",\"player\":null},\"count\":0,\"declarations\":[\"attack\"],\"includes_planeswalkers\":false,\"matching\":{\"additional_stats\":[],\"colors_any\":[],\"colors_none\":[],\"enchanted\":null,\"goaded\":null,\"has_any_counter\":null,\"keywords_any\":[],\"keywords_none\":[],\"stat\":null,\"subtypes_any\":[],\"subtypes_none\":[],\"supertypes_any\":[],\"supertypes_none\":[],\"tapped\":null,\"token\":null,\"types_any\":[],\"types_none\":[]},\"mode\":\"prohibit\",\"opposing\":{\"additional_stats\":[],\"colors_any\":[],\"colors_none\":[],\"enchanted\":null,\"goaded\":null,\"has_any_counter\":null,\"keywords_any\":[],\"keywords_none\":[],\"stat\":null,\"subtypes_any\":[],\"subtypes_none\":[],\"supertypes_any\":[],\"supertypes_none\":[],\"tapped\":null,\"token\":null,\"types_any\":[],\"types_none\":[]},\"option_relation\":null,\"scope\":\"self\",\"subject\":{\"additional_stats\":[],\"colors_any\":[],\"colors_none\":[],\"enchanted\":null,\"goaded\":null,\"has_any_counter\":null,\"keywords_any\":[],\"keywords_none\":[],\"stat\":null,\"subtypes_any\":[],\"subtypes_none\":[],\"supertypes_any\":[],\"supertypes_none\":[],\"tapped\":null,\"token\":null,\"types_any\":[],\"types_none\":[]},\"template_id\":\"intrinsic-already-attacked-player-this-turn-v1\"}},\"handler_id\":\"ability.static.declaration-restriction.v1\",\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"2616a8ac21807f4e61b108351463aaec60a6aacd4ee1e3b9a3b1d7c9f1965a68\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"d1b63b7cd1cc165ad247c7b10c252c7a0857b948739e4277a78d5dd2fcd86739\",\"source_oracle_hash\":\"7d810dff7be355a474a86040ca78915e66a3c6ceb6d258c217055b74006d6dd2\",\"source_rulings_hash\":\"8d5705f10249562148af656069960493fcbef938e93cd9861b66e40b4a41986b\",\"source_span\":{\"end\":214,\"line\":2,\"start\":144},\"template_id\":\"intrinsic-already-attacked-player-this-turn-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:intrinsic-already-attacked-player-this-turn-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"653e4b68-3184-4352-ac91-127f7e6d7c12:static:front:n2\",\"source_span\":{\"end\":214,\"line\":2,\"start\":144},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"combat.declaration\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"2616a8ac21807f4e61b108351463aaec60a6aacd4ee1e3b9a3b1d7c9f1965a68\",\"profile\":\"commander_review\",\"reachable\":[\"combat.declaration.typed_components\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"combat.declaration.typed_components\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s04 = parse_intrinsic_already_attacked_player_this_turn_v1_spec(6, &n04).expect("intrinsic-already-attacked-player-this-turn-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "intrinsic-already-attacked-player-this-turn-v1", &n04).expect("dispatch"), Some(W8Bulk2942Spec::IntrinsicAlreadyAttackedPlayerThisTurnV1(ref d)) if d == &s04));
        let n05 = sample_payload("{\"amount\":1,\"card\":\"$target.0\",\"counter\":\"-1/-1\",\"op\":\"place_counters\",\"source\":\"$source\"}");
        let s05 = parse_place_counters_65410f7a_spec(6, &n05).expect("place_counters__65410f7a");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "place_counters__65410f7a", &n05).expect("dispatch"), Some(W8Bulk2942Spec::PlaceCounters65410f7a(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"destination\":\"graveyard\",\"fixed_source_sacrifice_version\":4,\"op\":\"self_zone_move\",\"origin\":\"battlefield\",\"source_form\":\"permanent\",\"source_sacrifice_reflexive_search\":{\"effects\":[{\"count\":{\"maximum\":1,\"minimum\":1},\"destination\":\"battlefield\",\"enters_tapped_override\":true,\"op\":\"search\",\"selector\":{\"subtypes_any\":[\"forest\",\"mountain\",\"plains\"],\"supertypes\":[\"basic\"],\"types\":[\"land\"]},\"shuffle_after\":true,\"zone\":\"library\"},{\"delta\":1,\"op\":\"life\",\"player\":\"$controller\"}],\"kind\":\"reflexive_trigger_program\",\"mechanic_ids\":[\"fixed-library-search-to-battlefield\",\"cr-119-life\"],\"schema_version\":2,\"target_schema\":null},\"tapped\":false}");
        let s06 = parse_self_zone_move_spec(6, &n06).expect("self_zone_move");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "self_zone_move", &n06).expect("dispatch"), Some(W8Bulk2942Spec::SelfZoneMove(ref d)) if d == &s06));
        let n07 = sample_payload("{\"controller\":\"$target.0\",\"emblem\":{\"abilities\":[{\"capabilities\":[\"life.change.effect\",\"object.emblem.compiled_abilities\",\"object.emblem.opponent_draw_loss\",\"trigger.effect.fixed_event\",\"trigger.event.normalized_card_draw\",\"trigger.placement.apnap\"],\"event\":\"card.drawn\",\"kind\":\"triggered\",\"semantic_key\":\"65481ae1-54b2-44d2-91e1-20cd486386da:trigger:front:n3:granted:emblem:1\",\"text\":\"Whenever a player draws a card, you lose 2 life.\"}],\"oracle_id\":\"65481ae1-54b2-44d2-91e1-20cd486386da\",\"schema_version\":1},\"op\":\"create_compiled_emblem\",\"opponent_draw_loss_emblem_version\":1}");
        let s07 = parse_create_compiled_emblem_spec(6, &n07).expect("create_compiled_emblem");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "create_compiled_emblem", &n07).expect("dispatch"), Some(W8Bulk2942Spec::CreateCompiledEmblem(ref d)) if d == &s07));
        let n08 = sample_payload("{\"amount\":3,\"fixed_target_controller_damage\":{\"controller_amount\":1,\"schema_version\":1,\"target_amount\":2},\"op\":\"damage_fixed_set\",\"source\":\"$source\"}");
        let s08 = parse_damage_fixed_set_654db13d_spec(6, &n08).expect("damage_fixed_set__654db13d");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "damage_fixed_set__654db13d", &n08).expect("dispatch"), Some(W8Bulk2942Spec::DamageFixedSet654db13d(ref d)) if d == &s08));
        let n09 = sample_payload("{\"card\":\"$target.0\",\"characteristics\":{\"base_power\":8,\"base_toughness\":8,\"card_types\":null,\"colors\":null,\"creature_subtypes\":null,\"keywords\":[],\"remove_all_abilities\":false,\"retain_creature_subtypes\":false,\"retain_types\":false,\"schema_version\":2},\"op\":\"apply_source_characteristics_until_end_of_turn\",\"schema_version\":2}");
        let s09 = parse_apply_source_characteristics_until_end_of_turn_65681a2a_spec(6, &n09).expect("apply_source_characteristics_until_end_of_turn__65681a2a");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "apply_source_characteristics_until_end_of_turn__65681a2a", &n09).expect("dispatch"), Some(W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn65681a2a(ref d)) if d == &s09));
        let n10 = sample_payload("{\"cost\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":3,\"R\":0,\"U\":0,\"W\":0},\"op\":\"counter_unless_pay\",\"player\":\"$target.current_controller.0\",\"schema_version\":2,\"stack\":\"$target.0\"}");
        let s10 = parse_counter_unless_pay_spec(6, &n10).expect("counter_unless_pay");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "counter_unless_pay", &n10).expect("dispatch"), Some(W8Bulk2942Spec::CounterUnlessPay(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"etb_look_top_keep_one_mill_rest\":{\"controller\":\"$controller\",\"keep_count\":1,\"look_count\":3,\"public_reveal\":false,\"remainder_destination\":\"graveyard\",\"selected_destination\":\"library_top\"},\"etb_look_top_keep_one_mill_rest_version\":1,\"op\":\"etb_look_top_keep_one_mill_rest\"}");
        let s11 = parse_etb_look_top_keep_one_mill_rest_spec(6, &n11).expect("etb_look_top_keep_one_mill_rest");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "etb_look_top_keep_one_mill_rest", &n11).expect("dispatch"), Some(W8Bulk2942Spec::EtbLookTopKeepOneMillRest(ref d)) if d == &s11));
        let n12 = sample_payload("{\"ability_fragments\":[{\"kind\":\"granted_triggered\",\"value\":{\"ability_id\":\"trigger:front:n1:granted\",\"event\":\"creature.dies.self\",\"label\":\"When this creature dies, return it to the battlefield tapped under its owner's control.\",\"schema_version\":1,\"semantic_key\":\"65756e6d-9825-4ed6-91c4-79f1e3bd4ae5:trigger:front:n1:granted\"}}],\"card\":\"$target.0\",\"op\":\"apply_source_characteristics_until_end_of_turn\",\"power\":2,\"schema_version\":9,\"toughness\":0}");
        let s12 = parse_apply_source_characteristics_until_end_of_turn_65756e6d_spec(6, &n12).expect("apply_source_characteristics_until_end_of_turn__65756e6d");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "apply_source_characteristics_until_end_of_turn__65756e6d", &n12).expect("dispatch"), Some(W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn65756e6d(ref d)) if d == &s12));
        let n13 = sample_payload("{\"condition\":{\"amount\":1,\"counter_name\":null,\"fact\":\"opponent_has_greater_metric\",\"fact_parameter\":\"life\",\"kind\":\"public_fact_at_least\",\"predicate\":null,\"quantity\":null,\"schema_version\":4},\"effects\":[{\"delta\":4,\"op\":\"life\",\"player\":\"$controller\"}],\"mechanic_ids\":[\"cr-119-life\"],\"op\":\"apply_if_public_condition\",\"player\":\"$controller\",\"prefix_mechanic_ids\":[]}");
        let s13 = parse_apply_if_public_condition_spec(6, &n13).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "apply_if_public_condition", &n13).expect("dispatch"), Some(W8Bulk2942Spec::ApplyIfPublicCondition(ref d)) if d == &s13));
        let n14 = sample_payload("{\"amount\":2,\"op\":\"damage\",\"source\":\"$source\",\"target\":\"$context.player\"}");
        let s14 = parse_damage_6579bb00_spec(6, &n14).expect("damage__6579bb00");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "damage__6579bb00", &n14).expect("dispatch"), Some(W8Bulk2942Spec::Damage6579bb00(ref d)) if d == &s14));
        let n15 = sample_payload("{\"card\":\"$target.0\",\"exile_on_graveyard\":true,\"op\":\"cast_paid_attack_graveyard_spell\",\"owner_relation\":\"you\",\"paid_relative_cast_counter_version\":1,\"player\":\"$controller\"}");
        let s15 = parse_cast_paid_attack_graveyard_spell_spec(6, &n15).expect("cast_paid_attack_graveyard_spell");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "cast_paid_attack_graveyard_spell", &n15).expect("dispatch"), Some(W8Bulk2942Spec::CastPaidAttackGraveyardSpell(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"action\":\"monstrosity\",\"amount\":3,\"op\":\"fixed_self_counter_keyword_action\",\"source\":\"$source\"}");
        let s16 = parse_fixed_self_counter_keyword_action_spec(6, &n16).expect("fixed_self_counter_keyword_action");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "fixed_self_counter_keyword_action", &n16).expect("dispatch"), Some(W8Bulk2942Spec::FixedSelfCounterKeywordAction(ref d)) if d == &s16));
        let n17 = sample_payload("{\"actor\":\"$controller\",\"count\":1,\"op\":\"return_random_graveyard_cards\",\"selection\":{\"schema_version\":1,\"subject\":\"instant or sorcery card\",\"subtype\":null}}");
        let s17 = parse_return_random_graveyard_cards_spec(6, &n17).expect("return_random_graveyard_cards");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "return_random_graveyard_cards", &n17).expect("dispatch"), Some(W8Bulk2942Spec::ReturnRandomGraveyardCards(ref d)) if d == &s17));
        let n18 = sample_payload("{\"card\":\"$target.0\",\"controller\":\"$controller\",\"op\":\"reanimate\",\"tapped\":true}");
        let s18 = parse_reanimate_spec(6, &n18).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "reanimate", &n18).expect("dispatch"), Some(W8Bulk2942Spec::Reanimate(ref d)) if d == &s18));
        let n19 = sample_payload("{\"look_count\":3,\"maximum\":1,\"minimum\":0,\"op\":\"fixed_library_selection\",\"player\":\"$controller\",\"predicate_groups\":[[{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[],\"types_any\":[\"enchantment\"],\"zones\":[\"library\"]}]],\"public_reveal\":false,\"remainder_destination\":\"library_bottom\",\"remainder_order\":\"chosen\",\"selected_reveal\":true,\"selection_policy\":\"up_to_matching\"}");
        let s19 = parse_fixed_library_selection_spec(6, &n19).expect("fixed_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "fixed_library_selection", &n19).expect("dispatch"), Some(W8Bulk2942Spec::FixedLibrarySelection(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability_id\":\"static:front:n1:flash\",\"active_zones\":[\"playable\"],\"capability_dependencies\":[\"timing.cast.printed_flash\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Anafenza, Unyielding Lineage \u{2014} Flash\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"flash\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"event\":\"cast.permission\",\"handler_id\":\"ability.static.flash.v1\",\"permission\":{\"schema_version\":1,\"scope\":\"this_face\",\"timing\":\"instant\"},\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"64bdef5546e90feb08d0f70b4e55926f32a91e27efbd35e4c9a69945f208d69f\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"01364feffbd369a16f541639f5ee7bfb2b31d6c43748a6692c939c21c2725d1f\",\"source_oracle_hash\":\"db6bc045e72586825408a2a0958e31f97bccd09add64f4400e45673441250e59\",\"source_rulings_hash\":\"646e96d1357e89b49fd9123b8e9091bcaa9751d874921e0c085cd7005f3253fc\",\"source_span\":{\"end\":5,\"line\":1,\"start\":0},\"template_id\":\"printed-flash-cast-permission-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:printed-flash-cast-permission-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"659bc01c-fa60-4d00-bdad-5bca1d2a978f:static:front:n1:flash\",\"source_span\":{\"end\":5,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"cast.permission\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"64bdef5546e90feb08d0f70b4e55926f32a91e27efbd35e4c9a69945f208d69f\",\"profile\":\"commander_review\",\"reachable\":[\"timing.cast.printed_flash\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"timing.cast.printed_flash\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s20 = parse_printed_flash_cast_permission_v1_spec(6, &n20).expect("printed-flash-cast-permission-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "printed-flash-cast-permission-v1", &n20).expect("dispatch"), Some(W8Bulk2942Spec::PrintedFlashCastPermissionV1(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"amount\":4,\"op\":\"damage\",\"source\":\"$source\",\"target\":\"$target.0\"}");
        let s21 = parse_damage_65ad90f5_spec(6, &n21).expect("damage__65ad90f5");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "damage__65ad90f5", &n21).expect("dispatch"), Some(W8Bulk2942Spec::Damage65ad90f5(ref d)) if d == &s21));
        let n22 = sample_payload("{\"op\":\"counter_stack_target\",\"stack\":\"$context.stack\"}");
        let s22 = parse_counter_stack_target_spec(6, &n22).expect("counter_stack_target");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "counter_stack_target", &n22).expect("dispatch"), Some(W8Bulk2942Spec::CounterStackTarget(ref d)) if d == &s22));
        let n23 = sample_payload("{\"base_power\":null,\"base_toughness\":null,\"card\":\"$source.zone_object\",\"keywords\":[],\"op\":\"apply_source_characteristics_until_end_of_turn\",\"power\":1,\"set_card_types\":null,\"set_colors\":null,\"set_subtypes\":null,\"toughness\":1}");
        let s23 = parse_apply_source_characteristics_until_end_of_turn_65b7a7ca_spec(6, &n23).expect("apply_source_characteristics_until_end_of_turn__65b7a7ca");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "apply_source_characteristics_until_end_of_turn__65b7a7ca", &n23).expect("dispatch"), Some(W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn65b7a7ca(ref d)) if d == &s23));
        let n24 = sample_payload("{\"amount\":3,\"controller\":\"$controller\",\"op\":\"incubate\",\"repetitions\":1,\"schema_version\":1,\"source\":\"$source\"}");
        let s24 = parse_incubate_spec(6, &n24).expect("incubate");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "incubate", &n24).expect("dispatch"), Some(W8Bulk2942Spec::Incubate(ref d)) if d == &s24));
        let n25 = sample_payload("{\"etb_each_may_discard_search_basic\":{\"card_filter\":\"basic_land\",\"controller\":\"$controller\"},\"etb_each_may_discard_search_basic_version\":1,\"op\":\"etb_each_may_discard_search_basic\"}");
        let s25 = parse_etb_each_may_discard_search_basic_spec(6, &n25).expect("etb_each_may_discard_search_basic");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "etb_each_may_discard_search_basic", &n25).expect("dispatch"), Some(W8Bulk2942Spec::EtbEachMayDiscardSearchBasic(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"card\":{\"kind\":\"source_attachment\",\"relation\":\"enchanted_object\",\"required_card_type\":\"permanent\",\"schema_version\":2},\"op\":\"modify_stats_until_end_of_turn\",\"power\":2,\"toughness\":2}");
        let s26 = parse_modify_stats_until_end_of_turn_spec(6, &n26).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "modify_stats_until_end_of_turn", &n26).expect("dispatch"), Some(W8Bulk2942Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s26));
        let n27 = sample_payload("{\"op\":\"increment_each_counter_kind_on_target\",\"schema_version\":1,\"source\":\"$source\",\"target\":\"$target.0\"}");
        let s27 = parse_increment_each_counter_kind_on_target_spec(6, &n27).expect("increment_each_counter_kind_on_target");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "increment_each_counter_kind_on_target", &n27).expect("dispatch"), Some(W8Bulk2942Spec::IncrementEachCounterKindOnTarget(ref d)) if d == &s27));
        let n28 = sample_payload("{\"characteristics\":{\"colors\":[],\"keywords\":[\"Flying\"],\"literal_token_name_version\":1,\"power\":\"1\",\"toughness\":\"1\",\"type_line\":\"Token Artifact Creature \u{2014} Thopter\"},\"controller\":\"$controller\",\"name\":\"Thopter Token\",\"op\":\"create_token\",\"quantity\":1}");
        let s28 = parse_create_token_spec(6, &n28).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "create_token", &n28).expect("dispatch"), Some(W8Bulk2942Spec::CreateToken(ref d)) if d == &s28));
        let n29 = sample_payload("{\"ability_id\":\"static:front:n2\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"continuous.attached.fixed_characteristics\",\"continuous.characteristics.fixed_public_state\",\"state_query.public_zone.condition\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Mind Carver \u{2014} Equipped creature gets +1/+0. It gets +3/+1 instead as long as an opponent has eight or more cards in their graveyard.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"condition\":{\"relation\":\"source_attached_object\",\"types_all\":[\"creature\"]},\"event\":\"characteristics.evaluate\",\"handler_id\":\"continuous.attached.fixed-characteristics.v1\",\"modifier\":{\"add_abilities\":[],\"add_ability_fragments\":[],\"add_rules_text\":[],\"base_power\":null,\"base_toughness\":null,\"color_operations\":[],\"power\":1,\"quantity\":null,\"quantity_power\":0,\"quantity_toughness\":0,\"remove_abilities\":[],\"remove_all_abilities\":false,\"toughness\":0,\"type_operations\":[]},\"schema_version\":1},{\"event\":\"characteristics.evaluate\",\"handler_id\":\"continuous.characteristics.fixed-public-state.v1\",\"modifier\":{\"add_abilities\":[],\"power\":2,\"toughness\":1},\"schema_version\":1,\"source_condition\":{\"amount\":1,\"counter_name\":null,\"fact\":\"opponent_graveyard_count_at_least\",\"fact_parameter\":\"8\",\"kind\":\"public_fact_at_least\",\"predicate\":null,\"quantity\":null,\"schema_version\":4},\"target\":{\"exclude_source\":false,\"kind\":\"attached\",\"predicate\":null,\"target_controller\":null,\"types_all\":[\"creature\"]}}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"202d1bc90f99e9b7c94d2ae8a5610e202cafd0f36ceb3dcca3b407d7b4f0471e\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"8fce750d62e6b2b61d48c29447b7b2f9bc08df183faa41bf2162e5519751a8ae\",\"source_oracle_hash\":\"962d0a9302ba0e89fb3e5263b14a2a44844e6c3e5915b92a23773226e611d91c\",\"source_rulings_hash\":\"2bf5a2b98a157d07b0a4809c1e0db099f681723b3c251f3ab795519baeee3512\",\"source_span\":{\"end\":188,\"line\":2,\"start\":70},\"template_id\":\"attached-instead-fixed-stats-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:attached-instead-fixed-stats-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"65d6eae4-4318-4dbe-af7a-9f57bb587605:static:front:n2\",\"source_span\":{\"end\":188,\"line\":2,\"start\":70},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"characteristics.evaluate\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"202d1bc90f99e9b7c94d2ae8a5610e202cafd0f36ceb3dcca3b407d7b4f0471e\",\"profile\":\"commander_review\",\"reachable\":[\"continuous.attached.fixed_characteristics\",\"continuous.characteristics.fixed_public_state\",\"continuous.characteristics.query_count_modifier\",\"state_query.permanent.public_state_predicate\",\"state_query.public_zone.condition\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"continuous.attached.fixed_characteristics\",\"continuous.characteristics.fixed_public_state\",\"state_query.public_zone.condition\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s29 = parse_attached_instead_fixed_stats_v1_spec(6, &n29).expect("attached-instead-fixed-stats-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "attached-instead-fixed-stats-v1", &n29).expect("dispatch"), Some(W8Bulk2942Spec::AttachedInsteadFixedStatsV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"ability_id\":\"static:front:n1\",\"active_zones\":[\"all\"],\"capability_dependencies\":[\"casting.cost.self_creature_type_reduction\",\"casting.cost.self_public_reduction\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Valiant Changeling \u{2014} This spell costs {1} less to cast for each creature type among creatures you control. This effect can't reduce the amount of mana this spell costs by more than {5}.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"self_cast_cost_reduction\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"event\":\"cast.cost.modify\",\"handler_id\":\"modification.cast-cost.self-creature-type-count.v1\",\"reduction\":{\"generic_per_type\":1,\"max_generic_reduction\":5,\"schema_version\":1},\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"0a1b14dc1c2619159a21a46757da3e7fe19e88838eac1a5b9b3f162e002f3b81\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"16ef99914fbeb1e276fe795c7cb6e443227053247559616162e7d265f4e480ea\",\"source_oracle_hash\":\"445e3f31b16e1450794c4233f7bfba7ba0f89fe64200bc85b1975812018ef630\",\"source_rulings_hash\":\"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\",\"source_span\":{\"end\":164,\"line\":1,\"start\":0},\"template_id\":\"self-spell-creature-type-count-discount-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:self-spell-creature-type-count-discount-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"65d9b8b6-5215-4037-8e50-e0ca80c5dc9e:static:front:n1\",\"source_span\":{\"end\":164,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"cast.cost.modify\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"0a1b14dc1c2619159a21a46757da3e7fe19e88838eac1a5b9b3f162e002f3b81\",\"profile\":\"commander_review\",\"reachable\":[\"casting.cost.self_creature_type_reduction\",\"casting.cost.self_public_reduction\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"casting.cost.self_creature_type_reduction\",\"casting.cost.self_public_reduction\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s30 = parse_self_spell_creature_type_count_discount_v1_spec(6, &n30).expect("self-spell-creature-type-count-discount-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "self-spell-creature-type-count-discount-v1", &n30).expect("dispatch"), Some(W8Bulk2942Spec::SelfSpellCreatureTypeCountDiscountV1(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"ability_id\":\"static:front:n2\",\"active_zones\":[\"all\"],\"capability_dependencies\":[\"casting.additional.paid_entry_copy\",\"casting.additional.squad_fixed_mana\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Sicarian Infiltrator \u{2014} Squad {2} (As an additional cost to cast this spell, you may pay {2} any number of times. When this creature enters, create that many tokens that are copies of it.)\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"fixed_additional_entry_copy_cost\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"event\":\"cast.cost\",\"handler_id\":\"casting.additional.paid-entry-copy.v1\",\"paid_copy\":{\"instance_id\":\"front:n2\",\"keyword\":\"squad\",\"requirements\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":2,\"R\":0,\"U\":0,\"W\":0},\"schema_version\":1},\"requires_complete_card_program\":true,\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"8d87bbc68cb7f9d14de608aad3b6689f1c04f52ac1d9f1b45b9613be33ef7a75\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"card_program_admission\":{\"material_residual_count\":0,\"oracle_ir_status\":\"exact\",\"schema_version\":1},\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"763e85f9f65950ee5547bc8f80036fdad397cc16d3439fa7a8ca52d4f4150c21\",\"source_oracle_hash\":\"6d18d7f0d89274761b970847cbd9d5299f6b90e6f03dec8161ce3661fcd2c427\",\"source_rulings_hash\":\"6253c1173c7bcac69ef2c3f7bbe42accefbea4a06d4cf99c05af54da9433f6fe\",\"source_span\":{\"end\":170,\"line\":2,\"start\":6},\"template_id\":\"paid-entry-copy-cost-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:paid-entry-copy-cost-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"65db1ec4-70b9-45f9-a2c2-01f6c8e8fd89:static:front:n2\",\"source_span\":{\"end\":170,\"line\":2,\"start\":6},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"cast.cost\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"8d87bbc68cb7f9d14de608aad3b6689f1c04f52ac1d9f1b45b9613be33ef7a75\",\"profile\":\"commander_review\",\"reachable\":[\"attachment.aura.simple_object\",\"attachment.aura.typed_restriction\",\"casting.additional.paid_entry_copy\",\"casting.additional.squad_fixed_mana\",\"permanent.transform.face_change\",\"target.revalidate_resolution\",\"token.creation.defined_transforming\",\"token.creation.fixed_copy\",\"trigger.event.normalized_public_action\",\"trigger.event.normalized_zone_change\",\"trigger.placement.apnap\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"casting.additional.paid_entry_copy\",\"casting.additional.squad_fixed_mana\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s31 = parse_paid_entry_copy_cost_v1_spec(6, &n31).expect("paid-entry-copy-cost-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "paid-entry-copy-cost-v1", &n31).expect("dispatch"), Some(W8Bulk2942Spec::PaidEntryCopyCostV1(ref d)) if d == &s31));
        let n32 = sample_payload("{\"cards\":\"$targets\",\"maximum_targets\":2,\"op\":\"return_permanent_targets_to_owner_hand\",\"target_roles\":true}");
        let s32 = parse_return_permanent_targets_to_owner_hand_spec(6, &n32).expect("return_permanent_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "return_permanent_targets_to_owner_hand", &n32).expect("dispatch"), Some(W8Bulk2942Spec::ReturnPermanentTargetsToOwnerHand(ref d)) if d == &s32));
        let n33 = sample_payload("{\"ability_id\":\"static:front:n1\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"activation.cycling.hand\",\"continuous.ability.hand_zone_cycling_grant\",\"continuous.characteristics.fixed_public_state\",\"zone.draw.library_to_hand\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Jo Grant \u{2014} Each historic card in your hand has cycling {2}{W}. ({2}{W}, Discard that card: Draw a card.)\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"current_ability_fragment_required\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"cost_text\":\"{2}{W}\",\"event\":\"characteristics.evaluate\",\"handler_id\":\"continuous.ability.hand-historic-cycling-grant.v1\",\"schema_version\":1,\"selector\":\"historic\"}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"29d2e8b611d222939b5577cc1031b95daeab0b8ad87f002957f2bc7c24a1cb39\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"5f63671a9f095e3bbb793eef128c83182a3f13a0c6003b940e81d348c495c13e\",\"source_oracle_hash\":\"d02c6fe305a894ba2f3b65e8023203f94c3441bf00eab589e029ff9e8e04427f\",\"source_rulings_hash\":\"14fdeaaa3ef2cbd6d7094a55affaa2fb6da83a0eae90ca6bded25e952a140e54\",\"source_span\":{\"end\":93,\"line\":1,\"start\":0},\"template_id\":\"fixed-hand-historic-cycling-grant-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:fixed-hand-historic-cycling-grant-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"65ea3638-1766-4096-88a8-662a0d6faf0c:static:front:n1\",\"source_span\":{\"end\":93,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"characteristics.evaluate\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"29d2e8b611d222939b5577cc1031b95daeab0b8ad87f002957f2bc7c24a1cb39\",\"profile\":\"commander_review\",\"reachable\":[\"activation.cycling.hand\",\"activation.source_zone_change.fixed\",\"continuous.ability.hand_zone_cycling_grant\",\"continuous.characteristics.fixed_public_state\",\"state_query.permanent.public_state_predicate\",\"trigger.event.normalized_zone_change\",\"zone.change.destination_replacement\",\"zone.draw.library_to_hand\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"activation.cycling.hand\",\"continuous.ability.hand_zone_cycling_grant\",\"continuous.characteristics.fixed_public_state\",\"zone.draw.library_to_hand\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s33 = parse_fixed_hand_historic_cycling_grant_v1_spec(6, &n33).expect("fixed-hand-historic-cycling-grant-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "fixed-hand-historic-cycling-grant-v1", &n33).expect("dispatch"), Some(W8Bulk2942Spec::FixedHandHistoricCyclingGrantV1(ref d)) if d == &s33));
        let n34 = sample_payload("{\"characteristics\":{\"colors\":[\"W\"],\"literal_token_name_version\":1,\"power\":\"1\",\"toughness\":\"1\",\"type_line\":\"Token Creature Enchantment \u{2014} Glimmer\"},\"declared_defender_token\":1,\"name\":\"Glimmer Token\",\"op\":\"choose_fixed_attacking_token_destinations\",\"opponent_scope\":{\"destination\":\"opponent_player\",\"schema_version\":1},\"player\":\"$controller\",\"quantity\":1,\"tapped\":true,\"token_entry_version\":3}");
        let s34 = parse_choose_fixed_attacking_token_destinations_spec(6, &n34).expect("choose_fixed_attacking_token_destinations");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "choose_fixed_attacking_token_destinations", &n34).expect("dispatch"), Some(W8Bulk2942Spec::ChooseFixedAttackingTokenDestinations(ref d)) if d == &s34));
        let n35 = sample_payload("{\"amount\":1,\"op\":\"lose_life\",\"player\":\"$context.owner\"}");
        let s35 = parse_lose_life_spec(6, &n35).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "lose_life", &n35).expect("dispatch"), Some(W8Bulk2942Spec::LoseLife(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"announced_target_count\":true,\"cards\":\"$targets\",\"maximum_targets\":{\"coefficient\":1,\"kind\":\"cast_x_effect_amount\",\"schema_version\":1},\"op\":\"return_graveyard_targets_to_owner_hand\"}");
        let s36 = parse_return_graveyard_targets_to_owner_hand_spec(6, &n36).expect("return_graveyard_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "return_graveyard_targets_to_owner_hand", &n36).expect("dispatch"), Some(W8Bulk2942Spec::ReturnGraveyardTargetsToOwnerHand(ref d)) if d == &s36));
        let n37 = sample_payload("{\"amount\":{\"binding_id\":null,\"characteristic\":null,\"coefficient\":1,\"history_fact\":null,\"kind\":\"scalar_effect_amount\",\"origin\":\"committed_event_amount\",\"schema_version\":1},\"controller\":\"$controller\",\"op\":\"create_token_then_counters\",\"schema_version\":1,\"source\":\"$source\",\"token\":{\"characteristics\":{\"colors\":[\"U\",\"G\"],\"literal_token_name_version\":1,\"power\":\"0\",\"toughness\":\"0\",\"type_line\":\"Token Creature \u{2014} Fractal\"},\"controller\":\"$controller\",\"name\":\"Fractal Token\",\"op\":\"create_token\",\"quantity\":1},\"token_mechanics\":[\"cr-111-tokens\"]}");
        let s37 = parse_create_token_then_counters_spec(6, &n37).expect("create_token_then_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "create_token_then_counters", &n37).expect("dispatch"), Some(W8Bulk2942Spec::CreateTokenThenCounters(ref d)) if d == &s37));
        let n38 = sample_payload("{\"count\":1,\"op\":\"draw\",\"player\":\"$controller\",\"private\":true}");
        let s38 = parse_draw_spec(6, &n38).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "draw", &n38).expect("dispatch"), Some(W8Bulk2942Spec::Draw(ref d)) if d == &s38));
        let n39 = sample_payload("{\"ability_id\":\"static:front:n2\",\"active_zones\":[\"all\"],\"capability_dependencies\":[\"zone.entry.color_designation_composition\",\"zone.entry.public_designation\",\"zone.entry.tapped_state\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Valgavoth's Lair \u{2014} This land enters tapped. As it enters, choose a color.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"current_ability_fragment_required\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"condition\":{\"controlled_basic_types_any\":[],\"minimum_opponents\":null},\"event\":\"zone.change\",\"handler_id\":\"replacement.zone.entry-state.v1\",\"instruction\":{\"optional_life\":0,\"tapped\":true},\"schema_version\":1,\"source_relation\":\"affected_object\",\"subject\":{\"types_all\":[]}},{\"designation\":\"color\",\"event\":\"zone.change\",\"handler_id\":\"replacement.zone.entry-designation.v1\",\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"4eb6cdae10ea3c79992a71f2b66695d52bf95f8e8793c94bdb9488804347690c\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"5d6162294e162641cf669396022c12c78227a75ef272f6f72900b8193404858d\",\"source_oracle_hash\":\"3dba1cc63d7deefe32704ddbdef1829318e298ac557df3ce38d8c4af5d7698d8\",\"source_rulings_hash\":\"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\",\"source_span\":{\"end\":63,\"line\":2,\"start\":9},\"template_id\":\"intrinsic-tapped-entry-color-composition-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:intrinsic-tapped-entry-color-composition-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"660d44a2-391a-416c-b46c-ddcc3739f527:static:front:n2\",\"source_span\":{\"end\":63,\"line\":2,\"start\":9},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"zone.change\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"4eb6cdae10ea3c79992a71f2b66695d52bf95f8e8793c94bdb9488804347690c\",\"profile\":\"commander_review\",\"reachable\":[\"zone.entry.color_designation_composition\",\"zone.entry.public_designation\",\"zone.entry.tapped_state\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"zone.entry.color_designation_composition\",\"zone.entry.public_designation\",\"zone.entry.tapped_state\"],\"trusted\":true},\"zone_permissions\":[]}");
        let s39 = parse_intrinsic_tapped_entry_color_composition_v1_spec(6, &n39).expect("intrinsic-tapped-entry-color-composition-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "intrinsic-tapped-entry-color-composition-v1", &n39).expect("dispatch"), Some(W8Bulk2942Spec::IntrinsicTappedEntryColorCompositionV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"amount\":6,\"fixed_target_controller_damage\":{\"controller_amount\":2,\"schema_version\":1,\"target_amount\":4},\"op\":\"damage_fixed_set\",\"source\":\"$source\"}");
        let s40 = parse_damage_fixed_set_660ef596_spec(6, &n40).expect("damage_fixed_set__660ef596");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "damage_fixed_set__660ef596", &n40).expect("dispatch"), Some(W8Bulk2942Spec::DamageFixedSet660ef596(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"ability_pair\":\"ability-exile:1c1d5f98acd65797c0465112\",\"linked_death_exile_return_v1\":1,\"op\":\"return_linked_exiled_objects\",\"target\":\"$target.0\"}");
        let s41 = parse_return_linked_exiled_objects_spec(6, &n41).expect("return_linked_exiled_objects");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "return_linked_exiled_objects", &n41).expect("dispatch"), Some(W8Bulk2942Spec::ReturnLinkedExiledObjects(ref d)) if d == &s41));
        let n42 = sample_payload("{\"effects\":[{\"card\":\"$target.0\",\"op\":\"grant_declaration_restriction_until_end_of_turn\",\"restriction\":{\"kind\":\"source_block_pair\",\"required\":true,\"schema_version\":2}}],\"op\":\"offer_optional_effect\",\"player\":\"$controller\"}");
        let s42 = parse_offer_optional_effect_spec(6, &n42).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "offer_optional_effect", &n42).expect("dispatch"), Some(W8Bulk2942Spec::OfferOptionalEffect(ref d)) if d == &s42));
        let n43 = sample_payload("{\"base_power\":null,\"base_toughness\":null,\"card\":\"$source.zone_object\",\"keywords\":[\"Hexproof\"],\"op\":\"apply_source_characteristics_until_end_of_turn\",\"power\":0,\"set_card_types\":null,\"set_colors\":null,\"set_subtypes\":null,\"toughness\":0}");
        let s43 = parse_apply_source_characteristics_until_end_of_turn_661b2159_spec(6, &n43).expect("apply_source_characteristics_until_end_of_turn__661b2159");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "apply_source_characteristics_until_end_of_turn__661b2159", &n43).expect("dispatch"), Some(W8Bulk2942Spec::ApplySourceCharacteristicsUntilEndOfTurn661b2159(ref d)) if d == &s43));
        let n44 = sample_payload("{\"op\":\"resolve_stack_counter_name_scan\",\"schema_version\":1,\"stack\":\"$target.0\"}");
        let s44 = parse_resolve_stack_counter_name_scan_spec(6, &n44).expect("resolve_stack_counter_name_scan");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "resolve_stack_counter_name_scan", &n44).expect("dispatch"), Some(W8Bulk2942Spec::ResolveStackCounterNameScan(ref d)) if d == &s44));
        let n45 = sample_payload("{\"copy_source\":\"$context.event_spell_copy_source\",\"op\":\"copy_stack_item\",\"stack\":\"$context.stack\"}");
        let s45 = parse_copy_stack_item_spec(6, &n45).expect("copy_stack_item");
        assert!(matches!(dispatch_w8_bulk_2_9_42(6, "copy_stack_item", &n45).expect("dispatch"), Some(W8Bulk2942Spec::CopyStackItem(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_unknown_keys_and_unmatched_family() {
        let n01 = sample_payload("{\"amount\":1,\"card\":\"$event.counter_object\",\"counter\":\"+1/+1\",\"op\":\"place_counters\",\"source\":\"$source\"}");
        assert!(parse_place_counters_652f049d_spec(5, &n01).is_err());
        assert!(dispatch_w8_bulk_2_9_42(5, "place_counters__652f049d", &n01).is_err());
        assert!(dispatch_w8_bulk_2_9_42(6, "unknown_family_not_in_w8_bulk_2_9_42", &n01).expect("ok none").is_none());
        let mut extra = n01.clone();
        extra.as_object_mut().expect("obj").insert("__unexpected__".to_string(), Value::Bool(true));
        assert!(parse_place_counters_652f049d_spec(6, &extra).is_err());
        let mut bad_tag = n01.clone();
        bad_tag.as_object_mut().expect("obj").insert("op".to_string(), Value::String("__bad__".to_string()));
        assert!(parse_place_counters_652f049d_spec(6, &bad_tag).is_err());
    }
}
