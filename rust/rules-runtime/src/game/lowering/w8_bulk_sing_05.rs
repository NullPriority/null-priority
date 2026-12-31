//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` effect instruction opcode families (non-`p2_`) whose
//! `oracle_id` starts with hex `8` or `9` (12 strict 1-card singletons plus
//! 33 lowest-frequency uncovered non-`p2_` backfill families, max global card
//! frequency 17), mined from `np_project_v6_wave7_final/results.jsonl`
//! (skipping all opcodes already referenced in sibling `w8_*.rs` modules and
//! `w8_reports/*.json`), joined against `corpus_enriched_jsonl` (45/45 cards
//! matched; see `w8_reports/w8t_05_bulk_sing_05.json`).
//!
//! Covered singleton opcode families (45 total blocked_native findings across
//! 45 unique cards):
//!  1. `place_optional_source_name_sticker` (`PlaceOptionalSourceNameStickerSpec`) — _____ Goblin (88222fd2)
//!  2. `grant_controller_no_maximum_hand_size` (`GrantControllerNoMaximumHandSizeSpec`) — Ancient Silver Dragon (939556c8)
//!  3. `active_opponent_free_cast_copy_or_draw` (`ActiveOpponentFreeCastCopyOrDrawSpec`) — Cmdr. Troi, Outgoing Empath (9a52cb6b)
//!  4. `coral_fighters_unblocked_top_library_peek` (`CoralFightersUnblockedTopLibraryPeekSpec`) — Coral Fighters (8a397a64)
//!  5. `corpseweft_exile_graveyard_zombie_horror` (`CorpseweftExileGraveyardZombieHorrorSpec`) — Corpseweft (9ffb5615)
//!  6. `spend_linked_exile_to_graveyard_token` (`SpendLinkedExileToGraveyardTokenSpec`) — Currency Converter (981298e6)
//!  7. `dragonscale_general_end_step_bolster` (`DragonscaleGeneralEndStepBolsterSpec`) — Dragonscale General (9fc6e1db)
//!  8. `emrakuls_evangel_mass_sacrifice_tokens` (`EmrakulsEvangelMassSacrificeTokensSpec`) — Emrakul's Evangel (99eb572b)
//!  9. `offer_one_concealed_linked_spell` (`OfferOneConcealedLinkedSpellSpec`) — Scarlet Witch, Chaotic Avenger (8c72d54e)
//!  10. `monarch_damage_creatures_tap_stun` (`MonarchDamageCreaturesTapStunSpec`) — Tamiyo, Upriser Crowned (8e0f2e26)
//!  11. `draw_declared_dragon_attack_count` (`DrawDeclaredDragonAttackCountSpec`) — The Ur-Dragon (87b22b09)
//!  12. `variable_kicker_etb_tokens` (`VariableKickerEtbTokensSpec`) — Verdeloth the Ancient (8222321f)
//!  13. `exile_public_graveyard_card_branch` (`ExilePublicGraveyardCardBranchSpec`) — Cling to Dust (9c44e556)
//!  14. `opponent_land_prefix_to_graveyard` (`OpponentLandPrefixToGraveyardSpec`) — Consuming Aberration (9b55fb72)
//!  15. `slaughter_the_strong_keep_power` (`SlaughterTheStrongKeepPowerSpec`) — Destined Confrontation (9703140f)
//!  16. `draw_with_actions` (`DrawWithActionsSpec`) — Fa'adiyah Seer (8ba2f559)
//!  17. `remove_ability_fragment` (`RemoveAbilityFragmentSpec`) — Glittering Lynx (890ffe31)
//!  18. `place_departure_counters` (`PlaceDepartureCountersSpec`) — Resourceful Defense (83e78565)
//!  19. `offer_source_counter_distribution` (`OfferSourceCounterDistributionSpec`) — Scrounging Bandar (8e1eff5a)
//!  20. `etb_mill_return_type_or_counter` (`EtbMillReturnTypeOrCounterSpec`) — Blanchwood Prowler (8d1a367a)
//!  21. `fixed_hand_putback` (`FixedHandPutbackSpec`) — Dream Cache (81338d64)
//!  22. `add_subtype` (`AddSubtypeSpec`) — Jenova, Ancient Calamity (9370f6bf)
//!  23. `offer_optional_whole_hand_redraw` (`OfferOptionalWholeHandRedrawSpec`) — Ruin Grinder (8d0445ef)
//!  24. `grant_cast_cascade` (`GrantCastCascadeSpec`) — Smoldering Stagecoach (83f87884)
//!  25. `restore_owner_control` (`RestoreOwnerControlSpec`) — Trostani Discordant (9a2fdc0e)
//!  26. `choose_control_recipient` (`ChooseControlRecipientSpec`) — Wishclaw Talisman (81c70ae7)
//!  27. `create_distributed_tokens` (`CreateDistributedTokensSpec`) — Death by Dragons (88e912e3)
//!  28. `recruit` (`RecruitSpec`) — Esgaroth Garrison (84597236)
//!  29. `public_planar_vote` (`PublicPlanarVoteSpec`) — Path of the Animist (85ccae95)
//!  30. `hideaway_linked_play` (`HideawayLinkedPlaySpec`) — Cemetery Tampering (9babcd0a)
//!  31. `sacrifice_source_if_event_counter_threshold` (`SacrificeSourceIfEventCounterThresholdSpec`) — Decree of Silence (920684d0)
//!  32. `reveal_controller_library_top_for_placement` (`RevealControllerLibraryTopForPlacementSpec`) — Zoologist (878e4e3b)
//!  33. `exile_public_graveyard_card_for_token` (`ExilePublicGraveyardCardForTokenSpec`) — General's Enforcer (8e953251)
//!  34. `become_monarch` (`BecomeMonarchSpec`) — M'Baku, Jabari Chieftain (9e4656ba)
//!  35. `shuffle_controller_library` (`ShuffleControllerLibrarySpec`) — Soldier of Fortune (8b2367b3)
//!  36. `all_player_turn_rule` (`AllPlayerTurnRuleSpec`) — The Needs of the Many (984e0426)
//!  37. `search_named_library_or_graveyard` (`SearchNamedLibraryOrGraveyardSpec`) — Basri's Aegis (9825dab8)
//!  38. `grant_next_spell_cost_reduction` (`GrantNextSpellCostReductionSpec`) — World War Hulk (8c4da760)
//!  39. `reveal_each_library_top` (`RevealEachLibraryTopSpec`) — Selvala's Enforcer (8ee2dd43)
//!  40. `prohibit_casting_until_end_of_turn` (`ProhibitCastingUntilEndOfTurnSpec`) — Single Combat (822ef47e)
//!  41. `choose_mana` (`ChooseManaSpec`) — Burnt Offering (86eb30a0)
//!  42. `untap_targets` (`UntapTargetsSpec`) — The Moment (8a5259cc)
//!  43. `exile_permanent_targets` (`ExilePermanentTargetsSpec`) — Amphin Mutineer (8910f79a)
//!  44. `extra_turn` (`ExtraTurnSpec`) — Beacon of Tomorrows (85909caa)
//!  45. `win_game` (`WinGameSpec`) — Helix Pinnacle (9ddc5a06)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_05;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to its corresponding
//!    `super::w8_bulk_sing_05::parse_<opcode>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_05_SCHEMA_VERSION: u16 = 6;

const K01_PLACE_OPTIONAL_SOURCE_NAME_STICK_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K02_GRANT_CONTROLLER_NO_MAXIMUM_HAND_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K03_ACTIVE_OPPONENT_FREE_CAST_COPY_O_EXACT_KEYS: &[&str] = &["op"];
const K04_CORAL_FIGHTERS_UNBLOCKED_TOP_LIB_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K05_CORPSEWEFT_EXILE_GRAVEYARD_ZOMBI_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K06_SPEND_LINKED_EXILE_TO_GRAVEYARD__EXACT_KEYS: &[&str] = &["binding_id", "op", "player", "schema_version"];
const K07_DRAGONSCALE_GENERAL_END_STEP_BOL_EXACT_KEYS: &[&str] = &["op", "player"];
const K08_EMRAKULS_EVANGEL_MASS_SACRIFICE__EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K09_OFFER_ONE_CONCEALED_LINKED_SPELL_EXACT_KEYS: &[&str] = &["ability_pair", "op", "payment", "player", "schema_version", "subtype_or_noncreature"];
const K10_MONARCH_DAMAGE_CREATURES_TAP_STU_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K11_DRAW_DECLARED_DRAGON_ATTACK_COUN_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K12_VARIABLE_KICKER_ETB_TOKENS_EXACT_KEYS: &[&str] = &["op", "variable_kicker_effect", "variable_kicker_effects_version"];
const S_0000_VARIABLE_KICKER_EFFECT_KEYS: &[&str] = &["colors", "kind", "power", "subtypes", "toughness", "types"];
const K13_EXILE_PUBLIC_GRAVEYARD_CARD_BRAN_EXACT_KEYS: &[&str] = &["card", "op", "result"];
const S_0000_RESULT_KEYS: &[&str] = &["recipe", "schema_version"];
const K14_OPPONENT_LAND_PREFIX_TO_GRAVEYAR_EXACT_KEYS: &[&str] = &["controller", "op", "schema_version"];
const K15_SLAUGHTER_THE_STRONG_KEEP_POWER_EXACT_KEYS: &[&str] = &["op", "player", "power_limit", "schema_version"];
const K16_DRAW_WITH_ACTIONS_EXACT_KEYS: &[&str] = &["count", "op", "player", "post_draw_actions", "private"];
const K17_REMOVE_ABILITY_FRAGMENT_EXACT_KEYS: &[&str] = &["card", "fragment", "op"];
const S_0000_VALUE_KEYS: &[&str] = &["schema_version", "semantic_key"];
const S_0001_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const K18_PLACE_DEPARTURE_COUNTERS_EXACT_KEYS: &[&str] = &["card", "counters", "op", "player"];
const K19_OFFER_SOURCE_COUNTER_DISTRIBUTIO_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "target"];
const K20_ETB_MILL_RETURN_TYPE_OR_COUNTER_EXACT_KEYS: &[&str] = &["etb_mill_return_type_or_counter", "etb_mill_return_type_or_counter_version", "op"];
const S_0000_ETB_MILL_RETURN_TYPE_OR__KEYS: &[&str] = &["card_type", "controller", "counter_amount", "counter_name", "mill_count", "selected_destination"];
const K21_FIXED_HAND_PUTBACK_EXACT_KEYS: &[&str] = &["op", "player", "putback"];
const S_0000_PUTBACK_KEYS: &[&str] = &["count", "placement", "schema_version"];
const K22_ADD_SUBTYPE_EXACT_KEYS: &[&str] = &["card", "op", "schema_version", "source_power_optional_subtype_version", "subtype"];
const K23_OFFER_OPTIONAL_WHOLE_HAND_REDRAW_EXACT_KEYS: &[&str] = &["actor", "count", "op", "schema_version"];
const K24_GRANT_CAST_CASCADE_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "scopes"];
const K25_RESTORE_OWNER_CONTROL_EXACT_KEYS: &[&str] = &["op", "schema_version", "scope", "source"];
const K26_CHOOSE_CONTROL_RECIPIENT_EXACT_KEYS: &[&str] = &["card", "op", "opponent_only", "player", "schema_version"];
const K27_CREATE_DISTRIBUTED_TOKENS_EXACT_KEYS: &[&str] = &["controller", "op", "scope", "target", "token"];
const S_0000_CHARACTERISTICS_KEYS: &[&str] = &["colors", "keywords", "literal_token_name_version", "power", "toughness", "type_line"];
const S_0001_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K28_RECRUIT_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K29_PUBLIC_PLANAR_VOTE_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K30_HIDEAWAY_LINKED_PLAY_EXACT_KEYS: &[&str] = &["minimum_graveyard_cards", "op", "player", "schema_version"];
const K31_SACRIFICE_SOURCE_IF_EVENT_COUNTE_EXACT_KEYS: &[&str] = &["counter", "minimum", "observed", "op", "player", "schema_version", "source"];
const K32_REVEAL_CONTROLLER_LIBRARY_TOP_FO_EXACT_KEYS: &[&str] = &["entry_optional", "fallback", "op", "player", "required_type", "schema_version"];
const K33_EXILE_PUBLIC_GRAVEYARD_CARD_FOR__EXACT_KEYS: &[&str] = &["card", "op", "result"];
const S_0000_CHARACTERISTICS_KEYS_41: &[&str] = &["colors", "literal_token_name_version", "power", "toughness", "type_line"];
const S_0001_TOKEN_EFFECT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const S_0002_RESULT_KEYS: &[&str] = &["predicate", "schema_version", "token_effect"];
const K34_BECOME_MONARCH_EXACT_KEYS: &[&str] = &["op", "player"];
const K35_SHUFFLE_CONTROLLER_LIBRARY_EXACT_KEYS: &[&str] = &["op", "player", "target_library_shuffle_version"];
const K36_ALL_PLAYER_TURN_RULE_EXACT_KEYS: &[&str] = &["op", "player", "rule", "schema_version", "source"];
const K37_SEARCH_NAMED_LIBRARY_OR_GRAVEYAR_EXACT_KEYS: &[&str] = &["op", "player", "search"];
const S_0000_SEARCH_KEYS: &[&str] = &["name", "optional", "schema_version"];
const K38_GRANT_NEXT_SPELL_COST_REDUCTION_EXACT_KEYS: &[&str] = &["amount", "op", "schema_version", "spell_query"];
const S_0000_SPELL_QUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K39_REVEAL_EACH_LIBRARY_TOP_EXACT_KEYS: &[&str] = &["followup", "op"];
const S_0000_FOLLOWUP_KEYS: &[&str] = &["instructions", "schema_version"];
const K40_PROHIBIT_CASTING_UNTIL_END_OF_TU_EXACT_KEYS: &[&str] = &["actor", "op", "player", "restriction"];
const S_0000_RESTRICTION_KEYS: &[&str] = &["player_scope", "schema_version", "spell_kind"];
const K41_CHOOSE_MANA_EXACT_KEYS: &[&str] = &["amount", "colors", "op", "player", "schema_version", "selection", "source"];
const S_0000_AMOUNT_KEYS: &[&str] = &["binding_id", "characteristic", "coefficient", "history_fact", "kind", "origin", "schema_version"];
const K42_UNTAP_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K43_EXILE_PERMANENT_TARGETS_EXACT_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const S_0000_CHARACTERISTICS_KEYS_59: &[&str] = &["colors", "literal_token_name_version", "power", "toughness", "type_line"];
const S_0001_TOKEN_KEYS_60: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const S_0002_FOLLOWUP_KEYS: &[&str] = &["schema_version", "token"];
const K44_EXTRA_TURN_EXACT_KEYS: &[&str] = &["op", "player", "source"];
const K45_WIN_GAME_EXACT_KEYS: &[&str] = &["op", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_05_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires schema_version >= {MIN_W8_BULK_SING_05_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_non_empty_str(value: &str, field: &str, op: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "`{op}` field `{field}` must be a non-empty string"
        )));
    }
    Ok(())
}

fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    match map.get("op").and_then(Value::as_str) {
        Some(actual) if actual == expected_op => Ok(()),
        other => Err(LoweringError::native(format!(
            "expected opcode `{expected_op}`, got {other:?}"
        ))),
    }
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(value: &Value, op: &str) -> LoweringResult<T> {
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` payload: {err}")))
}

// ---------------------------------------------------------------------------
// 1. place_optional_source_name_sticker
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceOptionalSourceNameStickerSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_place_optional_source_name_sticker_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceOptionalSourceNameStickerSpec> {
    const OP: &str = "place_optional_source_name_sticker";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K01_PLACE_OPTIONAL_SOURCE_NAME_STICK_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K01_PLACE_OPTIONAL_SOURCE_NAME_STICK_EXACT_KEYS:?}")));
    }
    let spec: PlaceOptionalSourceNameStickerSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. grant_controller_no_maximum_hand_size
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantControllerNoMaximumHandSizeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_grant_controller_no_maximum_hand_size_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantControllerNoMaximumHandSizeSpec> {
    const OP: &str = "grant_controller_no_maximum_hand_size";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K02_GRANT_CONTROLLER_NO_MAXIMUM_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K02_GRANT_CONTROLLER_NO_MAXIMUM_HAND_EXACT_KEYS:?}")));
    }
    let spec: GrantControllerNoMaximumHandSizeSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. active_opponent_free_cast_copy_or_draw
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActiveOpponentFreeCastCopyOrDrawSpec {
    pub op: String,
}

pub fn parse_active_opponent_free_cast_copy_or_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActiveOpponentFreeCastCopyOrDrawSpec> {
    const OP: &str = "active_opponent_free_cast_copy_or_draw";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K03_ACTIVE_OPPONENT_FREE_CAST_COPY_O_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K03_ACTIVE_OPPONENT_FREE_CAST_COPY_O_EXACT_KEYS:?}")));
    }
    let spec: ActiveOpponentFreeCastCopyOrDrawSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. coral_fighters_unblocked_top_library_peek
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CoralFightersUnblockedTopLibraryPeekSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_coral_fighters_unblocked_top_library_peek_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CoralFightersUnblockedTopLibraryPeekSpec> {
    const OP: &str = "coral_fighters_unblocked_top_library_peek";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K04_CORAL_FIGHTERS_UNBLOCKED_TOP_LIB_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K04_CORAL_FIGHTERS_UNBLOCKED_TOP_LIB_EXACT_KEYS:?}")));
    }
    let spec: CoralFightersUnblockedTopLibraryPeekSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. corpseweft_exile_graveyard_zombie_horror
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorpseweftExileGraveyardZombieHorrorSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_corpseweft_exile_graveyard_zombie_horror_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CorpseweftExileGraveyardZombieHorrorSpec> {
    const OP: &str = "corpseweft_exile_graveyard_zombie_horror";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K05_CORPSEWEFT_EXILE_GRAVEYARD_ZOMBI_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K05_CORPSEWEFT_EXILE_GRAVEYARD_ZOMBI_EXACT_KEYS:?}")));
    }
    let spec: CorpseweftExileGraveyardZombieHorrorSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. spend_linked_exile_to_graveyard_token
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpendLinkedExileToGraveyardTokenSpec {
    pub binding_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_spend_linked_exile_to_graveyard_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SpendLinkedExileToGraveyardTokenSpec> {
    const OP: &str = "spend_linked_exile_to_graveyard_token";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K06_SPEND_LINKED_EXILE_TO_GRAVEYARD__EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K06_SPEND_LINKED_EXILE_TO_GRAVEYARD__EXACT_KEYS:?}")));
    }
    let spec: SpendLinkedExileToGraveyardTokenSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.binding_id, "binding_id", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. dragonscale_general_end_step_bolster
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DragonscaleGeneralEndStepBolsterSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_dragonscale_general_end_step_bolster_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DragonscaleGeneralEndStepBolsterSpec> {
    const OP: &str = "dragonscale_general_end_step_bolster";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K07_DRAGONSCALE_GENERAL_END_STEP_BOL_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K07_DRAGONSCALE_GENERAL_END_STEP_BOL_EXACT_KEYS:?}")));
    }
    let spec: DragonscaleGeneralEndStepBolsterSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. emrakuls_evangel_mass_sacrifice_tokens
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EmrakulsEvangelMassSacrificeTokensSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_emrakuls_evangel_mass_sacrifice_tokens_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EmrakulsEvangelMassSacrificeTokensSpec> {
    const OP: &str = "emrakuls_evangel_mass_sacrifice_tokens";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K08_EMRAKULS_EVANGEL_MASS_SACRIFICE__EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K08_EMRAKULS_EVANGEL_MASS_SACRIFICE__EXACT_KEYS:?}")));
    }
    let spec: EmrakulsEvangelMassSacrificeTokensSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. offer_one_concealed_linked_spell
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOneConcealedLinkedSpellSpec {
    pub ability_pair: String,
    pub op: String,
    pub payment: String,
    pub player: String,
    pub schema_version: u64,
    pub subtype_or_noncreature: String,
}

pub fn parse_offer_one_concealed_linked_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOneConcealedLinkedSpellSpec> {
    const OP: &str = "offer_one_concealed_linked_spell";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K09_OFFER_ONE_CONCEALED_LINKED_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K09_OFFER_ONE_CONCEALED_LINKED_SPELL_EXACT_KEYS:?}")));
    }
    let spec: OfferOneConcealedLinkedSpellSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.ability_pair, "ability_pair", OP)?;
    require_non_empty_str(&spec.payment, "payment", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.subtype_or_noncreature, "subtype_or_noncreature", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. monarch_damage_creatures_tap_stun
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MonarchDamageCreaturesTapStunSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_monarch_damage_creatures_tap_stun_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MonarchDamageCreaturesTapStunSpec> {
    const OP: &str = "monarch_damage_creatures_tap_stun";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K10_MONARCH_DAMAGE_CREATURES_TAP_STU_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K10_MONARCH_DAMAGE_CREATURES_TAP_STU_EXACT_KEYS:?}")));
    }
    let spec: MonarchDamageCreaturesTapStunSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 11. draw_declared_dragon_attack_count
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawDeclaredDragonAttackCountSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_draw_declared_dragon_attack_count_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawDeclaredDragonAttackCountSpec> {
    const OP: &str = "draw_declared_dragon_attack_count";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K11_DRAW_DECLARED_DRAGON_ATTACK_COUN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K11_DRAW_DECLARED_DRAGON_ATTACK_COUN_EXACT_KEYS:?}")));
    }
    let spec: DrawDeclaredDragonAttackCountSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 12. variable_kicker_etb_tokens
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableKickerEtbTokensVariableKickerEffectSpec {
    pub colors: Vec<String>,
    pub kind: String,
    pub power: u64,
    pub subtypes: Vec<String>,
    pub toughness: u64,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableKickerEtbTokensSpec {
    pub op: String,
    pub variable_kicker_effect: VariableKickerEtbTokensVariableKickerEffectSpec,
    pub variable_kicker_effects_version: u64,
}

pub fn parse_variable_kicker_etb_tokens_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<VariableKickerEtbTokensSpec> {
    const OP: &str = "variable_kicker_etb_tokens";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K12_VARIABLE_KICKER_ETB_TOKENS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K12_VARIABLE_KICKER_ETB_TOKENS_EXACT_KEYS:?}")));
    }
    let nested_12_0 = expect_object(&map["variable_kicker_effect"], "variable_kicker_etb_tokens.variable_kicker_effect")?;
    if !has_exact_keys(nested_12_0, S_0000_VARIABLE_KICKER_EFFECT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.variable_kicker_effect` unexpected keys; expected {S_0000_VARIABLE_KICKER_EFFECT_KEYS:?}")));
    }
    let spec: VariableKickerEtbTokensSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 13. exile_public_graveyard_card_branch
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardBranchResultSpec {
    pub recipe: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardBranchSpec {
    pub card: String,
    pub op: String,
    pub result: ExilePublicGraveyardCardBranchResultSpec,
}

pub fn parse_exile_public_graveyard_card_branch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePublicGraveyardCardBranchSpec> {
    const OP: &str = "exile_public_graveyard_card_branch";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K13_EXILE_PUBLIC_GRAVEYARD_CARD_BRAN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K13_EXILE_PUBLIC_GRAVEYARD_CARD_BRAN_EXACT_KEYS:?}")));
    }
    let nested_13_0 = expect_object(&map["result"], "exile_public_graveyard_card_branch.result")?;
    if !has_exact_keys(nested_13_0, S_0000_RESULT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.result` unexpected keys; expected {S_0000_RESULT_KEYS:?}")));
    }
    let spec: ExilePublicGraveyardCardBranchSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 14. opponent_land_prefix_to_graveyard
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentLandPrefixToGraveyardSpec {
    pub controller: String,
    pub op: String,
    pub schema_version: u64,
}

pub fn parse_opponent_land_prefix_to_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentLandPrefixToGraveyardSpec> {
    const OP: &str = "opponent_land_prefix_to_graveyard";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K14_OPPONENT_LAND_PREFIX_TO_GRAVEYAR_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K14_OPPONENT_LAND_PREFIX_TO_GRAVEYAR_EXACT_KEYS:?}")));
    }
    let spec: OpponentLandPrefixToGraveyardSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.controller, "controller", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 15. slaughter_the_strong_keep_power
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SlaughterTheStrongKeepPowerSpec {
    pub op: String,
    pub player: String,
    pub power_limit: u64,
    pub schema_version: u64,
}

pub fn parse_slaughter_the_strong_keep_power_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SlaughterTheStrongKeepPowerSpec> {
    const OP: &str = "slaughter_the_strong_keep_power";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K15_SLAUGHTER_THE_STRONG_KEEP_POWER_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K15_SLAUGHTER_THE_STRONG_KEEP_POWER_EXACT_KEYS:?}")));
    }
    let spec: SlaughterTheStrongKeepPowerSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 16. draw_with_actions
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawWithActionsSpec {
    pub count: u64,
    pub op: String,
    pub player: String,
    pub post_draw_actions: Vec<Value>,
    pub private: bool,
}

pub fn parse_draw_with_actions_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawWithActionsSpec> {
    const OP: &str = "draw_with_actions";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K16_DRAW_WITH_ACTIONS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K16_DRAW_WITH_ACTIONS_EXACT_KEYS:?}")));
    }
    let spec: DrawWithActionsSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 17. remove_ability_fragment
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveAbilityFragmentFragmentValueSpec {
    pub schema_version: u64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveAbilityFragmentFragmentSpec {
    pub kind: String,
    pub value: RemoveAbilityFragmentFragmentValueSpec,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveAbilityFragmentSpec {
    pub card: String,
    pub fragment: RemoveAbilityFragmentFragmentSpec,
    pub op: String,
}

pub fn parse_remove_ability_fragment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RemoveAbilityFragmentSpec> {
    const OP: &str = "remove_ability_fragment";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K17_REMOVE_ABILITY_FRAGMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K17_REMOVE_ABILITY_FRAGMENT_EXACT_KEYS:?}")));
    }
    let nested_17_0 = expect_object(&map["fragment"], "remove_ability_fragment.fragment")?;
    if !has_exact_keys(nested_17_0, S_0001_FRAGMENT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.fragment` unexpected keys; expected {S_0001_FRAGMENT_KEYS:?}")));
    }
    let nested_17_1 = expect_object(&nested_17_0["value"], "remove_ability_fragment.fragment.value")?;
    if !has_exact_keys(nested_17_1, S_0000_VALUE_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.value` unexpected keys; expected {S_0000_VALUE_KEYS:?}")));
    }
    let spec: RemoveAbilityFragmentSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 18. place_departure_counters
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceDepartureCountersSpec {
    pub card: String,
    pub counters: String,
    pub op: String,
    pub player: String,
}

pub fn parse_place_departure_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceDepartureCountersSpec> {
    const OP: &str = "place_departure_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K18_PLACE_DEPARTURE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K18_PLACE_DEPARTURE_COUNTERS_EXACT_KEYS:?}")));
    }
    let spec: PlaceDepartureCountersSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    require_non_empty_str(&spec.counters, "counters", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 19. offer_source_counter_distribution
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferSourceCounterDistributionSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
    pub source: String,
    pub target: String,
}

pub fn parse_offer_source_counter_distribution_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferSourceCounterDistributionSpec> {
    const OP: &str = "offer_source_counter_distribution";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K19_OFFER_SOURCE_COUNTER_DISTRIBUTIO_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K19_OFFER_SOURCE_COUNTER_DISTRIBUTIO_EXACT_KEYS:?}")));
    }
    let spec: OfferSourceCounterDistributionSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 2 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 2", spec.schema_version)));
    }
    require_non_empty_str(&spec.source, "source", OP)?;
    require_non_empty_str(&spec.target, "target", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 20. etb_mill_return_type_or_counter
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbMillReturnTypeOrCounterEtbMillReturnTypeOrCounterSpec {
    pub card_type: String,
    pub controller: String,
    pub counter_amount: u64,
    pub counter_name: String,
    pub mill_count: u64,
    pub selected_destination: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbMillReturnTypeOrCounterSpec {
    pub etb_mill_return_type_or_counter: EtbMillReturnTypeOrCounterEtbMillReturnTypeOrCounterSpec,
    pub etb_mill_return_type_or_counter_version: u64,
    pub op: String,
}

pub fn parse_etb_mill_return_type_or_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbMillReturnTypeOrCounterSpec> {
    const OP: &str = "etb_mill_return_type_or_counter";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K20_ETB_MILL_RETURN_TYPE_OR_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K20_ETB_MILL_RETURN_TYPE_OR_COUNTER_EXACT_KEYS:?}")));
    }
    let nested_20_0 = expect_object(&map["etb_mill_return_type_or_counter"], "etb_mill_return_type_or_counter.etb_mill_return_type_or_counter")?;
    if !has_exact_keys(nested_20_0, S_0000_ETB_MILL_RETURN_TYPE_OR__KEYS) {
        return Err(LoweringError::native(format!("`{OP}.etb_mill_return_type_or_counter` unexpected keys; expected {S_0000_ETB_MILL_RETURN_TYPE_OR__KEYS:?}")));
    }
    let spec: EtbMillReturnTypeOrCounterSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 21. fixed_hand_putback
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandPutbackPutbackSpec {
    pub count: u64,
    pub placement: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandPutbackSpec {
    pub op: String,
    pub player: String,
    pub putback: FixedHandPutbackPutbackSpec,
}

pub fn parse_fixed_hand_putback_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedHandPutbackSpec> {
    const OP: &str = "fixed_hand_putback";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K21_FIXED_HAND_PUTBACK_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K21_FIXED_HAND_PUTBACK_EXACT_KEYS:?}")));
    }
    let nested_21_0 = expect_object(&map["putback"], "fixed_hand_putback.putback")?;
    if !has_exact_keys(nested_21_0, S_0000_PUTBACK_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.putback` unexpected keys; expected {S_0000_PUTBACK_KEYS:?}")));
    }
    let spec: FixedHandPutbackSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 22. add_subtype
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddSubtypeSpec {
    pub card: String,
    pub op: String,
    pub schema_version: u64,
    pub source_power_optional_subtype_version: u64,
    pub subtype: String,
}

pub fn parse_add_subtype_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddSubtypeSpec> {
    const OP: &str = "add_subtype";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K22_ADD_SUBTYPE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K22_ADD_SUBTYPE_EXACT_KEYS:?}")));
    }
    let spec: AddSubtypeSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    if spec.schema_version != 3 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 3", spec.schema_version)));
    }
    require_non_empty_str(&spec.subtype, "subtype", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 23. offer_optional_whole_hand_redraw
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalWholeHandRedrawSpec {
    pub actor: String,
    pub count: u64,
    pub op: String,
    pub schema_version: u64,
}

pub fn parse_offer_optional_whole_hand_redraw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalWholeHandRedrawSpec> {
    const OP: &str = "offer_optional_whole_hand_redraw";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K23_OFFER_OPTIONAL_WHOLE_HAND_REDRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K23_OFFER_OPTIONAL_WHOLE_HAND_REDRAW_EXACT_KEYS:?}")));
    }
    let spec: OfferOptionalWholeHandRedrawSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.actor, "actor", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 24. grant_cast_cascade
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantCastCascadeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
    pub scopes: Vec<String>,
}

pub fn parse_grant_cast_cascade_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantCastCascadeSpec> {
    const OP: &str = "grant_cast_cascade";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K24_GRANT_CAST_CASCADE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K24_GRANT_CAST_CASCADE_EXACT_KEYS:?}")));
    }
    let spec: GrantCastCascadeSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 25. restore_owner_control
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestoreOwnerControlSpec {
    pub op: String,
    pub schema_version: u64,
    pub scope: String,
    pub source: String,
}

pub fn parse_restore_owner_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RestoreOwnerControlSpec> {
    const OP: &str = "restore_owner_control";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K25_RESTORE_OWNER_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K25_RESTORE_OWNER_CONTROL_EXACT_KEYS:?}")));
    }
    let spec: RestoreOwnerControlSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.scope, "scope", OP)?;
    require_non_empty_str(&spec.source, "source", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 26. choose_control_recipient
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseControlRecipientSpec {
    pub card: String,
    pub op: String,
    pub opponent_only: bool,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_choose_control_recipient_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseControlRecipientSpec> {
    const OP: &str = "choose_control_recipient";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K26_CHOOSE_CONTROL_RECIPIENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K26_CHOOSE_CONTROL_RECIPIENT_EXACT_KEYS:?}")));
    }
    let spec: ChooseControlRecipientSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 27. create_distributed_tokens
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDistributedTokensTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDistributedTokensTokenSpec {
    pub characteristics: CreateDistributedTokensTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDistributedTokensSpec {
    pub controller: String,
    pub op: String,
    pub scope: String,
    pub target: String,
    pub token: CreateDistributedTokensTokenSpec,
}

pub fn parse_create_distributed_tokens_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateDistributedTokensSpec> {
    const OP: &str = "create_distributed_tokens";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K27_CREATE_DISTRIBUTED_TOKENS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K27_CREATE_DISTRIBUTED_TOKENS_EXACT_KEYS:?}")));
    }
    let nested_27_0 = expect_object(&map["token"], "create_distributed_tokens.token")?;
    if !has_exact_keys(nested_27_0, S_0001_TOKEN_KEYS_60) {
        return Err(LoweringError::native(format!("`{OP}.token` unexpected keys; expected {S_0001_TOKEN_KEYS_60:?}")));
    }
    let nested_27_1 = expect_object(&nested_27_0["characteristics"], "create_distributed_tokens.token.characteristics")?;
    if !has_exact_keys(nested_27_1, S_0000_CHARACTERISTICS_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.characteristics` unexpected keys; expected {S_0000_CHARACTERISTICS_KEYS:?}")));
    }
    let spec: CreateDistributedTokensSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.controller, "controller", OP)?;
    require_non_empty_str(&spec.scope, "scope", OP)?;
    require_non_empty_str(&spec.target, "target", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 28. recruit
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecruitSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_recruit_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RecruitSpec> {
    const OP: &str = "recruit";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K28_RECRUIT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K28_RECRUIT_EXACT_KEYS:?}")));
    }
    let spec: RecruitSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 29. public_planar_vote
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicPlanarVoteSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_public_planar_vote_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PublicPlanarVoteSpec> {
    const OP: &str = "public_planar_vote";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K29_PUBLIC_PLANAR_VOTE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K29_PUBLIC_PLANAR_VOTE_EXACT_KEYS:?}")));
    }
    let spec: PublicPlanarVoteSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 30. hideaway_linked_play
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HideawayLinkedPlaySpec {
    pub minimum_graveyard_cards: u64,
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_hideaway_linked_play_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<HideawayLinkedPlaySpec> {
    const OP: &str = "hideaway_linked_play";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K30_HIDEAWAY_LINKED_PLAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K30_HIDEAWAY_LINKED_PLAY_EXACT_KEYS:?}")));
    }
    let spec: HideawayLinkedPlaySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 4 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 4", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 31. sacrifice_source_if_event_counter_threshold
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeSourceIfEventCounterThresholdSpec {
    pub counter: String,
    pub minimum: u64,
    pub observed: String,
    pub op: String,
    pub player: String,
    pub schema_version: u64,
    pub source: String,
}

pub fn parse_sacrifice_source_if_event_counter_threshold_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SacrificeSourceIfEventCounterThresholdSpec> {
    const OP: &str = "sacrifice_source_if_event_counter_threshold";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K31_SACRIFICE_SOURCE_IF_EVENT_COUNTE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K31_SACRIFICE_SOURCE_IF_EVENT_COUNTE_EXACT_KEYS:?}")));
    }
    let spec: SacrificeSourceIfEventCounterThresholdSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.counter, "counter", OP)?;
    require_non_empty_str(&spec.observed, "observed", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 2 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 2", spec.schema_version)));
    }
    require_non_empty_str(&spec.source, "source", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 32. reveal_controller_library_top_for_placement
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealControllerLibraryTopForPlacementSpec {
    pub entry_optional: bool,
    pub fallback: String,
    pub op: String,
    pub player: String,
    pub required_type: String,
    pub schema_version: u64,
}

pub fn parse_reveal_controller_library_top_for_placement_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealControllerLibraryTopForPlacementSpec> {
    const OP: &str = "reveal_controller_library_top_for_placement";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K32_REVEAL_CONTROLLER_LIBRARY_TOP_FO_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K32_REVEAL_CONTROLLER_LIBRARY_TOP_FO_EXACT_KEYS:?}")));
    }
    let spec: RevealControllerLibraryTopForPlacementSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.fallback, "fallback", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(&spec.required_type, "required_type", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 33. exile_public_graveyard_card_for_token
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTokenResultTokenEffectCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTokenResultTokenEffectSpec {
    pub characteristics: ExilePublicGraveyardCardForTokenResultTokenEffectCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTokenResultSpec {
    pub predicate: String,
    pub schema_version: u64,
    pub token_effect: ExilePublicGraveyardCardForTokenResultTokenEffectSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardForTokenSpec {
    pub card: String,
    pub op: String,
    pub result: ExilePublicGraveyardCardForTokenResultSpec,
}

pub fn parse_exile_public_graveyard_card_for_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePublicGraveyardCardForTokenSpec> {
    const OP: &str = "exile_public_graveyard_card_for_token";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K33_EXILE_PUBLIC_GRAVEYARD_CARD_FOR__EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K33_EXILE_PUBLIC_GRAVEYARD_CARD_FOR__EXACT_KEYS:?}")));
    }
    let nested_33_0 = expect_object(&map["result"], "exile_public_graveyard_card_for_token.result")?;
    if !has_exact_keys(nested_33_0, S_0002_RESULT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.result` unexpected keys; expected {S_0002_RESULT_KEYS:?}")));
    }
    let nested_33_1 = expect_object(&nested_33_0["token_effect"], "exile_public_graveyard_card_for_token.result.token_effect")?;
    if !has_exact_keys(nested_33_1, S_0001_TOKEN_EFFECT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.token_effect` unexpected keys; expected {S_0001_TOKEN_EFFECT_KEYS:?}")));
    }
    let nested_33_2 = expect_object(&nested_33_1["characteristics"], "exile_public_graveyard_card_for_token.result.token_effect.characteristics")?;
    if !has_exact_keys(nested_33_2, S_0000_CHARACTERISTICS_KEYS_59) {
        return Err(LoweringError::native(format!("`{OP}.characteristics` unexpected keys; expected {S_0000_CHARACTERISTICS_KEYS_59:?}")));
    }
    let spec: ExilePublicGraveyardCardForTokenSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 34. become_monarch
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeMonarchSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_become_monarch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BecomeMonarchSpec> {
    const OP: &str = "become_monarch";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K34_BECOME_MONARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K34_BECOME_MONARCH_EXACT_KEYS:?}")));
    }
    let spec: BecomeMonarchSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 35. shuffle_controller_library
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleControllerLibrarySpec {
    pub op: String,
    pub player: String,
    pub target_library_shuffle_version: u64,
}

pub fn parse_shuffle_controller_library_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ShuffleControllerLibrarySpec> {
    const OP: &str = "shuffle_controller_library";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K35_SHUFFLE_CONTROLLER_LIBRARY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K35_SHUFFLE_CONTROLLER_LIBRARY_EXACT_KEYS:?}")));
    }
    let spec: ShuffleControllerLibrarySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 36. all_player_turn_rule
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AllPlayerTurnRuleSpec {
    pub op: String,
    pub player: String,
    pub rule: String,
    pub schema_version: u64,
    pub source: String,
}

pub fn parse_all_player_turn_rule_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AllPlayerTurnRuleSpec> {
    const OP: &str = "all_player_turn_rule";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K36_ALL_PLAYER_TURN_RULE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K36_ALL_PLAYER_TURN_RULE_EXACT_KEYS:?}")));
    }
    let spec: AllPlayerTurnRuleSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(&spec.rule, "rule", OP)?;
    if spec.schema_version != 2 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 2", spec.schema_version)));
    }
    require_non_empty_str(&spec.source, "source", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 37. search_named_library_or_graveyard
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchNamedLibraryOrGraveyardSearchSpec {
    pub name: String,
    pub optional: bool,
    pub schema_version: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchNamedLibraryOrGraveyardSpec {
    pub op: String,
    pub player: String,
    pub search: SearchNamedLibraryOrGraveyardSearchSpec,
}

pub fn parse_search_named_library_or_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchNamedLibraryOrGraveyardSpec> {
    const OP: &str = "search_named_library_or_graveyard";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K37_SEARCH_NAMED_LIBRARY_OR_GRAVEYAR_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K37_SEARCH_NAMED_LIBRARY_OR_GRAVEYAR_EXACT_KEYS:?}")));
    }
    let nested_37_0 = expect_object(&map["search"], "search_named_library_or_graveyard.search")?;
    if !has_exact_keys(nested_37_0, S_0000_SEARCH_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.search` unexpected keys; expected {S_0000_SEARCH_KEYS:?}")));
    }
    let spec: SearchNamedLibraryOrGraveyardSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 38. grant_next_spell_cost_reduction
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantNextSpellCostReductionSpellQuerySpec {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<String>,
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
    pub types_any: Vec<String>,
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantNextSpellCostReductionSpec {
    pub amount: u64,
    pub op: String,
    pub schema_version: u64,
    pub spell_query: GrantNextSpellCostReductionSpellQuerySpec,
}

pub fn parse_grant_next_spell_cost_reduction_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantNextSpellCostReductionSpec> {
    const OP: &str = "grant_next_spell_cost_reduction";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K38_GRANT_NEXT_SPELL_COST_REDUCTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K38_GRANT_NEXT_SPELL_COST_REDUCTION_EXACT_KEYS:?}")));
    }
    let nested_38_0 = expect_object(&map["spell_query"], "grant_next_spell_cost_reduction.spell_query")?;
    if !has_exact_keys(nested_38_0, S_0000_SPELL_QUERY_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.spell_query` unexpected keys; expected {S_0000_SPELL_QUERY_KEYS:?}")));
    }
    let spec: GrantNextSpellCostReductionSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 4 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 4", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 39. reveal_each_library_top
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealEachLibraryTopFollowupSpec {
    pub instructions: Vec<Value>,
    pub schema_version: u64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealEachLibraryTopSpec {
    pub followup: RevealEachLibraryTopFollowupSpec,
    pub op: String,
}

pub fn parse_reveal_each_library_top_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealEachLibraryTopSpec> {
    const OP: &str = "reveal_each_library_top";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K39_REVEAL_EACH_LIBRARY_TOP_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K39_REVEAL_EACH_LIBRARY_TOP_EXACT_KEYS:?}")));
    }
    let nested_39_0 = expect_object(&map["followup"], "reveal_each_library_top.followup")?;
    if !has_exact_keys(nested_39_0, S_0000_FOLLOWUP_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.followup` unexpected keys; expected {S_0000_FOLLOWUP_KEYS:?}")));
    }
    let spec: RevealEachLibraryTopSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 40. prohibit_casting_until_end_of_turn
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProhibitCastingUntilEndOfTurnRestrictionSpec {
    pub player_scope: String,
    pub schema_version: u64,
    pub spell_kind: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProhibitCastingUntilEndOfTurnSpec {
    pub actor: String,
    pub op: String,
    pub player: Option<Value>,
    pub restriction: ProhibitCastingUntilEndOfTurnRestrictionSpec,
}

pub fn parse_prohibit_casting_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProhibitCastingUntilEndOfTurnSpec> {
    const OP: &str = "prohibit_casting_until_end_of_turn";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K40_PROHIBIT_CASTING_UNTIL_END_OF_TU_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K40_PROHIBIT_CASTING_UNTIL_END_OF_TU_EXACT_KEYS:?}")));
    }
    let nested_40_0 = expect_object(&map["restriction"], "prohibit_casting_until_end_of_turn.restriction")?;
    if !has_exact_keys(nested_40_0, S_0000_RESTRICTION_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.restriction` unexpected keys; expected {S_0000_RESTRICTION_KEYS:?}")));
    }
    let spec: ProhibitCastingUntilEndOfTurnSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.actor, "actor", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 41. choose_mana
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseManaAmountSpec {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: u64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: u64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseManaSpec {
    pub amount: ChooseManaAmountSpec,
    pub colors: Vec<String>,
    pub op: String,
    pub player: String,
    pub schema_version: u64,
    pub selection: String,
    pub source: String,
}

pub fn parse_choose_mana_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseManaSpec> {
    const OP: &str = "choose_mana";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K41_CHOOSE_MANA_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K41_CHOOSE_MANA_EXACT_KEYS:?}")));
    }
    let nested_41_0 = expect_object(&map["amount"], "choose_mana.amount")?;
    if !has_exact_keys(nested_41_0, S_0000_AMOUNT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.amount` unexpected keys; expected {S_0000_AMOUNT_KEYS:?}")));
    }
    let spec: ChooseManaSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 3 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 3", spec.schema_version)));
    }
    require_non_empty_str(&spec.selection, "selection", OP)?;
    require_non_empty_str(&spec.source, "source", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 42. untap_targets
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapTargetsSpec {
    pub cards: String,
    pub maximum_targets: u64,
    pub op: String,
}

pub fn parse_untap_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UntapTargetsSpec> {
    const OP: &str = "untap_targets";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K42_UNTAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K42_UNTAP_TARGETS_EXACT_KEYS:?}")));
    }
    let spec: UntapTargetsSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.cards, "cards", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 43. exile_permanent_targets
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentTargetsFollowupTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentTargetsFollowupTokenSpec {
    pub characteristics: ExilePermanentTargetsFollowupTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u64,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentTargetsFollowupSpec {
    pub schema_version: u64,
    pub token: ExilePermanentTargetsFollowupTokenSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentTargetsSpec {
    pub cards: String,
    pub followup: ExilePermanentTargetsFollowupSpec,
    pub maximum_targets: u64,
    pub op: String,
}

pub fn parse_exile_permanent_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePermanentTargetsSpec> {
    const OP: &str = "exile_permanent_targets";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K43_EXILE_PERMANENT_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K43_EXILE_PERMANENT_TARGETS_EXACT_KEYS:?}")));
    }
    let nested_43_0 = expect_object(&map["followup"], "exile_permanent_targets.followup")?;
    if !has_exact_keys(nested_43_0, S_0002_FOLLOWUP_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.followup` unexpected keys; expected {S_0002_FOLLOWUP_KEYS:?}")));
    }
    let nested_43_1 = expect_object(&nested_43_0["token"], "exile_permanent_targets.followup.token")?;
    if !has_exact_keys(nested_43_1, S_0001_TOKEN_KEYS_60) {
        return Err(LoweringError::native(format!("`{OP}.token` unexpected keys; expected {S_0001_TOKEN_KEYS_60:?}")));
    }
    let nested_43_2 = expect_object(&nested_43_1["characteristics"], "exile_permanent_targets.followup.token.characteristics")?;
    if !has_exact_keys(nested_43_2, S_0000_CHARACTERISTICS_KEYS_59) {
        return Err(LoweringError::native(format!("`{OP}.characteristics` unexpected keys; expected {S_0000_CHARACTERISTICS_KEYS_59:?}")));
    }
    let spec: ExilePermanentTargetsSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.cards, "cards", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 44. extra_turn
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtraTurnSpec {
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_extra_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExtraTurnSpec> {
    const OP: &str = "extra_turn";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K44_EXTRA_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K44_EXTRA_TURN_EXACT_KEYS:?}")));
    }
    let spec: ExtraTurnSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(&spec.source, "source", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 45. win_game
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WinGameSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_win_game_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<WinGameSpec> {
    const OP: &str = "win_game";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K45_WIN_GAME_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K45_WIN_GAME_EXACT_KEYS:?}")));
    }
    let spec: WinGameSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_unknown_keys_and_wrong_op() {
        let valid = json!({
            "op": "place_optional_source_name_sticker",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_place_optional_source_name_sticker_spec(5, &valid).is_err());
        let mut with_extra = valid.clone();
        with_extra.as_object_mut().expect("object").insert("__unexpected__".to_string(), json!(true));
        assert!(parse_place_optional_source_name_sticker_spec(6, &with_extra).is_err());
        let mut wrong_op = valid;
        wrong_op.as_object_mut().expect("object").insert("op".to_string(), json!("__wrong_op__"));
        assert!(parse_place_optional_source_name_sticker_spec(6, &wrong_op).is_err());
    }

    #[test]
    fn parses_group_01_to_05() {
        let n1 = json!({
            "op": "place_optional_source_name_sticker",
            "player": "$controller",
            "schema_version": 1
        });
        let s1 = parse_place_optional_source_name_sticker_spec(6, &n1).expect("place_optional_source_name_sticker");
        assert_eq!(s1.op, "place_optional_source_name_sticker");
        let n2 = json!({
            "op": "grant_controller_no_maximum_hand_size",
            "player": "$controller",
            "schema_version": 1
        });
        let s2 = parse_grant_controller_no_maximum_hand_size_spec(6, &n2).expect("grant_controller_no_maximum_hand_size");
        assert_eq!(s2.op, "grant_controller_no_maximum_hand_size");
        let n3 = json!({
            "op": "active_opponent_free_cast_copy_or_draw"
        });
        let s3 = parse_active_opponent_free_cast_copy_or_draw_spec(6, &n3).expect("active_opponent_free_cast_copy_or_draw");
        assert_eq!(s3.op, "active_opponent_free_cast_copy_or_draw");
        let n4 = json!({
            "op": "coral_fighters_unblocked_top_library_peek",
            "player": "$controller",
            "version": 1
        });
        let s4 = parse_coral_fighters_unblocked_top_library_peek_spec(6, &n4).expect("coral_fighters_unblocked_top_library_peek");
        assert_eq!(s4.op, "coral_fighters_unblocked_top_library_peek");
        let n5 = json!({
            "op": "corpseweft_exile_graveyard_zombie_horror",
            "player": "$controller",
            "version": 1
        });
        let s5 = parse_corpseweft_exile_graveyard_zombie_horror_spec(6, &n5).expect("corpseweft_exile_graveyard_zombie_horror");
        assert_eq!(s5.op, "corpseweft_exile_graveyard_zombie_horror");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = json!({
            "binding_id": "ability-exile:b1a1f9241b31194bb1323d5e",
            "op": "spend_linked_exile_to_graveyard_token",
            "player": "$controller",
            "schema_version": 1
        });
        let s6 = parse_spend_linked_exile_to_graveyard_token_spec(6, &n6).expect("spend_linked_exile_to_graveyard_token");
        assert_eq!(s6.op, "spend_linked_exile_to_graveyard_token");
        let n7 = json!({
            "op": "dragonscale_general_end_step_bolster",
            "player": "$controller"
        });
        let s7 = parse_dragonscale_general_end_step_bolster_spec(6, &n7).expect("dragonscale_general_end_step_bolster");
        assert_eq!(s7.op, "dragonscale_general_end_step_bolster");
        let n8 = json!({
            "op": "emrakuls_evangel_mass_sacrifice_tokens",
            "player": "$controller",
            "version": 1
        });
        let s8 = parse_emrakuls_evangel_mass_sacrifice_tokens_spec(6, &n8).expect("emrakuls_evangel_mass_sacrifice_tokens");
        assert_eq!(s8.op, "emrakuls_evangel_mass_sacrifice_tokens");
        let n9 = json!({
            "ability_pair": "combat-private-library-spell-pool-v1",
            "op": "offer_one_concealed_linked_spell",
            "payment": "free",
            "player": "$controller",
            "schema_version": 1,
            "subtype_or_noncreature": "Hero"
        });
        let s9 = parse_offer_one_concealed_linked_spell_spec(6, &n9).expect("offer_one_concealed_linked_spell");
        assert_eq!(s9.op, "offer_one_concealed_linked_spell");
        let n10 = json!({
            "op": "monarch_damage_creatures_tap_stun",
            "player": "$controller",
            "schema_version": 1
        });
        let s10 = parse_monarch_damage_creatures_tap_stun_spec(6, &n10).expect("monarch_damage_creatures_tap_stun");
        assert_eq!(s10.op, "monarch_damage_creatures_tap_stun");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = json!({
            "op": "draw_declared_dragon_attack_count",
            "player": "$controller",
            "schema_version": 1
        });
        let s11 = parse_draw_declared_dragon_attack_count_spec(6, &n11).expect("draw_declared_dragon_attack_count");
        assert_eq!(s11.op, "draw_declared_dragon_attack_count");
        let n12 = json!({
            "op": "variable_kicker_etb_tokens",
            "variable_kicker_effect": {
                "colors": [
                    "G"
                ],
                "kind": "creature_token",
                "power": 1,
                "subtypes": [
                    "Saproling"
                ],
                "toughness": 1,
                "types": [
                    "Creature"
                ]
            },
            "variable_kicker_effects_version": 1
        });
        let s12 = parse_variable_kicker_etb_tokens_spec(6, &n12).expect("variable_kicker_etb_tokens");
        assert_eq!(s12.op, "variable_kicker_etb_tokens");
        let n13 = json!({
            "card": "$target.0",
            "op": "exile_public_graveyard_card_branch",
            "result": {
                "recipe": "creature_life_or_draw",
                "schema_version": 1
            }
        });
        let s13 = parse_exile_public_graveyard_card_branch_spec(6, &n13).expect("exile_public_graveyard_card_branch");
        assert_eq!(s13.op, "exile_public_graveyard_card_branch");
        let n14 = json!({
            "controller": "$controller",
            "op": "opponent_land_prefix_to_graveyard",
            "schema_version": 1
        });
        let s14 = parse_opponent_land_prefix_to_graveyard_spec(6, &n14).expect("opponent_land_prefix_to_graveyard");
        assert_eq!(s14.op, "opponent_land_prefix_to_graveyard");
        let n15 = json!({
            "op": "slaughter_the_strong_keep_power",
            "player": "$controller",
            "power_limit": 4,
            "schema_version": 1
        });
        let s15 = parse_slaughter_the_strong_keep_power_spec(6, &n15).expect("slaughter_the_strong_keep_power");
        assert_eq!(s15.op, "slaughter_the_strong_keep_power");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = json!({
            "count": 1,
            "op": "draw_with_actions",
            "player": "$controller",
            "post_draw_actions": [
                {
                    "action": "reveal",
                    "public": true
                },
                {
                    "action": "discard_unless_type",
                    "card_type": "land"
                }
            ],
            "private": true
        });
        let s16 = parse_draw_with_actions_spec(6, &n16).expect("draw_with_actions");
        assert_eq!(s16.op, "draw_with_actions");
        let n17 = json!({
            "card": "$source",
            "fragment": {
                "kind": "static_component",
                "value": {
                    "schema_version": 1,
                    "semantic_key": "prevent_all_damage_to_self"
                }
            },
            "op": "remove_ability_fragment"
        });
        let s17 = parse_remove_ability_fragment_spec(6, &n17).expect("remove_ability_fragment");
        assert_eq!(s17.op, "remove_ability_fragment");
        let n18 = json!({
            "card": "$target.0",
            "counters": "$context.departure_counter_snapshot",
            "op": "place_departure_counters",
            "player": "$controller"
        });
        let s18 = parse_place_departure_counters_spec(6, &n18).expect("place_departure_counters");
        assert_eq!(s18.op, "place_departure_counters");
        let n19 = json!({
            "op": "offer_source_counter_distribution",
            "player": "$controller",
            "schema_version": 2,
            "source": "$source.zone_object",
            "target": "$target.0"
        });
        let s19 = parse_offer_source_counter_distribution_spec(6, &n19).expect("offer_source_counter_distribution");
        assert_eq!(s19.op, "offer_source_counter_distribution");
        let n20 = json!({
            "etb_mill_return_type_or_counter": {
                "card_type": "land",
                "controller": "$controller",
                "counter_amount": 1,
                "counter_name": "+1/+1",
                "mill_count": 3,
                "selected_destination": "hand"
            },
            "etb_mill_return_type_or_counter_version": 1,
            "op": "etb_mill_return_type_or_counter"
        });
        let s20 = parse_etb_mill_return_type_or_counter_spec(6, &n20).expect("etb_mill_return_type_or_counter");
        assert_eq!(s20.op, "etb_mill_return_type_or_counter");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = json!({
            "op": "fixed_hand_putback",
            "player": "$controller",
            "putback": {
                "count": 2,
                "placement": "either",
                "schema_version": 1
            }
        });
        let s21 = parse_fixed_hand_putback_spec(6, &n21).expect("fixed_hand_putback");
        assert_eq!(s21.op, "fixed_hand_putback");
        let n22 = json!({
            "card": "$target.0",
            "op": "add_subtype",
            "schema_version": 3,
            "source_power_optional_subtype_version": 1,
            "subtype": "mutant"
        });
        let s22 = parse_add_subtype_spec(6, &n22).expect("add_subtype");
        assert_eq!(s22.op, "add_subtype");
        let n23 = json!({
            "actor": "$controller",
            "count": 7,
            "op": "offer_optional_whole_hand_redraw",
            "schema_version": 1
        });
        let s23 = parse_offer_optional_whole_hand_redraw_spec(6, &n23).expect("offer_optional_whole_hand_redraw");
        assert_eq!(s23.op, "offer_optional_whole_hand_redraw");
        let n24 = json!({
            "op": "grant_cast_cascade",
            "player": "$controller",
            "schema_version": 1,
            "scopes": [
                "instant",
                "sorcery"
            ]
        });
        let s24 = parse_grant_cast_cascade_spec(6, &n24).expect("grant_cast_cascade");
        assert_eq!(s24.op, "grant_cast_cascade");
        let n25 = json!({
            "op": "restore_owner_control",
            "schema_version": 1,
            "scope": "creatures",
            "source": "$source"
        });
        let s25 = parse_restore_owner_control_spec(6, &n25).expect("restore_owner_control");
        assert_eq!(s25.op, "restore_owner_control");
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = json!({
            "card": "$source.zone_object",
            "op": "choose_control_recipient",
            "opponent_only": true,
            "player": "$controller",
            "schema_version": 1
        });
        let s26 = parse_choose_control_recipient_spec(6, &n26).expect("choose_control_recipient");
        assert_eq!(s26.op, "choose_control_recipient");
        let n27 = json!({
            "controller": "$controller",
            "op": "create_distributed_tokens",
            "scope": "each_player_except_target",
            "target": "$target.0",
            "token": {
                "characteristics": {
                    "colors": [
                        "R"
                    ],
                    "keywords": [
                        "Flying"
                    ],
                    "literal_token_name_version": 1,
                    "power": "5",
                    "toughness": "5",
                    "type_line": "Token Creature — Dragon"
                },
                "controller": "$controller",
                "name": "Dragon Token",
                "op": "create_token",
                "quantity": 1
            }
        });
        let s27 = parse_create_distributed_tokens_spec(6, &n27).expect("create_distributed_tokens");
        assert_eq!(s27.op, "create_distributed_tokens");
        let n28 = json!({
            "op": "recruit",
            "player": "$controller",
            "version": 1
        });
        let s28 = parse_recruit_spec(6, &n28).expect("recruit");
        assert_eq!(s28.op, "recruit");
        let n29 = json!({
            "op": "public_planar_vote",
            "player": "$controller",
            "schema_version": 1
        });
        let s29 = parse_public_planar_vote_spec(6, &n29).expect("public_planar_vote");
        assert_eq!(s29.op, "public_planar_vote");
        let n30 = json!({
            "minimum_graveyard_cards": 20,
            "op": "hideaway_linked_play",
            "player": "$controller",
            "schema_version": 4
        });
        let s30 = parse_hideaway_linked_play_spec(6, &n30).expect("hideaway_linked_play");
        assert_eq!(s30.op, "hideaway_linked_play");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = json!({
            "counter": "depletion",
            "minimum": 3,
            "observed": "$source.depletion_counter_count",
            "op": "sacrifice_source_if_event_counter_threshold",
            "player": "$controller",
            "schema_version": 2,
            "source": "$source.zone_object"
        });
        let s31 = parse_sacrifice_source_if_event_counter_threshold_spec(6, &n31).expect("sacrifice_source_if_event_counter_threshold");
        assert_eq!(s31.op, "sacrifice_source_if_event_counter_threshold");
        let n32 = json!({
            "entry_optional": false,
            "fallback": "graveyard",
            "op": "reveal_controller_library_top_for_placement",
            "player": "$controller",
            "required_type": "creature",
            "schema_version": 1
        });
        let s32 = parse_reveal_controller_library_top_for_placement_spec(6, &n32).expect("reveal_controller_library_top_for_placement");
        assert_eq!(s32.op, "reveal_controller_library_top_for_placement");
        let n33 = json!({
            "card": "$target.0",
            "op": "exile_public_graveyard_card_for_token",
            "result": {
                "predicate": "creature_card",
                "schema_version": 1,
                "token_effect": {
                    "characteristics": {
                        "colors": [
                            "W"
                        ],
                        "literal_token_name_version": 1,
                        "power": "1",
                        "toughness": "1",
                        "type_line": "Token Creature — Human Soldier"
                    },
                    "controller": "$controller",
                    "name": "Human Soldier Token",
                    "op": "create_token",
                    "quantity": 1
                }
            }
        });
        let s33 = parse_exile_public_graveyard_card_for_token_spec(6, &n33).expect("exile_public_graveyard_card_for_token");
        assert_eq!(s33.op, "exile_public_graveyard_card_for_token");
        let n34 = json!({
            "op": "become_monarch",
            "player": "$target.0"
        });
        let s34 = parse_become_monarch_spec(6, &n34).expect("become_monarch");
        assert_eq!(s34.op, "become_monarch");
        let n35 = json!({
            "op": "shuffle_controller_library",
            "player": "$target.0",
            "target_library_shuffle_version": 1
        });
        let s35 = parse_shuffle_controller_library_spec(6, &n35).expect("shuffle_controller_library");
        assert_eq!(s35.op, "shuffle_controller_library");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = json!({
            "op": "all_player_turn_rule",
            "player": "$controller",
            "rule": "hexproof",
            "schema_version": 2,
            "source": "$stack"
        });
        let s36 = parse_all_player_turn_rule_spec(6, &n36).expect("all_player_turn_rule");
        assert_eq!(s36.op, "all_player_turn_rule");
        let n37 = json!({
            "op": "search_named_library_or_graveyard",
            "player": "$controller",
            "search": {
                "name": "Basri, Devoted Paladin",
                "optional": true,
                "schema_version": 1
            }
        });
        let s37 = parse_search_named_library_or_graveyard_spec(6, &n37).expect("search_named_library_or_graveyard");
        assert_eq!(s37.op, "search_named_library_or_graveyard");
        let n38 = json!({
            "amount": 0,
            "op": "grant_next_spell_cost_reduction",
            "schema_version": 4,
            "spell_query": {
                "colors_all": [],
                "colors_any": [
                    "G",
                    "R"
                ],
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
                "types_any": [
                    "creature"
                ],
                "zones": []
            }
        });
        let s38 = parse_grant_next_spell_cost_reduction_spec(6, &n38).expect("grant_next_spell_cost_reduction");
        assert_eq!(s38.op, "grant_next_spell_cost_reduction");
        let n39 = json!({
            "followup": {
                "instructions": [
                    {
                        "effect": {
                            "amount": 1,
                            "card": "$source.zone_object",
                            "counter": "+1/+1",
                            "op": "place_counters",
                            "source": "$source"
                        },
                        "kind": "nonland"
                    }
                ],
                "schema_version": 1
            },
            "op": "reveal_each_library_top"
        });
        let s39 = parse_reveal_each_library_top_spec(6, &n39).expect("reveal_each_library_top");
        assert_eq!(s39.op, "reveal_each_library_top");
        let n40 = json!({
            "actor": "$controller",
            "op": "prohibit_casting_until_end_of_turn",
            "player": null,
            "restriction": {
                "player_scope": "all",
                "schema_version": 3,
                "spell_kind": "creature_or_planeswalker"
            }
        });
        let s40 = parse_prohibit_casting_until_end_of_turn_spec(6, &n40).expect("prohibit_casting_until_end_of_turn");
        assert_eq!(s40.op, "prohibit_casting_until_end_of_turn");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = json!({
            "amount": {
                "binding_id": null,
                "characteristic": "mana_value",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "paid_sacrifice_mana_value",
                "schema_version": 12
            },
            "colors": [
                "B",
                "R"
            ],
            "op": "choose_mana",
            "player": "$controller",
            "schema_version": 3,
            "selection": "combination",
            "source": "$source"
        });
        let s41 = parse_choose_mana_spec(6, &n41).expect("choose_mana");
        assert_eq!(s41.op, "choose_mana");
        let n42 = json!({
            "cards": "$targets",
            "maximum_targets": 1,
            "op": "untap_targets"
        });
        let s42 = parse_untap_targets_spec(6, &n42).expect("untap_targets");
        assert_eq!(s42.op, "untap_targets");
        let n43 = json!({
            "cards": "$targets",
            "followup": {
                "schema_version": 2,
                "token": {
                    "characteristics": {
                        "colors": [
                            "U"
                        ],
                        "literal_token_name_version": 1,
                        "power": "4",
                        "toughness": "3",
                        "type_line": "Token Creature — Salamander Warrior"
                    },
                    "controller": "$controller",
                    "name": "Salamander Warrior Token",
                    "op": "create_token",
                    "quantity": 1
                }
            },
            "maximum_targets": 1,
            "op": "exile_permanent_targets"
        });
        let s43 = parse_exile_permanent_targets_spec(6, &n43).expect("exile_permanent_targets");
        assert_eq!(s43.op, "exile_permanent_targets");
        let n44 = json!({
            "op": "extra_turn",
            "player": "$target.0",
            "source": "$source"
        });
        let s44 = parse_extra_turn_spec(6, &n44).expect("extra_turn");
        assert_eq!(s44.op, "extra_turn");
        let n45 = json!({
            "op": "win_game",
            "player": "$controller"
        });
        let s45 = parse_win_game_spec(6, &n45).expect("win_game");
        assert_eq!(s45.op, "win_game");
    }
}
