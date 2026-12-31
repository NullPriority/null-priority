//! W8_HOOKLIST:
//! Additive Wave 8X-2 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 20)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `a` or `b`,
//! sorted ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_02_bulk_2_9_20.json`).
//!
//! Covered families (45 total):
//!   1. `counter_unless_pay` (`CounterUnlessPaySpec`) — Override (a2845761-7e43-4a88-8fc2-2d95d471b00c)
//!   2. `grant_keyword_until_end_of_turn` (`GrantKeywordUntilEndOfTurnSpec`) — Helitrooper (a2900c79-8e55-49f9-b548-5890a753932e)
//!   3. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Blazing Blade Askari (a298b2aa-02e3-422a-8804-861fd6bb1068)
//!   4. `destroy` (`DestroySpec`) — Sundering Growth (a2a380d8-4df7-4357-862c-ed3fb795db6c)
//!   5. `untap` (`UntapSpec`) — Grimgrin, Corpse-Born (a2aa2c8f-7058-4020-9881-663b104ea051)
//!   6. `move` (`MoveSpec`) — Vanishment (a2ae1a1b-5c4f-46ed-90da-bd50ca914e7c)
//!   7. `damage_fixed_set` (`DamageFixedSetSpec`) — Hungry Flames (a2c00788-14e7-4ab5-8c71-2a176621a177)
//!   8. `creature_power_damage` (`CreaturePowerDamageSpec`) — Burning Anger (a2c76ac2-5ab1-450c-b64e-e9a6c4dad1ca)
//!   9. `death_return_with_counter` (`DeathReturnWithCounterSpec`) — Grazing Kelpie (a2db1035-008e-4de3-b5e5-2a0de83082b2)
//!  10. `recruit` (`RecruitSpec`) — The Queen of Dale (a2ec1dd0-86c7-423d-b562-ed95b79bf8f7)
//!  11. `resolve_library_bottom_creature_result` (`ResolveLibraryBottomCreatureResultSpec`) — Cellar Door (a2f79037-86c0-430c-ba91-62ac807a44ce)
//!  12. `static` (`StaticSpec`) — Howlpack Wolf (a2fb7d03-d6bf-4716-9ca4-bd7dbcf9ae66)
//!  13. `activated` (`ActivatedSpec`) — Murderous Betrayal (a2fe1e2b-b621-4406-b5e0-f2eebd12c2ba)
//!  14. `add_types_until_end_of_turn` (`AddTypesUntilEndOfTurnSpec`) — Valor's Flagship (a3023de2-61e7-4f46-aa4a-09d08ee7d939)
//!  15. `search` (`SearchSpec`) — Oreskos Explorer (a3055ae8-990d-495a-9cb5-971407990cfa)
//!  16. `counter_stack_target` (`CounterStackTargetSpec`) — Traumatic Visions (a30724f0-d174-408e-8baf-4bba3cbc45b5)
//!  17. `fixed_self_counter_keyword_action` (`FixedSelfCounterKeywordActionSpec`) — Crack in Time (a3099143-0146-435f-8d29-cd364aefbc2b)
//!  18. `mill` (`MillSpec`) — Memory Sluice (a30b659e-ae2b-4736-9b4f-a9805905bf75)
//!  19. `investigate_sequential` (`InvestigateSequentialSpec`) — Confirm Suspicions (a30d076b-c942-45e4-b943-3749ce955291)
//!  20. `eq` (`EqSpec`) — Black Bolt, Inhuman King (a30f30e3-dbbf-4cb2-b3d0-76f57dffb2dd)
//!  21. `variable_library_selection` (`VariableLibrarySelectionSpec`) — Gishath, Sun's Avatar (a311daab-40dc-4433-9ed8-feab7c558bbf)
//!  22. `fixed_impulse_access` (`FixedImpulseAccessSpec`) — Wiccan, Young Avenger (a317d5f4-a998-4f72-b080-5345bc7cc668)
//!  23. `draw` (`DrawSpec`) — Kishla Skimmer (a3275d80-112b-4839-a014-e44ef48d2e6b)
//!  24. `triggered` (`TriggeredSpec`) — Tin Street Hooligan (a33073bf-66c1-425b-9f25-748b343f33fe)
//!  25. `create_token` (`CreateTokenSpec`) — Tendershoot Dryad (a336c10a-b5bd-47ff-ba2d-31e27af1e15a)
//!  26. `offer_optional_effect` (`OfferOptionalEffectSpec`) — Ovalchase Daredevil (a33961bb-fff0-4f4a-aa35-f904dbf2b075)
//!  27. `tap` (`TapSpec`) — Collector's Case (a347123d-191a-4758-aab1-9cc7769eac66)
//!  28. `destroy_targets` (`DestroyTargetsSpec`) — Avalanche (a349e526-882c-454f-ba79-ad17340f8153)
//!  29. `static_component` (`StaticComponentSpec`) — Svogthos, the Restless Tomb (a34a70b8-02e5-4e8c-a9e7-b21c5a11dddf)
//!  30. `attach` (`AttachSpec`) — Cloudsteel Kirin (a34a71eb-26a4-4e37-8d3c-a0352bea491b)
//!  31. `populate` (`PopulateSpec`) — Scion of Vitu-Ghazi (a34c4d5c-6ecb-4da2-8734-a2f3d35cfe8b)
//!  32. `life` (`LifeSpec`) — Fortifying Draught (a34c78c6-ffbc-4461-a66d-1253a7aa963b)
//!  33. `place_counters` (`PlaceCountersSpec`) — Soul's Might (a3538a5e-3d08-4c61-bcb4-ef1f5e5b659d)
//!  34. `intrinsic_entry_counter` (`IntrinsicEntryCounterSpec`) — Roar of Endless Song (a3570093-3c16-42e7-a83d-2ff611a891b5)
//!  35. `damage` (`DamageSpec`) — Rebel Salvo (a35b7fd3-fdef-4414-b720-978f7ce70bff)
//!  36. `schedule_fixed_object_action` (`ScheduleFixedObjectActionSpec`) — Arrogant Bloodlord (a35e1882-b878-49cf-a06c-be12a06d4977)
//!  37. `truthy` (`TruthySpec`) — Desert's Hold (a3639381-e401-409e-8f07-0a3bc736c50d)
//!  38. `damage_each_opponent` (`DamageEachOpponentSpec`) — Grab the Prize (a37387f0-9d57-49ff-aa38-2c6b359e8916)
//!  39. `controller_source_power_entry` (`ControllerSourcePowerEntrySpec`) — Grenzo, Dungeon Warden (a374f99e-6443-486c-8026-8eba4c7e6ad7)
//!  40. `dynamic` (`DynamicSpec`) — Star-Crowned Stag (a375b739-6a6c-4e07-9b1c-a304f84ea2cc)
//!  41. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) — Lost in the Spirit World (a37adc18-ea11-4972-8d04-936cf3fe2613)
//!  42. `ne` (`NeSpec`) — Arbaaz Mir (a383ef16-1af8-4b3a-956c-c10a93768617)
//!  43. `announced_x_create_and_destroy_other_creatures` (`AnnouncedXCreateAndDestroyOtherCreaturesSpec`) — White Sun's Twilight (a38828be-781e-4340-9c6f-f40b1d34773f)
//!  44. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) — Consul's Lieutenant (a38b672f-4739-4b7e-8958-2a455510656e)
//!  45. `tap_targets` (`TapTargetsSpec`) — Floodwater Dam (a3947473-0f57-4937-bb1c-f20969144415)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_20;`
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      Route each key below to `super::w8_bulk_2_9_20::dispatch_w8_bulk_2_9_20(ctx.schema_version, key, node)`
//!      or directly to its `parse_<family>_spec(ctx.schema_version, node)`.
//!      - "counter_unless_pay" => super::w8_bulk_2_9_20::parse_counter_unless_pay_spec(ctx.schema_version, node)
//!      - "grant_keyword_until_end_of_turn" => super::w8_bulk_2_9_20::parse_grant_keyword_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_20::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_20::parse_destroy_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_2_9_20::parse_untap_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_20::parse_move_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_2_9_20::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_2_9_20::parse_creature_power_damage_spec(ctx.schema_version, node)
//!      - "death_return_with_counter" => super::w8_bulk_2_9_20::parse_death_return_with_counter_spec(ctx.schema_version, node)
//!      - "recruit" => super::w8_bulk_2_9_20::parse_recruit_spec(ctx.schema_version, node)
//!      - "resolve_library_bottom_creature_result" => super::w8_bulk_2_9_20::parse_resolve_library_bottom_creature_result_spec(ctx.schema_version, node)
//!      - "static" => super::w8_bulk_2_9_20::parse_static_spec(ctx.schema_version, node)
//!      - "activated" => super::w8_bulk_2_9_20::parse_activated_spec(ctx.schema_version, node)
//!      - "add_types_until_end_of_turn" => super::w8_bulk_2_9_20::parse_add_types_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_20::parse_search_spec(ctx.schema_version, node)
//!      - "counter_stack_target" => super::w8_bulk_2_9_20::parse_counter_stack_target_spec(ctx.schema_version, node)
//!      - "fixed_self_counter_keyword_action" => super::w8_bulk_2_9_20::parse_fixed_self_counter_keyword_action_spec(ctx.schema_version, node)
//!      - "mill" => super::w8_bulk_2_9_20::parse_mill_spec(ctx.schema_version, node)
//!      - "investigate_sequential" => super::w8_bulk_2_9_20::parse_investigate_sequential_spec(ctx.schema_version, node)
//!      - "eq" => super::w8_bulk_2_9_20::parse_eq_spec(ctx.schema_version, node)
//!      - "variable_library_selection" => super::w8_bulk_2_9_20::parse_variable_library_selection_spec(ctx.schema_version, node)
//!      - "fixed_impulse_access" => super::w8_bulk_2_9_20::parse_fixed_impulse_access_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_20::parse_draw_spec(ctx.schema_version, node)
//!      - "triggered" => super::w8_bulk_2_9_20::parse_triggered_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_20::parse_create_token_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_20::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "tap" => super::w8_bulk_2_9_20::parse_tap_spec(ctx.schema_version, node)
//!      - "destroy_targets" => super::w8_bulk_2_9_20::parse_destroy_targets_spec(ctx.schema_version, node)
//!      - "static_component" => super::w8_bulk_2_9_20::parse_static_component_spec(ctx.schema_version, node)
//!      - "attach" => super::w8_bulk_2_9_20::parse_attach_spec(ctx.schema_version, node)
//!      - "populate" => super::w8_bulk_2_9_20::parse_populate_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_20::parse_life_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_20::parse_place_counters_spec(ctx.schema_version, node)
//!      - "intrinsic_entry_counter" => super::w8_bulk_2_9_20::parse_intrinsic_entry_counter_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_20::parse_damage_spec(ctx.schema_version, node)
//!      - "schedule_fixed_object_action" => super::w8_bulk_2_9_20::parse_schedule_fixed_object_action_spec(ctx.schema_version, node)
//!      - "truthy" => super::w8_bulk_2_9_20::parse_truthy_spec(ctx.schema_version, node)
//!      - "damage_each_opponent" => super::w8_bulk_2_9_20::parse_damage_each_opponent_spec(ctx.schema_version, node)
//!      - "controller_source_power_entry" => super::w8_bulk_2_9_20::parse_controller_source_power_entry_spec(ctx.schema_version, node)
//!      - "dynamic" => super::w8_bulk_2_9_20::parse_dynamic_spec(ctx.schema_version, node)
//!      - "return_permanent_targets_to_owner_hand" => super::w8_bulk_2_9_20::parse_return_permanent_targets_to_owner_hand_spec(ctx.schema_version, node)
//!      - "ne" => super::w8_bulk_2_9_20::parse_ne_spec(ctx.schema_version, node)
//!      - "announced_x_create_and_destroy_other_creatures" => super::w8_bulk_2_9_20::parse_announced_x_create_and_destroy_other_creatures_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_2_9_20::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "tap_targets" => super::w8_bulk_2_9_20::parse_tap_targets_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_20_SCHEMA_VERSION: u16 = 6;

const K01_COUNTER_UNLESS_PAY_EXACT_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const K02_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "keyword", "op"];
const K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K04_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K05_UNTAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K06_MOVE_EXACT_KEYS: &[&str] = &["card", "destination", "op", "position"];
const K07_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const K08_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K09_DEATH_RETURN_WITH_COUNTER_EXACT_KEYS: &[&str] = &["card", "departure_counters", "entry_counter", "expected_zone_change_counter", "op", "player", "prohibited_counter", "rule_id", "source"];
const K10_RECRUIT_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K11_RESOLVE_LIBRARY_BOTTOM_CREATURE_RESULT_EXACT_KEYS: &[&str] = &["op", "player", "result", "schema_version"];
const K12_STATIC_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K13_ACTIVATED_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K14_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "types"];
const K15_SEARCH_EXACT_KEYS: &[&str] = &["bound", "count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K16_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K17_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K18_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K19_INVESTIGATE_SEQUENTIAL_EXACT_KEYS: &[&str] = &["controller", "count", "op", "schema_version"];
const K20_EQ_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K21_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["entry_tapped", "look_count", "mana_value_limit", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const K22_FIXED_IMPULSE_ACCESS_EXACT_KEYS: &[&str] = &["count", "duration", "op", "player"];
const K23_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K24_TRIGGERED_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K25_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K26_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K27_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K28_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K29_STATIC_COMPONENT_EXACT_KEYS: &[&str] = &["kind", "value"];
const K30_ATTACH_EXACT_KEYS: &[&str] = &["attachment_kind", "op", "source", "target"];
const K31_POPULATE_EXACT_KEYS: &[&str] = &["op"];
const K32_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K33_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K34_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS: &[&str] = &["amount", "counter_name", "kind", "required_type", "rule_id"];
const K35_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K36_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K37_TRUTHY_EXACT_KEYS: &[&str] = &["condition", "field", "op", "value"];
const K38_DAMAGE_EACH_OPPONENT_EXACT_KEYS: &[&str] = &["amount", "op", "paid_nonland_discard_damage", "source"];
const K39_CONTROLLER_SOURCE_POWER_ENTRY_EXACT_KEYS: &[&str] = &["kind", "source_power"];
const K40_DYNAMIC_EXACT_KEYS: &[&str] = &["blockers", "direct", "evidence_fingerprints", "fingerprint", "kind", "profiles", "reachable", "registry_fingerprints", "status", "trusted"];
const K41_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K42_NE_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K43_ANNOUNCED_X_CREATE_AND_DESTROY_OTHER_CREATURES_EXACT_KEYS: &[&str] = &["amount", "controller", "minimum", "op", "schema_version", "source", "token", "token_mechanics"];
const K44_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const K45_TAP_TARGETS_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, family: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_20_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::{family}: requires schema_version >= {MIN_W8_BULK_2_9_20_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Typed Specs (45 families, strict deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCostGENERIC {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: CounterUnlessPaySpecCostGENERIC,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpec {
    pub cost: CounterUnlessPaySpecCost,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantKeywordUntilEndOfTurnSpec {
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Vec<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpecFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_role_damage: DamageFixedSetSpecFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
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

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecruitSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveLibraryBottomCreatureResultSpecResultToken {
    pub characteristics: Map<String, Value>,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveLibraryBottomCreatureResultSpecResult {
    pub kind: String,
    pub token: ResolveLibraryBottomCreatureResultSpecResultToken,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveLibraryBottomCreatureResultSpec {
    pub op: String,
    pub player: String,
    pub result: ResolveLibraryBottomCreatureResultSpecResult,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticSpecRuntimeProvenance {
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
    pub source_span: Map<String, Value>,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: StaticSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticSpecTimingPermissions {
    pub event: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticSpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticSpec {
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
    pub runtime: StaticSpecRuntime,
    pub semantic_key: String,
    pub source_span: StaticSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: StaticSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: StaticSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecCostsFractionalLifePayment {
    pub kind: String,
    pub quantity: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecCostsMana {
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

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fractional_life_payment: ActivatedSpecCostsFractionalLifePayment,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivatedSpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecRuntimeProvenance {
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
    pub source_span: Map<String, Value>,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: ActivatedSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecTargets {
    pub categories: Vec<String>,
    pub colors_none: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecTimingPermissions {
    pub event: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: ActivatedSpecCosts,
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
    pub runtime: ActivatedSpecRuntime,
    pub semantic_key: String,
    pub source_span: ActivatedSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: ActivatedSpecTargets,
    pub timing_permissions: ActivatedSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ActivatedSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddTypesUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecBoundQuantity {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub kind: String,
    pub query: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecBound {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: SearchSpecBoundQuantity,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecCount {
    pub maximum: Option<Value>,
    pub minimum: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecSelector {
    pub subtypes_any: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub bound: SearchSpecBound,
    pub count: SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: SearchSpecSelector,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigateSequentialSpec {
    pub controller: String,
    pub count: i64,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpecLookCount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub look_count: VariableLibrarySelectionSpecLookCount,
    pub mana_value_limit: Option<Value>,
    pub maximum: String,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedImpulseAccessSpec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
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
pub struct TriggeredSpecRuntimeEventCondition {
    pub caster: String,
    pub field: String,
    pub op: String,
    pub spent_color: String,
    pub value: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpecRuntimeProvenance {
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
    pub source_span: Map<String, Value>,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: TriggeredSpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: TriggeredSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpecTargets {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpecTimingPermissions {
    pub event: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggeredSpec {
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
    pub runtime: TriggeredSpecRuntime,
    pub semantic_key: String,
    pub source_span: TriggeredSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: TriggeredSpecTargets,
    pub timing_permissions: TriggeredSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: TriggeredSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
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
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetsSpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetsSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: DestroyTargetsSpecMaximumTargets,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticComponentSpecValue {
    pub event: String,
    pub grant_timestamp: Option<Value>,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticComponentSpec {
    pub kind: String,
    pub value: StaticComponentSpecValue,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachSpec {
    pub attachment_kind: String,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PopulateSpec {
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpecAmount {
    pub binding_id: String,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: PlaceCountersSpecAmount,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpec {
    pub amount: i64,
    pub counter_name: String,
    pub kind: String,
    pub required_type: String,
    pub rule_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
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
pub struct TruthySpecCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
    pub terms: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TruthySpec {
    pub condition: TruthySpecCondition,
    pub field: String,
    pub op: String,
    pub value: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpecPaidNonlandDiscardDamage {
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpec {
    pub amount: i64,
    pub op: String,
    pub paid_nonland_discard_damage: DamageEachOpponentSpecPaidNonlandDiscardDamage,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerSourcePowerEntrySpecSourcePower {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerSourcePowerEntrySpec {
    pub kind: String,
    pub source_power: ControllerSourcePowerEntrySpecSourcePower,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicSpec {
    pub blockers: Vec<String>,
    pub direct: Vec<Value>,
    pub evidence_fingerprints: Vec<Value>,
    pub fingerprint: String,
    pub kind: String,
    pub profiles: Vec<Value>,
    pub reachable: Vec<Value>,
    pub registry_fingerprints: Vec<Value>,
    pub status: String,
    pub trusted: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NeSpec {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXCreateAndDestroyOtherCreaturesSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXCreateAndDestroyOtherCreaturesSpecTokenCharacteristics {
    pub ability_fragments: Vec<Value>,
    pub colors: Vec<Value>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXCreateAndDestroyOtherCreaturesSpecToken {
    pub characteristics: AnnouncedXCreateAndDestroyOtherCreaturesSpecTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXCreateAndDestroyOtherCreaturesSpec {
    pub amount: AnnouncedXCreateAndDestroyOtherCreaturesSpecAmount,
    pub controller: String,
    pub minimum: i64,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: AnnouncedXCreateAndDestroyOtherCreaturesSpecToken,
    pub token_mechanics: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicateStatePredicate {
    pub attacking: bool,
    pub blocking: Option<Value>,
    pub counter_name: Option<Value>,
    pub enchanted: Option<Value>,
    pub entered_this_turn: bool,
    pub equipped: Option<Value>,
    pub minimum_counter_count: Option<Value>,
    pub modified: Option<Value>,
    pub monstrous: Option<Value>,
    pub tapped: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: String,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicateStatePredicate,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub power: i64,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: TapTargetsSpecMaximumTargets,
    pub op: String,
}

// ---------------------------------------------------------------------------
// Parsers (45 public entrypoints, schema_version >= 6 gated)
// ---------------------------------------------------------------------------

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    require_schema_v6(schema_version, "counter_unless_pay")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::counter_unless_pay: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_COUNTER_UNLESS_PAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::counter_unless_pay: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_COUNTER_UNLESS_PAY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::counter_unless_pay: missing string op"))?;
    if tag_value != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::counter_unless_pay: expected op counter_unless_pay, got {tag_value}"
        )));
    }
    serde_json::from_value::<CounterUnlessPaySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::counter_unless_pay: invalid spec: {err}"))
    })
}

pub fn parse_grant_keyword_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantKeywordUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "grant_keyword_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::grant_keyword_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::grant_keyword_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::grant_keyword_until_end_of_turn: missing string op"))?;
    if tag_value != "grant_keyword_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::grant_keyword_until_end_of_turn: expected op grant_keyword_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<GrantKeywordUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::grant_keyword_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "apply_source_characteristics_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::apply_source_characteristics_until_end_of_turn: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    require_schema_v6(schema_version, "destroy")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_DESTROY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::destroy: missing string op"))?;
    if tag_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::destroy: expected op destroy, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::destroy: invalid spec: {err}"))
    })
}

pub fn parse_untap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UntapSpec> {
    require_schema_v6(schema_version, "untap")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::untap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_UNTAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::untap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_UNTAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::untap: missing string op"))?;
    if tag_value != "untap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::untap: expected op untap, got {tag_value}"
        )));
    }
    serde_json::from_value::<UntapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::untap: invalid spec: {err}"))
    })
}

pub fn parse_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpec> {
    require_schema_v6(schema_version, "move")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_MOVE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::move: missing string op"))?;
    if tag_value != "move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::move: expected op move, got {tag_value}"
        )));
    }
    serde_json::from_value::<MoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::move: invalid spec: {err}"))
    })
}

pub fn parse_damage_fixed_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSetSpec> {
    require_schema_v6(schema_version, "damage_fixed_set")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::damage_fixed_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::damage_fixed_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_DAMAGE_FIXED_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::damage_fixed_set: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::damage_fixed_set: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageFixedSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::damage_fixed_set: invalid spec: {err}"))
    })
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    require_schema_v6(schema_version, "creature_power_damage")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::creature_power_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::creature_power_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_CREATURE_POWER_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::creature_power_damage: missing string op"))?;
    if tag_value != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::creature_power_damage: expected op creature_power_damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreaturePowerDamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::creature_power_damage: invalid spec: {err}"))
    })
}

pub fn parse_death_return_with_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DeathReturnWithCounterSpec> {
    require_schema_v6(schema_version, "death_return_with_counter")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::death_return_with_counter: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_DEATH_RETURN_WITH_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::death_return_with_counter: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_DEATH_RETURN_WITH_COUNTER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::death_return_with_counter: missing string op"))?;
    if tag_value != "death_return_with_counter" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::death_return_with_counter: expected op death_return_with_counter, got {tag_value}"
        )));
    }
    serde_json::from_value::<DeathReturnWithCounterSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::death_return_with_counter: invalid spec: {err}"))
    })
}

pub fn parse_recruit_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RecruitSpec> {
    require_schema_v6(schema_version, "recruit")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::recruit: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_RECRUIT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::recruit: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_RECRUIT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::recruit: missing string op"))?;
    if tag_value != "recruit" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::recruit: expected op recruit, got {tag_value}"
        )));
    }
    serde_json::from_value::<RecruitSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::recruit: invalid spec: {err}"))
    })
}

pub fn parse_resolve_library_bottom_creature_result_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ResolveLibraryBottomCreatureResultSpec> {
    require_schema_v6(schema_version, "resolve_library_bottom_creature_result")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::resolve_library_bottom_creature_result: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_RESOLVE_LIBRARY_BOTTOM_CREATURE_RESULT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::resolve_library_bottom_creature_result: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_RESOLVE_LIBRARY_BOTTOM_CREATURE_RESULT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::resolve_library_bottom_creature_result: missing string op"))?;
    if tag_value != "resolve_library_bottom_creature_result" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::resolve_library_bottom_creature_result: expected op resolve_library_bottom_creature_result, got {tag_value}"
        )));
    }
    serde_json::from_value::<ResolveLibraryBottomCreatureResultSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::resolve_library_bottom_creature_result: invalid spec: {err}"))
    })
}

pub fn parse_static_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<StaticSpec> {
    require_schema_v6(schema_version, "static")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::static: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_STATIC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::static: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_STATIC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::static: missing string kind"))?;
    if tag_value != "static" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::static: expected kind static, got {tag_value}"
        )));
    }
    serde_json::from_value::<StaticSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::static: invalid spec: {err}"))
    })
}

pub fn parse_activated_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivatedSpec> {
    require_schema_v6(schema_version, "activated")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::activated: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_ACTIVATED_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::activated: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_ACTIVATED_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::activated: missing string kind"))?;
    if tag_value != "activated" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::activated: expected kind activated, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivatedSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::activated: invalid spec: {err}"))
    })
}

pub fn parse_add_types_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "add_types_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::add_types_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::add_types_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::add_types_until_end_of_turn: missing string op"))?;
    if tag_value != "add_types_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::add_types_until_end_of_turn: expected op add_types_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<AddTypesUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::add_types_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchSpec> {
    require_schema_v6(schema_version, "search")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::search: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::search: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_SEARCH_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::search: missing string op"))?;
    if tag_value != "search" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::search: expected op search, got {tag_value}"
        )));
    }
    serde_json::from_value::<SearchSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::search: invalid spec: {err}"))
    })
}

pub fn parse_counter_stack_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterStackTargetSpec> {
    require_schema_v6(schema_version, "counter_stack_target")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::counter_stack_target: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::counter_stack_target: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_COUNTER_STACK_TARGET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::counter_stack_target: missing string op"))?;
    if tag_value != "counter_stack_target" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::counter_stack_target: expected op counter_stack_target, got {tag_value}"
        )));
    }
    serde_json::from_value::<CounterStackTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::counter_stack_target: invalid spec: {err}"))
    })
}

pub fn parse_fixed_self_counter_keyword_action_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    require_schema_v6(schema_version, "fixed_self_counter_keyword_action")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::fixed_self_counter_keyword_action: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::fixed_self_counter_keyword_action: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::fixed_self_counter_keyword_action: missing string op"))?;
    if tag_value != "fixed_self_counter_keyword_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::fixed_self_counter_keyword_action: expected op fixed_self_counter_keyword_action, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedSelfCounterKeywordActionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::fixed_self_counter_keyword_action: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    require_schema_v6(schema_version, "mill")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::mill: invalid spec: {err}"))
    })
}

pub fn parse_investigate_sequential_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<InvestigateSequentialSpec> {
    require_schema_v6(schema_version, "investigate_sequential")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::investigate_sequential: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_INVESTIGATE_SEQUENTIAL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::investigate_sequential: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_INVESTIGATE_SEQUENTIAL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::investigate_sequential: missing string op"))?;
    if tag_value != "investigate_sequential" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::investigate_sequential: expected op investigate_sequential, got {tag_value}"
        )));
    }
    serde_json::from_value::<InvestigateSequentialSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::investigate_sequential: invalid spec: {err}"))
    })
}

pub fn parse_eq_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec> {
    require_schema_v6(schema_version, "eq")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::eq: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_EQ_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::eq: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_EQ_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::eq: missing string op"))?;
    if tag_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::eq: expected op eq, got {tag_value}"
        )));
    }
    serde_json::from_value::<EqSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::eq: invalid spec: {err}"))
    })
}

pub fn parse_variable_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<VariableLibrarySelectionSpec> {
    require_schema_v6(schema_version, "variable_library_selection")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::variable_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::variable_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::variable_library_selection: missing string op"))?;
    if tag_value != "variable_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::variable_library_selection: expected op variable_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<VariableLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::variable_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_fixed_impulse_access_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedImpulseAccessSpec> {
    require_schema_v6(schema_version, "fixed_impulse_access")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::fixed_impulse_access: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_FIXED_IMPULSE_ACCESS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::fixed_impulse_access: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_FIXED_IMPULSE_ACCESS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::fixed_impulse_access: missing string op"))?;
    if tag_value != "fixed_impulse_access" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::fixed_impulse_access: expected op fixed_impulse_access, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedImpulseAccessSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::fixed_impulse_access: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    require_schema_v6(schema_version, "draw")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_DRAW_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::draw: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::draw: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::draw: invalid spec: {err}"))
    })
}

pub fn parse_triggered_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TriggeredSpec> {
    require_schema_v6(schema_version, "triggered")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::triggered: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_TRIGGERED_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::triggered: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_TRIGGERED_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::triggered: missing string kind"))?;
    if tag_value != "triggered" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::triggered: expected kind triggered, got {tag_value}"
        )));
    }
    serde_json::from_value::<TriggeredSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::triggered: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    require_schema_v6(schema_version, "create_token")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::create_token: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::create_token: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::create_token: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    require_schema_v6(schema_version, "offer_optional_effect")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_tap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapSpec> {
    require_schema_v6(schema_version, "tap")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::tap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_TAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::tap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_TAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::tap: missing string op"))?;
    if tag_value != "tap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::tap: expected op tap, got {tag_value}"
        )));
    }
    serde_json::from_value::<TapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::tap: invalid spec: {err}"))
    })
}

pub fn parse_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyTargetsSpec> {
    require_schema_v6(schema_version, "destroy_targets")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::destroy_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::destroy_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_DESTROY_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::destroy_targets: missing string op"))?;
    if tag_value != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::destroy_targets: expected op destroy_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroyTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::destroy_targets: invalid spec: {err}"))
    })
}

pub fn parse_static_component_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<StaticComponentSpec> {
    require_schema_v6(schema_version, "static_component")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::static_component: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_STATIC_COMPONENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::static_component: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_STATIC_COMPONENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::static_component: missing string kind"))?;
    if tag_value != "static_component" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::static_component: expected kind static_component, got {tag_value}"
        )));
    }
    serde_json::from_value::<StaticComponentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::static_component: invalid spec: {err}"))
    })
}

pub fn parse_attach_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttachSpec> {
    require_schema_v6(schema_version, "attach")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::attach: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_ATTACH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::attach: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_ATTACH_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::attach: missing string op"))?;
    if tag_value != "attach" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::attach: expected op attach, got {tag_value}"
        )));
    }
    serde_json::from_value::<AttachSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::attach: invalid spec: {err}"))
    })
}

pub fn parse_populate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PopulateSpec> {
    require_schema_v6(schema_version, "populate")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::populate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_POPULATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::populate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_POPULATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::populate: missing string op"))?;
    if tag_value != "populate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::populate: expected op populate, got {tag_value}"
        )));
    }
    serde_json::from_value::<PopulateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::populate: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    require_schema_v6(schema_version, "life")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::life: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::life: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::life: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    require_schema_v6(schema_version, "place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::place_counters: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::place_counters: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_intrinsic_entry_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicEntryCounterSpec> {
    require_schema_v6(schema_version, "intrinsic_entry_counter")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::intrinsic_entry_counter: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::intrinsic_entry_counter: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::intrinsic_entry_counter: missing string kind"))?;
    if tag_value != "intrinsic_entry_counter" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::intrinsic_entry_counter: expected kind intrinsic_entry_counter, got {tag_value}"
        )));
    }
    serde_json::from_value::<IntrinsicEntryCounterSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::intrinsic_entry_counter: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    require_schema_v6(schema_version, "damage")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::damage: invalid spec: {err}"))
    })
}

pub fn parse_schedule_fixed_object_action_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    require_schema_v6(schema_version, "schedule_fixed_object_action")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::schedule_fixed_object_action: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::schedule_fixed_object_action: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::schedule_fixed_object_action: missing string op"))?;
    if tag_value != "schedule_fixed_object_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::schedule_fixed_object_action: expected op schedule_fixed_object_action, got {tag_value}"
        )));
    }
    serde_json::from_value::<ScheduleFixedObjectActionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::schedule_fixed_object_action: invalid spec: {err}"))
    })
}

pub fn parse_truthy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TruthySpec> {
    require_schema_v6(schema_version, "truthy")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::truthy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_TRUTHY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::truthy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_TRUTHY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::truthy: missing string op"))?;
    if tag_value != "truthy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::truthy: expected op truthy, got {tag_value}"
        )));
    }
    serde_json::from_value::<TruthySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::truthy: invalid spec: {err}"))
    })
}

pub fn parse_damage_each_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageEachOpponentSpec> {
    require_schema_v6(schema_version, "damage_each_opponent")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::damage_each_opponent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_DAMAGE_EACH_OPPONENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::damage_each_opponent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_DAMAGE_EACH_OPPONENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::damage_each_opponent: missing string op"))?;
    if tag_value != "damage_each_opponent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::damage_each_opponent: expected op damage_each_opponent, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageEachOpponentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::damage_each_opponent: invalid spec: {err}"))
    })
}

pub fn parse_controller_source_power_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ControllerSourcePowerEntrySpec> {
    require_schema_v6(schema_version, "controller_source_power_entry")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::controller_source_power_entry: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_CONTROLLER_SOURCE_POWER_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::controller_source_power_entry: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_CONTROLLER_SOURCE_POWER_ENTRY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::controller_source_power_entry: missing string kind"))?;
    if tag_value != "controller_source_power_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::controller_source_power_entry: expected kind controller_source_power_entry, got {tag_value}"
        )));
    }
    serde_json::from_value::<ControllerSourcePowerEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::controller_source_power_entry: invalid spec: {err}"))
    })
}

pub fn parse_dynamic_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DynamicSpec> {
    require_schema_v6(schema_version, "dynamic")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::dynamic: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_DYNAMIC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::dynamic: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_DYNAMIC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::dynamic: missing string kind"))?;
    if tag_value != "dynamic" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::dynamic: expected kind dynamic, got {tag_value}"
        )));
    }
    serde_json::from_value::<DynamicSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::dynamic: invalid spec: {err}"))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    require_schema_v6(schema_version, "return_permanent_targets_to_owner_hand")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::return_permanent_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::return_permanent_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::return_permanent_targets_to_owner_hand: missing string op"))?;
    if tag_value != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::return_permanent_targets_to_owner_hand: expected op return_permanent_targets_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnPermanentTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::return_permanent_targets_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_ne_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<NeSpec> {
    require_schema_v6(schema_version, "ne")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::ne: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_NE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::ne: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_NE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::ne: missing string op"))?;
    if tag_value != "ne" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::ne: expected op ne, got {tag_value}"
        )));
    }
    serde_json::from_value::<NeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::ne: invalid spec: {err}"))
    })
}

pub fn parse_announced_x_create_and_destroy_other_creatures_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AnnouncedXCreateAndDestroyOtherCreaturesSpec> {
    require_schema_v6(schema_version, "announced_x_create_and_destroy_other_creatures")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::announced_x_create_and_destroy_other_creatures: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_ANNOUNCED_X_CREATE_AND_DESTROY_OTHER_CREATURES_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::announced_x_create_and_destroy_other_creatures: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_ANNOUNCED_X_CREATE_AND_DESTROY_OTHER_CREATURES_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::announced_x_create_and_destroy_other_creatures: missing string op"))?;
    if tag_value != "announced_x_create_and_destroy_other_creatures" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::announced_x_create_and_destroy_other_creatures: expected op announced_x_create_and_destroy_other_creatures, got {tag_value}"
        )));
    }
    serde_json::from_value::<AnnouncedXCreateAndDestroyOtherCreaturesSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::announced_x_create_and_destroy_other_creatures: invalid spec: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "modify_all_matching_permanents_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::modify_all_matching_permanents_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::modify_all_matching_permanents_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::modify_all_matching_permanents_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::modify_all_matching_permanents_until_end_of_turn: expected op modify_all_matching_permanents_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyAllMatchingPermanentsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::modify_all_matching_permanents_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_tap_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapTargetsSpec> {
    require_schema_v6(schema_version, "tap_targets")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_20::tap_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_TAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::tap_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_TAP_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_20::tap_targets: missing string op"))?;
    if tag_value != "tap_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_20::tap_targets: expected op tap_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<TapTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_20::tap_targets: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unified Dispatch
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2920Spec {
    CounterUnlessPay(CounterUnlessPaySpec),
    GrantKeywordUntilEndOfTurn(GrantKeywordUntilEndOfTurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    Destroy(DestroySpec),
    Untap(UntapSpec),
    Move(MoveSpec),
    DamageFixedSet(DamageFixedSetSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    DeathReturnWithCounter(DeathReturnWithCounterSpec),
    Recruit(RecruitSpec),
    ResolveLibraryBottomCreatureResult(ResolveLibraryBottomCreatureResultSpec),
    Static(StaticSpec),
    Activated(ActivatedSpec),
    AddTypesUntilEndOfTurn(AddTypesUntilEndOfTurnSpec),
    Search(SearchSpec),
    CounterStackTarget(CounterStackTargetSpec),
    FixedSelfCounterKeywordAction(FixedSelfCounterKeywordActionSpec),
    Mill(MillSpec),
    InvestigateSequential(InvestigateSequentialSpec),
    Eq(EqSpec),
    VariableLibrarySelection(VariableLibrarySelectionSpec),
    FixedImpulseAccess(FixedImpulseAccessSpec),
    Draw(DrawSpec),
    Triggered(TriggeredSpec),
    CreateToken(CreateTokenSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    Tap(TapSpec),
    DestroyTargets(DestroyTargetsSpec),
    StaticComponent(StaticComponentSpec),
    Attach(AttachSpec),
    Populate(PopulateSpec),
    Life(LifeSpec),
    PlaceCounters(PlaceCountersSpec),
    IntrinsicEntryCounter(IntrinsicEntryCounterSpec),
    Damage(DamageSpec),
    ScheduleFixedObjectAction(ScheduleFixedObjectActionSpec),
    Truthy(TruthySpec),
    DamageEachOpponent(DamageEachOpponentSpec),
    ControllerSourcePowerEntry(ControllerSourcePowerEntrySpec),
    Dynamic(DynamicSpec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    Ne(NeSpec),
    AnnouncedXCreateAndDestroyOtherCreatures(AnnouncedXCreateAndDestroyOtherCreaturesSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    TapTargets(TapTargetsSpec),
}

pub fn dispatch_w8_bulk_2_9_20(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2920Spec>> {
    require_schema_v6(schema_version, key)?;
    let parsed = match key {
        "counter_unless_pay" => W8Bulk2920Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, value)?),
        "grant_keyword_until_end_of_turn" => W8Bulk2920Spec::GrantKeywordUntilEndOfTurn(parse_grant_keyword_until_end_of_turn_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2920Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "destroy" => W8Bulk2920Spec::Destroy(parse_destroy_spec(schema_version, value)?),
        "untap" => W8Bulk2920Spec::Untap(parse_untap_spec(schema_version, value)?),
        "move" => W8Bulk2920Spec::Move(parse_move_spec(schema_version, value)?),
        "damage_fixed_set" => W8Bulk2920Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?),
        "creature_power_damage" => W8Bulk2920Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, value)?),
        "death_return_with_counter" => W8Bulk2920Spec::DeathReturnWithCounter(parse_death_return_with_counter_spec(schema_version, value)?),
        "recruit" => W8Bulk2920Spec::Recruit(parse_recruit_spec(schema_version, value)?),
        "resolve_library_bottom_creature_result" => W8Bulk2920Spec::ResolveLibraryBottomCreatureResult(parse_resolve_library_bottom_creature_result_spec(schema_version, value)?),
        "static" => W8Bulk2920Spec::Static(parse_static_spec(schema_version, value)?),
        "activated" => W8Bulk2920Spec::Activated(parse_activated_spec(schema_version, value)?),
        "add_types_until_end_of_turn" => W8Bulk2920Spec::AddTypesUntilEndOfTurn(parse_add_types_until_end_of_turn_spec(schema_version, value)?),
        "search" => W8Bulk2920Spec::Search(parse_search_spec(schema_version, value)?),
        "counter_stack_target" => W8Bulk2920Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, value)?),
        "fixed_self_counter_keyword_action" => W8Bulk2920Spec::FixedSelfCounterKeywordAction(parse_fixed_self_counter_keyword_action_spec(schema_version, value)?),
        "mill" => W8Bulk2920Spec::Mill(parse_mill_spec(schema_version, value)?),
        "investigate_sequential" => W8Bulk2920Spec::InvestigateSequential(parse_investigate_sequential_spec(schema_version, value)?),
        "eq" => W8Bulk2920Spec::Eq(parse_eq_spec(schema_version, value)?),
        "variable_library_selection" => W8Bulk2920Spec::VariableLibrarySelection(parse_variable_library_selection_spec(schema_version, value)?),
        "fixed_impulse_access" => W8Bulk2920Spec::FixedImpulseAccess(parse_fixed_impulse_access_spec(schema_version, value)?),
        "draw" => W8Bulk2920Spec::Draw(parse_draw_spec(schema_version, value)?),
        "triggered" => W8Bulk2920Spec::Triggered(parse_triggered_spec(schema_version, value)?),
        "create_token" => W8Bulk2920Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "offer_optional_effect" => W8Bulk2920Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?),
        "tap" => W8Bulk2920Spec::Tap(parse_tap_spec(schema_version, value)?),
        "destroy_targets" => W8Bulk2920Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, value)?),
        "static_component" => W8Bulk2920Spec::StaticComponent(parse_static_component_spec(schema_version, value)?),
        "attach" => W8Bulk2920Spec::Attach(parse_attach_spec(schema_version, value)?),
        "populate" => W8Bulk2920Spec::Populate(parse_populate_spec(schema_version, value)?),
        "life" => W8Bulk2920Spec::Life(parse_life_spec(schema_version, value)?),
        "place_counters" => W8Bulk2920Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "intrinsic_entry_counter" => W8Bulk2920Spec::IntrinsicEntryCounter(parse_intrinsic_entry_counter_spec(schema_version, value)?),
        "damage" => W8Bulk2920Spec::Damage(parse_damage_spec(schema_version, value)?),
        "schedule_fixed_object_action" => W8Bulk2920Spec::ScheduleFixedObjectAction(parse_schedule_fixed_object_action_spec(schema_version, value)?),
        "truthy" => W8Bulk2920Spec::Truthy(parse_truthy_spec(schema_version, value)?),
        "damage_each_opponent" => W8Bulk2920Spec::DamageEachOpponent(parse_damage_each_opponent_spec(schema_version, value)?),
        "controller_source_power_entry" => W8Bulk2920Spec::ControllerSourcePowerEntry(parse_controller_source_power_entry_spec(schema_version, value)?),
        "dynamic" => W8Bulk2920Spec::Dynamic(parse_dynamic_spec(schema_version, value)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2920Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, value)?),
        "ne" => W8Bulk2920Spec::Ne(parse_ne_spec(schema_version, value)?),
        "announced_x_create_and_destroy_other_creatures" => W8Bulk2920Spec::AnnouncedXCreateAndDestroyOtherCreatures(parse_announced_x_create_and_destroy_other_creatures_spec(schema_version, value)?),
        "modify_all_matching_permanents_until_end_of_turn" => W8Bulk2920Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, value)?),
        "tap_targets" => W8Bulk2920Spec::TapTargets(parse_tap_targets_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families & negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_group_01_to_05() {
        let n1: Value = serde_json::from_str(r#"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1}, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target.current_controller.0", "schema_version": 3, "stack": "$target.0"}"#).expect("valid json");
        let s1 = parse_counter_unless_pay_spec(6, &n1).expect("counter_unless_pay");
        assert_eq!(s1.op, "counter_unless_pay");
        let d1 = dispatch_w8_bulk_2_9_20(6, "counter_unless_pay", &n1).expect("dispatch ok");
        assert!(matches!(d1, Some(W8Bulk2920Spec::CounterUnlessPay(_))));
        let n2: Value = serde_json::from_str(r#"{"card": "$target.0", "keyword": "Flying", "op": "grant_keyword_until_end_of_turn"}"#).expect("valid json");
        let s2 = parse_grant_keyword_until_end_of_turn_spec(6, &n2).expect("grant_keyword_until_end_of_turn");
        assert_eq!(s2.op, "grant_keyword_until_end_of_turn");
        let d2 = dispatch_w8_bulk_2_9_20(6, "grant_keyword_until_end_of_turn", &n2).expect("dispatch ok");
        assert!(matches!(d2, Some(W8Bulk2920Spec::GrantKeywordUntilEndOfTurn(_))));
        let n3: Value = serde_json::from_str(r#"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "set_card_types": null, "set_colors": [], "set_subtypes": null, "toughness": 0}"#).expect("valid json");
        let s3 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n3).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s3.op, "apply_source_characteristics_until_end_of_turn");
        let d3 = dispatch_w8_bulk_2_9_20(6, "apply_source_characteristics_until_end_of_turn", &n3).expect("dispatch ok");
        assert!(matches!(d3, Some(W8Bulk2920Spec::ApplySourceCharacteristicsUntilEndOfTurn(_))));
        let n4: Value = serde_json::from_str(r#"{"card": "$target.0", "op": "destroy"}"#).expect("valid json");
        let s4 = parse_destroy_spec(6, &n4).expect("destroy");
        assert_eq!(s4.op, "destroy");
        let d4 = dispatch_w8_bulk_2_9_20(6, "destroy", &n4).expect("dispatch ok");
        assert!(matches!(d4, Some(W8Bulk2920Spec::Destroy(_))));
        let n5: Value = serde_json::from_str(r#"{"card": "$source.zone_object", "op": "untap"}"#).expect("valid json");
        let s5 = parse_untap_spec(6, &n5).expect("untap");
        assert_eq!(s5.op, "untap");
        let d5 = dispatch_w8_bulk_2_9_20(6, "untap", &n5).expect("dispatch ok");
        assert!(matches!(d5, Some(W8Bulk2920Spec::Untap(_))));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6: Value = serde_json::from_str(r#"{"card": "$target.0", "destination": "library", "op": "move", "position": "top"}"#).expect("valid json");
        let s6 = parse_move_spec(6, &n6).expect("move");
        assert_eq!(s6.op, "move");
        let d6 = dispatch_w8_bulk_2_9_20(6, "move", &n6).expect("dispatch ok");
        assert!(matches!(d6, Some(W8Bulk2920Spec::Move(_))));
        let n7: Value = serde_json::from_str(r#"{"amount": 5, "fixed_target_role_damage": {"amounts": [3, 2], "maximums": [1, 1], "minimums": [1, 1], "schema_version": 1}, "op": "damage_fixed_set", "source": "$source"}"#).expect("valid json");
        let s7 = parse_damage_fixed_set_spec(6, &n7).expect("damage_fixed_set");
        assert_eq!(s7.op, "damage_fixed_set");
        let d7 = dispatch_w8_bulk_2_9_20(6, "damage_fixed_set", &n7).expect("dispatch ok");
        assert!(matches!(d7, Some(W8Bulk2920Spec::DamageFixedSet(_))));
        let n8: Value = serde_json::from_str(r#"{"kind": "bite", "op": "creature_power_damage", "source": "$source", "source_lki": "$context.creature_power_damage_source_lki", "target": "$target.0", "target_must_be_creature": false}"#).expect("valid json");
        let s8 = parse_creature_power_damage_spec(6, &n8).expect("creature_power_damage");
        assert_eq!(s8.op, "creature_power_damage");
        let d8 = dispatch_w8_bulk_2_9_20(6, "creature_power_damage", &n8).expect("dispatch ok");
        assert!(matches!(d8, Some(W8Bulk2920Spec::CreaturePowerDamage(_))));
        let n9: Value = serde_json::from_str(r#"{"card": "$source", "departure_counters": "$context.death_return_counter_snapshot", "entry_counter": "-1/-1", "expected_zone_change_counter": "$context.card_zone_change_counter", "op": "death_return_with_counter", "player": "$controller", "prohibited_counter": "-1/-1", "rule_id": "702.79a", "source": "$stack"}"#).expect("valid json");
        let s9 = parse_death_return_with_counter_spec(6, &n9).expect("death_return_with_counter");
        assert_eq!(s9.op, "death_return_with_counter");
        let d9 = dispatch_w8_bulk_2_9_20(6, "death_return_with_counter", &n9).expect("dispatch ok");
        assert!(matches!(d9, Some(W8Bulk2920Spec::DeathReturnWithCounter(_))));
        let n10: Value = serde_json::from_str(r#"{"op": "recruit", "player": "$controller", "version": 2}"#).expect("valid json");
        let s10 = parse_recruit_spec(6, &n10).expect("recruit");
        assert_eq!(s10.op, "recruit");
        let d10 = dispatch_w8_bulk_2_9_20(6, "recruit", &n10).expect("dispatch ok");
        assert!(matches!(d10, Some(W8Bulk2920Spec::Recruit(_))));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str(r#"{"op": "resolve_library_bottom_creature_result", "player": "$target.0", "result": {"kind": "target_player_creature_token", "token": {"characteristics": {"colors": ["B"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Creature \u2014 Zombie"}, "controller": "$controller", "name": "Zombie Token", "op": "create_token", "quantity": 1}}, "schema_version": 1}"#).expect("valid json");
        let s11 = parse_resolve_library_bottom_creature_result_spec(6, &n11).expect("resolve_library_bottom_creature_result");
        assert_eq!(s11.op, "resolve_library_bottom_creature_result");
        let d11 = dispatch_w8_bulk_2_9_20(6, "resolve_library_bottom_creature_result", &n11).expect("dispatch ok");
        assert!(matches!(d11, Some(W8Bulk2920Spec::ResolveLibraryBottomCreatureResult(_))));
        let n12: Value = serde_json::from_str(r#"{"ability_id": "static:front:n1", "active_zones": ["battlefield"], "capability_dependencies": ["combat.declaration.typed_components"], "choices": [], "continuous_effects": [{"effect_nodes": []}], "copy_behavior": [], "costs": null, "delayed_effects": [], "durations": [], "effect_nodes": [], "face_id": "front", "kind": "static", "label": "Howlpack Wolf \u2014 This creature can't block unless you control another Wolf or Werewolf.", "linked_ability_ids": [], "modes": [], "prevention_effects": [], "replacement_effects": [], "residual_ids": [], "runtime": {"coverage": ["generated_oracle_ir", "runtime_static_handler", "cr-509-declare-blockers-step"], "destination": null, "event_condition": null, "handlers": [{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"compare_player": null, "exclude_source": true, "kind": "battlefield_count", "maximum": null, "minimum": 1, "player": "source_controller", "predicates_any": [{"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": ["Wolf"], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": ["Werewolf"], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}]}, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-controller-battlefield-block-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}], "notes": "", "provenance": {"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "2616a8ac21807f4e61b108351463aaec60a6aacd4ee1e3b9a3b1d7c9f1965a68", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "8e41130805125a0c77b919b24bd5e62aaf745093bdad06cf4739233b9a7c1883", "source_oracle_hash": "e11af858e2339a92b884720e508f1ed305b1718cde59f631e95e59d2b7e19f8a", "source_rulings_hash": "10b2b2d976bd9fa22f64bf49602954a20a3598093c19fbe6c93653b3352fb875", "source_span": {"end": 70, "line": 1, "start": 0}, "template_id": "intrinsic-controller-battlefield-block-unless-v1"}, "requires_arbiter": false, "semantic_schema_version": 3, "tests": ["oracle_template:intrinsic-controller-battlefield-block-unless-v1"], "trust_level": "trusted", "version": 1}, "semantic_key": "a2fb7d03-d6bf-4716-9ca4-bd7dbcf9ae66:static:front:n1", "source_span": {"end": 70, "line": 1, "start": 0}, "static_effects": [{"effect_nodes": []}], "targets": null, "timing_permissions": {"event": "combat.declaration"}, "triggers": [], "trust_closure": {"blockers": [], "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9", "fingerprint": "2616a8ac21807f4e61b108351463aaec60a6aacd4ee1e3b9a3b1d7c9f1965a68", "profile": "commander_review", "reachable": ["combat.declaration.typed_components"], "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "requested": ["combat.declaration.typed_components"], "trusted": true}, "zone_permissions": []}"#).expect("valid json");
        let s12 = parse_static_spec(6, &n12).expect("static");
        assert_eq!(s12.kind, "static");
        let d12 = dispatch_w8_bulk_2_9_20(6, "static", &n12).expect("dispatch ok");
        assert!(matches!(d12, Some(W8Bulk2920Spec::Static(_))));
        let n13: Value = serde_json::from_str(r#"{"ability_id": "ability:ab1", "active_zones": ["battlefield"], "capability_dependencies": ["cost.life.half_current_resolution", "permanent.destroy.effect", "permanent.destroy.regeneration_prohibition", "target.permanent.characteristic_predicate", "target.revalidate_resolution"], "choices": [], "continuous_effects": [], "copy_behavior": [], "costs": {"choices": [], "complex_symbols": [], "discard_source": false, "energy_payment": 0, "exile_source": false, "fractional_life_payment": {"kind": "half_current_payer_life", "quantity": {"divisor": 2, "kind": "half_quantity", "rounding": "up", "schema_version": 1}, "schema_version": 1}, "life_payment": 0, "loyalty_delta": null, "mana": {"B": 2, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "sacrifice_source": false, "source_counter_removal_cost": null, "tap_source": false, "text": "{B}{B}, Pay half your life, rounded up", "uncompiled_costs": [], "untap_source": false}, "delayed_effects": [], "durations": [], "effect_nodes": [{"card": "$target.0", "op": "destroy", "regeneration_prohibited": true}], "face_id": "front", "kind": "activated", "label": "Murderous Betrayal \u2014 {B}{B}, Pay half your life, rounded up: Destroy target nonblack creature. It can't be regenerated.", "linked_ability_ids": [], "modes": [], "prevention_effects": [], "replacement_effects": [], "residual_ids": [], "runtime": {"coverage": ["generated_oracle_ir", "activated_ability", "destroy", "cr-115-targets", "regeneration-prohibition"], "destination": null, "event_condition": null, "handlers": [{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "a2fe1e2b-b621-4406-b5e0-f2eebd12c2ba:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{B}{B}, Pay half your life, rounded up", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Destroy target nonblack creature. It can't be regenerated.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "fractional_life_payment": {"kind": "half_current_payer_life", "quantity": {"divisor": 2, "kind": "half_quantity", "rounding": "up", "schema_version": 1}, "schema_version": 1}, "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 2, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{B}{B}, Pay half your life, rounded up: Destroy target nonblack creature. It can't be regenerated.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "colors_none": ["B"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}], "notes": "", "provenance": {"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "d22b9882f553ca496c132630ac4a93223dd2fed2e25d12131b7f947c828f5c6d", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "4c4577f26256d732d7a5aa4c71bff8f1396eaa0e530c881b9d1323fddb310dd6", "source_oracle_hash": "51ba51b38679c3c9a981d70081b4a29b4083b96f27216a0b6f5ff2862cc89c35", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 98, "line": 1, "start": 0}, "template_id": "destroy-target-creature-non-b-regeneration-prohibited-v1"}, "requires_arbiter": false, "semantic_schema_version": 3, "tests": ["oracle_template:destroy-target-creature-non-b-regeneration-prohibited-v1"], "trust_level": "trusted", "version": 1}, "semantic_key": "a2fe1e2b-b621-4406-b5e0-f2eebd12c2ba:ability:ab1", "source_span": {"end": 98, "line": 1, "start": 0}, "static_effects": [], "targets": {"categories": ["permanent"], "colors_none": ["B"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "timing_permissions": {"event": "activate"}, "triggers": [], "trust_closure": {"blockers": [], "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9", "fingerprint": "d22b9882f553ca496c132630ac4a93223dd2fed2e25d12131b7f947c828f5c6d", "profile": "commander_review", "reachable": ["cost.life.half_current_resolution", "effect.choice.optional_fixed_mana_payment", "permanent.destroy.effect", "permanent.destroy.regeneration_prohibition", "target.permanent.characteristic_predicate", "target.revalidate_resolution"], "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "requested": ["cost.life.half_current_resolution", "permanent.destroy.effect", "permanent.destroy.regeneration_prohibition", "target.permanent.characteristic_predicate", "target.revalidate_resolution"], "trusted": true}, "zone_permissions": []}"#).expect("valid json");
        let s13 = parse_activated_spec(6, &n13).expect("activated");
        assert_eq!(s13.kind, "activated");
        let d13 = dispatch_w8_bulk_2_9_20(6, "activated", &n13).expect("dispatch ok");
        assert!(matches!(d13, Some(W8Bulk2920Spec::Activated(_))));
        let n14: Value = serde_json::from_str(r#"{"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]}"#).expect("valid json");
        let s14 = parse_add_types_until_end_of_turn_spec(6, &n14).expect("add_types_until_end_of_turn");
        assert_eq!(s14.op, "add_types_until_end_of_turn");
        let d14 = dispatch_w8_bulk_2_9_20(6, "add_types_until_end_of_turn", &n14).expect("dispatch ok");
        assert!(matches!(d14, Some(W8Bulk2920Spec::AddTypesUntilEndOfTurn(_))));
        let n15: Value = serde_json::from_str(r#"{"bound": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"controller_relation": "any", "exclude_source": false, "kind": "live_battlefield_quantity", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 8}, "schema_version": 1}, "count": {"maximum": null, "minimum": 0}, "destination": "hand", "op": "search", "reveal": true, "schema_version": 8, "selector": {"subtypes_any": ["plains"], "types": ["land"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"}"#).expect("valid json");
        let s15 = parse_search_spec(6, &n15).expect("search");
        assert_eq!(s15.op, "search");
        let d15 = dispatch_w8_bulk_2_9_20(6, "search", &n15).expect("dispatch ok");
        assert!(matches!(d15, Some(W8Bulk2920Spec::Search(_))));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str(r#"{"op": "counter_stack_target", "stack": "$target.0"}"#).expect("valid json");
        let s16 = parse_counter_stack_target_spec(6, &n16).expect("counter_stack_target");
        assert_eq!(s16.op, "counter_stack_target");
        let d16 = dispatch_w8_bulk_2_9_20(6, "counter_stack_target", &n16).expect("dispatch ok");
        assert!(matches!(d16, Some(W8Bulk2920Spec::CounterStackTarget(_))));
        let n17: Value = serde_json::from_str(r#"{"action": "vanishing_upkeep", "amount": 1, "op": "fixed_self_counter_keyword_action", "source": "$source"}"#).expect("valid json");
        let s17 = parse_fixed_self_counter_keyword_action_spec(6, &n17).expect("fixed_self_counter_keyword_action");
        assert_eq!(s17.op, "fixed_self_counter_keyword_action");
        let d17 = dispatch_w8_bulk_2_9_20(6, "fixed_self_counter_keyword_action", &n17).expect("dispatch ok");
        assert!(matches!(d17, Some(W8Bulk2920Spec::FixedSelfCounterKeywordAction(_))));
        let n18: Value = serde_json::from_str(r#"{"count": 4, "op": "mill", "player": "$target.0"}"#).expect("valid json");
        let s18 = parse_mill_spec(6, &n18).expect("mill");
        assert_eq!(s18.op, "mill");
        let d18 = dispatch_w8_bulk_2_9_20(6, "mill", &n18).expect("dispatch ok");
        assert!(matches!(d18, Some(W8Bulk2920Spec::Mill(_))));
        let n19: Value = serde_json::from_str(r#"{"controller": "$controller", "count": 3, "op": "investigate_sequential", "schema_version": 1}"#).expect("valid json");
        let s19 = parse_investigate_sequential_spec(6, &n19).expect("investigate_sequential");
        assert_eq!(s19.op, "investigate_sequential");
        let d19 = dispatch_w8_bulk_2_9_20(6, "investigate_sequential", &n19).expect("dispatch ok");
        assert!(matches!(d19, Some(W8Bulk2920Spec::InvestigateSequential(_))));
        let n20: Value = serde_json::from_str(r#"{"field": "controller", "op": "eq", "value": "$source.controller"}"#).expect("valid json");
        let s20 = parse_eq_spec(6, &n20).expect("eq");
        assert_eq!(s20.op, "eq");
        let d20 = dispatch_w8_bulk_2_9_20(6, "eq", &n20).expect("dispatch ok");
        assert!(matches!(d20, Some(W8Bulk2920Spec::Eq(_))));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str(r#"{"entry_tapped": false, "look_count": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "mana_value_limit": null, "maximum": "all_looked", "minimum": 0, "op": "variable_library_selection", "player": "$controller", "predicate_groups": [[{"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["dinosaur"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["library"]}]], "public_reveal": true, "remainder_destination": "library_bottom", "remainder_order": "random", "schema_version": 8, "selected_destination": "battlefield", "selected_reveal": false, "selection_policy": "up_to_matching"}"#).expect("valid json");
        let s21 = parse_variable_library_selection_spec(6, &n21).expect("variable_library_selection");
        assert_eq!(s21.op, "variable_library_selection");
        let d21 = dispatch_w8_bulk_2_9_20(6, "variable_library_selection", &n21).expect("dispatch ok");
        assert!(matches!(d21, Some(W8Bulk2920Spec::VariableLibrarySelection(_))));
        let n22: Value = serde_json::from_str(r#"{"count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"}"#).expect("valid json");
        let s22 = parse_fixed_impulse_access_spec(6, &n22).expect("fixed_impulse_access");
        assert_eq!(s22.op, "fixed_impulse_access");
        let d22 = dispatch_w8_bulk_2_9_20(6, "fixed_impulse_access", &n22).expect("dispatch ok");
        assert!(matches!(d22, Some(W8Bulk2920Spec::FixedImpulseAccess(_))));
        let n23: Value = serde_json::from_str(r#"{"count": 1, "op": "draw", "player": "$controller", "private": true}"#).expect("valid json");
        let s23 = parse_draw_spec(6, &n23).expect("draw");
        assert_eq!(s23.op, "draw");
        let d23 = dispatch_w8_bulk_2_9_20(6, "draw", &n23).expect("dispatch ok");
        assert!(matches!(d23, Some(W8Bulk2920Spec::Draw(_))));
        let n24: Value = serde_json::from_str(r#"{"ability_id": "trigger:front:n1", "active_zones": ["battlefield"], "capability_dependencies": ["casting.payment.mana_unit_counts", "permanent.destroy.effect", "target.revalidate_resolution", "trigger.condition.source_entry_cast", "trigger.event.normalized_zone_change", "trigger.placement.apnap"], "choices": [], "continuous_effects": [], "copy_behavior": [], "costs": null, "delayed_effects": [], "durations": [], "effect_nodes": [{"card": "$target.0", "op": "destroy"}], "face_id": "front", "kind": "triggered", "label": "Tin Street Hooligan \u2014 When this creature enters, if {G} was spent to cast it, destroy target artifact.", "linked_ability_ids": [], "modes": [], "prevention_effects": [], "replacement_effects": [], "residual_ids": [], "runtime": {"coverage": ["generated_oracle_ir", "triggered_ability", "current_ability_fragment_required", "intervening_condition", "source_entry_cast_intervening", "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change", "destroy", "cr-115-targets", "source-entry-cast-condition", "source-entry-paid-color"], "destination": null, "event_condition": {"caster": "any", "field": "source_entry_cast_by_controller", "op": "eq", "spent_color": "G", "value": true}, "handlers": [], "notes": "", "provenance": {"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "a036059889288670f76c6794610ccf87acae3b281964acf3df56eda66b932dea", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "56e104831ac3eba0a1862a5d9611dddedaad09b517ca3611a9008c8ccba0c3e4", "source_oracle_hash": "5be2f0b969db00acc94a46bb2f8020a21a4afebaa74df0c96c10e1b3e184f761", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 80, "line": 1, "start": 0}, "template_id": "destroy-target-artifact-v2"}, "requires_arbiter": false, "semantic_schema_version": 3, "tests": ["oracle_template:destroy-target-artifact-v2"], "trust_level": "trusted", "version": 1}, "semantic_key": "a33073bf-66c1-425b-9f25-748b343f33fe:trigger:front:n1", "source_span": {"end": 80, "line": 1, "start": 0}, "static_effects": [], "targets": {"categories": ["permanent"], "count": 1, "types_any": ["artifact"], "zones": ["battlefield"]}, "timing_permissions": {"event": "permanent.enter.self"}, "triggers": [{"condition": {"caster": "any", "field": "source_entry_cast_by_controller", "op": "eq", "spent_color": "G", "value": true}, "effect_nodes": [0], "event": "permanent.enter.self"}], "trust_closure": {"blockers": [], "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9", "fingerprint": "a036059889288670f76c6794610ccf87acae3b281964acf3df56eda66b932dea", "profile": "commander_review", "reachable": ["casting.payment.mana_unit_counts", "permanent.destroy.effect", "target.revalidate_resolution", "trigger.condition.source_entry_cast", "trigger.event.normalized_spell_cast", "trigger.event.normalized_zone_change", "trigger.placement.apnap"], "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "requested": ["casting.payment.mana_unit_counts", "permanent.destroy.effect", "target.revalidate_resolution", "trigger.condition.source_entry_cast", "trigger.event.normalized_zone_change", "trigger.placement.apnap"], "trusted": true}, "zone_permissions": []}"#).expect("valid json");
        let s24 = parse_triggered_spec(6, &n24).expect("triggered");
        assert_eq!(s24.kind, "triggered");
        let d24 = dispatch_w8_bulk_2_9_20(6, "triggered", &n24).expect("dispatch ok");
        assert!(matches!(d24, Some(W8Bulk2920Spec::Triggered(_))));
        let n25: Value = serde_json::from_str(r#"{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature \u2014 Saproling"}, "controller": "$controller", "name": "Saproling Token", "op": "create_token", "quantity": 1}"#).expect("valid json");
        let s25 = parse_create_token_spec(6, &n25).expect("create_token");
        assert_eq!(s25.op, "create_token");
        let d25 = dispatch_w8_bulk_2_9_20(6, "create_token", &n25).expect("dispatch ok");
        assert!(matches!(d25, Some(W8Bulk2920Spec::CreateToken(_))));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str(r#"{"effects": [{"destination": "hand", "op": "self_zone_move", "origin": "graveyard", "source_form": "card", "tapped": false, "triggered_graveyard_hand_version": 1}], "op": "offer_optional_effect", "player": "$controller"}"#).expect("valid json");
        let s26 = parse_offer_optional_effect_spec(6, &n26).expect("offer_optional_effect");
        assert_eq!(s26.op, "offer_optional_effect");
        let d26 = dispatch_w8_bulk_2_9_20(6, "offer_optional_effect", &n26).expect("dispatch ok");
        assert!(matches!(d26, Some(W8Bulk2920Spec::OfferOptionalEffect(_))));
        let n27: Value = serde_json::from_str(r#"{"card": "$target.0", "op": "tap"}"#).expect("valid json");
        let s27 = parse_tap_spec(6, &n27).expect("tap");
        assert_eq!(s27.op, "tap");
        let d27 = dispatch_w8_bulk_2_9_20(6, "tap", &n27).expect("dispatch ok");
        assert!(matches!(d27, Some(W8Bulk2920Spec::Tap(_))));
        let n28: Value = serde_json::from_str(r#"{"announced_target_count": true, "cards": "$targets", "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "op": "destroy_targets"}"#).expect("valid json");
        let s28 = parse_destroy_targets_spec(6, &n28).expect("destroy_targets");
        assert_eq!(s28.op, "destroy_targets");
        let d28 = dispatch_w8_bulk_2_9_20(6, "destroy_targets", &n28).expect("dispatch ok");
        assert!(matches!(d28, Some(W8Bulk2920Spec::DestroyTargets(_))));
        let n29: Value = serde_json::from_str(r#"{"kind": "static_component", "value": {"event": "characteristics.evaluate", "grant_timestamp": null, "schema_version": 3, "semantic_key": "a34a70b8-02e5-4e8c-a9e7-b21c5a11dddf:static:granted:front:n2"}}"#).expect("valid json");
        let s29 = parse_static_component_spec(6, &n29).expect("static_component");
        assert_eq!(s29.kind, "static_component");
        let d29 = dispatch_w8_bulk_2_9_20(6, "static_component", &n29).expect("dispatch ok");
        assert!(matches!(d29, Some(W8Bulk2920Spec::StaticComponent(_))));
        let n30: Value = serde_json::from_str(r#"{"attachment_kind": "equipment", "op": "attach", "source": "$source.zone_object", "target": "$target.0"}"#).expect("valid json");
        let s30 = parse_attach_spec(6, &n30).expect("attach");
        assert_eq!(s30.op, "attach");
        let d30 = dispatch_w8_bulk_2_9_20(6, "attach", &n30).expect("dispatch ok");
        assert!(matches!(d30, Some(W8Bulk2920Spec::Attach(_))));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str(r#"{"op": "populate"}"#).expect("valid json");
        let s31 = parse_populate_spec(6, &n31).expect("populate");
        assert_eq!(s31.op, "populate");
        let d31 = dispatch_w8_bulk_2_9_20(6, "populate", &n31).expect("dispatch ok");
        assert!(matches!(d31, Some(W8Bulk2920Spec::Populate(_))));
        let n32: Value = serde_json::from_str(r#"{"delta": 2, "op": "life", "player": "$controller"}"#).expect("valid json");
        let s32 = parse_life_spec(6, &n32).expect("life");
        assert_eq!(s32.op, "life");
        let d32 = dispatch_w8_bulk_2_9_20(6, "life", &n32).expect("dispatch ok");
        assert!(matches!(d32, Some(W8Bulk2920Spec::Life(_))));
        let n33: Value = serde_json::from_str(r#"{"amount": {"binding_id": "front:front:n1:scalar:x:421ab898bc13e9d479e3228f", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "target_characteristic", "schema_version": 1}, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"#).expect("valid json");
        let s33 = parse_place_counters_spec(6, &n33).expect("place_counters");
        assert_eq!(s33.op, "place_counters");
        let d33 = dispatch_w8_bulk_2_9_20(6, "place_counters", &n33).expect("dispatch ok");
        assert!(matches!(d33, Some(W8Bulk2920Spec::PlaceCounters(_))));
        let n34: Value = serde_json::from_str(r#"{"amount": 1, "counter_name": "lore", "kind": "intrinsic_entry_counter", "required_type": "saga", "rule_id": "714.3a"}"#).expect("valid json");
        let s34 = parse_intrinsic_entry_counter_spec(6, &n34).expect("intrinsic_entry_counter");
        assert_eq!(s34.kind, "intrinsic_entry_counter");
        let d34 = dispatch_w8_bulk_2_9_20(6, "intrinsic_entry_counter", &n34).expect("dispatch ok");
        assert!(matches!(d34, Some(W8Bulk2920Spec::IntrinsicEntryCounter(_))));
        let n35: Value = serde_json::from_str(r#"{"amount": 5, "op": "damage", "source": "$source", "target": "$target.0"}"#).expect("valid json");
        let s35 = parse_damage_spec(6, &n35).expect("damage");
        assert_eq!(s35.op, "damage");
        let d35 = dispatch_w8_bulk_2_9_20(6, "damage", &n35).expect("dispatch ok");
        assert!(matches!(d35, Some(W8Bulk2920Spec::Damage(_))));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str(r#"{"action": "destroy", "object": "$source.zone_object", "op": "schedule_fixed_object_action", "schema_version": 1, "timing": "end_of_combat"}"#).expect("valid json");
        let s36 = parse_schedule_fixed_object_action_spec(6, &n36).expect("schedule_fixed_object_action");
        assert_eq!(s36.op, "schedule_fixed_object_action");
        let d36 = dispatch_w8_bulk_2_9_20(6, "schedule_fixed_object_action", &n36).expect("dispatch ok");
        assert!(matches!(d36, Some(W8Bulk2920Spec::ScheduleFixedObjectAction(_))));
        let n37: Value = serde_json::from_str(r#"{"condition": {"amount": null, "counter_name": null, "kind": "any", "schema_version": 6, "terms": [{"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["desert"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["desert"], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": [], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}]}, "field": "fixed_public_state_condition", "op": "truthy", "value": true}"#).expect("valid json");
        let s37 = parse_truthy_spec(6, &n37).expect("truthy");
        assert_eq!(s37.op, "truthy");
        let d37 = dispatch_w8_bulk_2_9_20(6, "truthy", &n37).expect("dispatch ok");
        assert!(matches!(d37, Some(W8Bulk2920Spec::Truthy(_))));
        let n38: Value = serde_json::from_str(r#"{"amount": 2, "op": "damage_each_opponent", "paid_nonland_discard_damage": {"schema_version": 1}, "source": "$source"}"#).expect("valid json");
        let s38 = parse_damage_each_opponent_spec(6, &n38).expect("damage_each_opponent");
        assert_eq!(s38.op, "damage_each_opponent");
        let d38 = dispatch_w8_bulk_2_9_20(6, "damage_each_opponent", &n38).expect("dispatch ok");
        assert!(matches!(d38, Some(W8Bulk2920Spec::DamageEachOpponent(_))));
        let n39: Value = serde_json::from_str(r#"{"kind": "controller_source_power_entry", "source_power": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}}"#).expect("valid json");
        let s39 = parse_controller_source_power_entry_spec(6, &n39).expect("controller_source_power_entry");
        assert_eq!(s39.kind, "controller_source_power_entry");
        let d39 = dispatch_w8_bulk_2_9_20(6, "controller_source_power_entry", &n39).expect("dispatch ok");
        assert!(matches!(d39, Some(W8Bulk2920Spec::ControllerSourcePowerEntry(_))));
        let n40: Value = serde_json::from_str(r#"{"blockers": ["dynamic_state:unbound"], "direct": [], "evidence_fingerprints": [], "fingerprint": "066ae413085f443fef66a582d0cae60f99d40adb2055d57cc8255d9631218fdd", "kind": "dynamic", "profiles": [], "reachable": [], "registry_fingerprints": [], "status": "unbound", "trusted": false}"#).expect("valid json");
        let s40 = parse_dynamic_spec(6, &n40).expect("dynamic");
        assert_eq!(s40.kind, "dynamic");
        let d40 = dispatch_w8_bulk_2_9_20(6, "dynamic", &n40).expect("dispatch ok");
        assert!(matches!(d40, Some(W8Bulk2920Spec::Dynamic(_))));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str(r#"{"cards": "$targets", "maximum_targets": 1, "op": "return_permanent_targets_to_owner_hand"}"#).expect("valid json");
        let s41 = parse_return_permanent_targets_to_owner_hand_spec(6, &n41).expect("return_permanent_targets_to_owner_hand");
        assert_eq!(s41.op, "return_permanent_targets_to_owner_hand");
        let d41 = dispatch_w8_bulk_2_9_20(6, "return_permanent_targets_to_owner_hand", &n41).expect("dispatch ok");
        assert!(matches!(d41, Some(W8Bulk2920Spec::ReturnPermanentTargetsToOwnerHand(_))));
        let n42: Value = serde_json::from_str(r#"{"field": "card", "op": "ne", "value": "$source.ref"}"#).expect("valid json");
        let s42 = parse_ne_spec(6, &n42).expect("ne");
        assert_eq!(s42.op, "ne");
        let d42 = dispatch_w8_bulk_2_9_20(6, "ne", &n42).expect("dispatch ok");
        assert!(matches!(d42, Some(W8Bulk2920Spec::Ne(_))));
        let n43: Value = serde_json::from_str(r#"{"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "controller": "$controller", "minimum": 5, "op": "announced_x_create_and_destroy_other_creatures", "schema_version": 1, "source": "$source", "token": {"characteristics": {"ability_fragments": [{"kind": "toxic", "value": {"schema_version": 1, "value": 1}}, {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-block-prohibition-v1"}}], "colors": [], "keywords": ["Toxic 1"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Artifact Creature \u2014 Phyrexian Mite"}, "controller": "$controller", "name": "Phyrexian Mite Token", "op": "create_token", "quantity": 1}, "token_mechanics": ["cr-111-tokens", "toxic", "fixed-token-production", "fixed-token-declaration-fragment", "cr-509-declare-blockers-step"]}"#).expect("valid json");
        let s43 = parse_announced_x_create_and_destroy_other_creatures_spec(6, &n43).expect("announced_x_create_and_destroy_other_creatures");
        assert_eq!(s43.op, "announced_x_create_and_destroy_other_creatures");
        let d43 = dispatch_w8_bulk_2_9_20(6, "announced_x_create_and_destroy_other_creatures", &n43).expect("dispatch ok");
        assert!(matches!(d43, Some(W8Bulk2920Spec::AnnouncedXCreateAndDestroyOtherCreatures(_))));
        let n44: Value = serde_json::from_str(r#"{"op": "modify_all_matching_permanents_until_end_of_turn", "power": 1, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": "$source", "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "toughness": 1}"#).expect("valid json");
        let s44 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n44).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s44.op, "modify_all_matching_permanents_until_end_of_turn");
        let d44 = dispatch_w8_bulk_2_9_20(6, "modify_all_matching_permanents_until_end_of_turn", &n44).expect("dispatch ok");
        assert!(matches!(d44, Some(W8Bulk2920Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(_))));
        let n45: Value = serde_json::from_str(r#"{"announced_target_count": true, "cards": "$targets", "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "op": "tap_targets"}"#).expect("valid json");
        let s45 = parse_tap_targets_spec(6, &n45).expect("tap_targets");
        assert_eq!(s45.op, "tap_targets");
        let d45 = dispatch_w8_bulk_2_9_20(6, "tap_targets", &n45).expect("dispatch ok");
        assert!(matches!(d45, Some(W8Bulk2920Spec::TapTargets(_))));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid: Value = serde_json::from_str(r#"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1}, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target.current_controller.0", "schema_version": 3, "stack": "$target.0"}"#).expect("valid json");
        assert!(parse_counter_unless_pay_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_20(5, "counter_unless_pay", &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_counter_unless_pay_spec(6, &extra).is_err());
        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("cost");
        assert!(parse_counter_unless_pay_spec(6, &missing).is_err());
        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_counter_unless_pay_spec(6, &wrong_tag).is_err());
        let unknown = dispatch_w8_bulk_2_9_20(6, "__unknown_w8_bulk_2_9_20_key", &valid).expect("unknown key ok");
        assert!(unknown.is_none());
    }
}
