//! W8_HOOKLIST:
//! Additive Wave 8S MEGA-BATCH zero-compile submodule covering 40 distinct
//! uncovered `blocked_native` `2_9` / `singleton` handler families starting with
//! `continuous.` / `permission.` / `replacement.` mined from
//! `np_project_v6_wave7_final/results.jsonl` (not yet present in any `w8_*.rs`),
//! joined against `corpus_enriched_jsonl` (211/211 unique cards matched; see
//! `w8_reports/w8s_12_p2_legacy_d.json`).
//!
//! Covered families (40 distinct handler_ids, 211 unique cards):
//!  1. `continuous.attached.qualified-characteristics.v1` (9 cards) -> `ContinuousAttachedQualifiedCharacteristicsV1Spec`
//!  2. `permission.action.library-top-action.v2` (9 cards) -> `PermissionActionLibraryTopActionV2Spec`
//!  3. `replacement.zone.linked-entry-opponent.v1` (9 cards) -> `ReplacementZoneLinkedEntryOpponentV1Spec`
//!  4. `replacement.zone.tribute-entry.v1` (9 cards) -> `ReplacementZoneTributeEntryV1Spec`
//!  5. `replacement.zone.amplify-entry.v1` (8 cards) -> `ReplacementZoneAmplifyEntryV1Spec`
//!  6. `continuous.anthem.source-counter-query.v3` (7 cards) -> `ContinuousAnthemSourceCounterQueryV3Spec`
//!  7. `continuous.characteristics.fixed-public-setting.v2` (7 cards) -> `ContinuousCharacteristicsFixedPublicSettingV2Spec`
//!  8. `permission.action.additional-land-play.v1` (7 cards) -> `PermissionActionAdditionalLandPlayV1Spec`
//!  9. `replacement.zone.entry-copy.v1` (7 cards) -> `ReplacementZoneEntryCopyV1Spec`
//! 10. `continuous.ability.public-state-color-grant.v1` (6 cards) -> `ContinuousAbilityPublicStateColorGrantV1Spec`
//! 11. `continuous.characteristics.composite-grant.v1` (6 cards) -> `ContinuousCharacteristicsCompositeGrantV1Spec`
//! 12. `continuous.characteristics.type-replacement-grant.v2` (6 cards) -> `ContinuousCharacteristicsTypeReplacementGrantV2Spec`
//! 13. `permission.action.opening-hand-reveal.v1` (6 cards) -> `PermissionActionOpeningHandRevealV1Spec`
//! 14. `permission.cast.self-graveyard-fixed-payment.v1` (6 cards) -> `PermissionCastSelfGraveyardFixedPaymentV1Spec`
//! 15. `permission.cast.source-once-own-turn.v1` (6 cards) -> `PermissionCastSourceOnceOwnTurnV1Spec`
//! 16. `replacement.zone.initial_day.v1` (6 cards) -> `ReplacementZoneInitialDayV1Spec`
//! 17. `replacement.zone.riot-entry-choice.v1` (6 cards) -> `ReplacementZoneRiotEntryChoiceV1Spec`
//! 18. `continuous.attached.source-chosen-color-protection.v1` (5 cards) -> `ContinuousAttachedSourceChosenColorProtectionV1Spec`
//! 19. `continuous.characteristics.subtype-composite-grant.v3` (5 cards) -> `ContinuousCharacteristicsSubtypeCompositeGrantV3Spec`
//! 20. `continuous.defender-permission.public-state.v1` (5 cards) -> `ContinuousDefenderPermissionPublicStateV1Spec`
//! 21. `permission.action.hand-visibility.v1` (5 cards) -> `PermissionActionHandVisibilityV1Spec`
//! 22. `permission.action.land-play-own-graveyard.v1` (5 cards) -> `PermissionActionLandPlayOwnGraveyardV1Spec`
//! 23. `permission.cast.mana-surcharge-flash.v1` (5 cards) -> `PermissionCastManaSurchargeFlashV1Spec`
//! 24. `replacement.damage.redirect-to-source.v1` (5 cards) -> `ReplacementDamageRedirectToSourceV1Spec`
//! 25. `replacement.zone.entry-basic-land-sacrifice.v1` (5 cards) -> `ReplacementZoneEntryBasicLandSacrificeV1Spec`
//! 26. `replacement.zone.kicked-entry.v1` (5 cards) -> `ReplacementZoneKickedEntryV1Spec`
//! 27. `replacement.zone.self-graveyard-library-shuffle.v1` (5 cards) -> `ReplacementZoneSelfGraveyardLibraryShuffleV1Spec`
//! 28. `continuous.characteristics.artifact-equipment-conversion.v1` (4 cards) -> `ContinuousCharacteristicsArtifactEquipmentConversionV1Spec`
//! 29. `continuous.characteristics.self-chosen-subtype.v1` (4 cards) -> `ContinuousCharacteristicsSelfChosenSubtypeV1Spec`
//! 30. `permission.action.library-search-rule.v1` (4 cards) -> `PermissionActionLibrarySearchRuleV1Spec`
//! 31. `permission.cast.self-zone-public-state.v1` (4 cards) -> `PermissionCastSelfZonePublicStateV1Spec`
//! 32. `replacement.zone.entry-self-chosen-subtype.v5` (4 cards) -> `ReplacementZoneEntrySelfChosenSubtypeV5Spec`
//! 33. `replacement.zone.linked-entry-player.v2` (4 cards) -> `ReplacementZoneLinkedEntryPlayerV2Spec`
//! 34. `continuous.ability.fixed-query-protection-grant.v2` (3 cards) -> `ContinuousAbilityFixedQueryProtectionGrantV2Spec`
//! 35. `continuous.basic_land_type.add_all_lands.v1` (3 cards) -> `ContinuousBasicLandTypeAddAllLandsV1Spec`
//! 36. `continuous.characteristics.cross-zone-chosen-creature-type.v1` (3 cards) -> `ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec`
//! 37. `continuous.characteristics.enchanted-player.v1` (3 cards) -> `ContinuousCharacteristicsEnchantedPlayerV1Spec`
//! 38. `permission.action.activate-controlled-creature-as-haste.v1` (3 cards) -> `PermissionActionActivateControlledCreatureAsHasteV1Spec`
//! 39. `permission.action.additional-land-play.all-players.v1` (3 cards) -> `PermissionActionAdditionalLandPlayAllPlayersV1Spec`
//! 40. `permission.attack.defender-current-numeric.v1` (3 cards) -> `PermissionAttackDefenderCurrentNumericV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_p2_legacy_d;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch (continuous / permission / replacement) when `ctx.schema_version >= 6`:
//!      - "continuous.attached.qualified-characteristics.v1" => super::w8_p2_legacy_d::parse_continuous_attached_qualified_characteristics_v1_spec(ctx.schema_version, node)
//!      - "permission.action.library-top-action.v2" => super::w8_p2_legacy_d::parse_permission_action_library_top_action_v2_spec(ctx.schema_version, node)
//!      - "replacement.zone.linked-entry-opponent.v1" => super::w8_p2_legacy_d::parse_replacement_zone_linked_entry_opponent_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.tribute-entry.v1" => super::w8_p2_legacy_d::parse_replacement_zone_tribute_entry_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.amplify-entry.v1" => super::w8_p2_legacy_d::parse_replacement_zone_amplify_entry_v1_spec(ctx.schema_version, node)
//!      - "continuous.anthem.source-counter-query.v3" => super::w8_p2_legacy_d::parse_continuous_anthem_source_counter_query_v3_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-setting.v2" => super::w8_p2_legacy_d::parse_continuous_characteristics_fixed_public_setting_v2_spec(ctx.schema_version, node)
//!      - "permission.action.additional-land-play.v1" => super::w8_p2_legacy_d::parse_permission_action_additional_land_play_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-copy.v1" => super::w8_p2_legacy_d::parse_replacement_zone_entry_copy_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.public-state-color-grant.v1" => super::w8_p2_legacy_d::parse_continuous_ability_public_state_color_grant_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.composite-grant.v1" => super::w8_p2_legacy_d::parse_continuous_characteristics_composite_grant_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.type-replacement-grant.v2" => super::w8_p2_legacy_d::parse_continuous_characteristics_type_replacement_grant_v2_spec(ctx.schema_version, node)
//!      - "permission.action.opening-hand-reveal.v1" => super::w8_p2_legacy_d::parse_permission_action_opening_hand_reveal_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.self-graveyard-fixed-payment.v1" => super::w8_p2_legacy_d::parse_permission_cast_self_graveyard_fixed_payment_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.source-once-own-turn.v1" => super::w8_p2_legacy_d::parse_permission_cast_source_once_own_turn_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.initial_day.v1" => super::w8_p2_legacy_d::parse_replacement_zone_initial_day_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.riot-entry-choice.v1" => super::w8_p2_legacy_d::parse_replacement_zone_riot_entry_choice_v1_spec(ctx.schema_version, node)
//!      - "continuous.attached.source-chosen-color-protection.v1" => super::w8_p2_legacy_d::parse_continuous_attached_source_chosen_color_protection_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.subtype-composite-grant.v3" => super::w8_p2_legacy_d::parse_continuous_characteristics_subtype_composite_grant_v3_spec(ctx.schema_version, node)
//!      - "continuous.defender-permission.public-state.v1" => super::w8_p2_legacy_d::parse_continuous_defender_permission_public_state_v1_spec(ctx.schema_version, node)
//!      - "permission.action.hand-visibility.v1" => super::w8_p2_legacy_d::parse_permission_action_hand_visibility_v1_spec(ctx.schema_version, node)
//!      - "permission.action.land-play-own-graveyard.v1" => super::w8_p2_legacy_d::parse_permission_action_land_play_own_graveyard_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.mana-surcharge-flash.v1" => super::w8_p2_legacy_d::parse_permission_cast_mana_surcharge_flash_v1_spec(ctx.schema_version, node)
//!      - "replacement.damage.redirect-to-source.v1" => super::w8_p2_legacy_d::parse_replacement_damage_redirect_to_source_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-basic-land-sacrifice.v1" => super::w8_p2_legacy_d::parse_replacement_zone_entry_basic_land_sacrifice_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.kicked-entry.v1" => super::w8_p2_legacy_d::parse_replacement_zone_kicked_entry_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.self-graveyard-library-shuffle.v1" => super::w8_p2_legacy_d::parse_replacement_zone_self_graveyard_library_shuffle_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.artifact-equipment-conversion.v1" => super::w8_p2_legacy_d::parse_continuous_characteristics_artifact_equipment_conversion_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.self-chosen-subtype.v1" => super::w8_p2_legacy_d::parse_continuous_characteristics_self_chosen_subtype_v1_spec(ctx.schema_version, node)
//!      - "permission.action.library-search-rule.v1" => super::w8_p2_legacy_d::parse_permission_action_library_search_rule_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.self-zone-public-state.v1" => super::w8_p2_legacy_d::parse_permission_cast_self_zone_public_state_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-self-chosen-subtype.v5" => super::w8_p2_legacy_d::parse_replacement_zone_entry_self_chosen_subtype_v5_spec(ctx.schema_version, node)
//!      - "replacement.zone.linked-entry-player.v2" => super::w8_p2_legacy_d::parse_replacement_zone_linked_entry_player_v2_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-protection-grant.v2" => super::w8_p2_legacy_d::parse_continuous_ability_fixed_query_protection_grant_v2_spec(ctx.schema_version, node)
//!      - "continuous.basic_land_type.add_all_lands.v1" => super::w8_p2_legacy_d::parse_continuous_basic_land_type_add_all_lands_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.cross-zone-chosen-creature-type.v1" => super::w8_p2_legacy_d::parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.enchanted-player.v1" => super::w8_p2_legacy_d::parse_continuous_characteristics_enchanted_player_v1_spec(ctx.schema_version, node)
//!      - "permission.action.activate-controlled-creature-as-haste.v1" => super::w8_p2_legacy_d::parse_permission_action_activate_controlled_creature_as_haste_v1_spec(ctx.schema_version, node)
//!      - "permission.action.additional-land-play.all-players.v1" => super::w8_p2_legacy_d::parse_permission_action_additional_land_play_all_players_v1_spec(ctx.schema_version, node)
//!      - "permission.attack.defender-current-numeric.v1" => super::w8_p2_legacy_d::parse_permission_attack_defender_current_numeric_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_P2_LEGACY_D_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_P2_LEGACY_D_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_P2_LEGACY_D_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    if obj.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| obj.contains_key(*key))
}

fn expect_object<'a>(value: &'a Value, handler_id: &str) -> LoweringResult<&'a Map<String, Value>> {
    value.as_object().ok_or_else(|| {
        LoweringError::native(format!("{handler_id}: expected JSON object"))
    })
}

fn verify_handler_id(obj: &Map<String, Value>, expected: &str) -> LoweringResult<()> {
    let got = obj.get("handler_id").and_then(Value::as_str).unwrap_or("");
    if got != expected {
        return Err(LoweringError::native(format!(
            "expected handler_id `{expected}`, got `{got}`"
        )));
    }
    Ok(())
}

fn check_exact_keys(obj: &Map<String, Value>, expected: &[&str], handler_id: &str) -> LoweringResult<()> {
    if !has_exact_keys(obj, expected) {
        let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{handler_id}: unexpected keys {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn check_exact_keys_any(
    obj: &Map<String, Value>,
    primary: &[&str],
    alternate: &[&str],
    handler_id: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(obj, primary) && !has_exact_keys(obj, alternate) {
        let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{handler_id}: unexpected keys {got:?}, expected {primary:?} or {alternate:?}"
        )));
    }
    Ok(())
}

fn decode_strict<T: for<'de> Deserialize<'de>>(value: &Value, handler_id: &str) -> LoweringResult<T> {
    serde_json::from_value::<T>(value.clone()).map_err(|err| {
        LoweringError::native(format!("{handler_id}: strict decode failed: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Exact Key Tables (40 Families)
// ---------------------------------------------------------------------------

const CONTINUOUS_ATTACHED_QUALIFIED_CHARACTERISTICS_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "receiver_query", "schema_version"];
const PERMISSION_ACTION_LIBRARY_TOP_ACTION_V2_KEYS: &[&str] = &["event", "handler_id", "land_queries", "minimum_spell_mana_value", "qualifier", "schema_version", "spell_queries"];
const PERMISSION_ACTION_LIBRARY_TOP_ACTION_V2_ALT_KEYS: &[&str] = &["event", "handler_id", "land_queries", "qualifier", "schema_version", "spell_queries"];
const REPLACEMENT_ZONE_LINKED_ENTRY_OPPONENT_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_TRIBUTE_ENTRY_V1_KEYS: &[&str] = &["amount", "event", "handler_id", "link_id", "schema_version"];
const REPLACEMENT_ZONE_AMPLIFY_ENTRY_V1_KEYS: &[&str] = &["amplify", "event", "handler_id", "schema_version"];
const CONTINUOUS_ANTHEM_SOURCE_COUNTER_QUERY_V3_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V2_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const PERMISSION_ACTION_ADDITIONAL_LAND_PLAY_V1_KEYS: &[&str] = &["amount", "event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_ENTRY_COPY_V1_KEYS: &[&str] = &["copy", "event", "handler_id", "schema_version"];
const CONTINUOUS_ABILITY_PUBLIC_STATE_COLOR_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "set_colors", "source_condition", "target"];
const CONTINUOUS_CHARACTERISTICS_COMPOSITE_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const CONTINUOUS_CHARACTERISTICS_TYPE_REPLACEMENT_GRANT_V2_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const PERMISSION_ACTION_OPENING_HAND_REVEAL_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "requires_complete_card_program", "scheduled_result", "schema_version"];
const PERMISSION_CAST_SELF_GRAVEYARD_FIXED_PAYMENT_V1_KEYS: &[&str] = &["event", "handler_id", "payment", "requires_complete_card_program", "schema_version", "source_zone"];
const PERMISSION_CAST_SOURCE_ONCE_OWN_TURN_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const REPLACEMENT_ZONE_INITIAL_DAY_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_RIOT_ENTRY_CHOICE_V1_KEYS: &[&str] = &["alternative_keyword", "amount", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const CONTINUOUS_ATTACHED_SOURCE_CHOSEN_COLOR_PROTECTION_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "subject"];
const CONTINUOUS_CHARACTERISTICS_SUBTYPE_COMPOSITE_GRANT_V3_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const CONTINUOUS_DEFENDER_PERMISSION_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const PERMISSION_ACTION_HAND_VISIBILITY_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "scope"];
const PERMISSION_ACTION_LAND_PLAY_OWN_GRAVEYARD_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const PERMISSION_CAST_MANA_SURCHARGE_FLASH_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "surcharge"];
const REPLACEMENT_DAMAGE_REDIRECT_TO_SOURCE_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const REPLACEMENT_ZONE_ENTRY_BASIC_LAND_SACRIFICE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_untapped", "schema_version", "subtype"];
const REPLACEMENT_ZONE_ENTRY_BASIC_LAND_SACRIFICE_V1_ALT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "subtype"];
const REPLACEMENT_ZONE_KICKED_ENTRY_V1_KEYS: &[&str] = &["entry", "event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_SELF_GRAVEYARD_LIBRARY_SHUFFLE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_ARTIFACT_EQUIPMENT_CONVERSION_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const CONTINUOUS_CHARACTERISTICS_SELF_CHOSEN_SUBTYPE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version"];
const PERMISSION_ACTION_LIBRARY_SEARCH_RULE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "rule", "schema_version"];
const PERMISSION_CAST_SELF_ZONE_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition", "source_zone"];
const REPLACEMENT_ZONE_ENTRY_SELF_CHOSEN_SUBTYPE_V5_KEYS: &[&str] = &["designation", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const REPLACEMENT_ZONE_LINKED_ENTRY_PLAYER_V2_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const CONTINUOUS_ABILITY_FIXED_QUERY_PROTECTION_GRANT_V2_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const CONTINUOUS_BASIC_LAND_TYPE_ADD_ALL_LANDS_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version", "subtype_or_nontoken_creature"];
const CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_ALT_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_ENCHANTED_PLAYER_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const PERMISSION_ACTION_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const PERMISSION_ACTION_ADDITIONAL_LAND_PLAY_ALL_PLAYERS_V1_KEYS: &[&str] = &["amount", "event", "handler_id", "schema_version"];
const PERMISSION_ATTACK_DEFENDER_CURRENT_NUMERIC_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version", "source_condition"];

// ---------------------------------------------------------------------------
// Shared Nested Strict Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyHandlerEnvelope {
    pub handler_id: String,
    pub event: String,
    pub node_schema_version: i64,
}

// ---------------------------------------------------------------------------
// Strict Typed Specs & Validators (40 Families)
// ---------------------------------------------------------------------------

// Family 1: `continuous.attached.qualified-characteristics.v1` (9 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedQualifiedCharacteristicsV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub receiver_query: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_attached_qualified_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedQualifiedCharacteristicsV1Spec> {
    const HANDLER_ID: &str = "continuous.attached.qualified-characteristics.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_ATTACHED_QUALIFIED_CHARACTERISTICS_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousAttachedQualifiedCharacteristicsV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 2: `permission.action.library-top-action.v2` (9 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionLibraryTopActionV2Spec {
    pub event: String,
    pub handler_id: String,
    pub land_queries: Vec<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_spell_mana_value: Option<Value>,
    pub qualifier: String,
    pub schema_version: i64,
    pub spell_queries: Vec<Value>,
}

pub fn parse_permission_action_library_top_action_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionLibraryTopActionV2Spec> {
    const HANDLER_ID: &str = "permission.action.library-top-action.v2";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys_any(obj, PERMISSION_ACTION_LIBRARY_TOP_ACTION_V2_KEYS, PERMISSION_ACTION_LIBRARY_TOP_ACTION_V2_ALT_KEYS, HANDLER_ID)?;
    let spec: PermissionActionLibraryTopActionV2Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 3: `replacement.zone.linked-entry-opponent.v1` (9 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedEntryOpponentV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_linked_entry_opponent_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneLinkedEntryOpponentV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.linked-entry-opponent.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_LINKED_ENTRY_OPPONENT_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneLinkedEntryOpponentV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 4: `replacement.zone.tribute-entry.v1` (9 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneTributeEntryV1Spec {
    pub amount: i64,
    pub event: String,
    pub handler_id: String,
    pub link_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_tribute_entry_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneTributeEntryV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.tribute-entry.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_TRIBUTE_ENTRY_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneTributeEntryV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 5: `replacement.zone.amplify-entry.v1` (8 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneAmplifyEntryV1Spec {
    pub amplify: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_amplify_entry_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneAmplifyEntryV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.amplify-entry.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_AMPLIFY_ENTRY_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneAmplifyEntryV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 6: `continuous.anthem.source-counter-query.v3` (7 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemSourceCounterQueryV3Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_anthem_source_counter_query_v3_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAnthemSourceCounterQueryV3Spec> {
    const HANDLER_ID: &str = "continuous.anthem.source-counter-query.v3";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_ANTHEM_SOURCE_COUNTER_QUERY_V3_KEYS, HANDLER_ID)?;
    let spec: ContinuousAnthemSourceCounterQueryV3Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 7: `continuous.characteristics.fixed-public-setting.v2` (7 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicSettingV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_setting_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicSettingV2Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.fixed-public-setting.v2";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V2_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsFixedPublicSettingV2Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 8: `permission.action.additional-land-play.v1` (7 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionAdditionalLandPlayV1Spec {
    pub amount: i64,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_additional_land_play_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionAdditionalLandPlayV1Spec> {
    const HANDLER_ID: &str = "permission.action.additional-land-play.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_ADDITIONAL_LAND_PLAY_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionAdditionalLandPlayV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 9: `replacement.zone.entry-copy.v1` (7 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryCopyV1Spec {
    pub copy: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_copy_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneEntryCopyV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.entry-copy.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_ENTRY_COPY_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneEntryCopyV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 10: `continuous.ability.public-state-color-grant.v1` (6 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityPublicStateColorGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub set_colors: Vec<String>,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_ability_public_state_color_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityPublicStateColorGrantV1Spec> {
    const HANDLER_ID: &str = "continuous.ability.public-state-color-grant.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_ABILITY_PUBLIC_STATE_COLOR_GRANT_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousAbilityPublicStateColorGrantV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 11: `continuous.characteristics.composite-grant.v1` (6 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsCompositeGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_composite_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsCompositeGrantV1Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.composite-grant.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_COMPOSITE_GRANT_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsCompositeGrantV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 12: `continuous.characteristics.type-replacement-grant.v2` (6 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsTypeReplacementGrantV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_type_replacement_grant_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsTypeReplacementGrantV2Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.type-replacement-grant.v2";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_TYPE_REPLACEMENT_GRANT_V2_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsTypeReplacementGrantV2Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 13: `permission.action.opening-hand-reveal.v1` (6 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionOpeningHandRevealV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub requires_complete_card_program: bool,
    pub scheduled_result: Value,
    pub schema_version: i64,
}

pub fn parse_permission_action_opening_hand_reveal_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionOpeningHandRevealV1Spec> {
    const HANDLER_ID: &str = "permission.action.opening-hand-reveal.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_OPENING_HAND_REVEAL_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionOpeningHandRevealV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 14: `permission.cast.self-graveyard-fixed-payment.v1` (6 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSelfGraveyardFixedPaymentV1Spec {
    pub event: String,
    pub handler_id: String,
    pub payment: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub source_zone: String,
}

pub fn parse_permission_cast_self_graveyard_fixed_payment_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionCastSelfGraveyardFixedPaymentV1Spec> {
    const HANDLER_ID: &str = "permission.cast.self-graveyard-fixed-payment.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_CAST_SELF_GRAVEYARD_FIXED_PAYMENT_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionCastSelfGraveyardFixedPaymentV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 15: `permission.cast.source-once-own-turn.v1` (6 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSourceOnceOwnTurnV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_permission_cast_source_once_own_turn_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionCastSourceOnceOwnTurnV1Spec> {
    const HANDLER_ID: &str = "permission.cast.source-once-own-turn.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_CAST_SOURCE_ONCE_OWN_TURN_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionCastSourceOnceOwnTurnV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 16: `replacement.zone.initial_day.v1` (6 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneInitialDayV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_initial_day_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneInitialDayV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.initial_day.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_INITIAL_DAY_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneInitialDayV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 17: `replacement.zone.riot-entry-choice.v1` (6 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneRiotEntryChoiceV1Spec {
    pub alternative_keyword: String,
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_riot_entry_choice_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneRiotEntryChoiceV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.riot-entry-choice.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_RIOT_ENTRY_CHOICE_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneRiotEntryChoiceV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 18: `continuous.attached.source-chosen-color-protection.v1` (5 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedSourceChosenColorProtectionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub subject: String,
}

pub fn parse_continuous_attached_source_chosen_color_protection_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedSourceChosenColorProtectionV1Spec> {
    const HANDLER_ID: &str = "continuous.attached.source-chosen-color-protection.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_ATTACHED_SOURCE_CHOSEN_COLOR_PROTECTION_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousAttachedSourceChosenColorProtectionV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 19: `continuous.characteristics.subtype-composite-grant.v3` (5 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsSubtypeCompositeGrantV3Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_subtype_composite_grant_v3_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsSubtypeCompositeGrantV3Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.subtype-composite-grant.v3";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_SUBTYPE_COMPOSITE_GRANT_V3_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsSubtypeCompositeGrantV3Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 20: `continuous.defender-permission.public-state.v1` (5 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousDefenderPermissionPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_defender_permission_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousDefenderPermissionPublicStateV1Spec> {
    const HANDLER_ID: &str = "continuous.defender-permission.public-state.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_DEFENDER_PERMISSION_PUBLIC_STATE_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousDefenderPermissionPublicStateV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 21: `permission.action.hand-visibility.v1` (5 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionHandVisibilityV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub scope: String,
}

pub fn parse_permission_action_hand_visibility_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionHandVisibilityV1Spec> {
    const HANDLER_ID: &str = "permission.action.hand-visibility.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_HAND_VISIBILITY_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionHandVisibilityV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 22: `permission.action.land-play-own-graveyard.v1` (5 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionLandPlayOwnGraveyardV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_land_play_own_graveyard_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionLandPlayOwnGraveyardV1Spec> {
    const HANDLER_ID: &str = "permission.action.land-play-own-graveyard.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_LAND_PLAY_OWN_GRAVEYARD_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionLandPlayOwnGraveyardV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 23: `permission.cast.mana-surcharge-flash.v1` (5 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastManaSurchargeFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub surcharge: Value,
}

pub fn parse_permission_cast_mana_surcharge_flash_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionCastManaSurchargeFlashV1Spec> {
    const HANDLER_ID: &str = "permission.cast.mana-surcharge-flash.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_CAST_MANA_SURCHARGE_FLASH_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionCastManaSurchargeFlashV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 24: `replacement.damage.redirect-to-source.v1` (5 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageRedirectToSourceV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_replacement_damage_redirect_to_source_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementDamageRedirectToSourceV1Spec> {
    const HANDLER_ID: &str = "replacement.damage.redirect-to-source.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_DAMAGE_REDIRECT_TO_SOURCE_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementDamageRedirectToSourceV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 25: `replacement.zone.entry-basic-land-sacrifice.v1` (5 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryBasicLandSacrificeV1Spec {
    pub event: String,
    pub handler_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub requires_untapped: Option<bool>,
    pub schema_version: i64,
    pub subtype: String,
}

pub fn parse_replacement_zone_entry_basic_land_sacrifice_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneEntryBasicLandSacrificeV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.entry-basic-land-sacrifice.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys_any(obj, REPLACEMENT_ZONE_ENTRY_BASIC_LAND_SACRIFICE_V1_KEYS, REPLACEMENT_ZONE_ENTRY_BASIC_LAND_SACRIFICE_V1_ALT_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneEntryBasicLandSacrificeV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 26: `replacement.zone.kicked-entry.v1` (5 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneKickedEntryV1Spec {
    pub entry: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_kicked_entry_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneKickedEntryV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_KICKED_ENTRY_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneKickedEntryV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 27: `replacement.zone.self-graveyard-library-shuffle.v1` (5 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneSelfGraveyardLibraryShuffleV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_self_graveyard_library_shuffle_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneSelfGraveyardLibraryShuffleV1Spec> {
    const HANDLER_ID: &str = "replacement.zone.self-graveyard-library-shuffle.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_SELF_GRAVEYARD_LIBRARY_SHUFFLE_V1_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneSelfGraveyardLibraryShuffleV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 28: `continuous.characteristics.artifact-equipment-conversion.v1` (4 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsArtifactEquipmentConversionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_artifact_equipment_conversion_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsArtifactEquipmentConversionV1Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.artifact-equipment-conversion.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_ARTIFACT_EQUIPMENT_CONVERSION_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsArtifactEquipmentConversionV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 29: `continuous.characteristics.self-chosen-subtype.v1` (4 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsSelfChosenSubtypeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_continuous_characteristics_self_chosen_subtype_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsSelfChosenSubtypeV1Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.self-chosen-subtype.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_SELF_CHOSEN_SUBTYPE_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsSelfChosenSubtypeV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 30: `permission.action.library-search-rule.v1` (4 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionLibrarySearchRuleV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub rule: Value,
    pub schema_version: i64,
}

pub fn parse_permission_action_library_search_rule_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionLibrarySearchRuleV1Spec> {
    const HANDLER_ID: &str = "permission.action.library-search-rule.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_LIBRARY_SEARCH_RULE_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionLibrarySearchRuleV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 31: `permission.cast.self-zone-public-state.v1` (4 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSelfZonePublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: Value,
    pub source_zone: String,
}

pub fn parse_permission_cast_self_zone_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionCastSelfZonePublicStateV1Spec> {
    const HANDLER_ID: &str = "permission.cast.self-zone-public-state.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_CAST_SELF_ZONE_PUBLIC_STATE_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionCastSelfZonePublicStateV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 32: `replacement.zone.entry-self-chosen-subtype.v5` (4 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntrySelfChosenSubtypeV5Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_self_chosen_subtype_v5_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneEntrySelfChosenSubtypeV5Spec> {
    const HANDLER_ID: &str = "replacement.zone.entry-self-chosen-subtype.v5";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_ENTRY_SELF_CHOSEN_SUBTYPE_V5_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneEntrySelfChosenSubtypeV5Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 33: `replacement.zone.linked-entry-player.v2` (4 cards, prefix `replacement`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedEntryPlayerV2Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_linked_entry_player_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneLinkedEntryPlayerV2Spec> {
    const HANDLER_ID: &str = "replacement.zone.linked-entry-player.v2";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, REPLACEMENT_ZONE_LINKED_ENTRY_PLAYER_V2_KEYS, HANDLER_ID)?;
    let spec: ReplacementZoneLinkedEntryPlayerV2Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 34: `continuous.ability.fixed-query-protection-grant.v2` (3 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryProtectionGrantV2Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_fixed_query_protection_grant_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityFixedQueryProtectionGrantV2Spec> {
    const HANDLER_ID: &str = "continuous.ability.fixed-query-protection-grant.v2";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_ABILITY_FIXED_QUERY_PROTECTION_GRANT_V2_KEYS, HANDLER_ID)?;
    let spec: ContinuousAbilityFixedQueryProtectionGrantV2Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 35: `continuous.basic_land_type.add_all_lands.v1` (3 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousBasicLandTypeAddAllLandsV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_basic_land_type_add_all_lands_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousBasicLandTypeAddAllLandsV1Spec> {
    const HANDLER_ID: &str = "continuous.basic_land_type.add_all_lands.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_BASIC_LAND_TYPE_ADD_ALL_LANDS_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousBasicLandTypeAddAllLandsV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 36: `continuous.characteristics.cross-zone-chosen-creature-type.v1` (3 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtype_or_nontoken_creature: Option<Value>,
}

pub fn parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.cross-zone-chosen-creature-type.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys_any(obj, CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_KEYS, CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_ALT_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 37: `continuous.characteristics.enchanted-player.v1` (3 cards, prefix `continuous`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsEnchantedPlayerV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_enchanted_player_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsEnchantedPlayerV1Spec> {
    const HANDLER_ID: &str = "continuous.characteristics.enchanted-player.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, CONTINUOUS_CHARACTERISTICS_ENCHANTED_PLAYER_V1_KEYS, HANDLER_ID)?;
    let spec: ContinuousCharacteristicsEnchantedPlayerV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 38: `permission.action.activate-controlled-creature-as-haste.v1` (3 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionActivateControlledCreatureAsHasteV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_activate_controlled_creature_as_haste_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionActivateControlledCreatureAsHasteV1Spec> {
    const HANDLER_ID: &str = "permission.action.activate-controlled-creature-as-haste.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionActivateControlledCreatureAsHasteV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 39: `permission.action.additional-land-play.all-players.v1` (3 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionAdditionalLandPlayAllPlayersV1Spec {
    pub amount: i64,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_additional_land_play_all_players_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionAdditionalLandPlayAllPlayersV1Spec> {
    const HANDLER_ID: &str = "permission.action.additional-land-play.all-players.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ACTION_ADDITIONAL_LAND_PLAY_ALL_PLAYERS_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionActionAdditionalLandPlayAllPlayersV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// Family 40: `permission.attack.defender-current-numeric.v1` (3 cards, prefix `permission`)
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionAttackDefenderCurrentNumericV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
    pub source_condition: Value,
}

pub fn parse_permission_attack_defender_current_numeric_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionAttackDefenderCurrentNumericV1Spec> {
    const HANDLER_ID: &str = "permission.attack.defender-current-numeric.v1";
    require_schema_v6(schema_version, HANDLER_ID)?;
    let obj = expect_object(node, HANDLER_ID)?;
    verify_handler_id(obj, HANDLER_ID)?;
    check_exact_keys(obj, PERMISSION_ATTACK_DEFENDER_CURRENT_NUMERIC_V1_KEYS, HANDLER_ID)?;
    let spec: PermissionAttackDefenderCurrentNumericV1Spec = decode_strict(node, HANDLER_ID)?;
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: node schema_version must be >= 1, got {}", spec.schema_version
        )));
    }
    if spec.event.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{HANDLER_ID}: event must be non-empty"
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Legacy Family Dispatch Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8P2LegacyDSpec {
    ContinuousAttachedQualifiedCharacteristicsV1(ContinuousAttachedQualifiedCharacteristicsV1Spec),
    PermissionActionLibraryTopActionV2(PermissionActionLibraryTopActionV2Spec),
    ReplacementZoneLinkedEntryOpponentV1(ReplacementZoneLinkedEntryOpponentV1Spec),
    ReplacementZoneTributeEntryV1(ReplacementZoneTributeEntryV1Spec),
    ReplacementZoneAmplifyEntryV1(ReplacementZoneAmplifyEntryV1Spec),
    ContinuousAnthemSourceCounterQueryV3(ContinuousAnthemSourceCounterQueryV3Spec),
    ContinuousCharacteristicsFixedPublicSettingV2(ContinuousCharacteristicsFixedPublicSettingV2Spec),
    PermissionActionAdditionalLandPlayV1(PermissionActionAdditionalLandPlayV1Spec),
    ReplacementZoneEntryCopyV1(ReplacementZoneEntryCopyV1Spec),
    ContinuousAbilityPublicStateColorGrantV1(ContinuousAbilityPublicStateColorGrantV1Spec),
    ContinuousCharacteristicsCompositeGrantV1(ContinuousCharacteristicsCompositeGrantV1Spec),
    ContinuousCharacteristicsTypeReplacementGrantV2(ContinuousCharacteristicsTypeReplacementGrantV2Spec),
    PermissionActionOpeningHandRevealV1(PermissionActionOpeningHandRevealV1Spec),
    PermissionCastSelfGraveyardFixedPaymentV1(PermissionCastSelfGraveyardFixedPaymentV1Spec),
    PermissionCastSourceOnceOwnTurnV1(PermissionCastSourceOnceOwnTurnV1Spec),
    ReplacementZoneInitialDayV1(ReplacementZoneInitialDayV1Spec),
    ReplacementZoneRiotEntryChoiceV1(ReplacementZoneRiotEntryChoiceV1Spec),
    ContinuousAttachedSourceChosenColorProtectionV1(ContinuousAttachedSourceChosenColorProtectionV1Spec),
    ContinuousCharacteristicsSubtypeCompositeGrantV3(ContinuousCharacteristicsSubtypeCompositeGrantV3Spec),
    ContinuousDefenderPermissionPublicStateV1(ContinuousDefenderPermissionPublicStateV1Spec),
    PermissionActionHandVisibilityV1(PermissionActionHandVisibilityV1Spec),
    PermissionActionLandPlayOwnGraveyardV1(PermissionActionLandPlayOwnGraveyardV1Spec),
    PermissionCastManaSurchargeFlashV1(PermissionCastManaSurchargeFlashV1Spec),
    ReplacementDamageRedirectToSourceV1(ReplacementDamageRedirectToSourceV1Spec),
    ReplacementZoneEntryBasicLandSacrificeV1(ReplacementZoneEntryBasicLandSacrificeV1Spec),
    ReplacementZoneKickedEntryV1(ReplacementZoneKickedEntryV1Spec),
    ReplacementZoneSelfGraveyardLibraryShuffleV1(ReplacementZoneSelfGraveyardLibraryShuffleV1Spec),
    ContinuousCharacteristicsArtifactEquipmentConversionV1(ContinuousCharacteristicsArtifactEquipmentConversionV1Spec),
    ContinuousCharacteristicsSelfChosenSubtypeV1(ContinuousCharacteristicsSelfChosenSubtypeV1Spec),
    PermissionActionLibrarySearchRuleV1(PermissionActionLibrarySearchRuleV1Spec),
    PermissionCastSelfZonePublicStateV1(PermissionCastSelfZonePublicStateV1Spec),
    ReplacementZoneEntrySelfChosenSubtypeV5(ReplacementZoneEntrySelfChosenSubtypeV5Spec),
    ReplacementZoneLinkedEntryPlayerV2(ReplacementZoneLinkedEntryPlayerV2Spec),
    ContinuousAbilityFixedQueryProtectionGrantV2(ContinuousAbilityFixedQueryProtectionGrantV2Spec),
    ContinuousBasicLandTypeAddAllLandsV1(ContinuousBasicLandTypeAddAllLandsV1Spec),
    ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1(ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec),
    ContinuousCharacteristicsEnchantedPlayerV1(ContinuousCharacteristicsEnchantedPlayerV1Spec),
    PermissionActionActivateControlledCreatureAsHasteV1(PermissionActionActivateControlledCreatureAsHasteV1Spec),
    PermissionActionAdditionalLandPlayAllPlayersV1(PermissionActionAdditionalLandPlayAllPlayersV1Spec),
    PermissionAttackDefenderCurrentNumericV1(PermissionAttackDefenderCurrentNumericV1Spec),
}

pub fn parse_w8_p2_legacy_d_handler(
    schema_version: u16,
    handler_id: &str,
    node: &Value,
) -> LoweringResult<W8P2LegacyDSpec> {
    require_schema_v6(schema_version, handler_id)?;
    match handler_id {
        "continuous.attached.qualified-characteristics.v1" => parse_continuous_attached_qualified_characteristics_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousAttachedQualifiedCharacteristicsV1),
        "permission.action.library-top-action.v2" => parse_permission_action_library_top_action_v2_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionLibraryTopActionV2),
        "replacement.zone.linked-entry-opponent.v1" => parse_replacement_zone_linked_entry_opponent_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneLinkedEntryOpponentV1),
        "replacement.zone.tribute-entry.v1" => parse_replacement_zone_tribute_entry_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneTributeEntryV1),
        "replacement.zone.amplify-entry.v1" => parse_replacement_zone_amplify_entry_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneAmplifyEntryV1),
        "continuous.anthem.source-counter-query.v3" => parse_continuous_anthem_source_counter_query_v3_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousAnthemSourceCounterQueryV3),
        "continuous.characteristics.fixed-public-setting.v2" => parse_continuous_characteristics_fixed_public_setting_v2_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsFixedPublicSettingV2),
        "permission.action.additional-land-play.v1" => parse_permission_action_additional_land_play_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionAdditionalLandPlayV1),
        "replacement.zone.entry-copy.v1" => parse_replacement_zone_entry_copy_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneEntryCopyV1),
        "continuous.ability.public-state-color-grant.v1" => parse_continuous_ability_public_state_color_grant_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousAbilityPublicStateColorGrantV1),
        "continuous.characteristics.composite-grant.v1" => parse_continuous_characteristics_composite_grant_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsCompositeGrantV1),
        "continuous.characteristics.type-replacement-grant.v2" => parse_continuous_characteristics_type_replacement_grant_v2_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsTypeReplacementGrantV2),
        "permission.action.opening-hand-reveal.v1" => parse_permission_action_opening_hand_reveal_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionOpeningHandRevealV1),
        "permission.cast.self-graveyard-fixed-payment.v1" => parse_permission_cast_self_graveyard_fixed_payment_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionCastSelfGraveyardFixedPaymentV1),
        "permission.cast.source-once-own-turn.v1" => parse_permission_cast_source_once_own_turn_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionCastSourceOnceOwnTurnV1),
        "replacement.zone.initial_day.v1" => parse_replacement_zone_initial_day_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneInitialDayV1),
        "replacement.zone.riot-entry-choice.v1" => parse_replacement_zone_riot_entry_choice_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneRiotEntryChoiceV1),
        "continuous.attached.source-chosen-color-protection.v1" => parse_continuous_attached_source_chosen_color_protection_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousAttachedSourceChosenColorProtectionV1),
        "continuous.characteristics.subtype-composite-grant.v3" => parse_continuous_characteristics_subtype_composite_grant_v3_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsSubtypeCompositeGrantV3),
        "continuous.defender-permission.public-state.v1" => parse_continuous_defender_permission_public_state_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousDefenderPermissionPublicStateV1),
        "permission.action.hand-visibility.v1" => parse_permission_action_hand_visibility_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionHandVisibilityV1),
        "permission.action.land-play-own-graveyard.v1" => parse_permission_action_land_play_own_graveyard_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionLandPlayOwnGraveyardV1),
        "permission.cast.mana-surcharge-flash.v1" => parse_permission_cast_mana_surcharge_flash_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionCastManaSurchargeFlashV1),
        "replacement.damage.redirect-to-source.v1" => parse_replacement_damage_redirect_to_source_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementDamageRedirectToSourceV1),
        "replacement.zone.entry-basic-land-sacrifice.v1" => parse_replacement_zone_entry_basic_land_sacrifice_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneEntryBasicLandSacrificeV1),
        "replacement.zone.kicked-entry.v1" => parse_replacement_zone_kicked_entry_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneKickedEntryV1),
        "replacement.zone.self-graveyard-library-shuffle.v1" => parse_replacement_zone_self_graveyard_library_shuffle_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneSelfGraveyardLibraryShuffleV1),
        "continuous.characteristics.artifact-equipment-conversion.v1" => parse_continuous_characteristics_artifact_equipment_conversion_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsArtifactEquipmentConversionV1),
        "continuous.characteristics.self-chosen-subtype.v1" => parse_continuous_characteristics_self_chosen_subtype_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsSelfChosenSubtypeV1),
        "permission.action.library-search-rule.v1" => parse_permission_action_library_search_rule_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionLibrarySearchRuleV1),
        "permission.cast.self-zone-public-state.v1" => parse_permission_cast_self_zone_public_state_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionCastSelfZonePublicStateV1),
        "replacement.zone.entry-self-chosen-subtype.v5" => parse_replacement_zone_entry_self_chosen_subtype_v5_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneEntrySelfChosenSubtypeV5),
        "replacement.zone.linked-entry-player.v2" => parse_replacement_zone_linked_entry_player_v2_spec(schema_version, node).map(W8P2LegacyDSpec::ReplacementZoneLinkedEntryPlayerV2),
        "continuous.ability.fixed-query-protection-grant.v2" => parse_continuous_ability_fixed_query_protection_grant_v2_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousAbilityFixedQueryProtectionGrantV2),
        "continuous.basic_land_type.add_all_lands.v1" => parse_continuous_basic_land_type_add_all_lands_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousBasicLandTypeAddAllLandsV1),
        "continuous.characteristics.cross-zone-chosen-creature-type.v1" => parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1),
        "continuous.characteristics.enchanted-player.v1" => parse_continuous_characteristics_enchanted_player_v1_spec(schema_version, node).map(W8P2LegacyDSpec::ContinuousCharacteristicsEnchantedPlayerV1),
        "permission.action.activate-controlled-creature-as-haste.v1" => parse_permission_action_activate_controlled_creature_as_haste_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionActivateControlledCreatureAsHasteV1),
        "permission.action.additional-land-play.all-players.v1" => parse_permission_action_additional_land_play_all_players_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionActionAdditionalLandPlayAllPlayersV1),
        "permission.attack.defender-current-numeric.v1" => parse_permission_attack_defender_current_numeric_v1_spec(schema_version, node).map(W8P2LegacyDSpec::PermissionAttackDefenderCurrentNumericV1),
        other => Err(LoweringError::native(format!(
            "w8_p2_legacy_d: unsupported handler_id `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 focused tests covering all 40 families)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_legacy_d_batch_01_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.qualified-characteristics.v1\", \"modifier\": {\"add_abilities\": [\"Lifelink\"], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"receiver_query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}").expect("valid json");
        let spec = parse_continuous_attached_qualified_characteristics_v1_spec(6, &node).expect("continuous.attached.qualified-characteristics.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.attached.qualified-characteristics.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.attached.qualified-characteristics.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousAttachedQualifiedCharacteristicsV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.library-top-action.v2\", \"land_queries\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": []}], \"qualifier\": \"source_attacked_this_turn\", \"schema_version\": 2, \"spell_queries\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}]}").expect("valid json");
        let spec = parse_permission_action_library_top_action_v2_spec(6, &node).expect("permission.action.library-top-action.v2 should parse");
        assert_eq!(spec.handler_id, "permission.action.library-top-action.v2");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.library-top-action.v2", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionLibraryTopActionV2(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.linked-entry-opponent.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_linked_entry_opponent_v1_spec(6, &node).expect("replacement.zone.linked-entry-opponent.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.linked-entry-opponent.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.linked-entry-opponent.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneLinkedEntryOpponentV1(spec));
        let node = serde_json::from_str::<Value>("{\"amount\": 2, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.tribute-entry.v1\", \"link_id\": \"tribute\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_tribute_entry_v1_spec(6, &node).expect("replacement.zone.tribute-entry.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.tribute-entry.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.tribute-entry.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneTributeEntryV1(spec));
        let node = serde_json::from_str::<Value>("{\"amplify\": {\"multiplier\": 1, \"schema_version\": 1}, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.amplify-entry.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_amplify_entry_v1_spec(6, &node).expect("replacement.zone.amplify-entry.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.amplify-entry.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.amplify-entry.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneAmplifyEntryV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_02_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.anthem.source-counter-query.v3\", \"modifier\": {\"power\": 1, \"source_counter\": \"unity\", \"toughness\": 1}, \"schema_version\": 3}").expect("valid json");
        let spec = parse_continuous_anthem_source_counter_query_v3_spec(6, &node).expect("continuous.anthem.source-counter-query.v3 should parse");
        assert_eq!(spec.handler_id, "continuous.anthem.source-counter-query.v3");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.anthem.source-counter-query.v3", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousAnthemSourceCounterQueryV3(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-setting.v2\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": [{\"field\": \"card_types\", \"op\": \"add_types\", \"values\": [\"Artifact\", \"Creature\"]}]}, \"schema_version\": 2, \"source_condition\": {\"amount\": 3, \"counter_name\": \"fire\", \"kind\": \"source_counter_at_least\", \"schema_version\": 1}, \"target\": {\"controller\": null, \"exclude_source\": false, \"kind\": \"source\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}}}").expect("valid json");
        let spec = parse_continuous_characteristics_fixed_public_setting_v2_spec(6, &node).expect("continuous.characteristics.fixed-public-setting.v2 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.fixed-public-setting.v2");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.fixed-public-setting.v2", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsFixedPublicSettingV2(spec));
        let node = serde_json::from_str::<Value>("{\"amount\": 1, \"event\": \"action.permission\", \"handler_id\": \"permission.action.additional-land-play.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_action_additional_land_play_v1_spec(6, &node).expect("permission.action.additional-land-play.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.additional-land-play.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.additional-land-play.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionAdditionalLandPlayV1(spec));
        let node = serde_json::from_str::<Value>("{\"copy\": {\"exception\": {\"add_ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted\", \"event\": \"step.begin\", \"label\": \"At the beginning of your upkeep, you may exile this enchantment. If you do, return it to the battlefield under its owner's control.\", \"schema_version\": 1, \"semantic_key\": \"7f5f10ee-6428-4053-8824-3bc70420ec2c:trigger:front:n1:granted\"}}], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"schema_version\": 1, \"selection\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"enchantment\"], \"types_any\": [], \"zones\": [\"battlefield\"]}}, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-copy.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_entry_copy_v1_spec(6, &node).expect("replacement.zone.entry-copy.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.entry-copy.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.entry-copy.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneEntryCopyV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.public-state-color-grant.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n2\", \"cost_text\": \"{2}{B}, {T}\", \"effect_text\": \"Destroy target blue creature.\", \"fixed_mana_outputs\": [], \"mana\": {\"B\": 1, \"GENERIC\": 2}, \"mana_ability\": false, \"schema_version\": 1, \"semantic_key\": \"1a5f1670-3e71-4379-90ee-a883c8dc6070:ability:granted:front:n2\", \"sorcery_speed\": false, \"tap_source\": true}}], \"power\": 1, \"toughness\": 1}, \"schema_version\": 1, \"set_colors\": [\"B\"], \"source_condition\": {\"amount\": 7, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"reduction\": \"object_count\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}").expect("valid json");
        let spec = parse_continuous_ability_public_state_color_grant_v1_spec(6, &node).expect("continuous.ability.public-state-color-grant.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.ability.public-state-color-grant.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.ability.public-state-color-grant.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousAbilityPublicStateColorGrantV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_03_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.composite-grant.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n2:quote:1\", \"cost_text\": \"+1\", \"effect_text\": \"Add {R}.\", \"fixed_mana_outputs\": [], \"loyalty_delta\": 1, \"mana\": {}, \"mana_ability\": false, \"schema_version\": 11, \"semantic_key\": \"68d3f547-674a-4d8a-b02f-01bc2f161916:ability:granted:front:n2:quote:1\", \"sorcery_speed\": false, \"tap_source\": false}}], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"schema_version\": 1, \"target\": {\"controller\": \"source_controller\", \"exclude_source\": false, \"kind\": \"fixed_query\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"planeswalker\"], \"types_any\": [], \"zones\": [\"battlefield\"]}}}").expect("valid json");
        let spec = parse_continuous_characteristics_composite_grant_v1_spec(6, &node).expect("continuous.characteristics.composite-grant.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.composite-grant.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.composite-grant.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsCompositeGrantV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.type-replacement-grant.v2\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n2:quote:1\", \"choices\": [], \"cost_text\": \"{T}, Sacrifice this artifact\", \"effect_text\": \"Add one mana of any color.\", \"fixed_mana_outputs\": [{\"W\": 1}, {\"U\": 1}, {\"B\": 1}, {\"R\": 1}, {\"G\": 1}], \"life_payment\": 0, \"mana\": {}, \"mana_ability\": true, \"mana_spend_restriction\": null, \"sacrifice_source\": true, \"schema_version\": 2, \"semantic_key\": \"0a5e6223-ca31-4605-9c33-9ce492aaf556:ability:granted:front:n2:quote:1\", \"sorcery_speed\": false, \"tap_source\": true, \"untap_source\": false}}], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": true, \"toughness\": 0, \"type_operations\": [{\"field\": \"card_types\", \"op\": \"set_types\", \"values\": [\"Artifact\"]}, {\"field\": \"subtypes\", \"op\": \"set_types\", \"values\": [\"Treasure\"]}]}, \"schema_version\": 2, \"target\": {\"controller\": null, \"exclude_source\": false, \"kind\": \"attached\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}}}").expect("valid json");
        let spec = parse_continuous_characteristics_type_replacement_grant_v2_spec(6, &node).expect("continuous.characteristics.type-replacement-grant.v2 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.type-replacement-grant.v2");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.type-replacement-grant.v2", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsTypeReplacementGrantV2(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.opening-hand-reveal.v1\", \"permission\": \"opening_hand_reveal\", \"requires_complete_card_program\": true, \"scheduled_result\": {\"effects\": [{\"characteristics\": {\"colors\": [\"R\"], \"keywords\": [\"Haste\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \\u2014 Phyrexian Goblin\"}, \"controller\": \"$controller\", \"name\": \"Phyrexian Goblin Token\", \"op\": \"create_token\", \"quantity\": 1}], \"mechanics\": [\"cr-111-tokens\", \"haste\"], \"schema_version\": 1, \"timing\": \"first_upkeep\"}, \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_action_opening_hand_reveal_v1_spec(6, &node).expect("permission.action.opening-hand-reveal.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.opening-hand-reveal.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.opening-hand-reveal.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionOpeningHandRevealV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"cast.zone.permission\", \"handler_id\": \"permission.cast.self-graveyard-fixed-payment.v1\", \"payment\": {\"additional_costs\": [{\"choice_field\": \"sacrifice_cards\", \"count\": 2, \"kind\": \"zone_change\", \"operation\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}], \"kind\": \"self_graveyard_fixed_payment\", \"mana_cost\": \"{B}{B}\", \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1, \"source_zone\": \"graveyard\"}").expect("valid json");
        let spec = parse_permission_cast_self_graveyard_fixed_payment_v1_spec(6, &node).expect("permission.cast.self-graveyard-fixed-payment.v1 should parse");
        assert_eq!(spec.handler_id, "permission.cast.self-graveyard-fixed-payment.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.cast.self-graveyard-fixed-payment.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionCastSelfGraveyardFixedPaymentV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"cast.cost\", \"grant\": {\"origins\": [\"hand\", \"library_top\"], \"predicates_any\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}], \"schema_version\": 1, \"without_mana_cost\": true}, \"handler_id\": \"permission.cast.source-once-own-turn.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_cast_source_once_own_turn_v1_spec(6, &node).expect("permission.cast.source-once-own-turn.v1 should parse");
        assert_eq!(spec.handler_id, "permission.cast.source-once-own-turn.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.cast.source-once-own-turn.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionCastSourceOnceOwnTurnV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_04_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.initial_day.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_initial_day_v1_spec(6, &node).expect("replacement.zone.initial_day.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.initial_day.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.initial_day.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneInitialDayV1(spec));
        let node = serde_json::from_str::<Value>("{\"alternative_keyword\": \"haste\", \"amount\": 1, \"counter_name\": \"+1/+1\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.riot-entry-choice.v1\", \"rule_id\": \"702.136a\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_riot_entry_choice_v1_spec(6, &node).expect("replacement.zone.riot-entry-choice.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.riot-entry-choice.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.riot-entry-choice.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneRiotEntryChoiceV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.source-chosen-color-protection.v1\", \"schema_version\": 1, \"subject\": \"source_attached_creature\"}").expect("valid json");
        let spec = parse_continuous_attached_source_chosen_color_protection_v1_spec(6, &node).expect("continuous.attached.source-chosen-color-protection.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.attached.source-chosen-color-protection.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.attached.source-chosen-color-protection.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousAttachedSourceChosenColorProtectionV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.subtype-composite-grant.v3\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n1:quote:1\", \"choices\": [], \"cost_text\": \"{2}, Sacrifice this artifact\", \"effect_text\": \"Draw a card.\", \"fixed_mana_outputs\": [], \"life_payment\": 0, \"mana\": {\"GENERIC\": 2}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"sacrifice_source\": true, \"schema_version\": 2, \"semantic_key\": \"10d8f29a-d483-4f06-bc13-d41d62847ffe:ability:granted:front:n1:quote:1\", \"sorcery_speed\": false, \"tap_source\": false, \"untap_source\": false}}], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": [{\"field\": \"subtypes\", \"op\": \"add_types\", \"values\": [\"Clue\"]}]}, \"schema_version\": 3, \"target\": {\"controller\": \"source_controller\", \"exclude_source\": false, \"kind\": \"fixed_query\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}}}").expect("valid json");
        let spec = parse_continuous_characteristics_subtype_composite_grant_v3_spec(6, &node).expect("continuous.characteristics.subtype-composite-grant.v3 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.subtype-composite-grant.v3");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.subtype-composite-grant.v3", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsSubtypeCompositeGrantV3(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.defender-permission.public-state.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"defender_attack_permission\", \"value\": {\"schema_version\": 1}}], \"power\": 0, \"toughness\": 0}, \"schema_version\": 3, \"source_condition\": {\"amount\": 2, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"total_counters\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}").expect("valid json");
        let spec = parse_continuous_defender_permission_public_state_v1_spec(6, &node).expect("continuous.defender-permission.public-state.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.defender-permission.public-state.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.defender-permission.public-state.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousDefenderPermissionPublicStateV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_05_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.hand-visibility.v1\", \"schema_version\": 1, \"scope\": \"all_players\"}").expect("valid json");
        let spec = parse_permission_action_hand_visibility_v1_spec(6, &node).expect("permission.action.hand-visibility.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.hand-visibility.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.hand-visibility.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionHandVisibilityV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.land-play-own-graveyard.v1\", \"permission\": \"land_play_from_own_graveyard\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_action_land_play_own_graveyard_v1_spec(6, &node).expect("permission.action.land-play-own-graveyard.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.land-play-own-graveyard.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.land-play-own-graveyard.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionLandPlayOwnGraveyardV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"cast.permission\", \"handler_id\": \"permission.cast.mana-surcharge-flash.v1\", \"schema_version\": 1, \"surcharge\": {\"generic\": 2, \"schema_version\": 1}}").expect("valid json");
        let spec = parse_permission_cast_mana_surcharge_flash_v1_spec(6, &node).expect("permission.cast.mana-surcharge-flash.v1 should parse");
        assert_eq!(spec.handler_id, "permission.cast.mana-surcharge-flash.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.cast.mana-surcharge-flash.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionCastManaSurchargeFlashV1(spec));
        let node = serde_json::from_str::<Value>("{\"condition\": {\"combat\": null, \"source_controller_relation\": \"any\", \"source_types_all\": [], \"target_controller_relation\": \"source_controller\", \"target_kinds\": [\"player\"], \"target_types_all\": []}, \"event\": \"damage\", \"handler_id\": \"replacement.damage.redirect-to-source.v1\", \"modification\": {\"destination\": \"source\"}, \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_damage_redirect_to_source_v1_spec(6, &node).expect("replacement.damage.redirect-to-source.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.damage.redirect-to-source.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.damage.redirect-to-source.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementDamageRedirectToSourceV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-basic-land-sacrifice.v1\", \"requires_untapped\": true, \"schema_version\": 1, \"subtype\": \"island\"}").expect("valid json");
        let spec = parse_replacement_zone_entry_basic_land_sacrifice_v1_spec(6, &node).expect("replacement.zone.entry-basic-land-sacrifice.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.entry-basic-land-sacrifice.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.entry-basic-land-sacrifice.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneEntryBasicLandSacrificeV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_06_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"entry\": {\"counter_amount\": 2, \"keyword\": null, \"schema_version\": 1}, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.kicked-entry.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_kicked_entry_v1_spec(6, &node).expect("replacement.zone.kicked-entry.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.kicked-entry.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.kicked-entry.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneKickedEntryV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.self-graveyard-library-shuffle.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}").expect("valid json");
        let spec = parse_replacement_zone_self_graveyard_library_shuffle_v1_spec(6, &node).expect("replacement.zone.self-graveyard-library-shuffle.v1 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.self-graveyard-library-shuffle.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.self-graveyard-library-shuffle.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneSelfGraveyardLibraryShuffleV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.artifact-equipment-conversion.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [{\"kind\": \"static_component\", \"value\": {\"event\": \"characteristics.evaluate\", \"grant_timestamp\": null, \"schema_version\": 3, \"semantic_key\": \"68e45c07-96c5-4f87-a816-d9fa4f119740:static:granted:front:n2:quote:1\"}}, {\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:nTreasures you control are Equipment in addition to their other types and have \\\"Equipped creature gets +2/+0,\\\" equip Pirate {1}, and equip {3}.:quote:2\", \"cost_text\": \"{1}\", \"effect_text\": \"Attach this Equipment to target Pirate you control. Activate only as a sorcery.\", \"fixed_mana_outputs\": [], \"mana\": {\"GENERIC\": 1}, \"mana_ability\": false, \"schema_version\": 1, \"semantic_key\": \"granted:equip:pirate:1:front:nTreasures you control are Equipment in addition to their other types and have \\\"Equipped creature gets +2/+0,\\\" equip Pirate {1}, and equip {3}.:s2\", \"sorcery_speed\": true, \"tap_source\": false}}, {\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n2:quote:3\", \"cost_text\": \"{3}\", \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"fixed_mana_outputs\": [], \"mana\": {\"GENERIC\": 3}, \"mana_ability\": false, \"schema_version\": 1, \"semantic_key\": \"68e45c07-96c5-4f87-a816-d9fa4f119740:ability:granted:front:n2:quote:3\", \"sorcery_speed\": true, \"tap_source\": false}}], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": [{\"field\": \"subtypes\", \"op\": \"add_types\", \"values\": [\"Equipment\"]}]}, \"schema_version\": 1, \"target\": {\"controller\": \"source_controller\", \"exclude_source\": false, \"kind\": \"fixed_query\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"treasure\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}}}").expect("valid json");
        let spec = parse_continuous_characteristics_artifact_equipment_conversion_v1_spec(6, &node).expect("continuous.characteristics.artifact-equipment-conversion.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.artifact-equipment-conversion.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.artifact-equipment-conversion.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsArtifactEquipmentConversionV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.self-chosen-subtype.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}").expect("valid json");
        let spec = parse_continuous_characteristics_self_chosen_subtype_v1_spec(6, &node).expect("continuous.characteristics.self-chosen-subtype.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.self-chosen-subtype.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.self-chosen-subtype.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsSelfChosenSubtypeV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.library-search-rule.v1\", \"requires_complete_card_program\": true, \"rule\": {\"mode\": \"prohibit\", \"player_scope\": \"all\", \"schema_version\": 1, \"top_count\": null}, \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_action_library_search_rule_v1_spec(6, &node).expect("permission.action.library-search-rule.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.library-search-rule.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.library-search-rule.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionLibrarySearchRuleV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_07_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"event\": \"cast.zone.permission\", \"handler_id\": \"permission.cast.self-zone-public-state.v1\", \"schema_version\": 2, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [\"B\", \"G\"], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"source_zone\": \"graveyard\"}").expect("valid json");
        let spec = parse_permission_cast_self_zone_public_state_v1_spec(6, &node).expect("permission.cast.self-zone-public-state.v1 should parse");
        assert_eq!(spec.handler_id, "permission.cast.self-zone-public-state.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.cast.self-zone-public-state.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionCastSelfZonePublicStateV1(spec));
        let node = serde_json::from_str::<Value>("{\"designation\": \"creature_type\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-self-chosen-subtype.v5\", \"requires_complete_card_program\": true, \"schema_version\": 5}").expect("valid json");
        let spec = parse_replacement_zone_entry_self_chosen_subtype_v5_spec(6, &node).expect("replacement.zone.entry-self-chosen-subtype.v5 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.entry-self-chosen-subtype.v5");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.entry-self-chosen-subtype.v5", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneEntrySelfChosenSubtypeV5(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.linked-entry-player.v2\", \"schema_version\": 2}").expect("valid json");
        let spec = parse_replacement_zone_linked_entry_player_v2_spec(6, &node).expect("replacement.zone.linked-entry-player.v2 should parse");
        assert_eq!(spec.handler_id, "replacement.zone.linked-entry-player.v2");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "replacement.zone.linked-entry-player.v2", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ReplacementZoneLinkedEntryPlayerV2(spec));
        let node = serde_json::from_str::<Value>("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-protection-grant.v2\", \"modifier\": {\"add_abilities\": [\"Protection\"], \"add_ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"B\", \"quality_kind\": \"color\", \"schema_version\": 1}}, {\"kind\": \"protection\", \"value\": {\"quality\": \"R\", \"quality_kind\": \"color\", \"schema_version\": 1}}]}, \"schema_version\": 2}").expect("valid json");
        let spec = parse_continuous_ability_fixed_query_protection_grant_v2_spec(6, &node).expect("continuous.ability.fixed-query-protection-grant.v2 should parse");
        assert_eq!(spec.handler_id, "continuous.ability.fixed-query-protection-grant.v2");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.ability.fixed-query-protection-grant.v2", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousAbilityFixedQueryProtectionGrantV2(spec));
        let node = serde_json::from_str::<Value>("{\"condition\": {\"target_types_all\": [\"land\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.basic_land_type.add_all_lands.v1\", \"modifier\": {\"basic_land_type\": \"swamp\"}, \"schema_version\": 1}").expect("valid json");
        let spec = parse_continuous_basic_land_type_add_all_lands_v1_spec(6, &node).expect("continuous.basic_land_type.add_all_lands.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.basic_land_type.add_all_lands.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.basic_land_type.add_all_lands.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousBasicLandTypeAddAllLandsV1(spec));
    }

    #[test]
    fn parses_legacy_d_batch_08_happy_paths() {
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.cross-zone-chosen-creature-type.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}").expect("valid json");
        let spec = parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(6, &node).expect("continuous.characteristics.cross-zone-chosen-creature-type.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.cross-zone-chosen-creature-type.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.cross-zone-chosen-creature-type.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.enchanted-player.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": 1, \"base_toughness\": 1, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": true, \"toughness\": 0, \"type_operations\": []}, \"schema_version\": 1, \"target\": {\"nonlegendary\": false}}").expect("valid json");
        let spec = parse_continuous_characteristics_enchanted_player_v1_spec(6, &node).expect("continuous.characteristics.enchanted-player.v1 should parse");
        assert_eq!(spec.handler_id, "continuous.characteristics.enchanted-player.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "continuous.characteristics.enchanted-player.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::ContinuousCharacteristicsEnchantedPlayerV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.activate-controlled-creature-as-haste.v1\", \"permission\": \"activate_controlled_creature_as_haste\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_action_activate_controlled_creature_as_haste_v1_spec(6, &node).expect("permission.action.activate-controlled-creature-as-haste.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.activate-controlled-creature-as-haste.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.activate-controlled-creature-as-haste.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionActivateControlledCreatureAsHasteV1(spec));
        let node = serde_json::from_str::<Value>("{\"amount\": 1, \"event\": \"action.permission\", \"handler_id\": \"permission.action.additional-land-play.all-players.v1\", \"schema_version\": 1}").expect("valid json");
        let spec = parse_permission_action_additional_land_play_all_players_v1_spec(6, &node).expect("permission.action.additional-land-play.all-players.v1 should parse");
        assert_eq!(spec.handler_id, "permission.action.additional-land-play.all-players.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.action.additional-land-play.all-players.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionActionAdditionalLandPlayAllPlayersV1(spec));
        let node = serde_json::from_str::<Value>("{\"event\": \"combat.attack.permission\", \"handler_id\": \"permission.attack.defender-current-numeric.v1\", \"permission\": \"ignore_defender\", \"schema_version\": 1, \"source_condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"controller_creature_numeric_exists\", \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"commander\": null, \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [], \"known_to_actor\": null, \"minimum_color_count\": null, \"numeric_characteristic\": {\"characteristic\": \"power\", \"comparison\": \"at_least\", \"value\": 4}, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"quantity\": null, \"schema_version\": 5}}").expect("valid json");
        let spec = parse_permission_attack_defender_current_numeric_v1_spec(6, &node).expect("permission.attack.defender-current-numeric.v1 should parse");
        assert_eq!(spec.handler_id, "permission.attack.defender-current-numeric.v1");
        assert!(spec.schema_version >= 1);
        let dispatched = parse_w8_p2_legacy_d_handler(6, "permission.attack.defender-current-numeric.v1", &node).expect("dispatch");
        assert_eq!(dispatched, W8P2LegacyDSpec::PermissionAttackDefenderCurrentNumericV1(spec));
    }

    #[test]
    fn rejects_schema_below_v6_and_unknown_handler() {
        let node = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.qualified-characteristics.v1\", \"modifier\": {\"add_abilities\": [\"Lifelink\"], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"receiver_query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}").expect("valid json");
        assert!(parse_continuous_attached_qualified_characteristics_v1_spec(5, &node).is_err());
        assert!(parse_permission_action_library_top_action_v2_spec(5, &node).is_err());
        assert!(parse_replacement_zone_linked_entry_opponent_v1_spec(5, &node).is_err());
        assert!(parse_replacement_zone_tribute_entry_v1_spec(5, &node).is_err());
        assert!(parse_replacement_zone_amplify_entry_v1_spec(5, &node).is_err());
        assert!(parse_w8_p2_legacy_d_handler(5, "continuous.attached.qualified-characteristics.v1", &node).is_err());
        assert!(parse_w8_p2_legacy_d_handler(6, "continuous.unknown.nonexistent.v99", &node).is_err());
    }

    #[test]
    fn rejects_extra_and_missing_keys_strictly() {
        let mut extra = serde_json::from_str::<Value>("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.library-top-action.v2\", \"land_queries\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": []}], \"qualifier\": \"source_attacked_this_turn\", \"schema_version\": 2, \"spell_queries\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}]}").expect("valid json");
        extra.as_object_mut().unwrap().insert("unexpected_field".to_string(), json!(true));
        assert!(parse_permission_action_library_top_action_v2_spec(6, &extra).is_err());
        let mut missing = extra.clone();
        missing.as_object_mut().unwrap().remove("unexpected_field");
        missing.as_object_mut().unwrap().remove("event");
        assert!(parse_permission_action_library_top_action_v2_spec(6, &missing).is_err());
        let mut mismatch = serde_json::from_str::<Value>("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.qualified-characteristics.v1\", \"modifier\": {\"add_abilities\": [\"Lifelink\"], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"receiver_query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}").expect("valid json");
        mismatch.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.v1"));
        assert!(parse_continuous_attached_qualified_characteristics_v1_spec(6, &mismatch).is_err());
    }
}
