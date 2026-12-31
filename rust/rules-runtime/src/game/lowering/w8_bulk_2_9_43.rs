//! W8_HOOKLIST:
//! Additive Wave 9A-9 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 43)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `8` or `9`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_09_bulk_2_9_43.json`).
//!
//! Covered families (45 total):
//!  1. `restriction.activation.fixed-public.v1` (`RestrictionActivationFixedPublicV1Spec`) - Stabilizer (856c79ae-feab-4df9-8269-fffee7a44193)
//!  2. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) - Interceptor, Shadow's Hound (8571bd94-66c0-4cca-b10f-2c34062d008e)
//!  3. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - Bog Down (8574f57a-768d-42a0-ac8c-cc0a1de181e0)
//!  4. `ability.static.crew-power-bonus.v1` (`AbilityStaticCrewPowerBonusV1Spec`) - Hotshot Mechanic (8576201b-186d-4e28-97d4-deb344f14436)
//!  5. `permission.action.equip-instant.v1` (`PermissionActionEquipInstantV1Spec`) - Leonin Shikari (857d94f7-113c-45a4-a88a-5d087347d57f)
//!  6. `place_counters_on_set` (`PlaceCountersOnSetSpec`) - Phalanx Leader (857db7e0-254a-4920-a71d-9bab6555342f)
//!  7. `reanimate` (`ReanimateSpec`) - Annie Flash, the Veteran (858067f9-eb1f-4569-9831-30441cba5f90)
//!  8. `resolve_stack_counter_followup` (`ResolveStackCounterFollowupSpec`) - Glorious Gale (858265c2-6415-4938-a6ec-734d53046100)
//!  9. `apply_if_public_condition__8584e96f` (`ApplyIfPublicCondition8584e96fSpec`) - Joust (8584e96f-a3e7-475c-bfd1-2c9a72bee774)
//!  10. `possibility_storm_hand_cast` (`PossibilityStormHandCastSpec`) - Possibility Storm (8586169f-cb8c-4424-ba64-a7c1cc00680e)
//!  11. `permission.cast.self-graveyard-fixed-payment.v1` (`PermissionCastSelfGraveyardFixedPaymentV1Spec`) - Risen Executioner (8587ec98-f35d-476c-ba67-0ef8bcd1f253)
//!  12. `draw` (`DrawSpec`) - Maestros Initiate (85905607-dceb-4c37-81a3-ab441ce9490c)
//!  13. `extra_turn` (`ExtraTurnSpec`) - Beacon of Tomorrows (85909caa-d2ad-4487-b9b7-6ac60a14b833)
//!  14. `p2_b7_36_burning_tree_shaman` (`P2B736BurningTreeShamanSpec`) - Burning-Tree Shaman (8593e899-8e6f-4d40-96ab-98788b3d9486)
//!  15. `ability.static.query-characteristic-modifier.v1` (`AbilityStaticQueryCharacteristicModifierV1Spec`) - Radiant, Archangel (859cbe11-e1e6-4309-94da-8725db1b3fc2)
//!  16. `search` (`SearchSpec`) - Path of the Animist (85ccae95-92c4-41ff-96fd-dcb515dc568e)
//!  17. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) - Goblin-town Flunkies (85ceb4ac-7a1c-4c7e-95a3-515a5b5d6116)
//!  18. `continuous.ability.fixed-query-keyword-grant.v1` (`ContinuousAbilityFixedQueryKeywordGrantV1Spec`) - Berserkers' Onslaught (85d2948c-1a79-418d-80c4-bc1012a4d313)
//!  19. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Festive Funeral (85d7c8d4-6f99-4b1d-9e0e-ff41bbeee682)
//!  20. `replacement.zone.static-source-damage-death-exile.v1` (`ReplacementZoneStaticSourceDamageDeathExileV1Spec`) - Kumano's Blessing (85d81888-8df7-4826-891e-a14fb8bf6549)
//!  21. `draw__85d87087` (`Draw85d87087Spec`) - Eshki Dragonclaw (85d87087-48ee-4dc8-a1c0-9c9ccb885adc)
//!  22. `offer_optional_mana_payment__85dda096` (`OfferOptionalManaPayment85dda096Spec`) - Thriving Turtle (85dda096-48b2-414e-8c4d-4ffa6e5dac11)
//!  23. `return_graveyard_targets_to_owner_hand` (`ReturnGraveyardTargetsToOwnerHandSpec`) - Gathering of Darkness (85e1556d-c4da-4979-a5db-4ce3842c7797)
//!  24. `draw__85e1791f` (`Draw85e1791fSpec`) - Kothophed, Soul Hoarder (85e1791f-f9a0-4e82-baf6-33cff2dcf60b)
//!  25. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) - Fearsome Temper (85e9bc3e-e0da-4ad4-9631-472f75f91663)
//!  26. `fixed-nonrepeating-modal-0731b72d4cdf8f91-v1` (`FixedNonrepeatingModal0731b72d4cdf8f91V1Spec`) - Momo, Playful Pet (85ee8ab6-8db5-45d7-85ae-64838771146a)
//!  27. `lose_life` (`LoseLifeSpec`) - Princess Irulan Corrino (85f20d9d-588a-4b18-8cc3-3796150630ba)
//!  28. `modify_stats_until_end_of_turn__8603bf74` (`ModifyStatsUntilEndOfTurn8603bf74Spec`) - Firebreathing (8603bf74-faab-4910-8e45-0f2e3b318efb)
//!  29. `continuous.attached.fixed-characteristics.v1` (`ContinuousAttachedFixedCharacteristicsV1Spec`) - White Ward (860468b3-625a-4663-a5ae-336ae10fc7d0)
//!  30. `earthbend_land` (`EarthbendLandSpec`) - Solid Ground (8609ed1a-f202-483e-9299-408ef6e84ad6)
//!  31. `replacement.damage.result.controller_life_floor.v2` (`ReplacementDamageResultControllerLifeFloorV2Spec`) - Fortune Thief (860add4f-8fe4-4441-b394-f3a48d610b90)
//!  32. `shuffle_into_library` (`ShuffleIntoLibrarySpec`) - Oblation (860e744d-899c-43c7-84bb-d52c69d2f45a)
//!  33. `continuous.attached.fixed-characteristics.v1__860eb9eb` (`ContinuousAttachedFixedCharacteristicsV1860eb9ebSpec`) - Find the Path (860eb9eb-c318-4eae-9b54-088f667115ec)
//!  34. `printed-keyword-list-v1__86177c7e` (`PrintedKeywordListV186177c7eSpec`) - Rendclaw Trow (86177c7e-a6eb-448b-baf8-aedd06f0a2f3)
//!  35. `replacement.zone.external-entry-tapped.v1` (`ReplacementZoneExternalEntryTappedV1Spec`) - Loxodon Gatekeeper (861f0b1c-3b37-4d38-9232-e42565247076)
//!  36. `apply_if_public_condition__862511a3` (`ApplyIfPublicCondition862511a3Spec`) - Heroic Charge (862511a3-672f-44fe-8121-a9afe1d1404f)
//!  37. `creature_power_damage` (`CreaturePowerDamageSpec`) - Tracker (86260d53-a68e-43cb-88ba-6a97c0b2f4f4)
//!  38. `counter_stack_target` (`CounterStackTargetSpec`) - Daring Apprentice (863ad4b8-094b-46b3-b6cd-0640e1f01d6d)
//!  39. `casting.cost.splice.v1` (`CastingCostSpliceV1Spec`) - Consuming Vortex (863bb8d8-4571-4775-87e3-d6f3ec88c835)
//!  40. `mill` (`MillSpec`) - Seed of Hope (863d6607-912b-4186-9874-87d5473ec481)
//!  41. `linked_exile_return` (`LinkedExileReturnSpec`) - Mysterious Limousine (864a9276-2fec-49b3-bc53-008608de5ab6)
//!  42. `bounce` (`BounceSpec`) - Alchemist's Retrieval (8651da8e-9b2c-4530-a521-aea490ad88d4)
//!  43. `printed-keyword-list-v1__8652d88f` (`PrintedKeywordListV18652d88fSpec`) - Boon-Bringer Valkyrie (8652d88f-edca-4235-b942-6e7467608de8)
//!  44. `place_counters` (`PlaceCountersSpec`) - Titanoth Rex (8656a32b-eb95-402b-9daf-0b6d876b4b13)
//!  45. `destroy` (`DestroySpec`) - Cryoshatter (865715e9-6759-4e01-803d-702c959e386e)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_43;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_43_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_43::dispatch_w8_bulk_2_9_43`
//!      (or directly to `super::w8_bulk_2_9_43::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_43_SCHEMA_VERSION: u16 = 6;

const K01_RESTRICTION_ACTIVATION_FIXED_PUBLIC_V1_EXACT_KEYS: &[&str] = &["ability_scope", "controller_relation", "event", "handler_id", "predicate", "prevents_untap", "schema_version", "subject_relation"];
const K02_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "effects", "op", "player"];
const K03_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K04_ABILITY_STATIC_CREW_POWER_BONUS_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K05_PERMISSION_ACTION_EQUIP_INSTANT_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K06_PLACE_COUNTERS_ON_SET_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "set", "source"];
const K07_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K08_RESOLVE_STACK_COUNTER_FOLLOWUP_EXACT_KEYS: &[&str] = &["followups", "op", "schema_version", "stack", "subject"];
const K09_APPLY_IF_PUBLIC_CONDITION_8584E96F_EXACT_KEYS: &[&str] = &["condition", "condition_target", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const K10_POSSIBILITY_STORM_HAND_CAST_EXACT_KEYS: &[&str] = &["op", "schema_version"];
const K11_PERMISSION_CAST_SELF_GRAVEYARD_FIXED_PAYMENT_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "payment", "requires_complete_card_program", "schema_version", "source_zone"];
const K12_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K13_EXTRA_TURN_EXACT_KEYS: &[&str] = &["op", "player", "source"];
const K14_P2_B7_36_BURNING_TREE_SHAMAN_EXACT_KEYS: &[&str] = &["op", "p2_b7_36_version", "player"];
const K15_ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K16_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "enters_tapped_override", "op", "selector", "shuffle_after", "zone"];
const K17_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K18_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K19_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K20_REPLACEMENT_ZONE_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1_EXACT_KEYS: &[&str] = &["dealer_scope", "destination", "event", "handler_id", "schema_version"];
const K21_DRAW_85D87087_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K22_OFFER_OPTIONAL_MANA_PAYMENT_85DDA096_EXACT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const K23_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K24_DRAW_85E1791F_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K25_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];
const K26_FIXED_NONREPEATING_MODAL_0731B72D4CDF8F91_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K27_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K28_MODIFY_STATS_UNTIL_END_OF_TURN_8603BF74_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K29_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K30_EARTHBEND_LAND_EXACT_KEYS: &[&str] = &["amount", "op", "target"];
const K31_REPLACEMENT_DAMAGE_RESULT_CONTROLLER_LIFE_FLOOR_V2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K32_SHUFFLE_INTO_LIBRARY_EXACT_KEYS: &[&str] = &["card", "op"];
const K33_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_860EB9EB_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K34_PRINTED_KEYWORD_LIST_V1_86177C7E_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K35_REPLACEMENT_ZONE_EXTERNAL_ENTRY_TAPPED_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_relation", "types_any"];
const K36_APPLY_IF_PUBLIC_CONDITION_862511A3_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K37_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K38_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K39_CASTING_COST_SPLICE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version", "splice"];
const K40_MILL_EXACT_KEYS: &[&str] = &["count", "followup", "op", "player"];
const K41_LINKED_EXILE_RETURN_EXACT_KEYS: &[&str] = &["card", "op", "replace_linked_creature_exile"];
const K42_BOUNCE_EXACT_KEYS: &[&str] = &["card", "op"];
const K43_PRINTED_KEYWORD_LIST_V1_8652D88F_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K44_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K45_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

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
pub struct OfferOptionalManaPaymentSpecEffectsItemAttackingCardEntryAttackingEntry {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecEffectsItemAttackingCardEntry {
    pub attacking_entry: OfferOptionalManaPaymentSpecEffectsItemAttackingCardEntryAttackingEntry,
    pub card: String,
    pub controller: String,
    pub destination: String,
    pub from: String,
    pub op: String,
    pub source_identity: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecEffectsItem {
    pub attacking_card_entry: OfferOptionalManaPaymentSpecEffectsItemAttackingCardEntry,
    pub op: String,
    pub player: String,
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
pub struct ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecEffectsItemPredicate {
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
pub struct ApplyIfPublicConditionSpecEffectsItem {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ApplyIfPublicConditionSpecEffectsItemPredicate,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItemPredicate {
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
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ApplyIfPublicConditionSpecOtherwiseEffectsItemPredicate,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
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
pub struct AbilityStaticCrewPowerBonusV1SpecFragmentValue {
    pub amount: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewPowerBonusV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticCrewPowerBonusV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewPowerBonusV1Spec {
    pub event: String,
    pub fragment: AbilityStaticCrewPowerBonusV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionEquipInstantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpecSetQuery {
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
pub struct PlaceCountersOnSetSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: PlaceCountersOnSetSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub set: PlaceCountersOnSetSpecSet,
    pub source: String,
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
pub struct ResolveStackCounterFollowupSpecFollowupsItem {
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub followups: Vec<ResolveStackCounterFollowupSpecFollowupsItem>,
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition8584e96fSpecConditionConditionPredicate {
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
pub struct ApplyIfPublicCondition8584e96fSpecConditionCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: ApplyIfPublicCondition8584e96fSpecConditionConditionPredicate,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition8584e96fSpecCondition {
    pub condition: ApplyIfPublicCondition8584e96fSpecConditionCondition,
    pub kind: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition8584e96fSpecEffectsItem {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition8584e96fSpecTargetBinding {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition8584e96fSpec {
    pub condition: ApplyIfPublicCondition8584e96fSpecCondition,
    pub condition_target: String,
    pub effects: Vec<ApplyIfPublicCondition8584e96fSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<Value>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
    pub target_binding: ApplyIfPublicCondition8584e96fSpecTargetBinding,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PossibilityStormHandCastSpec {
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSelfGraveyardFixedPaymentV1SpecPayment {
    pub additional_costs: Vec<Value>,
    pub generic_per_other_creature_card: i64,
    pub kind: String,
    pub mana_cost: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSelfGraveyardFixedPaymentV1Spec {
    pub event: String,
    pub handler_id: String,
    pub payment: PermissionCastSelfGraveyardFixedPaymentV1SpecPayment,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub source_zone: String,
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
pub struct ExtraTurnSpec {
    pub op: String,
    pub player: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B736BurningTreeShamanSpec {
    pub op: String,
    pub p2_b7_36_version: i64,
    pub player: String,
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
    pub enters_tapped_override: bool,
    pub op: String,
    pub selector: SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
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
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicateStatePredicate {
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
    pub state_predicate: ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicateStatePredicate,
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
    pub types_all: Vec<Value>,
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
    pub types_all: Vec<Value>,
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
pub struct ReplacementZoneStaticSourceDamageDeathExileV1Spec {
    pub dealer_scope: String,
    pub destination: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw85d87087Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment85dda096SpecEffectsItem {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment85dda096SpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment85dda096Spec {
    pub effects: Vec<OfferOptionalManaPayment85dda096SpecEffectsItem>,
    pub op: String,
    pub payment: OfferOptionalManaPayment85dda096SpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw85e1791fSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub restriction: GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItemDefinitionEffectsItemCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItemDefinitionEffectsItem {
    CreateToken(FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1EffectsItem),
    PlaceCounters(FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2EffectsItem),
    Scry(FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode3EffectsItem),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItemDefinition {
    pub effects: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItemDefinitionEffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItem {
    pub definition: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItemDefinition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecRuntimeProvenance {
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
    pub source_span: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1EffectsItemCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1EffectsItem {
    pub characteristics: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1EffectsItemCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1 {
    pub effects: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2EffectsItem {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2GroupsItem {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub id: String,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2 {
    pub effects: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2EffectsItem>,
    pub groups: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2GroupsItem>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode3EffectsItem {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode3 {
    pub effects: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode3EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModes {
    pub mode_1: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode1,
    pub mode_2: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode2,
    pub mode_3: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModesMode3,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTriggersItem {
    pub condition: Option<Value>,
    pub effect_nodes: Vec<Value>,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTrustClosure {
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
pub struct FixedNonrepeatingModal0731b72d4cdf8f91V1Spec {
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
    pub modes: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTargets,
    pub timing_permissions: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTimingPermissions,
    pub triggers: Vec<FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTriggersItem>,
    pub trust_closure: FixedNonrepeatingModal0731b72d4cdf8f91V1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct ModifyStatsUntilEndOfTurn8603bf74SpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurn8603bf74Spec {
    pub card: ModifyStatsUntilEndOfTurn8603bf74SpecCard,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecCondition {
    pub relation: String,
    pub types_all: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifierAddAbilityFragmentsItemValue {
    pub exempt_aura_incarnation: String,
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: ContinuousAttachedFixedCharacteristicsV1SpecModifierAddAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub add_ability_fragments: Vec<ContinuousAttachedFixedCharacteristicsV1SpecModifierAddAbilityFragmentsItem>,
    pub add_rules_text: Vec<Value>,
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub color_operations: Vec<Value>,
    pub power: i64,
    pub quantity: Option<Value>,
    pub quantity_power: i64,
    pub quantity_toughness: i64,
    pub remove_abilities: Vec<Value>,
    pub remove_all_abilities: bool,
    pub toughness: i64,
    pub type_operations: Vec<Value>,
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
pub struct EarthbendLandSpec {
    pub amount: i64,
    pub op: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageResultControllerLifeFloorV2SpecCondition {
    pub affected_player_relation: String,
    pub requires_controlled_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageResultControllerLifeFloorV2SpecModification {
    pub minimum_life: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageResultControllerLifeFloorV2Spec {
    pub condition: ReplacementDamageResultControllerLifeFloorV2SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: ReplacementDamageResultControllerLifeFloorV2SpecModification,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleIntoLibrarySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecCondition {
    pub relation: String,
    pub types_all: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifierAddAbilityFragmentsItemValueFixedManaOutputsItem {
    #[serde(rename = "G")]
    pub g: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifierAddAbilityFragmentsItemValue {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub fixed_mana_outputs: Vec<ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifierAddAbilityFragmentsItemValueFixedManaOutputsItem>,
    pub mana: Map<String, Value>,
    pub mana_ability: bool,
    pub schema_version: i64,
    pub semantic_key: String,
    pub sorcery_speed: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifierAddAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifier {
    pub add_abilities: Vec<Value>,
    pub add_ability_fragments: Vec<ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifierAddAbilityFragmentsItem>,
    pub add_rules_text: Vec<Value>,
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub color_operations: Vec<Value>,
    pub power: i64,
    pub quantity: Option<Value>,
    pub quantity_power: i64,
    pub quantity_toughness: i64,
    pub remove_abilities: Vec<Value>,
    pub remove_all_abilities: bool,
    pub toughness: i64,
    pub type_operations: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1860eb9ebSpec {
    pub condition: ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAttachedFixedCharacteristicsV1860eb9ebSpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV186177c7eSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV186177c7eSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV186177c7eSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV186177c7eSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV186177c7eSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV186177c7eSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV186177c7eSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV186177c7eSpecTrustClosure {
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
pub struct PrintedKeywordListV186177c7eSpec {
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
    pub runtime: PrintedKeywordListV186177c7eSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV186177c7eSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV186177c7eSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV186177c7eSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneExternalEntryTappedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_relation: String,
    pub types_any: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition862511a3SpecCondition {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition862511a3SpecEffectsItemPredicate {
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
pub struct ApplyIfPublicCondition862511a3SpecEffectsItem {
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub predicate: ApplyIfPublicCondition862511a3SpecEffectsItemPredicate,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition862511a3SpecOtherwiseEffectsItemPredicate {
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
pub struct ApplyIfPublicCondition862511a3SpecOtherwiseEffectsItem {
    pub op: String,
    pub power: i64,
    pub predicate: ApplyIfPublicCondition862511a3SpecOtherwiseEffectsItemPredicate,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition862511a3Spec {
    pub cast_fact: String,
    pub condition: ApplyIfPublicCondition862511a3SpecCondition,
    pub effects: Vec<ApplyIfPublicCondition862511a3SpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicCondition862511a3SpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCostSpliceV1SpecSpliceMana {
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
pub struct CastingCostSpliceV1SpecSplice {
    pub mana: CastingCostSpliceV1SpecSpliceMana,
    pub quality: String,
    pub schema_version: i64,
    pub zone_change: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCostSpliceV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub splice: CastingCostSpliceV1SpecSplice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecFollowup {
    pub count: i64,
    pub kind: String,
    pub maximum: i64,
    pub minimum: i64,
    pub schema_version: i64,
    pub selector: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub followup: MillSpecFollowup,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub card: String,
    pub op: String,
    pub replace_linked_creature_exile: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV18652d88fSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV18652d88fSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV18652d88fSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV18652d88fSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV18652d88fSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV18652d88fSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV18652d88fSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV18652d88fSpecTrustClosure {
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
pub struct PrintedKeywordListV18652d88fSpec {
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
    pub runtime: PrintedKeywordListV18652d88fSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV18652d88fSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV18652d88fSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV18652d88fSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

// ---------------------------------------------------------------------------
// Typed Family Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_restriction_activation_fixed_public_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RestrictionActivationFixedPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "restriction.activation.fixed-public.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("restriction.activation.fixed-public.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K01_RESTRICTION_ACTIVATION_FIXED_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native("restriction.activation.fixed-public.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("restriction.activation.fixed-public.v1") {
        return Err(LoweringError::native(format!(
            "restriction.activation.fixed-public.v1 expected handler_id = restriction.activation.fixed-public.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("restriction.activation.fixed-public.v1 deserialize failed: {}", err))
    })
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K02_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_mana_payment payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("offer_optional_mana_payment") {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment expected op = offer_optional_mana_payment, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("offer_optional_mana_payment deserialize failed: {}", err))
    })
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K03_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native("apply_if_public_condition payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("apply_if_public_condition") {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition expected op = apply_if_public_condition, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("apply_if_public_condition deserialize failed: {}", err))
    })
}

pub fn parse_ability_static_crew_power_bonus_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticCrewPowerBonusV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.crew-power-bonus.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.crew-power-bonus.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K04_ABILITY_STATIC_CREW_POWER_BONUS_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.crew-power-bonus.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("ability.static.crew-power-bonus.v1") {
        return Err(LoweringError::native(format!(
            "ability.static.crew-power-bonus.v1 expected handler_id = ability.static.crew-power-bonus.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("ability.static.crew-power-bonus.v1 deserialize failed: {}", err))
    })
}

pub fn parse_permission_action_equip_instant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionEquipInstantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "permission.action.equip-instant.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("permission.action.equip-instant.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K05_PERMISSION_ACTION_EQUIP_INSTANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("permission.action.equip-instant.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("permission.action.equip-instant.v1") {
        return Err(LoweringError::native(format!(
            "permission.action.equip-instant.v1 expected handler_id = permission.action.equip-instant.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("permission.action.equip-instant.v1 deserialize failed: {}", err))
    })
}

pub fn parse_place_counters_on_set_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersOnSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters_on_set requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters_on_set payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K06_PLACE_COUNTERS_ON_SET_EXACT_KEYS) {
        return Err(LoweringError::native("place_counters_on_set payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("place_counters_on_set") {
        return Err(LoweringError::native(format!(
            "place_counters_on_set expected op = place_counters_on_set, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("place_counters_on_set deserialize failed: {}", err))
    })
}

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "reanimate requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("reanimate payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K07_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native("reanimate payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("reanimate") {
        return Err(LoweringError::native(format!(
            "reanimate expected op = reanimate, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("reanimate deserialize failed: {}", err))
    })
}

pub fn parse_resolve_stack_counter_followup_spec(schema_version: u16, node: &Value) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "resolve_stack_counter_followup requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("resolve_stack_counter_followup payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K08_RESOLVE_STACK_COUNTER_FOLLOWUP_EXACT_KEYS) {
        return Err(LoweringError::native("resolve_stack_counter_followup payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("resolve_stack_counter_followup") {
        return Err(LoweringError::native(format!(
            "resolve_stack_counter_followup expected op = resolve_stack_counter_followup, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("resolve_stack_counter_followup deserialize failed: {}", err))
    })
}

pub fn parse_apply_if_public_condition_8584e96f_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicCondition8584e96fSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition__8584e96f requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition__8584e96f payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K09_APPLY_IF_PUBLIC_CONDITION_8584E96F_EXACT_KEYS) {
        return Err(LoweringError::native("apply_if_public_condition__8584e96f payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("apply_if_public_condition") {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition__8584e96f expected op = apply_if_public_condition, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("apply_if_public_condition__8584e96f deserialize failed: {}", err))
    })
}

pub fn parse_possibility_storm_hand_cast_spec(schema_version: u16, node: &Value) -> LoweringResult<PossibilityStormHandCastSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "possibility_storm_hand_cast requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("possibility_storm_hand_cast payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K10_POSSIBILITY_STORM_HAND_CAST_EXACT_KEYS) {
        return Err(LoweringError::native("possibility_storm_hand_cast payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("possibility_storm_hand_cast") {
        return Err(LoweringError::native(format!(
            "possibility_storm_hand_cast expected op = possibility_storm_hand_cast, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("possibility_storm_hand_cast deserialize failed: {}", err))
    })
}

pub fn parse_permission_cast_self_graveyard_fixed_payment_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionCastSelfGraveyardFixedPaymentV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "permission.cast.self-graveyard-fixed-payment.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("permission.cast.self-graveyard-fixed-payment.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K11_PERMISSION_CAST_SELF_GRAVEYARD_FIXED_PAYMENT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("permission.cast.self-graveyard-fixed-payment.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("permission.cast.self-graveyard-fixed-payment.v1") {
        return Err(LoweringError::native(format!(
            "permission.cast.self-graveyard-fixed-payment.v1 expected handler_id = permission.cast.self-graveyard-fixed-payment.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("permission.cast.self-graveyard-fixed-payment.v1 deserialize failed: {}", err))
    })
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K12_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("draw payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("draw") {
        return Err(LoweringError::native(format!(
            "draw expected op = draw, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("draw deserialize failed: {}", err))
    })
}

pub fn parse_extra_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ExtraTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "extra_turn requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("extra_turn payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K13_EXTRA_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("extra_turn payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("extra_turn") {
        return Err(LoweringError::native(format!(
            "extra_turn expected op = extra_turn, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("extra_turn deserialize failed: {}", err))
    })
}

pub fn parse_p2_b7_36_burning_tree_shaman_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B736BurningTreeShamanSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "p2_b7_36_burning_tree_shaman requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("p2_b7_36_burning_tree_shaman payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K14_P2_B7_36_BURNING_TREE_SHAMAN_EXACT_KEYS) {
        return Err(LoweringError::native("p2_b7_36_burning_tree_shaman payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("p2_b7_36_burning_tree_shaman") {
        return Err(LoweringError::native(format!(
            "p2_b7_36_burning_tree_shaman expected op = p2_b7_36_burning_tree_shaman, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("p2_b7_36_burning_tree_shaman deserialize failed: {}", err))
    })
}

pub fn parse_ability_static_query_characteristic_modifier_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.query-characteristic-modifier.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.query-characteristic-modifier.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K15_ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.query-characteristic-modifier.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("ability.static.query-characteristic-modifier.v1") {
        return Err(LoweringError::native(format!(
            "ability.static.query-characteristic-modifier.v1 expected handler_id = ability.static.query-characteristic-modifier.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("ability.static.query-characteristic-modifier.v1 deserialize failed: {}", err))
    })
}

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "search requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("search payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K16_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native("search payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("search") {
        return Err(LoweringError::native(format!(
            "search expected op = search, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("search deserialize failed: {}", err))
    })
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K17_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native("printed-keyword-list-v1 payload keys mismatch"));
    }
    let tag = map.get("ability_id").and_then(Value::as_str);
    if tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1 expected ability_id = static:front:n1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("printed-keyword-list-v1 deserialize failed: {}", err))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.ability.fixed-query-keyword-grant.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.ability.fixed-query-keyword-grant.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K18_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.ability.fixed-query-keyword-grant.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("continuous.ability.fixed-query-keyword-grant.v1") {
        return Err(LoweringError::native(format!(
            "continuous.ability.fixed-query-keyword-grant.v1 expected handler_id = continuous.ability.fixed-query-keyword-grant.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("continuous.ability.fixed-query-keyword-grant.v1 deserialize failed: {}", err))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_stats_until_end_of_turn payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K19_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("modify_stats_until_end_of_turn payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("modify_stats_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn expected op = modify_stats_until_end_of_turn, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("modify_stats_until_end_of_turn deserialize failed: {}", err))
    })
}

pub fn parse_replacement_zone_static_source_damage_death_exile_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneStaticSourceDamageDeathExileV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.static-source-damage-death-exile.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.static-source-damage-death-exile.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K20_REPLACEMENT_ZONE_STATIC_SOURCE_DAMAGE_DEATH_EXILE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.zone.static-source-damage-death-exile.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("replacement.zone.static-source-damage-death-exile.v1") {
        return Err(LoweringError::native(format!(
            "replacement.zone.static-source-damage-death-exile.v1 expected handler_id = replacement.zone.static-source-damage-death-exile.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("replacement.zone.static-source-damage-death-exile.v1 deserialize failed: {}", err))
    })
}

pub fn parse_draw_85d87087_spec(schema_version: u16, node: &Value) -> LoweringResult<Draw85d87087Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw__85d87087 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw__85d87087 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K21_DRAW_85D87087_EXACT_KEYS) {
        return Err(LoweringError::native("draw__85d87087 payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("draw") {
        return Err(LoweringError::native(format!(
            "draw__85d87087 expected op = draw, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("draw__85d87087 deserialize failed: {}", err))
    })
}

pub fn parse_offer_optional_mana_payment_85dda096_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment85dda096Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment__85dda096 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment__85dda096 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K22_OFFER_OPTIONAL_MANA_PAYMENT_85DDA096_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_mana_payment__85dda096 payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("offer_optional_mana_payment") {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment__85dda096 expected op = offer_optional_mana_payment, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("offer_optional_mana_payment__85dda096 deserialize failed: {}", err))
    })
}

pub fn parse_return_graveyard_targets_to_owner_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnGraveyardTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "return_graveyard_targets_to_owner_hand requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("return_graveyard_targets_to_owner_hand payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K23_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native("return_graveyard_targets_to_owner_hand payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("return_graveyard_targets_to_owner_hand") {
        return Err(LoweringError::native(format!(
            "return_graveyard_targets_to_owner_hand expected op = return_graveyard_targets_to_owner_hand, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("return_graveyard_targets_to_owner_hand deserialize failed: {}", err))
    })
}

pub fn parse_draw_85e1791f_spec(schema_version: u16, node: &Value) -> LoweringResult<Draw85e1791fSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw__85e1791f requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw__85e1791f payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K24_DRAW_85E1791F_EXACT_KEYS) {
        return Err(LoweringError::native("draw__85e1791f payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("draw") {
        return Err(LoweringError::native(format!(
            "draw__85e1791f expected op = draw, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("draw__85e1791f deserialize failed: {}", err))
    })
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "grant_declaration_restriction_until_end_of_turn requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("grant_declaration_restriction_until_end_of_turn payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K25_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("grant_declaration_restriction_until_end_of_turn payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("grant_declaration_restriction_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "grant_declaration_restriction_until_end_of_turn expected op = grant_declaration_restriction_until_end_of_turn, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("grant_declaration_restriction_until_end_of_turn deserialize failed: {}", err))
    })
}

pub fn parse_fixed_nonrepeating_modal_0731b72d4cdf8f91_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedNonrepeatingModal0731b72d4cdf8f91V1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-nonrepeating-modal-0731b72d4cdf8f91-v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-nonrepeating-modal-0731b72d4cdf8f91-v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K26_FIXED_NONREPEATING_MODAL_0731B72D4CDF8F91_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-nonrepeating-modal-0731b72d4cdf8f91-v1 payload keys mismatch"));
    }
    let tag = map.get("ability_id").and_then(Value::as_str);
    if tag != Some("trigger:front:n2") {
        return Err(LoweringError::native(format!(
            "fixed-nonrepeating-modal-0731b72d4cdf8f91-v1 expected ability_id = trigger:front:n2, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("fixed-nonrepeating-modal-0731b72d4cdf8f91-v1 deserialize failed: {}", err))
    })
}

pub fn parse_lose_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "lose_life requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("lose_life payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K27_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native("lose_life payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("lose_life") {
        return Err(LoweringError::native(format!(
            "lose_life expected op = lose_life, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("lose_life deserialize failed: {}", err))
    })
}

pub fn parse_modify_stats_until_end_of_turn_8603bf74_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurn8603bf74Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn__8603bf74 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_stats_until_end_of_turn__8603bf74 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K28_MODIFY_STATS_UNTIL_END_OF_TURN_8603BF74_EXACT_KEYS) {
        return Err(LoweringError::native("modify_stats_until_end_of_turn__8603bf74 payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("modify_stats_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn__8603bf74 expected op = modify_stats_until_end_of_turn, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("modify_stats_until_end_of_turn__8603bf74 deserialize failed: {}", err))
    })
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.attached.fixed-characteristics.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K29_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.attached.fixed-characteristics.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("continuous.attached.fixed-characteristics.v1") {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1 expected handler_id = continuous.attached.fixed-characteristics.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("continuous.attached.fixed-characteristics.v1 deserialize failed: {}", err))
    })
}

pub fn parse_earthbend_land_spec(schema_version: u16, node: &Value) -> LoweringResult<EarthbendLandSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "earthbend_land requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("earthbend_land payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K30_EARTHBEND_LAND_EXACT_KEYS) {
        return Err(LoweringError::native("earthbend_land payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("earthbend_land") {
        return Err(LoweringError::native(format!(
            "earthbend_land expected op = earthbend_land, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("earthbend_land deserialize failed: {}", err))
    })
}

pub fn parse_replacement_damage_result_controller_life_floor_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementDamageResultControllerLifeFloorV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.damage.result.controller_life_floor.v2 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.damage.result.controller_life_floor.v2 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K31_REPLACEMENT_DAMAGE_RESULT_CONTROLLER_LIFE_FLOOR_V2_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.damage.result.controller_life_floor.v2 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("replacement.damage.result.controller_life_floor.v2") {
        return Err(LoweringError::native(format!(
            "replacement.damage.result.controller_life_floor.v2 expected handler_id = replacement.damage.result.controller_life_floor.v2, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("replacement.damage.result.controller_life_floor.v2 deserialize failed: {}", err))
    })
}

pub fn parse_shuffle_into_library_spec(schema_version: u16, node: &Value) -> LoweringResult<ShuffleIntoLibrarySpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "shuffle_into_library requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("shuffle_into_library payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K32_SHUFFLE_INTO_LIBRARY_EXACT_KEYS) {
        return Err(LoweringError::native("shuffle_into_library payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("shuffle_into_library") {
        return Err(LoweringError::native(format!(
            "shuffle_into_library expected op = shuffle_into_library, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("shuffle_into_library deserialize failed: {}", err))
    })
}

pub fn parse_continuous_attached_fixed_characteristics_v1_860eb9eb_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1860eb9ebSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1__860eb9eb requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.attached.fixed-characteristics.v1__860eb9eb payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K33_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_860EB9EB_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.attached.fixed-characteristics.v1__860eb9eb payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("continuous.attached.fixed-characteristics.v1") {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1__860eb9eb expected handler_id = continuous.attached.fixed-characteristics.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("continuous.attached.fixed-characteristics.v1__860eb9eb deserialize failed: {}", err))
    })
}

pub fn parse_printed_keyword_list_v1_86177c7e_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV186177c7eSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1__86177c7e requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1__86177c7e payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K34_PRINTED_KEYWORD_LIST_V1_86177C7E_EXACT_KEYS) {
        return Err(LoweringError::native("printed-keyword-list-v1__86177c7e payload keys mismatch"));
    }
    let tag = map.get("ability_id").and_then(Value::as_str);
    if tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1__86177c7e expected ability_id = static:front:n1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("printed-keyword-list-v1__86177c7e deserialize failed: {}", err))
    })
}

pub fn parse_replacement_zone_external_entry_tapped_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneExternalEntryTappedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.external-entry-tapped.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.external-entry-tapped.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K35_REPLACEMENT_ZONE_EXTERNAL_ENTRY_TAPPED_V1_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.zone.external-entry-tapped.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("replacement.zone.external-entry-tapped.v1") {
        return Err(LoweringError::native(format!(
            "replacement.zone.external-entry-tapped.v1 expected handler_id = replacement.zone.external-entry-tapped.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("replacement.zone.external-entry-tapped.v1 deserialize failed: {}", err))
    })
}

pub fn parse_apply_if_public_condition_862511a3_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicCondition862511a3Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition__862511a3 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition__862511a3 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K36_APPLY_IF_PUBLIC_CONDITION_862511A3_EXACT_KEYS) {
        return Err(LoweringError::native("apply_if_public_condition__862511a3 payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("apply_if_public_condition") {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition__862511a3 expected op = apply_if_public_condition, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("apply_if_public_condition__862511a3 deserialize failed: {}", err))
    })
}

pub fn parse_creature_power_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "creature_power_damage requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("creature_power_damage payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K37_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native("creature_power_damage payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("creature_power_damage") {
        return Err(LoweringError::native(format!(
            "creature_power_damage expected op = creature_power_damage, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("creature_power_damage deserialize failed: {}", err))
    })
}

pub fn parse_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "counter_stack_target requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("counter_stack_target payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K38_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native("counter_stack_target payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("counter_stack_target") {
        return Err(LoweringError::native(format!(
            "counter_stack_target expected op = counter_stack_target, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("counter_stack_target deserialize failed: {}", err))
    })
}

pub fn parse_casting_cost_splice_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CastingCostSpliceV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "casting.cost.splice.v1 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("casting.cost.splice.v1 payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K39_CASTING_COST_SPLICE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("casting.cost.splice.v1 payload keys mismatch"));
    }
    let tag = map.get("handler_id").and_then(Value::as_str);
    if tag != Some("casting.cost.splice.v1") {
        return Err(LoweringError::native(format!(
            "casting.cost.splice.v1 expected handler_id = casting.cost.splice.v1, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("casting.cost.splice.v1 deserialize failed: {}", err))
    })
}

pub fn parse_mill_spec(schema_version: u16, node: &Value) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "mill requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("mill payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K40_MILL_EXACT_KEYS) {
        return Err(LoweringError::native("mill payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("mill") {
        return Err(LoweringError::native(format!(
            "mill expected op = mill, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("mill deserialize failed: {}", err))
    })
}

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "linked_exile_return requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("linked_exile_return payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K41_LINKED_EXILE_RETURN_EXACT_KEYS) {
        return Err(LoweringError::native("linked_exile_return payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("linked_exile_return") {
        return Err(LoweringError::native(format!(
            "linked_exile_return expected op = linked_exile_return, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("linked_exile_return deserialize failed: {}", err))
    })
}

pub fn parse_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "bounce requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("bounce payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K42_BOUNCE_EXACT_KEYS) {
        return Err(LoweringError::native("bounce payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("bounce") {
        return Err(LoweringError::native(format!(
            "bounce expected op = bounce, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("bounce deserialize failed: {}", err))
    })
}

pub fn parse_printed_keyword_list_v1_8652d88f_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV18652d88fSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1__8652d88f requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1__8652d88f payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K43_PRINTED_KEYWORD_LIST_V1_8652D88F_EXACT_KEYS) {
        return Err(LoweringError::native("printed-keyword-list-v1__8652d88f payload keys mismatch"));
    }
    let tag = map.get("ability_id").and_then(Value::as_str);
    if tag != Some("static:front:n2") {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1__8652d88f expected ability_id = static:front:n2, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("printed-keyword-list-v1__8652d88f deserialize failed: {}", err))
    })
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K44_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native("place_counters payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("place_counters") {
        return Err(LoweringError::native(format!(
            "place_counters expected op = place_counters, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("place_counters deserialize failed: {}", err))
    })
}

pub fn parse_destroy_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "destroy requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("destroy payload must be a JSON object")
    })?;
    if !has_exact_keys(map, K45_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native("destroy payload keys mismatch"));
    }
    let tag = map.get("op").and_then(Value::as_str);
    if tag != Some("destroy") {
        return Err(LoweringError::native(format!(
            "destroy expected op = destroy, got {:?}",
            tag
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("destroy deserialize failed: {}", err))
    })
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2943Spec {
    RestrictionActivationFixedPublicV1(RestrictionActivationFixedPublicV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    AbilityStaticCrewPowerBonusV1(AbilityStaticCrewPowerBonusV1Spec),
    PermissionActionEquipInstantV1(PermissionActionEquipInstantV1Spec),
    PlaceCountersOnSet(PlaceCountersOnSetSpec),
    Reanimate(ReanimateSpec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    ApplyIfPublicCondition8584e96f(ApplyIfPublicCondition8584e96fSpec),
    PossibilityStormHandCast(PossibilityStormHandCastSpec),
    PermissionCastSelfGraveyardFixedPaymentV1(PermissionCastSelfGraveyardFixedPaymentV1Spec),
    Draw(DrawSpec),
    ExtraTurn(ExtraTurnSpec),
    P2B736BurningTreeShaman(P2B736BurningTreeShamanSpec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    Search(SearchSpec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ReplacementZoneStaticSourceDamageDeathExileV1(ReplacementZoneStaticSourceDamageDeathExileV1Spec),
    Draw85d87087(Draw85d87087Spec),
    OfferOptionalManaPayment85dda096(OfferOptionalManaPayment85dda096Spec),
    ReturnGraveyardTargetsToOwnerHand(ReturnGraveyardTargetsToOwnerHandSpec),
    Draw85e1791f(Draw85e1791fSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    FixedNonrepeatingModal0731b72d4cdf8f91V1(FixedNonrepeatingModal0731b72d4cdf8f91V1Spec),
    LoseLife(LoseLifeSpec),
    ModifyStatsUntilEndOfTurn8603bf74(ModifyStatsUntilEndOfTurn8603bf74Spec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    EarthbendLand(EarthbendLandSpec),
    ReplacementDamageResultControllerLifeFloorV2(ReplacementDamageResultControllerLifeFloorV2Spec),
    ShuffleIntoLibrary(ShuffleIntoLibrarySpec),
    ContinuousAttachedFixedCharacteristicsV1860eb9eb(ContinuousAttachedFixedCharacteristicsV1860eb9ebSpec),
    PrintedKeywordListV186177c7e(PrintedKeywordListV186177c7eSpec),
    ReplacementZoneExternalEntryTappedV1(ReplacementZoneExternalEntryTappedV1Spec),
    ApplyIfPublicCondition862511a3(ApplyIfPublicCondition862511a3Spec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    CounterStackTarget(CounterStackTargetSpec),
    CastingCostSpliceV1(CastingCostSpliceV1Spec),
    Mill(MillSpec),
    LinkedExileReturn(LinkedExileReturnSpec),
    Bounce(BounceSpec),
    PrintedKeywordListV18652d88f(PrintedKeywordListV18652d88fSpec),
    PlaceCounters(PlaceCountersSpec),
    Destroy(DestroySpec),
}

pub fn dispatch_w8_bulk_2_9_43(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2943Spec>> {
    if schema_version < MIN_W8_BULK_2_9_43_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_43 requires schema_version >= {}, got {}",
            MIN_W8_BULK_2_9_43_SCHEMA_VERSION,
            schema_version
        )));
    }
    let parsed = match family {
        "restriction.activation.fixed-public.v1" => Some(W8Bulk2943Spec::RestrictionActivationFixedPublicV1(parse_restriction_activation_fixed_public_v1_spec(schema_version, node)?)),
        "offer_optional_mana_payment" => Some(W8Bulk2943Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?)),
        "apply_if_public_condition" => Some(W8Bulk2943Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?)),
        "ability.static.crew-power-bonus.v1" => Some(W8Bulk2943Spec::AbilityStaticCrewPowerBonusV1(parse_ability_static_crew_power_bonus_v1_spec(schema_version, node)?)),
        "permission.action.equip-instant.v1" => Some(W8Bulk2943Spec::PermissionActionEquipInstantV1(parse_permission_action_equip_instant_v1_spec(schema_version, node)?)),
        "place_counters_on_set" => Some(W8Bulk2943Spec::PlaceCountersOnSet(parse_place_counters_on_set_spec(schema_version, node)?)),
        "reanimate" => Some(W8Bulk2943Spec::Reanimate(parse_reanimate_spec(schema_version, node)?)),
        "resolve_stack_counter_followup" => Some(W8Bulk2943Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, node)?)),
        "apply_if_public_condition__8584e96f" => Some(W8Bulk2943Spec::ApplyIfPublicCondition8584e96f(parse_apply_if_public_condition_8584e96f_spec(schema_version, node)?)),
        "possibility_storm_hand_cast" => Some(W8Bulk2943Spec::PossibilityStormHandCast(parse_possibility_storm_hand_cast_spec(schema_version, node)?)),
        "permission.cast.self-graveyard-fixed-payment.v1" => Some(W8Bulk2943Spec::PermissionCastSelfGraveyardFixedPaymentV1(parse_permission_cast_self_graveyard_fixed_payment_v1_spec(schema_version, node)?)),
        "draw" => Some(W8Bulk2943Spec::Draw(parse_draw_spec(schema_version, node)?)),
        "extra_turn" => Some(W8Bulk2943Spec::ExtraTurn(parse_extra_turn_spec(schema_version, node)?)),
        "p2_b7_36_burning_tree_shaman" => Some(W8Bulk2943Spec::P2B736BurningTreeShaman(parse_p2_b7_36_burning_tree_shaman_spec(schema_version, node)?)),
        "ability.static.query-characteristic-modifier.v1" => Some(W8Bulk2943Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v1_spec(schema_version, node)?)),
        "search" => Some(W8Bulk2943Spec::Search(parse_search_spec(schema_version, node)?)),
        "printed-keyword-list-v1" => Some(W8Bulk2943Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?)),
        "continuous.ability.fixed-query-keyword-grant.v1" => Some(W8Bulk2943Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, node)?)),
        "modify_stats_until_end_of_turn" => Some(W8Bulk2943Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?)),
        "replacement.zone.static-source-damage-death-exile.v1" => Some(W8Bulk2943Spec::ReplacementZoneStaticSourceDamageDeathExileV1(parse_replacement_zone_static_source_damage_death_exile_v1_spec(schema_version, node)?)),
        "draw__85d87087" => Some(W8Bulk2943Spec::Draw85d87087(parse_draw_85d87087_spec(schema_version, node)?)),
        "offer_optional_mana_payment__85dda096" => Some(W8Bulk2943Spec::OfferOptionalManaPayment85dda096(parse_offer_optional_mana_payment_85dda096_spec(schema_version, node)?)),
        "return_graveyard_targets_to_owner_hand" => Some(W8Bulk2943Spec::ReturnGraveyardTargetsToOwnerHand(parse_return_graveyard_targets_to_owner_hand_spec(schema_version, node)?)),
        "draw__85e1791f" => Some(W8Bulk2943Spec::Draw85e1791f(parse_draw_85e1791f_spec(schema_version, node)?)),
        "grant_declaration_restriction_until_end_of_turn" => Some(W8Bulk2943Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, node)?)),
        "fixed-nonrepeating-modal-0731b72d4cdf8f91-v1" => Some(W8Bulk2943Spec::FixedNonrepeatingModal0731b72d4cdf8f91V1(parse_fixed_nonrepeating_modal_0731b72d4cdf8f91_v1_spec(schema_version, node)?)),
        "lose_life" => Some(W8Bulk2943Spec::LoseLife(parse_lose_life_spec(schema_version, node)?)),
        "modify_stats_until_end_of_turn__8603bf74" => Some(W8Bulk2943Spec::ModifyStatsUntilEndOfTurn8603bf74(parse_modify_stats_until_end_of_turn_8603bf74_spec(schema_version, node)?)),
        "continuous.attached.fixed-characteristics.v1" => Some(W8Bulk2943Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node)?)),
        "earthbend_land" => Some(W8Bulk2943Spec::EarthbendLand(parse_earthbend_land_spec(schema_version, node)?)),
        "replacement.damage.result.controller_life_floor.v2" => Some(W8Bulk2943Spec::ReplacementDamageResultControllerLifeFloorV2(parse_replacement_damage_result_controller_life_floor_v2_spec(schema_version, node)?)),
        "shuffle_into_library" => Some(W8Bulk2943Spec::ShuffleIntoLibrary(parse_shuffle_into_library_spec(schema_version, node)?)),
        "continuous.attached.fixed-characteristics.v1__860eb9eb" => Some(W8Bulk2943Spec::ContinuousAttachedFixedCharacteristicsV1860eb9eb(parse_continuous_attached_fixed_characteristics_v1_860eb9eb_spec(schema_version, node)?)),
        "printed-keyword-list-v1__86177c7e" => Some(W8Bulk2943Spec::PrintedKeywordListV186177c7e(parse_printed_keyword_list_v1_86177c7e_spec(schema_version, node)?)),
        "replacement.zone.external-entry-tapped.v1" => Some(W8Bulk2943Spec::ReplacementZoneExternalEntryTappedV1(parse_replacement_zone_external_entry_tapped_v1_spec(schema_version, node)?)),
        "apply_if_public_condition__862511a3" => Some(W8Bulk2943Spec::ApplyIfPublicCondition862511a3(parse_apply_if_public_condition_862511a3_spec(schema_version, node)?)),
        "creature_power_damage" => Some(W8Bulk2943Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, node)?)),
        "counter_stack_target" => Some(W8Bulk2943Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, node)?)),
        "casting.cost.splice.v1" => Some(W8Bulk2943Spec::CastingCostSpliceV1(parse_casting_cost_splice_v1_spec(schema_version, node)?)),
        "mill" => Some(W8Bulk2943Spec::Mill(parse_mill_spec(schema_version, node)?)),
        "linked_exile_return" => Some(W8Bulk2943Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, node)?)),
        "bounce" => Some(W8Bulk2943Spec::Bounce(parse_bounce_spec(schema_version, node)?)),
        "printed-keyword-list-v1__8652d88f" => Some(W8Bulk2943Spec::PrintedKeywordListV18652d88f(parse_printed_keyword_list_v1_8652d88f_spec(schema_version, node)?)),
        "place_counters" => Some(W8Bulk2943Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?)),
        "destroy" => Some(W8Bulk2943Spec::Destroy(parse_destroy_spec(schema_version, node)?)),
        _ => None,
    };
    Ok(parsed)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid sample JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"ability_scope\": \"cycling\", \"controller_relation\": \"any\", \"event\": \"activation.permission\", \"handler_id\": \"restriction.activation.fixed-public.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"prevents_untap\": false, \"schema_version\": 1, \"subject_relation\": \"cycling_players\"}");
        let s01 = parse_restriction_activation_fixed_public_v1_spec(6, &n01).expect("restriction.activation.fixed-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "restriction.activation.fixed-public.v1", &n01).expect("dispatch"), Some(W8Bulk2943Spec::RestrictionActivationFixedPublicV1(ref d)) if d == &s01));
        let n02 = sample_payload("{\"cost\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"effects\": [{\"attacking_card_entry\": {\"attacking_entry\": {\"schema_version\": 1}, \"card\": \"$source\", \"controller\": \"$controller\", \"destination\": \"battlefield\", \"from\": \"graveyard\", \"op\": \"move\", \"source_identity\": \"$context.source_logical_object_id\", \"tapped\": true}, \"op\": \"choose_option\", \"player\": \"$controller\"}], \"op\": \"offer_optional_mana_payment\", \"player\": \"$controller\"}");
        let s02 = parse_offer_optional_mana_payment_spec(6, &n02).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "offer_optional_mana_payment", &n02).expect("dispatch"), Some(W8Bulk2943Spec::OfferOptionalManaPayment(ref d)) if d == &s02));
        let n03 = sample_payload("{\"cast_fact\": \"$context.kicked\", \"condition\": {\"kind\": \"kicked_cast\", \"schema_version\": 1}, \"effects\": [{\"actor\": \"$controller\", \"count\": 3, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$target.0\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"target\": \"$target.0\", \"then\": \"discard\", \"zone\": \"hand\"}], \"mechanic_ids\": [\"fixed-affected-player-discard\", \"cr-402-hand\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"actor\": \"$controller\", \"count\": 2, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$target.0\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"target\": \"$target.0\", \"then\": \"discard\", \"zone\": \"hand\"}], \"otherwise_mechanic_ids\": [\"fixed-affected-player-discard\", \"cr-402-hand\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 5}");
        let s03 = parse_apply_if_public_condition_spec(6, &n03).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "apply_if_public_condition", &n03).expect("dispatch"), Some(W8Bulk2943Spec::ApplyIfPublicCondition(ref d)) if d == &s03));
        let n04 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"crew_power_bonus\", \"value\": {\"amount\": 2, \"schema_version\": 1}}, \"handler_id\": \"ability.static.crew-power-bonus.v1\", \"schema_version\": 1}");
        let s04 = parse_ability_static_crew_power_bonus_v1_spec(6, &n04).expect("ability.static.crew-power-bonus.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "ability.static.crew-power-bonus.v1", &n04).expect("dispatch"), Some(W8Bulk2943Spec::AbilityStaticCrewPowerBonusV1(ref d)) if d == &s04));
        let n05 = sample_payload("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.equip-instant.v1\", \"permission\": \"activate_equip_at_instant_any_turn\", \"schema_version\": 1}");
        let s05 = parse_permission_action_equip_instant_v1_spec(6, &n05).expect("permission.action.equip-instant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "permission.action.equip-instant.v1", &n05).expect("dispatch"), Some(W8Bulk2943Spec::PermissionActionEquipInstantV1(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"amount\": 1, \"counter\": \"+1/+1\", \"op\": \"place_counters_on_set\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}");
        let s06 = parse_place_counters_on_set_spec(6, &n06).expect("place_counters_on_set");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "place_counters_on_set", &n06).expect("dispatch"), Some(W8Bulk2943Spec::PlaceCountersOnSet(ref d)) if d == &s06));
        let n07 = sample_payload("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": true}");
        let s07 = parse_reanimate_spec(6, &n07).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "reanimate", &n07).expect("dispatch"), Some(W8Bulk2943Spec::Reanimate(ref d)) if d == &s07));
        let n08 = sample_payload("{\"followups\": [{\"op\": \"tempt_with_the_ring\", \"player\": \"$controller\"}], \"op\": \"resolve_stack_counter_followup\", \"schema_version\": 2, \"stack\": \"$target.0\", \"subject\": \"legendary_creature_spell\"}");
        let s08 = parse_resolve_stack_counter_followup_spec(6, &n08).expect("resolve_stack_counter_followup");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "resolve_stack_counter_followup", &n08).expect("dispatch"), Some(W8Bulk2943Spec::ResolveStackCounterFollowup(ref d)) if d == &s08));
        let n09 = sample_payload("{\"condition\": {\"condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"source_matches_query\", \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [\"knight\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"quantity\": null, \"schema_version\": 2}, \"kind\": \"bound_preparation_condition\", \"schema_version\": 1, \"scope\": \"target\"}, \"condition_target\": \"$target.0\", \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 2, \"toughness\": 1}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [], \"otherwise_mechanic_ids\": [], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 16, \"target_binding\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}");
        let s09 = parse_apply_if_public_condition_8584e96f_spec(6, &n09).expect("apply_if_public_condition__8584e96f");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "apply_if_public_condition__8584e96f", &n09).expect("dispatch"), Some(W8Bulk2943Spec::ApplyIfPublicCondition8584e96f(ref d)) if d == &s09));
        let n10 = sample_payload("{\"op\": \"possibility_storm_hand_cast\", \"schema_version\": 1}");
        let s10 = parse_possibility_storm_hand_cast_spec(6, &n10).expect("possibility_storm_hand_cast");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "possibility_storm_hand_cast", &n10).expect("dispatch"), Some(W8Bulk2943Spec::PossibilityStormHandCast(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"event\": \"cast.zone.permission\", \"handler_id\": \"permission.cast.self-graveyard-fixed-payment.v1\", \"payment\": {\"additional_costs\": [], \"generic_per_other_creature_card\": 1, \"kind\": \"self_graveyard_fixed_payment\", \"mana_cost\": null, \"schema_version\": 2}, \"requires_complete_card_program\": true, \"schema_version\": 1, \"source_zone\": \"graveyard\"}");
        let s11 = parse_permission_cast_self_graveyard_fixed_payment_v1_spec(6, &n11).expect("permission.cast.self-graveyard-fixed-payment.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "permission.cast.self-graveyard-fixed-payment.v1", &n11).expect("dispatch"), Some(W8Bulk2943Spec::PermissionCastSelfGraveyardFixedPaymentV1(ref d)) if d == &s11));
        let n12 = sample_payload("{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s12 = parse_draw_spec(6, &n12).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "draw", &n12).expect("dispatch"), Some(W8Bulk2943Spec::Draw(ref d)) if d == &s12));
        let n13 = sample_payload("{\"op\": \"extra_turn\", \"player\": \"$target.0\", \"source\": \"$source\"}");
        let s13 = parse_extra_turn_spec(6, &n13).expect("extra_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "extra_turn", &n13).expect("dispatch"), Some(W8Bulk2943Spec::ExtraTurn(ref d)) if d == &s13));
        let n14 = sample_payload("{\"op\": \"p2_b7_36_burning_tree_shaman\", \"p2_b7_36_version\": 1, \"player\": \"$controller\"}");
        let s14 = parse_p2_b7_36_burning_tree_shaman_spec(6, &n14).expect("p2_b7_36_burning_tree_shaman");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "p2_b7_36_burning_tree_shaman", &n14).expect("dispatch"), Some(W8Bulk2943Spec::P2B736BurningTreeShaman(ref d)) if d == &s14));
        let n15 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"query_characteristic_modifier\", \"value\": {\"add_abilities\": [], \"calculation\": \"per_matching_object\", \"minimum_count\": 0, \"power\": 1, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": true, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [\"flying\"], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"object_count\", \"schema_version\": 6, \"scope\": \"all_zones\"}, \"schema_version\": 1, \"toughness\": 1}}, \"handler_id\": \"ability.static.query-characteristic-modifier.v1\", \"schema_version\": 1}");
        let s15 = parse_ability_static_query_characteristic_modifier_v1_spec(6, &n15).expect("ability.static.query-characteristic-modifier.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "ability.static.query-characteristic-modifier.v1", &n15).expect("dispatch"), Some(W8Bulk2943Spec::AbilityStaticQueryCharacteristicModifierV1(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"count\": {\"maximum\": 2, \"minimum\": 0}, \"destination\": \"battlefield\", \"enters_tapped_override\": true, \"op\": \"search\", \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s16 = parse_search_spec(6, &n16).expect("search");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "search", &n16).expect("dispatch"), Some(W8Bulk2943Spec::Search(ref d)) if d == &s16));
        let n17 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Goblin-town Flunkies \u{2014} Haste\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"haste\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0829051c3ab731f9f3d685a9fb46bada814ac6775a0260499d8a8d02c680f9e6\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"c4fc6dba811481315475c2962ad00a2231d377c39d83bad4f4ca607d75a172ca\", \"source_oracle_hash\": \"aa51ecbe4278f05035ff266375e1c4ae5bb0fa2c709e819d516b8a25617882af\", \"source_rulings_hash\": \"32d785ebe9f06fab2cb1aaf17b0942561ce11d9b987e3c8a8a88da74bbf51feb\", \"source_span\": {\"end\": 5, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"85ceb4ac-7a1c-4c7e-95a3-515a5b5d6116:static:front:n1\", \"source_span\": {\"end\": 5, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0829051c3ab731f9f3d685a9fb46bada814ac6775a0260499d8a8d02c680f9e6\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s17 = parse_printed_keyword_list_v1_spec(6, &n17).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "printed-keyword-list-v1", &n17).expect("dispatch"), Some(W8Bulk2943Spec::PrintedKeywordListV1(ref d)) if d == &s17));
        let n18 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"attacking\": true, \"blocking\": null, \"counter_name\": null, \"enchanted\": null, \"entered_this_turn\": false, \"equipped\": null, \"minimum_counter_count\": null, \"modified\": null, \"monstrous\": null, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Double Strike\"]}, \"schema_version\": 1}");
        let s18 = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &n18).expect("continuous.ability.fixed-query-keyword-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "continuous.ability.fixed-query-keyword-grant.v1", &n18).expect("dispatch"), Some(W8Bulk2943Spec::ContinuousAbilityFixedQueryKeywordGrantV1(ref d)) if d == &s18));
        let n19 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": -1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"toughness\": {\"coefficient\": -1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}");
        let s19 = parse_modify_stats_until_end_of_turn_spec(6, &n19).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "modify_stats_until_end_of_turn", &n19).expect("dispatch"), Some(W8Bulk2943Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s19));
        let n20 = sample_payload("{\"dealer_scope\": \"enchanted_creature\", \"destination\": \"exile\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.static-source-damage-death-exile.v1\", \"schema_version\": 1}");
        let s20 = parse_replacement_zone_static_source_damage_death_exile_v1_spec(6, &n20).expect("replacement.zone.static-source-damage-death-exile.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "replacement.zone.static-source-damage-death-exile.v1", &n20).expect("dispatch"), Some(W8Bulk2943Spec::ReplacementZoneStaticSourceDamageDeathExileV1(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s21 = parse_draw_85d87087_spec(6, &n21).expect("draw__85d87087");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "draw__85d87087", &n21).expect("dispatch"), Some(W8Bulk2943Spec::Draw85d87087(ref d)) if d == &s21));
        let n22 = sample_payload("{\"effects\": [{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 2, \"kind\": \"energy\", \"predicate\": null, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}");
        let s22 = parse_offer_optional_mana_payment_85dda096_spec(6, &n22).expect("offer_optional_mana_payment__85dda096");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "offer_optional_mana_payment__85dda096", &n22).expect("dispatch"), Some(W8Bulk2943Spec::OfferOptionalManaPayment85dda096(ref d)) if d == &s22));
        let n23 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 1, \"op\": \"return_graveyard_targets_to_owner_hand\"}");
        let s23 = parse_return_graveyard_targets_to_owner_hand_spec(6, &n23).expect("return_graveyard_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "return_graveyard_targets_to_owner_hand", &n23).expect("dispatch"), Some(W8Bulk2943Spec::ReturnGraveyardTargetsToOwnerHand(ref d)) if d == &s23));
        let n24 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s24 = parse_draw_85e1791f_spec(6, &n24).expect("draw__85e1791f");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "draw__85e1791f", &n24).expect("dispatch"), Some(W8Bulk2943Spec::Draw85e1791f(ref d)) if d == &s24));
        let n25 = sample_payload("{\"card\": \"$target.0\", \"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": {\"kind\": \"source_block_pair\", \"schema_version\": 1}}");
        let s25 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n25).expect("grant_declaration_restriction_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "grant_declaration_restriction_until_end_of_turn", &n25).expect("dispatch"), Some(W8Bulk2943Spec::GrantDeclarationRestrictionUntilEndOfTurn(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"ability_id\": \"trigger:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_effect\", \"library.scry.fixed_controller\", \"life.change.effect\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Momo, Playful Pet \u{2014} When Momo leaves the battlefield, choose one \u{2014}\\n\u{2022} Create a Food token. (It's an artifact with \\\"{2}, {T}, Sacrifice this token: You gain 3 life.\\\")\\n\u{2022} Put a +1/+1 counter on target creature you control.\\n\u{2022} Scry 2.\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"two_tap_sac_gain_three_life_v1\", \"display_text\": \"{2}, {T}, Sacrifice this token: You gain 3 life.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Food\"}, \"controller\": \"$controller\", \"name\": \"Food Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-122-counters\", \"cr-115-targets\"]}, \"mode_id\": \"mode_2\"}, {\"definition\": {\"effects\": [{\"count\": 2, \"op\": \"scry\", \"player\": \"$controller\"}], \"groups\": [], \"mechanics\": [\"scry\"]}, \"mode_id\": \"mode_3\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"trigger-event-normalized-zone-change\", \"fixed-nonrepeating-modal\", \"cr-111-tokens\", \"cr-122-counters\", \"cr-115-targets\", \"scry\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"22a6c628da570983ef26d0c62c49b4711fbfaadd00a2ed71dd25f06ffa73d931\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"3252579153e904fb5047bb64f4df716fc8f0b1d1a67d2976d113c5e29b3f6431\", \"source_oracle_hash\": \"50c5903d3bea00685954323f9787bc38322bcc04d510f4a5b312e354bc616700\", \"source_rulings_hash\": \"fe3d365e278696621897e54dbcd80c0ee7ed8b092c66c623755d3be9d3452fba\", \"source_span\": {\"end\": 226, \"line\": 2, \"start\": 18}, \"template_id\": \"fixed-nonrepeating-modal-0731b72d4cdf8f91-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-nonrepeating-modal-0731b72d4cdf8f91-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"85ee8ab6-8db5-45d7-85ae-64838771146a:trigger:front:n2\", \"source_span\": {\"end\": 226, \"line\": 2, \"start\": 18}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"two_tap_sac_gain_three_life_v1\", \"display_text\": \"{2}, {T}, Sacrifice this token: You gain 3 life.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Food\"}, \"controller\": \"$controller\", \"name\": \"Food Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_2\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-122-counters\", \"cr-115-targets\"]}, \"mode_3\": {\"effects\": [{\"count\": 2, \"op\": \"scry\", \"player\": \"$controller\"}], \"groups\": [], \"mechanics\": [\"scry\"]}}}, \"timing_permissions\": {\"event\": \"permanent.leave.self\"}, \"triggers\": [{\"condition\": null, \"effect_nodes\": [], \"event\": \"permanent.leave.self\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"22a6c628da570983ef26d0c62c49b4711fbfaadd00a2ed71dd25f06ffa73d931\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_nonrepeating\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_effect\", \"library.scry.fixed_controller\", \"life.change.effect\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_effect\", \"library.scry.fixed_controller\", \"life.change.effect\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s26 = parse_fixed_nonrepeating_modal_0731b72d4cdf8f91_v1_spec(6, &n26).expect("fixed-nonrepeating-modal-0731b72d4cdf8f91-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "fixed-nonrepeating-modal-0731b72d4cdf8f91-v1", &n26).expect("dispatch"), Some(W8Bulk2943Spec::FixedNonrepeatingModal0731b72d4cdf8f91V1(ref d)) if d == &s26));
        let n27 = sample_payload("{\"amount\": 2, \"op\": \"lose_life\", \"player\": \"$context.player\"}");
        let s27 = parse_lose_life_spec(6, &n27).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "lose_life", &n27).expect("dispatch"), Some(W8Bulk2943Spec::LoseLife(ref d)) if d == &s27));
        let n28 = sample_payload("{\"card\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"permanent\", \"schema_version\": 2}, \"op\": \"modify_stats_until_end_of_turn\", \"power\": 1, \"toughness\": 0}");
        let s28 = parse_modify_stats_until_end_of_turn_8603bf74_spec(6, &n28).expect("modify_stats_until_end_of_turn__8603bf74");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "modify_stats_until_end_of_turn__8603bf74", &n28).expect("dispatch"), Some(W8Bulk2943Spec::ModifyStatsUntilEndOfTurn8603bf74(ref d)) if d == &s28));
        let n29 = sample_payload("{\"condition\": {\"relation\": \"source_attached_object\", \"types_all\": [\"creature\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.fixed-characteristics.v1\", \"modifier\": {\"add_abilities\": [\"Protection\"], \"add_ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"exempt_aura_incarnation\": \"$source\", \"quality\": \"W\", \"quality_kind\": \"color\", \"schema_version\": 3}}], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"schema_version\": 1}");
        let s29 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n29).expect("continuous.attached.fixed-characteristics.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "continuous.attached.fixed-characteristics.v1", &n29).expect("dispatch"), Some(W8Bulk2943Spec::ContinuousAttachedFixedCharacteristicsV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"amount\": 3, \"op\": \"earthbend_land\", \"target\": \"$target.0\"}");
        let s30 = parse_earthbend_land_spec(6, &n30).expect("earthbend_land");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "earthbend_land", &n30).expect("dispatch"), Some(W8Bulk2943Spec::EarthbendLand(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"condition\": {\"affected_player_relation\": \"source_controller\", \"requires_controlled_creature\": false}, \"event\": \"damage.results\", \"handler_id\": \"replacement.damage.result.controller_life_floor.v2\", \"modification\": {\"minimum_life\": 1}, \"schema_version\": 2}");
        let s31 = parse_replacement_damage_result_controller_life_floor_v2_spec(6, &n31).expect("replacement.damage.result.controller_life_floor.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "replacement.damage.result.controller_life_floor.v2", &n31).expect("dispatch"), Some(W8Bulk2943Spec::ReplacementDamageResultControllerLifeFloorV2(ref d)) if d == &s31));
        let n32 = sample_payload("{\"card\": \"$target.0\", \"op\": \"shuffle_into_library\"}");
        let s32 = parse_shuffle_into_library_spec(6, &n32).expect("shuffle_into_library");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "shuffle_into_library", &n32).expect("dispatch"), Some(W8Bulk2943Spec::ShuffleIntoLibrary(ref d)) if d == &s32));
        let n33 = sample_payload("{\"condition\": {\"relation\": \"source_attached_object\", \"types_all\": [\"land\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.fixed-characteristics.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n3\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {G}{G}.\", \"fixed_mana_outputs\": [{\"G\": 2}], \"mana\": {}, \"mana_ability\": true, \"schema_version\": 1, \"semantic_key\": \"860eb9eb-c318-4eae-9b54-088f667115ec:ability:granted:front:n3\", \"sorcery_speed\": false, \"tap_source\": true}}], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"schema_version\": 1}");
        let s33 = parse_continuous_attached_fixed_characteristics_v1_860eb9eb_spec(6, &n33).expect("continuous.attached.fixed-characteristics.v1__860eb9eb");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "continuous.attached.fixed-characteristics.v1__860eb9eb", &n33).expect("dispatch"), Some(W8Bulk2943Spec::ContinuousAttachedFixedCharacteristicsV1860eb9eb(ref d)) if d == &s33));
        let n34 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"damage.result.wither\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Rendclaw Trow \u{2014} Wither (This deals damage to creatures in the form of -1/-1 counters.)\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"wither\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"7b3fd3bd7e363134d96a6a32b7435407d19f3222a204c888f2ba12c188853f64\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"4b5cd306117aab52963b2e6498bdbe311e3366854745e67ded057846e08e5d2a\", \"source_oracle_hash\": \"94628648c1681c1428efbb8123b7fe591384d7d9e6c977cbcd7edcd201de07d8\", \"source_rulings_hash\": \"98cc2e558b3019d4ddf8ba39d8212097694740b05d6fdafc27acc11a8fd3591f\", \"source_span\": {\"end\": 70, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"86177c7e-a6eb-448b-baf8-aedd06f0a2f3:static:front:n1\", \"source_span\": {\"end\": 70, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"7b3fd3bd7e363134d96a6a32b7435407d19f3222a204c888f2ba12c188853f64\", \"profile\": \"commander_review\", \"reachable\": [\"counter.placement.quantity_replacement\", \"damage.amount.positive\", \"damage.result.wither\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"damage.result.wither\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s34 = parse_printed_keyword_list_v1_86177c7e_spec(6, &n34).expect("printed-keyword-list-v1__86177c7e");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "printed-keyword-list-v1__86177c7e", &n34).expect("dispatch"), Some(W8Bulk2943Spec::PrintedKeywordListV186177c7e(ref d)) if d == &s34));
        let n35 = sample_payload("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.external-entry-tapped.v1\", \"schema_version\": 1, \"source_relation\": \"opponents\", \"types_any\": [\"artifact\", \"creature\", \"land\"]}");
        let s35 = parse_replacement_zone_external_entry_tapped_v1_spec(6, &n35).expect("replacement.zone.external-entry-tapped.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "replacement.zone.external-entry-tapped.v1", &n35).expect("dispatch"), Some(W8Bulk2943Spec::ReplacementZoneExternalEntryTappedV1(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"cast_fact\": \"$context.kicked\", \"condition\": {\"kind\": \"kicked_cast\", \"schema_version\": 1}, \"effects\": [{\"keywords\": [\"Trample\"], \"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 2, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 1}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"trample\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 2, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 1}], \"otherwise_mechanic_ids\": [\"cr-611-continuous-effects\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 4}");
        let s36 = parse_apply_if_public_condition_862511a3_spec(6, &n36).expect("apply_if_public_condition__862511a3");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "apply_if_public_condition__862511a3", &n36).expect("dispatch"), Some(W8Bulk2943Spec::ApplyIfPublicCondition862511a3(ref d)) if d == &s36));
        let n37 = sample_payload("{\"kind\": \"bite\", \"op\": \"creature_power_damage\", \"source\": \"$source\", \"source_lki\": \"$context.creature_power_damage_source_lki\", \"target\": \"$target.0\", \"target_must_be_creature\": true}");
        let s37 = parse_creature_power_damage_spec(6, &n37).expect("creature_power_damage");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "creature_power_damage", &n37).expect("dispatch"), Some(W8Bulk2943Spec::CreaturePowerDamage(ref d)) if d == &s37));
        let n38 = sample_payload("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}");
        let s38 = parse_counter_stack_target_spec(6, &n38).expect("counter_stack_target");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "counter_stack_target", &n38).expect("dispatch"), Some(W8Bulk2943Spec::CounterStackTarget(ref d)) if d == &s38));
        let n39 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.cost.splice.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1, \"splice\": {\"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 1, \"W\": 0}, \"quality\": \"arcane\", \"schema_version\": 1, \"zone_change\": null}}");
        let s39 = parse_casting_cost_splice_v1_spec(6, &n39).expect("casting.cost.splice.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "casting.cost.splice.v1", &n39).expect("dispatch"), Some(W8Bulk2943Spec::CastingCostSpliceV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"count\": 2, \"followup\": {\"count\": 2, \"kind\": \"filtered_public_mill_to_hand\", \"maximum\": 1, \"minimum\": 0, \"schema_version\": 4, \"selector\": \"permanent\"}, \"op\": \"mill\", \"player\": \"$controller\"}");
        let s40 = parse_mill_spec(6, &n40).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "mill", &n40).expect("dispatch"), Some(W8Bulk2943Spec::Mill(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"card\": \"$target.0\", \"op\": \"linked_exile_return\", \"replace_linked_creature_exile\": \"retain\"}");
        let s41 = parse_linked_exile_return_spec(6, &n41).expect("linked_exile_return");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "linked_exile_return", &n41).expect("dispatch"), Some(W8Bulk2943Spec::LinkedExileReturn(ref d)) if d == &s41));
        let n42 = sample_payload("{\"card\": \"$target.0\", \"op\": \"bounce\"}");
        let s42 = parse_bounce_spec(6, &n42).expect("bounce");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "bounce", &n42).expect("dispatch"), Some(W8Bulk2943Spec::Bounce(ref d)) if d == &s42));
        let n43 = sample_payload("{\"ability_id\": \"static:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\", \"combat.damage.participation.strike_steps\", \"damage.result.lifelink\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Boon-Bringer Valkyrie \u{2014} Flying, first strike, lifelink\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\", \"first strike\", \"lifelink\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"07fd65c7f60c0bb54ed6dab48b30dac12c8efba6bea388276532a3201b49cfd9\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"2ffa3fe2cbdeb99af6f65628d7b53b38066b11dd0d0a553c47856f85da67e191\", \"source_oracle_hash\": \"0d3ea5a6fa40054a4100fdc9331f1e95d5793a01bdb21be8515d3b505b334b33\", \"source_rulings_hash\": \"009bd455a450c0c5007fbc73b3f1efed487bb0185c897dd8bb61f8122555bdc4\", \"source_span\": {\"end\": 188, \"line\": 2, \"start\": 158}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"8652d88f-edca-4235-b942-6e7467608de8:static:front:n2\", \"source_span\": {\"end\": 188, \"line\": 2, \"start\": 158}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"07fd65c7f60c0bb54ed6dab48b30dac12c8efba6bea388276532a3201b49cfd9\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\", \"combat.damage.participation.strike_steps\", \"damage.amount.positive\", \"damage.result.lifelink\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\", \"combat.damage.participation.strike_steps\", \"damage.result.lifelink\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s43 = parse_printed_keyword_list_v1_8652d88f_spec(6, &n43).expect("printed-keyword-list-v1__8652d88f");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "printed-keyword-list-v1__8652d88f", &n43).expect("dispatch"), Some(W8Bulk2943Spec::PrintedKeywordListV18652d88f(ref d)) if d == &s43));
        let n44 = sample_payload("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"trample\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s44 = parse_place_counters_spec(6, &n44).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "place_counters", &n44).expect("dispatch"), Some(W8Bulk2943Spec::PlaceCounters(ref d)) if d == &s44));
        let n45 = sample_payload("{\"card\": \"$event.permanent_object\", \"op\": \"destroy\"}");
        let s45 = parse_destroy_spec(6, &n45).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_43(6, "destroy", &n45).expect("dispatch"), Some(W8Bulk2943Spec::Destroy(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"ability_scope\": \"cycling\", \"controller_relation\": \"any\", \"event\": \"activation.permission\", \"handler_id\": \"restriction.activation.fixed-public.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"prevents_untap\": false, \"schema_version\": 1, \"subject_relation\": \"cycling_players\"}");
        assert!(parse_restriction_activation_fixed_public_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_43(5, "restriction.activation.fixed-public.v1", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_restriction_activation_fixed_public_v1_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("ability_scope");
        assert!(parse_restriction_activation_fixed_public_v1_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_restriction_activation_fixed_public_v1_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_43(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
