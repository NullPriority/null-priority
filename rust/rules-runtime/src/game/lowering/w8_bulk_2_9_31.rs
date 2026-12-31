//! W8_HOOKLIST:
//! Additive Wave 8Y-12 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 31)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `0` or `1`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_12_bulk_2_9_31.json`).
//!
//! Covered families (45 total):
//!  1. `ability.activated.mana.public-quantity.v1` (`AbilityActivatedManaPublicQuantityV1Spec`) -- Vivi Ornitier (0452be2a-e97a-4269-a9e3-b616265ecb2e)
//!  2. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) -- Guidelight Optimizer (045488b3-0206-4dcd-91ab-59ec542f06c0)
//!  3. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) -- Heartlash Cinder (04560bc2-df00-4f75-95a0-a63e2ce760b0)
//!  4. `draw` (`DrawSpec`) -- Thirst for Identity (045ece1e-23aa-4122-8726-86b2af4345ba)
//!  5. `offer_optional_effect` (`OfferOptionalEffectSpec`) -- Dragon Scales (04628d92-bd5e-4aff-830d-7b302bd6459e)
//!  6. `damage` (`DamageSpec`) -- Yamabushi's Flame (0462e985-c99e-4404-b212-e9d8baecce72)
//!  7. `modification.cast-cost.self-public.v1` (`ModificationCastCostSelfPublicV1Spec`) -- Macabre Reconstruction (04633ecd-eac0-426a-83a5-8e88262fca30)
//!  8. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) -- Rime Dryad (0464176d-75d2-403a-aa9d-40e85f106d01)
//!  9. `choose_objects` (`ChooseObjectsSpec`) -- Surging Might (04647861-0023-432b-9b24-77264f11e470)
//! 10. `activation.catalog.pinned.v1` (`ActivationCatalogPinnedV1Spec`) -- The Book of Exalted Deeds (046add85-952f-46ac-974a-463d2a7d3fd4)
//! 11. `mill` (`MillSpec`) -- Phenax, God of Deception (046ccc8a-ec0d-4dc5-b41d-5e8a6d86812a)
//! 12. `ability.activated.ninjutsu.v1` (`AbilityActivatedNinjutsuV1Spec`) -- Moonblade Shinobi (046e25ee-c96d-4cff-93be-f7e3379d713c)
//! 13. `activation.catalog.pinned.v1__0477b923` (`ActivationCatalogPinnedV10477b923Spec`) -- Spurnmage Advocate (0477b923-9f32-4e7f-ac08-c715cca819a4)
//! 14. `return_nonland_or_suspended` (`ReturnNonlandOrSuspendedSpec`) -- Venser's Diffusion (048f4bb9-c5da-42d4-9af0-bd8754afce1a)
//! 15. `give_control` (`GiveControlSpec`) -- Donate (049d1fb2-cce7-40e7-a633-e84cf9782d89)
//! 16. `tap_targets` (`TapTargetsSpec`) -- Gridlock (049e9963-1b74-476f-9a81-dbfae543e1c5)
//! 17. `continuous.characteristics.fixed-public-state.v1` (`ContinuousCharacteristicsFixedPublicStateV1Spec`) -- Zanam Djinn (049fc248-4e46-43de-986d-fa023a3e8792)
//! 18. `activation.catalog.pinned.v1__04aa210a` (`ActivationCatalogPinnedV104aa210aSpec`) -- Huatli, Dinosaur Knight (04aa210a-235f-4e07-87d1-0d28cdf6888b)
//! 19. `activation.catalog.pinned.v1__04c7bb20` (`ActivationCatalogPinnedV104c7bb20Spec`) -- Ogre Shaman (04c7bb20-6e40-4e79-a0ec-ced920d3491e)
//! 20. `ability.activated.mana.fixed-output.v1__04cf02dc` (`AbilityActivatedManaFixedOutputV104cf02dcSpec`) -- Lotus Bloom (04cf02dc-f053-414e-87d8-1537f25bcbf4)
//! 21. `create_token` (`CreateTokenSpec`) -- Nightsquad Commando (04cffc41-05da-45fb-82da-2c4d4108c7e1)
//! 22. `lose_life` (`LoseLifeSpec`) -- Seizan, Perverter of Truth (04d0d20f-720e-4cb6-a3ad-ea2b57bb7efa)
//! 23. `ability.activated.self-zone-move.v1` (`AbilityActivatedSelfZoneMoveV1Spec`) -- Eternal Dragon (04d8615c-3883-4251-9790-1d8a4a40e142)
//! 24. `ability.static.exert-as-attacks.v1` (`AbilityStaticExertAsAttacksV1Spec`) -- Nef-Crop Entangler (04dc245b-011f-4207-ab5c-1528037200f5)
//! 25. `destroy` (`DestroySpec`) -- Gallant Strike (04dcda3b-3401-4523-8b97-b700a14feb36)
//! 26. `continuous.ability.fixed-query-keyword-grant.v1` (`ContinuousAbilityFixedQueryKeywordGrantV1Spec`) -- Starry-Eyed Skyrider (04e615e6-4088-4170-904c-f2d4bcebed59)
//! 27. `tap` (`TapSpec`) -- Traitor's Roar (04e9ac31-3377-4a4c-9337-53ee0ada882a)
//! 28. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) -- Scapegoat (04eb4fc0-0cc5-44f1-af5a-44579125d5c2)
//! 29. `continuous.ability.fixed-query-grant.v1` (`ContinuousAbilityFixedQueryGrantV1Spec`) -- Jiang Yanggu, Wildcrafter (04f2c320-dfcc-440a-9e24-3c2083d74e7c)
//! 30. `activation.catalog.pinned.v1__0501af1f` (`ActivationCatalogPinnedV10501af1fSpec`) -- Ebon Praetor (0501af1f-c67c-4cb1-aced-4be426c83316)
//! 31. `reveal_until_library_selection` (`RevealUntilLibrarySelectionSpec`) -- Treasure Hunt (05079479-86a6-4041-a395-83d325b6ddb7)
//! 32. `choose_option` (`ChooseOptionSpec`) -- Waterspout Djinn (050dac46-9ba0-4b8a-b61b-1c7ec6f3723a)
//! 33. `draw__050f5733` (`Draw050f5733Spec`) -- Up the Beanstalk (050f5733-7c0b-4991-9a6c-7ea12ccf0ca9)
//! 34. `apply_source_characteristics_until_end_of_turn__051333e4` (`ApplySourceCharacteristicsUntilEndOfTurn051333e4Spec`) -- Hag of Inner Weakness (051333e4-a826-46e8-a46e-1571078112fc)
//! 35. `create_token__05157e8e` (`CreateToken05157e8eSpec`) -- Endless Evil (05157e8e-4c8c-455e-a5a1-de8271951c51)
//! 36. `destroy_targets` (`DestroyTargetsSpec`) -- Peace and Quiet (0517f736-e6eb-4fdb-8288-e0c8a9a44379)
//! 37. `fixed-typed-effect-source-combat-damage-player-trigger-v1` (`FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec`) -- Bejeweled Warg (051ff7e0-dd00-4467-8796-a5d1c21934ed)
//! 38. `replacement.zone.graveyard-exile-token-trigger.v1` (`ReplacementZoneGraveyardExileTokenTriggerV1Spec`) -- Head of the Hunt (0523e271-5e0b-4e4b-9eac-86f915d18952)
//! 39. `create_token__0527b7b5` (`CreateToken0527b7b5Spec`) -- Queen Brahne (0527b7b5-a55d-4720-af1f-17fc1178f4a6)
//! 40. `move_public_zone_set` (`MovePublicZoneSetSpec`) -- Grey Host Reinforcements (053dff47-25df-424b-8328-3ee00739b4fd)
//! 41. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) -- Lich's Relic (0540eaca-0e03-4831-955a-192ae2b87d35)
//! 42. `regenerate` (`RegenerateSpec`) -- Death Ward (0544b707-ec67-43e3-a25d-fd7005ab673d)
//! 43. `fixed_self_counter_keyword_action` (`FixedSelfCounterKeywordActionSpec`) -- Soultether Golem (0544de10-b409-469b-ae96-b88e9452f26f)
//! 44. `activation.catalog.pinned.v1__0547e426` (`ActivationCatalogPinnedV10547e426Spec`) -- Mobile Fort (0547e426-e23e-4c60-ba6b-cfd4b5ff8485)
//! 45. `create_token__054fedbb` (`CreateToken054fedbbSpec`) -- Crested Sunmare (054fedbb-062e-491e-9a94-594fda33094f)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_31;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_31_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_31::dispatch_w8_bulk_2_9_31`
//!      (or directly to `super::w8_bulk_2_9_31::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_31_SCHEMA_VERSION: u16 = 6;

const K01_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K04_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K05_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K06_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "death_exile_scope", "op", "source", "target"];
const K07_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K08_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K09_CHOOSE_OBJECTS_EXACT_KEYS: &[&str] = &["cast_snapshot", "op", "player", "ripple"];
const K10_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K11_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K12_ABILITY_ACTIVATED_NINJUTSU_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K13_ACTIVATION_CATALOG_PINNED_V1_0477B923_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K14_RETURN_NONLAND_OR_SUSPENDED_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];
const K15_GIVE_CONTROL_EXACT_KEYS: &[&str] = &["card", "controller", "op", "schema_version", "source"];
const K16_TAP_TARGETS_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K17_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K18_ACTIVATION_CATALOG_PINNED_V1_04AA210A_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K19_ACTIVATION_CATALOG_PINNED_V1_04C7BB20_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K20_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_04CF02DC_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K21_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K22_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K23_ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "move", "requires_complete_card_program", "schema_version"];
const K24_ABILITY_STATIC_EXERT_AS_ATTACKS_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K25_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K26_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K27_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K28_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K29_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K30_ACTIVATION_CATALOG_PINNED_V1_0501AF1F_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K31_REVEAL_UNTIL_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["entry_tapped", "op", "player", "predicate_groups", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selection", "stop_count"];
const K32_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["entry_return_payment_version", "op", "options", "player", "prompt", "then_by_choice"];
const K33_DRAW_050F5733_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K34_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_051333E4_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness", "until_controller_next_turn"];
const K35_CREATE_TOKEN_05157E8E_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K36_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K37_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K38_REPLACEMENT_ZONE_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1_EXACT_KEYS: &[&str] = &["destination", "event", "handler_id", "schema_version", "subject", "token_consequence"];
const K39_CREATE_TOKEN_0527B7B5_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K40_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["followup", "op", "set", "source"];
const K41_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "op", "payment", "player", "reflexive_program", "schema_version"];
const K42_REGENERATE_EXACT_KEYS: &[&str] = &["card", "op"];
const K43_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K44_ACTIVATION_CATALOG_PINNED_V1_0547E426_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K45_CREATE_TOKEN_054FEDBB_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsActivationConditionsItem {
    pub card_type: Option<Value>,
    pub kind: String,
    pub minimum: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost {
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCosts {
    pub ability_id: String,
    pub activation_conditions: Vec<AbilityActivatedManaPublicQuantityV1SpecAbilityCostsActivationConditionsItem>,
    pub activation_limit: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost,
    pub modes: Vec<AbilityActivatedManaPublicQuantityV1SpecAbilityCostsModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount {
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutput {
    pub amount: AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount,
    pub colors: Vec<String>,
    pub kind: String,
    pub restriction: Option<Value>,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbility {
    pub costs: AbilityActivatedManaPublicQuantityV1SpecAbilityCosts,
    pub output: AbilityActivatedManaPublicQuantityV1SpecAbilityOutput,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1Spec {
    pub ability: AbilityActivatedManaPublicQuantityV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItem {
    pub bundle: Value,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecPowerQuantityQuery {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<String>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: ApplySourceCharacteristicsUntilEndOfTurnSpecPowerQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurnSpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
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
pub struct OfferOptionalEffectSpecEffectsItemGraveyardAuraEntry {
    pub logical_object_id: String,
    pub r#ref: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub destination: String,
    pub graveyard_aura_entry: Value,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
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
pub struct DamageSpec {
    pub amount: i64,
    pub death_exile_scope: String,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItemMetric {
    pub color: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub maximum: Option<Value>,
    pub minimum: Option<Value>,
    pub public_state: Value,
    pub queries: Vec<Value>,
    pub require_all: bool,
    pub schema_version: i64,
    pub turn_fact: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItemReduction {
    pub GENERIC: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItem {
    pub metric: Value,
    pub reduction: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReduction {
    pub schema_version: i64,
    pub terms: Vec<ModificationCastCostSelfPublicV1SpecReductionTermsItem>,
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
pub struct ChooseObjectsSpecRipple {
    pub count: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub cast_snapshot: String,
    pub op: String,
    pub player: String,
    pub ripple: ChooseObjectsSpecRipple,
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
    pub count: i64,
    pub subtypes_any: Vec<String>,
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
pub struct MillSpecCount {
    pub binding_id: String,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: MillSpecCount,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedNinjutsuV1SpecAbilityManaCost {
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
pub struct AbilityActivatedNinjutsuV1SpecAbility {
    pub ability_id: String,
    pub commander: bool,
    pub cost_text: String,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedNinjutsuV1SpecAbilityManaCost,
    pub oracle_line: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedNinjutsuV1Spec {
    pub ability: AbilityActivatedNinjutsuV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10477b923SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV10477b923SpecAbilityTargetSchema {
    pub groups: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10477b923SpecAbility {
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
    pub mana: ActivationCatalogPinnedV10477b923SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV10477b923SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10477b923Spec {
    pub ability: ActivationCatalogPinnedV10477b923SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnNonlandOrSuspendedSpec {
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiveControlSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: TapTargetsSpecMaximumTargets,
    pub op: String,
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
pub struct ActivationCatalogPinnedV104aa210aSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV104aa210aSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub subtypes_any: Vec<String>,
    pub up_to: i64,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV104aa210aSpecAbility {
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
    pub loyalty_delta: i64,
    pub mana: ActivationCatalogPinnedV104aa210aSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV104aa210aSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV104aa210aSpec {
    pub ability: ActivationCatalogPinnedV104aa210aSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV104c7bb20SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV104c7bb20SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub predicate: String,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV104c7bb20SpecAbility {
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
    pub mana: ActivationCatalogPinnedV104c7bb20SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub random_discard_payment: i64,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV104c7bb20SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV104c7bb20Spec {
    pub ability: ActivationCatalogPinnedV104c7bb20SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV104cf02dcSpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV104cf02dcSpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV104cf02dcSpecAbilityModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV104cf02dcSpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV104cf02dcSpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV104cf02dcSpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV104cf02dcSpec {
    pub ability: AbilityActivatedManaFixedOutputV104cf02dcSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1SpecMoveAbilityActivationConditionsItem {
    pub card_type: Option<Value>,
    pub kind: String,
    pub minimum: Option<Value>,
}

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
    pub activation_conditions: Vec<AbilityActivatedSelfZoneMoveV1SpecMoveAbilityActivationConditionsItem>,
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
pub struct AbilityActivatedSelfZoneMoveV1SpecMove {
    pub ability: AbilityActivatedSelfZoneMoveV1SpecMoveAbility,
    pub destination: String,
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
pub struct AbilityStaticExertAsAttacksV1SpecFragmentValue {
    pub result_semantic_key: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticExertAsAttacksV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticExertAsAttacksV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticExertAsAttacksV1Spec {
    pub event: String,
    pub fragment: AbilityStaticExertAsAttacksV1SpecFragment,
    pub handler_id: String,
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
    pub token: bool,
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
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpecMaximumTargets {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: ReturnPermanentTargetsToOwnerHandSpecMaximumTargets,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecConditionPredicateStatePredicate {
    pub counter_name: String,
    pub entered_this_turn: bool,
    pub minimum_counter_count: i64,
    pub tapped: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecConditionPredicate {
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
    pub state_predicate: ContinuousAbilityFixedQueryGrantV1SpecConditionPredicateStatePredicate,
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
pub struct ContinuousAbilityFixedQueryGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItemValue {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub fixed_mana_outputs: Vec<Value>,
    pub mana: Value,
    pub mana_ability: bool,
    pub schema_version: i64,
    pub semantic_key: String,
    pub sorcery_speed: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifier {
    pub add_ability_fragments: Vec<ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1Spec {
    pub condition: ContinuousAbilityFixedQueryGrantV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryGrantV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10501af1fSpecAbilityActivationConditionsItem {
    pub card_type: Option<Value>,
    pub kind: String,
    pub minimum: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10501af1fSpecAbilityChoicesItemPredicate {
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
pub struct ActivationCatalogPinnedV10501af1fSpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: Value,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10501af1fSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV10501af1fSpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<ActivationCatalogPinnedV10501af1fSpecAbilityActivationConditionsItem>,
    pub activation_limit: String,
    pub builtin_semantic_key: String,
    pub choices: Vec<ActivationCatalogPinnedV10501af1fSpecAbilityChoicesItem>,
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
    pub mana: ActivationCatalogPinnedV10501af1fSpecAbilityMana,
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
pub struct ActivationCatalogPinnedV10501af1fSpec {
    pub ability: ActivationCatalogPinnedV10501af1fSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selection: String,
    pub stop_count: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceReturnItemFallbackEffectsItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceReturnItemPredicate {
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
    pub tapped: bool,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceReturnItem {
    pub actor: String,
    pub count: i64,
    pub fallback_effects: Vec<Value>,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: Value,
    pub prompt: String,
    pub require_full_count: bool,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceSacrificeItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoice {
    pub r#return: Vec<ChooseOptionSpecThenByChoiceReturnItem>,
    pub sacrifice: Vec<ChooseOptionSpecThenByChoiceSacrificeItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub entry_return_payment_version: i64,
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: ChooseOptionSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw050f5733Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn051333e4Spec {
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
pub struct CreateToken05157e8eSpecCopySpecAttachmentReference {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken05157e8eSpecCopySpecException {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<Value>,
    pub add_keywords: Vec<Value>,
    pub add_subtypes: Vec<Value>,
    pub colors: Option<Value>,
    pub creature_subtypes: Option<Value>,
    pub power: i64,
    pub remove_legendary: bool,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken05157e8eSpecCopySpec {
    pub attachment_kind: String,
    pub attachment_reference: CreateToken05157e8eSpecCopySpecAttachmentReference,
    pub cleanup: String,
    pub exception: CreateToken05157e8eSpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken05157e8eSpec {
    pub controller: String,
    pub copy_spec: CreateToken05157e8eSpecCopySpec,
    pub op: String,
    pub quantity: i64,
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
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItemDefinitionEffectsItem {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItemDefinitionGroupsItem {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub id: String,
    pub subtypes_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItemDefinition {
    pub effects: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItemDefinitionEffectsItem>,
    pub groups: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecModesItemDefinitionGroupsItem>,
    pub mechanics: Vec<String>,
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
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode1 {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTargetsModesMode2 {
    pub effects: Vec<Value>,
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
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTriggersItemConditionAllItem {
    pub field: String,
    pub op: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTriggersItemCondition {
    pub all: Vec<FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTriggersItemConditionAllItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1SpecTriggersItem {
    pub condition: Value,
    pub effect_nodes: Vec<Value>,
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
pub struct ReplacementZoneGraveyardExileTokenTriggerV1SpecSubject {
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneGraveyardExileTokenTriggerV1SpecTokenConsequenceEffectsItemCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneGraveyardExileTokenTriggerV1SpecTokenConsequenceEffectsItem {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneGraveyardExileTokenTriggerV1SpecTokenConsequence {
    pub effects: Vec<ReplacementZoneGraveyardExileTokenTriggerV1SpecTokenConsequenceEffectsItem>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneGraveyardExileTokenTriggerV1Spec {
    pub destination: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub subject: ReplacementZoneGraveyardExileTokenTriggerV1SpecSubject,
    pub token_consequence: ReplacementZoneGraveyardExileTokenTriggerV1SpecTokenConsequence,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken0527b7b5SpecCharacteristicsAbilityFragmentsItemValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken0527b7b5SpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken0527b7b5SpecCharacteristics {
    pub ability_fragments: Vec<CreateToken0527b7b5SpecCharacteristicsAbilityFragmentsItem>,
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken0527b7b5Spec {
    pub characteristics: CreateToken0527b7b5SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecFollowupEffect {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecFollowupQuery {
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
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecFollowup {
    pub effect: MovePublicZoneSetSpecFollowupEffect,
    pub query: MovePublicZoneSetSpecFollowupQuery,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSetQuery {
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
pub struct MovePublicZoneSetSpecSet {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MovePublicZoneSetSpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpec {
    pub followup: MovePublicZoneSetSpecFollowup,
    pub op: String,
    pub set: MovePublicZoneSetSpecSet,
    pub source: String,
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
pub struct OfferOptionalManaPaymentSpecReflexiveProgramEffectsItemMaximumTargets {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgramEffectsItem {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: Value,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgramTargetSchemaCountParameter {
    pub parameter: String,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgramTargetSchema {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count_parameter: OfferOptionalManaPaymentSpecReflexiveProgramTargetSchemaCountParameter,
    pub distinct_controllers: bool,
    pub retain_controller: bool,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgram {
    pub effects: Vec<OfferOptionalManaPaymentSpecReflexiveProgramEffectsItem>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: OfferOptionalManaPaymentSpecReflexiveProgramTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: OfferOptionalManaPaymentSpecCost,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub reflexive_program: OfferOptionalManaPaymentSpecReflexiveProgram,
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
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV10547e426SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV10547e426SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: String,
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
    pub mana: ActivationCatalogPinnedV10547e426SpecAbilityMana,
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
pub struct ActivationCatalogPinnedV10547e426Spec {
    pub ability: ActivationCatalogPinnedV10547e426SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken054fedbbSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken054fedbbSpec {
    pub characteristics: CreateToken054fedbbSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_ability_activated_mana_public_quantity_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.public-quantity.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::ability.activated.mana.public-quantity.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.public-quantity.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::ability.activated.mana.public-quantity.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.public-quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.public-quantity.v1: expected handler_id ability.activated.mana.public-quantity.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaPublicQuantityV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::ability.activated.mana.public-quantity.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::draw: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_DRAW_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::draw: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::draw: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::draw: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::damage: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::damage: invalid spec: {err}"))
    })
}

pub fn parse_modification_cast_cost_self_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::modification.cast-cost.self-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::modification.cast-cost.self-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::modification.cast-cost.self-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::modification.cast-cost.self-public.v1: missing string handler_id"))?;
    if tag_value != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::modification.cast-cost.self-public.v1: expected handler_id modification.cast-cost.self-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModificationCastCostSelfPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::modification.cast-cost.self-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::printed-keyword-list-v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::printed-keyword-list-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::printed-keyword-list-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::printed-keyword-list-v1: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::printed-keyword-list-v1: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::printed-keyword-list-v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_objects_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::choose_objects: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::choose_objects: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_CHOOSE_OBJECTS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::choose_objects: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_CHOOSE_OBJECTS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::choose_objects: missing string op"))?;
    if tag_value != "choose_objects" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::choose_objects: expected op choose_objects, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseObjectsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::choose_objects: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::activation.catalog.pinned.v1: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::mill: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::mill: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_ninjutsu_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedNinjutsuV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.ninjutsu.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::ability.activated.ninjutsu.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_ABILITY_ACTIVATED_NINJUTSU_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.ninjutsu.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_ABILITY_ACTIVATED_NINJUTSU_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::ability.activated.ninjutsu.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.ninjutsu.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.ninjutsu.v1: expected handler_id ability.activated.ninjutsu.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedNinjutsuV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::ability.activated.ninjutsu.v1: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_0477b923_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV10477b923Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0477b923: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__0477b923: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_ACTIVATION_CATALOG_PINNED_V1_0477B923_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0477b923: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_ACTIVATION_CATALOG_PINNED_V1_0477B923_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__0477b923: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0477b923: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV10477b923Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::activation.catalog.pinned.v1__0477b923: invalid spec: {err}"))
    })
}

pub fn parse_return_nonland_or_suspended_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnNonlandOrSuspendedSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::return_nonland_or_suspended: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::return_nonland_or_suspended: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_RETURN_NONLAND_OR_SUSPENDED_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::return_nonland_or_suspended: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_RETURN_NONLAND_OR_SUSPENDED_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::return_nonland_or_suspended: missing string op"))?;
    if tag_value != "return_nonland_or_suspended" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::return_nonland_or_suspended: expected op return_nonland_or_suspended, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnNonlandOrSuspendedSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::return_nonland_or_suspended: invalid spec: {err}"))
    })
}

pub fn parse_give_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GiveControlSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::give_control: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::give_control: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_GIVE_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::give_control: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_GIVE_CONTROL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::give_control: missing string op"))?;
    if tag_value != "give_control" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::give_control: expected op give_control, got {tag_value}"
        )));
    }
    serde_json::from_value::<GiveControlSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::give_control: invalid spec: {err}"))
    })
}

pub fn parse_tap_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::tap_targets: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::tap_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_TAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::tap_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_TAP_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::tap_targets: missing string op"))?;
    if tag_value != "tap_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::tap_targets: expected op tap_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<TapTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::tap_targets: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.characteristics.fixed-public-state.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::continuous.characteristics.fixed-public-state.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.characteristics.fixed-public-state.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::continuous.characteristics.fixed-public-state.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.characteristics.fixed-public-state.v1: expected handler_id continuous.characteristics.fixed-public-state.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedPublicStateV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::continuous.characteristics.fixed-public-state.v1: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_04aa210a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV104aa210aSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__04aa210a: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__04aa210a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_ACTIVATION_CATALOG_PINNED_V1_04AA210A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__04aa210a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_ACTIVATION_CATALOG_PINNED_V1_04AA210A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__04aa210a: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__04aa210a: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV104aa210aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::activation.catalog.pinned.v1__04aa210a: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_04c7bb20_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV104c7bb20Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__04c7bb20: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__04c7bb20: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_ACTIVATION_CATALOG_PINNED_V1_04C7BB20_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__04c7bb20: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_ACTIVATION_CATALOG_PINNED_V1_04C7BB20_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__04c7bb20: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__04c7bb20: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV104c7bb20Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::activation.catalog.pinned.v1__04c7bb20: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_04cf02dc_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV104cf02dcSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1__04cf02dc: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1__04cf02dc: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_04CF02DC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1__04cf02dc: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_04CF02DC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1__04cf02dc: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1__04cf02dc: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV104cf02dcSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::ability.activated.mana.fixed-output.v1__04cf02dc: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::create_token: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::create_token: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::lose_life: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::lose_life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::lose_life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_LOSE_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::lose_life: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::lose_life: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LoseLifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::lose_life: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_self_zone_move_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedSelfZoneMoveV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.self-zone-move.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::ability.activated.self-zone-move.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.self-zone-move.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::ability.activated.self-zone-move.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.self-zone-move.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.activated.self-zone-move.v1: expected handler_id ability.activated.self-zone-move.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedSelfZoneMoveV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::ability.activated.self-zone-move.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_exert_as_attacks_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticExertAsAttacksV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.static.exert-as-attacks.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::ability.static.exert-as-attacks.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_ABILITY_STATIC_EXERT_AS_ATTACKS_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.static.exert-as-attacks.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_ABILITY_STATIC_EXERT_AS_ATTACKS_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::ability.static.exert-as-attacks.v1: missing string handler_id"))?;
    if tag_value != "ability.static.exert-as-attacks.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::ability.static.exert-as-attacks.v1: expected handler_id ability.static.exert-as-attacks.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticExertAsAttacksV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::ability.static.exert-as-attacks.v1: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::destroy: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_DESTROY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::destroy: missing string op"))?;
    if tag_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::destroy: expected op destroy, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::destroy: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.ability.fixed-query-keyword-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::continuous.ability.fixed-query-keyword-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.ability.fixed-query-keyword-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::continuous.ability.fixed-query-keyword-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-keyword-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.ability.fixed-query-keyword-grant.v1: expected handler_id continuous.ability.fixed-query-keyword-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryKeywordGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::continuous.ability.fixed-query-keyword-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_tap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::tap: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::tap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_TAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::tap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_TAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::tap: missing string op"))?;
    if tag_value != "tap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::tap: expected op tap, got {tag_value}"
        )));
    }
    serde_json::from_value::<TapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::tap: invalid spec: {err}"))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::return_permanent_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::return_permanent_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::return_permanent_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::return_permanent_targets_to_owner_hand: missing string op"))?;
    if tag_value != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::return_permanent_targets_to_owner_hand: expected op return_permanent_targets_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnPermanentTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::return_permanent_targets_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.ability.fixed-query-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::continuous.ability.fixed-query-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.ability.fixed-query-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::continuous.ability.fixed-query-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::continuous.ability.fixed-query-grant.v1: expected handler_id continuous.ability.fixed-query-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::continuous.ability.fixed-query-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_0501af1f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV10501af1fSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0501af1f: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__0501af1f: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_ACTIVATION_CATALOG_PINNED_V1_0501AF1F_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0501af1f: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_ACTIVATION_CATALOG_PINNED_V1_0501AF1F_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__0501af1f: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0501af1f: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV10501af1fSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::activation.catalog.pinned.v1__0501af1f: invalid spec: {err}"))
    })
}

pub fn parse_reveal_until_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealUntilLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::reveal_until_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::reveal_until_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_REVEAL_UNTIL_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::reveal_until_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_REVEAL_UNTIL_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::reveal_until_library_selection: missing string op"))?;
    if tag_value != "reveal_until_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::reveal_until_library_selection: expected op reveal_until_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<RevealUntilLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::reveal_until_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::choose_option: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::choose_option: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_draw_050f5733_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw050f5733Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::draw__050f5733: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::draw__050f5733: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_DRAW_050F5733_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::draw__050f5733: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_DRAW_050F5733_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::draw__050f5733: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::draw__050f5733: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw050f5733Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::draw__050f5733: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_051333e4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn051333e4Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn__051333e4: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn__051333e4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_051333E4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn__051333e4: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_051333E4_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn__051333e4: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn__051333e4: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn051333e4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::apply_source_characteristics_until_end_of_turn__051333e4: invalid spec: {err}"))
    })
}

pub fn parse_create_token_05157e8e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken05157e8eSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__05157e8e: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::create_token__05157e8e: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_CREATE_TOKEN_05157E8E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__05157e8e: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_CREATE_TOKEN_05157E8E_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::create_token__05157e8e: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__05157e8e: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken05157e8eSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::create_token__05157e8e: invalid spec: {err}"))
    })
}

pub fn parse_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::destroy_targets: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::destroy_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::destroy_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_DESTROY_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::destroy_targets: missing string op"))?;
    if tag_value != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::destroy_targets: expected op destroy_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroyTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::destroy_targets: invalid spec: {err}"))
    })
}

pub fn parse_fixed_typed_effect_source_combat_damage_player_trigger_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::fixed-typed-effect-source-combat-damage-player-trigger-v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::fixed-typed-effect-source-combat-damage-player-trigger-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::fixed-typed-effect-source-combat-damage-player-trigger-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_TRIGGER_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::fixed-typed-effect-source-combat-damage-player-trigger-v1: missing string ability_id"))?;
    if tag_value != "trigger:front:n2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::fixed-typed-effect-source-combat-damage-player-trigger-v1: expected ability_id trigger:front:n2, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::fixed-typed-effect-source-combat-damage-player-trigger-v1: invalid spec: {err}"))
    })
}

pub fn parse_replacement_zone_graveyard_exile_token_trigger_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneGraveyardExileTokenTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::replacement.zone.graveyard-exile-token-trigger.v1: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::replacement.zone.graveyard-exile-token-trigger.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_REPLACEMENT_ZONE_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::replacement.zone.graveyard-exile-token-trigger.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_REPLACEMENT_ZONE_GRAVEYARD_EXILE_TOKEN_TRIGGER_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::replacement.zone.graveyard-exile-token-trigger.v1: missing string handler_id"))?;
    if tag_value != "replacement.zone.graveyard-exile-token-trigger.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::replacement.zone.graveyard-exile-token-trigger.v1: expected handler_id replacement.zone.graveyard-exile-token-trigger.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReplacementZoneGraveyardExileTokenTriggerV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::replacement.zone.graveyard-exile-token-trigger.v1: invalid spec: {err}"))
    })
}

pub fn parse_create_token_0527b7b5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken0527b7b5Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__0527b7b5: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::create_token__0527b7b5: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_CREATE_TOKEN_0527B7B5_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__0527b7b5: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_CREATE_TOKEN_0527B7B5_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::create_token__0527b7b5: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__0527b7b5: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken0527b7b5Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::create_token__0527b7b5: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::move_public_zone_set: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::move_public_zone_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::move_public_zone_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::move_public_zone_set: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::move_public_zone_set: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::move_public_zone_set: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_regenerate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RegenerateSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::regenerate: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::regenerate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_REGENERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::regenerate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_REGENERATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::regenerate: missing string op"))?;
    if tag_value != "regenerate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::regenerate: expected op regenerate, got {tag_value}"
        )));
    }
    serde_json::from_value::<RegenerateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::regenerate: invalid spec: {err}"))
    })
}

pub fn parse_fixed_self_counter_keyword_action_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::fixed_self_counter_keyword_action: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::fixed_self_counter_keyword_action: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::fixed_self_counter_keyword_action: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::fixed_self_counter_keyword_action: missing string op"))?;
    if tag_value != "fixed_self_counter_keyword_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::fixed_self_counter_keyword_action: expected op fixed_self_counter_keyword_action, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedSelfCounterKeywordActionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::fixed_self_counter_keyword_action: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_0547e426_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV10547e426Spec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0547e426: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__0547e426: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_ACTIVATION_CATALOG_PINNED_V1_0547E426_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0547e426: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_ACTIVATION_CATALOG_PINNED_V1_0547E426_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::activation.catalog.pinned.v1__0547e426: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::activation.catalog.pinned.v1__0547e426: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV10547e426Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::activation.catalog.pinned.v1__0547e426: invalid spec: {err}"))
    })
}

pub fn parse_create_token_054fedbb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken054fedbbSpec> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__054fedbb: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_31::create_token__054fedbb: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_CREATE_TOKEN_054FEDBB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__054fedbb: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_CREATE_TOKEN_054FEDBB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_31::create_token__054fedbb: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::create_token__054fedbb: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken054fedbbSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_31::create_token__054fedbb: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2931Spec {
    AbilityActivatedManaPublicQuantityV1(AbilityActivatedManaPublicQuantityV1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    Draw(DrawSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    Damage(DamageSpec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    ChooseObjects(ChooseObjectsSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    Mill(MillSpec),
    AbilityActivatedNinjutsuV1(AbilityActivatedNinjutsuV1Spec),
    ActivationCatalogPinnedV10477b923(ActivationCatalogPinnedV10477b923Spec),
    ReturnNonlandOrSuspended(ReturnNonlandOrSuspendedSpec),
    GiveControl(GiveControlSpec),
    TapTargets(TapTargetsSpec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    ActivationCatalogPinnedV104aa210a(ActivationCatalogPinnedV104aa210aSpec),
    ActivationCatalogPinnedV104c7bb20(ActivationCatalogPinnedV104c7bb20Spec),
    AbilityActivatedManaFixedOutputV104cf02dc(AbilityActivatedManaFixedOutputV104cf02dcSpec),
    CreateToken(CreateTokenSpec),
    LoseLife(LoseLifeSpec),
    AbilityActivatedSelfZoneMoveV1(AbilityActivatedSelfZoneMoveV1Spec),
    AbilityStaticExertAsAttacksV1(AbilityStaticExertAsAttacksV1Spec),
    Destroy(DestroySpec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    Tap(TapSpec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    ContinuousAbilityFixedQueryGrantV1(ContinuousAbilityFixedQueryGrantV1Spec),
    ActivationCatalogPinnedV10501af1f(ActivationCatalogPinnedV10501af1fSpec),
    RevealUntilLibrarySelection(RevealUntilLibrarySelectionSpec),
    ChooseOption(ChooseOptionSpec),
    Draw050f5733(Draw050f5733Spec),
    ApplySourceCharacteristicsUntilEndOfTurn051333e4(ApplySourceCharacteristicsUntilEndOfTurn051333e4Spec),
    CreateToken05157e8e(CreateToken05157e8eSpec),
    DestroyTargets(DestroyTargetsSpec),
    FixedTypedEffectSourceCombatDamagePlayerTriggerV1(FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec),
    ReplacementZoneGraveyardExileTokenTriggerV1(ReplacementZoneGraveyardExileTokenTriggerV1Spec),
    CreateToken0527b7b5(CreateToken0527b7b5Spec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    Regenerate(RegenerateSpec),
    FixedSelfCounterKeywordAction(FixedSelfCounterKeywordActionSpec),
    ActivationCatalogPinnedV10547e426(ActivationCatalogPinnedV10547e426Spec),
    CreateToken054fedbb(CreateToken054fedbbSpec),
}

pub fn dispatch_w8_bulk_2_9_31(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2931Spec>> {
    if schema_version < MIN_W8_BULK_2_9_31_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_31::{key}: requires schema_version >= {MIN_W8_BULK_2_9_31_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "ability.activated.mana.public-quantity.v1" => W8Bulk2931Spec::AbilityActivatedManaPublicQuantityV1(parse_ability_activated_mana_public_quantity_v1_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2931Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2931Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "draw" => W8Bulk2931Spec::Draw(parse_draw_spec(schema_version, value)?),
        "offer_optional_effect" => W8Bulk2931Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?),
        "damage" => W8Bulk2931Spec::Damage(parse_damage_spec(schema_version, value)?),
        "modification.cast-cost.self-public.v1" => W8Bulk2931Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, value)?),
        "printed-keyword-list-v1" => W8Bulk2931Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, value)?),
        "choose_objects" => W8Bulk2931Spec::ChooseObjects(parse_choose_objects_spec(schema_version, value)?),
        "activation.catalog.pinned.v1" => W8Bulk2931Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?),
        "mill" => W8Bulk2931Spec::Mill(parse_mill_spec(schema_version, value)?),
        "ability.activated.ninjutsu.v1" => W8Bulk2931Spec::AbilityActivatedNinjutsuV1(parse_ability_activated_ninjutsu_v1_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__0477b923" => W8Bulk2931Spec::ActivationCatalogPinnedV10477b923(parse_activation_catalog_pinned_v1_0477b923_spec(schema_version, value)?),
        "return_nonland_or_suspended" => W8Bulk2931Spec::ReturnNonlandOrSuspended(parse_return_nonland_or_suspended_spec(schema_version, value)?),
        "give_control" => W8Bulk2931Spec::GiveControl(parse_give_control_spec(schema_version, value)?),
        "tap_targets" => W8Bulk2931Spec::TapTargets(parse_tap_targets_spec(schema_version, value)?),
        "continuous.characteristics.fixed-public-state.v1" => W8Bulk2931Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__04aa210a" => W8Bulk2931Spec::ActivationCatalogPinnedV104aa210a(parse_activation_catalog_pinned_v1_04aa210a_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__04c7bb20" => W8Bulk2931Spec::ActivationCatalogPinnedV104c7bb20(parse_activation_catalog_pinned_v1_04c7bb20_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__04cf02dc" => W8Bulk2931Spec::AbilityActivatedManaFixedOutputV104cf02dc(parse_ability_activated_mana_fixed_output_v1_04cf02dc_spec(schema_version, value)?),
        "create_token" => W8Bulk2931Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "lose_life" => W8Bulk2931Spec::LoseLife(parse_lose_life_spec(schema_version, value)?),
        "ability.activated.self-zone-move.v1" => W8Bulk2931Spec::AbilityActivatedSelfZoneMoveV1(parse_ability_activated_self_zone_move_v1_spec(schema_version, value)?),
        "ability.static.exert-as-attacks.v1" => W8Bulk2931Spec::AbilityStaticExertAsAttacksV1(parse_ability_static_exert_as_attacks_v1_spec(schema_version, value)?),
        "destroy" => W8Bulk2931Spec::Destroy(parse_destroy_spec(schema_version, value)?),
        "continuous.ability.fixed-query-keyword-grant.v1" => W8Bulk2931Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, value)?),
        "tap" => W8Bulk2931Spec::Tap(parse_tap_spec(schema_version, value)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2931Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, value)?),
        "continuous.ability.fixed-query-grant.v1" => W8Bulk2931Spec::ContinuousAbilityFixedQueryGrantV1(parse_continuous_ability_fixed_query_grant_v1_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__0501af1f" => W8Bulk2931Spec::ActivationCatalogPinnedV10501af1f(parse_activation_catalog_pinned_v1_0501af1f_spec(schema_version, value)?),
        "reveal_until_library_selection" => W8Bulk2931Spec::RevealUntilLibrarySelection(parse_reveal_until_library_selection_spec(schema_version, value)?),
        "choose_option" => W8Bulk2931Spec::ChooseOption(parse_choose_option_spec(schema_version, value)?),
        "draw__050f5733" => W8Bulk2931Spec::Draw050f5733(parse_draw_050f5733_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__051333e4" => W8Bulk2931Spec::ApplySourceCharacteristicsUntilEndOfTurn051333e4(parse_apply_source_characteristics_until_end_of_turn_051333e4_spec(schema_version, value)?),
        "create_token__05157e8e" => W8Bulk2931Spec::CreateToken05157e8e(parse_create_token_05157e8e_spec(schema_version, value)?),
        "destroy_targets" => W8Bulk2931Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, value)?),
        "fixed-typed-effect-source-combat-damage-player-trigger-v1" => W8Bulk2931Spec::FixedTypedEffectSourceCombatDamagePlayerTriggerV1(parse_fixed_typed_effect_source_combat_damage_player_trigger_v1_spec(schema_version, value)?),
        "replacement.zone.graveyard-exile-token-trigger.v1" => W8Bulk2931Spec::ReplacementZoneGraveyardExileTokenTriggerV1(parse_replacement_zone_graveyard_exile_token_trigger_v1_spec(schema_version, value)?),
        "create_token__0527b7b5" => W8Bulk2931Spec::CreateToken0527b7b5(parse_create_token_0527b7b5_spec(schema_version, value)?),
        "move_public_zone_set" => W8Bulk2931Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2931Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "regenerate" => W8Bulk2931Spec::Regenerate(parse_regenerate_spec(schema_version, value)?),
        "fixed_self_counter_keyword_action" => W8Bulk2931Spec::FixedSelfCounterKeywordAction(parse_fixed_self_counter_keyword_action_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__0547e426" => W8Bulk2931Spec::ActivationCatalogPinnedV10547e426(parse_activation_catalog_pinned_v1_0547e426_spec(schema_version, value)?),
        "create_token__054fedbb" => W8Bulk2931Spec::CreateToken054fedbb(parse_create_token_054fedbb_spec(schema_version, value)?),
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
        let n1 = sample_payload("{\"ability\": {\"costs\": {\"ability_id\": \"ab1\", \"activation_conditions\": [{\"card_type\": null, \"kind\": \"controllers_turn\", \"minimum\": null}], \"activation_limit\": \"once_per_turn\", \"cost_text\": \"{0}\", \"effect_text\": \"Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.\", \"sacrifice_source\": false, \"tap_source\": false}, \"output\": {\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"colors\": [\"R\", \"U\"], \"kind\": \"public_quantity_mana\", \"restriction\": null, \"schema_version\": 1, \"selection\": \"combination\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}");
        let s1 = parse_ability_activated_mana_public_quantity_v1_spec(6, &n1).expect("ability.activated.mana.public-quantity.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "ability.activated.mana.public-quantity.v1", &n1).expect("dispatch"), Some(W8Bulk2931Spec::AbilityActivatedManaPublicQuantityV1(ref d)) if d == &s1));
        let n2 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {U}. Spend this mana only to cast an artifact spell or activate an ability.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}], \"oracle_line\": \"{T}: Add {U}. Spend this mana only to cast an artifact spell or activate an ability.\", \"sacrifice_source\": false, \"spend_restriction\": \"mana-restriction-v1|ability.any=*|spell.types_any=artifact\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s2 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n2).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "ability.activated.mana.fixed-output.v1", &n2).expect("dispatch"), Some(W8Bulk2931Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s2));
        let n3 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [\"R\"], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"colored_mana_symbols\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s3 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n3).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "apply_source_characteristics_until_end_of_turn", &n3).expect("dispatch"), Some(W8Bulk2931Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s3));
        let n4 = sample_payload("{\"count\": 3, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s4 = parse_draw_spec(6, &n4).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "draw", &n4).expect("dispatch"), Some(W8Bulk2931Spec::Draw(ref d)) if d == &s4));
        let n5 = sample_payload("{\"effects\": [{\"destination\": \"battlefield\", \"graveyard_aura_entry\": {\"logical_object_id\": \"$context.card_object_identity\", \"ref\": \"$context.card\"}, \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s5 = parse_offer_optional_effect_spec(6, &n5).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "offer_optional_effect", &n5).expect("dispatch"), Some(W8Bulk2931Spec::OfferOptionalEffect(ref d)) if d == &s5));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = sample_payload("{\"amount\": 3, \"death_exile_scope\": \"dealt_creature_incarnations\", \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s6 = parse_damage_spec(6, &n6).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "damage", &n6).expect("dispatch"), Some(W8Bulk2931Spec::Damage(ref d)) if d == &s6));
        let n7 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"counter_name\": null, \"kind\": \"fixed_public_state_condition\", \"maximum\": null, \"minimum\": null, \"public_state\": {\"amount\": 1, \"counter_name\": null, \"history_query\": {\"event\": \"card_arrived_graveyard\", \"excluded_types\": [], \"origin\": null, \"reduction\": \"count\", \"relation\": \"controller\", \"schema_version\": 2, \"types_all\": [\"creature\"], \"types_any\": []}, \"kind\": \"history_count_at_least\", \"schema_version\": 8}, \"queries\": [], \"require_all\": false, \"schema_version\": 5, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 2}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        let s7 = parse_modification_cast_cost_self_public_v1_spec(6, &n7).expect("modification.cast-cost.self-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "modification.cast-cost.self-public.v1", &n7).expect("dispatch"), Some(W8Bulk2931Spec::ModificationCastCostSelfPublicV1(ref d)) if d == &s7));
        let n8 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.landwalk.qualified_type\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Rime Dryad \u{2014} Snow forestwalk (This creature can't be blocked as long as defending player controls a snow Forest.)\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"snow forestwalk\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"ca3c2380bf276949bee0d0204833fadacb5c3d349754481e412e6d562d5430c9\", \"source_oracle_hash\": \"a68e08705d434db93a366af3ed8f6f72bd56285f465792dca21974fbff580d67\", \"source_rulings_hash\": \"7ce042f54ee72bb3aea76104bac0aa8cd3e9fbd881bc472f71f7433246e4186c\", \"source_span\": {\"end\": 100, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"0464176d-75d2-403a-aa9d-40e85f106d01:static:front:n1\", \"source_span\": {\"end\": 100, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.landwalk.qualified_type\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.landwalk.qualified_type\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s8 = parse_printed_keyword_list_v1_spec(6, &n8).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "printed-keyword-list-v1", &n8).expect("dispatch"), Some(W8Bulk2931Spec::PrintedKeywordListV1(ref d)) if d == &s8));
        let n9 = sample_payload("{\"cast_snapshot\": \"$context.ripple_cast_snapshot\", \"op\": \"choose_objects\", \"player\": \"$controller\", \"ripple\": {\"count\": 4, \"schema_version\": 1}}");
        let s9 = parse_choose_objects_spec(6, &n9).expect("choose_objects");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "choose_objects", &n9).expect("dispatch"), Some(W8Bulk2931Spec::ChooseObjects(ref d)) if d == &s9));
        let n10 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"046add85-952f-46ac-974a-463d2a7d3fd4:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{W}{W}{W}, {T}, Exile The Book of Exalted Deeds\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Put an enlightened counter on target Angel. It gains  Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": true, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 3}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{W}{W}{W}, {T}, Exile The Book of Exalted Deeds: Put an enlightened counter on target Angel. It gains  Activate only as a sorcery.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": true, \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"subtypes_any\": [\"angel\"], \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s10 = parse_activation_catalog_pinned_v1_spec(6, &n10).expect("activation.catalog.pinned.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "activation.catalog.pinned.v1", &n10).expect("dispatch"), Some(W8Bulk2931Spec::ActivationCatalogPinnedV1(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"count\": {\"binding_id\": \"front:front:n3:granted:scalar:x:0dfa389f1c00a61e0062d566\", \"characteristic\": \"toughness\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"op\": \"mill\", \"player\": \"$target.0\"}");
        let s11 = parse_mill_spec(6, &n11).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "mill", &n11).expect("dispatch"), Some(W8Bulk2931Spec::Mill(ref d)) if d == &s11));
        let n12 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"commander\": false, \"cost_text\": \"{2}{U}\", \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 1, \"W\": 0}, \"oracle_line\": \"Ninjutsu {2}{U} ({2}{U}, Return an unblocked attacker you control to hand: Put this card onto the battlefield from your hand tapped and attacking.)\", \"schema_version\": 1}, \"event\": \"activate\", \"handler_id\": \"ability.activated.ninjutsu.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s12 = parse_ability_activated_ninjutsu_v1_spec(6, &n12).expect("ability.activated.ninjutsu.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "ability.activated.ninjutsu.v1", &n12).expect("dispatch"), Some(W8Bulk2931Spec::AbilityActivatedNinjutsuV1(ref d)) if d == &s12));
        let n13 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"0477b923-9f32-4e7f-ac08-c715cca819a4:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Return two target cards from an opponent's graveyard to their hand. Destroy target attacking creature.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{T}: Return two target cards from an opponent's graveyard to their hand. Destroy target attacking creature.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"groups\": [{\"categories\": [\"card\"], \"count\": 2, \"id\": \"clause_0\", \"owner_relation\": \"opponent\", \"same_owner\": true, \"zones\": [\"graveyard\"]}, {\"categories\": [\"permanent\"], \"combat_state\": \"attacking\", \"count\": 1, \"id\": \"clause_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s13 = parse_activation_catalog_pinned_v1_0477b923_spec(6, &n13).expect("activation.catalog.pinned.v1__0477b923");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "activation.catalog.pinned.v1__0477b923", &n13).expect("dispatch"), Some(W8Bulk2931Spec::ActivationCatalogPinnedV10477b923(ref d)) if d == &s13));
        let n14 = sample_payload("{\"op\": \"return_nonland_or_suspended\", \"schema_version\": 1, \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s14 = parse_return_nonland_or_suspended_spec(6, &n14).expect("return_nonland_or_suspended");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "return_nonland_or_suspended", &n14).expect("dispatch"), Some(W8Bulk2931Spec::ReturnNonlandOrSuspended(ref d)) if d == &s14));
        let n15 = sample_payload("{\"card\": \"$target.1\", \"controller\": \"$target.0\", \"op\": \"give_control\", \"schema_version\": 1, \"source\": \"$source\"}");
        let s15 = parse_give_control_spec(6, &n15).expect("give_control");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "give_control", &n15).expect("dispatch"), Some(W8Bulk2931Spec::GiveControl(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"tap_targets\"}");
        let s16 = parse_tap_targets_spec(6, &n16).expect("tap_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "tap_targets", &n16).expect("dispatch"), Some(W8Bulk2931Spec::TapTargets(ref d)) if d == &s16));
        let n17 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [], \"power\": -2, \"toughness\": -2}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"permanent_color_is_most_common\", \"fact_parameter\": \"U\", \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 7}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}");
        let s17 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n17).expect("continuous.characteristics.fixed-public-state.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "continuous.characteristics.fixed-public-state.v1", &n17).expect("dispatch"), Some(W8Bulk2931Spec::ContinuousCharacteristicsFixedPublicStateV1(ref d)) if d == &s17));
        let n18 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"04aa210a-235f-4e07-87d1-0d28cdf6888b:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"+2\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Put two +1/+1 counters on up to one target Dinosaur you control.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": 2, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"+2: Put two +1/+1 counters on up to one target Dinosaur you control.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"subtypes_any\": [\"dinosaur\"], \"up_to\": 1, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s18 = parse_activation_catalog_pinned_v1_04aa210a_spec(6, &n18).expect("activation.catalog.pinned.v1__04aa210a");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "activation.catalog.pinned.v1__04aa210a", &n18).expect("dispatch"), Some(W8Bulk2931Spec::ActivationCatalogPinnedV104aa210a(ref d)) if d == &s18));
        let n19 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"04c7bb20-6e40-4e79-a0ec-ced920d3491e:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}, Discard a card at random\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"This creature deals 2 damage to any target.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{2}, Discard a card at random: This creature deals 2 damage to any target.\", \"random_discard_payment\": 1, \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": {\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s19 = parse_activation_catalog_pinned_v1_04c7bb20_spec(6, &n19).expect("activation.catalog.pinned.v1__04c7bb20");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "activation.catalog.pinned.v1__04c7bb20", &n19).expect("dispatch"), Some(W8Bulk2931Spec::ActivationCatalogPinnedV104c7bb20(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}, Sacrifice this artifact\", \"effect_text\": \"Add three mana of any one color.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 3}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 3, \"W\": 0}}, {\"bundle\": {\"B\": 3, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 3, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 3, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Sacrifice this artifact: Add three mana of any one color.\", \"sacrifice_source\": true, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s20 = parse_ability_activated_mana_fixed_output_v1_04cf02dc_spec(6, &n20).expect("ability.activated.mana.fixed-output.v1__04cf02dc");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "ability.activated.mana.fixed-output.v1__04cf02dc", &n20).expect("dispatch"), Some(W8Bulk2931Spec::AbilityActivatedManaFixedOutputV104cf02dc(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s21 = parse_create_token_spec(6, &n21).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "create_token", &n21).expect("dispatch"), Some(W8Bulk2931Spec::CreateToken(ref d)) if d == &s21));
        let n22 = sample_payload("{\"amount\": 2, \"op\": \"lose_life\", \"player\": \"$context.player\"}");
        let s22 = parse_lose_life_spec(6, &n22).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "lose_life", &n22).expect("dispatch"), Some(W8Bulk2931Spec::LoseLife(ref d)) if d == &s22));
        let n23 = sample_payload("{\"event\": \"activate\", \"handler_id\": \"ability.activated.self-zone-move.v1\", \"move\": {\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [{\"card_type\": null, \"kind\": \"controllers_upkeep\", \"minimum\": null}], \"activation_limit\": null, \"builtin_semantic_key\": null, \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}{W}{W}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Return this card from your graveyard to your hand. Activate only during your upkeep.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 2}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{3}{W}{W}: Return this card from your graveyard to your hand. Activate only during your upkeep.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"graveyard\"]}, \"destination\": \"hand\", \"origin\": \"graveyard\", \"requires_complete_card_program\": false, \"schema_version\": 1, \"source_form\": \"card\", \"tapped\": false}, \"requires_complete_card_program\": false, \"schema_version\": 1}");
        let s23 = parse_ability_activated_self_zone_move_v1_spec(6, &n23).expect("ability.activated.self-zone-move.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "ability.activated.self-zone-move.v1", &n23).expect("dispatch"), Some(W8Bulk2931Spec::AbilityActivatedSelfZoneMoveV1(ref d)) if d == &s23));
        let n24 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"exert_as_attacks\", \"value\": {\"result_semantic_key\": \"04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.exert-as-attacks.v1\", \"schema_version\": 1}");
        let s24 = parse_ability_static_exert_as_attacks_v1_spec(6, &n24).expect("ability.static.exert-as-attacks.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "ability.static.exert-as-attacks.v1", &n24).expect("dispatch"), Some(W8Bulk2931Spec::AbilityStaticExertAsAttacksV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s25 = parse_destroy_spec(6, &n25).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "destroy", &n25).expect("dispatch"), Some(W8Bulk2931Spec::Destroy(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"attacking\": true, \"blocking\": null, \"counter_name\": null, \"enchanted\": null, \"entered_this_turn\": false, \"equipped\": null, \"minimum_counter_count\": null, \"modified\": null, \"monstrous\": null, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": true, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Flying\"]}, \"schema_version\": 1}");
        let s26 = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &n26).expect("continuous.ability.fixed-query-keyword-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "continuous.ability.fixed-query-keyword-grant.v1", &n26).expect("dispatch"), Some(W8Bulk2931Spec::ContinuousAbilityFixedQueryKeywordGrantV1(ref d)) if d == &s26));
        let n27 = sample_payload("{\"card\": \"$target.0\", \"op\": \"tap\"}");
        let s27 = parse_tap_spec(6, &n27).expect("tap");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "tap", &n27).expect("dispatch"), Some(W8Bulk2931Spec::Tap(ref d)) if d == &s27));
        let n28 = sample_payload("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"kind\": \"selected_target_count\", \"schema_version\": 1}, \"op\": \"return_permanent_targets_to_owner_hand\"}");
        let s28 = parse_return_permanent_targets_to_owner_hand_spec(6, &n28).expect("return_permanent_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "return_permanent_targets_to_owner_hand", &n28).expect("dispatch"), Some(W8Bulk2931Spec::ReturnPermanentTargetsToOwnerHand(ref d)) if d == &s28));
        let n29 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"counter_name\": \"+1/+1\", \"entered_this_turn\": false, \"minimum_counter_count\": 1, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-grant.v1\", \"modifier\": {\"add_ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add one mana of any color.\", \"fixed_mana_outputs\": [{\"W\": 1}, {\"U\": 1}, {\"B\": 1}, {\"R\": 1}, {\"G\": 1}], \"mana\": {}, \"mana_ability\": true, \"schema_version\": 1, \"semantic_key\": \"04f2c320-dfcc-440a-9e24-3c2083d74e7c:ability:granted:front:n1\", \"sorcery_speed\": false, \"tap_source\": true}}]}, \"schema_version\": 1}");
        let s29 = parse_continuous_ability_fixed_query_grant_v1_spec(6, &n29).expect("continuous.ability.fixed-query-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "continuous.ability.fixed-query-grant.v1", &n29).expect("dispatch"), Some(W8Bulk2931Spec::ContinuousAbilityFixedQueryGrantV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"ability\": {\"ability_id\": \"ab3\", \"activation_conditions\": [{\"card_type\": null, \"kind\": \"controllers_upkeep\", \"minimum\": null}], \"activation_limit\": \"once_per_turn\", \"builtin_semantic_key\": \"0501af1f-c67c-4cb1-aced-4be426c83316:ability:ab3\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 1, \"kind\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"zone\": \"battlefield\"}], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"Sacrifice a creature\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Remove a -2/-2 counter from this creature. If the sacrificed creature was a Thrull, put a +1/+0 counter on this creature. Activate only during your upkeep and only once each turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 2, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Sacrifice a creature: Remove a -2/-2 counter from this creature. If the sacrificed creature was a Thrull, put a +1/+0 counter on this creature. Activate only during your upkeep and only once each turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s30 = parse_activation_catalog_pinned_v1_0501af1f_spec(6, &n30).expect("activation.catalog.pinned.v1__0501af1f");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "activation.catalog.pinned.v1__0501af1f", &n30).expect("dispatch"), Some(W8Bulk2931Spec::ActivationCatalogPinnedV10501af1f(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"entry_tapped\": false, \"op\": \"reveal_until_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"library\"]}]], \"remainder_destination\": \"graveyard\", \"remainder_order\": \"chosen\", \"schema_version\": 1, \"selected_destination\": \"hand\", \"selection\": \"all_revealed\", \"stop_count\": 1}");
        let s31 = parse_reveal_until_library_selection_spec(6, &n31).expect("reveal_until_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "reveal_until_library_selection", &n31).expect("dispatch"), Some(W8Bulk2931Spec::RevealUntilLibrarySelection(ref d)) if d == &s31));
        let n32 = sample_payload("{\"entry_return_payment_version\": 1, \"op\": \"choose_option\", \"options\": [{\"id\": \"return\", \"label\": \"Return permanent(s)\"}, {\"id\": \"sacrifice\", \"label\": \"Sacrifice this permanent\"}], \"player\": \"$controller\", \"prompt\": \"Return the required permanent(s) or sacrifice this permanent?\", \"then_by_choice\": {\"return\": [{\"actor\": \"$controller\", \"count\": 1, \"fallback_effects\": [{\"card\": \"$source.zone_object\", \"op\": \"sacrifice_if_present\"}], \"op\": \"choose_cards_apnap\", \"players\": [\"$controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"island\"], \"supertypes_all\": [], \"tapped\": false, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"prompt\": \"Choose the required permanent(s) to return.\", \"require_full_count\": true, \"then\": \"return_owner_hand\", \"zone\": \"battlefield\"}], \"sacrifice\": [{\"card\": \"$source.zone_object\", \"op\": \"sacrifice_if_present\"}]}}");
        let s32 = parse_choose_option_spec(6, &n32).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "choose_option", &n32).expect("dispatch"), Some(W8Bulk2931Spec::ChooseOption(ref d)) if d == &s32));
        let n33 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s33 = parse_draw_050f5733_spec(6, &n33).expect("draw__050f5733");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "draw__050f5733", &n33).expect("dispatch"), Some(W8Bulk2931Spec::Draw050f5733(ref d)) if d == &s33));
        let n34 = sample_payload("{\"cards\": \"$targets\", \"keywords\": [], \"maximum_targets\": 1, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": -2, \"schema_version\": 6, \"toughness\": -1, \"until_controller_next_turn\": true}");
        let s34 = parse_apply_source_characteristics_until_end_of_turn_051333e4_spec(6, &n34).expect("apply_source_characteristics_until_end_of_turn__051333e4");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "apply_source_characteristics_until_end_of_turn__051333e4", &n34).expect("dispatch"), Some(W8Bulk2931Spec::ApplySourceCharacteristicsUntilEndOfTurn051333e4(ref d)) if d == &s34));
        let n35 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"attachment_kind\": \"enchanted\", \"attachment_reference\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"creature\", \"schema_version\": 2}, \"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": 1, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": 1}, \"keyword_duration\": \"zone_object\", \"origin\": \"source_attachment\", \"schema_version\": 3, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}");
        let s35 = parse_create_token_05157e8e_spec(6, &n35).expect("create_token__05157e8e");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "create_token__05157e8e", &n35).expect("dispatch"), Some(W8Bulk2931Spec::CreateToken05157e8e(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"destroy_targets\"}");
        let s36 = parse_destroy_targets_spec(6, &n36).expect("destroy_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "destroy_targets", &n36).expect("dispatch"), Some(W8Bulk2931Spec::DestroyTargets(ref d)) if d == &s36));
        let n37 = sample_payload("{\"ability_id\": \"trigger:front:n2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_effect\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_damage\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Bejeweled Warg \u{2014} Whenever this creature deals combat damage to a player, choose one \u{2014}\\n\u{2022} Put a +1/+1 counter on target Wolf you control.\\n\u{2022} Create a Treasure token. (It's an artifact with \\\"{T}, Sacrifice this token: Add one mana of any color.\\\")\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_1_target_1\", \"subtypes_any\": [\"wolf\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-122-counters\", \"cr-115-targets\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-damage\", \"fixed-nonrepeating-modal\", \"cr-122-counters\", \"cr-115-targets\", \"cr-111-tokens\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"target_kind\", \"op\": \"eq\", \"value\": \"player\"}, {\"field\": \"combat\", \"op\": \"truthy\", \"value\": true}, {\"field\": \"source_logical_object_id\", \"op\": \"eq\", \"value\": \"$source.logical_object_id\"}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"ed4386af7c26e30fbd028ccf93de75ed847d679ff95a02d67ede1a6c7db0e537\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"3ab4f866f22a0ec799a4bd57d27681c49ee2bee754707e1f9e1e9ce1a977f4e7\", \"source_oracle_hash\": \"d494b33b711e4ce8b76521652ce52ad56bd00fb8c60a6bc23f5a181d5ea6e2de\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 233, \"line\": 2, \"start\": 8}, \"template_id\": \"fixed-typed-effect-source-combat-damage-player-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-source-combat-damage-player-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"051ff7e0-dd00-4467-8796-a5d1c21934ed:trigger:front:n2\", \"source_span\": {\"end\": 233, \"line\": 2, \"start\": 8}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_1_target_1\", \"subtypes_any\": [\"wolf\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-122-counters\", \"cr-115-targets\"]}, \"mode_2\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}}}, \"timing_permissions\": {\"event\": \"damage.dealt.self\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"target_kind\", \"op\": \"eq\", \"value\": \"player\"}, {\"field\": \"combat\", \"op\": \"truthy\", \"value\": true}, {\"field\": \"source_logical_object_id\", \"op\": \"eq\", \"value\": \"$source.logical_object_id\"}]}, \"effect_nodes\": [], \"event\": \"damage.dealt.self\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"ed4386af7c26e30fbd028ccf93de75ed847d679ff95a02d67ede1a6c7db0e537\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_effect\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_damage\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_effect\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_damage\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s37 = parse_fixed_typed_effect_source_combat_damage_player_trigger_v1_spec(6, &n37).expect("fixed-typed-effect-source-combat-damage-player-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "fixed-typed-effect-source-combat-damage-player-trigger-v1", &n37).expect("dispatch"), Some(W8Bulk2931Spec::FixedTypedEffectSourceCombatDamagePlayerTriggerV1(ref d)) if d == &s37));
        let n38 = sample_payload("{\"destination\": \"exile\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.graveyard-exile-token-trigger.v1\", \"schema_version\": 1, \"subject\": {\"schema_version\": 1, \"scope\": \"opponent_controlled_creature\"}, \"token_consequence\": {\"effects\": [{\"characteristics\": {\"colors\": [\"G\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature \u{2014} Wolf\"}, \"controller\": \"$controller\", \"name\": \"Wolf Token\", \"op\": \"create_token\", \"quantity\": 1}], \"kind\": \"reflexive_trigger_program\", \"mechanic_ids\": [\"cr-111-tokens\"], \"schema_version\": 1, \"target_schema\": null}}");
        let s38 = parse_replacement_zone_graveyard_exile_token_trigger_v1_spec(6, &n38).expect("replacement.zone.graveyard-exile-token-trigger.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "replacement.zone.graveyard-exile-token-trigger.v1", &n38).expect("dispatch"), Some(W8Bulk2931Spec::ReplacementZoneGraveyardExileTokenTriggerV1(ref d)) if d == &s38));
        let n39 = sample_payload("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n2:granted:token:1\", \"event\": \"spell.cast\", \"label\": \"Whenever you cast a noncreature spell, this token deals 1 damage to each opponent.\", \"schema_version\": 1, \"semantic_key\": \"0527b7b5-a55d-4720-af1f-17fc1178f4a6:trigger:front:n2:granted:token:1\"}}], \"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"0\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Wizard\"}, \"controller\": \"$controller\", \"name\": \"Wizard Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s39 = parse_create_token_0527b7b5_spec(6, &n39).expect("create_token__0527b7b5");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "create_token__0527b7b5", &n39).expect("dispatch"), Some(W8Bulk2931Spec::CreateToken0527b7b5(ref d)) if d == &s39));
        let n40 = sample_payload("{\"followup\": {\"effect\": {\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"schema_version\": 1}, \"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"exile\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 1, \"seat_relation\": \"target_player\", \"target_seat\": \"$target.0\"}, \"source\": \"$source\"}");
        let s40 = parse_move_public_zone_set_spec(6, &n40).expect("move_public_zone_set");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "move_public_zone_set", &n40).expect("dispatch"), Some(W8Bulk2931Spec::MovePublicZoneSet(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"reflexive_program\": {\"effects\": [{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"kind\": \"selected_target_count\", \"schema_version\": 1}, \"op\": \"destroy_targets\"}], \"kind\": \"reflexive_trigger_program\", \"mechanic_ids\": [\"destroy\", \"cr-115-targets\", \"fixed-homogeneous-target-set\", \"any-number-target-set\", \"fixed-per-player-target-set\"], \"schema_version\": 2, \"target_schema\": {\"categories\": [\"permanent\"], \"controller_relation\": \"opponent\", \"count_parameter\": {\"parameter\": \"any_number\", \"schema_version\": 2, \"selection\": \"up_to\"}, \"distinct_controllers\": true, \"retain_controller\": true, \"types_any\": [\"creature\", \"planeswalker\"], \"zones\": [\"battlefield\"]}}, \"schema_version\": 4}");
        let s41 = parse_offer_optional_mana_payment_spec(6, &n41).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "offer_optional_mana_payment", &n41).expect("dispatch"), Some(W8Bulk2931Spec::OfferOptionalManaPayment(ref d)) if d == &s41));
        let n42 = sample_payload("{\"card\": \"$target.0\", \"op\": \"regenerate\"}");
        let s42 = parse_regenerate_spec(6, &n42).expect("regenerate");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "regenerate", &n42).expect("dispatch"), Some(W8Bulk2931Spec::Regenerate(ref d)) if d == &s42));
        let n43 = sample_payload("{\"action\": \"vanishing_upkeep\", \"amount\": 1, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}");
        let s43 = parse_fixed_self_counter_keyword_action_spec(6, &n43).expect("fixed_self_counter_keyword_action");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "fixed_self_counter_keyword_action", &n43).expect("dispatch"), Some(W8Bulk2931Spec::FixedSelfCounterKeywordAction(ref d)) if d == &s43));
        let n44 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": \"once_per_turn\", \"builtin_semantic_key\": \"0547e426-e23e-4c60-ba6b-cfd4b5ff8485:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"This creature gets +3/-1 until end of turn and can attack this turn as though it didn't have defender. Activate only once each turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{3}: This creature gets +3/-1 until end of turn and can attack this turn as though it didn't have defender. Activate only once each turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s44 = parse_activation_catalog_pinned_v1_0547e426_spec(6, &n44).expect("activation.catalog.pinned.v1__0547e426");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "activation.catalog.pinned.v1__0547e426", &n44).expect("dispatch"), Some(W8Bulk2931Spec::ActivationCatalogPinnedV10547e426(ref d)) if d == &s44));
        let n45 = sample_payload("{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"5\", \"toughness\": \"5\", \"type_line\": \"Token Creature \u{2014} Horse\"}, \"controller\": \"$controller\", \"name\": \"Horse Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s45 = parse_create_token_054fedbb_spec(6, &n45).expect("create_token__054fedbb");
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "create_token__054fedbb", &n45).expect("dispatch"), Some(W8Bulk2931Spec::CreateToken054fedbb(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_schema_gate_unknown_key_and_wrong_tag() {
        let valid = sample_payload("{\"ability\": {\"costs\": {\"ability_id\": \"ab1\", \"activation_conditions\": [{\"card_type\": null, \"kind\": \"controllers_turn\", \"minimum\": null}], \"activation_limit\": \"once_per_turn\", \"cost_text\": \"{0}\", \"effect_text\": \"Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.\", \"sacrifice_source\": false, \"tap_source\": false}, \"output\": {\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"colors\": [\"R\", \"U\"], \"kind\": \"public_quantity_mana\", \"restriction\": null, \"schema_version\": 1, \"selection\": \"combination\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}");
        assert!(dispatch_w8_bulk_2_9_31(5, "ability.activated.mana.public-quantity.v1", &valid).is_err());
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(5, &valid).is_err());
        assert!(matches!(dispatch_w8_bulk_2_9_31(6, "unknown_w8y_12_key", &valid), Ok(None)));
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__extra__".to_string(), Value::Bool(true));
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(6, &extra).is_err());
        let mut wrong_tag = valid;
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong__".to_string()));
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(6, &wrong_tag).is_err());
    }
}
