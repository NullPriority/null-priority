//! W8_HOOKLIST:
//! Additive Wave 8X-10 MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `8`..`f`,
//! sorted ascending by `oracle_id`, slice `[135:180]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_10_bulk_sing_20.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `ability.activated.mana.fixed-output.v1` (oracle `a3ed5d7f...`) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  2. `return_linked_exile_to_owner_hand` (oracle `a3f3a5b5...`) -> `ReturnLinkedExileToOwnerHandSpec`
//!  3. `choose_option` (oracle `a3fc6888...`) -> `ChooseOptionSpec`
//!  4. `schedule_self_death_next_upkeep_return` (oracle `a41e632f...`) -> `ScheduleSelfDeathNextUpkeepReturnSpec`
//!  5. `protection_from_everything_until_next_turn` (oracle `a46bfaf5...`) -> `ProtectionFromEverythingUntilNextTurnSpec`
//!  6. `foul_tongue_shriek_attacking_drain` (oracle `a4dc1fea...`) -> `FoulTongueShriekAttackingDrainSpec`
//!  7. `strata_scythe_imprint_etb` (oracle `a500b724...`) -> `StrataScytheImprintEtbSpec`
//!  8. `offer_optional_mana_payment` (oracle `a5350327...`) -> `OfferOptionalManaPaymentSpec`
//!  9. `search` (oracle `a54f0869...`) -> `SearchSpec`
//! 10. `ability.static.opponent-venture-limit.v1` (oracle `a5575201...`) -> `AbilityStaticOpponentVentureLimitV1Spec`
//! 11. `exchange_text_boxes_duration` (oracle `a55ef412...`) -> `ExchangeTextBoxesDurationSpec`
//! 12. `exile_public_graveyard_card` (oracle `a5a024a5...`) -> `ExilePublicGraveyardCardSpec`
//! 13. `gain_control` (oracle `a5ae75de...`) -> `GainControlSpec`
//! 14. `trench_gorger_etb_land_exile` (oracle `a5e37c6e...`) -> `TrenchGorgerEtbLandExileSpec`
//! 15. `linked_exile_return` (oracle `a628186d...`) -> `LinkedExileReturnSpec`
//! 16. `create_token` (oracle `a66f8b44...`) -> `CreateTokenSpec`
//! 17. `offer_optional_effect` (oracle `a6a7af21...`) -> `OfferOptionalEffectSpec`
//! 18. `linked_exile_return` (oracle `a6a7bf77...`) -> `LinkedExileReturn18Spec`
//! 19. `schedule_fixed_object_action` (oracle `a7243d25...`) -> `ScheduleFixedObjectActionSpec`
//! 20. `place_counters_on_targets` (oracle `a729a684...`) -> `PlaceCountersOnTargetsSpec`
//! 21. `create_token` (oracle `a7ac5d98...`) -> `CreateToken21Spec`
//! 22. `discard_whole_hands` (oracle `a7c6f07c...`) -> `DiscardWholeHandsSpec`
//! 23. `exile_permanent_targets` (oracle `a7c8d026...`) -> `ExilePermanentTargetsSpec`
//! 24. `ability.activated.mana.fixed-output.v1` (oracle `a825bdea...`) -> `AbilityActivatedManaFixedOutputV124Spec`
//! 25. `lithomancers_focus_pump_colorless_shield` (oracle `a8a27a87...`) -> `LithomancersFocusPumpColorlessShieldSpec`
//! 26. `schedule_fixed_object_action` (oracle `a8af4d61...`) -> `ScheduleFixedObjectAction26Spec`
//! 27. `place_counters_on_targets` (oracle `a8e55287...`) -> `PlaceCountersOnTargets27Spec`
//! 28. `replacement.zone.dynamic-self-entry-counter.v1` (oracle `a95309ac...`) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//! 29. `reanimate` (oracle `a9c1fa95...`) -> `ReanimateSpec`
//! 30. `lose_life` (oracle `aa2da79c...`) -> `LoseLifeSpec`
//! 31. `mixed_target_life_discard_damage_counters` (oracle `aa481983...`) -> `MixedTargetLifeDiscardDamageCountersSpec`
//! 32. `combat_damage_remove_time_counters` (oracle `aa7d3e99...`) -> `CombatDamageRemoveTimeCountersSpec`
//! 33. `optional_entry_tap_proliferate` (oracle `aa9bde06...`) -> `OptionalEntryTapProliferateSpec`
//! 34. `create_token` (oracle `aaafcd69...`) -> `CreateToken34Spec`
//! 35. `resolve_stack_counter_followup` (oracle `ab1cc360...`) -> `ResolveStackCounterFollowupSpec`
//! 36. `move_if_in_zone` (oracle `ab74c6b1...`) -> `MoveIfInZoneSpec`
//! 37. `choose_cards_apnap` (oracle `ab94d8f7...`) -> `ChooseCardsApnapSpec`
//! 38. `draw` (oracle `aba04455...`) -> `DrawSpec`
//! 39. `cast_gy_free_spell_exile` (oracle `aba60536...`) -> `CastGyFreeSpellExileSpec`
//! 40. `choose_cards_apnap` (oracle `abb9a164...`) -> `ChooseCardsApnap40Spec`
//! 41. `ability.activated.mana.fixed-output.v1` (oracle `abc04775...`) -> `AbilityActivatedManaFixedOutputV141Spec`
//! 42. `choose_paid_creature_untap` (oracle `ac1d7dfe...`) -> `ChoosePaidCreatureUntapSpec`
//! 43. `rule.spell.demonstrate.battlefield-grant.v1` (oracle `ac230b68...`) -> `RuleSpellDemonstrateBattlefieldGrantV1Spec`
//! 44. `bounce` (oracle `ac8cf699...`) -> `BounceSpec`
//! 45. `ability.activated.mana.fixed-output.v1` (oracle `acc9c16a...`) -> `AbilityActivatedManaFixedOutputV145Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_20;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "ability.activated.mana.fixed-output.v1#01" => super::w8_bulk_sing_20::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "return_linked_exile_to_owner_hand" => super::w8_bulk_sing_20::parse_return_linked_exile_to_owner_hand_spec(ctx.schema_version, node)
//!      - "choose_option" => super::w8_bulk_sing_20::parse_choose_option_spec(ctx.schema_version, node)
//!      - "schedule_self_death_next_upkeep_return" => super::w8_bulk_sing_20::parse_schedule_self_death_next_upkeep_return_spec(ctx.schema_version, node)
//!      - "protection_from_everything_until_next_turn" => super::w8_bulk_sing_20::parse_protection_from_everything_until_next_turn_spec(ctx.schema_version, node)
//!      - "foul_tongue_shriek_attacking_drain" => super::w8_bulk_sing_20::parse_foul_tongue_shriek_attacking_drain_spec(ctx.schema_version, node)
//!      - "strata_scythe_imprint_etb" => super::w8_bulk_sing_20::parse_strata_scythe_imprint_etb_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_sing_20::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_sing_20::parse_search_spec(ctx.schema_version, node)
//!      - "ability.static.opponent-venture-limit.v1" => super::w8_bulk_sing_20::parse_ability_static_opponent_venture_limit_v1_spec(ctx.schema_version, node)
//!      - "exchange_text_boxes_duration" => super::w8_bulk_sing_20::parse_exchange_text_boxes_duration_spec(ctx.schema_version, node)
//!      - "exile_public_graveyard_card" => super::w8_bulk_sing_20::parse_exile_public_graveyard_card_spec(ctx.schema_version, node)
//!      - "gain_control" => super::w8_bulk_sing_20::parse_gain_control_spec(ctx.schema_version, node)
//!      - "trench_gorger_etb_land_exile" => super::w8_bulk_sing_20::parse_trench_gorger_etb_land_exile_spec(ctx.schema_version, node)
//!      - "linked_exile_return#15" => super::w8_bulk_sing_20::parse_linked_exile_return_spec(ctx.schema_version, node)
//!      - "create_token#16" => super::w8_bulk_sing_20::parse_create_token_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_sing_20::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "linked_exile_return#18" => super::w8_bulk_sing_20::parse_linked_exile_return_18_spec(ctx.schema_version, node)
//!      - "schedule_fixed_object_action#19" => super::w8_bulk_sing_20::parse_schedule_fixed_object_action_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets#20" => super::w8_bulk_sing_20::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "create_token#21" => super::w8_bulk_sing_20::parse_create_token_21_spec(ctx.schema_version, node)
//!      - "discard_whole_hands" => super::w8_bulk_sing_20::parse_discard_whole_hands_spec(ctx.schema_version, node)
//!      - "exile_permanent_targets" => super::w8_bulk_sing_20::parse_exile_permanent_targets_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#24" => super::w8_bulk_sing_20::parse_ability_activated_mana_fixed_output_v1_24_spec(ctx.schema_version, node)
//!      - "lithomancers_focus_pump_colorless_shield" => super::w8_bulk_sing_20::parse_lithomancers_focus_pump_colorless_shield_spec(ctx.schema_version, node)
//!      - "schedule_fixed_object_action#26" => super::w8_bulk_sing_20::parse_schedule_fixed_object_action_26_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets#27" => super::w8_bulk_sing_20::parse_place_counters_on_targets_27_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_sing_20::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "reanimate" => super::w8_bulk_sing_20::parse_reanimate_spec(ctx.schema_version, node)
//!      - "lose_life" => super::w8_bulk_sing_20::parse_lose_life_spec(ctx.schema_version, node)
//!      - "mixed_target_life_discard_damage_counters" => super::w8_bulk_sing_20::parse_mixed_target_life_discard_damage_counters_spec(ctx.schema_version, node)
//!      - "combat_damage_remove_time_counters" => super::w8_bulk_sing_20::parse_combat_damage_remove_time_counters_spec(ctx.schema_version, node)
//!      - "optional_entry_tap_proliferate" => super::w8_bulk_sing_20::parse_optional_entry_tap_proliferate_spec(ctx.schema_version, node)
//!      - "create_token#34" => super::w8_bulk_sing_20::parse_create_token_34_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup" => super::w8_bulk_sing_20::parse_resolve_stack_counter_followup_spec(ctx.schema_version, node)
//!      - "move_if_in_zone" => super::w8_bulk_sing_20::parse_move_if_in_zone_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap#37" => super::w8_bulk_sing_20::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_sing_20::parse_draw_spec(ctx.schema_version, node)
//!      - "cast_gy_free_spell_exile" => super::w8_bulk_sing_20::parse_cast_gy_free_spell_exile_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap#40" => super::w8_bulk_sing_20::parse_choose_cards_apnap_40_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#41" => super::w8_bulk_sing_20::parse_ability_activated_mana_fixed_output_v1_41_spec(ctx.schema_version, node)
//!      - "choose_paid_creature_untap" => super::w8_bulk_sing_20::parse_choose_paid_creature_untap_spec(ctx.schema_version, node)
//!      - "rule.spell.demonstrate.battlefield-grant.v1" => super::w8_bulk_sing_20::parse_rule_spell_demonstrate_battlefield_grant_v1_spec(ctx.schema_version, node)
//!      - "bounce" => super::w8_bulk_sing_20::parse_bounce_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#45" => super::w8_bulk_sing_20::parse_ability_activated_mana_fixed_output_v1_45_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_20_SCHEMA_VERSION: u16 = 6;

const K01_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K02_RETURN_LINKED_EXILE_TO_OWNER_HAND_KEYS: &[&str] = &["ability_pair", "attack_return_linked_exile_version", "card_types_any", "op"];
const K03_CHOOSE_OPTION_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K04_SCHEDULE_SELF_DEATH_NEXT_UPKEEP_RETURN_KEYS: &[&str] = &["op", "player", "self_death_next_upkeep_return"];
const K05_PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEYS: &[&str] = &["op", "player", "schema_version", "source"];
const K06_FOUL_TONGUE_SHRIEK_ATTACKING_DRAIN_KEYS: &[&str] = &["op", "player", "version"];
const K07_STRATA_SCYTHE_IMPRINT_ETB_KEYS: &[&str] = &["op", "strata_scythe_version"];
const K08_OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["op", "payment", "player", "schema_version"];
const K09_SEARCH_KEYS: &[&str] = &["count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K10_ABILITY_STATIC_OPPONENT_VENTURE_LIMIT_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K11_EXCHANGE_TEXT_BOXES_DURATION_KEYS: &[&str] = &["duration", "left", "mode", "op", "right", "schema_version"];
const K12_EXILE_PUBLIC_GRAVEYARD_CARD_KEYS: &[&str] = &["card", "op"];
const K13_GAIN_CONTROL_KEYS: &[&str] = &["card", "controller", "duration", "op", "source"];
const K14_TRENCH_GORGER_ETB_LAND_EXILE_KEYS: &[&str] = &["op", "player"];
const K15_LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K16_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K17_OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "optional_latest_cast_exile_version", "player"];
const K18_LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K19_SCHEDULE_FIXED_OBJECT_ACTION_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K20_PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const K21_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K22_DISCARD_WHOLE_HANDS_KEYS: &[&str] = &["actor", "op", "players"];
const K23_EXILE_PERMANENT_TARGETS_KEYS: &[&str] = &["cards", "maximum_targets", "op", "target_roles"];
const K24_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K25_LITHOMANCERS_FOCUS_PUMP_COLORLESS_SHIELD_KEYS: &[&str] = &["op", "player", "version"];
const K26_SCHEDULE_FIXED_OBJECT_ACTION_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K27_PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const K28_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "requires_complete_card_program", "rule_id", "schema_version"];
const K29_REANIMATE_KEYS: &[&str] = &["card", "controller", "keyword_counter_choice", "op", "schema_version", "source", "tapped"];
const K30_LOSE_LIFE_KEYS: &[&str] = &["amount", "cast_fact", "half_life_kicked_gain", "op", "player"];
const K31_MIXED_TARGET_LIFE_DISCARD_DAMAGE_COUNTERS_KEYS: &[&str] = &["op", "player", "schema_version", "source"];
const K32_COMBAT_DAMAGE_REMOVE_TIME_COUNTERS_KEYS: &[&str] = &["amount", "op", "schema_version", "source"];
const K33_OPTIONAL_ENTRY_TAP_PROLIFERATE_KEYS: &[&str] = &["card", "incarnation", "op", "player", "version"];
const K34_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K35_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K36_MOVE_IF_IN_ZONE_KEYS: &[&str] = &["kinetic_ooze_etb_version", "op"];
const K37_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "controller_sacrifice_toughness_life", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K38_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K39_CAST_GY_FREE_SPELL_EXILE_KEYS: &[&str] = &["card", "exile_on_graveyard", "gy_free_spell_cast_exile", "gy_free_spell_cast_exile_version", "op", "player"];
const K40_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K41_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K42_CHOOSE_PAID_CREATURE_UNTAP_KEYS: &[&str] = &["excluded_keyword", "generic_per_creature", "op", "player", "schema_version"];
const K43_RULE_SPELL_DEMONSTRATE_BATTLEFIELD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const K44_BOUNCE_KEYS: &[&str] = &["card", "op", "source_return_plains_search"];
const K45_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnLinkedExileToOwnerHandSpec {
    pub ability_pair: String,
    pub attack_return_linked_exile_version: i64,
    pub card_types_any: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub options: Value,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleSelfDeathNextUpkeepReturnSpec {
    pub op: String,
    pub player: String,
    pub self_death_next_upkeep_return: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectionFromEverythingUntilNextTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FoulTongueShriekAttackingDrainSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StrataScytheImprintEtbSpec {
    pub op: String,
    pub strata_scythe_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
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
pub struct AbilityStaticOpponentVentureLimitV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeTextBoxesDurationSpec {
    pub duration: String,
    pub left: String,
    pub mode: String,
    pub op: String,
    pub right: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GainControlSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TrenchGorgerEtbLandExileSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub optional_latest_cast_exile_version: i64,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturn18Spec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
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
pub struct PlaceCountersOnTargetsSpec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken21Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardWholeHandsSpec {
    pub actor: String,
    pub op: String,
    pub players: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub target_roles: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LithomancersFocusPumpColorlessShieldSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectAction26Spec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargets27Spec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub source: String,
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
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub keyword_counter_choice: Value,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: Value,
    pub cast_fact: String,
    pub half_life_kicked_gain: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MixedTargetLifeDiscardDamageCountersSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageRemoveTimeCountersSpec {
    pub amount: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalEntryTapProliferateSpec {
    pub card: String,
    pub incarnation: String,
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken34Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveIfInZoneSpec {
    pub kinetic_ooze_etb_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub controller_sacrifice_toughness_life: Value,
    pub count: i64,
    pub op: String,
    pub players: Value,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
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
pub struct CastGyFreeSpellExileSpec {
    pub card: Value,
    pub exile_on_graveyard: bool,
    pub gy_free_spell_cast_exile: Value,
    pub gy_free_spell_cast_exile_version: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap40Spec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: String,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV141Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoosePaidCreatureUntapSpec {
    pub excluded_keyword: String,
    pub generic_per_creature: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellDemonstrateBattlefieldGrantV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
    pub source_return_plains_search: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV145Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K01_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_return_linked_exile_to_owner_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnLinkedExileToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for return_linked_exile_to_owner_hand",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for return_linked_exile_to_owner_hand")
    })?;
    if !has_exact_keys(map, K02_RETURN_LINKED_EXILE_TO_OWNER_HAND_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for return_linked_exile_to_owner_hand",
        ));
    }
    let spec: ReturnLinkedExileToOwnerHandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid return_linked_exile_to_owner_hand spec: {err}"))
    })?;
    if spec.op != "return_linked_exile_to_owner_hand" {
        return Err(LoweringError::native(
            format!("unexpected op for return_linked_exile_to_owner_hand: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_option_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_option",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_option")
    })?;
    if !has_exact_keys(map, K03_CHOOSE_OPTION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_option",
        ));
    }
    let spec: ChooseOptionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_option spec: {err}"))
    })?;
    if spec.op != "choose_option" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_option: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_schedule_self_death_next_upkeep_return_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleSelfDeathNextUpkeepReturnSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for schedule_self_death_next_upkeep_return",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for schedule_self_death_next_upkeep_return")
    })?;
    if !has_exact_keys(map, K04_SCHEDULE_SELF_DEATH_NEXT_UPKEEP_RETURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for schedule_self_death_next_upkeep_return",
        ));
    }
    let spec: ScheduleSelfDeathNextUpkeepReturnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid schedule_self_death_next_upkeep_return spec: {err}"))
    })?;
    if spec.op != "schedule_self_death_next_upkeep_return" {
        return Err(LoweringError::native(
            format!("unexpected op for schedule_self_death_next_upkeep_return: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_protection_from_everything_until_next_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ProtectionFromEverythingUntilNextTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for protection_from_everything_until_next_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for protection_from_everything_until_next_turn")
    })?;
    if !has_exact_keys(map, K05_PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for protection_from_everything_until_next_turn",
        ));
    }
    let spec: ProtectionFromEverythingUntilNextTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid protection_from_everything_until_next_turn spec: {err}"))
    })?;
    if spec.op != "protection_from_everything_until_next_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for protection_from_everything_until_next_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_foul_tongue_shriek_attacking_drain_spec(schema_version: u16, node: &Value) -> LoweringResult<FoulTongueShriekAttackingDrainSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for foul_tongue_shriek_attacking_drain",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for foul_tongue_shriek_attacking_drain")
    })?;
    if !has_exact_keys(map, K06_FOUL_TONGUE_SHRIEK_ATTACKING_DRAIN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for foul_tongue_shriek_attacking_drain",
        ));
    }
    let spec: FoulTongueShriekAttackingDrainSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid foul_tongue_shriek_attacking_drain spec: {err}"))
    })?;
    if spec.op != "foul_tongue_shriek_attacking_drain" {
        return Err(LoweringError::native(
            format!("unexpected op for foul_tongue_shriek_attacking_drain: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_strata_scythe_imprint_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<StrataScytheImprintEtbSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for strata_scythe_imprint_etb",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for strata_scythe_imprint_etb")
    })?;
    if !has_exact_keys(map, K07_STRATA_SCYTHE_IMPRINT_ETB_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for strata_scythe_imprint_etb",
        ));
    }
    let spec: StrataScytheImprintEtbSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid strata_scythe_imprint_etb spec: {err}"))
    })?;
    if spec.op != "strata_scythe_imprint_etb" {
        return Err(LoweringError::native(
            format!("unexpected op for strata_scythe_imprint_etb: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for offer_optional_mana_payment",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_mana_payment")
    })?;
    if !has_exact_keys(map, K08_OFFER_OPTIONAL_MANA_PAYMENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for offer_optional_mana_payment",
        ));
    }
    let spec: OfferOptionalManaPaymentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_mana_payment spec: {err}"))
    })?;
    if spec.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(
            format!("unexpected op for offer_optional_mana_payment: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for search",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for search")
    })?;
    if !has_exact_keys(map, K09_SEARCH_KEYS) {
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

pub fn parse_ability_static_opponent_venture_limit_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticOpponentVentureLimitV1Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.opponent-venture-limit.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.opponent-venture-limit.v1")
    })?;
    if !has_exact_keys(map, K10_ABILITY_STATIC_OPPONENT_VENTURE_LIMIT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.opponent-venture-limit.v1",
        ));
    }
    let spec: AbilityStaticOpponentVentureLimitV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.opponent-venture-limit.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.opponent-venture-limit.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.static.opponent-venture-limit.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_exchange_text_boxes_duration_spec(schema_version: u16, node: &Value) -> LoweringResult<ExchangeTextBoxesDurationSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exchange_text_boxes_duration",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exchange_text_boxes_duration")
    })?;
    if !has_exact_keys(map, K11_EXCHANGE_TEXT_BOXES_DURATION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exchange_text_boxes_duration",
        ));
    }
    let spec: ExchangeTextBoxesDurationSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exchange_text_boxes_duration spec: {err}"))
    })?;
    if spec.op != "exchange_text_boxes_duration" {
        return Err(LoweringError::native(
            format!("unexpected op for exchange_text_boxes_duration: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_exile_public_graveyard_card_spec(schema_version: u16, node: &Value) -> LoweringResult<ExilePublicGraveyardCardSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile_public_graveyard_card",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_public_graveyard_card")
    })?;
    if !has_exact_keys(map, K12_EXILE_PUBLIC_GRAVEYARD_CARD_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile_public_graveyard_card",
        ));
    }
    let spec: ExilePublicGraveyardCardSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_public_graveyard_card spec: {err}"))
    })?;
    if spec.op != "exile_public_graveyard_card" {
        return Err(LoweringError::native(
            format!("unexpected op for exile_public_graveyard_card: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_gain_control_spec(schema_version: u16, node: &Value) -> LoweringResult<GainControlSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for gain_control",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for gain_control")
    })?;
    if !has_exact_keys(map, K13_GAIN_CONTROL_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for gain_control",
        ));
    }
    let spec: GainControlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid gain_control spec: {err}"))
    })?;
    if spec.op != "gain_control" {
        return Err(LoweringError::native(
            format!("unexpected op for gain_control: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_trench_gorger_etb_land_exile_spec(schema_version: u16, node: &Value) -> LoweringResult<TrenchGorgerEtbLandExileSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for trench_gorger_etb_land_exile",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for trench_gorger_etb_land_exile")
    })?;
    if !has_exact_keys(map, K14_TRENCH_GORGER_ETB_LAND_EXILE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for trench_gorger_etb_land_exile",
        ));
    }
    let spec: TrenchGorgerEtbLandExileSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid trench_gorger_etb_land_exile spec: {err}"))
    })?;
    if spec.op != "trench_gorger_etb_land_exile" {
        return Err(LoweringError::native(
            format!("unexpected op for trench_gorger_etb_land_exile: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked_exile_return",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_exile_return")
    })?;
    if !has_exact_keys(map, K15_LINKED_EXILE_RETURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked_exile_return",
        ));
    }
    let spec: LinkedExileReturnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_exile_return spec: {err}"))
    })?;
    if spec.op != "linked_exile_return" {
        return Err(LoweringError::native(
            format!("unexpected op for linked_exile_return: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K16_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for offer_optional_effect",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_effect")
    })?;
    if !has_exact_keys(map, K17_OFFER_OPTIONAL_EFFECT_KEYS) {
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

pub fn parse_linked_exile_return_18_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturn18Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked_exile_return",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_exile_return")
    })?;
    if !has_exact_keys(map, K18_LINKED_EXILE_RETURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked_exile_return",
        ));
    }
    let spec: LinkedExileReturn18Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_exile_return spec: {err}"))
    })?;
    if spec.op != "linked_exile_return" {
        return Err(LoweringError::native(
            format!("unexpected op for linked_exile_return: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_schedule_fixed_object_action_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for schedule_fixed_object_action",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for schedule_fixed_object_action")
    })?;
    if !has_exact_keys(map, K19_SCHEDULE_FIXED_OBJECT_ACTION_KEYS) {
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

pub fn parse_place_counters_on_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters_on_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters_on_targets")
    })?;
    if !has_exact_keys(map, K20_PLACE_COUNTERS_ON_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters_on_targets",
        ));
    }
    let spec: PlaceCountersOnTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters_on_targets spec: {err}"))
    })?;
    if spec.op != "place_counters_on_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters_on_targets: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_21_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken21Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K21_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateToken21Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_discard_whole_hands_spec(schema_version: u16, node: &Value) -> LoweringResult<DiscardWholeHandsSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for discard_whole_hands",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for discard_whole_hands")
    })?;
    if !has_exact_keys(map, K22_DISCARD_WHOLE_HANDS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for discard_whole_hands",
        ));
    }
    let spec: DiscardWholeHandsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid discard_whole_hands spec: {err}"))
    })?;
    if spec.op != "discard_whole_hands" {
        return Err(LoweringError::native(
            format!("unexpected op for discard_whole_hands: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_exile_permanent_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<ExilePermanentTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile_permanent_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_permanent_targets")
    })?;
    if !has_exact_keys(map, K23_EXILE_PERMANENT_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile_permanent_targets",
        ));
    }
    let spec: ExilePermanentTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_permanent_targets spec: {err}"))
    })?;
    if spec.op != "exile_permanent_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for exile_permanent_targets: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_24_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV124Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K24_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV124Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_lithomancers_focus_pump_colorless_shield_spec(schema_version: u16, node: &Value) -> LoweringResult<LithomancersFocusPumpColorlessShieldSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for lithomancers_focus_pump_colorless_shield",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for lithomancers_focus_pump_colorless_shield")
    })?;
    if !has_exact_keys(map, K25_LITHOMANCERS_FOCUS_PUMP_COLORLESS_SHIELD_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for lithomancers_focus_pump_colorless_shield",
        ));
    }
    let spec: LithomancersFocusPumpColorlessShieldSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid lithomancers_focus_pump_colorless_shield spec: {err}"))
    })?;
    if spec.op != "lithomancers_focus_pump_colorless_shield" {
        return Err(LoweringError::native(
            format!("unexpected op for lithomancers_focus_pump_colorless_shield: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_schedule_fixed_object_action_26_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleFixedObjectAction26Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for schedule_fixed_object_action",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for schedule_fixed_object_action")
    })?;
    if !has_exact_keys(map, K26_SCHEDULE_FIXED_OBJECT_ACTION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for schedule_fixed_object_action",
        ));
    }
    let spec: ScheduleFixedObjectAction26Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid schedule_fixed_object_action spec: {err}"))
    })?;
    if spec.op != "schedule_fixed_object_action" {
        return Err(LoweringError::native(
            format!("unexpected op for schedule_fixed_object_action: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_on_targets_27_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersOnTargets27Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters_on_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters_on_targets")
    })?;
    if !has_exact_keys(map, K27_PLACE_COUNTERS_ON_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters_on_targets",
        ));
    }
    let spec: PlaceCountersOnTargets27Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters_on_targets spec: {err}"))
    })?;
    if spec.op != "place_counters_on_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters_on_targets: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for replacement.zone.dynamic-self-entry-counter.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for replacement.zone.dynamic-self-entry-counter.v1")
    })?;
    if !has_exact_keys(map, K28_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for replacement.zone.dynamic-self-entry-counter.v1",
        ));
    }
    let spec: ReplacementZoneDynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid replacement.zone.dynamic-self-entry-counter.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for replacement.zone.dynamic-self-entry-counter.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for reanimate",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for reanimate")
    })?;
    if !has_exact_keys(map, K29_REANIMATE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for reanimate",
        ));
    }
    let spec: ReanimateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid reanimate spec: {err}"))
    })?;
    if spec.op != "reanimate" {
        return Err(LoweringError::native(
            format!("unexpected op for reanimate: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_lose_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for lose_life",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for lose_life")
    })?;
    if !has_exact_keys(map, K30_LOSE_LIFE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for lose_life",
        ));
    }
    let spec: LoseLifeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid lose_life spec: {err}"))
    })?;
    if spec.op != "lose_life" {
        return Err(LoweringError::native(
            format!("unexpected op for lose_life: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_mixed_target_life_discard_damage_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<MixedTargetLifeDiscardDamageCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for mixed_target_life_discard_damage_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for mixed_target_life_discard_damage_counters")
    })?;
    if !has_exact_keys(map, K31_MIXED_TARGET_LIFE_DISCARD_DAMAGE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for mixed_target_life_discard_damage_counters",
        ));
    }
    let spec: MixedTargetLifeDiscardDamageCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid mixed_target_life_discard_damage_counters spec: {err}"))
    })?;
    if spec.op != "mixed_target_life_discard_damage_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for mixed_target_life_discard_damage_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_combat_damage_remove_time_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<CombatDamageRemoveTimeCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for combat_damage_remove_time_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for combat_damage_remove_time_counters")
    })?;
    if !has_exact_keys(map, K32_COMBAT_DAMAGE_REMOVE_TIME_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for combat_damage_remove_time_counters",
        ));
    }
    let spec: CombatDamageRemoveTimeCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid combat_damage_remove_time_counters spec: {err}"))
    })?;
    if spec.op != "combat_damage_remove_time_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for combat_damage_remove_time_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_optional_entry_tap_proliferate_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalEntryTapProliferateSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for optional_entry_tap_proliferate",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for optional_entry_tap_proliferate")
    })?;
    if !has_exact_keys(map, K33_OPTIONAL_ENTRY_TAP_PROLIFERATE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for optional_entry_tap_proliferate",
        ));
    }
    let spec: OptionalEntryTapProliferateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid optional_entry_tap_proliferate spec: {err}"))
    })?;
    if spec.op != "optional_entry_tap_proliferate" {
        return Err(LoweringError::native(
            format!("unexpected op for optional_entry_tap_proliferate: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_34_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken34Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K34_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateToken34Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_resolve_stack_counter_followup_spec(schema_version: u16, node: &Value) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for resolve_stack_counter_followup",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for resolve_stack_counter_followup")
    })?;
    if !has_exact_keys(map, K35_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for resolve_stack_counter_followup",
        ));
    }
    let spec: ResolveStackCounterFollowupSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid resolve_stack_counter_followup spec: {err}"))
    })?;
    if spec.op != "resolve_stack_counter_followup" {
        return Err(LoweringError::native(
            format!("unexpected op for resolve_stack_counter_followup: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_move_if_in_zone_spec(schema_version: u16, node: &Value) -> LoweringResult<MoveIfInZoneSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for move_if_in_zone",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for move_if_in_zone")
    })?;
    if !has_exact_keys(map, K36_MOVE_IF_IN_ZONE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for move_if_in_zone",
        ));
    }
    let spec: MoveIfInZoneSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid move_if_in_zone spec: {err}"))
    })?;
    if spec.op != "move_if_in_zone" {
        return Err(LoweringError::native(
            format!("unexpected op for move_if_in_zone: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_cards_apnap",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K37_CHOOSE_CARDS_APNAP_KEYS) {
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

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K38_DRAW_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw",
        ));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(
            format!("unexpected op for draw: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_cast_gy_free_spell_exile_spec(schema_version: u16, node: &Value) -> LoweringResult<CastGyFreeSpellExileSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for cast_gy_free_spell_exile",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for cast_gy_free_spell_exile")
    })?;
    if !has_exact_keys(map, K39_CAST_GY_FREE_SPELL_EXILE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for cast_gy_free_spell_exile",
        ));
    }
    let spec: CastGyFreeSpellExileSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid cast_gy_free_spell_exile spec: {err}"))
    })?;
    if spec.op != "cast_gy_free_spell_exile" {
        return Err(LoweringError::native(
            format!("unexpected op for cast_gy_free_spell_exile: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_40_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnap40Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_cards_apnap",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K40_CHOOSE_CARDS_APNAP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_cards_apnap",
        ));
    }
    let spec: ChooseCardsApnap40Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_cards_apnap spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_cards_apnap: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_41_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV141Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K41_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV141Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_paid_creature_untap_spec(schema_version: u16, node: &Value) -> LoweringResult<ChoosePaidCreatureUntapSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_paid_creature_untap",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_paid_creature_untap")
    })?;
    if !has_exact_keys(map, K42_CHOOSE_PAID_CREATURE_UNTAP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_paid_creature_untap",
        ));
    }
    let spec: ChoosePaidCreatureUntapSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_paid_creature_untap spec: {err}"))
    })?;
    if spec.op != "choose_paid_creature_untap" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_paid_creature_untap: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_rule_spell_demonstrate_battlefield_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RuleSpellDemonstrateBattlefieldGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for rule.spell.demonstrate.battlefield-grant.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for rule.spell.demonstrate.battlefield-grant.v1")
    })?;
    if !has_exact_keys(map, K43_RULE_SPELL_DEMONSTRATE_BATTLEFIELD_GRANT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for rule.spell.demonstrate.battlefield-grant.v1",
        ));
    }
    let spec: RuleSpellDemonstrateBattlefieldGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid rule.spell.demonstrate.battlefield-grant.v1 spec: {err}"))
    })?;
    if spec.handler_id != "rule.spell.demonstrate.battlefield-grant.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for rule.spell.demonstrate.battlefield-grant.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for bounce",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for bounce")
    })?;
    if !has_exact_keys(map, K44_BOUNCE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for bounce",
        ));
    }
    let spec: BounceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid bounce spec: {err}"))
    })?;
    if spec.op != "bounce" {
        return Err(LoweringError::native(
            format!("unexpected op for bounce: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_45_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV145Spec> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K45_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV145Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkSing20Spec {
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ReturnLinkedExileToOwnerHand(ReturnLinkedExileToOwnerHandSpec),
    ChooseOption(ChooseOptionSpec),
    ScheduleSelfDeathNextUpkeepReturn(ScheduleSelfDeathNextUpkeepReturnSpec),
    ProtectionFromEverythingUntilNextTurn(ProtectionFromEverythingUntilNextTurnSpec),
    FoulTongueShriekAttackingDrain(FoulTongueShriekAttackingDrainSpec),
    StrataScytheImprintEtb(StrataScytheImprintEtbSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    Search(SearchSpec),
    AbilityStaticOpponentVentureLimitV1(AbilityStaticOpponentVentureLimitV1Spec),
    ExchangeTextBoxesDuration(ExchangeTextBoxesDurationSpec),
    ExilePublicGraveyardCard(ExilePublicGraveyardCardSpec),
    GainControl(GainControlSpec),
    TrenchGorgerEtbLandExile(TrenchGorgerEtbLandExileSpec),
    LinkedExileReturn(LinkedExileReturnSpec),
    CreateToken(CreateTokenSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    LinkedExileReturn18(LinkedExileReturn18Spec),
    ScheduleFixedObjectAction(ScheduleFixedObjectActionSpec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    CreateToken21(CreateToken21Spec),
    DiscardWholeHands(DiscardWholeHandsSpec),
    ExilePermanentTargets(ExilePermanentTargetsSpec),
    AbilityActivatedManaFixedOutputV124(AbilityActivatedManaFixedOutputV124Spec),
    LithomancersFocusPumpColorlessShield(LithomancersFocusPumpColorlessShieldSpec),
    ScheduleFixedObjectAction26(ScheduleFixedObjectAction26Spec),
    PlaceCountersOnTargets27(PlaceCountersOnTargets27Spec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    Reanimate(ReanimateSpec),
    LoseLife(LoseLifeSpec),
    MixedTargetLifeDiscardDamageCounters(MixedTargetLifeDiscardDamageCountersSpec),
    CombatDamageRemoveTimeCounters(CombatDamageRemoveTimeCountersSpec),
    OptionalEntryTapProliferate(OptionalEntryTapProliferateSpec),
    CreateToken34(CreateToken34Spec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    MoveIfInZone(MoveIfInZoneSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    Draw(DrawSpec),
    CastGyFreeSpellExile(CastGyFreeSpellExileSpec),
    ChooseCardsApnap40(ChooseCardsApnap40Spec),
    AbilityActivatedManaFixedOutputV141(AbilityActivatedManaFixedOutputV141Spec),
    ChoosePaidCreatureUntap(ChoosePaidCreatureUntapSpec),
    RuleSpellDemonstrateBattlefieldGrantV1(RuleSpellDemonstrateBattlefieldGrantV1Spec),
    Bounce(BounceSpec),
    AbilityActivatedManaFixedOutputV145(AbilityActivatedManaFixedOutputV145Spec),
}

pub fn dispatch_w8_bulk_sing_20(
    schema_version: u16,
    key: &str,
    node: &Value,
) -> LoweringResult<Option<W8BulkSing20Spec>> {
    if schema_version < MIN_W8_BULK_SING_20_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for w8_bulk_sing_20 dispatch",
        ));
    }
    let parsed = match key {
        "ability.activated.mana.fixed-output.v1#01" => W8BulkSing20Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?),
        "return_linked_exile_to_owner_hand" => W8BulkSing20Spec::ReturnLinkedExileToOwnerHand(parse_return_linked_exile_to_owner_hand_spec(schema_version, node)?),
        "choose_option" => W8BulkSing20Spec::ChooseOption(parse_choose_option_spec(schema_version, node)?),
        "schedule_self_death_next_upkeep_return" => W8BulkSing20Spec::ScheduleSelfDeathNextUpkeepReturn(parse_schedule_self_death_next_upkeep_return_spec(schema_version, node)?),
        "protection_from_everything_until_next_turn" => W8BulkSing20Spec::ProtectionFromEverythingUntilNextTurn(parse_protection_from_everything_until_next_turn_spec(schema_version, node)?),
        "foul_tongue_shriek_attacking_drain" => W8BulkSing20Spec::FoulTongueShriekAttackingDrain(parse_foul_tongue_shriek_attacking_drain_spec(schema_version, node)?),
        "strata_scythe_imprint_etb" => W8BulkSing20Spec::StrataScytheImprintEtb(parse_strata_scythe_imprint_etb_spec(schema_version, node)?),
        "offer_optional_mana_payment" => W8BulkSing20Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?),
        "search" => W8BulkSing20Spec::Search(parse_search_spec(schema_version, node)?),
        "ability.static.opponent-venture-limit.v1" => W8BulkSing20Spec::AbilityStaticOpponentVentureLimitV1(parse_ability_static_opponent_venture_limit_v1_spec(schema_version, node)?),
        "exchange_text_boxes_duration" => W8BulkSing20Spec::ExchangeTextBoxesDuration(parse_exchange_text_boxes_duration_spec(schema_version, node)?),
        "exile_public_graveyard_card" => W8BulkSing20Spec::ExilePublicGraveyardCard(parse_exile_public_graveyard_card_spec(schema_version, node)?),
        "gain_control" => W8BulkSing20Spec::GainControl(parse_gain_control_spec(schema_version, node)?),
        "trench_gorger_etb_land_exile" => W8BulkSing20Spec::TrenchGorgerEtbLandExile(parse_trench_gorger_etb_land_exile_spec(schema_version, node)?),
        "linked_exile_return#15" => W8BulkSing20Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, node)?),
        "create_token#16" => W8BulkSing20Spec::CreateToken(parse_create_token_spec(schema_version, node)?),
        "offer_optional_effect" => W8BulkSing20Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?),
        "linked_exile_return#18" => W8BulkSing20Spec::LinkedExileReturn18(parse_linked_exile_return_18_spec(schema_version, node)?),
        "schedule_fixed_object_action#19" => W8BulkSing20Spec::ScheduleFixedObjectAction(parse_schedule_fixed_object_action_spec(schema_version, node)?),
        "place_counters_on_targets#20" => W8BulkSing20Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, node)?),
        "create_token#21" => W8BulkSing20Spec::CreateToken21(parse_create_token_21_spec(schema_version, node)?),
        "discard_whole_hands" => W8BulkSing20Spec::DiscardWholeHands(parse_discard_whole_hands_spec(schema_version, node)?),
        "exile_permanent_targets" => W8BulkSing20Spec::ExilePermanentTargets(parse_exile_permanent_targets_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1#24" => W8BulkSing20Spec::AbilityActivatedManaFixedOutputV124(parse_ability_activated_mana_fixed_output_v1_24_spec(schema_version, node)?),
        "lithomancers_focus_pump_colorless_shield" => W8BulkSing20Spec::LithomancersFocusPumpColorlessShield(parse_lithomancers_focus_pump_colorless_shield_spec(schema_version, node)?),
        "schedule_fixed_object_action#26" => W8BulkSing20Spec::ScheduleFixedObjectAction26(parse_schedule_fixed_object_action_26_spec(schema_version, node)?),
        "place_counters_on_targets#27" => W8BulkSing20Spec::PlaceCountersOnTargets27(parse_place_counters_on_targets_27_spec(schema_version, node)?),
        "replacement.zone.dynamic-self-entry-counter.v1" => W8BulkSing20Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, node)?),
        "reanimate" => W8BulkSing20Spec::Reanimate(parse_reanimate_spec(schema_version, node)?),
        "lose_life" => W8BulkSing20Spec::LoseLife(parse_lose_life_spec(schema_version, node)?),
        "mixed_target_life_discard_damage_counters" => W8BulkSing20Spec::MixedTargetLifeDiscardDamageCounters(parse_mixed_target_life_discard_damage_counters_spec(schema_version, node)?),
        "combat_damage_remove_time_counters" => W8BulkSing20Spec::CombatDamageRemoveTimeCounters(parse_combat_damage_remove_time_counters_spec(schema_version, node)?),
        "optional_entry_tap_proliferate" => W8BulkSing20Spec::OptionalEntryTapProliferate(parse_optional_entry_tap_proliferate_spec(schema_version, node)?),
        "create_token#34" => W8BulkSing20Spec::CreateToken34(parse_create_token_34_spec(schema_version, node)?),
        "resolve_stack_counter_followup" => W8BulkSing20Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, node)?),
        "move_if_in_zone" => W8BulkSing20Spec::MoveIfInZone(parse_move_if_in_zone_spec(schema_version, node)?),
        "choose_cards_apnap#37" => W8BulkSing20Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, node)?),
        "draw" => W8BulkSing20Spec::Draw(parse_draw_spec(schema_version, node)?),
        "cast_gy_free_spell_exile" => W8BulkSing20Spec::CastGyFreeSpellExile(parse_cast_gy_free_spell_exile_spec(schema_version, node)?),
        "choose_cards_apnap#40" => W8BulkSing20Spec::ChooseCardsApnap40(parse_choose_cards_apnap_40_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1#41" => W8BulkSing20Spec::AbilityActivatedManaFixedOutputV141(parse_ability_activated_mana_fixed_output_v1_41_spec(schema_version, node)?),
        "choose_paid_creature_untap" => W8BulkSing20Spec::ChoosePaidCreatureUntap(parse_choose_paid_creature_untap_spec(schema_version, node)?),
        "rule.spell.demonstrate.battlefield-grant.v1" => W8BulkSing20Spec::RuleSpellDemonstrateBattlefieldGrantV1(parse_rule_spell_demonstrate_battlefield_grant_v1_spec(schema_version, node)?),
        "bounce" => W8BulkSing20Spec::Bounce(parse_bounce_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1#45" => W8BulkSing20Spec::AbilityActivatedManaFixedOutputV145(parse_ability_activated_mana_fixed_output_v1_45_spec(schema_version, node)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let n1 = json!({
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}",
                "effect_text": "Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.",
                "life_payment": 0,
                "line_index": 1,
                "mana_cost": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "modes": [
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 1
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|spell.subtypes_any=equipment,knight",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(5, &n1).is_err());
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(0, &n1).is_err());
        assert!(dispatch_w8_bulk_sing_20(5, "unknown", &n1).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let n = json!({
            "__unexpected_extra_key__": true,
            "ability_pair": "ability-exile:dd3121245e0245cd63d1eee3",
            "attack_return_linked_exile_version": 1,
            "card_types_any": [
                "instant",
                "sorcery"
            ],
            "op": "return_linked_exile_to_owner_hand"
        });
        assert!(parse_return_linked_exile_to_owner_hand_spec(6, &n).is_err());
    }

    #[test]
    fn rejects_missing_keys() {
        let n = json!({
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        assert!(parse_ability_activated_mana_fixed_output_v1_spec(6, &n).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_choose_option_spec(6, &json!(null)).is_err());
        assert!(parse_choose_option_spec(6, &json!([])).is_err());
        assert!(parse_choose_option_spec(6, &json!("bad")).is_err());
    }

    #[test]
    fn rejects_wrong_op_or_handler_tag() {
        let n = json!({
            "op": "__wrong_tag__",
            "player": "$controller",
            "self_death_next_upkeep_return": {
                "arrivals": "$context.death_battlefield_arrivals",
                "controller_policy": "owner",
                "destination": "battlefield",
                "optional": true,
                "schema_version": 1,
                "timing": "controller_next_upkeep"
            }
        });
        assert!(parse_schedule_self_death_next_upkeep_return_spec(6, &n).is_err());
    }

    #[test]
    fn parses_group_1_to_9() {
        let n1 = json!({
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}",
                "effect_text": "Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.",
                "life_payment": 0,
                "line_index": 1,
                "mana_cost": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "modes": [
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 1
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|spell.subtypes_any=equipment,knight",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        let s1 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n1).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s1.handler_id, "ability.activated.mana.fixed-output.v1");
        let n2 = json!({
            "ability_pair": "ability-exile:dd3121245e0245cd63d1eee3",
            "attack_return_linked_exile_version": 1,
            "card_types_any": [
                "instant",
                "sorcery"
            ],
            "op": "return_linked_exile_to_owner_hand"
        });
        let s2 = parse_return_linked_exile_to_owner_hand_spec(6, &n2).expect("return_linked_exile_to_owner_hand");
        assert_eq!(s2.op, "return_linked_exile_to_owner_hand");
        let n3 = json!({
            "op": "choose_option",
            "options": [
                {
                    "id": "W",
                    "label": "White"
                },
                {
                    "id": "U",
                    "label": "Blue"
                },
                {
                    "id": "B",
                    "label": "Black"
                },
                {
                    "id": "R",
                    "label": "Red"
                },
                {
                    "id": "G",
                    "label": "Green"
                }
            ],
            "player": "$controller",
            "prompt": "Choose a protection color.",
            "then_by_choice": {
                "B": [
                    {
                        "controlled_creature_protection_color": "B",
                        "keywords": [],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                        "toughness": 0
                    }
                ],
                "G": [
                    {
                        "controlled_creature_protection_color": "G",
                        "keywords": [],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                        "toughness": 0
                    }
                ],
                "R": [
                    {
                        "controlled_creature_protection_color": "R",
                        "keywords": [],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                        "toughness": 0
                    }
                ],
                "U": [
                    {
                        "controlled_creature_protection_color": "U",
                        "keywords": [],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                        "toughness": 0
                    }
                ],
                "W": [
                    {
                        "controlled_creature_protection_color": "W",
                        "keywords": [],
                        "op": "modify_all_matching_permanents_until_end_of_turn",
                        "power": 0,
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
                        "toughness": 0
                    }
                ]
            }
        });
        let s3 = parse_choose_option_spec(6, &n3).expect("choose_option");
        assert_eq!(s3.op, "choose_option");
        let n4 = json!({
            "op": "schedule_self_death_next_upkeep_return",
            "player": "$controller",
            "self_death_next_upkeep_return": {
                "arrivals": "$context.death_battlefield_arrivals",
                "controller_policy": "owner",
                "destination": "battlefield",
                "optional": true,
                "schema_version": 1,
                "timing": "controller_next_upkeep"
            }
        });
        let s4 = parse_schedule_self_death_next_upkeep_return_spec(6, &n4).expect("schedule_self_death_next_upkeep_return");
        assert_eq!(s4.op, "schedule_self_death_next_upkeep_return");
        let n5 = json!({
            "op": "protection_from_everything_until_next_turn",
            "player": "$controller",
            "schema_version": 4,
            "source": "$stack"
        });
        let s5 = parse_protection_from_everything_until_next_turn_spec(6, &n5).expect("protection_from_everything_until_next_turn");
        assert_eq!(s5.op, "protection_from_everything_until_next_turn");
        let n6 = json!({
            "op": "foul_tongue_shriek_attacking_drain",
            "player": "$controller",
            "version": 1
        });
        let s6 = parse_foul_tongue_shriek_attacking_drain_spec(6, &n6).expect("foul_tongue_shriek_attacking_drain");
        assert_eq!(s6.op, "foul_tongue_shriek_attacking_drain");
        let n7 = json!({
            "op": "strata_scythe_imprint_etb",
            "strata_scythe_version": 1
        });
        let s7 = parse_strata_scythe_imprint_etb_spec(6, &n7).expect("strata_scythe_imprint_etb");
        assert_eq!(s7.op, "strata_scythe_imprint_etb");
        let n8 = json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": "$context.amount",
                "kind": "life_gain_equal_life_draw"
            },
            "player": "$controller",
            "schema_version": 20
        });
        let s8 = parse_offer_optional_mana_payment_spec(6, &n8).expect("offer_optional_mana_payment");
        assert_eq!(s8.op, "offer_optional_mana_payment");
        let n9 = json!({
            "count": {
                "maximum": 1,
                "minimum": 1
            },
            "destination": "hand",
            "op": "search",
            "reveal": false,
            "schema_version": 20,
            "selector": {},
            "shuffle_after": false,
            "shuffle_before_placement": false,
            "zone": "library"
        });
        let s9 = parse_search_spec(6, &n9).expect("search");
        assert_eq!(s9.op, "search");
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "ability.static.opponent-venture-limit.v1",
            "schema_version": 1
        });
        let s10 = parse_ability_static_opponent_venture_limit_v1_spec(6, &n10).expect("ability.static.opponent-venture-limit.v1");
        assert_eq!(s10.handler_id, "ability.static.opponent-venture-limit.v1");
        let n11 = json!({
            "duration": "until_source_battlefield_exit",
            "left": "$target.0",
            "mode": "exchange_boxes",
            "op": "exchange_text_boxes_duration",
            "right": "$target.1",
            "schema_version": 1
        });
        let s11 = parse_exchange_text_boxes_duration_spec(6, &n11).expect("exchange_text_boxes_duration");
        assert_eq!(s11.op, "exchange_text_boxes_duration");
        let n12 = json!({
            "card": "$target.0",
            "op": "exile_public_graveyard_card"
        });
        let s12 = parse_exile_public_graveyard_card_spec(6, &n12).expect("exile_public_graveyard_card");
        assert_eq!(s12.op, "exile_public_graveyard_card");
        let n13 = json!({
            "card": "$target_group.clause_0.0",
            "controller": "$controller",
            "duration": "until_end_of_turn",
            "op": "gain_control",
            "source": "$source"
        });
        let s13 = parse_gain_control_spec(6, &n13).expect("gain_control");
        assert_eq!(s13.op, "gain_control");
        let n14 = json!({
            "op": "trench_gorger_etb_land_exile",
            "player": "$controller"
        });
        let s14 = parse_trench_gorger_etb_land_exile_spec(6, &n14).expect("trench_gorger_etb_land_exile");
        assert_eq!(s14.op, "trench_gorger_etb_land_exile");
        let n15 = json!({
            "binding_id": "ability-exile:e73c53ae51505900ad663062",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "batch_departure_scope": "other_controlled_permanents",
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 7,
                "tapped": false,
                "timing": "linked_ability"
            }
        });
        let s15 = parse_linked_exile_return_spec(6, &n15).expect("linked_exile_return");
        assert_eq!(s15.op, "linked_exile_return");
        let n16 = json!({
            "characteristics": {
                "activated_ability_profile": "tap_sac_any_color_mana_v1",
                "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
                "literal_token_name_version": 1,
                "type_line": "Token Artifact \u{2014} Treasure"
            },
            "controller": "$controller",
            "name": "Treasure Token",
            "op": "create_token",
            "quantity": "$context.amount"
        });
        let s16 = parse_create_token_spec(6, &n16).expect("create_token");
        assert_eq!(s16.op, "create_token");
        let n17 = json!({
            "effects": [
                {
                    "op": "exile_top_library_card",
                    "play_until_next_exile_by_actor": 2,
                    "player": "$controller"
                }
            ],
            "op": "offer_optional_effect",
            "optional_latest_cast_exile_version": 1,
            "player": "$controller"
        });
        let s17 = parse_offer_optional_effect_spec(6, &n17).expect("offer_optional_effect");
        assert_eq!(s17.op, "offer_optional_effect");
        let n18 = json!({
            "binding_id": "blink:first-end-step-controlled-creature",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "immediate"
            }
        });
        let s18 = parse_linked_exile_return_18_spec(6, &n18).expect("linked_exile_return");
        assert_eq!(s18.op, "linked_exile_return");
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
            "action": "bounce",
            "object": "$source.zone_object",
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "timing": "next_end_step"
        });
        let s19 = parse_schedule_fixed_object_action_spec(6, &n19).expect("schedule_fixed_object_action");
        assert_eq!(s19.op, "schedule_fixed_object_action");
        let n20 = json!({
            "amount": 1,
            "cards": "$target_group.clause_0",
            "counter": "+1/+1",
            "maximum_targets": 2,
            "op": "place_counters_on_targets",
            "source": "$source"
        });
        let s20 = parse_place_counters_on_targets_spec(6, &n20).expect("place_counters_on_targets");
        assert_eq!(s20.op, "place_counters_on_targets");
        let n21 = json!({
            "characteristics": {
                "colors": [
                    "U"
                ],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "1",
                "type_line": "Token Artifact Creature \u{2014} Phyrexian Myr"
            },
            "controller": "$controller",
            "name": "Phyrexian Myr Token",
            "op": "create_token",
            "quantity": 1
        });
        let s21 = parse_create_token_21_spec(6, &n21).expect("create_token");
        assert_eq!(s21.op, "create_token");
        let n22 = json!({
            "actor": "$controller",
            "op": "discard_whole_hands",
            "players": "$targets"
        });
        let s22 = parse_discard_whole_hands_spec(6, &n22).expect("discard_whole_hands");
        assert_eq!(s22.op, "discard_whole_hands");
        let n23 = json!({
            "cards": "$targets",
            "maximum_targets": 2,
            "op": "exile_permanent_targets",
            "target_roles": true
        });
        let s23 = parse_exile_permanent_targets_spec(6, &n23).expect("exile_permanent_targets");
        assert_eq!(s23.op, "exile_permanent_targets");
        let n24 = json!({
            "ability": {
                "ability_id": "ab3",
                "cost_text": "{T}",
                "effect_text": "Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.",
                "life_payment": 0,
                "line_index": 2,
                "mana_cost": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "modes": [
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 2
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 2,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 2,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 2,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 2,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|spell.subtypes_any=mount,vehicle",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        let s24 = parse_ability_activated_mana_fixed_output_v1_24_spec(6, &n24).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s24.handler_id, "ability.activated.mana.fixed-output.v1");
        let n25 = json!({
            "op": "lithomancers_focus_pump_colorless_shield",
            "player": "$controller",
            "version": 1
        });
        let s25 = parse_lithomancers_focus_pump_colorless_shield_spec(6, &n25).expect("lithomancers_focus_pump_colorless_shield");
        assert_eq!(s25.op, "lithomancers_focus_pump_colorless_shield");
        let n26 = json!({
            "action": "sacrifice",
            "object": "$source.zone_object",
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "timing": "next_end_step"
        });
        let s26 = parse_schedule_fixed_object_action_26_spec(6, &n26).expect("schedule_fixed_object_action");
        assert_eq!(s26.op, "schedule_fixed_object_action");
        let n27 = json!({
            "amount": 1,
            "cards": "$targets",
            "counter": "+1/+1",
            "maximum_targets": 4,
            "op": "place_counters_on_targets",
            "source": "$source"
        });
        let s27 = parse_place_counters_on_targets_27_spec(6, &n27).expect("place_counters_on_targets");
        assert_eq!(s27.op, "place_counters_on_targets");
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
            "amount_spec": {
                "calculation": "multiply",
                "coefficient": 1,
                "minimum": null,
                "offset": 0,
                "quantity": null,
                "value_source": "total_other_controlled_toughness"
            },
            "counter_name": "+1/+1",
            "event": "zone.change",
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "requires_complete_card_program": true,
            "rule_id": "614.1c",
            "schema_version": 1
        });
        let s28 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n28).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert_eq!(s28.handler_id, "replacement.zone.dynamic-self-entry-counter.v1");
        let n29 = json!({
            "card": "$target.0",
            "controller": "$controller",
            "keyword_counter_choice": {
                "amount": 1,
                "counter_names": [
                    "first strike",
                    "vigilance",
                    "lifelink"
                ],
                "schema_version": 1
            },
            "op": "reanimate",
            "schema_version": 122,
            "source": "$stack",
            "tapped": false
        });
        let s29 = parse_reanimate_spec(6, &n29).expect("reanimate");
        assert_eq!(s29.op, "reanimate");
        let n30 = json!({
            "amount": {
                "divisor": 2,
                "kind": "half_quantity",
                "rounding": "up",
                "schema_version": 1
            },
            "cast_fact": "$context.kicked",
            "half_life_kicked_gain": {
                "schema_version": 116
            },
            "op": "lose_life",
            "player": "$target.0"
        });
        let s30 = parse_lose_life_spec(6, &n30).expect("lose_life");
        assert_eq!(s30.op, "lose_life");
        let n31 = json!({
            "op": "mixed_target_life_discard_damage_counters",
            "player": "$controller",
            "schema_version": 1,
            "source": "$source"
        });
        let s31 = parse_mixed_target_life_discard_damage_counters_spec(6, &n31).expect("mixed_target_life_discard_damage_counters");
        assert_eq!(s31.op, "mixed_target_life_discard_damage_counters");
        let n32 = json!({
            "amount": "$event.amount",
            "op": "combat_damage_remove_time_counters",
            "schema_version": 1,
            "source": "$source"
        });
        let s32 = parse_combat_damage_remove_time_counters_spec(6, &n32).expect("combat_damage_remove_time_counters");
        assert_eq!(s32.op, "combat_damage_remove_time_counters");
        let n33 = json!({
            "card": "$context.card",
            "incarnation": "$context.card_object_identity",
            "op": "optional_entry_tap_proliferate",
            "player": "$controller",
            "version": 1
        });
        let s33 = parse_optional_entry_tap_proliferate_spec(6, &n33).expect("optional_entry_tap_proliferate");
        assert_eq!(s33.op, "optional_entry_tap_proliferate");
        let n34 = json!({
            "characteristics": {
                "ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n1:token:1",
                            "choices": [],
                            "cost_text": "Crew 1",
                            "crew_threshold": 1,
                            "effect_text": "This Vehicle becomes an artifact creature until end of turn. Crew 1.",
                            "fixed_mana_outputs": [],
                            "life_payment": 0,
                            "mana": {},
                            "mana_ability": false,
                            "mana_spend_restriction": null,
                            "sacrifice_source": false,
                            "schema_version": 3,
                            "semantic_key": "aaafcd69-6295-4d79-8e67-98df0c9bae88:ability:granted:front:n1:token:1",
                            "sorcery_speed": false,
                            "tap_source": false,
                            "untap_source": false
                        }
                    }
                ],
                "colors": [],
                "keywords": [],
                "power": "3",
                "toughness": "2",
                "type_line": "Token Artifact \u{2014} Vehicle"
            },
            "controller": "$controller",
            "name": "('Vehicle',) Token",
            "op": "create_token",
            "quantity": 1
        });
        let s34 = parse_create_token_34_spec(6, &n34).expect("create_token");
        assert_eq!(s34.op, "create_token");
        let n35 = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 7,
            "stack": "$target.0"
        });
        let s35 = parse_resolve_stack_counter_followup_spec(6, &n35).expect("resolve_stack_counter_followup");
        assert_eq!(s35.op, "resolve_stack_counter_followup");
        let n36 = json!({
            "kinetic_ooze_etb_version": 1,
            "op": "move_if_in_zone"
        });
        let s36 = parse_move_if_in_zone_spec(6, &n36).expect("move_if_in_zone");
        assert_eq!(s36.op, "move_if_in_zone");
    }

    #[test]
    fn parses_group_37_to_45_and_dispatch() {
        let n37 = json!({
            "actor": "$controller",
            "controller_sacrifice_toughness_life": {
                "schema_version": 1
            },
            "count": 1,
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
            "prompt": "Choose one of your creatures to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        let s37 = parse_choose_cards_apnap_spec(6, &n37).expect("choose_cards_apnap");
        assert_eq!(s37.op, "choose_cards_apnap");
        assert!(dispatch_w8_bulk_sing_20(6, "choose_cards_apnap#37", &n37).expect("dispatch").is_some());
        let n38 = json!({
            "count": 1,
            "op": "draw",
            "player": "$controller",
            "private": true
        });
        let s38 = parse_draw_spec(6, &n38).expect("draw");
        assert_eq!(s38.op, "draw");
        assert!(dispatch_w8_bulk_sing_20(6, "draw", &n38).expect("dispatch").is_some());
        let n39 = json!({
            "card": null,
            "exile_on_graveyard": true,
            "gy_free_spell_cast_exile": {
                "bound_kind": "subtype_count_le",
                "owner_relation": "any",
                "subtype": "spirit",
                "targeted": false,
                "types_any": [
                    "instant",
                    "sorcery"
                ]
            },
            "gy_free_spell_cast_exile_version": 1,
            "op": "cast_gy_free_spell_exile",
            "player": "$controller"
        });
        let s39 = parse_cast_gy_free_spell_exile_spec(6, &n39).expect("cast_gy_free_spell_exile");
        assert_eq!(s39.op, "cast_gy_free_spell_exile");
        assert!(dispatch_w8_bulk_sing_20(6, "cast_gy_free_spell_exile", &n39).expect("dispatch").is_some());
        let n40 = json!({
            "actor": "$controller",
            "count": 1,
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": "opponents",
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
        let s40 = parse_choose_cards_apnap_40_spec(6, &n40).expect("choose_cards_apnap");
        assert_eq!(s40.op, "choose_cards_apnap");
        assert!(dispatch_w8_bulk_sing_20(6, "choose_cards_apnap#40", &n40).expect("dispatch").is_some());
        let n41 = json!({
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.",
                "life_payment": 0,
                "line_index": 1,
                "mana_cost": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "modes": [
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 1
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 1,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 1,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|spell.subtypes_any=pilot,vehicle",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        let s41 = parse_ability_activated_mana_fixed_output_v1_41_spec(6, &n41).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s41.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_20(6, "ability.activated.mana.fixed-output.v1#41", &n41).expect("dispatch").is_some());
        let n42 = json!({
            "excluded_keyword": "flying",
            "generic_per_creature": 2,
            "op": "choose_paid_creature_untap",
            "player": "$context.player",
            "schema_version": 1
        });
        let s42 = parse_choose_paid_creature_untap_spec(6, &n42).expect("choose_paid_creature_untap");
        assert_eq!(s42.op, "choose_paid_creature_untap");
        assert!(dispatch_w8_bulk_sing_20(6, "choose_paid_creature_untap", &n42).expect("dispatch").is_some());
        let n43 = json!({
            "event": "spell.cast.demonstrate.grant",
            "grant": {
                "fragment": {
                    "ability_id": "trigger:front:n1:granted",
                    "event": "spell.cast",
                    "label": "Demonstrate",
                    "schema_version": 1,
                    "semantic_key": "ac230b68-f945-4a1a-bd89-33e6d62e3c36:trigger:front:n1:granted"
                }
            },
            "handler_id": "rule.spell.demonstrate.battlefield-grant.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let s43 = parse_rule_spell_demonstrate_battlefield_grant_v1_spec(6, &n43).expect("rule.spell.demonstrate.battlefield-grant.v1");
        assert_eq!(s43.handler_id, "rule.spell.demonstrate.battlefield-grant.v1");
        assert!(dispatch_w8_bulk_sing_20(6, "rule.spell.demonstrate.battlefield-grant.v1", &n43).expect("dispatch").is_some());
        let n44 = json!({
            "card": "$source.zone_object",
            "op": "bounce",
            "source_return_plains_search": 1
        });
        let s44 = parse_bounce_spec(6, &n44).expect("bounce");
        assert_eq!(s44.op, "bounce");
        assert!(dispatch_w8_bulk_sing_20(6, "bounce", &n44).expect("dispatch").is_some());
        let n45 = json!({
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color. Spend this mana only to cast a Dragon creature spell.",
                "life_payment": 0,
                "line_index": 1,
                "mana_cost": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "modes": [
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 1
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 1,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 1,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dragon creature spell.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|spell.creature_subtypes_any=dragon",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        let s45 = parse_ability_activated_mana_fixed_output_v1_45_spec(6, &n45).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s45.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_20(6, "ability.activated.mana.fixed-output.v1#45", &n45).expect("dispatch").is_some());
        assert!(dispatch_w8_bulk_sing_20(6, "__unregistered__", &json!({})).expect("unknown").is_none());
    }

}
