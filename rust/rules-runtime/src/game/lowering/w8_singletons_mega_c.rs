//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile mega-batch submodule covering 40 `1`-card (`singleton`)
//! non-`p2_` `blocked_native` opcode/handler families starting with card names `M–R`
//! mined from `np_project_v6_wave7_final/results.jsonl` (skipping any opcode or handler
//! already covered in existing `w8_*.rs` modules), joined against `corpus_enriched_jsonl`
//! (40/40 cards matched; see `w8_reports/w8s_03_singletons_mega_c.json`).
//!
//! Covered singleton families (40 total blocked_native families across 40 unique cards):
//!  1. `cast_discarded_card_after_source_counters` (Malcolm, Alluring Scoundrel) -> `CastDiscardedCardAfterSourceCountersSpec`
//!  2. `suppress_source_combat_damage` (Master of Cruelties) -> `SuppressSourceCombatDamageSpec`
//!  3. `memory_vampire_reflexive_cast` (Memory Vampire) -> `MemoryVampireReflexiveCastSpec`
//!  4. `exile_public_graveyard_card_for_type_outcomes` (Misfortune Teller) -> `ExilePublicGraveyardCardForTypeOutcomesSpec`
//!  5. `murmurs_from_beyond_split` (Murmurs from Beyond) -> `MurmursFromBeyondSplitSpec`
//!  6. `mysterious_stranger_exile` (Mysterious Stranger) -> `MysteriousStrangerExileSpec`
//!  7. `narset_optional_discard_reflexive` (Narset of the Ancient Way) -> `NarsetOptionalDiscardReflexiveSpec`
//!  8. `token_attack_top_exile` (Neyali, Suns' Vanguard) -> `TokenAttackTopExileSpec`
//!  9. `nightsnare_target_opponent` (Nightsnare) -> `NightsnareTargetOpponentSpec`
//! 10. `damage_target_creature_and_controller_draw_x` (Nin, the Pain Artist) -> `DamageTargetCreatureAndControllerDrawXSpec`
//! 11. `change_control` (Oft-Nabbed Goat) -> `ChangeControlSpec`
//! 12. `ophidian_unblocked_optional_draw_no_combat_damage` (Ophidian) -> `OphidianUnblockedOptionalDrawNoCombatDamageSpec`
//! 13. `possibility_storm_hand_cast` (Possibility Storm) -> `PossibilityStormHandCastSpec`
//! 14. `clear_named_counters_then_untap_source` (Prize Pig) -> `ClearNamedCountersThenUntapSourceSpec`
//! 15. `greatest_reveal_target_change` (Psychic Battle) -> `GreatestRevealTargetChangeSpec`
//! 16. `inspect_opponent_shuffled_library_top` (Psychic Surgery) -> `InspectOpponentShuffledLibraryTopSpec`
//! 17. `pull_from_the_deep_regrow_spells_exile` (Pull from the Deep) -> `PullFromTheDeepRegrowSpellsExileSpec`
//! 18. `etb_each_opponent_declaration_token` (Pursued Whale) -> `EtbEachOpponentDeclarationTokenSpec`
//! 19. `quiet_contemplation_tap_freeze` (Quiet Contemplation) -> `QuietContemplationTapFreezeSpec`
//! 20. `rage_extractor_phyrexian_cast_burn` (Rage Extractor) -> `RageExtractorPhyrexianCastBurnSpec`
//! 21. `rakshasa_vizier_graveyard_exile_growth` (Rakshasa Vizier) -> `RakshasaVizierGraveyardExileGrowthSpec`
//! 22. `etb_divided_damage_per_controller_power` (Ravenous Gigantotherium) -> `EtbDividedDamagePerControllerPowerSpec`
//! 23. `red_suns_zenith_damage_exile_shuffle` (Red Sun's Zenith) -> `RedSunsZenithDamageExileShuffleSpec`
//! 24. `remove_source_named_counters_and_create_tokens` (Replicating Ring) -> `RemoveSourceNamedCountersAndCreateTokensSpec`
//! 25. `rescue_from_the_underworld_delayed_reanimate` (Rescue from the Underworld) -> `RescueFromTheUnderworldDelayedReanimateSpec`
//! 26. `restore_the_peace_bounce_damage_dealers` (Restore the Peace) -> `RestoreThePeaceBounceDamageDealersSpec`
//! 27. `ride_down_destroy_blocker_grant_trample` (Ride Down) -> `RideDownDestroyBlockerGrantTrampleSpec`
//! 28. `roar_of_resistance_attack_pay_pump` (Roar of Resistance) -> `RoarOfResistanceAttackPayPumpSpec`
//! 29. `multi_bounce_roiling_waters` (Roiling Waters) -> `MultiBounceRoilingWatersSpec`
//! 30. `repeat_blight_punisher_choice` (Rottenmouth Viper) -> `RepeatBlightPunisherChoiceSpec`
//! 31. `grant_announced_unblockable_power2_eot` (Runed Arch) -> `GrantAnnouncedUnblockablePower2EotSpec`
//! 32. `continuous.characteristics.fixed-opponent-base-toughness.v1` (Maha, Its Feathers Night) -> `ContinuousCharacteristicsFixedOpponentBaseToughnessV1Spec`
//! 33. `permission.action.double-tap-mana.v1` (Mana Reflection) -> `PermissionActionDoubleTapManaV1Spec`
//! 34. `replacement.zone.entry-tapped-rad.v1` (Mariposa Military Base) -> `ReplacementZoneEntryTappedRadV1Spec`
//! 35. `cant-be-beamed-up-continuous-v1` (Marooned) -> `CantBeBeamedUpContinuousV1Spec`
//! 36. `ability.static.battlefield-creature-activation-grant.v1` (Marvin, Murderous Mimic) -> `AbilityStaticBattlefieldCreatureActivationGrantV1Spec`
//! 37. `ability.activated.mana.artifact-hand-reveal.v1` (Metalworker) -> `AbilityActivatedManaArtifactHandRevealV1Spec`
//! 38. `replacement.zone.linked-graveyard-exile.v1` (Mimeoplasm, Revered One) -> `ReplacementZoneLinkedGraveyardExileV1Spec`
//! 39. `continuous.ability.self-experience-ward.v1` (Minthara, Merciless Soul) -> `ContinuousAbilitySelfExperienceWardV1Spec`
//! 40. `replacement.zone.entry-land-discard.v1` (Mox Diamond) -> `ReplacementZoneEntryLandDiscardV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_mega_c;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` / handler dispatch when `ctx.schema_version >= 6`:
//!      - "cast_discarded_card_after_source_counters" => `super::w8_singletons_mega_c::parse_cast_discarded_card_after_source_counters_spec(ctx.schema_version, node)`
//!      - "suppress_source_combat_damage" => `super::w8_singletons_mega_c::parse_suppress_source_combat_damage_spec(ctx.schema_version, node)`
//!      - "memory_vampire_reflexive_cast" => `super::w8_singletons_mega_c::parse_memory_vampire_reflexive_cast_spec(ctx.schema_version, node)`
//!      - "exile_public_graveyard_card_for_type_outcomes" => `super::w8_singletons_mega_c::parse_exile_public_graveyard_card_for_type_outcomes_spec(ctx.schema_version, node)`
//!      - "murmurs_from_beyond_split" => `super::w8_singletons_mega_c::parse_murmurs_from_beyond_split_spec(ctx.schema_version, node)`
//!      - "mysterious_stranger_exile" => `super::w8_singletons_mega_c::parse_mysterious_stranger_exile_spec(ctx.schema_version, node)`
//!      - "narset_optional_discard_reflexive" => `super::w8_singletons_mega_c::parse_narset_optional_discard_reflexive_spec(ctx.schema_version, node)`
//!      - "token_attack_top_exile" => `super::w8_singletons_mega_c::parse_token_attack_top_exile_spec(ctx.schema_version, node)`
//!      - "nightsnare_target_opponent" => `super::w8_singletons_mega_c::parse_nightsnare_target_opponent_spec(ctx.schema_version, node)`
//!      - "damage_target_creature_and_controller_draw_x" => `super::w8_singletons_mega_c::parse_damage_target_creature_and_controller_draw_x_spec(ctx.schema_version, node)`
//!      - "change_control" => `super::w8_singletons_mega_c::parse_change_control_spec(ctx.schema_version, node)`
//!      - "ophidian_unblocked_optional_draw_no_combat_damage" => `super::w8_singletons_mega_c::parse_ophidian_unblocked_optional_draw_no_combat_damage_spec(ctx.schema_version, node)`
//!      - "possibility_storm_hand_cast" => `super::w8_singletons_mega_c::parse_possibility_storm_hand_cast_spec(ctx.schema_version, node)`
//!      - "clear_named_counters_then_untap_source" => `super::w8_singletons_mega_c::parse_clear_named_counters_then_untap_source_spec(ctx.schema_version, node)`
//!      - "greatest_reveal_target_change" => `super::w8_singletons_mega_c::parse_greatest_reveal_target_change_spec(ctx.schema_version, node)`
//!      - "inspect_opponent_shuffled_library_top" => `super::w8_singletons_mega_c::parse_inspect_opponent_shuffled_library_top_spec(ctx.schema_version, node)`
//!      - "pull_from_the_deep_regrow_spells_exile" => `super::w8_singletons_mega_c::parse_pull_from_the_deep_regrow_spells_exile_spec(ctx.schema_version, node)`
//!      - "etb_each_opponent_declaration_token" => `super::w8_singletons_mega_c::parse_etb_each_opponent_declaration_token_spec(ctx.schema_version, node)`
//!      - "quiet_contemplation_tap_freeze" => `super::w8_singletons_mega_c::parse_quiet_contemplation_tap_freeze_spec(ctx.schema_version, node)`
//!      - "rage_extractor_phyrexian_cast_burn" => `super::w8_singletons_mega_c::parse_rage_extractor_phyrexian_cast_burn_spec(ctx.schema_version, node)`
//!      - "rakshasa_vizier_graveyard_exile_growth" => `super::w8_singletons_mega_c::parse_rakshasa_vizier_graveyard_exile_growth_spec(ctx.schema_version, node)`
//!      - "etb_divided_damage_per_controller_power" => `super::w8_singletons_mega_c::parse_etb_divided_damage_per_controller_power_spec(ctx.schema_version, node)`
//!      - "red_suns_zenith_damage_exile_shuffle" => `super::w8_singletons_mega_c::parse_red_suns_zenith_damage_exile_shuffle_spec(ctx.schema_version, node)`
//!      - "remove_source_named_counters_and_create_tokens" => `super::w8_singletons_mega_c::parse_remove_source_named_counters_and_create_tokens_spec(ctx.schema_version, node)`
//!      - "rescue_from_the_underworld_delayed_reanimate" => `super::w8_singletons_mega_c::parse_rescue_from_the_underworld_delayed_reanimate_spec(ctx.schema_version, node)`
//!      - "restore_the_peace_bounce_damage_dealers" => `super::w8_singletons_mega_c::parse_restore_the_peace_bounce_damage_dealers_spec(ctx.schema_version, node)`
//!      - "ride_down_destroy_blocker_grant_trample" => `super::w8_singletons_mega_c::parse_ride_down_destroy_blocker_grant_trample_spec(ctx.schema_version, node)`
//!      - "roar_of_resistance_attack_pay_pump" => `super::w8_singletons_mega_c::parse_roar_of_resistance_attack_pay_pump_spec(ctx.schema_version, node)`
//!      - "multi_bounce_roiling_waters" => `super::w8_singletons_mega_c::parse_multi_bounce_roiling_waters_spec(ctx.schema_version, node)`
//!      - "repeat_blight_punisher_choice" => `super::w8_singletons_mega_c::parse_repeat_blight_punisher_choice_spec(ctx.schema_version, node)`
//!      - "grant_announced_unblockable_power2_eot" => `super::w8_singletons_mega_c::parse_grant_announced_unblockable_power2_eot_spec(ctx.schema_version, node)`
//!      - "continuous.characteristics.fixed-opponent-base-toughness.v1" => `super::w8_singletons_mega_c::parse_continuous_characteristics_fixed_opponent_base_toughness_v1_spec(ctx.schema_version, node)`
//!      - "permission.action.double-tap-mana.v1" => `super::w8_singletons_mega_c::parse_permission_action_double_tap_mana_v1_spec(ctx.schema_version, node)`
//!      - "replacement.zone.entry-tapped-rad.v1" => `super::w8_singletons_mega_c::parse_replacement_zone_entry_tapped_rad_v1_spec(ctx.schema_version, node)`
//!      - "cant-be-beamed-up-continuous-v1" => `super::w8_singletons_mega_c::parse_cant_be_beamed_up_continuous_v1_spec(ctx.schema_version, node)`
//!      - "ability.static.battlefield-creature-activation-grant.v1" => `super::w8_singletons_mega_c::parse_ability_static_battlefield_creature_activation_grant_v1_spec(ctx.schema_version, node)`
//!      - "ability.activated.mana.artifact-hand-reveal.v1" => `super::w8_singletons_mega_c::parse_ability_activated_mana_artifact_hand_reveal_v1_spec(ctx.schema_version, node)`
//!      - "replacement.zone.linked-graveyard-exile.v1" => `super::w8_singletons_mega_c::parse_replacement_zone_linked_graveyard_exile_v1_spec(ctx.schema_version, node)`
//!      - "continuous.ability.self-experience-ward.v1" => `super::w8_singletons_mega_c::parse_continuous_ability_self_experience_ward_v1_spec(ctx.schema_version, node)`
//!      - "replacement.zone.entry-land-discard.v1" => `super::w8_singletons_mega_c::parse_replacement_zone_entry_land_discard_v1_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_MEGA_C_SCHEMA_VERSION: u16 = 6;

const CAST_DISCARDED_CARD_AFTER_SOURCE_COUNTERS_KEYS: &[&str] = &["op", "player", "schema_version"];
const SUPPRESS_SOURCE_COMBAT_DAMAGE_KEYS: &[&str] = &["op", "schema_version"];
const MEMORY_VAMPIRE_REFLEXIVE_CAST_KEYS: &[&str] = &["evidence_amount", "op", "player", "players", "schema_version"];
const EXILE_PUBLIC_GRAVEYARD_CARD_FOR_TYPE_OUTCOMES_KEYS: &[&str] = &["card", "op", "result"];
const MURMURS_FROM_BEYOND_SPLIT_KEYS: &[&str] = &["controller", "count", "op", "player", "schema_version", "stage"];
const MYSTERIOUS_STRANGER_EXILE_KEYS: &[&str] = &["op", "player", "schema_version"];
const NARSET_OPTIONAL_DISCARD_REFLEXIVE_KEYS: &[&str] = &["op", "player", "schema_version"];
const TOKEN_ATTACK_TOP_EXILE_KEYS: &[&str] = &["op", "player", "schema_version"];
const NIGHTSNARE_TARGET_OPPONENT_KEYS: &[&str] = &["op", "player"];
const DAMAGE_TARGET_CREATURE_AND_CONTROLLER_DRAW_X_KEYS: &[&str] = &["amount", "op", "source", "target"];
const CHANGE_CONTROL_KEYS: &[&str] = &["card", "controller", "op"];
const OPHIDIAN_UNBLOCKED_OPTIONAL_DRAW_NO_COMBAT_DAMAGE_KEYS: &[&str] = &["op", "player", "version"];
const POSSIBILITY_STORM_HAND_CAST_KEYS: &[&str] = &["op", "schema_version"];
const CLEAR_NAMED_COUNTERS_THEN_UNTAP_SOURCE_KEYS: &[&str] = &["counter", "minimum", "observed", "op", "player", "schema_version", "source"];
const GREATEST_REVEAL_TARGET_CHANGE_KEYS: &[&str] = &["excluded_name", "greatest_reveal_change", "op", "stack"];
const INSPECT_OPPONENT_SHUFFLED_LIBRARY_TOP_KEYS: &[&str] = &["library_owner", "op", "player", "schema_version", "shuffle_count"];
const PULL_FROM_THE_DEEP_REGROW_SPELLS_EXILE_KEYS: &[&str] = &["op", "player", "version"];
const ETB_EACH_OPPONENT_DECLARATION_TOKEN_KEYS: &[&str] = &["etb_each_opponent_effect", "etb_each_opponent_effect_version", "op"];
const QUIET_CONTEMPLATION_TAP_FREEZE_KEYS: &[&str] = &["op", "player", "version"];
const RAGE_EXTRACTOR_PHYREXIAN_CAST_BURN_KEYS: &[&str] = &["op", "player", "version"];
const RAKSHASA_VIZIER_GRAVEYARD_EXILE_GROWTH_KEYS: &[&str] = &["op", "player", "version"];
const ETB_DIVIDED_DAMAGE_PER_CONTROLLER_POWER_KEYS: &[&str] = &["etb_divided_damage_per_controller_power_version", "op"];
const RED_SUNS_ZENITH_DAMAGE_EXILE_SHUFFLE_KEYS: &[&str] = &["op", "player", "version"];
const REMOVE_SOURCE_NAMED_COUNTERS_AND_CREATE_TOKENS_KEYS: &[&str] = &["counter", "minimum", "observed", "op", "player", "schema_version", "source", "token"];
const RESCUE_FROM_THE_UNDERWORLD_DELAYED_REANIMATE_KEYS: &[&str] = &["op", "player"];
const RESTORE_THE_PEACE_BOUNCE_DAMAGE_DEALERS_KEYS: &[&str] = &["op", "player", "version"];
const RIDE_DOWN_DESTROY_BLOCKER_GRANT_TRAMPLE_KEYS: &[&str] = &["op", "player", "version"];
const ROAR_OF_RESISTANCE_ATTACK_PAY_PUMP_KEYS: &[&str] = &["op", "player", "version"];
const MULTI_BOUNCE_ROILING_WATERS_KEYS: &[&str] = &["op", "player"];
const REPEAT_BLIGHT_PUNISHER_CHOICE_KEYS: &[&str] = &["op", "schema_version"];
const GRANT_ANNOUNCED_UNBLOCKABLE_POWER2_EOT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const CONTINUOUS_CHARACTERISTICS_FIXED_OPPONENT_BASE_TOUGHNESS_V1_KEYS: &[&str] = &["event", "handler_id", "predicate", "schema_version", "toughness"];
const PERMISSION_ACTION_DOUBLE_TAP_MANA_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const REPLACEMENT_ZONE_ENTRY_TAPPED_RAD_V1_KEYS: &[&str] = &["amount", "event", "handler_id", "schema_version", "source_relation", "subject"];
const CANT_BE_BEAMED_UP_CONTINUOUS_V1_KEYS: &[&str] = &["clause", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_BATTLEFIELD_CREATURE_ACTIVATION_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_ARTIFACT_HAND_REVEAL_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_LINKED_GRAVEYARD_EXILE_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const CONTINUOUS_ABILITY_SELF_EXPERIENCE_WARD_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_ENTRY_LAND_DISCARD_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_MEGA_C_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_MEGA_C_SCHEMA_VERSION}, got {schema_version}"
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
            "{label} key mismatch: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(map)
}

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let s = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if s.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be a non-empty string"
        )));
    }
    Ok(s.to_owned())
}

#[allow(dead_code)]
fn exact_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    map.get(key)
        .and_then(Value::as_str)
        .map(str::to_owned)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))
}

fn exact_expected_str(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<String> {
    let actual = exact_nonempty_str(map, key, label)?;
    if actual != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must equal `{expected}`, got `{actual}`"
        )));
    }
    Ok(actual)
}

fn exact_i64(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<i64> {
    map.get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an integer")))
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_string_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key}[{idx}] must be a string"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key}[{idx}] must be non-empty"
            )));
        }
        out.push(s.to_owned());
    }
    Ok(out)
}

fn exact_array_ref<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a [Value]> {
    map.get(key)
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))
}

fn exact_nullable_json(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<Value>> {
    let val = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} is missing")))?;
    if val.is_null() {
        Ok(None)
    } else {
        Ok(Some(val.clone()))
    }
}

#[allow(dead_code)]
fn exact_object_value(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Value> {
    let val = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} is missing")))?;
    if !val.is_object() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be a JSON object"
        )));
    }
    Ok(val.clone())
}

#[allow(dead_code)]
fn exact_json_vec(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<Value>> {
    Ok(exact_array_ref(map, key, label)?.to_vec())
}

#[allow(dead_code)]
fn exact_any_value(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Value> {
    map.get(key)
        .cloned()
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} is missing")))
}

// ---------------------------------------------------------------------------
// Strict Nested Spec Types
// ---------------------------------------------------------------------------

const EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECCREATURETOKENCHARACTERISTICS_KEYS: &[&str] = &["colors", "literal_token_name_version", "power", "toughness", "type_line"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureTokenCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

fn parse_exilepublicgraveyardcardfortypeoutcomesresultspeccreaturetokencharacteristics(value: &Value, label: &str) -> LoweringResult<ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureTokenCharacteristics> {
    let map = expect_exact_object(value, EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECCREATURETOKENCHARACTERISTICS_KEYS, label)?;
    let colors = exact_string_vec(map, "colors", label)?;
    let literal_token_name_version = exact_i64(map, "literal_token_name_version", label)?;
    let power = exact_nonempty_str(map, "power", label)?;
    let toughness = exact_nonempty_str(map, "toughness", label)?;
    let type_line = exact_nonempty_str(map, "type_line", label)?;
    Ok(ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureTokenCharacteristics {
        colors,
        literal_token_name_version,
        power,
        toughness,
        type_line,
    })
}

const EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECCREATURETOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureToken {
    pub characteristics: ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

fn parse_exilepublicgraveyardcardfortypeoutcomesresultspeccreaturetoken(value: &Value, label: &str) -> LoweringResult<ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureToken> {
    let map = expect_exact_object(value, EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECCREATURETOKEN_KEYS, label)?;
    let characteristics = parse_exilepublicgraveyardcardfortypeoutcomesresultspeccreaturetokencharacteristics(map.get("characteristics").ok_or_else(|| LoweringError::native(format!("missing field `characteristics` in {label}")))?, label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;
    let name = exact_nonempty_str(map, "name", label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    let quantity = exact_i64(map, "quantity", label)?;
    Ok(ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureToken {
        characteristics,
        controller,
        name,
        op,
        quantity,
    })
}

const EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECTREASURETOKENCHARACTERISTICS_KEYS: &[&str] = &["activated_ability_profile", "display_text", "literal_token_name_version", "type_line"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureTokenCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

fn parse_exilepublicgraveyardcardfortypeoutcomesresultspectreasuretokencharacteristics(value: &Value, label: &str) -> LoweringResult<ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureTokenCharacteristics> {
    let map = expect_exact_object(value, EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECTREASURETOKENCHARACTERISTICS_KEYS, label)?;
    let activated_ability_profile = exact_nonempty_str(map, "activated_ability_profile", label)?;
    let display_text = exact_nonempty_str(map, "display_text", label)?;
    let literal_token_name_version = exact_i64(map, "literal_token_name_version", label)?;
    let type_line = exact_nonempty_str(map, "type_line", label)?;
    Ok(ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureTokenCharacteristics {
        activated_ability_profile,
        display_text,
        literal_token_name_version,
        type_line,
    })
}

const EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECTREASURETOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureToken {
    pub characteristics: ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

fn parse_exilepublicgraveyardcardfortypeoutcomesresultspectreasuretoken(value: &Value, label: &str) -> LoweringResult<ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureToken> {
    let map = expect_exact_object(value, EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPECTREASURETOKEN_KEYS, label)?;
    let characteristics = parse_exilepublicgraveyardcardfortypeoutcomesresultspectreasuretokencharacteristics(map.get("characteristics").ok_or_else(|| LoweringError::native(format!("missing field `characteristics` in {label}")))?, label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;
    let name = exact_nonempty_str(map, "name", label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    let quantity = exact_i64(map, "quantity", label)?;
    Ok(ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureToken {
        characteristics,
        controller,
        name,
        op,
        quantity,
    })
}

const EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPEC_KEYS: &[&str] = &["creature_token", "schema_version", "treasure_token"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTypeOutcomesResultSpec {
    pub creature_token: ExilePublicGraveyardCardForTypeOutcomesResultSpecCreatureToken,
    pub schema_version: i64,
    pub treasure_token: ExilePublicGraveyardCardForTypeOutcomesResultSpecTreasureToken,
}

fn parse_exilepublicgraveyardcardfortypeoutcomesresultspec(value: &Value, label: &str) -> LoweringResult<ExilePublicGraveyardCardForTypeOutcomesResultSpec> {
    let map = expect_exact_object(value, EXILEPUBLICGRAVEYARDCARDFORTYPEOUTCOMESRESULTSPEC_KEYS, label)?;
    let creature_token = parse_exilepublicgraveyardcardfortypeoutcomesresultspeccreaturetoken(map.get("creature_token").ok_or_else(|| LoweringError::native(format!("missing field `creature_token` in {label}")))?, label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let treasure_token = parse_exilepublicgraveyardcardfortypeoutcomesresultspectreasuretoken(map.get("treasure_token").ok_or_else(|| LoweringError::native(format!("missing field `treasure_token` in {label}")))?, label)?;
    Ok(ExilePublicGraveyardCardForTypeOutcomesResultSpec {
        creature_token,
        schema_version,
        treasure_token,
    })
}

const CLEARNAMEDCOUNTERSTHENUNTAPSOURCEOBSERVEDSPEC_KEYS: &[&str] = &["binding_id", "characteristic", "coefficient", "counter_name", "history_fact", "kind", "origin", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ClearNamedCountersThenUntapSourceObservedSpec {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

fn parse_clearnamedcountersthenuntapsourceobservedspec(value: &Value, label: &str) -> LoweringResult<ClearNamedCountersThenUntapSourceObservedSpec> {
    let map = expect_exact_object(value, CLEARNAMEDCOUNTERSTHENUNTAPSOURCEOBSERVEDSPEC_KEYS, label)?;
    let binding_id = exact_nullable_json(map, "binding_id", label)?;
    let characteristic = exact_nullable_json(map, "characteristic", label)?;
    let coefficient = exact_i64(map, "coefficient", label)?;
    let counter_name = exact_nonempty_str(map, "counter_name", label)?;
    let history_fact = exact_nullable_json(map, "history_fact", label)?;
    let kind = exact_nonempty_str(map, "kind", label)?;
    let origin = exact_nonempty_str(map, "origin", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(ClearNamedCountersThenUntapSourceObservedSpec {
        binding_id,
        characteristic,
        coefficient,
        counter_name,
        history_fact,
        kind,
        origin,
        schema_version,
    })
}

const ETBEACHOPPONENTDECLARATIONTOKENETBEACHOPPONENTEFFECTSPEC_KEYS: &[&str] = &["cant_block", "colors", "controlled_attack_each_combat", "controller", "power", "quantity", "subtype", "toughness"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentDeclarationTokenEtbEachOpponentEffectSpec {
    pub cant_block: bool,
    pub colors: Vec<String>,
    pub controlled_attack_each_combat: bool,
    pub controller: String,
    pub power: String,
    pub quantity: i64,
    pub subtype: String,
    pub toughness: String,
}

fn parse_etbeachopponentdeclarationtokenetbeachopponenteffectspec(value: &Value, label: &str) -> LoweringResult<EtbEachOpponentDeclarationTokenEtbEachOpponentEffectSpec> {
    let map = expect_exact_object(value, ETBEACHOPPONENTDECLARATIONTOKENETBEACHOPPONENTEFFECTSPEC_KEYS, label)?;
    let cant_block = exact_bool(map, "cant_block", label)?;
    let colors = exact_string_vec(map, "colors", label)?;
    let controlled_attack_each_combat = exact_bool(map, "controlled_attack_each_combat", label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;
    let power = exact_nonempty_str(map, "power", label)?;
    let quantity = exact_i64(map, "quantity", label)?;
    let subtype = exact_nonempty_str(map, "subtype", label)?;
    let toughness = exact_nonempty_str(map, "toughness", label)?;
    Ok(EtbEachOpponentDeclarationTokenEtbEachOpponentEffectSpec {
        cant_block,
        colors,
        controlled_attack_each_combat,
        controller,
        power,
        quantity,
        subtype,
        toughness,
    })
}

const REMOVESOURCENAMEDCOUNTERSANDCREATETOKENSOBSERVEDSPEC_KEYS: &[&str] = &["binding_id", "characteristic", "coefficient", "counter_name", "history_fact", "kind", "origin", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveSourceNamedCountersAndCreateTokensObservedSpec {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

fn parse_removesourcenamedcountersandcreatetokensobservedspec(value: &Value, label: &str) -> LoweringResult<RemoveSourceNamedCountersAndCreateTokensObservedSpec> {
    let map = expect_exact_object(value, REMOVESOURCENAMEDCOUNTERSANDCREATETOKENSOBSERVEDSPEC_KEYS, label)?;
    let binding_id = exact_nullable_json(map, "binding_id", label)?;
    let characteristic = exact_nullable_json(map, "characteristic", label)?;
    let coefficient = exact_i64(map, "coefficient", label)?;
    let counter_name = exact_nonempty_str(map, "counter_name", label)?;
    let history_fact = exact_nullable_json(map, "history_fact", label)?;
    let kind = exact_nonempty_str(map, "kind", label)?;
    let origin = exact_nonempty_str(map, "origin", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(RemoveSourceNamedCountersAndCreateTokensObservedSpec {
        binding_id,
        characteristic,
        coefficient,
        counter_name,
        history_fact,
        kind,
        origin,
        schema_version,
    })
}

const REMOVESOURCENAMEDCOUNTERSANDCREATETOKENSTOKENSPECCHARACTERISTICS_KEYS: &[&str] = &["activated_ability_profile", "colors", "display_text", "literal_token_name_version", "type_line"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveSourceNamedCountersAndCreateTokensTokenSpecCharacteristics {
    pub activated_ability_profile: String,
    pub colors: Vec<String>,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

fn parse_removesourcenamedcountersandcreatetokenstokenspeccharacteristics(value: &Value, label: &str) -> LoweringResult<RemoveSourceNamedCountersAndCreateTokensTokenSpecCharacteristics> {
    let map = expect_exact_object(value, REMOVESOURCENAMEDCOUNTERSANDCREATETOKENSTOKENSPECCHARACTERISTICS_KEYS, label)?;
    let activated_ability_profile = exact_nonempty_str(map, "activated_ability_profile", label)?;
    let colors = exact_string_vec(map, "colors", label)?;
    let display_text = exact_nonempty_str(map, "display_text", label)?;
    let literal_token_name_version = exact_i64(map, "literal_token_name_version", label)?;
    let type_line = exact_nonempty_str(map, "type_line", label)?;
    Ok(RemoveSourceNamedCountersAndCreateTokensTokenSpecCharacteristics {
        activated_ability_profile,
        colors,
        display_text,
        literal_token_name_version,
        type_line,
    })
}

const REMOVESOURCENAMEDCOUNTERSANDCREATETOKENSTOKENSPEC_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveSourceNamedCountersAndCreateTokensTokenSpec {
    pub characteristics: RemoveSourceNamedCountersAndCreateTokensTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

fn parse_removesourcenamedcountersandcreatetokenstokenspec(value: &Value, label: &str) -> LoweringResult<RemoveSourceNamedCountersAndCreateTokensTokenSpec> {
    let map = expect_exact_object(value, REMOVESOURCENAMEDCOUNTERSANDCREATETOKENSTOKENSPEC_KEYS, label)?;
    let characteristics = parse_removesourcenamedcountersandcreatetokenstokenspeccharacteristics(map.get("characteristics").ok_or_else(|| LoweringError::native(format!("missing field `characteristics` in {label}")))?, label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;
    let name = exact_nonempty_str(map, "name", label)?;
    let op = exact_nonempty_str(map, "op", label)?;
    let quantity = exact_i64(map, "quantity", label)?;
    Ok(RemoveSourceNamedCountersAndCreateTokensTokenSpec {
        characteristics,
        controller,
        name,
        op,
        quantity,
    })
}

const GRANTANNOUNCEDUNBLOCKABLEPOWER2EOTMAXIMUMTARGETSSPEC_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAnnouncedUnblockablePower2EotMaximumTargetsSpec {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

fn parse_grantannouncedunblockablepower2eotmaximumtargetsspec(value: &Value, label: &str) -> LoweringResult<GrantAnnouncedUnblockablePower2EotMaximumTargetsSpec> {
    let map = expect_exact_object(value, GRANTANNOUNCEDUNBLOCKABLEPOWER2EOTMAXIMUMTARGETSSPEC_KEYS, label)?;
    let coefficient = exact_i64(map, "coefficient", label)?;
    let kind = exact_nonempty_str(map, "kind", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(GrantAnnouncedUnblockablePower2EotMaximumTargetsSpec {
        coefficient,
        kind,
        schema_version,
    })
}

const CONTINUOUSCHARACTERISTICSFIXEDOPPONENTBASETOUGHNESSV1PREDICATESPEC_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedOpponentBaseToughnessV1PredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

fn parse_continuouscharacteristicsfixedopponentbasetoughnessv1predicatespec(value: &Value, label: &str) -> LoweringResult<ContinuousCharacteristicsFixedOpponentBaseToughnessV1PredicateSpec> {
    let map = expect_exact_object(value, CONTINUOUSCHARACTERISTICSFIXEDOPPONENTBASETOUGHNESSV1PREDICATESPEC_KEYS, label)?;
    let colors_all = exact_string_vec(map, "colors_all", label)?;
    let colors_any = exact_string_vec(map, "colors_any", label)?;
    let controller = exact_nullable_json(map, "controller", label)?;
    let exclude_ref = exact_nullable_json(map, "exclude_ref", label)?;
    let excluded_types = exact_string_vec(map, "excluded_types", label)?;
    let include_phased_out = exact_bool(map, "include_phased_out", label)?;
    let keywords_all = exact_string_vec(map, "keywords_all", label)?;
    let known_to_actor = exact_nullable_json(map, "known_to_actor", label)?;
    let owner = exact_nullable_json(map, "owner", label)?;
    let subtypes_all = exact_string_vec(map, "subtypes_all", label)?;
    let supertypes_all = exact_string_vec(map, "supertypes_all", label)?;
    let tapped = exact_nullable_json(map, "tapped", label)?;
    let token = exact_nullable_json(map, "token", label)?;
    let types_all = exact_string_vec(map, "types_all", label)?;
    let types_any = exact_string_vec(map, "types_any", label)?;
    let zones = exact_string_vec(map, "zones", label)?;
    Ok(ContinuousCharacteristicsFixedOpponentBaseToughnessV1PredicateSpec {
        colors_all,
        colors_any,
        controller,
        exclude_ref,
        excluded_types,
        include_phased_out,
        keywords_all,
        known_to_actor,
        owner,
        subtypes_all,
        supertypes_all,
        tapped,
        token,
        types_all,
        types_any,
        zones,
    })
}

const REPLACEMENTZONEENTRYTAPPEDRADV1SUBJECTSPEC_KEYS: &[&str] = &["types_all"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryTappedRadV1SubjectSpec {
    pub types_all: Vec<String>,
}

fn parse_replacementzoneentrytappedradv1subjectspec(value: &Value, label: &str) -> LoweringResult<ReplacementZoneEntryTappedRadV1SubjectSpec> {
    let map = expect_exact_object(value, REPLACEMENTZONEENTRYTAPPEDRADV1SUBJECTSPEC_KEYS, label)?;
    let types_all = exact_string_vec(map, "types_all", label)?;
    Ok(ReplacementZoneEntryTappedRadV1SubjectSpec {
        types_all,
    })
}

const CANTBEBEAMEDUPCONTINUOUSV1CLAUSESPEC_KEYS: &[&str] = &["grant_source", "restriction", "schema_version", "scope"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CantBeBeamedUpContinuousV1ClauseSpec {
    pub grant_source: Option<Value>,
    pub restriction: String,
    pub schema_version: i64,
    pub scope: String,
}

fn parse_cantbebeamedupcontinuousv1clausespec(value: &Value, label: &str) -> LoweringResult<CantBeBeamedUpContinuousV1ClauseSpec> {
    let map = expect_exact_object(value, CANTBEBEAMEDUPCONTINUOUSV1CLAUSESPEC_KEYS, label)?;
    let grant_source = exact_nullable_json(map, "grant_source", label)?;
    let restriction = exact_nonempty_str(map, "restriction", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let scope = exact_nonempty_str(map, "scope", label)?;
    Ok(CantBeBeamedUpContinuousV1ClauseSpec {
        grant_source,
        restriction,
        schema_version,
        scope,
    })
}

const ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPECMANACOST_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaArtifactHandRevealV1AbilitySpecManaCost {
    pub b: i64,
    pub c: i64,
    pub g: i64,
    pub generic: i64,
    pub r: i64,
    pub u: i64,
    pub w: i64,
}

fn parse_abilityactivatedmanaartifacthandrevealv1abilityspecmanacost(value: &Value, label: &str) -> LoweringResult<AbilityActivatedManaArtifactHandRevealV1AbilitySpecManaCost> {
    let map = expect_exact_object(value, ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPECMANACOST_KEYS, label)?;
    let b = exact_i64(map, "B", label)?;
    let c = exact_i64(map, "C", label)?;
    let g = exact_i64(map, "G", label)?;
    let generic = exact_i64(map, "GENERIC", label)?;
    let r = exact_i64(map, "R", label)?;
    let u = exact_i64(map, "U", label)?;
    let w = exact_i64(map, "W", label)?;
    Ok(AbilityActivatedManaArtifactHandRevealV1AbilitySpecManaCost {
        b,
        c,
        g,
        generic,
        r,
        u,
        w,
    })
}

const ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPECMODESITEMBUNDLE_KEYS: &[&str] = &["B", "C", "G", "R", "U", "W"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItemBundle {
    pub b: i64,
    pub c: i64,
    pub g: i64,
    pub r: i64,
    pub u: i64,
    pub w: i64,
}

fn parse_abilityactivatedmanaartifacthandrevealv1abilityspecmodesitembundle(value: &Value, label: &str) -> LoweringResult<AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItemBundle> {
    let map = expect_exact_object(value, ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPECMODESITEMBUNDLE_KEYS, label)?;
    let b = exact_i64(map, "B", label)?;
    let c = exact_i64(map, "C", label)?;
    let g = exact_i64(map, "G", label)?;
    let r = exact_i64(map, "R", label)?;
    let u = exact_i64(map, "U", label)?;
    let w = exact_i64(map, "W", label)?;
    Ok(AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItemBundle {
        b,
        c,
        g,
        r,
        u,
        w,
    })
}

const ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPECMODESITEM_KEYS: &[&str] = &["bundle"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItem {
    pub bundle: AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItemBundle,
}

fn parse_abilityactivatedmanaartifacthandrevealv1abilityspecmodesitem(value: &Value, label: &str) -> LoweringResult<AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItem> {
    let map = expect_exact_object(value, ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPECMODESITEM_KEYS, label)?;
    let bundle = parse_abilityactivatedmanaartifacthandrevealv1abilityspecmodesitembundle(map.get("bundle").ok_or_else(|| LoweringError::native(format!("missing field `bundle` in {label}")))?, label)?;
    Ok(AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItem {
        bundle,
    })
}

const ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPEC_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "tap_source"];

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaArtifactHandRevealV1AbilitySpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaArtifactHandRevealV1AbilitySpecManaCost,
    pub modes: Vec<AbilityActivatedManaArtifactHandRevealV1AbilitySpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

fn parse_abilityactivatedmanaartifacthandrevealv1abilityspec(value: &Value, label: &str) -> LoweringResult<AbilityActivatedManaArtifactHandRevealV1AbilitySpec> {
    let map = expect_exact_object(value, ABILITYACTIVATEDMANAARTIFACTHANDREVEALV1ABILITYSPEC_KEYS, label)?;
    let ability_id = exact_nonempty_str(map, "ability_id", label)?;
    let cost_text = exact_nonempty_str(map, "cost_text", label)?;
    let effect_text = exact_nonempty_str(map, "effect_text", label)?;
    let life_payment = exact_i64(map, "life_payment", label)?;
    let line_index = exact_i64(map, "line_index", label)?;
    let mana_cost = parse_abilityactivatedmanaartifacthandrevealv1abilityspecmanacost(map.get("mana_cost").ok_or_else(|| LoweringError::native(format!("missing field `mana_cost` in {label}")))?, label)?;
    let modes = exact_array_ref(map, "modes", label)?
        .iter()
        .enumerate()
        .map(|(i, item)| parse_abilityactivatedmanaartifacthandrevealv1abilityspecmodesitem(item, &format!("{label}.modes[{i}]")))
        .collect::<LoweringResult<Vec<_>>>()?;
    let oracle_line = exact_nonempty_str(map, "oracle_line", label)?;
    let sacrifice_source = exact_bool(map, "sacrifice_source", label)?;
    let tap_source = exact_bool(map, "tap_source", label)?;
    Ok(AbilityActivatedManaArtifactHandRevealV1AbilitySpec {
        ability_id,
        cost_text,
        effect_text,
        life_payment,
        line_index,
        mana_cost,
        modes,
        oracle_line,
        sacrifice_source,
        tap_source,
    })
}

// ---------------------------------------------------------------------------
// 40 Singleton Family Spec Types & Schema-v6 Parsers
// ---------------------------------------------------------------------------

// 1. `cast_discarded_card_after_source_counters` (Malcolm, Alluring Scoundrel | trigger:front:n3)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastDiscardedCardAfterSourceCountersSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_cast_discarded_card_after_source_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<CastDiscardedCardAfterSourceCountersSpec> {
    let label = "cast_discarded_card_after_source_counters";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CAST_DISCARDED_CARD_AFTER_SOURCE_COUNTERS_KEYS, label)?;
    let op = exact_expected_str(map, "op", "cast_discarded_card_after_source_counters", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(CastDiscardedCardAfterSourceCountersSpec {
        op,
        player,
        schema_version,
    })
}

// 2. `suppress_source_combat_damage` (Master of Cruelties | trigger:front:n3)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SuppressSourceCombatDamageSpec {
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_suppress_source_combat_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<SuppressSourceCombatDamageSpec> {
    let label = "suppress_source_combat_damage";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, SUPPRESS_SOURCE_COMBAT_DAMAGE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "suppress_source_combat_damage", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(SuppressSourceCombatDamageSpec {
        op,
        schema_version,
    })
}

// 3. `memory_vampire_reflexive_cast` (Memory Vampire | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryVampireReflexiveCastSpec {
    pub evidence_amount: i64,
    pub op: String,
    pub player: String,
    pub players: String,
    pub schema_version: i64,
}

pub fn parse_memory_vampire_reflexive_cast_spec(schema_version: u16, value: &Value) -> LoweringResult<MemoryVampireReflexiveCastSpec> {
    let label = "memory_vampire_reflexive_cast";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MEMORY_VAMPIRE_REFLEXIVE_CAST_KEYS, label)?;
    let evidence_amount = exact_i64(map, "evidence_amount", label)?;
    let op = exact_expected_str(map, "op", "memory_vampire_reflexive_cast", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let players = exact_nonempty_str(map, "players", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(MemoryVampireReflexiveCastSpec {
        evidence_amount,
        op,
        player,
        players,
        schema_version,
    })
}

// 4. `exile_public_graveyard_card_for_type_outcomes` (Misfortune Teller | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTypeOutcomesSpec {
    pub card: String,
    pub op: String,
    pub result: ExilePublicGraveyardCardForTypeOutcomesResultSpec,
}

pub fn parse_exile_public_graveyard_card_for_type_outcomes_spec(schema_version: u16, value: &Value) -> LoweringResult<ExilePublicGraveyardCardForTypeOutcomesSpec> {
    let label = "exile_public_graveyard_card_for_type_outcomes";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, EXILE_PUBLIC_GRAVEYARD_CARD_FOR_TYPE_OUTCOMES_KEYS, label)?;
    let card = exact_nonempty_str(map, "card", label)?;
    let op = exact_expected_str(map, "op", "exile_public_graveyard_card_for_type_outcomes", label)?;
    let result = parse_exilepublicgraveyardcardfortypeoutcomesresultspec(map.get("result").ok_or_else(|| LoweringError::native(format!("missing field `result` in {label}")))?, label)?;
    Ok(ExilePublicGraveyardCardForTypeOutcomesSpec {
        card,
        op,
        result,
    })
}

// 5. `murmurs_from_beyond_split` (Murmurs from Beyond | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MurmursFromBeyondSplitSpec {
    pub controller: String,
    pub count: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stage: String,
}

pub fn parse_murmurs_from_beyond_split_spec(schema_version: u16, value: &Value) -> LoweringResult<MurmursFromBeyondSplitSpec> {
    let label = "murmurs_from_beyond_split";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MURMURS_FROM_BEYOND_SPLIT_KEYS, label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;
    let count = exact_i64(map, "count", label)?;
    let op = exact_expected_str(map, "op", "murmurs_from_beyond_split", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let stage = exact_nonempty_str(map, "stage", label)?;
    Ok(MurmursFromBeyondSplitSpec {
        controller,
        count,
        op,
        player,
        schema_version,
        stage,
    })
}

// 6. `mysterious_stranger_exile` (Mysterious Stranger | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MysteriousStrangerExileSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_mysterious_stranger_exile_spec(schema_version: u16, value: &Value) -> LoweringResult<MysteriousStrangerExileSpec> {
    let label = "mysterious_stranger_exile";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MYSTERIOUS_STRANGER_EXILE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "mysterious_stranger_exile", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(MysteriousStrangerExileSpec {
        op,
        player,
        schema_version,
    })
}

// 7. `narset_optional_discard_reflexive` (Narset of the Ancient Way | ability:ab2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NarsetOptionalDiscardReflexiveSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_narset_optional_discard_reflexive_spec(schema_version: u16, value: &Value) -> LoweringResult<NarsetOptionalDiscardReflexiveSpec> {
    let label = "narset_optional_discard_reflexive";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, NARSET_OPTIONAL_DISCARD_REFLEXIVE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "narset_optional_discard_reflexive", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(NarsetOptionalDiscardReflexiveSpec {
        op,
        player,
        schema_version,
    })
}

// 8. `token_attack_top_exile` (Neyali, Suns' Vanguard | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenAttackTopExileSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_token_attack_top_exile_spec(schema_version: u16, value: &Value) -> LoweringResult<TokenAttackTopExileSpec> {
    let label = "token_attack_top_exile";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, TOKEN_ATTACK_TOP_EXILE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "token_attack_top_exile", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(TokenAttackTopExileSpec {
        op,
        player,
        schema_version,
    })
}

// 9. `nightsnare_target_opponent` (Nightsnare | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NightsnareTargetOpponentSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_nightsnare_target_opponent_spec(schema_version: u16, value: &Value) -> LoweringResult<NightsnareTargetOpponentSpec> {
    let label = "nightsnare_target_opponent";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, NIGHTSNARE_TARGET_OPPONENT_KEYS, label)?;
    let op = exact_expected_str(map, "op", "nightsnare_target_opponent", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    Ok(NightsnareTargetOpponentSpec {
        op,
        player,
    })
}

// 10. `damage_target_creature_and_controller_draw_x` (Nin, the Pain Artist | ability:ab1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageTargetCreatureAndControllerDrawXSpec {
    pub amount: String,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_target_creature_and_controller_draw_x_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageTargetCreatureAndControllerDrawXSpec> {
    let label = "damage_target_creature_and_controller_draw_x";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, DAMAGE_TARGET_CREATURE_AND_CONTROLLER_DRAW_X_KEYS, label)?;
    let amount = exact_nonempty_str(map, "amount", label)?;
    let op = exact_expected_str(map, "op", "damage_target_creature_and_controller_draw_x", label)?;
    let source = exact_nonempty_str(map, "source", label)?;
    let target = exact_nonempty_str(map, "target", label)?;
    Ok(DamageTargetCreatureAndControllerDrawXSpec {
        amount,
        op,
        source,
        target,
    })
}

// 11. `change_control` (Oft-Nabbed Goat | ability:ab1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChangeControlSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
}

pub fn parse_change_control_spec(schema_version: u16, value: &Value) -> LoweringResult<ChangeControlSpec> {
    let label = "change_control";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CHANGE_CONTROL_KEYS, label)?;
    let card = exact_nonempty_str(map, "card", label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;
    let op = exact_expected_str(map, "op", "change_control", label)?;
    Ok(ChangeControlSpec {
        card,
        controller,
        op,
    })
}

// 12. `ophidian_unblocked_optional_draw_no_combat_damage` (Ophidian | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OphidianUnblockedOptionalDrawNoCombatDamageSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_ophidian_unblocked_optional_draw_no_combat_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<OphidianUnblockedOptionalDrawNoCombatDamageSpec> {
    let label = "ophidian_unblocked_optional_draw_no_combat_damage";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, OPHIDIAN_UNBLOCKED_OPTIONAL_DRAW_NO_COMBAT_DAMAGE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "ophidian_unblocked_optional_draw_no_combat_damage", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(OphidianUnblockedOptionalDrawNoCombatDamageSpec {
        op,
        player,
        version,
    })
}

// 13. `possibility_storm_hand_cast` (Possibility Storm | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PossibilityStormHandCastSpec {
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_possibility_storm_hand_cast_spec(schema_version: u16, value: &Value) -> LoweringResult<PossibilityStormHandCastSpec> {
    let label = "possibility_storm_hand_cast";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, POSSIBILITY_STORM_HAND_CAST_KEYS, label)?;
    let op = exact_expected_str(map, "op", "possibility_storm_hand_cast", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(PossibilityStormHandCastSpec {
        op,
        schema_version,
    })
}

// 14. `clear_named_counters_then_untap_source` (Prize Pig | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ClearNamedCountersThenUntapSourceSpec {
    pub counter: String,
    pub minimum: i64,
    pub observed: ClearNamedCountersThenUntapSourceObservedSpec,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_clear_named_counters_then_untap_source_spec(schema_version: u16, value: &Value) -> LoweringResult<ClearNamedCountersThenUntapSourceSpec> {
    let label = "clear_named_counters_then_untap_source";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CLEAR_NAMED_COUNTERS_THEN_UNTAP_SOURCE_KEYS, label)?;
    let counter = exact_nonempty_str(map, "counter", label)?;
    let minimum = exact_i64(map, "minimum", label)?;
    let observed = parse_clearnamedcountersthenuntapsourceobservedspec(map.get("observed").ok_or_else(|| LoweringError::native(format!("missing field `observed` in {label}")))?, label)?;
    let op = exact_expected_str(map, "op", "clear_named_counters_then_untap_source", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let source = exact_nonempty_str(map, "source", label)?;
    Ok(ClearNamedCountersThenUntapSourceSpec {
        counter,
        minimum,
        observed,
        op,
        player,
        schema_version,
        source,
    })
}

// 15. `greatest_reveal_target_change` (Psychic Battle | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GreatestRevealTargetChangeSpec {
    pub excluded_name: String,
    pub greatest_reveal_change: i64,
    pub op: String,
    pub stack: String,
}

pub fn parse_greatest_reveal_target_change_spec(schema_version: u16, value: &Value) -> LoweringResult<GreatestRevealTargetChangeSpec> {
    let label = "greatest_reveal_target_change";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GREATEST_REVEAL_TARGET_CHANGE_KEYS, label)?;
    let excluded_name = exact_nonempty_str(map, "excluded_name", label)?;
    let greatest_reveal_change = exact_i64(map, "greatest_reveal_change", label)?;
    let op = exact_expected_str(map, "op", "greatest_reveal_target_change", label)?;
    let stack = exact_nonempty_str(map, "stack", label)?;
    Ok(GreatestRevealTargetChangeSpec {
        excluded_name,
        greatest_reveal_change,
        op,
        stack,
    })
}

// 16. `inspect_opponent_shuffled_library_top` (Psychic Surgery | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InspectOpponentShuffledLibraryTopSpec {
    pub library_owner: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub shuffle_count: String,
}

pub fn parse_inspect_opponent_shuffled_library_top_spec(schema_version: u16, value: &Value) -> LoweringResult<InspectOpponentShuffledLibraryTopSpec> {
    let label = "inspect_opponent_shuffled_library_top";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, INSPECT_OPPONENT_SHUFFLED_LIBRARY_TOP_KEYS, label)?;
    let library_owner = exact_nonempty_str(map, "library_owner", label)?;
    let op = exact_expected_str(map, "op", "inspect_opponent_shuffled_library_top", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let shuffle_count = exact_nonempty_str(map, "shuffle_count", label)?;
    Ok(InspectOpponentShuffledLibraryTopSpec {
        library_owner,
        op,
        player,
        schema_version,
        shuffle_count,
    })
}

// 17. `pull_from_the_deep_regrow_spells_exile` (Pull from the Deep | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PullFromTheDeepRegrowSpellsExileSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_pull_from_the_deep_regrow_spells_exile_spec(schema_version: u16, value: &Value) -> LoweringResult<PullFromTheDeepRegrowSpellsExileSpec> {
    let label = "pull_from_the_deep_regrow_spells_exile";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PULL_FROM_THE_DEEP_REGROW_SPELLS_EXILE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "pull_from_the_deep_regrow_spells_exile", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(PullFromTheDeepRegrowSpellsExileSpec {
        op,
        player,
        version,
    })
}

// 18. `etb_each_opponent_declaration_token` (Pursued Whale | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentDeclarationTokenSpec {
    pub etb_each_opponent_effect: EtbEachOpponentDeclarationTokenEtbEachOpponentEffectSpec,
    pub etb_each_opponent_effect_version: i64,
    pub op: String,
}

pub fn parse_etb_each_opponent_declaration_token_spec(schema_version: u16, value: &Value) -> LoweringResult<EtbEachOpponentDeclarationTokenSpec> {
    let label = "etb_each_opponent_declaration_token";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, ETB_EACH_OPPONENT_DECLARATION_TOKEN_KEYS, label)?;
    let etb_each_opponent_effect = parse_etbeachopponentdeclarationtokenetbeachopponenteffectspec(map.get("etb_each_opponent_effect").ok_or_else(|| LoweringError::native(format!("missing field `etb_each_opponent_effect` in {label}")))?, label)?;
    let etb_each_opponent_effect_version = exact_i64(map, "etb_each_opponent_effect_version", label)?;
    let op = exact_expected_str(map, "op", "etb_each_opponent_declaration_token", label)?;
    Ok(EtbEachOpponentDeclarationTokenSpec {
        etb_each_opponent_effect,
        etb_each_opponent_effect_version,
        op,
    })
}

// 19. `quiet_contemplation_tap_freeze` (Quiet Contemplation | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QuietContemplationTapFreezeSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_quiet_contemplation_tap_freeze_spec(schema_version: u16, value: &Value) -> LoweringResult<QuietContemplationTapFreezeSpec> {
    let label = "quiet_contemplation_tap_freeze";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, QUIET_CONTEMPLATION_TAP_FREEZE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "quiet_contemplation_tap_freeze", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(QuietContemplationTapFreezeSpec {
        op,
        player,
        version,
    })
}

// 20. `rage_extractor_phyrexian_cast_burn` (Rage Extractor | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RageExtractorPhyrexianCastBurnSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_rage_extractor_phyrexian_cast_burn_spec(schema_version: u16, value: &Value) -> LoweringResult<RageExtractorPhyrexianCastBurnSpec> {
    let label = "rage_extractor_phyrexian_cast_burn";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RAGE_EXTRACTOR_PHYREXIAN_CAST_BURN_KEYS, label)?;
    let op = exact_expected_str(map, "op", "rage_extractor_phyrexian_cast_burn", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(RageExtractorPhyrexianCastBurnSpec {
        op,
        player,
        version,
    })
}

// 21. `rakshasa_vizier_graveyard_exile_growth` (Rakshasa Vizier | trigger:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RakshasaVizierGraveyardExileGrowthSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_rakshasa_vizier_graveyard_exile_growth_spec(schema_version: u16, value: &Value) -> LoweringResult<RakshasaVizierGraveyardExileGrowthSpec> {
    let label = "rakshasa_vizier_graveyard_exile_growth";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RAKSHASA_VIZIER_GRAVEYARD_EXILE_GROWTH_KEYS, label)?;
    let op = exact_expected_str(map, "op", "rakshasa_vizier_graveyard_exile_growth", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(RakshasaVizierGraveyardExileGrowthSpec {
        op,
        player,
        version,
    })
}

// 22. `etb_divided_damage_per_controller_power` (Ravenous Gigantotherium | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbDividedDamagePerControllerPowerSpec {
    pub etb_divided_damage_per_controller_power_version: i64,
    pub op: String,
}

pub fn parse_etb_divided_damage_per_controller_power_spec(schema_version: u16, value: &Value) -> LoweringResult<EtbDividedDamagePerControllerPowerSpec> {
    let label = "etb_divided_damage_per_controller_power";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, ETB_DIVIDED_DAMAGE_PER_CONTROLLER_POWER_KEYS, label)?;
    let etb_divided_damage_per_controller_power_version = exact_i64(map, "etb_divided_damage_per_controller_power_version", label)?;
    let op = exact_expected_str(map, "op", "etb_divided_damage_per_controller_power", label)?;
    Ok(EtbDividedDamagePerControllerPowerSpec {
        etb_divided_damage_per_controller_power_version,
        op,
    })
}

// 23. `red_suns_zenith_damage_exile_shuffle` (Red Sun's Zenith | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RedSunsZenithDamageExileShuffleSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_red_suns_zenith_damage_exile_shuffle_spec(schema_version: u16, value: &Value) -> LoweringResult<RedSunsZenithDamageExileShuffleSpec> {
    let label = "red_suns_zenith_damage_exile_shuffle";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RED_SUNS_ZENITH_DAMAGE_EXILE_SHUFFLE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "red_suns_zenith_damage_exile_shuffle", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(RedSunsZenithDamageExileShuffleSpec {
        op,
        player,
        version,
    })
}

// 24. `remove_source_named_counters_and_create_tokens` (Replicating Ring | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveSourceNamedCountersAndCreateTokensSpec {
    pub counter: String,
    pub minimum: i64,
    pub observed: RemoveSourceNamedCountersAndCreateTokensObservedSpec,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
    pub token: RemoveSourceNamedCountersAndCreateTokensTokenSpec,
}

pub fn parse_remove_source_named_counters_and_create_tokens_spec(schema_version: u16, value: &Value) -> LoweringResult<RemoveSourceNamedCountersAndCreateTokensSpec> {
    let label = "remove_source_named_counters_and_create_tokens";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, REMOVE_SOURCE_NAMED_COUNTERS_AND_CREATE_TOKENS_KEYS, label)?;
    let counter = exact_nonempty_str(map, "counter", label)?;
    let minimum = exact_i64(map, "minimum", label)?;
    let observed = parse_removesourcenamedcountersandcreatetokensobservedspec(map.get("observed").ok_or_else(|| LoweringError::native(format!("missing field `observed` in {label}")))?, label)?;
    let op = exact_expected_str(map, "op", "remove_source_named_counters_and_create_tokens", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let source = exact_nonempty_str(map, "source", label)?;
    let token = parse_removesourcenamedcountersandcreatetokenstokenspec(map.get("token").ok_or_else(|| LoweringError::native(format!("missing field `token` in {label}")))?, label)?;
    Ok(RemoveSourceNamedCountersAndCreateTokensSpec {
        counter,
        minimum,
        observed,
        op,
        player,
        schema_version,
        source,
        token,
    })
}

// 25. `rescue_from_the_underworld_delayed_reanimate` (Rescue from the Underworld | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RescueFromTheUnderworldDelayedReanimateSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_rescue_from_the_underworld_delayed_reanimate_spec(schema_version: u16, value: &Value) -> LoweringResult<RescueFromTheUnderworldDelayedReanimateSpec> {
    let label = "rescue_from_the_underworld_delayed_reanimate";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RESCUE_FROM_THE_UNDERWORLD_DELAYED_REANIMATE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "rescue_from_the_underworld_delayed_reanimate", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    Ok(RescueFromTheUnderworldDelayedReanimateSpec {
        op,
        player,
    })
}

// 26. `restore_the_peace_bounce_damage_dealers` (Restore the Peace | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestoreThePeaceBounceDamageDealersSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_restore_the_peace_bounce_damage_dealers_spec(schema_version: u16, value: &Value) -> LoweringResult<RestoreThePeaceBounceDamageDealersSpec> {
    let label = "restore_the_peace_bounce_damage_dealers";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RESTORE_THE_PEACE_BOUNCE_DAMAGE_DEALERS_KEYS, label)?;
    let op = exact_expected_str(map, "op", "restore_the_peace_bounce_damage_dealers", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(RestoreThePeaceBounceDamageDealersSpec {
        op,
        player,
        version,
    })
}

// 27. `ride_down_destroy_blocker_grant_trample` (Ride Down | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RideDownDestroyBlockerGrantTrampleSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_ride_down_destroy_blocker_grant_trample_spec(schema_version: u16, value: &Value) -> LoweringResult<RideDownDestroyBlockerGrantTrampleSpec> {
    let label = "ride_down_destroy_blocker_grant_trample";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, RIDE_DOWN_DESTROY_BLOCKER_GRANT_TRAMPLE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "ride_down_destroy_blocker_grant_trample", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(RideDownDestroyBlockerGrantTrampleSpec {
        op,
        player,
        version,
    })
}

// 28. `roar_of_resistance_attack_pay_pump` (Roar of Resistance | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RoarOfResistanceAttackPayPumpSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_roar_of_resistance_attack_pay_pump_spec(schema_version: u16, value: &Value) -> LoweringResult<RoarOfResistanceAttackPayPumpSpec> {
    let label = "roar_of_resistance_attack_pay_pump";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, ROAR_OF_RESISTANCE_ATTACK_PAY_PUMP_KEYS, label)?;
    let op = exact_expected_str(map, "op", "roar_of_resistance_attack_pay_pump", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    let version = exact_i64(map, "version", label)?;
    Ok(RoarOfResistanceAttackPayPumpSpec {
        op,
        player,
        version,
    })
}

// 29. `multi_bounce_roiling_waters` (Roiling Waters | spell:front)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MultiBounceRoilingWatersSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_multi_bounce_roiling_waters_spec(schema_version: u16, value: &Value) -> LoweringResult<MultiBounceRoilingWatersSpec> {
    let label = "multi_bounce_roiling_waters";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, MULTI_BOUNCE_ROILING_WATERS_KEYS, label)?;
    let op = exact_expected_str(map, "op", "multi_bounce_roiling_waters", label)?;
    let player = exact_nonempty_str(map, "player", label)?;
    Ok(MultiBounceRoilingWatersSpec {
        op,
        player,
    })
}

// 30. `repeat_blight_punisher_choice` (Rottenmouth Viper | trigger:front:n2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatBlightPunisherChoiceSpec {
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_repeat_blight_punisher_choice_spec(schema_version: u16, value: &Value) -> LoweringResult<RepeatBlightPunisherChoiceSpec> {
    let label = "repeat_blight_punisher_choice";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, REPEAT_BLIGHT_PUNISHER_CHOICE_KEYS, label)?;
    let op = exact_expected_str(map, "op", "repeat_blight_punisher_choice", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(RepeatBlightPunisherChoiceSpec {
        op,
        schema_version,
    })
}

// 31. `grant_announced_unblockable_power2_eot` (Runed Arch | ability:ab2)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAnnouncedUnblockablePower2EotSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: GrantAnnouncedUnblockablePower2EotMaximumTargetsSpec,
    pub op: String,
}

pub fn parse_grant_announced_unblockable_power2_eot_spec(schema_version: u16, value: &Value) -> LoweringResult<GrantAnnouncedUnblockablePower2EotSpec> {
    let label = "grant_announced_unblockable_power2_eot";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, GRANT_ANNOUNCED_UNBLOCKABLE_POWER2_EOT_KEYS, label)?;
    let announced_target_count = exact_bool(map, "announced_target_count", label)?;
    let cards = exact_nonempty_str(map, "cards", label)?;
    let maximum_targets = parse_grantannouncedunblockablepower2eotmaximumtargetsspec(map.get("maximum_targets").ok_or_else(|| LoweringError::native(format!("missing field `maximum_targets` in {label}")))?, label)?;
    let op = exact_expected_str(map, "op", "grant_announced_unblockable_power2_eot", label)?;
    Ok(GrantAnnouncedUnblockablePower2EotSpec {
        announced_target_count,
        cards,
        maximum_targets,
        op,
    })
}

// 32. `continuous.characteristics.fixed-opponent-base-toughness.v1` (Maha, Its Feathers Night | static:front:n3)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedOpponentBaseToughnessV1Spec {
    pub event: String,
    pub handler_id: String,
    pub predicate: ContinuousCharacteristicsFixedOpponentBaseToughnessV1PredicateSpec,
    pub schema_version: i64,
    pub toughness: i64,
}

pub fn parse_continuous_characteristics_fixed_opponent_base_toughness_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousCharacteristicsFixedOpponentBaseToughnessV1Spec> {
    let label = "continuous.characteristics.fixed-opponent-base-toughness.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CONTINUOUS_CHARACTERISTICS_FIXED_OPPONENT_BASE_TOUGHNESS_V1_KEYS, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "continuous.characteristics.fixed-opponent-base-toughness.v1", label)?;
    let predicate = parse_continuouscharacteristicsfixedopponentbasetoughnessv1predicatespec(map.get("predicate").ok_or_else(|| LoweringError::native(format!("missing field `predicate` in {label}")))?, label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let toughness = exact_i64(map, "toughness", label)?;
    Ok(ContinuousCharacteristicsFixedOpponentBaseToughnessV1Spec {
        event,
        handler_id,
        predicate,
        schema_version,
        toughness,
    })
}

// 33. `permission.action.double-tap-mana.v1` (Mana Reflection | static:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionDoubleTapManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_double_tap_mana_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<PermissionActionDoubleTapManaV1Spec> {
    let label = "permission.action.double-tap-mana.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, PERMISSION_ACTION_DOUBLE_TAP_MANA_V1_KEYS, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "permission.action.double-tap-mana.v1", label)?;
    let permission = exact_nonempty_str(map, "permission", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(PermissionActionDoubleTapManaV1Spec {
        event,
        handler_id,
        permission,
        schema_version,
    })
}

// 34. `replacement.zone.entry-tapped-rad.v1` (Mariposa Military Base | static:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryTappedRadV1Spec {
    pub amount: i64,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_relation: String,
    pub subject: ReplacementZoneEntryTappedRadV1SubjectSpec,
}

pub fn parse_replacement_zone_entry_tapped_rad_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneEntryTappedRadV1Spec> {
    let label = "replacement.zone.entry-tapped-rad.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, REPLACEMENT_ZONE_ENTRY_TAPPED_RAD_V1_KEYS, label)?;
    let amount = exact_i64(map, "amount", label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "replacement.zone.entry-tapped-rad.v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    let source_relation = exact_nonempty_str(map, "source_relation", label)?;
    let subject = parse_replacementzoneentrytappedradv1subjectspec(map.get("subject").ok_or_else(|| LoweringError::native(format!("missing field `subject` in {label}")))?, label)?;
    Ok(ReplacementZoneEntryTappedRadV1Spec {
        amount,
        event,
        handler_id,
        schema_version,
        source_relation,
        subject,
    })
}

// 35. `cant-be-beamed-up-continuous-v1` (Marooned | static:front:n3)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CantBeBeamedUpContinuousV1Spec {
    pub clause: CantBeBeamedUpContinuousV1ClauseSpec,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_cant_be_beamed_up_continuous_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CantBeBeamedUpContinuousV1Spec> {
    let label = "cant-be-beamed-up-continuous-v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CANT_BE_BEAMED_UP_CONTINUOUS_V1_KEYS, label)?;
    let clause = parse_cantbebeamedupcontinuousv1clausespec(map.get("clause").ok_or_else(|| LoweringError::native(format!("missing field `clause` in {label}")))?, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "cant-be-beamed-up-continuous-v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(CantBeBeamedUpContinuousV1Spec {
        clause,
        event,
        handler_id,
        schema_version,
    })
}

// 36. `ability.static.battlefield-creature-activation-grant.v1` (Marvin, Murderous Mimic | static:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBattlefieldCreatureActivationGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_battlefield_creature_activation_grant_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticBattlefieldCreatureActivationGrantV1Spec> {
    let label = "ability.static.battlefield-creature-activation-grant.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, ABILITY_STATIC_BATTLEFIELD_CREATURE_ACTIVATION_GRANT_V1_KEYS, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "ability.static.battlefield-creature-activation-grant.v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(AbilityStaticBattlefieldCreatureActivationGrantV1Spec {
        event,
        handler_id,
        schema_version,
    })
}

// 37. `ability.activated.mana.artifact-hand-reveal.v1` (Metalworker | ability:ab1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaArtifactHandRevealV1Spec {
    pub ability: AbilityActivatedManaArtifactHandRevealV1AbilitySpec,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_artifact_hand_reveal_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaArtifactHandRevealV1Spec> {
    let label = "ability.activated.mana.artifact-hand-reveal.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, ABILITY_ACTIVATED_MANA_ARTIFACT_HAND_REVEAL_V1_KEYS, label)?;
    let ability = parse_abilityactivatedmanaartifacthandrevealv1abilityspec(map.get("ability").ok_or_else(|| LoweringError::native(format!("missing field `ability` in {label}")))?, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "ability.activated.mana.artifact-hand-reveal.v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(AbilityActivatedManaArtifactHandRevealV1Spec {
        ability,
        event,
        handler_id,
        schema_version,
    })
}

// 38. `replacement.zone.linked-graveyard-exile.v1` (Mimeoplasm, Revered One | static:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedGraveyardExileV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_linked_graveyard_exile_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneLinkedGraveyardExileV1Spec> {
    let label = "replacement.zone.linked-graveyard-exile.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, REPLACEMENT_ZONE_LINKED_GRAVEYARD_EXILE_V1_KEYS, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "replacement.zone.linked-graveyard-exile.v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(ReplacementZoneLinkedGraveyardExileV1Spec {
        event,
        handler_id,
        schema_version,
    })
}

// 39. `continuous.ability.self-experience-ward.v1` (Minthara, Merciless Soul | static:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilitySelfExperienceWardV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_self_experience_ward_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousAbilitySelfExperienceWardV1Spec> {
    let label = "continuous.ability.self-experience-ward.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, CONTINUOUS_ABILITY_SELF_EXPERIENCE_WARD_V1_KEYS, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "continuous.ability.self-experience-ward.v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(ContinuousAbilitySelfExperienceWardV1Spec {
        event,
        handler_id,
        schema_version,
    })
}

// 40. `replacement.zone.entry-land-discard.v1` (Mox Diamond | static:front:n1)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryLandDiscardV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_land_discard_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneEntryLandDiscardV1Spec> {
    let label = "replacement.zone.entry-land-discard.v1";
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, REPLACEMENT_ZONE_ENTRY_LAND_DISCARD_V1_KEYS, label)?;
    let event = exact_nonempty_str(map, "event", label)?;
    let handler_id = exact_expected_str(map, "handler_id", "replacement.zone.entry-land-discard.v1", label)?;
    let schema_version = exact_i64(map, "schema_version", label)?;
    Ok(ReplacementZoneEntryLandDiscardV1Spec {
        event,
        handler_id,
        schema_version,
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (10 focused tests covering all 40 specs + strict rejects)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn parses_batch_01_singletons_01_to_05() {
        let v1: Value = serde_json::from_str("{\"op\": \"cast_discarded_card_after_source_counters\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        let s1 = parse_cast_discarded_card_after_source_counters_spec(6, &v1).expect("cast_discarded_card_after_source_counters should parse");
        assert_eq!(s1.op, "cast_discarded_card_after_source_counters");
        let v2: Value = serde_json::from_str("{\"op\": \"suppress_source_combat_damage\", \"schema_version\": 1}").expect("valid json");
        let s2 = parse_suppress_source_combat_damage_spec(6, &v2).expect("suppress_source_combat_damage should parse");
        assert_eq!(s2.op, "suppress_source_combat_damage");
        let v3: Value = serde_json::from_str("{\"evidence_amount\": 9, \"op\": \"memory_vampire_reflexive_cast\", \"player\": \"$controller\", \"players\": \"$targets\", \"schema_version\": 1}").expect("valid json");
        let s3 = parse_memory_vampire_reflexive_cast_spec(6, &v3).expect("memory_vampire_reflexive_cast should parse");
        assert_eq!(s3.op, "memory_vampire_reflexive_cast");
        let v4: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"exile_public_graveyard_card_for_type_outcomes\", \"result\": {\"creature_token\": {\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Rogue\"}, \"controller\": \"$controller\", \"name\": \"Rogue Token\", \"op\": \"create_token\", \"quantity\": 1}, \"schema_version\": 1, \"treasure_token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact — Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}}}").expect("valid json");
        let s4 = parse_exile_public_graveyard_card_for_type_outcomes_spec(6, &v4).expect("exile_public_graveyard_card_for_type_outcomes should parse");
        assert_eq!(s4.op, "exile_public_graveyard_card_for_type_outcomes");
        let v5: Value = serde_json::from_str("{\"controller\": \"$controller\", \"count\": 3, \"op\": \"murmurs_from_beyond_split\", \"player\": \"$controller\", \"schema_version\": 1, \"stage\": \"start\"}").expect("valid json");
        let s5 = parse_murmurs_from_beyond_split_spec(6, &v5).expect("murmurs_from_beyond_split should parse");
        assert_eq!(s5.op, "murmurs_from_beyond_split");
    }

    #[test]
    fn parses_batch_02_singletons_06_to_10() {
        let v6: Value = serde_json::from_str("{\"op\": \"mysterious_stranger_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        let s6 = parse_mysterious_stranger_exile_spec(6, &v6).expect("mysterious_stranger_exile should parse");
        assert_eq!(s6.op, "mysterious_stranger_exile");
        let v7: Value = serde_json::from_str("{\"op\": \"narset_optional_discard_reflexive\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        let s7 = parse_narset_optional_discard_reflexive_spec(6, &v7).expect("narset_optional_discard_reflexive should parse");
        assert_eq!(s7.op, "narset_optional_discard_reflexive");
        let v8: Value = serde_json::from_str("{\"op\": \"token_attack_top_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        let s8 = parse_token_attack_top_exile_spec(6, &v8).expect("token_attack_top_exile should parse");
        assert_eq!(s8.op, "token_attack_top_exile");
        let v9: Value = serde_json::from_str("{\"op\": \"nightsnare_target_opponent\", \"player\": \"$controller\"}").expect("valid json");
        let s9 = parse_nightsnare_target_opponent_spec(6, &v9).expect("nightsnare_target_opponent should parse");
        assert_eq!(s9.op, "nightsnare_target_opponent");
        let v10: Value = serde_json::from_str("{\"amount\": \"$x\", \"op\": \"damage_target_creature_and_controller_draw_x\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s10 = parse_damage_target_creature_and_controller_draw_x_spec(6, &v10).expect("damage_target_creature_and_controller_draw_x should parse");
        assert_eq!(s10.op, "damage_target_creature_and_controller_draw_x");
    }

    #[test]
    fn parses_batch_03_singletons_11_to_15() {
        let v11: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"controller\": \"$controller\", \"op\": \"change_control\"}").expect("valid json");
        let s11 = parse_change_control_spec(6, &v11).expect("change_control should parse");
        assert_eq!(s11.op, "change_control");
        let v12: Value = serde_json::from_str("{\"op\": \"ophidian_unblocked_optional_draw_no_combat_damage\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s12 = parse_ophidian_unblocked_optional_draw_no_combat_damage_spec(6, &v12).expect("ophidian_unblocked_optional_draw_no_combat_damage should parse");
        assert_eq!(s12.op, "ophidian_unblocked_optional_draw_no_combat_damage");
        let v13: Value = serde_json::from_str("{\"op\": \"possibility_storm_hand_cast\", \"schema_version\": 1}").expect("valid json");
        let s13 = parse_possibility_storm_hand_cast_spec(6, &v13).expect("possibility_storm_hand_cast should parse");
        assert_eq!(s13.op, "possibility_storm_hand_cast");
        let v14: Value = serde_json::from_str("{\"counter\": \"ribbon\", \"minimum\": 3, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"ribbon\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"clear_named_counters_then_untap_source\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\"}").expect("valid json");
        let s14 = parse_clear_named_counters_then_untap_source_spec(6, &v14).expect("clear_named_counters_then_untap_source should parse");
        assert_eq!(s14.op, "clear_named_counters_then_untap_source");
        let v15: Value = serde_json::from_str("{\"excluded_name\": \"Psychic Battle\", \"greatest_reveal_change\": 1, \"op\": \"greatest_reveal_target_change\", \"stack\": \"$context.stack\"}").expect("valid json");
        let s15 = parse_greatest_reveal_target_change_spec(6, &v15).expect("greatest_reveal_target_change should parse");
        assert_eq!(s15.op, "greatest_reveal_target_change");
    }

    #[test]
    fn parses_batch_04_singletons_16_to_20() {
        let v16: Value = serde_json::from_str("{\"library_owner\": \"$context.player\", \"op\": \"inspect_opponent_shuffled_library_top\", \"player\": \"$controller\", \"schema_version\": 1, \"shuffle_count\": \"$context.shuffle_count\"}").expect("valid json");
        let s16 = parse_inspect_opponent_shuffled_library_top_spec(6, &v16).expect("inspect_opponent_shuffled_library_top should parse");
        assert_eq!(s16.op, "inspect_opponent_shuffled_library_top");
        let v17: Value = serde_json::from_str("{\"op\": \"pull_from_the_deep_regrow_spells_exile\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s17 = parse_pull_from_the_deep_regrow_spells_exile_spec(6, &v17).expect("pull_from_the_deep_regrow_spells_exile should parse");
        assert_eq!(s17.op, "pull_from_the_deep_regrow_spells_exile");
        let v18: Value = serde_json::from_str("{\"etb_each_opponent_effect\": {\"cant_block\": true, \"colors\": [\"R\"], \"controlled_attack_each_combat\": true, \"controller\": \"$controller\", \"power\": \"1\", \"quantity\": 1, \"subtype\": \"Pirate\", \"toughness\": \"1\"}, \"etb_each_opponent_effect_version\": 1, \"op\": \"etb_each_opponent_declaration_token\"}").expect("valid json");
        let s18 = parse_etb_each_opponent_declaration_token_spec(6, &v18).expect("etb_each_opponent_declaration_token should parse");
        assert_eq!(s18.op, "etb_each_opponent_declaration_token");
        let v19: Value = serde_json::from_str("{\"op\": \"quiet_contemplation_tap_freeze\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s19 = parse_quiet_contemplation_tap_freeze_spec(6, &v19).expect("quiet_contemplation_tap_freeze should parse");
        assert_eq!(s19.op, "quiet_contemplation_tap_freeze");
        let v20: Value = serde_json::from_str("{\"op\": \"rage_extractor_phyrexian_cast_burn\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s20 = parse_rage_extractor_phyrexian_cast_burn_spec(6, &v20).expect("rage_extractor_phyrexian_cast_burn should parse");
        assert_eq!(s20.op, "rage_extractor_phyrexian_cast_burn");
    }

    #[test]
    fn parses_batch_05_singletons_21_to_25() {
        let v21: Value = serde_json::from_str("{\"op\": \"rakshasa_vizier_graveyard_exile_growth\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s21 = parse_rakshasa_vizier_graveyard_exile_growth_spec(6, &v21).expect("rakshasa_vizier_graveyard_exile_growth should parse");
        assert_eq!(s21.op, "rakshasa_vizier_graveyard_exile_growth");
        let v22: Value = serde_json::from_str("{\"etb_divided_damage_per_controller_power_version\": 1, \"op\": \"etb_divided_damage_per_controller_power\"}").expect("valid json");
        let s22 = parse_etb_divided_damage_per_controller_power_spec(6, &v22).expect("etb_divided_damage_per_controller_power should parse");
        assert_eq!(s22.op, "etb_divided_damage_per_controller_power");
        let v23: Value = serde_json::from_str("{\"op\": \"red_suns_zenith_damage_exile_shuffle\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s23 = parse_red_suns_zenith_damage_exile_shuffle_spec(6, &v23).expect("red_suns_zenith_damage_exile_shuffle should parse");
        assert_eq!(s23.op, "red_suns_zenith_damage_exile_shuffle");
        let v24: Value = serde_json::from_str("{\"counter\": \"night\", \"minimum\": 8, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"night\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"remove_source_named_counters_and_create_tokens\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\", \"token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_any_color_mana_v1\", \"colors\": [], \"display_text\": \"{T}: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Snow Artifact\"}, \"controller\": \"$controller\", \"name\": \"Replicated Ring\", \"op\": \"create_token\", \"quantity\": 8}}").expect("valid json");
        let s24 = parse_remove_source_named_counters_and_create_tokens_spec(6, &v24).expect("remove_source_named_counters_and_create_tokens should parse");
        assert_eq!(s24.op, "remove_source_named_counters_and_create_tokens");
        let v25: Value = serde_json::from_str("{\"op\": \"rescue_from_the_underworld_delayed_reanimate\", \"player\": \"$controller\"}").expect("valid json");
        let s25 = parse_rescue_from_the_underworld_delayed_reanimate_spec(6, &v25).expect("rescue_from_the_underworld_delayed_reanimate should parse");
        assert_eq!(s25.op, "rescue_from_the_underworld_delayed_reanimate");
    }

    #[test]
    fn parses_batch_06_singletons_26_to_30() {
        let v26: Value = serde_json::from_str("{\"op\": \"restore_the_peace_bounce_damage_dealers\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s26 = parse_restore_the_peace_bounce_damage_dealers_spec(6, &v26).expect("restore_the_peace_bounce_damage_dealers should parse");
        assert_eq!(s26.op, "restore_the_peace_bounce_damage_dealers");
        let v27: Value = serde_json::from_str("{\"op\": \"ride_down_destroy_blocker_grant_trample\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s27 = parse_ride_down_destroy_blocker_grant_trample_spec(6, &v27).expect("ride_down_destroy_blocker_grant_trample should parse");
        assert_eq!(s27.op, "ride_down_destroy_blocker_grant_trample");
        let v28: Value = serde_json::from_str("{\"op\": \"roar_of_resistance_attack_pay_pump\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s28 = parse_roar_of_resistance_attack_pay_pump_spec(6, &v28).expect("roar_of_resistance_attack_pay_pump should parse");
        assert_eq!(s28.op, "roar_of_resistance_attack_pay_pump");
        let v29: Value = serde_json::from_str("{\"op\": \"multi_bounce_roiling_waters\", \"player\": \"$controller\"}").expect("valid json");
        let s29 = parse_multi_bounce_roiling_waters_spec(6, &v29).expect("multi_bounce_roiling_waters should parse");
        assert_eq!(s29.op, "multi_bounce_roiling_waters");
        let v30: Value = serde_json::from_str("{\"op\": \"repeat_blight_punisher_choice\", \"schema_version\": 1}").expect("valid json");
        let s30 = parse_repeat_blight_punisher_choice_spec(6, &v30).expect("repeat_blight_punisher_choice should parse");
        assert_eq!(s30.op, "repeat_blight_punisher_choice");
    }

    #[test]
    fn parses_batch_07_singletons_31_to_35() {
        let v31: Value = serde_json::from_str("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"grant_announced_unblockable_power2_eot\"}").expect("valid json");
        let s31 = parse_grant_announced_unblockable_power2_eot_spec(6, &v31).expect("grant_announced_unblockable_power2_eot should parse");
        assert_eq!(s31.op, "grant_announced_unblockable_power2_eot");
        let v32: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-opponent-base-toughness.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"toughness\": 1}").expect("valid json");
        let s32 = parse_continuous_characteristics_fixed_opponent_base_toughness_v1_spec(6, &v32).expect("continuous.characteristics.fixed-opponent-base-toughness.v1 should parse");
        assert_eq!(s32.handler_id, "continuous.characteristics.fixed-opponent-base-toughness.v1");
        let v33: Value = serde_json::from_str("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.double-tap-mana.v1\", \"permission\": \"double_tap_mana\", \"schema_version\": 1}").expect("valid json");
        let s33 = parse_permission_action_double_tap_mana_v1_spec(6, &v33).expect("permission.action.double-tap-mana.v1 should parse");
        assert_eq!(s33.handler_id, "permission.action.double-tap-mana.v1");
        let v34: Value = serde_json::from_str("{\"amount\": 2, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-tapped-rad.v1\", \"schema_version\": 1, \"source_relation\": \"affected_object\", \"subject\": {\"types_all\": [\"land\"]}}").expect("valid json");
        let s34 = parse_replacement_zone_entry_tapped_rad_v1_spec(6, &v34).expect("replacement.zone.entry-tapped-rad.v1 should parse");
        assert_eq!(s34.handler_id, "replacement.zone.entry-tapped-rad.v1");
        let v35: Value = serde_json::from_str("{\"clause\": {\"grant_source\": null, \"restriction\": \"cant_be_beamed_up\", \"schema_version\": 1, \"scope\": \"enchanted_permanent\"}, \"event\": \"continuous\", \"handler_id\": \"cant-be-beamed-up-continuous-v1\", \"schema_version\": 1}").expect("valid json");
        let s35 = parse_cant_be_beamed_up_continuous_v1_spec(6, &v35).expect("cant-be-beamed-up-continuous-v1 should parse");
        assert_eq!(s35.handler_id, "cant-be-beamed-up-continuous-v1");
    }

    #[test]
    fn parses_batch_08_singletons_36_to_40() {
        let v36: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.battlefield-creature-activation-grant.v1\", \"schema_version\": 1}").expect("valid json");
        let s36 = parse_ability_static_battlefield_creature_activation_grant_v1_spec(6, &v36).expect("ability.static.battlefield-creature-activation-grant.v1 should parse");
        assert_eq!(s36.handler_id, "ability.static.battlefield-creature-activation-grant.v1");
        let v37: Value = serde_json::from_str("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.artifact-hand-reveal.v1\", \"schema_version\": 1}").expect("valid json");
        let s37 = parse_ability_activated_mana_artifact_hand_reveal_v1_spec(6, &v37).expect("ability.activated.mana.artifact-hand-reveal.v1 should parse");
        assert_eq!(s37.handler_id, "ability.activated.mana.artifact-hand-reveal.v1");
        let v38: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.linked-graveyard-exile.v1\", \"schema_version\": 1}").expect("valid json");
        let s38 = parse_replacement_zone_linked_graveyard_exile_v1_spec(6, &v38).expect("replacement.zone.linked-graveyard-exile.v1 should parse");
        assert_eq!(s38.handler_id, "replacement.zone.linked-graveyard-exile.v1");
        let v39: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.self-experience-ward.v1\", \"schema_version\": 1}").expect("valid json");
        let s39 = parse_continuous_ability_self_experience_ward_v1_spec(6, &v39).expect("continuous.ability.self-experience-ward.v1 should parse");
        assert_eq!(s39.handler_id, "continuous.ability.self-experience-ward.v1");
        let v40: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-land-discard.v1\", \"schema_version\": 1}").expect("valid json");
        let s40 = parse_replacement_zone_entry_land_discard_v1_spec(6, &v40).expect("replacement.zone.entry-land-discard.v1 should parse");
        assert_eq!(s40.handler_id, "replacement.zone.entry-land-discard.v1");
    }

    #[test]
    fn rejects_pre_v6_schema_for_all_40_specs() {
        let v1: Value = serde_json::from_str("{\"op\": \"cast_discarded_card_after_source_counters\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_cast_discarded_card_after_source_counters_spec(5, &v1).is_err(), "pre-v6 must fail for cast_discarded_card_after_source_counters");
        let v2: Value = serde_json::from_str("{\"op\": \"suppress_source_combat_damage\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_suppress_source_combat_damage_spec(5, &v2).is_err(), "pre-v6 must fail for suppress_source_combat_damage");
        let v3: Value = serde_json::from_str("{\"evidence_amount\": 9, \"op\": \"memory_vampire_reflexive_cast\", \"player\": \"$controller\", \"players\": \"$targets\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_memory_vampire_reflexive_cast_spec(5, &v3).is_err(), "pre-v6 must fail for memory_vampire_reflexive_cast");
        let v4: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"exile_public_graveyard_card_for_type_outcomes\", \"result\": {\"creature_token\": {\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Rogue\"}, \"controller\": \"$controller\", \"name\": \"Rogue Token\", \"op\": \"create_token\", \"quantity\": 1}, \"schema_version\": 1, \"treasure_token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact — Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}}}").expect("valid json");
        assert!(parse_exile_public_graveyard_card_for_type_outcomes_spec(5, &v4).is_err(), "pre-v6 must fail for exile_public_graveyard_card_for_type_outcomes");
        let v5: Value = serde_json::from_str("{\"controller\": \"$controller\", \"count\": 3, \"op\": \"murmurs_from_beyond_split\", \"player\": \"$controller\", \"schema_version\": 1, \"stage\": \"start\"}").expect("valid json");
        assert!(parse_murmurs_from_beyond_split_spec(5, &v5).is_err(), "pre-v6 must fail for murmurs_from_beyond_split");
        let v6: Value = serde_json::from_str("{\"op\": \"mysterious_stranger_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_mysterious_stranger_exile_spec(5, &v6).is_err(), "pre-v6 must fail for mysterious_stranger_exile");
        let v7: Value = serde_json::from_str("{\"op\": \"narset_optional_discard_reflexive\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_narset_optional_discard_reflexive_spec(5, &v7).is_err(), "pre-v6 must fail for narset_optional_discard_reflexive");
        let v8: Value = serde_json::from_str("{\"op\": \"token_attack_top_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_token_attack_top_exile_spec(5, &v8).is_err(), "pre-v6 must fail for token_attack_top_exile");
        let v9: Value = serde_json::from_str("{\"op\": \"nightsnare_target_opponent\", \"player\": \"$controller\"}").expect("valid json");
        assert!(parse_nightsnare_target_opponent_spec(5, &v9).is_err(), "pre-v6 must fail for nightsnare_target_opponent");
        let v10: Value = serde_json::from_str("{\"amount\": \"$x\", \"op\": \"damage_target_creature_and_controller_draw_x\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        assert!(parse_damage_target_creature_and_controller_draw_x_spec(5, &v10).is_err(), "pre-v6 must fail for damage_target_creature_and_controller_draw_x");
        let v11: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"controller\": \"$controller\", \"op\": \"change_control\"}").expect("valid json");
        assert!(parse_change_control_spec(5, &v11).is_err(), "pre-v6 must fail for change_control");
        let v12: Value = serde_json::from_str("{\"op\": \"ophidian_unblocked_optional_draw_no_combat_damage\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_ophidian_unblocked_optional_draw_no_combat_damage_spec(5, &v12).is_err(), "pre-v6 must fail for ophidian_unblocked_optional_draw_no_combat_damage");
        let v13: Value = serde_json::from_str("{\"op\": \"possibility_storm_hand_cast\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_possibility_storm_hand_cast_spec(5, &v13).is_err(), "pre-v6 must fail for possibility_storm_hand_cast");
        let v14: Value = serde_json::from_str("{\"counter\": \"ribbon\", \"minimum\": 3, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"ribbon\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"clear_named_counters_then_untap_source\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\"}").expect("valid json");
        assert!(parse_clear_named_counters_then_untap_source_spec(5, &v14).is_err(), "pre-v6 must fail for clear_named_counters_then_untap_source");
        let v15: Value = serde_json::from_str("{\"excluded_name\": \"Psychic Battle\", \"greatest_reveal_change\": 1, \"op\": \"greatest_reveal_target_change\", \"stack\": \"$context.stack\"}").expect("valid json");
        assert!(parse_greatest_reveal_target_change_spec(5, &v15).is_err(), "pre-v6 must fail for greatest_reveal_target_change");
        let v16: Value = serde_json::from_str("{\"library_owner\": \"$context.player\", \"op\": \"inspect_opponent_shuffled_library_top\", \"player\": \"$controller\", \"schema_version\": 1, \"shuffle_count\": \"$context.shuffle_count\"}").expect("valid json");
        assert!(parse_inspect_opponent_shuffled_library_top_spec(5, &v16).is_err(), "pre-v6 must fail for inspect_opponent_shuffled_library_top");
        let v17: Value = serde_json::from_str("{\"op\": \"pull_from_the_deep_regrow_spells_exile\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_pull_from_the_deep_regrow_spells_exile_spec(5, &v17).is_err(), "pre-v6 must fail for pull_from_the_deep_regrow_spells_exile");
        let v18: Value = serde_json::from_str("{\"etb_each_opponent_effect\": {\"cant_block\": true, \"colors\": [\"R\"], \"controlled_attack_each_combat\": true, \"controller\": \"$controller\", \"power\": \"1\", \"quantity\": 1, \"subtype\": \"Pirate\", \"toughness\": \"1\"}, \"etb_each_opponent_effect_version\": 1, \"op\": \"etb_each_opponent_declaration_token\"}").expect("valid json");
        assert!(parse_etb_each_opponent_declaration_token_spec(5, &v18).is_err(), "pre-v6 must fail for etb_each_opponent_declaration_token");
        let v19: Value = serde_json::from_str("{\"op\": \"quiet_contemplation_tap_freeze\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_quiet_contemplation_tap_freeze_spec(5, &v19).is_err(), "pre-v6 must fail for quiet_contemplation_tap_freeze");
        let v20: Value = serde_json::from_str("{\"op\": \"rage_extractor_phyrexian_cast_burn\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_rage_extractor_phyrexian_cast_burn_spec(5, &v20).is_err(), "pre-v6 must fail for rage_extractor_phyrexian_cast_burn");
        let v21: Value = serde_json::from_str("{\"op\": \"rakshasa_vizier_graveyard_exile_growth\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_rakshasa_vizier_graveyard_exile_growth_spec(5, &v21).is_err(), "pre-v6 must fail for rakshasa_vizier_graveyard_exile_growth");
        let v22: Value = serde_json::from_str("{\"etb_divided_damage_per_controller_power_version\": 1, \"op\": \"etb_divided_damage_per_controller_power\"}").expect("valid json");
        assert!(parse_etb_divided_damage_per_controller_power_spec(5, &v22).is_err(), "pre-v6 must fail for etb_divided_damage_per_controller_power");
        let v23: Value = serde_json::from_str("{\"op\": \"red_suns_zenith_damage_exile_shuffle\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_red_suns_zenith_damage_exile_shuffle_spec(5, &v23).is_err(), "pre-v6 must fail for red_suns_zenith_damage_exile_shuffle");
        let v24: Value = serde_json::from_str("{\"counter\": \"night\", \"minimum\": 8, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"night\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"remove_source_named_counters_and_create_tokens\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\", \"token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_any_color_mana_v1\", \"colors\": [], \"display_text\": \"{T}: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Snow Artifact\"}, \"controller\": \"$controller\", \"name\": \"Replicated Ring\", \"op\": \"create_token\", \"quantity\": 8}}").expect("valid json");
        assert!(parse_remove_source_named_counters_and_create_tokens_spec(5, &v24).is_err(), "pre-v6 must fail for remove_source_named_counters_and_create_tokens");
        let v25: Value = serde_json::from_str("{\"op\": \"rescue_from_the_underworld_delayed_reanimate\", \"player\": \"$controller\"}").expect("valid json");
        assert!(parse_rescue_from_the_underworld_delayed_reanimate_spec(5, &v25).is_err(), "pre-v6 must fail for rescue_from_the_underworld_delayed_reanimate");
        let v26: Value = serde_json::from_str("{\"op\": \"restore_the_peace_bounce_damage_dealers\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_restore_the_peace_bounce_damage_dealers_spec(5, &v26).is_err(), "pre-v6 must fail for restore_the_peace_bounce_damage_dealers");
        let v27: Value = serde_json::from_str("{\"op\": \"ride_down_destroy_blocker_grant_trample\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_ride_down_destroy_blocker_grant_trample_spec(5, &v27).is_err(), "pre-v6 must fail for ride_down_destroy_blocker_grant_trample");
        let v28: Value = serde_json::from_str("{\"op\": \"roar_of_resistance_attack_pay_pump\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        assert!(parse_roar_of_resistance_attack_pay_pump_spec(5, &v28).is_err(), "pre-v6 must fail for roar_of_resistance_attack_pay_pump");
        let v29: Value = serde_json::from_str("{\"op\": \"multi_bounce_roiling_waters\", \"player\": \"$controller\"}").expect("valid json");
        assert!(parse_multi_bounce_roiling_waters_spec(5, &v29).is_err(), "pre-v6 must fail for multi_bounce_roiling_waters");
        let v30: Value = serde_json::from_str("{\"op\": \"repeat_blight_punisher_choice\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_repeat_blight_punisher_choice_spec(5, &v30).is_err(), "pre-v6 must fail for repeat_blight_punisher_choice");
        let v31: Value = serde_json::from_str("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"grant_announced_unblockable_power2_eot\"}").expect("valid json");
        assert!(parse_grant_announced_unblockable_power2_eot_spec(5, &v31).is_err(), "pre-v6 must fail for grant_announced_unblockable_power2_eot");
        let v32: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-opponent-base-toughness.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"toughness\": 1}").expect("valid json");
        assert!(parse_continuous_characteristics_fixed_opponent_base_toughness_v1_spec(5, &v32).is_err(), "pre-v6 must fail for continuous.characteristics.fixed-opponent-base-toughness.v1");
        let v33: Value = serde_json::from_str("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.double-tap-mana.v1\", \"permission\": \"double_tap_mana\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_permission_action_double_tap_mana_v1_spec(5, &v33).is_err(), "pre-v6 must fail for permission.action.double-tap-mana.v1");
        let v34: Value = serde_json::from_str("{\"amount\": 2, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-tapped-rad.v1\", \"schema_version\": 1, \"source_relation\": \"affected_object\", \"subject\": {\"types_all\": [\"land\"]}}").expect("valid json");
        assert!(parse_replacement_zone_entry_tapped_rad_v1_spec(5, &v34).is_err(), "pre-v6 must fail for replacement.zone.entry-tapped-rad.v1");
        let v35: Value = serde_json::from_str("{\"clause\": {\"grant_source\": null, \"restriction\": \"cant_be_beamed_up\", \"schema_version\": 1, \"scope\": \"enchanted_permanent\"}, \"event\": \"continuous\", \"handler_id\": \"cant-be-beamed-up-continuous-v1\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_cant_be_beamed_up_continuous_v1_spec(5, &v35).is_err(), "pre-v6 must fail for cant-be-beamed-up-continuous-v1");
        let v36: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.battlefield-creature-activation-grant.v1\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_ability_static_battlefield_creature_activation_grant_v1_spec(5, &v36).is_err(), "pre-v6 must fail for ability.static.battlefield-creature-activation-grant.v1");
        let v37: Value = serde_json::from_str("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.artifact-hand-reveal.v1\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_ability_activated_mana_artifact_hand_reveal_v1_spec(5, &v37).is_err(), "pre-v6 must fail for ability.activated.mana.artifact-hand-reveal.v1");
        let v38: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.linked-graveyard-exile.v1\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_replacement_zone_linked_graveyard_exile_v1_spec(5, &v38).is_err(), "pre-v6 must fail for replacement.zone.linked-graveyard-exile.v1");
        let v39: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.self-experience-ward.v1\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_continuous_ability_self_experience_ward_v1_spec(5, &v39).is_err(), "pre-v6 must fail for continuous.ability.self-experience-ward.v1");
        let v40: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-land-discard.v1\", \"schema_version\": 1}").expect("valid json");
        assert!(parse_replacement_zone_entry_land_discard_v1_spec(5, &v40).is_err(), "pre-v6 must fail for replacement.zone.entry-land-discard.v1");
    }

    #[test]
    fn rejects_unknown_keys_and_wrong_id_for_all_40_specs() {
        let mut u1: Value = serde_json::from_str("{\"op\": \"cast_discarded_card_after_source_counters\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        u1.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_cast_discarded_card_after_source_counters_spec(6, &u1).is_err(), "unknown key must fail for cast_discarded_card_after_source_counters");
        let mut w1: Value = serde_json::from_str("{\"op\": \"cast_discarded_card_after_source_counters\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        w1.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_cast_discarded_card_after_source_counters_spec(6, &w1).is_err(), "wrong id must fail for cast_discarded_card_after_source_counters");
        let mut u2: Value = serde_json::from_str("{\"op\": \"suppress_source_combat_damage\", \"schema_version\": 1}").expect("valid json");
        u2.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_suppress_source_combat_damage_spec(6, &u2).is_err(), "unknown key must fail for suppress_source_combat_damage");
        let mut w2: Value = serde_json::from_str("{\"op\": \"suppress_source_combat_damage\", \"schema_version\": 1}").expect("valid json");
        w2.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_suppress_source_combat_damage_spec(6, &w2).is_err(), "wrong id must fail for suppress_source_combat_damage");
        let mut u3: Value = serde_json::from_str("{\"evidence_amount\": 9, \"op\": \"memory_vampire_reflexive_cast\", \"player\": \"$controller\", \"players\": \"$targets\", \"schema_version\": 1}").expect("valid json");
        u3.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_memory_vampire_reflexive_cast_spec(6, &u3).is_err(), "unknown key must fail for memory_vampire_reflexive_cast");
        let mut w3: Value = serde_json::from_str("{\"evidence_amount\": 9, \"op\": \"memory_vampire_reflexive_cast\", \"player\": \"$controller\", \"players\": \"$targets\", \"schema_version\": 1}").expect("valid json");
        w3.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_memory_vampire_reflexive_cast_spec(6, &w3).is_err(), "wrong id must fail for memory_vampire_reflexive_cast");
        let mut u4: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"exile_public_graveyard_card_for_type_outcomes\", \"result\": {\"creature_token\": {\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Rogue\"}, \"controller\": \"$controller\", \"name\": \"Rogue Token\", \"op\": \"create_token\", \"quantity\": 1}, \"schema_version\": 1, \"treasure_token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact — Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}}}").expect("valid json");
        u4.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_exile_public_graveyard_card_for_type_outcomes_spec(6, &u4).is_err(), "unknown key must fail for exile_public_graveyard_card_for_type_outcomes");
        let mut w4: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"exile_public_graveyard_card_for_type_outcomes\", \"result\": {\"creature_token\": {\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Rogue\"}, \"controller\": \"$controller\", \"name\": \"Rogue Token\", \"op\": \"create_token\", \"quantity\": 1}, \"schema_version\": 1, \"treasure_token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact — Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}}}").expect("valid json");
        w4.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_exile_public_graveyard_card_for_type_outcomes_spec(6, &w4).is_err(), "wrong id must fail for exile_public_graveyard_card_for_type_outcomes");
        let mut u5: Value = serde_json::from_str("{\"controller\": \"$controller\", \"count\": 3, \"op\": \"murmurs_from_beyond_split\", \"player\": \"$controller\", \"schema_version\": 1, \"stage\": \"start\"}").expect("valid json");
        u5.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_murmurs_from_beyond_split_spec(6, &u5).is_err(), "unknown key must fail for murmurs_from_beyond_split");
        let mut w5: Value = serde_json::from_str("{\"controller\": \"$controller\", \"count\": 3, \"op\": \"murmurs_from_beyond_split\", \"player\": \"$controller\", \"schema_version\": 1, \"stage\": \"start\"}").expect("valid json");
        w5.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_murmurs_from_beyond_split_spec(6, &w5).is_err(), "wrong id must fail for murmurs_from_beyond_split");
        let mut u6: Value = serde_json::from_str("{\"op\": \"mysterious_stranger_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        u6.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_mysterious_stranger_exile_spec(6, &u6).is_err(), "unknown key must fail for mysterious_stranger_exile");
        let mut w6: Value = serde_json::from_str("{\"op\": \"mysterious_stranger_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        w6.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_mysterious_stranger_exile_spec(6, &w6).is_err(), "wrong id must fail for mysterious_stranger_exile");
        let mut u7: Value = serde_json::from_str("{\"op\": \"narset_optional_discard_reflexive\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        u7.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_narset_optional_discard_reflexive_spec(6, &u7).is_err(), "unknown key must fail for narset_optional_discard_reflexive");
        let mut w7: Value = serde_json::from_str("{\"op\": \"narset_optional_discard_reflexive\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        w7.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_narset_optional_discard_reflexive_spec(6, &w7).is_err(), "wrong id must fail for narset_optional_discard_reflexive");
        let mut u8: Value = serde_json::from_str("{\"op\": \"token_attack_top_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        u8.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_token_attack_top_exile_spec(6, &u8).is_err(), "unknown key must fail for token_attack_top_exile");
        let mut w8: Value = serde_json::from_str("{\"op\": \"token_attack_top_exile\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        w8.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_token_attack_top_exile_spec(6, &w8).is_err(), "wrong id must fail for token_attack_top_exile");
        let mut u9: Value = serde_json::from_str("{\"op\": \"nightsnare_target_opponent\", \"player\": \"$controller\"}").expect("valid json");
        u9.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_nightsnare_target_opponent_spec(6, &u9).is_err(), "unknown key must fail for nightsnare_target_opponent");
        let mut w9: Value = serde_json::from_str("{\"op\": \"nightsnare_target_opponent\", \"player\": \"$controller\"}").expect("valid json");
        w9.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_nightsnare_target_opponent_spec(6, &w9).is_err(), "wrong id must fail for nightsnare_target_opponent");
        let mut u10: Value = serde_json::from_str("{\"amount\": \"$x\", \"op\": \"damage_target_creature_and_controller_draw_x\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        u10.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_damage_target_creature_and_controller_draw_x_spec(6, &u10).is_err(), "unknown key must fail for damage_target_creature_and_controller_draw_x");
        let mut w10: Value = serde_json::from_str("{\"amount\": \"$x\", \"op\": \"damage_target_creature_and_controller_draw_x\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        w10.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_damage_target_creature_and_controller_draw_x_spec(6, &w10).is_err(), "wrong id must fail for damage_target_creature_and_controller_draw_x");
        let mut u11: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"controller\": \"$controller\", \"op\": \"change_control\"}").expect("valid json");
        u11.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_change_control_spec(6, &u11).is_err(), "unknown key must fail for change_control");
        let mut w11: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"controller\": \"$controller\", \"op\": \"change_control\"}").expect("valid json");
        w11.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_change_control_spec(6, &w11).is_err(), "wrong id must fail for change_control");
        let mut u12: Value = serde_json::from_str("{\"op\": \"ophidian_unblocked_optional_draw_no_combat_damage\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u12.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_ophidian_unblocked_optional_draw_no_combat_damage_spec(6, &u12).is_err(), "unknown key must fail for ophidian_unblocked_optional_draw_no_combat_damage");
        let mut w12: Value = serde_json::from_str("{\"op\": \"ophidian_unblocked_optional_draw_no_combat_damage\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w12.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_ophidian_unblocked_optional_draw_no_combat_damage_spec(6, &w12).is_err(), "wrong id must fail for ophidian_unblocked_optional_draw_no_combat_damage");
        let mut u13: Value = serde_json::from_str("{\"op\": \"possibility_storm_hand_cast\", \"schema_version\": 1}").expect("valid json");
        u13.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_possibility_storm_hand_cast_spec(6, &u13).is_err(), "unknown key must fail for possibility_storm_hand_cast");
        let mut w13: Value = serde_json::from_str("{\"op\": \"possibility_storm_hand_cast\", \"schema_version\": 1}").expect("valid json");
        w13.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_possibility_storm_hand_cast_spec(6, &w13).is_err(), "wrong id must fail for possibility_storm_hand_cast");
        let mut u14: Value = serde_json::from_str("{\"counter\": \"ribbon\", \"minimum\": 3, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"ribbon\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"clear_named_counters_then_untap_source\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\"}").expect("valid json");
        u14.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_clear_named_counters_then_untap_source_spec(6, &u14).is_err(), "unknown key must fail for clear_named_counters_then_untap_source");
        let mut w14: Value = serde_json::from_str("{\"counter\": \"ribbon\", \"minimum\": 3, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"ribbon\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"clear_named_counters_then_untap_source\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\"}").expect("valid json");
        w14.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_clear_named_counters_then_untap_source_spec(6, &w14).is_err(), "wrong id must fail for clear_named_counters_then_untap_source");
        let mut u15: Value = serde_json::from_str("{\"excluded_name\": \"Psychic Battle\", \"greatest_reveal_change\": 1, \"op\": \"greatest_reveal_target_change\", \"stack\": \"$context.stack\"}").expect("valid json");
        u15.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_greatest_reveal_target_change_spec(6, &u15).is_err(), "unknown key must fail for greatest_reveal_target_change");
        let mut w15: Value = serde_json::from_str("{\"excluded_name\": \"Psychic Battle\", \"greatest_reveal_change\": 1, \"op\": \"greatest_reveal_target_change\", \"stack\": \"$context.stack\"}").expect("valid json");
        w15.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_greatest_reveal_target_change_spec(6, &w15).is_err(), "wrong id must fail for greatest_reveal_target_change");
        let mut u16: Value = serde_json::from_str("{\"library_owner\": \"$context.player\", \"op\": \"inspect_opponent_shuffled_library_top\", \"player\": \"$controller\", \"schema_version\": 1, \"shuffle_count\": \"$context.shuffle_count\"}").expect("valid json");
        u16.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_inspect_opponent_shuffled_library_top_spec(6, &u16).is_err(), "unknown key must fail for inspect_opponent_shuffled_library_top");
        let mut w16: Value = serde_json::from_str("{\"library_owner\": \"$context.player\", \"op\": \"inspect_opponent_shuffled_library_top\", \"player\": \"$controller\", \"schema_version\": 1, \"shuffle_count\": \"$context.shuffle_count\"}").expect("valid json");
        w16.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_inspect_opponent_shuffled_library_top_spec(6, &w16).is_err(), "wrong id must fail for inspect_opponent_shuffled_library_top");
        let mut u17: Value = serde_json::from_str("{\"op\": \"pull_from_the_deep_regrow_spells_exile\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u17.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_pull_from_the_deep_regrow_spells_exile_spec(6, &u17).is_err(), "unknown key must fail for pull_from_the_deep_regrow_spells_exile");
        let mut w17: Value = serde_json::from_str("{\"op\": \"pull_from_the_deep_regrow_spells_exile\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w17.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_pull_from_the_deep_regrow_spells_exile_spec(6, &w17).is_err(), "wrong id must fail for pull_from_the_deep_regrow_spells_exile");
        let mut u18: Value = serde_json::from_str("{\"etb_each_opponent_effect\": {\"cant_block\": true, \"colors\": [\"R\"], \"controlled_attack_each_combat\": true, \"controller\": \"$controller\", \"power\": \"1\", \"quantity\": 1, \"subtype\": \"Pirate\", \"toughness\": \"1\"}, \"etb_each_opponent_effect_version\": 1, \"op\": \"etb_each_opponent_declaration_token\"}").expect("valid json");
        u18.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_etb_each_opponent_declaration_token_spec(6, &u18).is_err(), "unknown key must fail for etb_each_opponent_declaration_token");
        let mut w18: Value = serde_json::from_str("{\"etb_each_opponent_effect\": {\"cant_block\": true, \"colors\": [\"R\"], \"controlled_attack_each_combat\": true, \"controller\": \"$controller\", \"power\": \"1\", \"quantity\": 1, \"subtype\": \"Pirate\", \"toughness\": \"1\"}, \"etb_each_opponent_effect_version\": 1, \"op\": \"etb_each_opponent_declaration_token\"}").expect("valid json");
        w18.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_etb_each_opponent_declaration_token_spec(6, &w18).is_err(), "wrong id must fail for etb_each_opponent_declaration_token");
        let mut u19: Value = serde_json::from_str("{\"op\": \"quiet_contemplation_tap_freeze\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u19.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_quiet_contemplation_tap_freeze_spec(6, &u19).is_err(), "unknown key must fail for quiet_contemplation_tap_freeze");
        let mut w19: Value = serde_json::from_str("{\"op\": \"quiet_contemplation_tap_freeze\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w19.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_quiet_contemplation_tap_freeze_spec(6, &w19).is_err(), "wrong id must fail for quiet_contemplation_tap_freeze");
        let mut u20: Value = serde_json::from_str("{\"op\": \"rage_extractor_phyrexian_cast_burn\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u20.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_rage_extractor_phyrexian_cast_burn_spec(6, &u20).is_err(), "unknown key must fail for rage_extractor_phyrexian_cast_burn");
        let mut w20: Value = serde_json::from_str("{\"op\": \"rage_extractor_phyrexian_cast_burn\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w20.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_rage_extractor_phyrexian_cast_burn_spec(6, &w20).is_err(), "wrong id must fail for rage_extractor_phyrexian_cast_burn");
        let mut u21: Value = serde_json::from_str("{\"op\": \"rakshasa_vizier_graveyard_exile_growth\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u21.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_rakshasa_vizier_graveyard_exile_growth_spec(6, &u21).is_err(), "unknown key must fail for rakshasa_vizier_graveyard_exile_growth");
        let mut w21: Value = serde_json::from_str("{\"op\": \"rakshasa_vizier_graveyard_exile_growth\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w21.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_rakshasa_vizier_graveyard_exile_growth_spec(6, &w21).is_err(), "wrong id must fail for rakshasa_vizier_graveyard_exile_growth");
        let mut u22: Value = serde_json::from_str("{\"etb_divided_damage_per_controller_power_version\": 1, \"op\": \"etb_divided_damage_per_controller_power\"}").expect("valid json");
        u22.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_etb_divided_damage_per_controller_power_spec(6, &u22).is_err(), "unknown key must fail for etb_divided_damage_per_controller_power");
        let mut w22: Value = serde_json::from_str("{\"etb_divided_damage_per_controller_power_version\": 1, \"op\": \"etb_divided_damage_per_controller_power\"}").expect("valid json");
        w22.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_etb_divided_damage_per_controller_power_spec(6, &w22).is_err(), "wrong id must fail for etb_divided_damage_per_controller_power");
        let mut u23: Value = serde_json::from_str("{\"op\": \"red_suns_zenith_damage_exile_shuffle\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u23.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_red_suns_zenith_damage_exile_shuffle_spec(6, &u23).is_err(), "unknown key must fail for red_suns_zenith_damage_exile_shuffle");
        let mut w23: Value = serde_json::from_str("{\"op\": \"red_suns_zenith_damage_exile_shuffle\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w23.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_red_suns_zenith_damage_exile_shuffle_spec(6, &w23).is_err(), "wrong id must fail for red_suns_zenith_damage_exile_shuffle");
        let mut u24: Value = serde_json::from_str("{\"counter\": \"night\", \"minimum\": 8, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"night\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"remove_source_named_counters_and_create_tokens\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\", \"token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_any_color_mana_v1\", \"colors\": [], \"display_text\": \"{T}: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Snow Artifact\"}, \"controller\": \"$controller\", \"name\": \"Replicated Ring\", \"op\": \"create_token\", \"quantity\": 8}}").expect("valid json");
        u24.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_remove_source_named_counters_and_create_tokens_spec(6, &u24).is_err(), "unknown key must fail for remove_source_named_counters_and_create_tokens");
        let mut w24: Value = serde_json::from_str("{\"counter\": \"night\", \"minimum\": 8, \"observed\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"night\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"remove_source_named_counters_and_create_tokens\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\", \"token\": {\"characteristics\": {\"activated_ability_profile\": \"tap_any_color_mana_v1\", \"colors\": [], \"display_text\": \"{T}: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Snow Artifact\"}, \"controller\": \"$controller\", \"name\": \"Replicated Ring\", \"op\": \"create_token\", \"quantity\": 8}}").expect("valid json");
        w24.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_remove_source_named_counters_and_create_tokens_spec(6, &w24).is_err(), "wrong id must fail for remove_source_named_counters_and_create_tokens");
        let mut u25: Value = serde_json::from_str("{\"op\": \"rescue_from_the_underworld_delayed_reanimate\", \"player\": \"$controller\"}").expect("valid json");
        u25.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_rescue_from_the_underworld_delayed_reanimate_spec(6, &u25).is_err(), "unknown key must fail for rescue_from_the_underworld_delayed_reanimate");
        let mut w25: Value = serde_json::from_str("{\"op\": \"rescue_from_the_underworld_delayed_reanimate\", \"player\": \"$controller\"}").expect("valid json");
        w25.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_rescue_from_the_underworld_delayed_reanimate_spec(6, &w25).is_err(), "wrong id must fail for rescue_from_the_underworld_delayed_reanimate");
        let mut u26: Value = serde_json::from_str("{\"op\": \"restore_the_peace_bounce_damage_dealers\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u26.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_restore_the_peace_bounce_damage_dealers_spec(6, &u26).is_err(), "unknown key must fail for restore_the_peace_bounce_damage_dealers");
        let mut w26: Value = serde_json::from_str("{\"op\": \"restore_the_peace_bounce_damage_dealers\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w26.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_restore_the_peace_bounce_damage_dealers_spec(6, &w26).is_err(), "wrong id must fail for restore_the_peace_bounce_damage_dealers");
        let mut u27: Value = serde_json::from_str("{\"op\": \"ride_down_destroy_blocker_grant_trample\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u27.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_ride_down_destroy_blocker_grant_trample_spec(6, &u27).is_err(), "unknown key must fail for ride_down_destroy_blocker_grant_trample");
        let mut w27: Value = serde_json::from_str("{\"op\": \"ride_down_destroy_blocker_grant_trample\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w27.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_ride_down_destroy_blocker_grant_trample_spec(6, &w27).is_err(), "wrong id must fail for ride_down_destroy_blocker_grant_trample");
        let mut u28: Value = serde_json::from_str("{\"op\": \"roar_of_resistance_attack_pay_pump\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        u28.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_roar_of_resistance_attack_pay_pump_spec(6, &u28).is_err(), "unknown key must fail for roar_of_resistance_attack_pay_pump");
        let mut w28: Value = serde_json::from_str("{\"op\": \"roar_of_resistance_attack_pay_pump\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        w28.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_roar_of_resistance_attack_pay_pump_spec(6, &w28).is_err(), "wrong id must fail for roar_of_resistance_attack_pay_pump");
        let mut u29: Value = serde_json::from_str("{\"op\": \"multi_bounce_roiling_waters\", \"player\": \"$controller\"}").expect("valid json");
        u29.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_multi_bounce_roiling_waters_spec(6, &u29).is_err(), "unknown key must fail for multi_bounce_roiling_waters");
        let mut w29: Value = serde_json::from_str("{\"op\": \"multi_bounce_roiling_waters\", \"player\": \"$controller\"}").expect("valid json");
        w29.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_multi_bounce_roiling_waters_spec(6, &w29).is_err(), "wrong id must fail for multi_bounce_roiling_waters");
        let mut u30: Value = serde_json::from_str("{\"op\": \"repeat_blight_punisher_choice\", \"schema_version\": 1}").expect("valid json");
        u30.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_repeat_blight_punisher_choice_spec(6, &u30).is_err(), "unknown key must fail for repeat_blight_punisher_choice");
        let mut w30: Value = serde_json::from_str("{\"op\": \"repeat_blight_punisher_choice\", \"schema_version\": 1}").expect("valid json");
        w30.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_repeat_blight_punisher_choice_spec(6, &w30).is_err(), "wrong id must fail for repeat_blight_punisher_choice");
        let mut u31: Value = serde_json::from_str("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"grant_announced_unblockable_power2_eot\"}").expect("valid json");
        u31.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_grant_announced_unblockable_power2_eot_spec(6, &u31).is_err(), "unknown key must fail for grant_announced_unblockable_power2_eot");
        let mut w31: Value = serde_json::from_str("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"grant_announced_unblockable_power2_eot\"}").expect("valid json");
        w31.as_object_mut().unwrap().insert("op".to_owned(), json!("wrong_id"));
        assert!(parse_grant_announced_unblockable_power2_eot_spec(6, &w31).is_err(), "wrong id must fail for grant_announced_unblockable_power2_eot");
        let mut u32: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-opponent-base-toughness.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"toughness\": 1}").expect("valid json");
        u32.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_continuous_characteristics_fixed_opponent_base_toughness_v1_spec(6, &u32).is_err(), "unknown key must fail for continuous.characteristics.fixed-opponent-base-toughness.v1");
        let mut w32: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-opponent-base-toughness.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"toughness\": 1}").expect("valid json");
        w32.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_continuous_characteristics_fixed_opponent_base_toughness_v1_spec(6, &w32).is_err(), "wrong id must fail for continuous.characteristics.fixed-opponent-base-toughness.v1");
        let mut u33: Value = serde_json::from_str("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.double-tap-mana.v1\", \"permission\": \"double_tap_mana\", \"schema_version\": 1}").expect("valid json");
        u33.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_permission_action_double_tap_mana_v1_spec(6, &u33).is_err(), "unknown key must fail for permission.action.double-tap-mana.v1");
        let mut w33: Value = serde_json::from_str("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.double-tap-mana.v1\", \"permission\": \"double_tap_mana\", \"schema_version\": 1}").expect("valid json");
        w33.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_permission_action_double_tap_mana_v1_spec(6, &w33).is_err(), "wrong id must fail for permission.action.double-tap-mana.v1");
        let mut u34: Value = serde_json::from_str("{\"amount\": 2, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-tapped-rad.v1\", \"schema_version\": 1, \"source_relation\": \"affected_object\", \"subject\": {\"types_all\": [\"land\"]}}").expect("valid json");
        u34.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_replacement_zone_entry_tapped_rad_v1_spec(6, &u34).is_err(), "unknown key must fail for replacement.zone.entry-tapped-rad.v1");
        let mut w34: Value = serde_json::from_str("{\"amount\": 2, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-tapped-rad.v1\", \"schema_version\": 1, \"source_relation\": \"affected_object\", \"subject\": {\"types_all\": [\"land\"]}}").expect("valid json");
        w34.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_replacement_zone_entry_tapped_rad_v1_spec(6, &w34).is_err(), "wrong id must fail for replacement.zone.entry-tapped-rad.v1");
        let mut u35: Value = serde_json::from_str("{\"clause\": {\"grant_source\": null, \"restriction\": \"cant_be_beamed_up\", \"schema_version\": 1, \"scope\": \"enchanted_permanent\"}, \"event\": \"continuous\", \"handler_id\": \"cant-be-beamed-up-continuous-v1\", \"schema_version\": 1}").expect("valid json");
        u35.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_cant_be_beamed_up_continuous_v1_spec(6, &u35).is_err(), "unknown key must fail for cant-be-beamed-up-continuous-v1");
        let mut w35: Value = serde_json::from_str("{\"clause\": {\"grant_source\": null, \"restriction\": \"cant_be_beamed_up\", \"schema_version\": 1, \"scope\": \"enchanted_permanent\"}, \"event\": \"continuous\", \"handler_id\": \"cant-be-beamed-up-continuous-v1\", \"schema_version\": 1}").expect("valid json");
        w35.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_cant_be_beamed_up_continuous_v1_spec(6, &w35).is_err(), "wrong id must fail for cant-be-beamed-up-continuous-v1");
        let mut u36: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.battlefield-creature-activation-grant.v1\", \"schema_version\": 1}").expect("valid json");
        u36.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_ability_static_battlefield_creature_activation_grant_v1_spec(6, &u36).is_err(), "unknown key must fail for ability.static.battlefield-creature-activation-grant.v1");
        let mut w36: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.battlefield-creature-activation-grant.v1\", \"schema_version\": 1}").expect("valid json");
        w36.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_ability_static_battlefield_creature_activation_grant_v1_spec(6, &w36).is_err(), "wrong id must fail for ability.static.battlefield-creature-activation-grant.v1");
        let mut u37: Value = serde_json::from_str("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.artifact-hand-reveal.v1\", \"schema_version\": 1}").expect("valid json");
        u37.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_ability_activated_mana_artifact_hand_reveal_v1_spec(6, &u37).is_err(), "unknown key must fail for ability.activated.mana.artifact-hand-reveal.v1");
        let mut w37: Value = serde_json::from_str("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.artifact-hand-reveal.v1\", \"schema_version\": 1}").expect("valid json");
        w37.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_ability_activated_mana_artifact_hand_reveal_v1_spec(6, &w37).is_err(), "wrong id must fail for ability.activated.mana.artifact-hand-reveal.v1");
        let mut u38: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.linked-graveyard-exile.v1\", \"schema_version\": 1}").expect("valid json");
        u38.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_replacement_zone_linked_graveyard_exile_v1_spec(6, &u38).is_err(), "unknown key must fail for replacement.zone.linked-graveyard-exile.v1");
        let mut w38: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.linked-graveyard-exile.v1\", \"schema_version\": 1}").expect("valid json");
        w38.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_replacement_zone_linked_graveyard_exile_v1_spec(6, &w38).is_err(), "wrong id must fail for replacement.zone.linked-graveyard-exile.v1");
        let mut u39: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.self-experience-ward.v1\", \"schema_version\": 1}").expect("valid json");
        u39.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_continuous_ability_self_experience_ward_v1_spec(6, &u39).is_err(), "unknown key must fail for continuous.ability.self-experience-ward.v1");
        let mut w39: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.self-experience-ward.v1\", \"schema_version\": 1}").expect("valid json");
        w39.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_continuous_ability_self_experience_ward_v1_spec(6, &w39).is_err(), "wrong id must fail for continuous.ability.self-experience-ward.v1");
        let mut u40: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-land-discard.v1\", \"schema_version\": 1}").expect("valid json");
        u40.as_object_mut().unwrap().insert("unexpected_extra_field".to_owned(), json!(true));
        assert!(parse_replacement_zone_entry_land_discard_v1_spec(6, &u40).is_err(), "unknown key must fail for replacement.zone.entry-land-discard.v1");
        let mut w40: Value = serde_json::from_str("{\"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-land-discard.v1\", \"schema_version\": 1}").expect("valid json");
        w40.as_object_mut().unwrap().insert("handler_id".to_owned(), json!("wrong_id"));
        assert!(parse_replacement_zone_entry_land_discard_v1_spec(6, &w40).is_err(), "wrong id must fail for replacement.zone.entry-land-discard.v1");
    }
}
