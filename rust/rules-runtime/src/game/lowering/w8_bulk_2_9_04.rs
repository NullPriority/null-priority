//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile MEGA-BATCH submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards (NOT `p2_*`, NOT `card_level_only`)
//! mined from `np_project_v6_wave7_final/results.jsonl` whose `oracle_id` starts
//! with hex `9`, `a`, or `b`, joined against `corpus_enriched_jsonl` (45/45 matched;
//! see `w8_reports/w8t_18_bulk_2_9_04.json`).
//!
//! Covered families (45 distinct cards):
//!  1. `shuffle_target_player_selected_graveyard` (Stream of Consciousness, `9013214f-c066-4a09-871f-e9f8396f38a4`) -> `ShuffleTargetPlayerSelectedGraveyardSpec`
//!  2. `replacement.zone.entry-number-designation.v1` (Talion, the Kindly Lord, `a019e34d-00c4-4687-9d41-fe550bf1dbdc`) -> `ReplacementZoneEntryNumberDesignationV1Spec`
//!  3. `schedule_turn_skip` (Empty City Ruse, `b0391ea4-e37d-48c9-91df-79aefe376bcc`) -> `ScheduleTurnSkipSpec`
//!  4. `add_types_until_end_of_turn` (Avengers Quinjet, `905e4bd1-f5f2-4691-b13f-ce2628d26a38`) -> `AddTypesUntilEndOfTurnSpec`
//!  5. `fixed_impulse_access` (Laelia, the Blade Reforged, `a0be9bb2-3234-4c6c-b8ce-0879b1f43003`) -> `FixedImpulseAccessSpec`
//!  6. `move` (Treason of Isengard, `b04ef0bd-5e96-45d4-afa8-1f3bc8544e1a`) -> `MoveSpecIdSpec`
//!  7. `drain_each_opponent` (High Fae Negotiator, `90ecd452-333a-43b0-be08-a61f3779b3bd`) -> `DrainEachOpponentSpec`
//!  8. `scry` (The Grey Havens, `a1a9695e-073b-4a65-b3ec-2cfddc23202a`) -> `ScrySpec`
//!  9. `replacement.zone.linked-graveyard-exile.v2` (Dermotaxi, `b065ef1d-5cba-41f2-a4b4-a6ae479323d3`) -> `ReplacementZoneLinkedGraveyardExileV2Spec`
//! 10. `goad` (Taunt from the Rampart, `9138a768-d01d-4603-9bae-d3bff6cd2f61`) -> `GoadSpec`
//! 11. `exile_self_and_nonflying_attacker` (Hunting Kavu, `a1b7fbfc-c510-4b1c-a2b9-c1204c699393`) -> `ExileSelfAndNonflyingAttackerSpec`
//! 12. `madness_cast_choice` (Circular Logic, `b071bbaf-79fa-413b-807b-2cc86c8a8125`) -> `MadnessCastChoiceSpec`
//! 13. `discard_random_cards` (Bottomless Pit, `91e6fb47-59e4-4616-b8dd-3a7e30070074`) -> `DiscardRandomCardsSpec`
//! 14. `proliferate` (Yawgmoth, Thran Physician, `a1e232c0-dc38-47be-a5a0-f68bc1d86a29`) -> `ProliferateSpec`
//! 15. `move` (Ghostly Wings, `b07d8095-c5e2-4bf8-b055-af97ce5df4a4`) -> `MoveSpecId2Spec`
//! 16. `reveal_hand_draw_per_match` (Withering Gaze, `9225016d-adfd-43c6-99cd-d41a7e0d35d6`) -> `RevealHandDrawPerMatchSpec`
//! 17. `move` (Vanishment, `a2ae1a1b-5c4f-46ed-90da-bd50ca914e7c`) -> `MoveSpecId3Spec`
//! 18. `scry` (Aether Theorist, `b07ef53e-46db-457e-a5a2-846bb9805b70`) -> `Scry2Spec`
//! 19. `reanimate_targets` (Smile at Death, `9228f04c-506f-4453-a335-e66876b8ce8d`) -> `ReanimateTargetsSpec`
//! 20. `move` (Grazing Kelpie, `a2db1035-008e-4de3-b5e5-2a0de83082b2`) -> `MoveSpecId4Spec`
//! 21. `lose_life_each_opponent` (Wound Reflection, `b09206a4-8b73-4125-8b79-53f6fd511b16`) -> `LoseLifeEachOpponentSpec`
//! 22. `continuous.characteristics.controlled-enchantment-animation.v1` (Starfield of Nyx, `922d603e-6623-4455-b91f-fad76f94045a`) -> `ContinuousCharacteristicsControlledEnchantmentAnimationV1Spec`
//! 23. `add_types_until_end_of_turn` (Valor's Flagship, `a3023de2-61e7-4f46-aa4a-09d08ee7d939`) -> `AddTypesUntilEndOfTurn2Spec`
//! 24. `add_types_until_end_of_turn` (Big Wheel, `b0941bc2-f482-4821-a96b-720b08c7334a`) -> `AddTypesUntilEndOfTurn3Spec`
//! 25. `move_if_in_zone` (Quagnoth, `9250eb9e-690f-4563-8132-d737f6d22883`) -> `MoveIfInZoneSpec`
//! 26. `fixed_impulse_access` (Wiccan, Young Avenger, `a317d5f4-a998-4f72-b080-5345bc7cc668`) -> `FixedImpulseAccess2Spec`
//! 27. `crown_of_empires_tap_or_steal` (Crown of Empires, `b1298ce8-b318-4d5b-83f2-e274726dfca5`) -> `CrownOfEmpiresTapOrStealSpec`
//! 28. `discard_whole_hands` (Change of Fortune, `925feb7e-7876-430b-b95a-92b236a2e409`) -> `DiscardWholeHandsSpec`
//! 29. `continuous.characteristics.granted-land-count-base.v1` (Svogthos, the Restless Tomb, `a34a70b8-02e5-4e8c-a9e7-b21c5a11dddf`) -> `ContinuousCharacteristicsGrantedLandCountBaseV1Spec`
//! 30. `choose_attacking_token_destinations` (Voice of Victory, `b12cbda1-ac09-49eb-96b3-a4df27bc37ea`) -> `ChooseAttackingTokenDestinationsSpec`
//! 31. `scry` (Prognostic Sphinx, `92c470c9-1373-4f3a-9805-5e9613874793`) -> `Scry3Spec`
//! 32. `unattach` (Cloudsteel Kirin, `a34a71eb-26a4-4e37-8d3c-a0352bea491b`) -> `UnattachSpec`
//! 33. `rule.player.match-outcome-restriction.v1` (Platinum Angel, `b148578c-c0bf-4785-b97c-4b6f83028008`) -> `RulePlayerMatchOutcomeRestrictionV1Spec`
//! 34. `add_types_until_end_of_turn` (Aerial Surveyor, `92c9b2fd-95d6-4937-aee2-67b4bb8ca29d`) -> `AddTypesUntilEndOfTurn4Spec`
//! 35. `discard_whole_hands` (Runehorn Hellkite, `a3f2c946-409f-4093-b4db-c954d3480a72`) -> `DiscardWholeHands2Spec`
//! 36. `continuous.characteristics.linked-color-protection.v1` (Voice of All, `b1631e9c-a993-4d44-b009-b2624d79560c`) -> `ContinuousCharacteristicsLinkedColorProtectionV1Spec`
//! 37. `harness` (The Soul Stone, `92cfba68-12f6-4f97-9187-0f6a39656a0f`) -> `HarnessSpec`
//! 38. `offer_soulbond_pair` (Breathkeeper Seraph, `a41e632f-9d36-44d2-b1dd-e17df0d2486e`) -> `OfferSoulbondPairSpec`
//! 39. `harness` (The Mind Stone, `b175e826-09e8-4fae-9f2e-b902f95b282d`) -> `Harness2Spec`
//! 40. `put_self_counter_if_damaged_opponent_this_turn` (Dunerider Outlaw, `934808a1-31d9-4b82-9626-5f1286a52f1d`) -> `PutSelfCounterIfDamagedOpponentThisTurnSpec`
//! 41. `move` (Golgari Thug, `a426a258-fd8b-489c-8642-9868ee47de85`) -> `MoveSpecId5Spec`
//! 42. `madness_cast_choice` (Grave Scrabbler, `b1afaf1c-2311-4fdc-b78c-98bf1892d1de`) -> `MadnessCastChoice2Spec`
//! 43. `fixed_impulse_access` (Yasmin Khan, `93637599-d9b4-4f7e-a5c0-5a92656e941e`) -> `FixedImpulseAccess3Spec`
//! 44. `protection_from_everything_until_next_turn` (The Stasis Coffin, `a46bfaf5-e631-4603-850a-f0074395b2f5`) -> `ProtectionFromEverythingUntilNextTurnSpec`
//! 45. `grant_target_combat_damage_multiplier` (Jeska, Thrice Reborn, `b1fbfcf3-6921-4417-a58e-0f5e5d34a105`) -> `GrantTargetCombatDamageMultiplierSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_04;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "shuffle_target_player_selected_graveyard" => super::w8_bulk_2_9_04::parse_shuffle_target_player_selected_graveyard_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-number-designation.v1" => super::w8_bulk_2_9_04::parse_replacement_zone_entry_number_designation_v1_spec(ctx.schema_version, node)
//!      - "schedule_turn_skip" => super::w8_bulk_2_9_04::parse_schedule_turn_skip_spec(ctx.schema_version, node)
//!      - "add_types_until_end_of_turn" => super::w8_bulk_2_9_04::parse_add_types_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "fixed_impulse_access" => super::w8_bulk_2_9_04::parse_fixed_impulse_access_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_04::parse_move_spec_id_spec(ctx.schema_version, node)
//!      - "drain_each_opponent" => super::w8_bulk_2_9_04::parse_drain_each_opponent_spec(ctx.schema_version, node)
//!      - "scry" => super::w8_bulk_2_9_04::parse_scry_spec(ctx.schema_version, node)
//!      - "replacement.zone.linked-graveyard-exile.v2" => super::w8_bulk_2_9_04::parse_replacement_zone_linked_graveyard_exile_v2_spec(ctx.schema_version, node)
//!      - "goad" => super::w8_bulk_2_9_04::parse_goad_spec(ctx.schema_version, node)
//!      - "exile_self_and_nonflying_attacker" => super::w8_bulk_2_9_04::parse_exile_self_and_nonflying_attacker_spec(ctx.schema_version, node)
//!      - "madness_cast_choice" => super::w8_bulk_2_9_04::parse_madness_cast_choice_spec(ctx.schema_version, node)
//!      - "discard_random_cards" => super::w8_bulk_2_9_04::parse_discard_random_cards_spec(ctx.schema_version, node)
//!      - "proliferate" => super::w8_bulk_2_9_04::parse_proliferate_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_04::parse_move_spec_id_2_spec(ctx.schema_version, node)
//!      - "reveal_hand_draw_per_match" => super::w8_bulk_2_9_04::parse_reveal_hand_draw_per_match_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_04::parse_move_spec_id_3_spec(ctx.schema_version, node)
//!      - "scry" => super::w8_bulk_2_9_04::parse_scry_2_spec(ctx.schema_version, node)
//!      - "reanimate_targets" => super::w8_bulk_2_9_04::parse_reanimate_targets_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_04::parse_move_spec_id_4_spec(ctx.schema_version, node)
//!      - "lose_life_each_opponent" => super::w8_bulk_2_9_04::parse_lose_life_each_opponent_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.controlled-enchantment-animation.v1" => super::w8_bulk_2_9_04::parse_continuous_characteristics_controlled_enchantment_animation_v1_spec(ctx.schema_version, node)
//!      - "add_types_until_end_of_turn" => super::w8_bulk_2_9_04::parse_add_types_until_end_of_turn_2_spec(ctx.schema_version, node)
//!      - "add_types_until_end_of_turn" => super::w8_bulk_2_9_04::parse_add_types_until_end_of_turn_3_spec(ctx.schema_version, node)
//!      - "move_if_in_zone" => super::w8_bulk_2_9_04::parse_move_if_in_zone_spec(ctx.schema_version, node)
//!      - "fixed_impulse_access" => super::w8_bulk_2_9_04::parse_fixed_impulse_access_2_spec(ctx.schema_version, node)
//!      - "crown_of_empires_tap_or_steal" => super::w8_bulk_2_9_04::parse_crown_of_empires_tap_or_steal_spec(ctx.schema_version, node)
//!      - "discard_whole_hands" => super::w8_bulk_2_9_04::parse_discard_whole_hands_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.granted-land-count-base.v1" => super::w8_bulk_2_9_04::parse_continuous_characteristics_granted_land_count_base_v1_spec(ctx.schema_version, node)
//!      - "choose_attacking_token_destinations" => super::w8_bulk_2_9_04::parse_choose_attacking_token_destinations_spec(ctx.schema_version, node)
//!      - "scry" => super::w8_bulk_2_9_04::parse_scry_3_spec(ctx.schema_version, node)
//!      - "unattach" => super::w8_bulk_2_9_04::parse_unattach_spec(ctx.schema_version, node)
//!      - "rule.player.match-outcome-restriction.v1" => super::w8_bulk_2_9_04::parse_rule_player_match_outcome_restriction_v1_spec(ctx.schema_version, node)
//!      - "add_types_until_end_of_turn" => super::w8_bulk_2_9_04::parse_add_types_until_end_of_turn_4_spec(ctx.schema_version, node)
//!      - "discard_whole_hands" => super::w8_bulk_2_9_04::parse_discard_whole_hands_2_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.linked-color-protection.v1" => super::w8_bulk_2_9_04::parse_continuous_characteristics_linked_color_protection_v1_spec(ctx.schema_version, node)
//!      - "harness" => super::w8_bulk_2_9_04::parse_harness_spec(ctx.schema_version, node)
//!      - "offer_soulbond_pair" => super::w8_bulk_2_9_04::parse_offer_soulbond_pair_spec(ctx.schema_version, node)
//!      - "harness" => super::w8_bulk_2_9_04::parse_harness_2_spec(ctx.schema_version, node)
//!      - "put_self_counter_if_damaged_opponent_this_turn" => super::w8_bulk_2_9_04::parse_put_self_counter_if_damaged_opponent_this_turn_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_04::parse_move_spec_id_5_spec(ctx.schema_version, node)
//!      - "madness_cast_choice" => super::w8_bulk_2_9_04::parse_madness_cast_choice_2_spec(ctx.schema_version, node)
//!      - "fixed_impulse_access" => super::w8_bulk_2_9_04::parse_fixed_impulse_access_3_spec(ctx.schema_version, node)
//!      - "protection_from_everything_until_next_turn" => super::w8_bulk_2_9_04::parse_protection_from_everything_until_next_turn_spec(ctx.schema_version, node)
//!      - "grant_target_combat_damage_multiplier" => super::w8_bulk_2_9_04::parse_grant_target_combat_damage_multiplier_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_04_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_04_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_04_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} keys mismatch: expected {exp:?}, got {got:?}"
        )));
    }
    Ok(map)
}

fn parse_strict_typed<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    expected_keys: &[&str],
    expected_tag: (&str, &str),
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    let tag_val = map
        .get(expected_tag.0)
        .and_then(Value::as_str)
        .unwrap_or_default();
    if tag_val != expected_tag.1 {
        return Err(LoweringError::native(format!(
            "{label} expected {}={:?}, got {tag_val:?}",
            expected_tag.0, expected_tag.1
        )));
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const SHUFFLE_TARGET_PLAYER_SELECTED_GRAVEYARD_KEYS: &[&str] = &["card_limit", "cards", "op", "player", "schema_version"];
const REPLACEMENT_ZONE_ENTRY_NUMBER_DESIGNATION_V1_KEYS: &[&str] = &["designation", "event", "handler_id", "schema_version"];
const SCHEDULE_TURN_SKIP_KEYS: &[&str] = &["op", "player", "spec"];
const ADD_TYPES_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "types"];
const FIXED_IMPULSE_ACCESS_KEYS: &[&str] = &["count", "duration", "op", "player"];
const MOVE_SPEC_ID_KEYS: &[&str] = &["card", "destination", "graveyard_library_target_version", "op", "position"];
const DRAIN_EACH_OPPONENT_KEYS: &[&str] = &["amount", "op"];
const SCRY_KEYS: &[&str] = &["count", "op", "player"];
const REPLACEMENT_ZONE_LINKED_GRAVEYARD_EXILE_V2_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const GOAD_KEYS: &[&str] = &["following_declaration_rule", "op", "predicate", "schema_version"];
const EXILE_SELF_AND_NONFLYING_ATTACKER_KEYS: &[&str] = &["exile_self_and_nonflying_attacker", "exile_self_and_nonflying_attacker_version", "op"];
const MADNESS_CAST_CHOICE_KEYS: &[&str] = &["madness", "op"];
const DISCARD_RANDOM_CARDS_KEYS: &[&str] = &["actor", "count", "op", "players"];
const PROLIFERATE_KEYS: &[&str] = &["op", "proliferate_order_version"];
const MOVE_SPEC_ID_2_KEYS: &[&str] = &["card", "destination", "op"];
const REVEAL_HAND_DRAW_PER_MATCH_KEYS: &[&str] = &["op", "reveal_hand_draw_per_match", "reveal_hand_draw_per_match_version", "target"];
const MOVE_SPEC_ID_3_KEYS: &[&str] = &["card", "destination", "op", "position"];
const SCRY_2_KEYS: &[&str] = &["count", "op", "player"];
const REANIMATE_TARGETS_KEYS: &[&str] = &["battlefield_controller", "battlefield_tapped", "cards", "maximum_targets", "op", "schema_version"];
const MOVE_SPEC_ID_4_KEYS: &[&str] = &["card", "destination", "op", "position"];
const LOSE_LIFE_EACH_OPPONENT_KEYS: &[&str] = &["amount", "op"];
const CONTINUOUS_CHARACTERISTICS_CONTROLLED_ENCHANTMENT_ANIMATION_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const ADD_TYPES_UNTIL_END_OF_TURN_2_KEYS: &[&str] = &["card", "op", "types"];
const ADD_TYPES_UNTIL_END_OF_TURN_3_KEYS: &[&str] = &["card", "op", "types"];
const MOVE_IF_IN_ZONE_KEYS: &[&str] = &["card", "destination", "expected_object_identity", "from", "op"];
const FIXED_IMPULSE_ACCESS_2_KEYS: &[&str] = &["count", "duration", "op", "player"];
const CROWN_OF_EMPIRES_TAP_OR_STEAL_KEYS: &[&str] = &["op", "player", "version"];
const DISCARD_WHOLE_HANDS_KEYS: &[&str] = &["actor", "op", "players"];
const CONTINUOUS_CHARACTERISTICS_GRANTED_LAND_COUNT_BASE_V1_KEYS: &[&str] = &["event", "handler_id", "quantity", "schema_version"];
const CHOOSE_ATTACKING_TOKEN_DESTINATIONS_KEYS: &[&str] = &["characteristics", "name", "op", "player", "quantity"];
const SCRY_3_KEYS: &[&str] = &["count", "op", "player"];
const UNATTACH_KEYS: &[&str] = &["op", "source"];
const RULE_PLAYER_MATCH_OUTCOME_RESTRICTION_V1_KEYS: &[&str] = &["event", "handler_id", "kind", "schema_version"];
const ADD_TYPES_UNTIL_END_OF_TURN_4_KEYS: &[&str] = &["card", "op", "types"];
const DISCARD_WHOLE_HANDS_2_KEYS: &[&str] = &["actor", "op", "players"];
const CONTINUOUS_CHARACTERISTICS_LINKED_COLOR_PROTECTION_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const HARNESS_KEYS: &[&str] = &["card", "op"];
const OFFER_SOULBOND_PAIR_KEYS: &[&str] = &["entered_identity", "entered_ref", "mode", "op", "player", "source_identity", "source_ref"];
const HARNESS_2_KEYS: &[&str] = &["card", "op"];
const PUT_SELF_COUNTER_IF_DAMAGED_OPPONENT_THIS_TURN_KEYS: &[&str] = &["end_step_damaged_opponent_counter", "end_step_damaged_opponent_counter_version", "op"];
const MOVE_SPEC_ID_5_KEYS: &[&str] = &["card", "destination", "op", "position"];
const MADNESS_CAST_CHOICE_2_KEYS: &[&str] = &["madness", "op"];
const FIXED_IMPULSE_ACCESS_3_KEYS: &[&str] = &["count", "duration", "op", "player"];
const PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEYS: &[&str] = &["op", "player", "schema_version", "source"];
const GRANT_TARGET_COMBAT_DAMAGE_MULTIPLIER_KEYS: &[&str] = &["card", "op", "schema_version"];

// ---------------------------------------------------------------------------
// Strict Typed Specs & Public Parsers (45 distinct cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleTargetPlayerSelectedGraveyardSpec {
    pub card_limit: i64,
    pub cards: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_shuffle_target_player_selected_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ShuffleTargetPlayerSelectedGraveyardSpec> {
    parse_strict_typed(
        schema_version,
        node,
        SHUFFLE_TARGET_PLAYER_SELECTED_GRAVEYARD_KEYS,
        ("op", "shuffle_target_player_selected_graveyard"),
        "shuffle_target_player_selected_graveyard",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryNumberDesignationV1Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_number_designation_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneEntryNumberDesignationV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        REPLACEMENT_ZONE_ENTRY_NUMBER_DESIGNATION_V1_KEYS,
        ("handler_id", "replacement.zone.entry-number-designation.v1"),
        "replacement_zone_entry_number_designation_v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnSkipSpec {
    pub op: String,
    pub player: String,
    pub spec: Value,
}

pub fn parse_schedule_turn_skip_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScheduleTurnSkipSpec> {
    parse_strict_typed(
        schema_version,
        node,
        SCHEDULE_TURN_SKIP_KEYS,
        ("op", "schedule_turn_skip"),
        "schedule_turn_skip",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddTypesUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

pub fn parse_add_types_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        node,
        ADD_TYPES_UNTIL_END_OF_TURN_KEYS,
        ("op", "add_types_until_end_of_turn"),
        "add_types_until_end_of_turn",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedImpulseAccessSpec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
}

pub fn parse_fixed_impulse_access_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedImpulseAccessSpec> {
    parse_strict_typed(
        schema_version,
        node,
        FIXED_IMPULSE_ACCESS_KEYS,
        ("op", "fixed_impulse_access"),
        "fixed_impulse_access",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpecIdSpec {
    pub card: String,
    pub destination: String,
    pub graveyard_library_target_version: i64,
    pub op: String,
    pub position: String,
}

pub fn parse_move_spec_id_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpecIdSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MOVE_SPEC_ID_KEYS,
        ("op", "move"),
        "move_spec_id",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrainEachOpponentSpec {
    pub amount: i64,
    pub op: String,
}

pub fn parse_drain_each_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrainEachOpponentSpec> {
    parse_strict_typed(
        schema_version,
        node,
        DRAIN_EACH_OPPONENT_KEYS,
        ("op", "drain_each_opponent"),
        "drain_each_opponent",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScrySpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_scry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScrySpec> {
    parse_strict_typed(
        schema_version,
        node,
        SCRY_KEYS,
        ("op", "scry"),
        "scry",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedGraveyardExileV2Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_linked_graveyard_exile_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneLinkedGraveyardExileV2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        REPLACEMENT_ZONE_LINKED_GRAVEYARD_EXILE_V2_KEYS,
        ("handler_id", "replacement.zone.linked-graveyard-exile.v2"),
        "replacement_zone_linked_graveyard_exile_v2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GoadSpec {
    pub following_declaration_rule: Value,
    pub op: String,
    pub predicate: Value,
    pub schema_version: i64,
}

pub fn parse_goad_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GoadSpec> {
    parse_strict_typed(
        schema_version,
        node,
        GOAD_KEYS,
        ("op", "goad"),
        "goad",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSelfAndNonflyingAttackerSpec {
    pub exile_self_and_nonflying_attacker: Value,
    pub exile_self_and_nonflying_attacker_version: i64,
    pub op: String,
}

pub fn parse_exile_self_and_nonflying_attacker_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileSelfAndNonflyingAttackerSpec> {
    parse_strict_typed(
        schema_version,
        node,
        EXILE_SELF_AND_NONFLYING_ATTACKER_KEYS,
        ("op", "exile_self_and_nonflying_attacker"),
        "exile_self_and_nonflying_attacker",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MadnessCastChoiceSpec {
    pub madness: Value,
    pub op: String,
}

pub fn parse_madness_cast_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MadnessCastChoiceSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MADNESS_CAST_CHOICE_KEYS,
        ("op", "madness_cast_choice"),
        "madness_cast_choice",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardRandomCardsSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
}

pub fn parse_discard_random_cards_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardRandomCardsSpec> {
    parse_strict_typed(
        schema_version,
        node,
        DISCARD_RANDOM_CARDS_KEYS,
        ("op", "discard_random_cards"),
        "discard_random_cards",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateSpec {
    pub op: String,
    pub proliferate_order_version: i64,
}

pub fn parse_proliferate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProliferateSpec> {
    parse_strict_typed(
        schema_version,
        node,
        PROLIFERATE_KEYS,
        ("op", "proliferate"),
        "proliferate",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpecId2Spec {
    pub card: Value,
    pub destination: String,
    pub op: String,
}

pub fn parse_move_spec_id_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpecId2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        MOVE_SPEC_ID_2_KEYS,
        ("op", "move"),
        "move_spec_id_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealHandDrawPerMatchSpec {
    pub op: String,
    pub reveal_hand_draw_per_match: Value,
    pub reveal_hand_draw_per_match_version: i64,
    pub target: String,
}

pub fn parse_reveal_hand_draw_per_match_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealHandDrawPerMatchSpec> {
    parse_strict_typed(
        schema_version,
        node,
        REVEAL_HAND_DRAW_PER_MATCH_KEYS,
        ("op", "reveal_hand_draw_per_match"),
        "reveal_hand_draw_per_match",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpecId3Spec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

pub fn parse_move_spec_id_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpecId3Spec> {
    parse_strict_typed(
        schema_version,
        node,
        MOVE_SPEC_ID_3_KEYS,
        ("op", "move"),
        "move_spec_id_3",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Scry2Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_scry_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Scry2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        SCRY_2_KEYS,
        ("op", "scry"),
        "scry_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateTargetsSpec {
    pub battlefield_controller: String,
    pub battlefield_tapped: bool,
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_reanimate_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateTargetsSpec> {
    parse_strict_typed(
        schema_version,
        node,
        REANIMATE_TARGETS_KEYS,
        ("op", "reanimate_targets"),
        "reanimate_targets",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpecId4Spec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

pub fn parse_move_spec_id_4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpecId4Spec> {
    parse_strict_typed(
        schema_version,
        node,
        MOVE_SPEC_ID_4_KEYS,
        ("op", "move"),
        "move_spec_id_4",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeEachOpponentSpec {
    pub amount: Value,
    pub op: String,
}

pub fn parse_lose_life_each_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeEachOpponentSpec> {
    parse_strict_typed(
        schema_version,
        node,
        LOSE_LIFE_EACH_OPPONENT_KEYS,
        ("op", "lose_life_each_opponent"),
        "lose_life_each_opponent",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsControlledEnchantmentAnimationV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: Value,
}

pub fn parse_continuous_characteristics_controlled_enchantment_animation_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsControlledEnchantmentAnimationV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTINUOUS_CHARACTERISTICS_CONTROLLED_ENCHANTMENT_ANIMATION_V1_KEYS,
        ("handler_id", "continuous.characteristics.controlled-enchantment-animation.v1"),
        "continuous_characteristics_controlled_enchantment_animation_v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddTypesUntilEndOfTurn2Spec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

pub fn parse_add_types_until_end_of_turn_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurn2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ADD_TYPES_UNTIL_END_OF_TURN_2_KEYS,
        ("op", "add_types_until_end_of_turn"),
        "add_types_until_end_of_turn_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddTypesUntilEndOfTurn3Spec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

pub fn parse_add_types_until_end_of_turn_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurn3Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ADD_TYPES_UNTIL_END_OF_TURN_3_KEYS,
        ("op", "add_types_until_end_of_turn"),
        "add_types_until_end_of_turn_3",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveIfInZoneSpec {
    pub card: String,
    pub destination: String,
    pub expected_object_identity: String,
    pub from: String,
    pub op: String,
}

pub fn parse_move_if_in_zone_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveIfInZoneSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MOVE_IF_IN_ZONE_KEYS,
        ("op", "move_if_in_zone"),
        "move_if_in_zone",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedImpulseAccess2Spec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
}

pub fn parse_fixed_impulse_access_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedImpulseAccess2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        FIXED_IMPULSE_ACCESS_2_KEYS,
        ("op", "fixed_impulse_access"),
        "fixed_impulse_access_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrownOfEmpiresTapOrStealSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_crown_of_empires_tap_or_steal_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CrownOfEmpiresTapOrStealSpec> {
    parse_strict_typed(
        schema_version,
        node,
        CROWN_OF_EMPIRES_TAP_OR_STEAL_KEYS,
        ("op", "crown_of_empires_tap_or_steal"),
        "crown_of_empires_tap_or_steal",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardWholeHandsSpec {
    pub actor: String,
    pub op: String,
    pub players: Vec<String>,
}

pub fn parse_discard_whole_hands_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardWholeHandsSpec> {
    parse_strict_typed(
        schema_version,
        node,
        DISCARD_WHOLE_HANDS_KEYS,
        ("op", "discard_whole_hands"),
        "discard_whole_hands",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGrantedLandCountBaseV1Spec {
    pub event: String,
    pub handler_id: String,
    pub quantity: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_characteristics_granted_land_count_base_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsGrantedLandCountBaseV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTINUOUS_CHARACTERISTICS_GRANTED_LAND_COUNT_BASE_V1_KEYS,
        ("handler_id", "continuous.characteristics.granted-land-count-base.v1"),
        "continuous_characteristics_granted_land_count_base_v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseAttackingTokenDestinationsSpec {
    pub characteristics: Value,
    pub name: String,
    pub op: String,
    pub player: String,
    pub quantity: i64,
}

pub fn parse_choose_attacking_token_destinations_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseAttackingTokenDestinationsSpec> {
    parse_strict_typed(
        schema_version,
        node,
        CHOOSE_ATTACKING_TOKEN_DESTINATIONS_KEYS,
        ("op", "choose_attacking_token_destinations"),
        "choose_attacking_token_destinations",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Scry3Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_scry_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Scry3Spec> {
    parse_strict_typed(
        schema_version,
        node,
        SCRY_3_KEYS,
        ("op", "scry"),
        "scry_3",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnattachSpec {
    pub op: String,
    pub source: String,
}

pub fn parse_unattach_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UnattachSpec> {
    parse_strict_typed(
        schema_version,
        node,
        UNATTACH_KEYS,
        ("op", "unattach"),
        "unattach",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RulePlayerMatchOutcomeRestrictionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub kind: String,
    pub schema_version: i64,
}

pub fn parse_rule_player_match_outcome_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RulePlayerMatchOutcomeRestrictionV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        RULE_PLAYER_MATCH_OUTCOME_RESTRICTION_V1_KEYS,
        ("handler_id", "rule.player.match-outcome-restriction.v1"),
        "rule_player_match_outcome_restriction_v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddTypesUntilEndOfTurn4Spec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

pub fn parse_add_types_until_end_of_turn_4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurn4Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ADD_TYPES_UNTIL_END_OF_TURN_4_KEYS,
        ("op", "add_types_until_end_of_turn"),
        "add_types_until_end_of_turn_4",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardWholeHands2Spec {
    pub actor: String,
    pub op: String,
    pub players: String,
}

pub fn parse_discard_whole_hands_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardWholeHands2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        DISCARD_WHOLE_HANDS_2_KEYS,
        ("op", "discard_whole_hands"),
        "discard_whole_hands_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsLinkedColorProtectionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_characteristics_linked_color_protection_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsLinkedColorProtectionV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTINUOUS_CHARACTERISTICS_LINKED_COLOR_PROTECTION_V1_KEYS,
        ("handler_id", "continuous.characteristics.linked-color-protection.v1"),
        "continuous_characteristics_linked_color_protection_v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HarnessSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_harness_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<HarnessSpec> {
    parse_strict_typed(
        schema_version,
        node,
        HARNESS_KEYS,
        ("op", "harness"),
        "harness",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferSoulbondPairSpec {
    pub entered_identity: String,
    pub entered_ref: String,
    pub mode: String,
    pub op: String,
    pub player: String,
    pub source_identity: String,
    pub source_ref: String,
}

pub fn parse_offer_soulbond_pair_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferSoulbondPairSpec> {
    parse_strict_typed(
        schema_version,
        node,
        OFFER_SOULBOND_PAIR_KEYS,
        ("op", "offer_soulbond_pair"),
        "offer_soulbond_pair",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Harness2Spec {
    pub card: String,
    pub op: String,
}

pub fn parse_harness_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Harness2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        HARNESS_2_KEYS,
        ("op", "harness"),
        "harness_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutSelfCounterIfDamagedOpponentThisTurnSpec {
    pub end_step_damaged_opponent_counter: Value,
    pub end_step_damaged_opponent_counter_version: i64,
    pub op: String,
}

pub fn parse_put_self_counter_if_damaged_opponent_this_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PutSelfCounterIfDamagedOpponentThisTurnSpec> {
    parse_strict_typed(
        schema_version,
        node,
        PUT_SELF_COUNTER_IF_DAMAGED_OPPONENT_THIS_TURN_KEYS,
        ("op", "put_self_counter_if_damaged_opponent_this_turn"),
        "put_self_counter_if_damaged_opponent_this_turn",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpecId5Spec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

pub fn parse_move_spec_id_5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpecId5Spec> {
    parse_strict_typed(
        schema_version,
        node,
        MOVE_SPEC_ID_5_KEYS,
        ("op", "move"),
        "move_spec_id_5",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MadnessCastChoice2Spec {
    pub madness: Value,
    pub op: String,
}

pub fn parse_madness_cast_choice_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MadnessCastChoice2Spec> {
    parse_strict_typed(
        schema_version,
        node,
        MADNESS_CAST_CHOICE_2_KEYS,
        ("op", "madness_cast_choice"),
        "madness_cast_choice_2",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedImpulseAccess3Spec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
}

pub fn parse_fixed_impulse_access_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedImpulseAccess3Spec> {
    parse_strict_typed(
        schema_version,
        node,
        FIXED_IMPULSE_ACCESS_3_KEYS,
        ("op", "fixed_impulse_access"),
        "fixed_impulse_access_3",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectionFromEverythingUntilNextTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_protection_from_everything_until_next_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProtectionFromEverythingUntilNextTurnSpec> {
    parse_strict_typed(
        schema_version,
        node,
        PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEYS,
        ("op", "protection_from_everything_until_next_turn"),
        "protection_from_everything_until_next_turn",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetCombatDamageMultiplierSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_grant_target_combat_damage_multiplier_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantTargetCombatDamageMultiplierSpec> {
    parse_strict_typed(
        schema_version,
        node,
        GRANT_TARGET_COMBAT_DAMAGE_MULTIPLIER_KEYS,
        ("op", "grant_target_combat_damage_multiplier"),
        "grant_target_combat_damage_multiplier",
    )
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 specs)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_bulk_2_9_04_batch_01() {
        let node = json!({"card_limit": 4, "cards": "$target_group.cards", "op": "shuffle_target_player_selected_graveyard", "player": "$target_group.player.0", "schema_version": 1});
        assert!(parse_shuffle_target_player_selected_graveyard_spec(6, &node).is_ok(), "shuffle_target_player_selected_graveyard should parse");
        let node = json!({"designation": "number_one_to_ten", "event": "zone.change", "handler_id": "replacement.zone.entry-number-designation.v1", "schema_version": 1});
        assert!(parse_replacement_zone_entry_number_designation_v1_spec(6, &node).is_ok(), "replacement.zone.entry-number-designation.v1 should parse");
        let node = json!({"op": "schedule_turn_skip", "player": "$target.0", "spec": {"boundary": "combat", "count": 1, "scope": "all_of_next_turn"}});
        assert!(parse_schedule_turn_skip_spec(6, &node).is_ok(), "schedule_turn_skip should parse");
        let node = json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]});
        assert!(parse_add_types_until_end_of_turn_spec(6, &node).is_ok(), "add_types_until_end_of_turn should parse");
        let node = json!({"count": 1, "duration": "until_end_of_turn", "op": "fixed_impulse_access", "player": "$controller"});
        assert!(parse_fixed_impulse_access_spec(6, &node).is_ok(), "fixed_impulse_access should parse");
        let node = json!({"card": "$target.0", "destination": "library", "graveyard_library_target_version": 1, "op": "move", "position": "top"});
        assert!(parse_move_spec_id_spec(6, &node).is_ok(), "move should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_02() {
        let node = json!({"amount": 3, "op": "drain_each_opponent"});
        assert!(parse_drain_each_opponent_spec(6, &node).is_ok(), "drain_each_opponent should parse");
        let node = json!({"count": 1, "op": "scry", "player": "$controller"});
        assert!(parse_scry_spec(6, &node).is_ok(), "scry should parse");
        let node = json!({"event": "zone.change", "handler_id": "replacement.zone.linked-graveyard-exile.v2", "schema_version": 2});
        assert!(parse_replacement_zone_linked_graveyard_exile_v2_spec(6, &node).is_ok(), "replacement.zone.linked-graveyard-exile.v2 should parse");
        let node = json!({"following_declaration_rule": {"duration": "until_next_turn", "restriction": "cant_block"}, "op": "goad", "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_controllers": ["$controller"], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 3});
        assert!(parse_goad_spec(6, &node).is_ok(), "goad should parse");
        let node = json!({"exile_self_and_nonflying_attacker": {"source": "$source.zone_object", "target": "$target.0"}, "exile_self_and_nonflying_attacker_version": 1, "op": "exile_self_and_nonflying_attacker"});
        assert!(parse_exile_self_and_nonflying_attacker_spec(6, &node).is_ok(), "exile_self_and_nonflying_attacker should parse");
        let node = json!({"madness": {"ability_id": "ab2", "cost_text": "{U}", "kind": "madness", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0}, "oracle_line": "Madness {U} (If you discard this card, discard it into exile. When you do, cast it for its madness cost or put it into your graveyard.)", "schema_version": 1}, "op": "madness_cast_choice"});
        assert!(parse_madness_cast_choice_spec(6, &node).is_ok(), "madness_cast_choice should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_03() {
        let node = json!({"actor": "$controller", "count": 1, "op": "discard_random_cards", "players": ["$context.player"]});
        assert!(parse_discard_random_cards_spec(6, &node).is_ok(), "discard_random_cards should parse");
        let node = json!({"op": "proliferate", "proliferate_order_version": 1});
        assert!(parse_proliferate_spec(6, &node).is_ok(), "proliferate should parse");
        let node = json!({"card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1}, "destination": "hand", "op": "move"});
        assert!(parse_move_spec_id_2_spec(6, &node).is_ok(), "move should parse");
        let node = json!({"op": "reveal_hand_draw_per_match", "reveal_hand_draw_per_match": {"color": "G", "controller": "$controller", "land_subtype": "Forest", "target": "$target.0"}, "reveal_hand_draw_per_match_version": 1, "target": "$target.0"});
        assert!(parse_reveal_hand_draw_per_match_spec(6, &node).is_ok(), "reveal_hand_draw_per_match should parse");
        let node = json!({"card": "$target.0", "destination": "library", "op": "move", "position": "top"});
        assert!(parse_move_spec_id_3_spec(6, &node).is_ok(), "move should parse");
        let node = json!({"count": 1, "op": "scry", "player": "$controller"});
        assert!(parse_scry_2_spec(6, &node).is_ok(), "scry should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_04() {
        let node = json!({"battlefield_controller": "actor", "battlefield_tapped": false, "cards": "$targets", "maximum_targets": 2, "op": "reanimate_targets", "schema_version": 3});
        assert!(parse_reanimate_targets_spec(6, &node).is_ok(), "reanimate_targets should parse");
        let node = json!({"card": "$target.0", "destination": "library", "op": "move", "position": "bottom"});
        assert!(parse_move_spec_id_4_spec(6, &node).is_ok(), "move should parse");
        let node = json!({"amount": {"amount": "actual_current_turn_life_lost", "kind": "per_player_public_query_life_loss_amount", "relation": "controller_opponents", "schema_version": 4}, "op": "lose_life_each_opponent"});
        assert!(parse_lose_life_each_opponent_spec(6, &node).is_ok(), "lose_life_each_opponent should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.controlled-enchantment-animation.v1", "schema_version": 1, "source_condition": {"amount": 5, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}});
        assert!(parse_continuous_characteristics_controlled_enchantment_animation_v1_spec(6, &node).is_ok(), "continuous.characteristics.controlled-enchantment-animation.v1 should parse");
        let node = json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]});
        assert!(parse_add_types_until_end_of_turn_2_spec(6, &node).is_ok(), "add_types_until_end_of_turn should parse");
        let node = json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]});
        assert!(parse_add_types_until_end_of_turn_3_spec(6, &node).is_ok(), "add_types_until_end_of_turn should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_05() {
        let node = json!({"card": "$context.card", "destination": "hand", "expected_object_identity": "$context.discarded_logical_object_id", "from": "$context.to", "op": "move_if_in_zone"});
        assert!(parse_move_if_in_zone_spec(6, &node).is_ok(), "move_if_in_zone should parse");
        let node = json!({"count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"});
        assert!(parse_fixed_impulse_access_2_spec(6, &node).is_ok(), "fixed_impulse_access should parse");
        let node = json!({"op": "crown_of_empires_tap_or_steal", "player": "$controller", "version": 1});
        assert!(parse_crown_of_empires_tap_or_steal_spec(6, &node).is_ok(), "crown_of_empires_tap_or_steal should parse");
        let node = json!({"actor": "$controller", "op": "discard_whole_hands", "players": ["$controller"]});
        assert!(parse_discard_whole_hands_spec(6, &node).is_ok(), "discard_whole_hands should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.granted-land-count-base.v1", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1});
        assert!(parse_continuous_characteristics_granted_land_count_base_v1_spec(6, &node).is_ok(), "continuous.characteristics.granted-land-count-base.v1 should parse");
        let node = json!({"characteristics": {"colors": ["R"], "power": "1", "toughness": "1", "type_line": "Creature — Warrior"}, "name": "Warrior", "op": "choose_attacking_token_destinations", "player": "$controller", "quantity": 2});
        assert!(parse_choose_attacking_token_destinations_spec(6, &node).is_ok(), "choose_attacking_token_destinations should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_06() {
        let node = json!({"count": 3, "op": "scry", "player": "$controller"});
        assert!(parse_scry_3_spec(6, &node).is_ok(), "scry should parse");
        let node = json!({"op": "unattach", "source": "$source.zone_object"});
        assert!(parse_unattach_spec(6, &node).is_ok(), "unattach should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "rule.player.match-outcome-restriction.v1", "kind": "controller_cannot_lose", "schema_version": 1});
        assert!(parse_rule_player_match_outcome_restriction_v1_spec(6, &node).is_ok(), "rule.player.match-outcome-restriction.v1 should parse");
        let node = json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]});
        assert!(parse_add_types_until_end_of_turn_4_spec(6, &node).is_ok(), "add_types_until_end_of_turn should parse");
        let node = json!({"actor": "$controller", "op": "discard_whole_hands", "players": "all"});
        assert!(parse_discard_whole_hands_2_spec(6, &node).is_ok(), "discard_whole_hands should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_07() {
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked-color-protection.v1", "schema_version": 1});
        assert!(parse_continuous_characteristics_linked_color_protection_v1_spec(6, &node).is_ok(), "continuous.characteristics.linked-color-protection.v1 should parse");
        let node = json!({"card": "$source.zone_object", "op": "harness"});
        assert!(parse_harness_spec(6, &node).is_ok(), "harness should parse");
        let node = json!({"entered_identity": "$context.card_object_identity", "entered_ref": "$context.card", "mode": "other_entry", "op": "offer_soulbond_pair", "player": "$controller", "source_identity": "$context.source_logical_object_id", "source_ref": "$source"});
        assert!(parse_offer_soulbond_pair_spec(6, &node).is_ok(), "offer_soulbond_pair should parse");
        let node = json!({"card": "$source.zone_object", "op": "harness"});
        assert!(parse_harness_2_spec(6, &node).is_ok(), "harness should parse");
        let node = json!({"end_step_damaged_opponent_counter": {"amount": 1, "controller": "$controller", "counter_name": "+1/+1", "require_combat": false}, "end_step_damaged_opponent_counter_version": 1, "op": "put_self_counter_if_damaged_opponent_this_turn"});
        assert!(parse_put_self_counter_if_damaged_opponent_this_turn_spec(6, &node).is_ok(), "put_self_counter_if_damaged_opponent_this_turn should parse");
    }

    #[test]
    fn parses_bulk_2_9_04_batch_08() {
        let node = json!({"card": "$target.0", "destination": "library", "op": "move", "position": "top"});
        assert!(parse_move_spec_id_5_spec(6, &node).is_ok(), "move should parse");
        let node = json!({"madness": {"ability_id": "ab1", "cost_text": "{1}{B}", "kind": "madness", "line_index": 0, "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Madness {1}{B} (If you discard this card, discard it into exile. When you do, cast it for its madness cost or put it into your graveyard.)", "schema_version": 1}, "op": "madness_cast_choice"});
        assert!(parse_madness_cast_choice_2_spec(6, &node).is_ok(), "madness_cast_choice should parse");
        let node = json!({"count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"});
        assert!(parse_fixed_impulse_access_3_spec(6, &node).is_ok(), "fixed_impulse_access should parse");
        let node = json!({"op": "protection_from_everything_until_next_turn", "player": "$controller", "schema_version": 4, "source": "$stack"});
        assert!(parse_protection_from_everything_until_next_turn_spec(6, &node).is_ok(), "protection_from_everything_until_next_turn should parse");
        let node = json!({"card": "$target.0", "op": "grant_target_combat_damage_multiplier", "schema_version": 1});
        assert!(parse_grant_target_combat_damage_multiplier_spec(6, &node).is_ok(), "grant_target_combat_damage_multiplier should parse");
    }

    #[test]
    fn rejects_pre_v6_schema_version_for_all_45_specs() {
        assert!(parse_shuffle_target_player_selected_graveyard_spec(5, &json!({"card_limit": 4, "cards": "$target_group.cards", "op": "shuffle_target_player_selected_graveyard", "player": "$target_group.player.0", "schema_version": 1})).is_err());
        assert!(parse_replacement_zone_entry_number_designation_v1_spec(5, &json!({"designation": "number_one_to_ten", "event": "zone.change", "handler_id": "replacement.zone.entry-number-designation.v1", "schema_version": 1})).is_err());
        assert!(parse_schedule_turn_skip_spec(5, &json!({"op": "schedule_turn_skip", "player": "$target.0", "spec": {"boundary": "combat", "count": 1, "scope": "all_of_next_turn"}})).is_err());
        assert!(parse_add_types_until_end_of_turn_spec(5, &json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_fixed_impulse_access_spec(5, &json!({"count": 1, "duration": "until_end_of_turn", "op": "fixed_impulse_access", "player": "$controller"})).is_err());
        assert!(parse_move_spec_id_spec(5, &json!({"card": "$target.0", "destination": "library", "graveyard_library_target_version": 1, "op": "move", "position": "top"})).is_err());
        assert!(parse_drain_each_opponent_spec(5, &json!({"amount": 3, "op": "drain_each_opponent"})).is_err());
        assert!(parse_scry_spec(5, &json!({"count": 1, "op": "scry", "player": "$controller"})).is_err());
        assert!(parse_replacement_zone_linked_graveyard_exile_v2_spec(5, &json!({"event": "zone.change", "handler_id": "replacement.zone.linked-graveyard-exile.v2", "schema_version": 2})).is_err());
        assert!(parse_goad_spec(5, &json!({"following_declaration_rule": {"duration": "until_next_turn", "restriction": "cant_block"}, "op": "goad", "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_controllers": ["$controller"], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 3})).is_err());
        assert!(parse_exile_self_and_nonflying_attacker_spec(5, &json!({"exile_self_and_nonflying_attacker": {"source": "$source.zone_object", "target": "$target.0"}, "exile_self_and_nonflying_attacker_version": 1, "op": "exile_self_and_nonflying_attacker"})).is_err());
        assert!(parse_madness_cast_choice_spec(5, &json!({"madness": {"ability_id": "ab2", "cost_text": "{U}", "kind": "madness", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0}, "oracle_line": "Madness {U} (If you discard this card, discard it into exile. When you do, cast it for its madness cost or put it into your graveyard.)", "schema_version": 1}, "op": "madness_cast_choice"})).is_err());
        assert!(parse_discard_random_cards_spec(5, &json!({"actor": "$controller", "count": 1, "op": "discard_random_cards", "players": ["$context.player"]})).is_err());
        assert!(parse_proliferate_spec(5, &json!({"op": "proliferate", "proliferate_order_version": 1})).is_err());
        assert!(parse_move_spec_id_2_spec(5, &json!({"card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1}, "destination": "hand", "op": "move"})).is_err());
        assert!(parse_reveal_hand_draw_per_match_spec(5, &json!({"op": "reveal_hand_draw_per_match", "reveal_hand_draw_per_match": {"color": "G", "controller": "$controller", "land_subtype": "Forest", "target": "$target.0"}, "reveal_hand_draw_per_match_version": 1, "target": "$target.0"})).is_err());
        assert!(parse_move_spec_id_3_spec(5, &json!({"card": "$target.0", "destination": "library", "op": "move", "position": "top"})).is_err());
        assert!(parse_scry_2_spec(5, &json!({"count": 1, "op": "scry", "player": "$controller"})).is_err());
        assert!(parse_reanimate_targets_spec(5, &json!({"battlefield_controller": "actor", "battlefield_tapped": false, "cards": "$targets", "maximum_targets": 2, "op": "reanimate_targets", "schema_version": 3})).is_err());
        assert!(parse_move_spec_id_4_spec(5, &json!({"card": "$target.0", "destination": "library", "op": "move", "position": "bottom"})).is_err());
        assert!(parse_lose_life_each_opponent_spec(5, &json!({"amount": {"amount": "actual_current_turn_life_lost", "kind": "per_player_public_query_life_loss_amount", "relation": "controller_opponents", "schema_version": 4}, "op": "lose_life_each_opponent"})).is_err());
        assert!(parse_continuous_characteristics_controlled_enchantment_animation_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.controlled-enchantment-animation.v1", "schema_version": 1, "source_condition": {"amount": 5, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}})).is_err());
        assert!(parse_add_types_until_end_of_turn_2_spec(5, &json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_add_types_until_end_of_turn_3_spec(5, &json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_move_if_in_zone_spec(5, &json!({"card": "$context.card", "destination": "hand", "expected_object_identity": "$context.discarded_logical_object_id", "from": "$context.to", "op": "move_if_in_zone"})).is_err());
        assert!(parse_fixed_impulse_access_2_spec(5, &json!({"count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"})).is_err());
        assert!(parse_crown_of_empires_tap_or_steal_spec(5, &json!({"op": "crown_of_empires_tap_or_steal", "player": "$controller", "version": 1})).is_err());
        assert!(parse_discard_whole_hands_spec(5, &json!({"actor": "$controller", "op": "discard_whole_hands", "players": ["$controller"]})).is_err());
        assert!(parse_continuous_characteristics_granted_land_count_base_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.granted-land-count-base.v1", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1})).is_err());
        assert!(parse_choose_attacking_token_destinations_spec(5, &json!({"characteristics": {"colors": ["R"], "power": "1", "toughness": "1", "type_line": "Creature — Warrior"}, "name": "Warrior", "op": "choose_attacking_token_destinations", "player": "$controller", "quantity": 2})).is_err());
        assert!(parse_scry_3_spec(5, &json!({"count": 3, "op": "scry", "player": "$controller"})).is_err());
        assert!(parse_unattach_spec(5, &json!({"op": "unattach", "source": "$source.zone_object"})).is_err());
        assert!(parse_rule_player_match_outcome_restriction_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "rule.player.match-outcome-restriction.v1", "kind": "controller_cannot_lose", "schema_version": 1})).is_err());
        assert!(parse_add_types_until_end_of_turn_4_spec(5, &json!({"card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_discard_whole_hands_2_spec(5, &json!({"actor": "$controller", "op": "discard_whole_hands", "players": "all"})).is_err());
        assert!(parse_continuous_characteristics_linked_color_protection_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked-color-protection.v1", "schema_version": 1})).is_err());
        assert!(parse_harness_spec(5, &json!({"card": "$source.zone_object", "op": "harness"})).is_err());
        assert!(parse_offer_soulbond_pair_spec(5, &json!({"entered_identity": "$context.card_object_identity", "entered_ref": "$context.card", "mode": "other_entry", "op": "offer_soulbond_pair", "player": "$controller", "source_identity": "$context.source_logical_object_id", "source_ref": "$source"})).is_err());
        assert!(parse_harness_2_spec(5, &json!({"card": "$source.zone_object", "op": "harness"})).is_err());
        assert!(parse_put_self_counter_if_damaged_opponent_this_turn_spec(5, &json!({"end_step_damaged_opponent_counter": {"amount": 1, "controller": "$controller", "counter_name": "+1/+1", "require_combat": false}, "end_step_damaged_opponent_counter_version": 1, "op": "put_self_counter_if_damaged_opponent_this_turn"})).is_err());
        assert!(parse_move_spec_id_5_spec(5, &json!({"card": "$target.0", "destination": "library", "op": "move", "position": "top"})).is_err());
        assert!(parse_madness_cast_choice_2_spec(5, &json!({"madness": {"ability_id": "ab1", "cost_text": "{1}{B}", "kind": "madness", "line_index": 0, "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Madness {1}{B} (If you discard this card, discard it into exile. When you do, cast it for its madness cost or put it into your graveyard.)", "schema_version": 1}, "op": "madness_cast_choice"})).is_err());
        assert!(parse_fixed_impulse_access_3_spec(5, &json!({"count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"})).is_err());
        assert!(parse_protection_from_everything_until_next_turn_spec(5, &json!({"op": "protection_from_everything_until_next_turn", "player": "$controller", "schema_version": 4, "source": "$stack"})).is_err());
        assert!(parse_grant_target_combat_damage_multiplier_spec(5, &json!({"card": "$target.0", "op": "grant_target_combat_damage_multiplier", "schema_version": 1})).is_err());
    }

    #[test]
    fn rejects_unknown_keys_for_all_45_specs() {
        assert!(parse_shuffle_target_player_selected_graveyard_spec(6, &json!({"__unexpected_w8t_field__": true, "card_limit": 4, "cards": "$target_group.cards", "op": "shuffle_target_player_selected_graveyard", "player": "$target_group.player.0", "schema_version": 1})).is_err());
        assert!(parse_replacement_zone_entry_number_designation_v1_spec(6, &json!({"__unexpected_w8t_field__": true, "designation": "number_one_to_ten", "event": "zone.change", "handler_id": "replacement.zone.entry-number-designation.v1", "schema_version": 1})).is_err());
        assert!(parse_schedule_turn_skip_spec(6, &json!({"__unexpected_w8t_field__": true, "op": "schedule_turn_skip", "player": "$target.0", "spec": {"boundary": "combat", "count": 1, "scope": "all_of_next_turn"}})).is_err());
        assert!(parse_add_types_until_end_of_turn_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_fixed_impulse_access_spec(6, &json!({"__unexpected_w8t_field__": true, "count": 1, "duration": "until_end_of_turn", "op": "fixed_impulse_access", "player": "$controller"})).is_err());
        assert!(parse_move_spec_id_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$target.0", "destination": "library", "graveyard_library_target_version": 1, "op": "move", "position": "top"})).is_err());
        assert!(parse_drain_each_opponent_spec(6, &json!({"__unexpected_w8t_field__": true, "amount": 3, "op": "drain_each_opponent"})).is_err());
        assert!(parse_scry_spec(6, &json!({"__unexpected_w8t_field__": true, "count": 1, "op": "scry", "player": "$controller"})).is_err());
        assert!(parse_replacement_zone_linked_graveyard_exile_v2_spec(6, &json!({"__unexpected_w8t_field__": true, "event": "zone.change", "handler_id": "replacement.zone.linked-graveyard-exile.v2", "schema_version": 2})).is_err());
        assert!(parse_goad_spec(6, &json!({"__unexpected_w8t_field__": true, "following_declaration_rule": {"duration": "until_next_turn", "restriction": "cant_block"}, "op": "goad", "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_controllers": ["$controller"], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 3})).is_err());
        assert!(parse_exile_self_and_nonflying_attacker_spec(6, &json!({"__unexpected_w8t_field__": true, "exile_self_and_nonflying_attacker": {"source": "$source.zone_object", "target": "$target.0"}, "exile_self_and_nonflying_attacker_version": 1, "op": "exile_self_and_nonflying_attacker"})).is_err());
        assert!(parse_madness_cast_choice_spec(6, &json!({"__unexpected_w8t_field__": true, "madness": {"ability_id": "ab2", "cost_text": "{U}", "kind": "madness", "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0}, "oracle_line": "Madness {U} (If you discard this card, discard it into exile. When you do, cast it for its madness cost or put it into your graveyard.)", "schema_version": 1}, "op": "madness_cast_choice"})).is_err());
        assert!(parse_discard_random_cards_spec(6, &json!({"__unexpected_w8t_field__": true, "actor": "$controller", "count": 1, "op": "discard_random_cards", "players": ["$context.player"]})).is_err());
        assert!(parse_proliferate_spec(6, &json!({"__unexpected_w8t_field__": true, "op": "proliferate", "proliferate_order_version": 1})).is_err());
        assert!(parse_move_spec_id_2_spec(6, &json!({"__unexpected_w8t_field__": true, "card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1}, "destination": "hand", "op": "move"})).is_err());
        assert!(parse_reveal_hand_draw_per_match_spec(6, &json!({"__unexpected_w8t_field__": true, "op": "reveal_hand_draw_per_match", "reveal_hand_draw_per_match": {"color": "G", "controller": "$controller", "land_subtype": "Forest", "target": "$target.0"}, "reveal_hand_draw_per_match_version": 1, "target": "$target.0"})).is_err());
        assert!(parse_move_spec_id_3_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$target.0", "destination": "library", "op": "move", "position": "top"})).is_err());
        assert!(parse_scry_2_spec(6, &json!({"__unexpected_w8t_field__": true, "count": 1, "op": "scry", "player": "$controller"})).is_err());
        assert!(parse_reanimate_targets_spec(6, &json!({"__unexpected_w8t_field__": true, "battlefield_controller": "actor", "battlefield_tapped": false, "cards": "$targets", "maximum_targets": 2, "op": "reanimate_targets", "schema_version": 3})).is_err());
        assert!(parse_move_spec_id_4_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$target.0", "destination": "library", "op": "move", "position": "bottom"})).is_err());
        assert!(parse_lose_life_each_opponent_spec(6, &json!({"__unexpected_w8t_field__": true, "amount": {"amount": "actual_current_turn_life_lost", "kind": "per_player_public_query_life_loss_amount", "relation": "controller_opponents", "schema_version": 4}, "op": "lose_life_each_opponent"})).is_err());
        assert!(parse_continuous_characteristics_controlled_enchantment_animation_v1_spec(6, &json!({"__unexpected_w8t_field__": true, "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.controlled-enchantment-animation.v1", "schema_version": 1, "source_condition": {"amount": 5, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}})).is_err());
        assert!(parse_add_types_until_end_of_turn_2_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_add_types_until_end_of_turn_3_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_move_if_in_zone_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$context.card", "destination": "hand", "expected_object_identity": "$context.discarded_logical_object_id", "from": "$context.to", "op": "move_if_in_zone"})).is_err());
        assert!(parse_fixed_impulse_access_2_spec(6, &json!({"__unexpected_w8t_field__": true, "count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"})).is_err());
        assert!(parse_crown_of_empires_tap_or_steal_spec(6, &json!({"__unexpected_w8t_field__": true, "op": "crown_of_empires_tap_or_steal", "player": "$controller", "version": 1})).is_err());
        assert!(parse_discard_whole_hands_spec(6, &json!({"__unexpected_w8t_field__": true, "actor": "$controller", "op": "discard_whole_hands", "players": ["$controller"]})).is_err());
        assert!(parse_continuous_characteristics_granted_land_count_base_v1_spec(6, &json!({"__unexpected_w8t_field__": true, "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.granted-land-count-base.v1", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1})).is_err());
        assert!(parse_choose_attacking_token_destinations_spec(6, &json!({"__unexpected_w8t_field__": true, "characteristics": {"colors": ["R"], "power": "1", "toughness": "1", "type_line": "Creature — Warrior"}, "name": "Warrior", "op": "choose_attacking_token_destinations", "player": "$controller", "quantity": 2})).is_err());
        assert!(parse_scry_3_spec(6, &json!({"__unexpected_w8t_field__": true, "count": 3, "op": "scry", "player": "$controller"})).is_err());
        assert!(parse_unattach_spec(6, &json!({"__unexpected_w8t_field__": true, "op": "unattach", "source": "$source.zone_object"})).is_err());
        assert!(parse_rule_player_match_outcome_restriction_v1_spec(6, &json!({"__unexpected_w8t_field__": true, "event": "characteristics.evaluate", "handler_id": "rule.player.match-outcome-restriction.v1", "kind": "controller_cannot_lose", "schema_version": 1})).is_err());
        assert!(parse_add_types_until_end_of_turn_4_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$source.zone_object", "op": "add_types_until_end_of_turn", "types": ["Artifact", "Creature"]})).is_err());
        assert!(parse_discard_whole_hands_2_spec(6, &json!({"__unexpected_w8t_field__": true, "actor": "$controller", "op": "discard_whole_hands", "players": "all"})).is_err());
        assert!(parse_continuous_characteristics_linked_color_protection_v1_spec(6, &json!({"__unexpected_w8t_field__": true, "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked-color-protection.v1", "schema_version": 1})).is_err());
        assert!(parse_harness_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$source.zone_object", "op": "harness"})).is_err());
        assert!(parse_offer_soulbond_pair_spec(6, &json!({"__unexpected_w8t_field__": true, "entered_identity": "$context.card_object_identity", "entered_ref": "$context.card", "mode": "other_entry", "op": "offer_soulbond_pair", "player": "$controller", "source_identity": "$context.source_logical_object_id", "source_ref": "$source"})).is_err());
        assert!(parse_harness_2_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$source.zone_object", "op": "harness"})).is_err());
        assert!(parse_put_self_counter_if_damaged_opponent_this_turn_spec(6, &json!({"__unexpected_w8t_field__": true, "end_step_damaged_opponent_counter": {"amount": 1, "controller": "$controller", "counter_name": "+1/+1", "require_combat": false}, "end_step_damaged_opponent_counter_version": 1, "op": "put_self_counter_if_damaged_opponent_this_turn"})).is_err());
        assert!(parse_move_spec_id_5_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$target.0", "destination": "library", "op": "move", "position": "top"})).is_err());
        assert!(parse_madness_cast_choice_2_spec(6, &json!({"__unexpected_w8t_field__": true, "madness": {"ability_id": "ab1", "cost_text": "{1}{B}", "kind": "madness", "line_index": 0, "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "Madness {1}{B} (If you discard this card, discard it into exile. When you do, cast it for its madness cost or put it into your graveyard.)", "schema_version": 1}, "op": "madness_cast_choice"})).is_err());
        assert!(parse_fixed_impulse_access_3_spec(6, &json!({"__unexpected_w8t_field__": true, "count": 1, "duration": "until_next_end_step", "op": "fixed_impulse_access", "player": "$controller"})).is_err());
        assert!(parse_protection_from_everything_until_next_turn_spec(6, &json!({"__unexpected_w8t_field__": true, "op": "protection_from_everything_until_next_turn", "player": "$controller", "schema_version": 4, "source": "$stack"})).is_err());
        assert!(parse_grant_target_combat_damage_multiplier_spec(6, &json!({"__unexpected_w8t_field__": true, "card": "$target.0", "op": "grant_target_combat_damage_multiplier", "schema_version": 1})).is_err());
    }
}
