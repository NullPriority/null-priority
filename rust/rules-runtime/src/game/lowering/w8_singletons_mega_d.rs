//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile MEGA-BATCH submodule covering 40 distinct
//! uncovered `1`-card (`singleton`, non-`p2_`) `blocked_native` opcode/handler
//! families starting with card names `S–Z`, mined from
//! `np_project_v6_wave7_final/results.jsonl` (skipping all identifiers already
//! present in existing `w8_*.rs` modules) and joined against
//! `corpus_enriched_jsonl` (40/40 matched; see
//! `w8_reports/w8s_04_singletons_mega_d.json`).
//!
//! Covered singleton families (40 total):
//!  1. `scepter_of_empires_scaled_burn` (Scepter of Empires) -> `ScepterOfEmpiresScaledBurnSpec`
//!  2. `etb_or_attack_distinct_powers_double_strike` (Sigarda's Vanguard) -> `EtbOrAttackDistinctPowersDoubleStrikeSpec`
//!  3. `silumgars_scorn_dragon_reveal_counter` (Silumgar's Scorn) -> `SilumgarsScornDragonRevealCounterSpec`
//!  4. `swamp_combat_discard_trigger` (Slavering Nulls) -> `SwampCombatDiscardTriggerSpec`
//!  5. `soul_parry_prevent_damage_dealt` (Soul Parry) -> `SoulParryPreventDamageDealtSpec`
//!  6. `sector_block_this_turn` (Space Beleren) -> `SectorBlockThisTurnSpec`
//!  7. `sacrifice_if_present` (Special Move) -> `SacrificeIfPresentSpec`
//!  8. `starfall_damage_creature_and_enchantment_controller` (Starfall) -> `StarfallDamageCreatureAndEnchantmentControllerSpec`
//!  9. `search_equipment_and_attach` (Stonehewer Giant) -> `SearchEquipmentAndAttachSpec`
//! 10. `exile_random_graveyard_card_for_cast` (Storm of Memories) -> `ExileRandomGraveyardCardForCastSpec`
//! 11. `strata_scythe_imprint_etb` (Strata Scythe) -> `StrataScytheImprintEtbSpec`
//! 12. `mixed_target_owner_library_position` (Subtlety) -> `MixedTargetOwnerLibraryPositionSpec`
//! 13. `sudden_reclamation_mill_and_regrow` (Sudden Reclamation) -> `SuddenReclamationMillAndRegrowSpec`
//! 14. `sycorax_villainous_choice` (Sycorax Commander) -> `SycoraxVillainousChoiceSpec`
//! 15. `optional_pay_x_search` (Taj-Nar Swordsmith) -> `OptionalPayXSearchSpec`
//! 16. `opponent_total_mana_exile_only_scan` (Tasha's Hideous Laughter) -> `OpponentTotalManaExileOnlyScanSpec`
//! 17. `restrict_player_attacks_during_next_turn` (Teyo, Geometric Tactician) -> `RestrictPlayerAttacksDuringNextTurnSpec`
//! 18. `suspend_nonland_from_hand` (The Wedding of River Song) -> `SuspendNonlandFromHandSpec`
//! 19. `throne_of_empires_soldier_token_swarm` (Throne of Empires) -> `ThroneOfEmpiresSoldierTokenSwarmSpec`
//! 20. `resolve_stack_counter_name_scan` (Tibalt's Trickery) -> `ResolveStackCounterNameScanSpec`
//! 21. `dynamic_punisher_sacrifice` (Tomb Blade) -> `DynamicPunisherSacrificeSpec`
//! 22. `trench_gorger_etb_land_exile` (Trench Gorger) -> `TrenchGorgerEtbLandExileSpec`
//! 23. `postcombat_damaged_opponents_life_draw` (Tymna the Weaver) -> `PostcombatDamagedOpponentsLifeDrawSpec`
//! 24. `optional_elf_counter_untap_deathtouch` (Tyvar Kell) -> `OptionalElfCounterUntapDeathtouchSpec`
//! 25. `choose_hand_or_graveyard_spacecraft_entry` (Unification) -> `ChooseHandOrGraveyardSpacecraftEntrySpec`
//! 26. `write_into_being_look_manifest_order` (Write into Being) -> `WriteIntoBeingLookManifestOrderSpec`
//! 27. `sector_destroy_creatures` (Space Beleren) -> `SectorDestroyCreaturesSpec`
//! 28. `sector_put_plus_one` (Space Beleren) -> `SectorPutPlusOneSpec`
//! 29. `optional_creature_owner_draw_shuffle` (Unification) -> `OptionalCreatureOwnerDrawShuffleSpec`
//! 30. `colorless_spell_or_ability` (Sage of the Unknowable) -> `ColorlessSpellOrAbilitySpec`
//! 31. `Operation::Bolster::amount` (Sandsteppe War Riders) -> `OperationBolsterAmountSpec`
//! 32. `entry_subtype_form_version` (Sarkhan, Dragon Ascendant) -> `EntrySubtypeFormVersionSpec`
//! 33. `continuous.ability.hand-ninjutsu-grant.v1` (Satoru Umezawa) -> `ContinuousAbilityHandNinjutsuGrantV1Spec`
//! 34. `replacement.damage.quantity.chosen-player.v3` (Sawhorn Nemesis) -> `ReplacementDamageQuantityChosenPlayerV3Spec`
//! 35. `beam-me-up-graveyard-grant-v1` (Scotty, Miracle Worker) -> `BeamMeUpGraveyardGrantV1Spec`
//! 36. `cast.cost.linked-nonland-imprint-types.v1` (Semblance Anvil) -> `CastCostLinkedNonlandImprintTypesV1Spec`
//! 37. `exile_mv_x_gy_creature_create_token_with_x_counters` (Sequence Engine) -> `ExileMvXGyCreatureCreateTokenWithXCountersSpec`
//! 38. `permission.cast.source-once-graveyard-mv3-death-exile-life.v1` (Serra Paragon) -> `PermissionCastSourceOnceGraveyardMv3DeathExileLifeV1Spec`
//! 39. `continuous.characteristics.linked_card_type_protection.v1` (Serra's Emissary) -> `ContinuousCharacteristicsLinkedCardTypeProtectionV1Spec`
//! 40. `replacement.zone.linked-protection-card-type.v1` (Serra's Emissary) -> `ReplacementZoneLinkedProtectionCardTypeV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_mega_d;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "scepter_of_empires_scaled_burn" => super::w8_singletons_mega_d::parse_scepter_of_empires_scaled_burn_spec(ctx.schema_version, node)
//!      - "etb_or_attack_distinct_powers_double_strike" => super::w8_singletons_mega_d::parse_etb_or_attack_distinct_powers_double_strike_spec(ctx.schema_version, node)
//!      - "silumgars_scorn_dragon_reveal_counter" => super::w8_singletons_mega_d::parse_silumgars_scorn_dragon_reveal_counter_spec(ctx.schema_version, node)
//!      - "swamp_combat_discard_trigger" => super::w8_singletons_mega_d::parse_swamp_combat_discard_trigger_spec(ctx.schema_version, node)
//!      - "soul_parry_prevent_damage_dealt" => super::w8_singletons_mega_d::parse_soul_parry_prevent_damage_dealt_spec(ctx.schema_version, node)
//!      - "sector_block_this_turn" => super::w8_singletons_mega_d::parse_sector_block_this_turn_spec(ctx.schema_version, node)
//!      - "sacrifice_if_present" => super::w8_singletons_mega_d::parse_sacrifice_if_present_spec(ctx.schema_version, node)
//!      - "starfall_damage_creature_and_enchantment_controller" => super::w8_singletons_mega_d::parse_starfall_damage_creature_and_enchantment_controller_spec(ctx.schema_version, node)
//!      - "search_equipment_and_attach" => super::w8_singletons_mega_d::parse_search_equipment_and_attach_spec(ctx.schema_version, node)
//!      - "exile_random_graveyard_card_for_cast" => super::w8_singletons_mega_d::parse_exile_random_graveyard_card_for_cast_spec(ctx.schema_version, node)
//!      - "strata_scythe_imprint_etb" => super::w8_singletons_mega_d::parse_strata_scythe_imprint_etb_spec(ctx.schema_version, node)
//!      - "mixed_target_owner_library_position" => super::w8_singletons_mega_d::parse_mixed_target_owner_library_position_spec(ctx.schema_version, node)
//!      - "sudden_reclamation_mill_and_regrow" => super::w8_singletons_mega_d::parse_sudden_reclamation_mill_and_regrow_spec(ctx.schema_version, node)
//!      - "sycorax_villainous_choice" => super::w8_singletons_mega_d::parse_sycorax_villainous_choice_spec(ctx.schema_version, node)
//!      - "optional_pay_x_search" => super::w8_singletons_mega_d::parse_optional_pay_x_search_spec(ctx.schema_version, node)
//!      - "opponent_total_mana_exile_only_scan" => super::w8_singletons_mega_d::parse_opponent_total_mana_exile_only_scan_spec(ctx.schema_version, node)
//!      - "restrict_player_attacks_during_next_turn" => super::w8_singletons_mega_d::parse_restrict_player_attacks_during_next_turn_spec(ctx.schema_version, node)
//!      - "suspend_nonland_from_hand" => super::w8_singletons_mega_d::parse_suspend_nonland_from_hand_spec(ctx.schema_version, node)
//!      - "throne_of_empires_soldier_token_swarm" => super::w8_singletons_mega_d::parse_throne_of_empires_soldier_token_swarm_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_name_scan" => super::w8_singletons_mega_d::parse_resolve_stack_counter_name_scan_spec(ctx.schema_version, node)
//!      - "dynamic_punisher_sacrifice" => super::w8_singletons_mega_d::parse_dynamic_punisher_sacrifice_spec(ctx.schema_version, node)
//!      - "trench_gorger_etb_land_exile" => super::w8_singletons_mega_d::parse_trench_gorger_etb_land_exile_spec(ctx.schema_version, node)
//!      - "postcombat_damaged_opponents_life_draw" => super::w8_singletons_mega_d::parse_postcombat_damaged_opponents_life_draw_spec(ctx.schema_version, node)
//!      - "optional_elf_counter_untap_deathtouch" => super::w8_singletons_mega_d::parse_optional_elf_counter_untap_deathtouch_spec(ctx.schema_version, node)
//!      - "choose_hand_or_graveyard_spacecraft_entry" => super::w8_singletons_mega_d::parse_choose_hand_or_graveyard_spacecraft_entry_spec(ctx.schema_version, node)
//!      - "write_into_being_look_manifest_order" => super::w8_singletons_mega_d::parse_write_into_being_look_manifest_order_spec(ctx.schema_version, node)
//!      - "sector_destroy_creatures" => super::w8_singletons_mega_d::parse_sector_destroy_creatures_spec(ctx.schema_version, node)
//!      - "sector_put_plus_one" => super::w8_singletons_mega_d::parse_sector_put_plus_one_spec(ctx.schema_version, node)
//!      - "optional_creature_owner_draw_shuffle" => super::w8_singletons_mega_d::parse_optional_creature_owner_draw_shuffle_spec(ctx.schema_version, node)
//!      - "colorless_spell_or_ability" => super::w8_singletons_mega_d::parse_colorless_spell_or_ability_spec(ctx.schema_version, node)
//!      - "Operation::Bolster::amount" => super::w8_singletons_mega_d::parse_operation_bolster_amount_spec(ctx.schema_version, node)
//!      - "entry_subtype_form_version" => super::w8_singletons_mega_d::parse_entry_subtype_form_version_spec(ctx.schema_version, node)
//!      - "continuous.ability.hand-ninjutsu-grant.v1" => super::w8_singletons_mega_d::parse_continuous_ability_hand_ninjutsu_grant_v1_spec(ctx.schema_version, node)
//!      - "replacement.damage.quantity.chosen-player.v3" => super::w8_singletons_mega_d::parse_replacement_damage_quantity_chosen_player_v3_spec(ctx.schema_version, node)
//!      - "beam-me-up-graveyard-grant-v1" => super::w8_singletons_mega_d::parse_beam_me_up_graveyard_grant_v1_spec(ctx.schema_version, node)
//!      - "cast.cost.linked-nonland-imprint-types.v1" => super::w8_singletons_mega_d::parse_cast_cost_linked_nonland_imprint_types_v1_spec(ctx.schema_version, node)
//!      - "exile_mv_x_gy_creature_create_token_with_x_counters" => super::w8_singletons_mega_d::parse_exile_mv_x_gy_creature_create_token_with_x_counters_spec(ctx.schema_version, node)
//!      - "permission.cast.source-once-graveyard-mv3-death-exile-life.v1" => super::w8_singletons_mega_d::parse_permission_cast_source_once_graveyard_mv3_death_exile_life_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.linked_card_type_protection.v1" => super::w8_singletons_mega_d::parse_continuous_characteristics_linked_card_type_protection_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.linked-protection-card-type.v1" => super::w8_singletons_mega_d::parse_replacement_zone_linked_protection_card_type_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_MEGA_D_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_MEGA_D_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_MEGA_D_SCHEMA_VERSION}, got {schema_version}"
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
const SCEPTER_OF_EMPIRES_SCALED_BURN_KEYS: &[&str] = &["op", "player", "version"];
const ETB_OR_ATTACK_DISTINCT_POWERS_DOUBLE_STRIKE_KEYS: &[&str] = &["controller", "etb_or_attack_distinct_powers_double_strike_v1", "op"];
const SILUMGARS_SCORN_DRAGON_REVEAL_COUNTER_KEYS: &[&str] = &["op", "player", "version"];
const SWAMP_COMBAT_DISCARD_TRIGGER_KEYS: &[&str] = &["op", "player", "version"];
const SOUL_PARRY_PREVENT_DAMAGE_DEALT_KEYS: &[&str] = &["op", "player"];
const SECTOR_BLOCK_THIS_TURN_KEYS: &[&str] = &["op"];
const SACRIFICE_IF_PRESENT_KEYS: &[&str] = &["card", "op"];
const STARFALL_DAMAGE_CREATURE_AND_ENCHANTMENT_CONTROLLER_KEYS: &[&str] = &["op", "player", "version"];
const SEARCH_EQUIPMENT_AND_ATTACH_KEYS: &[&str] = &["op", "phase", "schema_version"];
const EXILE_RANDOM_GRAVEYARD_CARD_FOR_CAST_KEYS: &[&str] = &["count", "op", "player", "scope", "selection"];
const STRATA_SCYTHE_IMPRINT_ETB_KEYS: &[&str] = &["op", "strata_scythe_version"];
const MIXED_TARGET_OWNER_LIBRARY_POSITION_KEYS: &[&str] = &["op", "schema_version", "target"];
const SUDDEN_RECLAMATION_MILL_AND_REGROW_KEYS: &[&str] = &["op", "player", "version"];
const SYCORAX_VILLAINOUS_CHOICE_KEYS: &[&str] = &["op", "player", "schema_version"];
const OPTIONAL_PAY_X_SEARCH_KEYS: &[&str] = &["op", "optional_pay_x_search", "optional_pay_x_search_version"];
const OPPONENT_TOTAL_MANA_EXILE_ONLY_SCAN_KEYS: &[&str] = &["minimum_total", "op", "player", "schema_version", "scope"];
const RESTRICT_PLAYER_ATTACKS_DURING_NEXT_TURN_KEYS: &[&str] = &["direction", "op", "schema_version"];
const SUSPEND_NONLAND_FROM_HAND_KEYS: &[&str] = &["op", "player"];
const THRONE_OF_EMPIRES_SOLDIER_TOKEN_SWARM_KEYS: &[&str] = &["op", "player", "version"];
const RESOLVE_STACK_COUNTER_NAME_SCAN_KEYS: &[&str] = &["op", "schema_version", "stack"];
const DYNAMIC_PUNISHER_SACRIFICE_KEYS: &[&str] = &["dynamic_punisher_sacrifice", "dynamic_punisher_sacrifice_version", "op"];
const TRENCH_GORGER_ETB_LAND_EXILE_KEYS: &[&str] = &["op", "player"];
const POSTCOMBAT_DAMAGED_OPPONENTS_LIFE_DRAW_KEYS: &[&str] = &["op", "player", "schema_version"];
const OPTIONAL_ELF_COUNTER_UNTAP_DEATHTOUCH_KEYS: &[&str] = &["cards", "op", "player", "schema_version"];
const CHOOSE_HAND_OR_GRAVEYARD_SPACECRAFT_ENTRY_KEYS: &[&str] = &["op", "player"];
const WRITE_INTO_BEING_LOOK_MANIFEST_ORDER_KEYS: &[&str] = &["op", "player", "version"];
const SECTOR_DESTROY_CREATURES_KEYS: &[&str] = &["op"];
const SECTOR_PUT_PLUS_ONE_KEYS: &[&str] = &["op"];
const OPTIONAL_CREATURE_OWNER_DRAW_SHUFFLE_KEYS: &[&str] = &["op", "player"];
const COLORLESS_SPELL_OR_ABILITY_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const OPERATION_BOLSTER_AMOUNT_KEYS: &[&str] = &["amount", "op", "player"];
const ENTRY_SUBTYPE_FORM_VERSION_KEYS: &[&str] = &["card", "entry_subtype_form_version", "op"];
const CONTINUOUS_ABILITY_HAND_NINJUTSU_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "predicate", "schema_version"];
const REPLACEMENT_DAMAGE_QUANTITY_CHOSEN_PLAYER_V3_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const BEAM_ME_UP_GRAVEYARD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "schema_version"];
const CAST_COST_LINKED_NONLAND_IMPRINT_TYPES_V1_KEYS: &[&str] = &["event", "handler_id", "linked_nonland_imprint_pair", "modifier", "schema_version"];
const EXILE_MV_X_GY_CREATURE_CREATE_TOKEN_WITH_X_COUNTERS_KEYS: &[&str] = &["amount", "card", "controller", "counter", "op", "schema_version", "source", "token", "token_mechanics"];
const PERMISSION_CAST_SOURCE_ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_LINKED_CARD_TYPE_PROTECTION_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_LINKED_PROTECTION_CARD_TYPE_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];

// ---------------------------------------------------------------------------
// Nested Strict Payloads
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BeamMeUpGraveyardGrantV1GrantPayload {
    pub cost_source: String,
    pub self_cant_be_beamed_up_for_grant: bool,
    pub timing: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostLinkedNonlandImprintTypesV1ModifierPayload {
    pub affected_controller: String,
    pub cast_origin_zones: Vec<Value>,
    pub excluded_cast_origin_zones: Vec<Value>,
    pub mana_adjustment: Castcostlinkednonlandimprinttypesv1modifierpayloadManaAdjustmentPayload,
    pub maximum_mana_value: Option<Value>,
    pub minimum_mana_value: Option<Value>,
    pub multiplier: Option<Value>,
    pub ordinal: String,
    pub predicates_any: Vec<Value>,
    pub schema_version: i64,
    pub turn_relation: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Castcostlinkednonlandimprinttypesv1modifierpayloadManaAdjustmentPayload {
    #[serde(rename = "GENERIC")]
    pub generic: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColorlessSpellOrAbilityManaCostPayload {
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
pub struct ContinuousAbilityHandNinjutsuGrantV1ModifierPayload {
    pub add_ability_fragments: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicPunisherSacrificeDynamicPunisherSacrificePayload {
    pub affected_player: String,
    pub controller: String,
    pub permanent_type: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbOrAttackDistinctPowersDoubleStrikeEtbOrAttackDistinctPowersDoubleStrikeV1Payload {
    pub duration: String,
    pub keyword: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileMvXGyCreatureCreateTokenWithXCountersAmountPayload {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileMvXGyCreatureCreateTokenWithXCountersTokenPayload {
    pub characteristics: ExilemvxgycreaturecreatetokenwithxcounterstokenpayloadCharacteristicsPayload,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileRandomGraveyardCardForCastSelectionPayload {
    pub maximum_mana_value: i64,
    pub schema_version: i64,
    pub subject: String,
    pub subtype: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilemvxgycreaturecreatetokenwithxcounterstokenpayloadCharacteristicsPayload {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalPayXSearchOptionalPayXSearchPayload {
    pub controller: String,
    pub destination: String,
    pub subtype: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSourceOnceGraveyardMv3DeathExileLifeV1GrantPayload {
    pub allow_land_play: bool,
    pub origins: Vec<String>,
    pub predicates_any: Vec<Value>,
    pub schema_version: i64,
    pub source_scope: String,
    pub without_mana_cost: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageQuantityChosenPlayerV3ConditionPayload {
    pub recipient_scope: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageQuantityChosenPlayerV3ModificationPayload {
    pub additional: i64,
    pub multiplier: i64,
}

// ---------------------------------------------------------------------------
// Strict Typed Specs (40 singleton families, S-Z)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScepterOfEmpiresScaledBurnSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbOrAttackDistinctPowersDoubleStrikeSpec {
    pub controller: String,
    pub etb_or_attack_distinct_powers_double_strike_v1: EtbOrAttackDistinctPowersDoubleStrikeEtbOrAttackDistinctPowersDoubleStrikeV1Payload,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SilumgarsScornDragonRevealCounterSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SwampCombatDiscardTriggerSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SoulParryPreventDamageDealtSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SectorBlockThisTurnSpec {
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeIfPresentSpec {
    pub card: String,
    pub op: String,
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
pub struct SearchEquipmentAndAttachSpec {
    pub op: String,
    pub phase: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileRandomGraveyardCardForCastSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub scope: String,
    pub selection: ExileRandomGraveyardCardForCastSelectionPayload,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StrataScytheImprintEtbSpec {
    pub op: String,
    pub strata_scythe_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MixedTargetOwnerLibraryPositionSpec {
    pub op: String,
    pub schema_version: i64,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SuddenReclamationMillAndRegrowSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SycoraxVillainousChoiceSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalPayXSearchSpec {
    pub op: String,
    pub optional_pay_x_search: OptionalPayXSearchOptionalPayXSearchPayload,
    pub optional_pay_x_search_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentTotalManaExileOnlyScanSpec {
    pub minimum_total: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictPlayerAttacksDuringNextTurnSpec {
    pub direction: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SuspendNonlandFromHandSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ThroneOfEmpiresSoldierTokenSwarmSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterNameScanSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicPunisherSacrificeSpec {
    pub dynamic_punisher_sacrifice: DynamicPunisherSacrificeDynamicPunisherSacrificePayload,
    pub dynamic_punisher_sacrifice_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TrenchGorgerEtbLandExileSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PostcombatDamagedOpponentsLifeDrawSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalElfCounterUntapDeathtouchSpec {
    pub cards: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseHandOrGraveyardSpacecraftEntrySpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WriteIntoBeingLookManifestOrderSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SectorDestroyCreaturesSpec {
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SectorPutPlusOneSpec {
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalCreatureOwnerDrawShuffleSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColorlessSpellOrAbilitySpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: ColorlessSpellOrAbilityManaCostPayload,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OperationBolsterAmountSpec {
    pub amount: String,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntrySubtypeFormVersionSpec {
    pub card: String,
    pub entry_subtype_form_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityHandNinjutsuGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityHandNinjutsuGrantV1ModifierPayload,
    pub predicate: Map<String, Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageQuantityChosenPlayerV3Spec {
    pub condition: ReplacementDamageQuantityChosenPlayerV3ConditionPayload,
    pub event: String,
    pub handler_id: String,
    pub modification: ReplacementDamageQuantityChosenPlayerV3ModificationPayload,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BeamMeUpGraveyardGrantV1Spec {
    pub event: String,
    pub grant: BeamMeUpGraveyardGrantV1GrantPayload,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostLinkedNonlandImprintTypesV1Spec {
    pub event: String,
    pub handler_id: String,
    pub linked_nonland_imprint_pair: String,
    pub modifier: CastCostLinkedNonlandImprintTypesV1ModifierPayload,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileMvXGyCreatureCreateTokenWithXCountersSpec {
    pub amount: ExileMvXGyCreatureCreateTokenWithXCountersAmountPayload,
    pub card: String,
    pub controller: String,
    pub counter: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: ExileMvXGyCreatureCreateTokenWithXCountersTokenPayload,
    pub token_mechanics: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSourceOnceGraveyardMv3DeathExileLifeV1Spec {
    pub event: String,
    pub grant: PermissionCastSourceOnceGraveyardMv3DeathExileLifeV1GrantPayload,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsLinkedCardTypeProtectionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedProtectionCardTypeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-v6+ Parsers
// ---------------------------------------------------------------------------

pub fn parse_scepter_of_empires_scaled_burn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScepterOfEmpiresScaledBurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SCEPTER_OF_EMPIRES_SCALED_BURN_KEYS,
        ("op", "scepter_of_empires_scaled_burn"),
        "scepter_of_empires_scaled_burn",
    )
}

pub fn parse_etb_or_attack_distinct_powers_double_strike_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EtbOrAttackDistinctPowersDoubleStrikeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ETB_OR_ATTACK_DISTINCT_POWERS_DOUBLE_STRIKE_KEYS,
        ("op", "etb_or_attack_distinct_powers_double_strike"),
        "etb_or_attack_distinct_powers_double_strike",
    )
}

pub fn parse_silumgars_scorn_dragon_reveal_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SilumgarsScornDragonRevealCounterSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SILUMGARS_SCORN_DRAGON_REVEAL_COUNTER_KEYS,
        ("op", "silumgars_scorn_dragon_reveal_counter"),
        "silumgars_scorn_dragon_reveal_counter",
    )
}

pub fn parse_swamp_combat_discard_trigger_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SwampCombatDiscardTriggerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SWAMP_COMBAT_DISCARD_TRIGGER_KEYS,
        ("op", "swamp_combat_discard_trigger"),
        "swamp_combat_discard_trigger",
    )
}

pub fn parse_soul_parry_prevent_damage_dealt_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SoulParryPreventDamageDealtSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SOUL_PARRY_PREVENT_DAMAGE_DEALT_KEYS,
        ("op", "soul_parry_prevent_damage_dealt"),
        "soul_parry_prevent_damage_dealt",
    )
}

pub fn parse_sector_block_this_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SectorBlockThisTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SECTOR_BLOCK_THIS_TURN_KEYS,
        ("op", "sector_block_this_turn"),
        "sector_block_this_turn",
    )
}

pub fn parse_sacrifice_if_present_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SacrificeIfPresentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SACRIFICE_IF_PRESENT_KEYS,
        ("op", "sacrifice_if_present"),
        "sacrifice_if_present",
    )
}

pub fn parse_starfall_damage_creature_and_enchantment_controller_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<StarfallDamageCreatureAndEnchantmentControllerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        STARFALL_DAMAGE_CREATURE_AND_ENCHANTMENT_CONTROLLER_KEYS,
        ("op", "starfall_damage_creature_and_enchantment_controller"),
        "starfall_damage_creature_and_enchantment_controller",
    )
}

pub fn parse_search_equipment_and_attach_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchEquipmentAndAttachSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_EQUIPMENT_AND_ATTACH_KEYS,
        ("op", "search_equipment_and_attach"),
        "search_equipment_and_attach",
    )
}

pub fn parse_exile_random_graveyard_card_for_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileRandomGraveyardCardForCastSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_RANDOM_GRAVEYARD_CARD_FOR_CAST_KEYS,
        ("op", "exile_random_graveyard_card_for_cast"),
        "exile_random_graveyard_card_for_cast",
    )
}

pub fn parse_strata_scythe_imprint_etb_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<StrataScytheImprintEtbSpec> {
    parse_strict_typed(
        schema_version,
        value,
        STRATA_SCYTHE_IMPRINT_ETB_KEYS,
        ("op", "strata_scythe_imprint_etb"),
        "strata_scythe_imprint_etb",
    )
}

pub fn parse_mixed_target_owner_library_position_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MixedTargetOwnerLibraryPositionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MIXED_TARGET_OWNER_LIBRARY_POSITION_KEYS,
        ("op", "mixed_target_owner_library_position"),
        "mixed_target_owner_library_position",
    )
}

pub fn parse_sudden_reclamation_mill_and_regrow_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SuddenReclamationMillAndRegrowSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SUDDEN_RECLAMATION_MILL_AND_REGROW_KEYS,
        ("op", "sudden_reclamation_mill_and_regrow"),
        "sudden_reclamation_mill_and_regrow",
    )
}

pub fn parse_sycorax_villainous_choice_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SycoraxVillainousChoiceSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SYCORAX_VILLAINOUS_CHOICE_KEYS,
        ("op", "sycorax_villainous_choice"),
        "sycorax_villainous_choice",
    )
}

pub fn parse_optional_pay_x_search_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OptionalPayXSearchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OPTIONAL_PAY_X_SEARCH_KEYS,
        ("op", "optional_pay_x_search"),
        "optional_pay_x_search",
    )
}

pub fn parse_opponent_total_mana_exile_only_scan_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OpponentTotalManaExileOnlyScanSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OPPONENT_TOTAL_MANA_EXILE_ONLY_SCAN_KEYS,
        ("op", "opponent_total_mana_exile_only_scan"),
        "opponent_total_mana_exile_only_scan",
    )
}

pub fn parse_restrict_player_attacks_during_next_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RestrictPlayerAttacksDuringNextTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RESTRICT_PLAYER_ATTACKS_DURING_NEXT_TURN_KEYS,
        ("op", "restrict_player_attacks_during_next_turn"),
        "restrict_player_attacks_during_next_turn",
    )
}

pub fn parse_suspend_nonland_from_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SuspendNonlandFromHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SUSPEND_NONLAND_FROM_HAND_KEYS,
        ("op", "suspend_nonland_from_hand"),
        "suspend_nonland_from_hand",
    )
}

pub fn parse_throne_of_empires_soldier_token_swarm_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ThroneOfEmpiresSoldierTokenSwarmSpec> {
    parse_strict_typed(
        schema_version,
        value,
        THRONE_OF_EMPIRES_SOLDIER_TOKEN_SWARM_KEYS,
        ("op", "throne_of_empires_soldier_token_swarm"),
        "throne_of_empires_soldier_token_swarm",
    )
}

pub fn parse_resolve_stack_counter_name_scan_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ResolveStackCounterNameScanSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RESOLVE_STACK_COUNTER_NAME_SCAN_KEYS,
        ("op", "resolve_stack_counter_name_scan"),
        "resolve_stack_counter_name_scan",
    )
}

pub fn parse_dynamic_punisher_sacrifice_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DynamicPunisherSacrificeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DYNAMIC_PUNISHER_SACRIFICE_KEYS,
        ("op", "dynamic_punisher_sacrifice"),
        "dynamic_punisher_sacrifice",
    )
}

pub fn parse_trench_gorger_etb_land_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TrenchGorgerEtbLandExileSpec> {
    parse_strict_typed(
        schema_version,
        value,
        TRENCH_GORGER_ETB_LAND_EXILE_KEYS,
        ("op", "trench_gorger_etb_land_exile"),
        "trench_gorger_etb_land_exile",
    )
}

pub fn parse_postcombat_damaged_opponents_life_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PostcombatDamagedOpponentsLifeDrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        POSTCOMBAT_DAMAGED_OPPONENTS_LIFE_DRAW_KEYS,
        ("op", "postcombat_damaged_opponents_life_draw"),
        "postcombat_damaged_opponents_life_draw",
    )
}

pub fn parse_optional_elf_counter_untap_deathtouch_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OptionalElfCounterUntapDeathtouchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OPTIONAL_ELF_COUNTER_UNTAP_DEATHTOUCH_KEYS,
        ("op", "optional_elf_counter_untap_deathtouch"),
        "optional_elf_counter_untap_deathtouch",
    )
}

pub fn parse_choose_hand_or_graveyard_spacecraft_entry_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseHandOrGraveyardSpacecraftEntrySpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_HAND_OR_GRAVEYARD_SPACECRAFT_ENTRY_KEYS,
        ("op", "choose_hand_or_graveyard_spacecraft_entry"),
        "choose_hand_or_graveyard_spacecraft_entry",
    )
}

pub fn parse_write_into_being_look_manifest_order_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<WriteIntoBeingLookManifestOrderSpec> {
    parse_strict_typed(
        schema_version,
        value,
        WRITE_INTO_BEING_LOOK_MANIFEST_ORDER_KEYS,
        ("op", "write_into_being_look_manifest_order"),
        "write_into_being_look_manifest_order",
    )
}

pub fn parse_sector_destroy_creatures_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SectorDestroyCreaturesSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SECTOR_DESTROY_CREATURES_KEYS,
        ("op", "sector_destroy_creatures"),
        "sector_destroy_creatures",
    )
}

pub fn parse_sector_put_plus_one_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SectorPutPlusOneSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SECTOR_PUT_PLUS_ONE_KEYS,
        ("op", "sector_put_plus_one"),
        "sector_put_plus_one",
    )
}

pub fn parse_optional_creature_owner_draw_shuffle_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OptionalCreatureOwnerDrawShuffleSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OPTIONAL_CREATURE_OWNER_DRAW_SHUFFLE_KEYS,
        ("op", "optional_creature_owner_draw_shuffle"),
        "optional_creature_owner_draw_shuffle",
    )
}

pub fn parse_colorless_spell_or_ability_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ColorlessSpellOrAbilitySpec> {
    parse_strict_typed(
        schema_version,
        value,
        COLORLESS_SPELL_OR_ABILITY_KEYS,
        ("spend_restriction", "colorless_spell_or_ability"),
        "colorless_spell_or_ability",
    )
}

pub fn parse_operation_bolster_amount_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OperationBolsterAmountSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OPERATION_BOLSTER_AMOUNT_KEYS,
        ("op", "fixed_bolster"),
        "Operation::Bolster::amount",
    )
}

pub fn parse_entry_subtype_form_version_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<EntrySubtypeFormVersionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ENTRY_SUBTYPE_FORM_VERSION_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "entry_subtype_form_version",
    )
}

pub fn parse_continuous_ability_hand_ninjutsu_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityHandNinjutsuGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_HAND_NINJUTSU_GRANT_V1_KEYS,
        ("handler_id", "continuous.ability.hand-ninjutsu-grant.v1"),
        "continuous.ability.hand-ninjutsu-grant.v1",
    )
}

pub fn parse_replacement_damage_quantity_chosen_player_v3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementDamageQuantityChosenPlayerV3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_DAMAGE_QUANTITY_CHOSEN_PLAYER_V3_KEYS,
        ("handler_id", "replacement.damage.quantity.chosen-player.v3"),
        "replacement.damage.quantity.chosen-player.v3",
    )
}

pub fn parse_beam_me_up_graveyard_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<BeamMeUpGraveyardGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        BEAM_ME_UP_GRAVEYARD_GRANT_V1_KEYS,
        ("handler_id", "beam-me-up-graveyard-grant-v1"),
        "beam-me-up-graveyard-grant-v1",
    )
}

pub fn parse_cast_cost_linked_nonland_imprint_types_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastCostLinkedNonlandImprintTypesV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CAST_COST_LINKED_NONLAND_IMPRINT_TYPES_V1_KEYS,
        ("handler_id", "cast.cost.linked-nonland-imprint-types.v1"),
        "cast.cost.linked-nonland-imprint-types.v1",
    )
}

pub fn parse_exile_mv_x_gy_creature_create_token_with_x_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileMvXGyCreatureCreateTokenWithXCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_MV_X_GY_CREATURE_CREATE_TOKEN_WITH_X_COUNTERS_KEYS,
        ("op", "exile_mv_x_gy_creature_create_token_with_x_counters"),
        "exile_mv_x_gy_creature_create_token_with_x_counters",
    )
}

pub fn parse_permission_cast_source_once_graveyard_mv3_death_exile_life_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionCastSourceOnceGraveyardMv3DeathExileLifeV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_CAST_SOURCE_ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE_V1_KEYS,
        ("handler_id", "permission.cast.source-once-graveyard-mv3-death-exile-life.v1"),
        "permission.cast.source-once-graveyard-mv3-death-exile-life.v1",
    )
}

pub fn parse_continuous_characteristics_linked_card_type_protection_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsLinkedCardTypeProtectionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_LINKED_CARD_TYPE_PROTECTION_V1_KEYS,
        ("handler_id", "continuous.characteristics.linked_card_type_protection.v1"),
        "continuous.characteristics.linked_card_type_protection.v1",
    )
}

pub fn parse_replacement_zone_linked_protection_card_type_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneLinkedProtectionCardTypeV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_LINKED_PROTECTION_CARD_TYPE_V1_KEYS,
        ("handler_id", "replacement.zone.linked-protection-card-type.v1"),
        "replacement.zone.linked-protection-card-type.v1",
    )
}

// ---------------------------------------------------------------------------
// Unit Tests (10 focused tests covering all 40 specs + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_singleton_batch_01() {
        let node = json!({"op": "scepter_of_empires_scaled_burn", "player": "$controller", "version": 1});
        assert!(parse_scepter_of_empires_scaled_burn_spec(6, &node).is_ok(), "scepter_of_empires_scaled_burn should parse");
        let node = json!({"controller": "$controller", "etb_or_attack_distinct_powers_double_strike_v1": {"duration": "end_of_turn", "keyword": "Double Strike", "schema_version": 1}, "op": "etb_or_attack_distinct_powers_double_strike"});
        assert!(parse_etb_or_attack_distinct_powers_double_strike_spec(6, &node).is_ok(), "etb_or_attack_distinct_powers_double_strike should parse");
        let node = json!({"op": "silumgars_scorn_dragon_reveal_counter", "player": "$controller", "version": 1});
        assert!(parse_silumgars_scorn_dragon_reveal_counter_spec(6, &node).is_ok(), "silumgars_scorn_dragon_reveal_counter should parse");
        let node = json!({"op": "swamp_combat_discard_trigger", "player": "$controller", "version": 1});
        assert!(parse_swamp_combat_discard_trigger_spec(6, &node).is_ok(), "swamp_combat_discard_trigger should parse");
        let node = json!({"op": "soul_parry_prevent_damage_dealt", "player": "$controller"});
        assert!(parse_soul_parry_prevent_damage_dealt_spec(6, &node).is_ok(), "soul_parry_prevent_damage_dealt should parse");
    }

    #[test]
    fn parses_singleton_batch_02() {
        let node = json!({"op": "sector_block_this_turn"});
        assert!(parse_sector_block_this_turn_spec(6, &node).is_ok(), "sector_block_this_turn should parse");
        let node = json!({"card": "$target.0", "op": "sacrifice_if_present"});
        assert!(parse_sacrifice_if_present_spec(6, &node).is_ok(), "sacrifice_if_present should parse");
        let node = json!({"op": "starfall_damage_creature_and_enchantment_controller", "player": "$controller", "version": 1});
        assert!(parse_starfall_damage_creature_and_enchantment_controller_spec(6, &node).is_ok(), "starfall_damage_creature_and_enchantment_controller should parse");
        let node = json!({"op": "search_equipment_and_attach", "phase": "search", "schema_version": 1});
        assert!(parse_search_equipment_and_attach_spec(6, &node).is_ok(), "search_equipment_and_attach should parse");
        let node = json!({"count": 1, "op": "exile_random_graveyard_card_for_cast", "player": "$controller", "scope": "random_own_graveyard_exile_cast", "selection": {"maximum_mana_value": 3, "schema_version": 2, "subject": "instant or sorcery card", "subtype": null}});
        assert!(parse_exile_random_graveyard_card_for_cast_spec(6, &node).is_ok(), "exile_random_graveyard_card_for_cast should parse");
    }

    #[test]
    fn parses_singleton_batch_03() {
        let node = json!({"op": "strata_scythe_imprint_etb", "strata_scythe_version": 1});
        assert!(parse_strata_scythe_imprint_etb_spec(6, &node).is_ok(), "strata_scythe_imprint_etb should parse");
        let node = json!({"op": "mixed_target_owner_library_position", "schema_version": 1, "target": "$target.0"});
        assert!(parse_mixed_target_owner_library_position_spec(6, &node).is_ok(), "mixed_target_owner_library_position should parse");
        let node = json!({"op": "sudden_reclamation_mill_and_regrow", "player": "$controller", "version": 1});
        assert!(parse_sudden_reclamation_mill_and_regrow_spec(6, &node).is_ok(), "sudden_reclamation_mill_and_regrow should parse");
        let node = json!({"op": "sycorax_villainous_choice", "player": "$controller", "schema_version": 1});
        assert!(parse_sycorax_villainous_choice_spec(6, &node).is_ok(), "sycorax_villainous_choice should parse");
        let node = json!({"op": "optional_pay_x_search", "optional_pay_x_search": {"controller": "$controller", "destination": "battlefield", "subtype": "Equipment"}, "optional_pay_x_search_version": 1});
        assert!(parse_optional_pay_x_search_spec(6, &node).is_ok(), "optional_pay_x_search should parse");
    }

    #[test]
    fn parses_singleton_batch_04() {
        let node = json!({"minimum_total": 20, "op": "opponent_total_mana_exile_only_scan", "player": "$controller", "schema_version": 20, "scope": "opponents_total_mana_exile_only"});
        assert!(parse_opponent_total_mana_exile_only_scan_spec(6, &node).is_ok(), "opponent_total_mana_exile_only_scan should parse");
        let node = json!({"direction": "left", "op": "restrict_player_attacks_during_next_turn", "schema_version": 2});
        assert!(parse_restrict_player_attacks_during_next_turn_spec(6, &node).is_ok(), "restrict_player_attacks_during_next_turn should parse");
        let node = json!({"op": "suspend_nonland_from_hand", "player": "$controller"});
        assert!(parse_suspend_nonland_from_hand_spec(6, &node).is_ok(), "suspend_nonland_from_hand should parse");
        let node = json!({"op": "throne_of_empires_soldier_token_swarm", "player": "$controller", "version": 1});
        assert!(parse_throne_of_empires_soldier_token_swarm_spec(6, &node).is_ok(), "throne_of_empires_soldier_token_swarm should parse");
        let node = json!({"op": "resolve_stack_counter_name_scan", "schema_version": 1, "stack": "$target.0"});
        assert!(parse_resolve_stack_counter_name_scan_spec(6, &node).is_ok(), "resolve_stack_counter_name_scan should parse");
    }

    #[test]
    fn parses_singleton_batch_05() {
        let node = json!({"dynamic_punisher_sacrifice": {"affected_player": "$context.target", "controller": "$controller", "permanent_type": "creature"}, "dynamic_punisher_sacrifice_version": 1, "op": "dynamic_punisher_sacrifice"});
        assert!(parse_dynamic_punisher_sacrifice_spec(6, &node).is_ok(), "dynamic_punisher_sacrifice should parse");
        let node = json!({"op": "trench_gorger_etb_land_exile", "player": "$controller"});
        assert!(parse_trench_gorger_etb_land_exile_spec(6, &node).is_ok(), "trench_gorger_etb_land_exile should parse");
        let node = json!({"op": "postcombat_damaged_opponents_life_draw", "player": "$controller", "schema_version": 1});
        assert!(parse_postcombat_damaged_opponents_life_draw_spec(6, &node).is_ok(), "postcombat_damaged_opponents_life_draw should parse");
        let node = json!({"cards": "$targets", "op": "optional_elf_counter_untap_deathtouch", "player": "$controller", "schema_version": 1});
        assert!(parse_optional_elf_counter_untap_deathtouch_spec(6, &node).is_ok(), "optional_elf_counter_untap_deathtouch should parse");
        let node = json!({"op": "choose_hand_or_graveyard_spacecraft_entry", "player": "$controller"});
        assert!(parse_choose_hand_or_graveyard_spacecraft_entry_spec(6, &node).is_ok(), "choose_hand_or_graveyard_spacecraft_entry should parse");
    }

    #[test]
    fn parses_singleton_batch_06() {
        let node = json!({"op": "write_into_being_look_manifest_order", "player": "$controller", "version": 1});
        assert!(parse_write_into_being_look_manifest_order_spec(6, &node).is_ok(), "write_into_being_look_manifest_order should parse");
        let node = json!({"op": "sector_destroy_creatures"});
        assert!(parse_sector_destroy_creatures_spec(6, &node).is_ok(), "sector_destroy_creatures should parse");
        let node = json!({"op": "sector_put_plus_one"});
        assert!(parse_sector_put_plus_one_spec(6, &node).is_ok(), "sector_put_plus_one should parse");
        let node = json!({"op": "optional_creature_owner_draw_shuffle", "player": "$controller"});
        assert!(parse_optional_creature_owner_draw_shuffle_spec(6, &node).is_ok(), "optional_creature_owner_draw_shuffle should parse");
        let node = json!({"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.", "sacrifice_source": false, "spend_restriction": "colorless_spell_or_ability", "tap_source": true});
        assert!(parse_colorless_spell_or_ability_spec(6, &node).is_ok(), "colorless_spell_or_ability should parse");
    }

    #[test]
    fn parses_singleton_batch_07() {
        let node = json!({"amount": "differently_named_artifact_tokens", "op": "fixed_bolster", "player": "$controller"});
        assert!(parse_operation_bolster_amount_spec(6, &node).is_ok(), "Operation::Bolster::amount should parse");
        let node = json!({"card": "$source.zone_object", "entry_subtype_form_version": 1, "op": "apply_source_characteristics_until_end_of_turn"});
        assert!(parse_entry_subtype_form_version_spec(6, &node).is_ok(), "entry_subtype_form_version should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-ninjutsu-grant.v1", "modifier": {"add_ability_fragments": [{"kind": "granted_activated", "value": {"ability_id": "ability:granted:front:n2", "cost_text": "{2}{U}{B}", "effect_text": "Put this card onto the battlefield tapped and attacking the same player or permanent.", "fixed_mana_outputs": [], "grant_incarnation": null, "mana": {"B": 1, "GENERIC": 2, "U": 1}, "mana_ability": false, "schema_version": 9, "semantic_key": "ed1d21ba-ddfe-4f82-9e37-93f9e2c7ba33:ability:granted:front:n2", "sorcery_speed": false, "tap_source": false}}]}, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}, "schema_version": 1});
        assert!(parse_continuous_ability_hand_ninjutsu_grant_v1_spec(6, &node).is_ok(), "continuous.ability.hand-ninjutsu-grant.v1 should parse");
        let node = json!({"condition": {"recipient_scope": "chosen_player_or_controlled_permanent"}, "event": "damage", "handler_id": "replacement.damage.quantity.chosen-player.v3", "modification": {"additional": 0, "multiplier": 2}, "schema_version": 3});
        assert!(parse_replacement_damage_quantity_chosen_player_v3_spec(6, &node).is_ok(), "replacement.damage.quantity.chosen-player.v3 should parse");
        let node = json!({"event": "continuous", "grant": {"cost_source": "printed_mana_cost", "self_cant_be_beamed_up_for_grant": true, "timing": "controller_main_phase", "zone": "graveyard"}, "handler_id": "beam-me-up-graveyard-grant-v1", "schema_version": 1});
        assert!(parse_beam_me_up_graveyard_grant_v1_spec(6, &node).is_ok(), "beam-me-up-graveyard-grant-v1 should parse");
    }

    #[test]
    fn parses_singleton_batch_08() {
        let node = json!({"event": "cast.cost.modify", "handler_id": "cast.cost.linked-nonland-imprint-types.v1", "linked_nonland_imprint_pair": "ability-exile:f5ad74b596ba06ce94006b59", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"GENERIC": -2}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 1});
        assert!(parse_cast_cost_linked_nonland_imprint_types_v1_spec(6, &node).is_ok(), "cast.cost.linked-nonland-imprint-types.v1 should parse");
        let node = json!({"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "card": "$target.0", "controller": "$controller", "counter": "+1/+1", "op": "exile_mv_x_gy_creature_create_token_with_x_counters", "schema_version": 1, "source": "$source", "token": {"characteristics": {"colors": ["U", "G"], "literal_token_name_version": 1, "power": "0", "toughness": "0", "type_line": "Token Creature — Fractal"}, "controller": "$controller", "name": "Fractal Token", "op": "create_token", "quantity": 1}, "token_mechanics": ["cr-111-tokens"]});
        assert!(parse_exile_mv_x_gy_creature_create_token_with_x_counters_spec(6, &node).is_ok(), "exile_mv_x_gy_creature_create_token_with_x_counters should parse");
        let node = json!({"event": "cast.cost", "grant": {"allow_land_play": true, "origins": ["graveyard"], "predicates_any": [{"colorless": null, "colors_all": [], "colors_any": [], "colors_none": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "mana_value_max": 3, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"], "zones": ["graveyard"]}], "schema_version": 10, "source_scope": "once_graveyard_mv3_death_exile_life", "without_mana_cost": false}, "handler_id": "permission.cast.source-once-graveyard-mv3-death-exile-life.v1", "requires_complete_card_program": true, "schema_version": 1});
        assert!(parse_permission_cast_source_once_graveyard_mv3_death_exile_life_v1_spec(6, &node).is_ok(), "permission.cast.source-once-graveyard-mv3-death-exile-life.v1 should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked_card_type_protection.v1", "schema_version": 1});
        assert!(parse_continuous_characteristics_linked_card_type_protection_v1_spec(6, &node).is_ok(), "continuous.characteristics.linked_card_type_protection.v1 should parse");
        let node = json!({"event": "zone.change", "handler_id": "replacement.zone.linked-protection-card-type.v1", "schema_version": 1});
        assert!(parse_replacement_zone_linked_protection_card_type_v1_spec(6, &node).is_ok(), "replacement.zone.linked-protection-card-type.v1 should parse");
    }

    #[test]
    fn rejects_pre_v6_schema_version_for_all_40_specs() {
        assert!(parse_scepter_of_empires_scaled_burn_spec(5, &json!({"op": "scepter_of_empires_scaled_burn", "player": "$controller", "version": 1})).is_err());
        assert!(parse_etb_or_attack_distinct_powers_double_strike_spec(5, &json!({"controller": "$controller", "etb_or_attack_distinct_powers_double_strike_v1": {"duration": "end_of_turn", "keyword": "Double Strike", "schema_version": 1}, "op": "etb_or_attack_distinct_powers_double_strike"})).is_err());
        assert!(parse_silumgars_scorn_dragon_reveal_counter_spec(5, &json!({"op": "silumgars_scorn_dragon_reveal_counter", "player": "$controller", "version": 1})).is_err());
        assert!(parse_swamp_combat_discard_trigger_spec(5, &json!({"op": "swamp_combat_discard_trigger", "player": "$controller", "version": 1})).is_err());
        assert!(parse_soul_parry_prevent_damage_dealt_spec(5, &json!({"op": "soul_parry_prevent_damage_dealt", "player": "$controller"})).is_err());
        assert!(parse_sector_block_this_turn_spec(5, &json!({"op": "sector_block_this_turn"})).is_err());
        assert!(parse_sacrifice_if_present_spec(5, &json!({"card": "$target.0", "op": "sacrifice_if_present"})).is_err());
        assert!(parse_starfall_damage_creature_and_enchantment_controller_spec(5, &json!({"op": "starfall_damage_creature_and_enchantment_controller", "player": "$controller", "version": 1})).is_err());
        assert!(parse_search_equipment_and_attach_spec(5, &json!({"op": "search_equipment_and_attach", "phase": "search", "schema_version": 1})).is_err());
        assert!(parse_exile_random_graveyard_card_for_cast_spec(5, &json!({"count": 1, "op": "exile_random_graveyard_card_for_cast", "player": "$controller", "scope": "random_own_graveyard_exile_cast", "selection": {"maximum_mana_value": 3, "schema_version": 2, "subject": "instant or sorcery card", "subtype": null}})).is_err());
        assert!(parse_strata_scythe_imprint_etb_spec(5, &json!({"op": "strata_scythe_imprint_etb", "strata_scythe_version": 1})).is_err());
        assert!(parse_mixed_target_owner_library_position_spec(5, &json!({"op": "mixed_target_owner_library_position", "schema_version": 1, "target": "$target.0"})).is_err());
        assert!(parse_sudden_reclamation_mill_and_regrow_spec(5, &json!({"op": "sudden_reclamation_mill_and_regrow", "player": "$controller", "version": 1})).is_err());
        assert!(parse_sycorax_villainous_choice_spec(5, &json!({"op": "sycorax_villainous_choice", "player": "$controller", "schema_version": 1})).is_err());
        assert!(parse_optional_pay_x_search_spec(5, &json!({"op": "optional_pay_x_search", "optional_pay_x_search": {"controller": "$controller", "destination": "battlefield", "subtype": "Equipment"}, "optional_pay_x_search_version": 1})).is_err());
        assert!(parse_opponent_total_mana_exile_only_scan_spec(5, &json!({"minimum_total": 20, "op": "opponent_total_mana_exile_only_scan", "player": "$controller", "schema_version": 20, "scope": "opponents_total_mana_exile_only"})).is_err());
        assert!(parse_restrict_player_attacks_during_next_turn_spec(5, &json!({"direction": "left", "op": "restrict_player_attacks_during_next_turn", "schema_version": 2})).is_err());
        assert!(parse_suspend_nonland_from_hand_spec(5, &json!({"op": "suspend_nonland_from_hand", "player": "$controller"})).is_err());
        assert!(parse_throne_of_empires_soldier_token_swarm_spec(5, &json!({"op": "throne_of_empires_soldier_token_swarm", "player": "$controller", "version": 1})).is_err());
        assert!(parse_resolve_stack_counter_name_scan_spec(5, &json!({"op": "resolve_stack_counter_name_scan", "schema_version": 1, "stack": "$target.0"})).is_err());
        assert!(parse_dynamic_punisher_sacrifice_spec(5, &json!({"dynamic_punisher_sacrifice": {"affected_player": "$context.target", "controller": "$controller", "permanent_type": "creature"}, "dynamic_punisher_sacrifice_version": 1, "op": "dynamic_punisher_sacrifice"})).is_err());
        assert!(parse_trench_gorger_etb_land_exile_spec(5, &json!({"op": "trench_gorger_etb_land_exile", "player": "$controller"})).is_err());
        assert!(parse_postcombat_damaged_opponents_life_draw_spec(5, &json!({"op": "postcombat_damaged_opponents_life_draw", "player": "$controller", "schema_version": 1})).is_err());
        assert!(parse_optional_elf_counter_untap_deathtouch_spec(5, &json!({"cards": "$targets", "op": "optional_elf_counter_untap_deathtouch", "player": "$controller", "schema_version": 1})).is_err());
        assert!(parse_choose_hand_or_graveyard_spacecraft_entry_spec(5, &json!({"op": "choose_hand_or_graveyard_spacecraft_entry", "player": "$controller"})).is_err());
        assert!(parse_write_into_being_look_manifest_order_spec(5, &json!({"op": "write_into_being_look_manifest_order", "player": "$controller", "version": 1})).is_err());
        assert!(parse_sector_destroy_creatures_spec(5, &json!({"op": "sector_destroy_creatures"})).is_err());
        assert!(parse_sector_put_plus_one_spec(5, &json!({"op": "sector_put_plus_one"})).is_err());
        assert!(parse_optional_creature_owner_draw_shuffle_spec(5, &json!({"op": "optional_creature_owner_draw_shuffle", "player": "$controller"})).is_err());
        assert!(parse_colorless_spell_or_ability_spec(5, &json!({"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.", "sacrifice_source": false, "spend_restriction": "colorless_spell_or_ability", "tap_source": true})).is_err());
        assert!(parse_operation_bolster_amount_spec(5, &json!({"amount": "differently_named_artifact_tokens", "op": "fixed_bolster", "player": "$controller"})).is_err());
        assert!(parse_entry_subtype_form_version_spec(5, &json!({"card": "$source.zone_object", "entry_subtype_form_version": 1, "op": "apply_source_characteristics_until_end_of_turn"})).is_err());
        assert!(parse_continuous_ability_hand_ninjutsu_grant_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-ninjutsu-grant.v1", "modifier": {"add_ability_fragments": [{"kind": "granted_activated", "value": {"ability_id": "ability:granted:front:n2", "cost_text": "{2}{U}{B}", "effect_text": "Put this card onto the battlefield tapped and attacking the same player or permanent.", "fixed_mana_outputs": [], "grant_incarnation": null, "mana": {"B": 1, "GENERIC": 2, "U": 1}, "mana_ability": false, "schema_version": 9, "semantic_key": "ed1d21ba-ddfe-4f82-9e37-93f9e2c7ba33:ability:granted:front:n2", "sorcery_speed": false, "tap_source": false}}]}, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}, "schema_version": 1})).is_err());
        assert!(parse_replacement_damage_quantity_chosen_player_v3_spec(5, &json!({"condition": {"recipient_scope": "chosen_player_or_controlled_permanent"}, "event": "damage", "handler_id": "replacement.damage.quantity.chosen-player.v3", "modification": {"additional": 0, "multiplier": 2}, "schema_version": 3})).is_err());
        assert!(parse_beam_me_up_graveyard_grant_v1_spec(5, &json!({"event": "continuous", "grant": {"cost_source": "printed_mana_cost", "self_cant_be_beamed_up_for_grant": true, "timing": "controller_main_phase", "zone": "graveyard"}, "handler_id": "beam-me-up-graveyard-grant-v1", "schema_version": 1})).is_err());
        assert!(parse_cast_cost_linked_nonland_imprint_types_v1_spec(5, &json!({"event": "cast.cost.modify", "handler_id": "cast.cost.linked-nonland-imprint-types.v1", "linked_nonland_imprint_pair": "ability-exile:f5ad74b596ba06ce94006b59", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"GENERIC": -2}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 1})).is_err());
        assert!(parse_exile_mv_x_gy_creature_create_token_with_x_counters_spec(5, &json!({"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "card": "$target.0", "controller": "$controller", "counter": "+1/+1", "op": "exile_mv_x_gy_creature_create_token_with_x_counters", "schema_version": 1, "source": "$source", "token": {"characteristics": {"colors": ["U", "G"], "literal_token_name_version": 1, "power": "0", "toughness": "0", "type_line": "Token Creature — Fractal"}, "controller": "$controller", "name": "Fractal Token", "op": "create_token", "quantity": 1}, "token_mechanics": ["cr-111-tokens"]})).is_err());
        assert!(parse_permission_cast_source_once_graveyard_mv3_death_exile_life_v1_spec(5, &json!({"event": "cast.cost", "grant": {"allow_land_play": true, "origins": ["graveyard"], "predicates_any": [{"colorless": null, "colors_all": [], "colors_any": [], "colors_none": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "mana_value_max": 3, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"], "zones": ["graveyard"]}], "schema_version": 10, "source_scope": "once_graveyard_mv3_death_exile_life", "without_mana_cost": false}, "handler_id": "permission.cast.source-once-graveyard-mv3-death-exile-life.v1", "requires_complete_card_program": true, "schema_version": 1})).is_err());
        assert!(parse_continuous_characteristics_linked_card_type_protection_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked_card_type_protection.v1", "schema_version": 1})).is_err());
        assert!(parse_replacement_zone_linked_protection_card_type_v1_spec(5, &json!({"event": "zone.change", "handler_id": "replacement.zone.linked-protection-card-type.v1", "schema_version": 1})).is_err());
    }

    #[test]
    fn rejects_unknown_keys_for_all_40_specs() {
        assert!(parse_scepter_of_empires_scaled_burn_spec(6, &json!({"op": "scepter_of_empires_scaled_burn", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_etb_or_attack_distinct_powers_double_strike_spec(6, &json!({"controller": "$controller", "etb_or_attack_distinct_powers_double_strike_v1": {"duration": "end_of_turn", "keyword": "Double Strike", "schema_version": 1}, "op": "etb_or_attack_distinct_powers_double_strike", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_silumgars_scorn_dragon_reveal_counter_spec(6, &json!({"op": "silumgars_scorn_dragon_reveal_counter", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_swamp_combat_discard_trigger_spec(6, &json!({"op": "swamp_combat_discard_trigger", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_soul_parry_prevent_damage_dealt_spec(6, &json!({"op": "soul_parry_prevent_damage_dealt", "player": "$controller", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_sector_block_this_turn_spec(6, &json!({"op": "sector_block_this_turn", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_sacrifice_if_present_spec(6, &json!({"card": "$target.0", "op": "sacrifice_if_present", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_starfall_damage_creature_and_enchantment_controller_spec(6, &json!({"op": "starfall_damage_creature_and_enchantment_controller", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_search_equipment_and_attach_spec(6, &json!({"op": "search_equipment_and_attach", "phase": "search", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_exile_random_graveyard_card_for_cast_spec(6, &json!({"count": 1, "op": "exile_random_graveyard_card_for_cast", "player": "$controller", "scope": "random_own_graveyard_exile_cast", "selection": {"maximum_mana_value": 3, "schema_version": 2, "subject": "instant or sorcery card", "subtype": null}, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_strata_scythe_imprint_etb_spec(6, &json!({"op": "strata_scythe_imprint_etb", "strata_scythe_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_mixed_target_owner_library_position_spec(6, &json!({"op": "mixed_target_owner_library_position", "schema_version": 1, "target": "$target.0", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_sudden_reclamation_mill_and_regrow_spec(6, &json!({"op": "sudden_reclamation_mill_and_regrow", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_sycorax_villainous_choice_spec(6, &json!({"op": "sycorax_villainous_choice", "player": "$controller", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_optional_pay_x_search_spec(6, &json!({"op": "optional_pay_x_search", "optional_pay_x_search": {"controller": "$controller", "destination": "battlefield", "subtype": "Equipment"}, "optional_pay_x_search_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_opponent_total_mana_exile_only_scan_spec(6, &json!({"minimum_total": 20, "op": "opponent_total_mana_exile_only_scan", "player": "$controller", "schema_version": 20, "scope": "opponents_total_mana_exile_only", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_restrict_player_attacks_during_next_turn_spec(6, &json!({"direction": "left", "op": "restrict_player_attacks_during_next_turn", "schema_version": 2, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_suspend_nonland_from_hand_spec(6, &json!({"op": "suspend_nonland_from_hand", "player": "$controller", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_throne_of_empires_soldier_token_swarm_spec(6, &json!({"op": "throne_of_empires_soldier_token_swarm", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_resolve_stack_counter_name_scan_spec(6, &json!({"op": "resolve_stack_counter_name_scan", "schema_version": 1, "stack": "$target.0", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_dynamic_punisher_sacrifice_spec(6, &json!({"dynamic_punisher_sacrifice": {"affected_player": "$context.target", "controller": "$controller", "permanent_type": "creature"}, "dynamic_punisher_sacrifice_version": 1, "op": "dynamic_punisher_sacrifice", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_trench_gorger_etb_land_exile_spec(6, &json!({"op": "trench_gorger_etb_land_exile", "player": "$controller", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_postcombat_damaged_opponents_life_draw_spec(6, &json!({"op": "postcombat_damaged_opponents_life_draw", "player": "$controller", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_optional_elf_counter_untap_deathtouch_spec(6, &json!({"cards": "$targets", "op": "optional_elf_counter_untap_deathtouch", "player": "$controller", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_choose_hand_or_graveyard_spacecraft_entry_spec(6, &json!({"op": "choose_hand_or_graveyard_spacecraft_entry", "player": "$controller", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_write_into_being_look_manifest_order_spec(6, &json!({"op": "write_into_being_look_manifest_order", "player": "$controller", "version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_sector_destroy_creatures_spec(6, &json!({"op": "sector_destroy_creatures", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_sector_put_plus_one_spec(6, &json!({"op": "sector_put_plus_one", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_optional_creature_owner_draw_shuffle_spec(6, &json!({"op": "optional_creature_owner_draw_shuffle", "player": "$controller", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_colorless_spell_or_ability_spec(6, &json!({"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.", "sacrifice_source": false, "spend_restriction": "colorless_spell_or_ability", "tap_source": true, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_operation_bolster_amount_spec(6, &json!({"amount": "differently_named_artifact_tokens", "op": "fixed_bolster", "player": "$controller", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_entry_subtype_form_version_spec(6, &json!({"card": "$source.zone_object", "entry_subtype_form_version": 1, "op": "apply_source_characteristics_until_end_of_turn", "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_continuous_ability_hand_ninjutsu_grant_v1_spec(6, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-ninjutsu-grant.v1", "modifier": {"add_ability_fragments": [{"kind": "granted_activated", "value": {"ability_id": "ability:granted:front:n2", "cost_text": "{2}{U}{B}", "effect_text": "Put this card onto the battlefield tapped and attacking the same player or permanent.", "fixed_mana_outputs": [], "grant_incarnation": null, "mana": {"B": 1, "GENERIC": 2, "U": 1}, "mana_ability": false, "schema_version": 9, "semantic_key": "ed1d21ba-ddfe-4f82-9e37-93f9e2c7ba33:ability:granted:front:n2", "sorcery_speed": false, "tap_source": false}}]}, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}, "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_replacement_damage_quantity_chosen_player_v3_spec(6, &json!({"condition": {"recipient_scope": "chosen_player_or_controlled_permanent"}, "event": "damage", "handler_id": "replacement.damage.quantity.chosen-player.v3", "modification": {"additional": 0, "multiplier": 2}, "schema_version": 3, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_beam_me_up_graveyard_grant_v1_spec(6, &json!({"event": "continuous", "grant": {"cost_source": "printed_mana_cost", "self_cant_be_beamed_up_for_grant": true, "timing": "controller_main_phase", "zone": "graveyard"}, "handler_id": "beam-me-up-graveyard-grant-v1", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_cast_cost_linked_nonland_imprint_types_v1_spec(6, &json!({"event": "cast.cost.modify", "handler_id": "cast.cost.linked-nonland-imprint-types.v1", "linked_nonland_imprint_pair": "ability-exile:f5ad74b596ba06ce94006b59", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"GENERIC": -2}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_exile_mv_x_gy_creature_create_token_with_x_counters_spec(6, &json!({"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "card": "$target.0", "controller": "$controller", "counter": "+1/+1", "op": "exile_mv_x_gy_creature_create_token_with_x_counters", "schema_version": 1, "source": "$source", "token": {"characteristics": {"colors": ["U", "G"], "literal_token_name_version": 1, "power": "0", "toughness": "0", "type_line": "Token Creature — Fractal"}, "controller": "$controller", "name": "Fractal Token", "op": "create_token", "quantity": 1}, "token_mechanics": ["cr-111-tokens"], "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_permission_cast_source_once_graveyard_mv3_death_exile_life_v1_spec(6, &json!({"event": "cast.cost", "grant": {"allow_land_play": true, "origins": ["graveyard"], "predicates_any": [{"colorless": null, "colors_all": [], "colors_any": [], "colors_none": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "mana_value_max": 3, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"], "zones": ["graveyard"]}], "schema_version": 10, "source_scope": "once_graveyard_mv3_death_exile_life", "without_mana_cost": false}, "handler_id": "permission.cast.source-once-graveyard-mv3-death-exile-life.v1", "requires_complete_card_program": true, "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_continuous_characteristics_linked_card_type_protection_v1_spec(6, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked_card_type_protection.v1", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
        assert!(parse_replacement_zone_linked_protection_card_type_v1_spec(6, &json!({"event": "zone.change", "handler_id": "replacement.zone.linked-protection-card-type.v1", "schema_version": 1, "__unexpected_w8s_field__": true})).is_err());
    }
}
