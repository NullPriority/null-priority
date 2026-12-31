//! W8_HOOKLIST:
//! Additive Wave 9A-14 MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `8`..`f`,
//! sorted ascending by `oracle_id`, slice `[180:225]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_14_bulk_sing_22.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `activation.catalog.pinned.v1` (oracle `acd382ee...`) -> `ActivationCatalogPinnedV11Spec`
//!  2. `draw` (oracle `aceea999...`) -> `Draw2Spec`
//!  3. `modification.cast-cost.self-public.v1` (oracle `ad64b05a...`) -> `ModificationCastCostSelfPublicV1Spec`
//!  4. `draw` (oracle `ad7b9db0...`) -> `Draw4Spec`
//!  5. `activation.catalog.pinned.v1` (oracle `add0f7e7...`) -> `ActivationCatalogPinnedV15Spec`
//!  6. `continuous.color.all-cards-spells-permanents-colorless.v1` (oracle `ae1f2ab5...`) -> `ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec`
//!  7. `place_counters` (oracle `ae61b2ef...`) -> `PlaceCounters7Spec`
//!  8. `restore_the_peace_bounce_damage_dealers` (oracle `aeca0661...`) -> `RestoreThePeaceBounceDamageDealersSpec`
//!  9. `continuous.characteristics.fixed-public-state.v1` (oracle `aedcde3b...`) -> `ContinuousCharacteristicsFixedPublicStateV1Spec`
//! 10. `place_counters` (oracle `aeddfdc2...`) -> `PlaceCounters10Spec`
//! 11. `counter_stack_target` (oracle `aefb1463...`) -> `CounterStackTargetSpec`
//! 12. `choose_cards_apnap` (oracle `af247e2f...`) -> `ChooseCardsApnap12Spec`
//! 13. `activation.catalog.pinned.v1` (oracle `af471455...`) -> `ActivationCatalogPinnedV113Spec`
//! 14. `leyline_phantom_combat_damage_return_to_hand` (oracle `af642b8d...`) -> `LeylinePhantomCombatDamageReturnToHandSpec`
//! 15. `modify_stats_until_end_of_turn` (oracle `aff21bd1...`) -> `ModifyStatsUntilEndOfTurnSpec`
//! 16. `destroy_all` (oracle `b01465ea...`) -> `DestroyAllSpec`
//! 17. `offer_optional_mana_payment` (oracle `b0394cf2...`) -> `OfferOptionalManaPayment17Spec`
//! 18. `replacement.zone.linked-graveyard-exile.v2` (oracle `b065ef1d...`) -> `ReplacementZoneLinkedGraveyardExileV2Spec`
//! 19. `optional_creature_owner_draw_shuffle` (oracle `b0efb6fb...`) -> `OptionalCreatureOwnerDrawShuffleSpec`
//! 20. `exile_all` (oracle `b133129d...`) -> `ExileAllSpec`
//! 21. `damage` (oracle `b194f277...`) -> `Damage21Spec`
//! 22. `choose_objects` (oracle `b1a3b2ab...`) -> `ChooseObjectsSpec`
//! 23. `replacement.zone.dynamic-self-entry-counter.v1` (oracle `b1fbfcf3...`) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//! 24. `choose_optional_attachment_reassignment` (oracle `b20eae3d...`) -> `ChooseOptionalAttachmentReassignmentSpec`
//! 25. `continuous.ability.combat-counterpart-lifelink.v1` (oracle `b221939c...`) -> `ContinuousAbilityCombatCounterpartLifelinkV1Spec`
//! 26. `choose_cards_apnap` (oracle `b229f314...`) -> `ChooseCardsApnap26Spec`
//! 27. `choose_cards_apnap` (oracle `b22f4797...`) -> `ChooseCardsApnap27Spec`
//! 28. `continuous.characteristics.composite-grant.v1` (oracle `b256c311...`) -> `ContinuousCharacteristicsCompositeGrantV1Spec`
//! 29. `mana_contribution_draw` (oracle `b259f4e4...`) -> `ManaContributionDrawSpec`
//! 30. `modify_all_matching_permanents_until_end_of_turn` (oracle `b26c91d9...`) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//! 31. `rule.spell.ripple.battlefield-grant.v1` (oracle `b2bd40a1...`) -> `RuleSpellRippleBattlefieldGrantV1Spec`
//! 32. `starfall_damage_creature_and_enchantment_controller` (oracle `b2c840a7...`) -> `StarfallDamageCreatureAndEnchantmentControllerSpec`
//! 33. `life_of_the_party_etb_goad_copies` (oracle `b2d1f87b...`) -> `LifeOfThePartyEtbGoadCopiesSpec`
//! 34. `reanimate` (oracle `b32649cb...`) -> `ReanimateSpec`
//! 35. `apply_source_characteristics_until_end_of_turn` (oracle `b330ac89...`) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 36. `give_control_set` (oracle `b345c413...`) -> `GiveControlSetSpec`
//! 37. `fixed_library_selection` (oracle `b368121b...`) -> `FixedLibrarySelectionSpec`
//! 38. `exchange_permanent_control` (oracle `b377f717...`) -> `ExchangePermanentControlSpec`
//! 39. `create_token` (oracle `b385edc3...`) -> `CreateTokenSpec`
//! 40. `ability.static.declaration-restriction.v1` (oracle `b39f228f...`) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 41. `activation.catalog.pinned.v1` (oracle `b3d99ea0...`) -> `ActivationCatalogPinnedV141Spec`
//! 42. `damage` (oracle `b3fe2f61...`) -> `Damage42Spec`
//! 43. `activation.catalog.pinned.v1` (oracle `b4031540...`) -> `ActivationCatalogPinnedV143Spec`
//! 44. `ability.static.crew-toughness-contribution.v1` (oracle `b42bdf54...`) -> `AbilityStaticCrewToughnessContributionV1Spec`
//! 45. `offer_optional_mana_payment` (oracle `b46da6bd...`) -> `OfferOptionalManaPayment45Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_22;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "activation.catalog.pinned.v1#01" => super::w8_bulk_sing_22::parse_activation_catalog_pinned_v1_1_spec(ctx.schema_version, node)
//!      - "draw#02" => super::w8_bulk_sing_22::parse_draw_2_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.self-public.v1" => super::w8_bulk_sing_22::parse_modification_cast_cost_self_public_v1_spec(ctx.schema_version, node)
//!      - "draw#04" => super::w8_bulk_sing_22::parse_draw_4_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#05" => super::w8_bulk_sing_22::parse_activation_catalog_pinned_v1_5_spec(ctx.schema_version, node)
//!      - "continuous.color.all-cards-spells-permanents-colorless.v1" => super::w8_bulk_sing_22::parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(ctx.schema_version, node)
//!      - "place_counters#07" => super::w8_bulk_sing_22::parse_place_counters_7_spec(ctx.schema_version, node)
//!      - "restore_the_peace_bounce_damage_dealers" => super::w8_bulk_sing_22::parse_restore_the_peace_bounce_damage_dealers_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-state.v1" => super::w8_bulk_sing_22::parse_continuous_characteristics_fixed_public_state_v1_spec(ctx.schema_version, node)
//!      - "place_counters#10" => super::w8_bulk_sing_22::parse_place_counters_10_spec(ctx.schema_version, node)
//!      - "counter_stack_target" => super::w8_bulk_sing_22::parse_counter_stack_target_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap#12" => super::w8_bulk_sing_22::parse_choose_cards_apnap_12_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#13" => super::w8_bulk_sing_22::parse_activation_catalog_pinned_v1_13_spec(ctx.schema_version, node)
//!      - "leyline_phantom_combat_damage_return_to_hand" => super::w8_bulk_sing_22::parse_leyline_phantom_combat_damage_return_to_hand_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_sing_22::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "destroy_all" => super::w8_bulk_sing_22::parse_destroy_all_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment#17" => super::w8_bulk_sing_22::parse_offer_optional_mana_payment_17_spec(ctx.schema_version, node)
//!      - "replacement.zone.linked-graveyard-exile.v2" => super::w8_bulk_sing_22::parse_replacement_zone_linked_graveyard_exile_v2_spec(ctx.schema_version, node)
//!      - "optional_creature_owner_draw_shuffle" => super::w8_bulk_sing_22::parse_optional_creature_owner_draw_shuffle_spec(ctx.schema_version, node)
//!      - "exile_all" => super::w8_bulk_sing_22::parse_exile_all_spec(ctx.schema_version, node)
//!      - "damage#21" => super::w8_bulk_sing_22::parse_damage_21_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_sing_22::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_sing_22::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "choose_optional_attachment_reassignment" => super::w8_bulk_sing_22::parse_choose_optional_attachment_reassignment_spec(ctx.schema_version, node)
//!      - "continuous.ability.combat-counterpart-lifelink.v1" => super::w8_bulk_sing_22::parse_continuous_ability_combat_counterpart_lifelink_v1_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap#26" => super::w8_bulk_sing_22::parse_choose_cards_apnap_26_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap#27" => super::w8_bulk_sing_22::parse_choose_cards_apnap_27_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.composite-grant.v1" => super::w8_bulk_sing_22::parse_continuous_characteristics_composite_grant_v1_spec(ctx.schema_version, node)
//!      - "mana_contribution_draw" => super::w8_bulk_sing_22::parse_mana_contribution_draw_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_sing_22::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "rule.spell.ripple.battlefield-grant.v1" => super::w8_bulk_sing_22::parse_rule_spell_ripple_battlefield_grant_v1_spec(ctx.schema_version, node)
//!      - "starfall_damage_creature_and_enchantment_controller" => super::w8_bulk_sing_22::parse_starfall_damage_creature_and_enchantment_controller_spec(ctx.schema_version, node)
//!      - "life_of_the_party_etb_goad_copies" => super::w8_bulk_sing_22::parse_life_of_the_party_etb_goad_copies_spec(ctx.schema_version, node)
//!      - "reanimate" => super::w8_bulk_sing_22::parse_reanimate_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_22::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "give_control_set" => super::w8_bulk_sing_22::parse_give_control_set_spec(ctx.schema_version, node)
//!      - "fixed_library_selection" => super::w8_bulk_sing_22::parse_fixed_library_selection_spec(ctx.schema_version, node)
//!      - "exchange_permanent_control" => super::w8_bulk_sing_22::parse_exchange_permanent_control_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_sing_22::parse_create_token_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_sing_22::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#41" => super::w8_bulk_sing_22::parse_activation_catalog_pinned_v1_41_spec(ctx.schema_version, node)
//!      - "damage#42" => super::w8_bulk_sing_22::parse_damage_42_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#43" => super::w8_bulk_sing_22::parse_activation_catalog_pinned_v1_43_spec(ctx.schema_version, node)
//!      - "ability.static.crew-toughness-contribution.v1" => super::w8_bulk_sing_22::parse_ability_static_crew_toughness_contribution_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment#45" => super::w8_bulk_sing_22::parse_offer_optional_mana_payment_45_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_22_SCHEMA_VERSION: u16 = 6;

const K01_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K02_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K03_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K04_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K05_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K06_CONTINUOUS_COLOR_ALL_CARDS_SPELLS_PERMANENTS_COLORLESS_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K07_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K08_RESTORE_THE_PEACE_BOUNCE_DAMAGE_DEALERS_KEYS: &[&str] = &["op", "player", "version"];
const K09_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K10_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K11_COUNTER_STACK_TARGET_KEYS: &[&str] = &["counter_if_mana_value_le_greatest_permanent_version", "op", "stack"];
const K12_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "keep_up_to_two_then_sacrifice", "op", "players", "predicate", "prompt", "then", "zone"];
const K13_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K14_LEYLINE_PHANTOM_COMBAT_DAMAGE_RETURN_TO_HAND_KEYS: &[&str] = &["op", "player", "version"];
const K15_MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "defending_artifact_power_version", "op", "toughness"];
const K16_DESTROY_ALL_KEYS: &[&str] = &["op", "set", "source"];
const K17_OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["op", "payment", "player", "schema_version"];
const K18_REPLACEMENT_ZONE_LINKED_GRAVEYARD_EXILE_V2_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K19_OPTIONAL_CREATURE_OWNER_DRAW_SHUFFLE_KEYS: &[&str] = &["op", "player"];
const K20_EXILE_ALL_KEYS: &[&str] = &["controlled_exile_creature_reveal", "op"];
const K21_DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K22_CHOOSE_OBJECTS_KEYS: &[&str] = &["free_hand_spell_attack", "op", "player"];
const K23_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "requires_complete_card_program", "rule_id", "schema_version"];
const K24_CHOOSE_OPTIONAL_ATTACHMENT_REASSIGNMENT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K25_CONTINUOUS_ABILITY_COMBAT_COUNTERPART_LIFELINK_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K26_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K27_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "attack_sacrifice_power_draw_toughness_loss", "count", "exclude_ref", "op", "players", "predicate", "prompt", "then", "zone"];
const K28_CONTINUOUS_CHARACTERISTICS_COMPOSITE_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const K29_MANA_CONTRIBUTION_DRAW_KEYS: &[&str] = &["op", "player", "schema_version"];
const K30_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["event_player_set_version", "op", "power", "predicate", "toughness"];
const K31_RULE_SPELL_RIPPLE_BATTLEFIELD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const K32_STARFALL_DAMAGE_CREATURE_AND_ENCHANTMENT_CONTROLLER_KEYS: &[&str] = &["op", "player", "version"];
const K33_LIFE_OF_THE_PARTY_ETB_GOAD_COPIES_KEYS: &[&str] = &["op", "player", "version"];
const K34_REANIMATE_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K35_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["capacity", "card", "op", "power", "require_each_attacker", "schema_version", "toughness"];
const K36_GIVE_CONTROL_SET_KEYS: &[&str] = &["controller", "exclude_source", "op", "schema_version", "scope", "source"];
const K37_FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["look_count", "op", "player", "schema_version"];
const K38_EXCHANGE_PERMANENT_CONTROL_KEYS: &[&str] = &["left", "op", "right", "schema_version", "scope"];
const K39_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K40_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K41_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K42_DAMAGE_KEYS: &[&str] = &["amount", "entry_damage_dinosaur_source_power", "op", "source", "target"];
const K43_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K44_ABILITY_STATIC_CREW_TOUGHNESS_CONTRIBUTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K45_OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["equipped_death_life_draw", "op", "player", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV11Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw2Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub reduction: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw4Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV15Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters7Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestoreThePeaceBounceDamageDealersSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters10Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub counter_if_mana_value_le_greatest_permanent_version: i64,
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap12Spec {
    pub actor: String,
    pub count: i64,
    pub keep_up_to_two_then_sacrifice: i64,
    pub op: String,
    pub players: Value,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV113Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LeylinePhantomCombatDamageReturnToHandSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub defending_artifact_power_version: i64,
    pub op: String,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment17Spec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedGraveyardExileV2Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalCreatureOwnerDrawShuffleSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileAllSpec {
    pub controlled_exile_creature_reveal: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage21Spec {
    pub amount: Value,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub free_hand_spell_attack: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: Value,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionalAttachmentReassignmentSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityCombatCounterpartLifelinkV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap26Spec {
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

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap27Spec {
    pub actor: String,
    pub attack_sacrifice_power_draw_toughness_loss: Value,
    pub count: i64,
    pub exclude_ref: String,
    pub op: String,
    pub players: Value,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsCompositeGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaContributionDrawSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub event_player_set_version: i64,
    pub op: String,
    pub power: i64,
    pub predicate: Value,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellRippleBattlefieldGrantV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StarfallDamageCreatureAndEnchantmentControllerSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeOfThePartyEtbGoadCopiesSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub capacity: Value,
    pub card: String,
    pub op: String,
    pub power: i64,
    pub require_each_attacker: bool,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiveControlSetSpec {
    pub controller: String,
    pub exclude_source: String,
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangePermanentControlSpec {
    pub left: String,
    pub op: String,
    pub right: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV141Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage42Spec {
    pub amount: i64,
    pub entry_damage_dinosaur_source_power: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV143Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewToughnessContributionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment45Spec {
    pub equipped_death_life_draw: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_activation_catalog_pinned_v1_1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV11Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K01_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV11Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_draw_2_spec(schema_version: u16, node: &Value) -> LoweringResult<Draw2Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for draw"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for draw")
    })?;
    if !has_exact_keys(map, K02_DRAW_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for draw"));
    }
    let spec: Draw2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for draw: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_modification_cast_cost_self_public_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for modification.cast-cost.self-public.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for modification.cast-cost.self-public.v1")
    })?;
    if !has_exact_keys(map, K03_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for modification.cast-cost.self-public.v1"));
    }
    let spec: ModificationCastCostSelfPublicV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid modification.cast-cost.self-public.v1 spec: {err}"))
    })?;
    if spec.handler_id != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for modification.cast-cost.self-public.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_draw_4_spec(schema_version: u16, node: &Value) -> LoweringResult<Draw4Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for draw"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for draw")
    })?;
    if !has_exact_keys(map, K04_DRAW_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for draw"));
    }
    let spec: Draw4Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for draw: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_5_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV15Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K05_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV15Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for continuous.color.all-cards-spells-permanents-colorless.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for continuous.color.all-cards-spells-permanents-colorless.v1")
    })?;
    if !has_exact_keys(map, K06_CONTINUOUS_COLOR_ALL_CARDS_SPELLS_PERMANENTS_COLORLESS_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for continuous.color.all-cards-spells-permanents-colorless.v1"));
    }
    let spec: ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid continuous.color.all-cards-spells-permanents-colorless.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.color.all-cards-spells-permanents-colorless.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for continuous.color.all-cards-spells-permanents-colorless.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_place_counters_7_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters7Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for place_counters"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for place_counters")
    })?;
    if !has_exact_keys(map, K07_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for place_counters"));
    }
    let spec: PlaceCounters7Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for place_counters: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_restore_the_peace_bounce_damage_dealers_spec(schema_version: u16, node: &Value) -> LoweringResult<RestoreThePeaceBounceDamageDealersSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for restore_the_peace_bounce_damage_dealers"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for restore_the_peace_bounce_damage_dealers")
    })?;
    if !has_exact_keys(map, K08_RESTORE_THE_PEACE_BOUNCE_DAMAGE_DEALERS_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for restore_the_peace_bounce_damage_dealers"));
    }
    let spec: RestoreThePeaceBounceDamageDealersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid restore_the_peace_bounce_damage_dealers spec: {err}"))
    })?;
    if spec.op != "restore_the_peace_bounce_damage_dealers" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for restore_the_peace_bounce_damage_dealers: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for continuous.characteristics.fixed-public-state.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for continuous.characteristics.fixed-public-state.v1")
    })?;
    if !has_exact_keys(map, K09_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for continuous.characteristics.fixed-public-state.v1"));
    }
    let spec: ContinuousCharacteristicsFixedPublicStateV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid continuous.characteristics.fixed-public-state.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for continuous.characteristics.fixed-public-state.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_place_counters_10_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters10Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for place_counters"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for place_counters")
    })?;
    if !has_exact_keys(map, K10_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for place_counters"));
    }
    let spec: PlaceCounters10Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for place_counters: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for counter_stack_target"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for counter_stack_target")
    })?;
    if !has_exact_keys(map, K11_COUNTER_STACK_TARGET_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for counter_stack_target"));
    }
    let spec: CounterStackTargetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid counter_stack_target spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for counter_stack_target: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_12_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnap12Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for choose_cards_apnap"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K12_CHOOSE_CARDS_APNAP_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for choose_cards_apnap"));
    }
    let spec: ChooseCardsApnap12Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid choose_cards_apnap spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for choose_cards_apnap: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_13_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV113Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K13_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV113Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_leyline_phantom_combat_damage_return_to_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<LeylinePhantomCombatDamageReturnToHandSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for leyline_phantom_combat_damage_return_to_hand"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for leyline_phantom_combat_damage_return_to_hand")
    })?;
    if !has_exact_keys(map, K14_LEYLINE_PHANTOM_COMBAT_DAMAGE_RETURN_TO_HAND_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for leyline_phantom_combat_damage_return_to_hand"));
    }
    let spec: LeylinePhantomCombatDamageReturnToHandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid leyline_phantom_combat_damage_return_to_hand spec: {err}"))
    })?;
    if spec.op != "leyline_phantom_combat_damage_return_to_hand" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for leyline_phantom_combat_damage_return_to_hand: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for modify_stats_until_end_of_turn"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for modify_stats_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K15_MODIFY_STATS_UNTIL_END_OF_TURN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for modify_stats_until_end_of_turn"));
    }
    let spec: ModifyStatsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid modify_stats_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for modify_stats_until_end_of_turn: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_destroy_all_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for destroy_all"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for destroy_all")
    })?;
    if !has_exact_keys(map, K16_DESTROY_ALL_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for destroy_all"));
    }
    let spec: DestroyAllSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid destroy_all spec: {err}"))
    })?;
    if spec.op != "destroy_all" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for destroy_all: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_mana_payment_17_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment17Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for offer_optional_mana_payment"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for offer_optional_mana_payment")
    })?;
    if !has_exact_keys(map, K17_OFFER_OPTIONAL_MANA_PAYMENT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for offer_optional_mana_payment"));
    }
    let spec: OfferOptionalManaPayment17Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid offer_optional_mana_payment spec: {err}"))
    })?;
    if spec.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for offer_optional_mana_payment: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_linked_graveyard_exile_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneLinkedGraveyardExileV2Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for replacement.zone.linked-graveyard-exile.v2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for replacement.zone.linked-graveyard-exile.v2")
    })?;
    if !has_exact_keys(map, K18_REPLACEMENT_ZONE_LINKED_GRAVEYARD_EXILE_V2_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for replacement.zone.linked-graveyard-exile.v2"));
    }
    let spec: ReplacementZoneLinkedGraveyardExileV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid replacement.zone.linked-graveyard-exile.v2 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.linked-graveyard-exile.v2" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for replacement.zone.linked-graveyard-exile.v2: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_optional_creature_owner_draw_shuffle_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalCreatureOwnerDrawShuffleSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for optional_creature_owner_draw_shuffle"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for optional_creature_owner_draw_shuffle")
    })?;
    if !has_exact_keys(map, K19_OPTIONAL_CREATURE_OWNER_DRAW_SHUFFLE_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for optional_creature_owner_draw_shuffle"));
    }
    let spec: OptionalCreatureOwnerDrawShuffleSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid optional_creature_owner_draw_shuffle spec: {err}"))
    })?;
    if spec.op != "optional_creature_owner_draw_shuffle" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for optional_creature_owner_draw_shuffle: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_exile_all_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileAllSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for exile_all"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for exile_all")
    })?;
    if !has_exact_keys(map, K20_EXILE_ALL_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for exile_all"));
    }
    let spec: ExileAllSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid exile_all spec: {err}"))
    })?;
    if spec.op != "exile_all" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for exile_all: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_damage_21_spec(schema_version: u16, node: &Value) -> LoweringResult<Damage21Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for damage"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for damage")
    })?;
    if !has_exact_keys(map, K21_DAMAGE_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for damage"));
    }
    let spec: Damage21Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid damage spec: {err}"))
    })?;
    if spec.op != "damage" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for damage: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_choose_objects_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for choose_objects"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K22_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for choose_objects"));
    }
    let spec: ChooseObjectsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for choose_objects: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for replacement.zone.dynamic-self-entry-counter.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for replacement.zone.dynamic-self-entry-counter.v1")
    })?;
    if !has_exact_keys(map, K23_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for replacement.zone.dynamic-self-entry-counter.v1"));
    }
    let spec: ReplacementZoneDynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid replacement.zone.dynamic-self-entry-counter.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for replacement.zone.dynamic-self-entry-counter.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_choose_optional_attachment_reassignment_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionalAttachmentReassignmentSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for choose_optional_attachment_reassignment"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for choose_optional_attachment_reassignment")
    })?;
    if !has_exact_keys(map, K24_CHOOSE_OPTIONAL_ATTACHMENT_REASSIGNMENT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for choose_optional_attachment_reassignment"));
    }
    let spec: ChooseOptionalAttachmentReassignmentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid choose_optional_attachment_reassignment spec: {err}"))
    })?;
    if spec.op != "choose_optional_attachment_reassignment" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for choose_optional_attachment_reassignment: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_ability_combat_counterpart_lifelink_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityCombatCounterpartLifelinkV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for continuous.ability.combat-counterpart-lifelink.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for continuous.ability.combat-counterpart-lifelink.v1")
    })?;
    if !has_exact_keys(map, K25_CONTINUOUS_ABILITY_COMBAT_COUNTERPART_LIFELINK_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for continuous.ability.combat-counterpart-lifelink.v1"));
    }
    let spec: ContinuousAbilityCombatCounterpartLifelinkV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid continuous.ability.combat-counterpart-lifelink.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.ability.combat-counterpart-lifelink.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for continuous.ability.combat-counterpart-lifelink.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_26_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnap26Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for choose_cards_apnap"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K26_CHOOSE_CARDS_APNAP_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for choose_cards_apnap"));
    }
    let spec: ChooseCardsApnap26Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid choose_cards_apnap spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for choose_cards_apnap: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_27_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnap27Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for choose_cards_apnap"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K27_CHOOSE_CARDS_APNAP_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for choose_cards_apnap"));
    }
    let spec: ChooseCardsApnap27Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid choose_cards_apnap spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for choose_cards_apnap: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_characteristics_composite_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsCompositeGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for continuous.characteristics.composite-grant.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for continuous.characteristics.composite-grant.v1")
    })?;
    if !has_exact_keys(map, K28_CONTINUOUS_CHARACTERISTICS_COMPOSITE_GRANT_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for continuous.characteristics.composite-grant.v1"));
    }
    let spec: ContinuousCharacteristicsCompositeGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid continuous.characteristics.composite-grant.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.characteristics.composite-grant.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for continuous.characteristics.composite-grant.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_mana_contribution_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaContributionDrawSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for mana_contribution_draw"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for mana_contribution_draw")
    })?;
    if !has_exact_keys(map, K29_MANA_CONTRIBUTION_DRAW_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for mana_contribution_draw"));
    }
    let spec: ManaContributionDrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid mana_contribution_draw spec: {err}"))
    })?;
    if spec.op != "mana_contribution_draw" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for mana_contribution_draw: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for modify_all_matching_permanents_until_end_of_turn"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for modify_all_matching_permanents_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K30_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for modify_all_matching_permanents_until_end_of_turn"));
    }
    let spec: ModifyAllMatchingPermanentsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid modify_all_matching_permanents_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for modify_all_matching_permanents_until_end_of_turn: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_rule_spell_ripple_battlefield_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RuleSpellRippleBattlefieldGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for rule.spell.ripple.battlefield-grant.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for rule.spell.ripple.battlefield-grant.v1")
    })?;
    if !has_exact_keys(map, K31_RULE_SPELL_RIPPLE_BATTLEFIELD_GRANT_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for rule.spell.ripple.battlefield-grant.v1"));
    }
    let spec: RuleSpellRippleBattlefieldGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid rule.spell.ripple.battlefield-grant.v1 spec: {err}"))
    })?;
    if spec.handler_id != "rule.spell.ripple.battlefield-grant.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for rule.spell.ripple.battlefield-grant.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_starfall_damage_creature_and_enchantment_controller_spec(schema_version: u16, node: &Value) -> LoweringResult<StarfallDamageCreatureAndEnchantmentControllerSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for starfall_damage_creature_and_enchantment_controller"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for starfall_damage_creature_and_enchantment_controller")
    })?;
    if !has_exact_keys(map, K32_STARFALL_DAMAGE_CREATURE_AND_ENCHANTMENT_CONTROLLER_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for starfall_damage_creature_and_enchantment_controller"));
    }
    let spec: StarfallDamageCreatureAndEnchantmentControllerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid starfall_damage_creature_and_enchantment_controller spec: {err}"))
    })?;
    if spec.op != "starfall_damage_creature_and_enchantment_controller" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for starfall_damage_creature_and_enchantment_controller: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_life_of_the_party_etb_goad_copies_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeOfThePartyEtbGoadCopiesSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for life_of_the_party_etb_goad_copies"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for life_of_the_party_etb_goad_copies")
    })?;
    if !has_exact_keys(map, K33_LIFE_OF_THE_PARTY_ETB_GOAD_COPIES_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for life_of_the_party_etb_goad_copies"));
    }
    let spec: LifeOfThePartyEtbGoadCopiesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid life_of_the_party_etb_goad_copies spec: {err}"))
    })?;
    if spec.op != "life_of_the_party_etb_goad_copies" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for life_of_the_party_etb_goad_copies: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for reanimate"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for reanimate")
    })?;
    if !has_exact_keys(map, K34_REANIMATE_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for reanimate"));
    }
    let spec: ReanimateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid reanimate spec: {err}"))
    })?;
    if spec.op != "reanimate" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for reanimate: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for apply_source_characteristics_until_end_of_turn"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for apply_source_characteristics_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K35_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for apply_source_characteristics_until_end_of_turn"));
    }
    let spec: ApplySourceCharacteristicsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid apply_source_characteristics_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for apply_source_characteristics_until_end_of_turn: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_give_control_set_spec(schema_version: u16, node: &Value) -> LoweringResult<GiveControlSetSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for give_control_set"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for give_control_set")
    })?;
    if !has_exact_keys(map, K36_GIVE_CONTROL_SET_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for give_control_set"));
    }
    let spec: GiveControlSetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid give_control_set spec: {err}"))
    })?;
    if spec.op != "give_control_set" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for give_control_set: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for fixed_library_selection"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for fixed_library_selection")
    })?;
    if !has_exact_keys(map, K37_FIXED_LIBRARY_SELECTION_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for fixed_library_selection"));
    }
    let spec: FixedLibrarySelectionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid fixed_library_selection spec: {err}"))
    })?;
    if spec.op != "fixed_library_selection" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for fixed_library_selection: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_exchange_permanent_control_spec(schema_version: u16, node: &Value) -> LoweringResult<ExchangePermanentControlSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for exchange_permanent_control"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for exchange_permanent_control")
    })?;
    if !has_exact_keys(map, K38_EXCHANGE_PERMANENT_CONTROL_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for exchange_permanent_control"));
    }
    let spec: ExchangePermanentControlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid exchange_permanent_control spec: {err}"))
    })?;
    if spec.op != "exchange_permanent_control" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for exchange_permanent_control: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for create_token"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for create_token")
    })?;
    if !has_exact_keys(map, K39_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for create_token"));
    }
    let spec: CreateTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for create_token: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_ability_static_declaration_restriction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for ability.static.declaration-restriction.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for ability.static.declaration-restriction.v1")
    })?;
    if !has_exact_keys(map, K40_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for ability.static.declaration-restriction.v1"));
    }
    let spec: AbilityStaticDeclarationRestrictionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid ability.static.declaration-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for ability.static.declaration-restriction.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_41_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV141Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K41_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV141Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_damage_42_spec(schema_version: u16, node: &Value) -> LoweringResult<Damage42Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for damage"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for damage")
    })?;
    if !has_exact_keys(map, K42_DAMAGE_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for damage"));
    }
    let spec: Damage42Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid damage spec: {err}"))
    })?;
    if spec.op != "damage" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for damage: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_43_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV143Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K43_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV143Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_ability_static_crew_toughness_contribution_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticCrewToughnessContributionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for ability.static.crew-toughness-contribution.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for ability.static.crew-toughness-contribution.v1")
    })?;
    if !has_exact_keys(map, K44_ABILITY_STATIC_CREW_TOUGHNESS_CONTRIBUTION_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for ability.static.crew-toughness-contribution.v1"));
    }
    let spec: AbilityStaticCrewToughnessContributionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid ability.static.crew-toughness-contribution.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.crew-toughness-contribution.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected handler_id for ability.static.crew-toughness-contribution.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_mana_payment_45_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment45Spec> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for offer_optional_mana_payment"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_22: expected object for offer_optional_mana_payment")
    })?;
    if !has_exact_keys(map, K45_OFFER_OPTIONAL_MANA_PAYMENT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_22: exact key mismatch for offer_optional_mana_payment"));
    }
    let spec: OfferOptionalManaPayment45Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_22: invalid offer_optional_mana_payment spec: {err}"))
    })?;
    if spec.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!("w8_bulk_sing_22: unexpected op for offer_optional_mana_payment: {}", spec.op)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkSing22Spec {
    ActivationCatalogPinnedV11(ActivationCatalogPinnedV11Spec),
    Draw2(Draw2Spec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    Draw4(Draw4Spec),
    ActivationCatalogPinnedV15(ActivationCatalogPinnedV15Spec),
    ContinuousColorAllCardsSpellsPermanentsColorlessV1(ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec),
    PlaceCounters7(PlaceCounters7Spec),
    RestoreThePeaceBounceDamageDealers(RestoreThePeaceBounceDamageDealersSpec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    PlaceCounters10(PlaceCounters10Spec),
    CounterStackTarget(CounterStackTargetSpec),
    ChooseCardsApnap12(ChooseCardsApnap12Spec),
    ActivationCatalogPinnedV113(ActivationCatalogPinnedV113Spec),
    LeylinePhantomCombatDamageReturnToHand(LeylinePhantomCombatDamageReturnToHandSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    DestroyAll(DestroyAllSpec),
    OfferOptionalManaPayment17(OfferOptionalManaPayment17Spec),
    ReplacementZoneLinkedGraveyardExileV2(ReplacementZoneLinkedGraveyardExileV2Spec),
    OptionalCreatureOwnerDrawShuffle(OptionalCreatureOwnerDrawShuffleSpec),
    ExileAll(ExileAllSpec),
    Damage21(Damage21Spec),
    ChooseObjects(ChooseObjectsSpec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    ChooseOptionalAttachmentReassignment(ChooseOptionalAttachmentReassignmentSpec),
    ContinuousAbilityCombatCounterpartLifelinkV1(ContinuousAbilityCombatCounterpartLifelinkV1Spec),
    ChooseCardsApnap26(ChooseCardsApnap26Spec),
    ChooseCardsApnap27(ChooseCardsApnap27Spec),
    ContinuousCharacteristicsCompositeGrantV1(ContinuousCharacteristicsCompositeGrantV1Spec),
    ManaContributionDraw(ManaContributionDrawSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    RuleSpellRippleBattlefieldGrantV1(RuleSpellRippleBattlefieldGrantV1Spec),
    StarfallDamageCreatureAndEnchantmentController(StarfallDamageCreatureAndEnchantmentControllerSpec),
    LifeOfThePartyEtbGoadCopies(LifeOfThePartyEtbGoadCopiesSpec),
    Reanimate(ReanimateSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    GiveControlSet(GiveControlSetSpec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    ExchangePermanentControl(ExchangePermanentControlSpec),
    CreateToken(CreateTokenSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ActivationCatalogPinnedV141(ActivationCatalogPinnedV141Spec),
    Damage42(Damage42Spec),
    ActivationCatalogPinnedV143(ActivationCatalogPinnedV143Spec),
    AbilityStaticCrewToughnessContributionV1(AbilityStaticCrewToughnessContributionV1Spec),
    OfferOptionalManaPayment45(OfferOptionalManaPayment45Spec),
}

pub fn dispatch_w8_bulk_sing_22(
    schema_version: u16,
    tag: &str,
    node: &Value,
) -> LoweringResult<Option<W8BulkSing22Spec>> {
    if schema_version < MIN_W8_BULK_SING_22_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_22: schema_version must be >= 6 for dispatch"));
    }
    let out = match tag {
        "activation.catalog.pinned.v1#01" => Some(W8BulkSing22Spec::ActivationCatalogPinnedV11(parse_activation_catalog_pinned_v1_1_spec(schema_version, node)?)),
        "draw#02" => Some(W8BulkSing22Spec::Draw2(parse_draw_2_spec(schema_version, node)?)),
        "modification.cast-cost.self-public.v1" => Some(W8BulkSing22Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, node)?)),
        "draw#04" => Some(W8BulkSing22Spec::Draw4(parse_draw_4_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1#05" => Some(W8BulkSing22Spec::ActivationCatalogPinnedV15(parse_activation_catalog_pinned_v1_5_spec(schema_version, node)?)),
        "continuous.color.all-cards-spells-permanents-colorless.v1" => Some(W8BulkSing22Spec::ContinuousColorAllCardsSpellsPermanentsColorlessV1(parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(schema_version, node)?)),
        "place_counters#07" => Some(W8BulkSing22Spec::PlaceCounters7(parse_place_counters_7_spec(schema_version, node)?)),
        "restore_the_peace_bounce_damage_dealers" => Some(W8BulkSing22Spec::RestoreThePeaceBounceDamageDealers(parse_restore_the_peace_bounce_damage_dealers_spec(schema_version, node)?)),
        "continuous.characteristics.fixed-public-state.v1" => Some(W8BulkSing22Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, node)?)),
        "place_counters#10" => Some(W8BulkSing22Spec::PlaceCounters10(parse_place_counters_10_spec(schema_version, node)?)),
        "counter_stack_target" => Some(W8BulkSing22Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, node)?)),
        "choose_cards_apnap#12" => Some(W8BulkSing22Spec::ChooseCardsApnap12(parse_choose_cards_apnap_12_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1#13" => Some(W8BulkSing22Spec::ActivationCatalogPinnedV113(parse_activation_catalog_pinned_v1_13_spec(schema_version, node)?)),
        "leyline_phantom_combat_damage_return_to_hand" => Some(W8BulkSing22Spec::LeylinePhantomCombatDamageReturnToHand(parse_leyline_phantom_combat_damage_return_to_hand_spec(schema_version, node)?)),
        "modify_stats_until_end_of_turn" => Some(W8BulkSing22Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?)),
        "destroy_all" => Some(W8BulkSing22Spec::DestroyAll(parse_destroy_all_spec(schema_version, node)?)),
        "offer_optional_mana_payment#17" => Some(W8BulkSing22Spec::OfferOptionalManaPayment17(parse_offer_optional_mana_payment_17_spec(schema_version, node)?)),
        "replacement.zone.linked-graveyard-exile.v2" => Some(W8BulkSing22Spec::ReplacementZoneLinkedGraveyardExileV2(parse_replacement_zone_linked_graveyard_exile_v2_spec(schema_version, node)?)),
        "optional_creature_owner_draw_shuffle" => Some(W8BulkSing22Spec::OptionalCreatureOwnerDrawShuffle(parse_optional_creature_owner_draw_shuffle_spec(schema_version, node)?)),
        "exile_all" => Some(W8BulkSing22Spec::ExileAll(parse_exile_all_spec(schema_version, node)?)),
        "damage#21" => Some(W8BulkSing22Spec::Damage21(parse_damage_21_spec(schema_version, node)?)),
        "choose_objects" => Some(W8BulkSing22Spec::ChooseObjects(parse_choose_objects_spec(schema_version, node)?)),
        "replacement.zone.dynamic-self-entry-counter.v1" => Some(W8BulkSing22Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, node)?)),
        "choose_optional_attachment_reassignment" => Some(W8BulkSing22Spec::ChooseOptionalAttachmentReassignment(parse_choose_optional_attachment_reassignment_spec(schema_version, node)?)),
        "continuous.ability.combat-counterpart-lifelink.v1" => Some(W8BulkSing22Spec::ContinuousAbilityCombatCounterpartLifelinkV1(parse_continuous_ability_combat_counterpart_lifelink_v1_spec(schema_version, node)?)),
        "choose_cards_apnap#26" => Some(W8BulkSing22Spec::ChooseCardsApnap26(parse_choose_cards_apnap_26_spec(schema_version, node)?)),
        "choose_cards_apnap#27" => Some(W8BulkSing22Spec::ChooseCardsApnap27(parse_choose_cards_apnap_27_spec(schema_version, node)?)),
        "continuous.characteristics.composite-grant.v1" => Some(W8BulkSing22Spec::ContinuousCharacteristicsCompositeGrantV1(parse_continuous_characteristics_composite_grant_v1_spec(schema_version, node)?)),
        "mana_contribution_draw" => Some(W8BulkSing22Spec::ManaContributionDraw(parse_mana_contribution_draw_spec(schema_version, node)?)),
        "modify_all_matching_permanents_until_end_of_turn" => Some(W8BulkSing22Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, node)?)),
        "rule.spell.ripple.battlefield-grant.v1" => Some(W8BulkSing22Spec::RuleSpellRippleBattlefieldGrantV1(parse_rule_spell_ripple_battlefield_grant_v1_spec(schema_version, node)?)),
        "starfall_damage_creature_and_enchantment_controller" => Some(W8BulkSing22Spec::StarfallDamageCreatureAndEnchantmentController(parse_starfall_damage_creature_and_enchantment_controller_spec(schema_version, node)?)),
        "life_of_the_party_etb_goad_copies" => Some(W8BulkSing22Spec::LifeOfThePartyEtbGoadCopies(parse_life_of_the_party_etb_goad_copies_spec(schema_version, node)?)),
        "reanimate" => Some(W8BulkSing22Spec::Reanimate(parse_reanimate_spec(schema_version, node)?)),
        "apply_source_characteristics_until_end_of_turn" => Some(W8BulkSing22Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?)),
        "give_control_set" => Some(W8BulkSing22Spec::GiveControlSet(parse_give_control_set_spec(schema_version, node)?)),
        "fixed_library_selection" => Some(W8BulkSing22Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, node)?)),
        "exchange_permanent_control" => Some(W8BulkSing22Spec::ExchangePermanentControl(parse_exchange_permanent_control_spec(schema_version, node)?)),
        "create_token" => Some(W8BulkSing22Spec::CreateToken(parse_create_token_spec(schema_version, node)?)),
        "ability.static.declaration-restriction.v1" => Some(W8BulkSing22Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1#41" => Some(W8BulkSing22Spec::ActivationCatalogPinnedV141(parse_activation_catalog_pinned_v1_41_spec(schema_version, node)?)),
        "damage#42" => Some(W8BulkSing22Spec::Damage42(parse_damage_42_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1#43" => Some(W8BulkSing22Spec::ActivationCatalogPinnedV143(parse_activation_catalog_pinned_v1_43_spec(schema_version, node)?)),
        "ability.static.crew-toughness-contribution.v1" => Some(W8BulkSing22Spec::AbilityStaticCrewToughnessContributionV1(parse_ability_static_crew_toughness_contribution_v1_spec(schema_version, node)?)),
        "offer_optional_mana_payment#45" => Some(W8BulkSing22Spec::OfferOptionalManaPayment45(parse_offer_optional_mana_payment_45_spec(schema_version, node)?)),
        _ => None,
    };
    Ok(out)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests using real corpus payloads)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let empty = json!({});
        assert!(parse_activation_catalog_pinned_v1_1_spec(5, &empty).is_err());
        assert!(parse_draw_2_spec(5, &empty).is_err());
        assert!(parse_modification_cast_cost_self_public_v1_spec(5, &empty).is_err());
        assert!(parse_draw_4_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_5_spec(5, &empty).is_err());
        assert!(parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(5, &empty).is_err());
        assert!(parse_place_counters_7_spec(5, &empty).is_err());
        assert!(parse_restore_the_peace_bounce_damage_dealers_spec(5, &empty).is_err());
        assert!(parse_continuous_characteristics_fixed_public_state_v1_spec(5, &empty).is_err());
        assert!(parse_place_counters_10_spec(5, &empty).is_err());
        assert!(parse_counter_stack_target_spec(5, &empty).is_err());
        assert!(parse_choose_cards_apnap_12_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_13_spec(5, &empty).is_err());
        assert!(parse_leyline_phantom_combat_damage_return_to_hand_spec(5, &empty).is_err());
        assert!(parse_modify_stats_until_end_of_turn_spec(5, &empty).is_err());
        assert!(parse_destroy_all_spec(5, &empty).is_err());
        assert!(parse_offer_optional_mana_payment_17_spec(5, &empty).is_err());
        assert!(parse_replacement_zone_linked_graveyard_exile_v2_spec(5, &empty).is_err());
        assert!(parse_optional_creature_owner_draw_shuffle_spec(5, &empty).is_err());
        assert!(parse_exile_all_spec(5, &empty).is_err());
        assert!(parse_damage_21_spec(5, &empty).is_err());
        assert!(parse_choose_objects_spec(5, &empty).is_err());
        assert!(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(5, &empty).is_err());
        assert!(parse_choose_optional_attachment_reassignment_spec(5, &empty).is_err());
        assert!(parse_continuous_ability_combat_counterpart_lifelink_v1_spec(5, &empty).is_err());
        assert!(parse_choose_cards_apnap_26_spec(5, &empty).is_err());
        assert!(parse_choose_cards_apnap_27_spec(5, &empty).is_err());
        assert!(parse_continuous_characteristics_composite_grant_v1_spec(5, &empty).is_err());
        assert!(parse_mana_contribution_draw_spec(5, &empty).is_err());
        assert!(parse_modify_all_matching_permanents_until_end_of_turn_spec(5, &empty).is_err());
        assert!(parse_rule_spell_ripple_battlefield_grant_v1_spec(5, &empty).is_err());
        assert!(parse_starfall_damage_creature_and_enchantment_controller_spec(5, &empty).is_err());
        assert!(parse_life_of_the_party_etb_goad_copies_spec(5, &empty).is_err());
        assert!(parse_reanimate_spec(5, &empty).is_err());
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(5, &empty).is_err());
        assert!(parse_give_control_set_spec(5, &empty).is_err());
        assert!(parse_fixed_library_selection_spec(5, &empty).is_err());
        assert!(parse_exchange_permanent_control_spec(5, &empty).is_err());
        assert!(parse_create_token_spec(5, &empty).is_err());
        assert!(parse_ability_static_declaration_restriction_v1_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_41_spec(5, &empty).is_err());
        assert!(parse_damage_42_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_43_spec(5, &empty).is_err());
        assert!(parse_ability_static_crew_toughness_contribution_v1_spec(5, &empty).is_err());
        assert!(parse_offer_optional_mana_payment_45_spec(5, &empty).is_err());
        assert!(dispatch_w8_bulk_sing_22(5, "__any__", &empty).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let mut bad = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "acd382ee-94fb-4a29-b14e-c2a3c6dde7e0:ability:ab2",
                "choices": [
                    {
                        "another": false,
                        "card_type": null,
                        "count": 5,
                        "kind": "tap",
                        "predicate": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": "$actor",
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": true,
                            "owner": null,
                            "subtypes_all": [
                                "vampire"
                            ],
                            "supertypes_all": [],
                            "tapped": false,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "zone": "battlefield"
                    }
                ],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "Tap five untapped Vampires you control",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Gain control of target creature. It becomes a Vampire in addition to its other types.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "Tap five untapped Vampires you control: Gain control of target creature. It becomes a Vampire in addition to its other types.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "count": 1,
                    "types_any": [
                        "creature"
                    ],
                    "zones": [
                        "battlefield"
                    ]
                },
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        bad.as_object_mut().expect("object").insert("__unexpected__".to_string(), json!(true));
        assert!(parse_activation_catalog_pinned_v1_1_spec(6, &bad).is_err());
        assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#01", &bad).is_err());
    }

    #[test]
    fn rejects_missing_keys() {
        let mut bad = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "acd382ee-94fb-4a29-b14e-c2a3c6dde7e0:ability:ab2",
                "choices": [
                    {
                        "another": false,
                        "card_type": null,
                        "count": 5,
                        "kind": "tap",
                        "predicate": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": "$actor",
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": true,
                            "owner": null,
                            "subtypes_all": [
                                "vampire"
                            ],
                            "supertypes_all": [],
                            "tapped": false,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "zone": "battlefield"
                    }
                ],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "Tap five untapped Vampires you control",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Gain control of target creature. It becomes a Vampire in addition to its other types.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "Tap five untapped Vampires you control: Gain control of target creature. It becomes a Vampire in addition to its other types.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "count": 1,
                    "types_any": [
                        "creature"
                    ],
                    "zones": [
                        "battlefield"
                    ]
                },
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        bad.as_object_mut().expect("object").remove("ability");
        assert!(parse_activation_catalog_pinned_v1_1_spec(6, &bad).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        for bad in [json!(null), json!(42), json!("text"), json!([])] {
            assert!(parse_activation_catalog_pinned_v1_1_spec(6, &bad).is_err());
            assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#01", &bad).is_err());
        }
    }

    #[test]
    fn rejects_wrong_op_or_handler_tag() {
        {
            let mut bad = json!({
                "ability": {
                    "ability_id": "ab2",
                    "activation_conditions": [],
                    "activation_limit": null,
                    "builtin_semantic_key": "acd382ee-94fb-4a29-b14e-c2a3c6dde7e0:ability:ab2",
                    "choices": [
                        {
                            "another": false,
                            "card_type": null,
                            "count": 5,
                            "kind": "tap",
                            "predicate": {
                                "colors_all": [],
                                "colors_any": [],
                                "controller": "$actor",
                                "exclude_ref": null,
                                "excluded_types": [],
                                "include_phased_out": false,
                                "keywords_all": [],
                                "known_to_actor": true,
                                "owner": null,
                                "subtypes_all": [
                                    "vampire"
                                ],
                                "supertypes_all": [],
                                "tapped": false,
                                "token": null,
                                "types_all": [],
                                "types_any": [],
                                "zones": [
                                    "battlefield"
                                ]
                            },
                            "zone": "battlefield"
                        }
                    ],
                    "color_set_mana_output": null,
                    "complex_symbols": [],
                    "cost_text": "Tap five untapped Vampires you control",
                    "crew_threshold": null,
                    "discard_source": false,
                    "dynamic_mana_output": null,
                    "effect_text": "Gain control of target creature. It becomes a Vampire in addition to its other types.",
                    "energy_payment": 0,
                    "exile_source": false,
                    "fixed_mana_outputs": [],
                    "generic_reduction_per_legendary_creature": 0,
                    "library_search_types": [],
                    "life_payment": 0,
                    "line_index": 1,
                    "loyalty_delta": null,
                    "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                    },
                    "mana_ability": false,
                    "mana_spend_restriction": null,
                    "oracle_line": "Tap five untapped Vampires you control: Gain control of target creature. It becomes a Vampire in addition to its other types.",
                    "sacrifice_source": false,
                    "schema_version": 1,
                    "sorcery_speed": false,
                    "tap_source": false,
                    "target_schema": {
                        "categories": [
                            "permanent"
                        ],
                        "count": 1,
                        "types_any": [
                            "creature"
                        ],
                        "zones": [
                            "battlefield"
                        ]
                    },
                    "uncompiled_costs": [],
                    "untap_source": false,
                    "zones": [
                        "battlefield"
                    ]
                },
                "event": "activate",
                "handler_id": "activation.catalog.pinned.v1",
                "schema_version": 1
            });
            bad.as_object_mut().expect("object").insert("handler_id".to_string(), json!("__wrong_tag__"));
            assert!(parse_activation_catalog_pinned_v1_1_spec(6, &bad).is_err());
        }
        {
            let mut bad = json!({
                "count": 1,
                "op": "draw",
                "player": "$controller",
                "private": true
            });
            bad.as_object_mut().expect("object").insert("op".to_string(), json!("__wrong_tag__"));
            assert!(parse_draw_2_spec(6, &bad).is_err());
        }
        {
            let mut bad = json!({
                "event": "cast.cost.modify",
                "handler_id": "modification.cast-cost.self-public.v1",
                "reduction": {
                    "schema_version": 1,
                    "terms": [
                        {
                            "metric": {
                                "color": null,
                                "counter_name": null,
                                "kind": "fixed_public_state_condition",
                                "maximum": null,
                                "minimum": null,
                                "public_state": {
                                    "amount": 2,
                                    "counter_name": null,
                                    "fact": "controller_largest_creature_type_group",
                                    "fact_parameter": null,
                                    "kind": "public_fact_at_least",
                                    "predicate": null,
                                    "quantity": null,
                                    "schema_version": 4
                                },
                                "queries": [],
                                "require_all": false,
                                "schema_version": 5,
                                "turn_fact": null
                            },
                            "reduction": {
                                "GENERIC": 2
                            },
                            "schema_version": 1
                        }
                    ]
                },
                "schema_version": 1
            });
            bad.as_object_mut().expect("object").insert("handler_id".to_string(), json!("__wrong_tag__"));
            assert!(parse_modification_cast_cost_self_public_v1_spec(6, &bad).is_err());
        }
        {
            let mut bad = json!({
                "count": 3,
                "op": "draw",
                "player": "$controller",
                "private": true
            });
            bad.as_object_mut().expect("object").insert("op".to_string(), json!("__wrong_tag__"));
            assert!(parse_draw_4_spec(6, &bad).is_err());
        }
        {
            let mut bad = json!({
                "ability": {
                    "ability_id": "ab3",
                    "activation_conditions": [],
                    "activation_limit": null,
                    "builtin_semantic_key": "add0f7e7-8990-4fd1-8ac7-8115f7802912:ability:ab3",
                    "choices": [],
                    "color_set_mana_output": null,
                    "complex_symbols": [],
                    "cost_text": "\u{2212}6",
                    "crew_threshold": null,
                    "discard_source": false,
                    "dynamic_mana_output": null,
                    "effect_text": "Choose target artifact card in a graveyard or artifact on the battlefield. Create three tokens that are copies of it.",
                    "energy_payment": 0,
                    "exile_source": false,
                    "fixed_mana_outputs": [],
                    "generic_reduction_per_legendary_creature": 0,
                    "library_search_types": [],
                    "life_payment": 0,
                    "line_index": 2,
                    "loyalty_delta": -6,
                    "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                    },
                    "mana_ability": false,
                    "mana_spend_restriction": null,
                    "oracle_line": "\u{2212}6: Choose target artifact card in a graveyard or artifact on the battlefield. Create three tokens that are copies of it.",
                    "sacrifice_source": false,
                    "schema_version": 1,
                    "sorcery_speed": false,
                    "tap_source": false,
                    "target_schema": {
                        "categories": [
                            "card",
                            "permanent"
                        ],
                        "count": 1,
                        "types_any": [
                            "artifact"
                        ],
                        "zones": [
                            "graveyard",
                            "battlefield"
                        ]
                    },
                    "uncompiled_costs": [],
                    "untap_source": false,
                    "zones": [
                        "battlefield"
                    ]
                },
                "event": "activate",
                "handler_id": "activation.catalog.pinned.v1",
                "schema_version": 1
            });
            bad.as_object_mut().expect("object").insert("handler_id".to_string(), json!("__wrong_tag__"));
            assert!(parse_activation_catalog_pinned_v1_5_spec(6, &bad).is_err());
        }
    }

    #[test]
    fn parses_group_1_to_9() {
        let n01 = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "acd382ee-94fb-4a29-b14e-c2a3c6dde7e0:ability:ab2",
                "choices": [
                    {
                        "another": false,
                        "card_type": null,
                        "count": 5,
                        "kind": "tap",
                        "predicate": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": "$actor",
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": true,
                            "owner": null,
                            "subtypes_all": [
                                "vampire"
                            ],
                            "supertypes_all": [],
                            "tapped": false,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "zone": "battlefield"
                    }
                ],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "Tap five untapped Vampires you control",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Gain control of target creature. It becomes a Vampire in addition to its other types.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "Tap five untapped Vampires you control: Gain control of target creature. It becomes a Vampire in addition to its other types.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "count": 1,
                    "types_any": [
                        "creature"
                    ],
                    "zones": [
                        "battlefield"
                    ]
                },
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        let s01 = parse_activation_catalog_pinned_v1_1_spec(6, &n01).expect("activation.catalog.pinned.v1");
        assert_eq!(s01.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#01", &n01).expect("dispatch").is_some());
        let n02 = json!({
            "count": 1,
            "op": "draw",
            "player": "$controller",
            "private": true
        });
        let s02 = parse_draw_2_spec(6, &n02).expect("draw");
        assert_eq!(s02.op, "draw");
        assert!(dispatch_w8_bulk_sing_22(6, "draw#02", &n02).expect("dispatch").is_some());
        let n03 = json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.self-public.v1",
            "reduction": {
                "schema_version": 1,
                "terms": [
                    {
                        "metric": {
                            "color": null,
                            "counter_name": null,
                            "kind": "fixed_public_state_condition",
                            "maximum": null,
                            "minimum": null,
                            "public_state": {
                                "amount": 2,
                                "counter_name": null,
                                "fact": "controller_largest_creature_type_group",
                                "fact_parameter": null,
                                "kind": "public_fact_at_least",
                                "predicate": null,
                                "quantity": null,
                                "schema_version": 4
                            },
                            "queries": [],
                            "require_all": false,
                            "schema_version": 5,
                            "turn_fact": null
                        },
                        "reduction": {
                            "GENERIC": 2
                        },
                        "schema_version": 1
                    }
                ]
            },
            "schema_version": 1
        });
        let s03 = parse_modification_cast_cost_self_public_v1_spec(6, &n03).expect("modification.cast-cost.self-public.v1");
        assert_eq!(s03.handler_id, "modification.cast-cost.self-public.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "modification.cast-cost.self-public.v1", &n03).expect("dispatch").is_some());
        let n04 = json!({
            "count": 3,
            "op": "draw",
            "player": "$controller",
            "private": true
        });
        let s04 = parse_draw_4_spec(6, &n04).expect("draw");
        assert_eq!(s04.op, "draw");
        assert!(dispatch_w8_bulk_sing_22(6, "draw#04", &n04).expect("dispatch").is_some());
        let n05 = json!({
            "ability": {
                "ability_id": "ab3",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "add0f7e7-8990-4fd1-8ac7-8115f7802912:ability:ab3",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "\u{2212}6",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Choose target artifact card in a graveyard or artifact on the battlefield. Create three tokens that are copies of it.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 2,
                "loyalty_delta": -6,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "\u{2212}6: Choose target artifact card in a graveyard or artifact on the battlefield. Create three tokens that are copies of it.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": {
                    "categories": [
                        "card",
                        "permanent"
                    ],
                    "count": 1,
                    "types_any": [
                        "artifact"
                    ],
                    "zones": [
                        "graveyard",
                        "battlefield"
                    ]
                },
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        let s05 = parse_activation_catalog_pinned_v1_5_spec(6, &n05).expect("activation.catalog.pinned.v1");
        assert_eq!(s05.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#05", &n05).expect("dispatch").is_some());
        let n06 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.color.all-cards-spells-permanents-colorless.v1",
            "schema_version": 1
        });
        let s06 = parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(6, &n06).expect("continuous.color.all-cards-spells-permanents-colorless.v1");
        assert_eq!(s06.handler_id, "continuous.color.all-cards-spells-permanents-colorless.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "continuous.color.all-cards-spells-permanents-colorless.v1", &n06).expect("dispatch").is_some());
        let n07 = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "rally",
            "op": "place_counters",
            "source": "$source"
        });
        let s07 = parse_place_counters_7_spec(6, &n07).expect("place_counters");
        assert_eq!(s07.op, "place_counters");
        assert!(dispatch_w8_bulk_sing_22(6, "place_counters#07", &n07).expect("dispatch").is_some());
        let n08 = json!({
            "op": "restore_the_peace_bounce_damage_dealers",
            "player": "$controller",
            "version": 1
        });
        let s08 = parse_restore_the_peace_bounce_damage_dealers_spec(6, &n08).expect("restore_the_peace_bounce_damage_dealers");
        assert_eq!(s08.op, "restore_the_peace_bounce_damage_dealers");
        assert!(dispatch_w8_bulk_sing_22(6, "restore_the_peace_bounce_damage_dealers", &n08).expect("dispatch").is_some());
        let n09 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.fixed-public-state.v1",
            "modifier": {
                "add_abilities": [
                    "Indestructible"
                ],
                "power": 0,
                "toughness": 0
            },
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "source_attacked_this_turn",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            }
        });
        let s09 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n09).expect("continuous.characteristics.fixed-public-state.v1");
        assert_eq!(s09.handler_id, "continuous.characteristics.fixed-public-state.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "continuous.characteristics.fixed-public-state.v1", &n09).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "quest",
            "op": "place_counters",
            "source": "$source"
        });
        let s10 = parse_place_counters_10_spec(6, &n10).expect("place_counters");
        assert_eq!(s10.op, "place_counters");
        assert!(dispatch_w8_bulk_sing_22(6, "place_counters#10", &n10).expect("dispatch").is_some());
        let n11 = json!({
            "counter_if_mana_value_le_greatest_permanent_version": 1,
            "op": "counter_stack_target",
            "stack": "$target.0"
        });
        let s11 = parse_counter_stack_target_spec(6, &n11).expect("counter_stack_target");
        assert_eq!(s11.op, "counter_stack_target");
        assert!(dispatch_w8_bulk_sing_22(6, "counter_stack_target", &n11).expect("dispatch").is_some());
        let n12 = json!({
            "actor": "$controller",
            "count": 2,
            "keep_up_to_two_then_sacrifice": 1,
            "op": "choose_cards_apnap",
            "players": [
                "$context.player"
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
                "types_all": [
                    "creature"
                ],
                "types_any": [],
                "zones": [
                    "battlefield"
                ]
            },
            "prompt": "Choose up to two creatures you control to keep.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        let s12 = parse_choose_cards_apnap_12_spec(6, &n12).expect("choose_cards_apnap");
        assert_eq!(s12.op, "choose_cards_apnap");
        assert!(dispatch_w8_bulk_sing_22(6, "choose_cards_apnap#12", &n12).expect("dispatch").is_some());
        let n13 = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "af471455-6b9f-4c14-bb90-a74a44ecd247:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{T}, Exile this artifact",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Reverse the game's turn order.",
                "energy_payment": 0,
                "exile_source": true,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{T}, Exile this artifact: Reverse the game's turn order.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        let s13 = parse_activation_catalog_pinned_v1_13_spec(6, &n13).expect("activation.catalog.pinned.v1");
        assert_eq!(s13.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#13", &n13).expect("dispatch").is_some());
        let n14 = json!({
            "op": "leyline_phantom_combat_damage_return_to_hand",
            "player": "$controller",
            "version": 1
        });
        let s14 = parse_leyline_phantom_combat_damage_return_to_hand_spec(6, &n14).expect("leyline_phantom_combat_damage_return_to_hand");
        assert_eq!(s14.op, "leyline_phantom_combat_damage_return_to_hand");
        assert!(dispatch_w8_bulk_sing_22(6, "leyline_phantom_combat_damage_return_to_hand", &n14).expect("dispatch").is_some());
        let n15 = json!({
            "card": "$source.zone_object",
            "defending_artifact_power_version": 1,
            "op": "modify_stats_until_end_of_turn",
            "toughness": 0
        });
        let s15 = parse_modify_stats_until_end_of_turn_spec(6, &n15).expect("modify_stats_until_end_of_turn");
        assert_eq!(s15.op, "modify_stats_until_end_of_turn");
        assert!(dispatch_w8_bulk_sing_22(6, "modify_stats_until_end_of_turn", &n15).expect("dispatch").is_some());
        let n16 = json!({
            "op": "destroy_all",
            "set": {
                "controller_relation": "any",
                "exclude_source": false,
                "query": {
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
                    "types_all": [
                        "creature"
                    ],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "random_survivor": "$random",
                "target_controller": null
            },
            "source": "$source"
        });
        let s16 = parse_destroy_all_spec(6, &n16).expect("destroy_all");
        assert_eq!(s16.op, "destroy_all");
        assert!(dispatch_w8_bulk_sing_22(6, "destroy_all", &n16).expect("dispatch").is_some());
        let n17 = json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "kind": "life_gain_capped_generic_draw",
                "limit": "$context.amount"
            },
            "player": "$controller",
            "schema_version": 17
        });
        let s17 = parse_offer_optional_mana_payment_17_spec(6, &n17).expect("offer_optional_mana_payment");
        assert_eq!(s17.op, "offer_optional_mana_payment");
        assert!(dispatch_w8_bulk_sing_22(6, "offer_optional_mana_payment#17", &n17).expect("dispatch").is_some());
        let n18 = json!({
            "event": "zone.change",
            "handler_id": "replacement.zone.linked-graveyard-exile.v2",
            "schema_version": 2
        });
        let s18 = parse_replacement_zone_linked_graveyard_exile_v2_spec(6, &n18).expect("replacement.zone.linked-graveyard-exile.v2");
        assert_eq!(s18.handler_id, "replacement.zone.linked-graveyard-exile.v2");
        assert!(dispatch_w8_bulk_sing_22(6, "replacement.zone.linked-graveyard-exile.v2", &n18).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
            "op": "optional_creature_owner_draw_shuffle",
            "player": "$controller"
        });
        let s19 = parse_optional_creature_owner_draw_shuffle_spec(6, &n19).expect("optional_creature_owner_draw_shuffle");
        assert_eq!(s19.op, "optional_creature_owner_draw_shuffle");
        assert!(dispatch_w8_bulk_sing_22(6, "optional_creature_owner_draw_shuffle", &n19).expect("dispatch").is_some());
        let n20 = json!({
            "controlled_exile_creature_reveal": 1,
            "op": "exile_all"
        });
        let s20 = parse_exile_all_spec(6, &n20).expect("exile_all");
        assert_eq!(s20.op, "exile_all");
        assert!(dispatch_w8_bulk_sing_22(6, "exile_all", &n20).expect("dispatch").is_some());
        let n21 = json!({
            "amount": {
                "binding_id": null,
                "characteristic": "mana_value",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_cast_spell_mana_value",
                "schema_version": 8
            },
            "op": "damage",
            "source": "$source",
            "target": "$target.0"
        });
        let s21 = parse_damage_21_spec(6, &n21).expect("damage");
        assert_eq!(s21.op, "damage");
        assert!(dispatch_w8_bulk_sing_22(6, "damage#21", &n21).expect("dispatch").is_some());
        let n22 = json!({
            "free_hand_spell_attack": {
                "optional": true,
                "origin": "hand",
                "schema_version": 1,
                "spell_types": [
                    "instant",
                    "sorcery"
                ]
            },
            "op": "choose_objects",
            "player": "$controller"
        });
        let s22 = parse_choose_objects_spec(6, &n22).expect("choose_objects");
        assert_eq!(s22.op, "choose_objects");
        assert!(dispatch_w8_bulk_sing_22(6, "choose_objects", &n22).expect("dispatch").is_some());
        let n23 = json!({
            "amount_spec": {
                "calculation": "multiply",
                "coefficient": 1,
                "minimum": null,
                "offset": 0,
                "quantity": null,
                "value_source": "controller_commander_cast_count"
            },
            "counter_name": "loyalty",
            "event": "zone.change",
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "requires_complete_card_program": true,
            "rule_id": "614.1c",
            "schema_version": 1
        });
        let s23 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n23).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert_eq!(s23.handler_id, "replacement.zone.dynamic-self-entry-counter.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "replacement.zone.dynamic-self-entry-counter.v1", &n23).expect("dispatch").is_some());
        let n24 = json!({
            "op": "choose_optional_attachment_reassignment",
            "player": "$controller",
            "schema_version": 1
        });
        let s24 = parse_choose_optional_attachment_reassignment_spec(6, &n24).expect("choose_optional_attachment_reassignment");
        assert_eq!(s24.op, "choose_optional_attachment_reassignment");
        assert!(dispatch_w8_bulk_sing_22(6, "choose_optional_attachment_reassignment", &n24).expect("dispatch").is_some());
        let n25 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.ability.combat-counterpart-lifelink.v1",
            "schema_version": 1
        });
        let s25 = parse_continuous_ability_combat_counterpart_lifelink_v1_spec(6, &n25).expect("continuous.ability.combat-counterpart-lifelink.v1");
        assert_eq!(s25.handler_id, "continuous.ability.combat-counterpart-lifelink.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "continuous.ability.combat-counterpart-lifelink.v1", &n25).expect("dispatch").is_some());
        let n26 = json!({
            "actor": "$controller",
            "count": 1,
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": [
                "$controller"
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
            "prompt": "Choose the required card(s) to discard.",
            "then": "discard",
            "zone": "hand"
        });
        let s26 = parse_choose_cards_apnap_26_spec(6, &n26).expect("choose_cards_apnap");
        assert_eq!(s26.op, "choose_cards_apnap");
        assert!(dispatch_w8_bulk_sing_22(6, "choose_cards_apnap#26", &n26).expect("dispatch").is_some());
        let n27 = json!({
            "actor": "$controller",
            "attack_sacrifice_power_draw_toughness_loss": {
                "schema_version": 1
            },
            "count": 1,
            "exclude_ref": "$source.zone_object",
            "op": "choose_cards_apnap",
            "players": [
                "$controller"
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
                "types_all": [
                    "creature"
                ],
                "types_any": [],
                "zones": [
                    "battlefield"
                ]
            },
            "prompt": "Choose another creature you control to sacrifice, or decline.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        let s27 = parse_choose_cards_apnap_27_spec(6, &n27).expect("choose_cards_apnap");
        assert_eq!(s27.op, "choose_cards_apnap");
        assert!(dispatch_w8_bulk_sing_22(6, "choose_cards_apnap#27", &n27).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.composite-grant.v1",
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n3:quote:1",
                            "cost_text": "{T}",
                            "effect_text": "Add {C}.",
                            "fixed_mana_outputs": [
                                {
                                    "C": 1
                                }
                            ],
                            "mana": {},
                            "mana_ability": true,
                            "schema_version": 1,
                            "semantic_key": "b256c311-e37d-4b3c-889c-85443e3d5e7e:ability:granted:front:n3:quote:1",
                            "sorcery_speed": false,
                            "tap_source": true
                        }
                    },
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n3:quote:2",
                            "choices": [],
                            "cost_text": "{T}, Pay 1 life",
                            "effect_text": "Add one mana of any color.",
                            "fixed_mana_outputs": [
                                {
                                    "W": 1
                                },
                                {
                                    "U": 1
                                },
                                {
                                    "B": 1
                                },
                                {
                                    "R": 1
                                },
                                {
                                    "G": 1
                                }
                            ],
                            "life_payment": 1,
                            "mana": {},
                            "mana_ability": true,
                            "mana_spend_restriction": null,
                            "sacrifice_source": false,
                            "schema_version": 2,
                            "semantic_key": "b256c311-e37d-4b3c-889c-85443e3d5e7e:ability:granted:front:n3:quote:2",
                            "sorcery_speed": false,
                            "tap_source": true,
                            "untap_source": false
                        }
                    }
                ],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": 0,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": true,
                "toughness": 0,
                "type_operations": [
                    {
                        "field": "subtypes",
                        "op": "remove_types",
                        "values": [
                            "Cave",
                            "Desert",
                            "Forest",
                            "Gate",
                            "Island",
                            "Lair",
                            "Locus",
                            "Mine",
                            "Mountain",
                            "Plains",
                            "Planet",
                            "Power-Plant",
                            "Sphere",
                            "Swamp",
                            "Tower",
                            "Town",
                            "Urza'S"
                        ]
                    }
                ]
            },
            "schema_version": 1,
            "target": {
                "controller": null,
                "exclude_source": false,
                "kind": "attached",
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
                    "types_all": [
                        "land"
                    ],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                }
            }
        });
        let s28 = parse_continuous_characteristics_composite_grant_v1_spec(6, &n28).expect("continuous.characteristics.composite-grant.v1");
        assert_eq!(s28.handler_id, "continuous.characteristics.composite-grant.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "continuous.characteristics.composite-grant.v1", &n28).expect("dispatch").is_some());
        let n29 = json!({
            "op": "mana_contribution_draw",
            "player": "$controller",
            "schema_version": 1
        });
        let s29 = parse_mana_contribution_draw_spec(6, &n29).expect("mana_contribution_draw");
        assert_eq!(s29.op, "mana_contribution_draw");
        assert!(dispatch_w8_bulk_sing_22(6, "mana_contribution_draw", &n29).expect("dispatch").is_some());
        let n30 = json!({
            "event_player_set_version": 1,
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "power": -1,
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$context.defending_player",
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
            "toughness": -1
        });
        let s30 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n30).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s30.op, "modify_all_matching_permanents_until_end_of_turn");
        assert!(dispatch_w8_bulk_sing_22(6, "modify_all_matching_permanents_until_end_of_turn", &n30).expect("dispatch").is_some());
        let n31 = json!({
            "event": "spell.cast.ripple.grant",
            "grant": {
                "fragment": {
                    "ability_id": "trigger:front:n1:granted",
                    "event": "spell.cast",
                    "label": "Ripple 4",
                    "schema_version": 1,
                    "semantic_key": "b2bd40a1-1857-4f4c-aed6-d4e224ac0ef7:trigger:front:n1:granted"
                },
                "keyword_count": 4
            },
            "handler_id": "rule.spell.ripple.battlefield-grant.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let s31 = parse_rule_spell_ripple_battlefield_grant_v1_spec(6, &n31).expect("rule.spell.ripple.battlefield-grant.v1");
        assert_eq!(s31.handler_id, "rule.spell.ripple.battlefield-grant.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "rule.spell.ripple.battlefield-grant.v1", &n31).expect("dispatch").is_some());
        let n32 = json!({
            "op": "starfall_damage_creature_and_enchantment_controller",
            "player": "$controller",
            "version": 1
        });
        let s32 = parse_starfall_damage_creature_and_enchantment_controller_spec(6, &n32).expect("starfall_damage_creature_and_enchantment_controller");
        assert_eq!(s32.op, "starfall_damage_creature_and_enchantment_controller");
        assert!(dispatch_w8_bulk_sing_22(6, "starfall_damage_creature_and_enchantment_controller", &n32).expect("dispatch").is_some());
        let n33 = json!({
            "op": "life_of_the_party_etb_goad_copies",
            "player": "$controller",
            "version": 1
        });
        let s33 = parse_life_of_the_party_etb_goad_copies_spec(6, &n33).expect("life_of_the_party_etb_goad_copies");
        assert_eq!(s33.op, "life_of_the_party_etb_goad_copies");
        assert!(dispatch_w8_bulk_sing_22(6, "life_of_the_party_etb_goad_copies", &n33).expect("dispatch").is_some());
        let n34 = json!({
            "card": "$target.0",
            "controller": "$controller",
            "op": "reanimate",
            "tapped": false
        });
        let s34 = parse_reanimate_spec(6, &n34).expect("reanimate");
        assert_eq!(s34.op, "reanimate");
        assert!(dispatch_w8_bulk_sing_22(6, "reanimate", &n34).expect("dispatch").is_some());
        let n35 = json!({
            "capacity": {
                "additional": 0,
                "schema_version": 1,
                "unlimited": true
            },
            "card": "$target.0",
            "op": "apply_source_characteristics_until_end_of_turn",
            "power": 0,
            "require_each_attacker": true,
            "schema_version": 10,
            "toughness": 0
        });
        let s35 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n35).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s35.op, "apply_source_characteristics_until_end_of_turn");
        assert!(dispatch_w8_bulk_sing_22(6, "apply_source_characteristics_until_end_of_turn", &n35).expect("dispatch").is_some());
        let n36 = json!({
            "controller": "$target.0",
            "exclude_source": "$source.zone_object",
            "op": "give_control_set",
            "schema_version": 1,
            "scope": "other_controlled_permanents",
            "source": "$source"
        });
        let s36 = parse_give_control_set_spec(6, &n36).expect("give_control_set");
        assert_eq!(s36.op, "give_control_set");
        assert!(dispatch_w8_bulk_sing_22(6, "give_control_set", &n36).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_37_to_45_and_dispatch() {
        let n37 = json!({
            "look_count": 4,
            "op": "fixed_library_selection",
            "player": "$controller",
            "schema_version": 34
        });
        let s37 = parse_fixed_library_selection_spec(6, &n37).expect("fixed_library_selection");
        assert_eq!(s37.op, "fixed_library_selection");
        assert!(dispatch_w8_bulk_sing_22(6, "fixed_library_selection", &n37).expect("dispatch").is_some());
        let n38 = json!({
            "left": "$target.0",
            "op": "exchange_permanent_control",
            "right": "$target.1",
            "schema_version": 1,
            "scope": "land"
        });
        let s38 = parse_exchange_permanent_control_spec(6, &n38).expect("exchange_permanent_control");
        assert_eq!(s38.op, "exchange_permanent_control");
        assert!(dispatch_w8_bulk_sing_22(6, "exchange_permanent_control", &n38).expect("dispatch").is_some());
        let n39 = json!({
            "characteristics": {
                "colors": [
                    "U"
                ],
                "keywords": [
                    "Flying"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Faerie Dragon"
            },
            "controller": "$controller",
            "name": "Faerie Dragon Token",
            "op": "create_token",
            "quantity": 1
        });
        let s39 = parse_create_token_spec(6, &n39).expect("create_token");
        assert_eq!(s39.op, "create_token");
        assert!(dispatch_w8_bulk_sing_22(6, "create_token", &n39).expect("dispatch").is_some());
        let n40 = json!({
            "event": "combat.declaration",
            "fragment": {
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": true,
                    "condition": {
                        "kind": "player_state",
                        "player": "defending_player",
                        "state": "monarch"
                    },
                    "count": 0,
                    "declarations": [
                        "block"
                    ],
                    "includes_planeswalkers": false,
                    "matching": {
                        "additional_stats": [],
                        "colors_any": [],
                        "colors_none": [],
                        "enchanted": null,
                        "goaded": null,
                        "has_any_counter": null,
                        "keywords_any": [],
                        "keywords_none": [],
                        "stat": null,
                        "subtypes_any": [],
                        "subtypes_none": [],
                        "supertypes_any": [],
                        "supertypes_none": [],
                        "tapped": null,
                        "token": null,
                        "types_any": [],
                        "types_none": []
                    },
                    "mode": "prohibit",
                    "opposing": {
                        "additional_stats": [],
                        "colors_any": [],
                        "colors_none": [],
                        "enchanted": null,
                        "goaded": null,
                        "has_any_counter": null,
                        "keywords_any": [],
                        "keywords_none": [],
                        "stat": null,
                        "subtypes_any": [],
                        "subtypes_none": [],
                        "supertypes_any": [],
                        "supertypes_none": [],
                        "tapped": null,
                        "token": null,
                        "types_any": [],
                        "types_none": []
                    },
                    "option_relation": null,
                    "scope": "source_option",
                    "subject": {
                        "additional_stats": [],
                        "colors_any": [],
                        "colors_none": [],
                        "enchanted": null,
                        "goaded": null,
                        "has_any_counter": null,
                        "keywords_any": [],
                        "keywords_none": [],
                        "stat": null,
                        "subtypes_any": [],
                        "subtypes_none": [],
                        "supertypes_any": [],
                        "supertypes_none": [],
                        "tapped": null,
                        "token": null,
                        "types_any": [],
                        "types_none": []
                    },
                    "template_id": "intrinsic-monarch-controller-evasion-v1"
                }
            },
            "handler_id": "ability.static.declaration-restriction.v1",
            "schema_version": 1
        });
        let s40 = parse_ability_static_declaration_restriction_v1_spec(6, &n40).expect("ability.static.declaration-restriction.v1");
        assert_eq!(s40.handler_id, "ability.static.declaration-restriction.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "ability.static.declaration-restriction.v1", &n40).expect("dispatch").is_some());
        let n41 = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "b3d99ea0-d61f-4394-8913-b4057c38ff3e:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{1}{W}, {T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Search your library for an Equipment card, put it onto the battlefield, attach it to a creature you control, then shuffle.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 1,
                    "R": 0,
                    "U": 0,
                    "W": 1
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{1}{W}, {T}: Search your library for an Equipment card, put it onto the battlefield, attach it to a creature you control, then shuffle.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        let s41 = parse_activation_catalog_pinned_v1_41_spec(6, &n41).expect("activation.catalog.pinned.v1");
        assert_eq!(s41.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#41", &n41).expect("dispatch").is_some());
        let n42 = json!({
            "amount": 2,
            "entry_damage_dinosaur_source_power": 1,
            "op": "damage",
            "source": "$source",
            "target": "$event.entry_object"
        });
        let s42 = parse_damage_42_spec(6, &n42).expect("damage");
        assert_eq!(s42.op, "damage");
        assert!(dispatch_w8_bulk_sing_22(6, "damage#42", &n42).expect("dispatch").is_some());
        let n43 = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "b4031540-584b-4c8a-9e4e-d68ae5cdec5b:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{2}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Search your library for a Dragon permanent card and put it into your graveyard. If you do, Scion of the Ur-Dragon becomes a copy of that card until end of turn. Then shuffle.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 2,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{2}: Search your library for a Dragon permanent card and put it into your graveyard. If you do, Scion of the Ur-Dragon becomes a copy of that card until end of turn. Then shuffle.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                    "battlefield"
                ]
            },
            "event": "activate",
            "handler_id": "activation.catalog.pinned.v1",
            "schema_version": 1
        });
        let s43 = parse_activation_catalog_pinned_v1_43_spec(6, &n43).expect("activation.catalog.pinned.v1");
        assert_eq!(s43.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "activation.catalog.pinned.v1#43", &n43).expect("dispatch").is_some());
        let n44 = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "crew_toughness_contribution",
                "value": {
                    "saddle_mounts": false,
                    "schema_version": 1
                }
            },
            "handler_id": "ability.static.crew-toughness-contribution.v1",
            "schema_version": 1
        });
        let s44 = parse_ability_static_crew_toughness_contribution_v1_spec(6, &n44).expect("ability.static.crew-toughness-contribution.v1");
        assert_eq!(s44.handler_id, "ability.static.crew-toughness-contribution.v1");
        assert!(dispatch_w8_bulk_sing_22(6, "ability.static.crew-toughness-contribution.v1", &n44).expect("dispatch").is_some());
        let n45 = json!({
            "equipped_death_life_draw": 1,
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2
        });
        let s45 = parse_offer_optional_mana_payment_45_spec(6, &n45).expect("offer_optional_mana_payment");
        assert_eq!(s45.op, "offer_optional_mana_payment");
        assert!(dispatch_w8_bulk_sing_22(6, "offer_optional_mana_payment#45", &n45).expect("dispatch").is_some());
        assert!(dispatch_w8_bulk_sing_22(6, "__unregistered__", &json!({})).expect("unknown").is_none());
    }

}
