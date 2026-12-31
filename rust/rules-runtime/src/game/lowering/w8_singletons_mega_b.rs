//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile mega-batch submodule covering 40 singleton (1-card)
//! `blocked_native` effect instruction opcode families starting with letters
//! `G–L` (by card name) mined from `np_project_v6_wave7_final/results.jsonl`
//! (skipping all opcodes already referenced in sibling `w8_*.rs` modules),
//! joined against `corpus_enriched_jsonl` (40/40 cards matched; see
//! `w8_reports/w8s_02_singletons_mega_b.json`).
//!
//! Covered singleton opcode families (40 total blocked_native findings across
//! 40 unique cards):
//!  1. `galvanoth_upkeep_look_top_cast_instant_sorcery` (`GalvanothUpkeepLookTopCastInstantSorcerySpec`) — Galvanoth
//!  2. `opponent_turn_spell_suspend` (`OpponentTurnSpellSuspendSpec`) — Gandalf of the Secret Fire
//!  3. `move_planeswalker_entry_loyalty_counter` (`MovePlaneswalkerEntryLoyaltyCounterSpec`) — Gatewatch Beacon
//!  4. `corrupted_opponent_reanimate` (`CorruptedOpponentReanimateSpec`) — Geth's Summons
//!  5. `exile_graveyard_card_for_ghost_vacuum` (`ExileGraveyardCardForGhostVacuumSpec`) — Ghost Vacuum
//!  6. `goblin_bangchuckers_coin_flip_burn` (`GoblinBangchuckersCoinFlipBurnSpec`) — Goblin Bangchuckers
//!  7. `exchange_artifact_zones` (`ExchangeArtifactZonesSpec`) — Goblin Welder
//!  8. `each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn` (`EachOpponentDamagedThisGameByNameLosesLifeGainedThisTurnSpec`) — Gollum, Obsessed Stalker
//!  9. `etb_if_madness_paid_return_gy` (`EtbIfMadnessPaidReturnGySpec`) — Grave Scrabbler
//! 10. `create_tokens_per_opponent_less_life` (`CreateTokensPerOpponentLessLifeSpec`) — Great Unclean One
//! 11. `grim_contest_toughness_mutual_damage` (`GrimContestToughnessMutualDamageSpec`) — Grim Contest
//! 12. `mill_and_repeat_token_on_subtype` (`MillAndRepeatTokenOnSubtypeSpec`) — Grist, the Hunger Tide
//! 13. `gruul_ragebeast_etb_fight` (`GruulRagebeastEtbFightSpec`) — Gruul Ragebeast
//! 14. `entered_this_turn_counters_draw` (`EnteredThisTurnCountersDrawSpec`) — Guinan, Ancient Advisor
//! 15. `gutter_grime_death_slime_token` (`GutterGrimeDeathSlimeTokenSpec`) — Gutter Grime
//! 16. `paid_discarded_creature_zombie_copy` (`PaidDiscardedCreatureZombieCopySpec`) — Hashaton, Scarab's Fist
//! 17. `offer_creature_sacrifice_return_monarch` (`OfferCreatureSacrificeReturnMonarchSpec`) — Heart-Shaped Herb
//! 18. `choose_controlled_attachment_set` (`ChooseControlledAttachmentSetSpec`) — Heavenly Blademaster
//! 19. `return_grouped_library_lands_tapped` (`ReturnGroupedLibraryLandsTappedSpec`) — Hedge Shredder
//! 20. `reveal_until_optional_shrine_entry` (`RevealUntilOptionalShrineEntrySpec`) — Hei Bai, Forest Guardian
//! 21. `cast_paid_attack_graveyard_spell` (`CastPaidAttackGraveyardSpellSpec`) — Helmut Zemo, Mastermind
//! 22. `return_cycling_permanent_cards_from_graveyard` (`ReturnCyclingPermanentCardsFromGraveyardSpec`) — Herald of the Forgotten
//! 23. `hex_parasite_counter_strip_pump` (`HexParasiteCounterStripPumpSpec`) — Hex Parasite
//! 24. `exile_death_then_create_linked_copy` (`ExileDeathThenCreateLinkedCopySpec`) — Hofri Ghostforge
//! 25. `hostile_negotiations_piles` (`HostileNegotiationsPilesSpec`) — Hostile Negotiations
//! 26. `draw_unless_opponent_sacrifice_or_pay_life` (`DrawUnlessOpponentSacrificeOrPayLifeSpec`) — Indulgent Tormentor
//! 27. `choose_directional_donations` (`ChooseDirectionalDonationsSpec`) — Inniaz, the Gale Force
//! 28. `into_the_wilds_upkeep_top_land` (`IntoTheWildsUpkeepTopLandSpec`) — Into the Wilds
//! 29. `choose_budgeted_hand_graveyard_cast` (`ChooseBudgetedHandGraveyardCastSpec`) — Invoke Calamity
//! 30. `offer_player_counter_allocation` (`OfferPlayerCounterAllocationSpec`) — Invoke Justice
//! 31. `legendary_hand_cast_revealed_prefix` (`LegendaryHandCastRevealedPrefixSpec`) — Jodah, the Unifier
//! 32. `variable_kicker_etb_counters` (`VariableKickerEtbCountersSpec`) — Kangee, Aerie Keeper
//! 33. `attacker_controller_draw_lose_life` (`AttackerControllerDrawLoseLifeSpec`) — Karazikar, the Eye Tyrant
//! 34. `sacrifice_if_present` (`SacrificeIfPresentSpec`) — Kes, Evolving Telepath
//! 35. `detain_permanents` (`DetainPermanentsSpec`) — Lavinia of the Tenth
//! 36. `leyline_phantom_combat_damage_return_to_hand` (`LeylinePhantomCombatDamageReturnToHandSpec`) — Leyline Phantom
//! 37. `life_of_the_party_etb_goad_copies` (`LifeOfThePartyEtbGoadCopiesSpec`) — Life of the Party
//! 38. `mill_x_target_player_loses_2_per_creature` (`MillXTargetPlayerLoses2PerCreatureSpec`) — Liliana's Indignation
//! 39. `grant_turn_subtype_graveyard_cast_permission` (`GrantTurnSubtypeGraveyardCastPermissionSpec`) — Liliana, Untouched by Death
//! 40. `exile_public_graveyard_card_result` (`ExilePublicGraveyardCardResultSpec`) — Lion Sash
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_mega_b;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to its corresponding
//!    `super::w8_singletons_mega_b::parse_<opcode>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_MEGA_B_SCHEMA_VERSION: u16 = 6;

const K01_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K02_OPPONENT_TURN_SPELL_SUSPEND_EXACT_KEYS: &[&str] = &["op", "origin_zone", "schema_version", "source", "spell_types", "time_counters", "turn_relation"];
const K03_MOVE_PLANESWALKER_ENTRY_LOYALTY_COUNTER_EXACT_KEYS: &[&str] = &["amount", "counter_name", "from_ref", "op", "optional", "planeswalker_entry_loyalty_counter_version", "player", "to_ref"];
const K04_CORRUPTED_OPPONENT_REANIMATE_EXACT_KEYS: &[&str] = &["corrupted_opponent_check_version", "corrupted_opponent_reanimate", "op", "targets"];
const S400_CORRUPTED_OPPONENT_REANIMATE_KEYS: &[&str] = &["card_types", "controller", "include_self_graveyard", "poison_threshold", "tapped"];
const K05_EXILE_GRAVEYARD_CARD_FOR_GHOST_VACUUM_EXACT_KEYS: &[&str] = &["card", "op"];
const K06_GOBLIN_BANGCHUCKERS_COIN_FLIP_BURN_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K07_EXCHANGE_ARTIFACT_ZONES_EXACT_KEYS: &[&str] = &["battlefield_card", "graveyard_card", "op", "schema_version"];
const K08_EXACT_KEYS: &[&str] = &["end_step_combat_name_life_loss", "end_step_combat_name_life_loss_version", "op"];
const S800_END_STEP_COMBAT_NAME_LIFE_LOSS_KEYS: &[&str] = &["controller", "source_name"];
const K09_ETB_IF_MADNESS_PAID_RETURN_GY_EXACT_KEYS: &[&str] = &["etb_if_madness_paid_return_gy", "etb_if_madness_paid_return_gy_version", "op"];
const S900_ETB_IF_MADNESS_PAID_RETURN_GY_KEYS: &[&str] = &["card_filter", "optional", "owner_relation"];
const K10_CREATE_TOKENS_PER_OPPONENT_LESS_LIFE_EXACT_KEYS: &[&str] = &["color", "name", "op", "player", "power", "schema_version", "subtype", "toughness"];
const K11_GRIM_CONTEST_TOUGHNESS_MUTUAL_DAMAGE_EXACT_KEYS: &[&str] = &["op", "player"];
const K12_MILL_AND_REPEAT_TOKEN_ON_SUBTYPE_EXACT_KEYS: &[&str] = &["op", "schema_version", "subtype", "token"];
const S1200_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const S1201_TOKEN_CHARACTERISTICS_KEYS: &[&str] = &["colors", "literal_token_name_version", "power", "toughness", "type_line"];
const K13_GRUUL_RAGEBEAST_ETB_FIGHT_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K14_ENTERED_THIS_TURN_COUNTERS_DRAW_EXACT_KEYS: &[&str] = &["op"];
const K15_GUTTER_GRIME_DEATH_SLIME_TOKEN_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K16_PAID_DISCARDED_CREATURE_ZOMBIE_COPY_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K17_OFFER_CREATURE_SACRIFICE_RETURN_MONARCH_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K18_CHOOSE_CONTROLLED_ATTACHMENT_SET_EXACT_KEYS: &[&str] = &["op", "schema_version", "target"];
const K19_RETURN_GROUPED_LIBRARY_LANDS_TAPPED_EXACT_KEYS: &[&str] = &["arrivals", "graveyard_owner", "op", "player", "schema_version"];
const K20_REVEAL_UNTIL_OPTIONAL_SHRINE_ENTRY_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K21_CAST_PAID_ATTACK_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owner_relation", "paid_relative_cast_counter_version", "player"];
const K22_EXACT_KEYS: &[&str] = &["cycling_gy_batch_return", "cycling_gy_batch_return_version", "op"];
const S2200_CYCLING_GY_BATCH_RETURN_KEYS: &[&str] = &["controller", "destination", "min_targets", "owner_relation", "require_cast"];
const K23_HEX_PARASITE_COUNTER_STRIP_PUMP_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K24_EXILE_DEATH_THEN_CREATE_LINKED_COPY_EXACT_KEYS: &[&str] = &["op", "return_ability", "schema_version"];
const S2400_RETURN_ABILITY_KEYS: &[&str] = &["kind", "value"];
const S2401_RETURN_ABILITY_VALUE_KEYS: &[&str] = &["ability_id", "event", "label", "schema_version", "semantic_key"];
const K25_HOSTILE_NEGOTIATIONS_PILES_EXACT_KEYS: &[&str] = &["controller", "life_loss", "op", "pile_size", "player", "schema_version", "stage"];
const K26_EXACT_KEYS: &[&str] = &["draw_count", "drawer", "life_amount", "op", "player", "schema_version"];
const K27_CHOOSE_DIRECTIONAL_DONATIONS_EXACT_KEYS: &[&str] = &["direction", "directional_donation_version", "op", "player"];
const K28_INTO_THE_WILDS_UPKEEP_TOP_LAND_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K29_CHOOSE_BUDGETED_HAND_GRAVEYARD_CAST_EXACT_KEYS: &[&str] = &["cast_limit", "mana_value_limit", "op", "player", "schema_version"];
const K30_OFFER_PLAYER_COUNTER_ALLOCATION_EXACT_KEYS: &[&str] = &["op", "schema_version", "target"];
const K31_LEGENDARY_HAND_CAST_REVEALED_PREFIX_EXACT_KEYS: &[&str] = &["op", "schema_version"];
const K32_VARIABLE_KICKER_ETB_COUNTERS_EXACT_KEYS: &[&str] = &["op", "variable_kicker_effect", "variable_kicker_effects_version"];
const S3200_VARIABLE_KICKER_EFFECT_KEYS: &[&str] = &["counter_name", "kind"];
const K33_ATTACKER_CONTROLLER_DRAW_LOSE_LIFE_EXACT_KEYS: &[&str] = &["attacker", "op", "player", "schema_version"];
const K34_SACRIFICE_IF_PRESENT_EXACT_KEYS: &[&str] = &["card", "op", "source_time_reward"];
const K35_DETAIN_PERMANENTS_EXACT_KEYS: &[&str] = &["maximum_mana_value", "op", "schema_version"];
const K36_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K37_LIFE_OF_THE_PARTY_ETB_GOAD_COPIES_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K38_MILL_X_TARGET_PLAYER_LOSES_2_PER_CREATURE_EXACT_KEYS: &[&str] = &["op", "player"];
const K39_EXACT_KEYS: &[&str] = &["loyalty_delta", "op", "player", "subtype"];
const K40_EXILE_PUBLIC_GRAVEYARD_CARD_RESULT_EXACT_KEYS: &[&str] = &["card", "op", "result"];
const S4000_RESULT_KEYS: &[&str] = &["card_type", "schema_version", "source_counter"];
const S4001_RESULT_SOURCE_COUNTER_KEYS: &[&str] = &["amount", "counter"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_MEGA_B_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires schema_version >= {MIN_W8_SINGLETONS_MEGA_B_SCHEMA_VERSION}, got {schema_version}"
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
// 1. galvanoth_upkeep_look_top_cast_instant_sorcery
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GalvanothUpkeepLookTopCastInstantSorcerySpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GalvanothUpkeepLookTopCastInstantSorcerySpec> {
    const OP: &str = "galvanoth_upkeep_look_top_cast_instant_sorcery";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K01_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K01_EXACT_KEYS:?}")));
    }
    let spec: GalvanothUpkeepLookTopCastInstantSorcerySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. opponent_turn_spell_suspend
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentTurnSpellSuspendSpec {
    pub op: String,
    pub origin_zone: String,
    pub schema_version: u32,
    pub source: String,
    pub spell_types: Vec<String>,
    pub time_counters: u32,
    pub turn_relation: String,
}

pub fn parse_opponent_turn_spell_suspend_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentTurnSpellSuspendSpec> {
    const OP: &str = "opponent_turn_spell_suspend";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K02_OPPONENT_TURN_SPELL_SUSPEND_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K02_OPPONENT_TURN_SPELL_SUSPEND_EXACT_KEYS:?}")));
    }
    let spec: OpponentTurnSpellSuspendSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.origin_zone, "origin_zone", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.source, "source", OP)?;
    if spec.spell_types.is_empty() {
        return Err(LoweringError::native(format!("`{OP}.spell_types` must not be empty")));
    }
    require_non_empty_str(&spec.turn_relation, "turn_relation", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. move_planeswalker_entry_loyalty_counter
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePlaneswalkerEntryLoyaltyCounterSpec {
    pub amount: u32,
    pub counter_name: String,
    pub from_ref: String,
    pub op: String,
    pub optional: bool,
    pub planeswalker_entry_loyalty_counter_version: u32,
    pub player: String,
    pub to_ref: String,
}

pub fn parse_move_planeswalker_entry_loyalty_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePlaneswalkerEntryLoyaltyCounterSpec> {
    const OP: &str = "move_planeswalker_entry_loyalty_counter";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K03_MOVE_PLANESWALKER_ENTRY_LOYALTY_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K03_MOVE_PLANESWALKER_ENTRY_LOYALTY_COUNTER_EXACT_KEYS:?}")));
    }
    let spec: MovePlaneswalkerEntryLoyaltyCounterSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.counter_name, "counter_name", OP)?;
    require_non_empty_str(&spec.from_ref, "from_ref", OP)?;
    if spec.planeswalker_entry_loyalty_counter_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported planeswalker_entry_loyalty_counter_version {}, expected 1", spec.planeswalker_entry_loyalty_counter_version)));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(&spec.to_ref, "to_ref", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. corrupted_opponent_reanimate
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorruptedOpponentReanimateCorruptedOpponentReanimateSpec {
    pub card_types: Vec<String>,
    pub controller: String,
    pub include_self_graveyard: bool,
    pub poison_threshold: u32,
    pub tapped: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CorruptedOpponentReanimateSpec {
    pub corrupted_opponent_check_version: u32,
    pub corrupted_opponent_reanimate: CorruptedOpponentReanimateCorruptedOpponentReanimateSpec,
    pub op: String,
    pub targets: String,
}

pub fn parse_corrupted_opponent_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CorruptedOpponentReanimateSpec> {
    const OP: &str = "corrupted_opponent_reanimate";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K04_CORRUPTED_OPPONENT_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K04_CORRUPTED_OPPONENT_REANIMATE_EXACT_KEYS:?}")));
    }
    let nested_400 = expect_object(&map["corrupted_opponent_reanimate"], "corrupted_opponent_reanimate")?;
    if !has_exact_keys(nested_400, S400_CORRUPTED_OPPONENT_REANIMATE_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.corrupted_opponent_reanimate` unexpected keys; expected {S400_CORRUPTED_OPPONENT_REANIMATE_KEYS:?}")));
    }
    let spec: CorruptedOpponentReanimateSpec = deserialize_strict(node, OP)?;
    if spec.corrupted_opponent_check_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported corrupted_opponent_check_version {}, expected 1", spec.corrupted_opponent_check_version)));
    }
    if spec.corrupted_opponent_reanimate.card_types.is_empty() {
        return Err(LoweringError::native(format!("`{OP}.corrupted_opponent_reanimate.card_types` must not be empty")));
    }
    require_non_empty_str(&spec.corrupted_opponent_reanimate.controller, "corrupted_opponent_reanimate.controller", OP)?;
    require_non_empty_str(&spec.targets, "targets", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. exile_graveyard_card_for_ghost_vacuum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileGraveyardCardForGhostVacuumSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_exile_graveyard_card_for_ghost_vacuum_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileGraveyardCardForGhostVacuumSpec> {
    const OP: &str = "exile_graveyard_card_for_ghost_vacuum";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K05_EXILE_GRAVEYARD_CARD_FOR_GHOST_VACUUM_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K05_EXILE_GRAVEYARD_CARD_FOR_GHOST_VACUUM_EXACT_KEYS:?}")));
    }
    let spec: ExileGraveyardCardForGhostVacuumSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. goblin_bangchuckers_coin_flip_burn
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GoblinBangchuckersCoinFlipBurnSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_goblin_bangchuckers_coin_flip_burn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GoblinBangchuckersCoinFlipBurnSpec> {
    const OP: &str = "goblin_bangchuckers_coin_flip_burn";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K06_GOBLIN_BANGCHUCKERS_COIN_FLIP_BURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K06_GOBLIN_BANGCHUCKERS_COIN_FLIP_BURN_EXACT_KEYS:?}")));
    }
    let spec: GoblinBangchuckersCoinFlipBurnSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. exchange_artifact_zones
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeArtifactZonesSpec {
    pub battlefield_card: String,
    pub graveyard_card: String,
    pub op: String,
    pub schema_version: u32,
}

pub fn parse_exchange_artifact_zones_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExchangeArtifactZonesSpec> {
    const OP: &str = "exchange_artifact_zones";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K07_EXCHANGE_ARTIFACT_ZONES_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K07_EXCHANGE_ARTIFACT_ZONES_EXACT_KEYS:?}")));
    }
    let spec: ExchangeArtifactZonesSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.battlefield_card, "battlefield_card", OP)?;
    require_non_empty_str(&spec.graveyard_card, "graveyard_card", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EachOpponentDamagedThisGameByNameLosesLifeGainedThisTurnEndStepCombatNameLifeLossSpec {
    pub controller: String,
    pub source_name: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EachOpponentDamagedThisGameByNameLosesLifeGainedThisTurnSpec {
    pub end_step_combat_name_life_loss: EachOpponentDamagedThisGameByNameLosesLifeGainedThisTurnEndStepCombatNameLifeLossSpec,
    pub end_step_combat_name_life_loss_version: u32,
    pub op: String,
}

pub fn parse_each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EachOpponentDamagedThisGameByNameLosesLifeGainedThisTurnSpec> {
    const OP: &str = "each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K08_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K08_EXACT_KEYS:?}")));
    }
    let nested_800 = expect_object(&map["end_step_combat_name_life_loss"], "end_step_combat_name_life_loss")?;
    if !has_exact_keys(nested_800, S800_END_STEP_COMBAT_NAME_LIFE_LOSS_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.end_step_combat_name_life_loss` unexpected keys; expected {S800_END_STEP_COMBAT_NAME_LIFE_LOSS_KEYS:?}")));
    }
    let spec: EachOpponentDamagedThisGameByNameLosesLifeGainedThisTurnSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.end_step_combat_name_life_loss.controller, "end_step_combat_name_life_loss.controller", OP)?;
    require_non_empty_str(&spec.end_step_combat_name_life_loss.source_name, "end_step_combat_name_life_loss.source_name", OP)?;
    if spec.end_step_combat_name_life_loss_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported end_step_combat_name_life_loss_version {}, expected 1", spec.end_step_combat_name_life_loss_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. etb_if_madness_paid_return_gy
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbIfMadnessPaidReturnGyEtbIfMadnessPaidReturnGySpec {
    pub card_filter: String,
    pub optional: bool,
    pub owner_relation: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbIfMadnessPaidReturnGySpec {
    pub etb_if_madness_paid_return_gy: EtbIfMadnessPaidReturnGyEtbIfMadnessPaidReturnGySpec,
    pub etb_if_madness_paid_return_gy_version: u32,
    pub op: String,
}

pub fn parse_etb_if_madness_paid_return_gy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbIfMadnessPaidReturnGySpec> {
    const OP: &str = "etb_if_madness_paid_return_gy";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K09_ETB_IF_MADNESS_PAID_RETURN_GY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K09_ETB_IF_MADNESS_PAID_RETURN_GY_EXACT_KEYS:?}")));
    }
    let nested_900 = expect_object(&map["etb_if_madness_paid_return_gy"], "etb_if_madness_paid_return_gy")?;
    if !has_exact_keys(nested_900, S900_ETB_IF_MADNESS_PAID_RETURN_GY_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.etb_if_madness_paid_return_gy` unexpected keys; expected {S900_ETB_IF_MADNESS_PAID_RETURN_GY_KEYS:?}")));
    }
    let spec: EtbIfMadnessPaidReturnGySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.etb_if_madness_paid_return_gy.card_filter, "etb_if_madness_paid_return_gy.card_filter", OP)?;
    require_non_empty_str(&spec.etb_if_madness_paid_return_gy.owner_relation, "etb_if_madness_paid_return_gy.owner_relation", OP)?;
    if spec.etb_if_madness_paid_return_gy_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported etb_if_madness_paid_return_gy_version {}, expected 1", spec.etb_if_madness_paid_return_gy_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. create_tokens_per_opponent_less_life
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokensPerOpponentLessLifeSpec {
    pub color: String,
    pub name: String,
    pub op: String,
    pub player: String,
    pub power: String,
    pub schema_version: u32,
    pub subtype: String,
    pub toughness: String,
}

pub fn parse_create_tokens_per_opponent_less_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokensPerOpponentLessLifeSpec> {
    const OP: &str = "create_tokens_per_opponent_less_life";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K10_CREATE_TOKENS_PER_OPPONENT_LESS_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K10_CREATE_TOKENS_PER_OPPONENT_LESS_LIFE_EXACT_KEYS:?}")));
    }
    let spec: CreateTokensPerOpponentLessLifeSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.color, "color", OP)?;
    require_non_empty_str(&spec.name, "name", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(&spec.power, "power", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.subtype, "subtype", OP)?;
    require_non_empty_str(&spec.toughness, "toughness", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 11. grim_contest_toughness_mutual_damage
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrimContestToughnessMutualDamageSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_grim_contest_toughness_mutual_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrimContestToughnessMutualDamageSpec> {
    const OP: &str = "grim_contest_toughness_mutual_damage";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K11_GRIM_CONTEST_TOUGHNESS_MUTUAL_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K11_GRIM_CONTEST_TOUGHNESS_MUTUAL_DAMAGE_EXACT_KEYS:?}")));
    }
    let spec: GrimContestToughnessMutualDamageSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 12. mill_and_repeat_token_on_subtype
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillAndRepeatTokenOnSubtypeTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u32,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillAndRepeatTokenOnSubtypeTokenSpec {
    pub characteristics: MillAndRepeatTokenOnSubtypeTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillAndRepeatTokenOnSubtypeSpec {
    pub op: String,
    pub schema_version: u32,
    pub subtype: String,
    pub token: MillAndRepeatTokenOnSubtypeTokenSpec,
}

pub fn parse_mill_and_repeat_token_on_subtype_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillAndRepeatTokenOnSubtypeSpec> {
    const OP: &str = "mill_and_repeat_token_on_subtype";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K12_MILL_AND_REPEAT_TOKEN_ON_SUBTYPE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K12_MILL_AND_REPEAT_TOKEN_ON_SUBTYPE_EXACT_KEYS:?}")));
    }
    let nested_1200 = expect_object(&map["token"], "token")?;
    if !has_exact_keys(nested_1200, S1200_TOKEN_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.token` unexpected keys; expected {S1200_TOKEN_KEYS:?}")));
    }
    let nested_1201 = expect_object(&nested_1200["characteristics"], "token.characteristics")?;
    if !has_exact_keys(nested_1201, S1201_TOKEN_CHARACTERISTICS_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.token.characteristics` unexpected keys; expected {S1201_TOKEN_CHARACTERISTICS_KEYS:?}")));
    }
    let spec: MillAndRepeatTokenOnSubtypeSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.subtype, "subtype", OP)?;
    if spec.token.characteristics.colors.is_empty() {
        return Err(LoweringError::native(format!("`{OP}.token.characteristics.colors` must not be empty")));
    }
    if spec.token.characteristics.literal_token_name_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported token.characteristics.literal_token_name_version {}, expected 1", spec.token.characteristics.literal_token_name_version)));
    }
    require_non_empty_str(&spec.token.characteristics.power, "token.characteristics.power", OP)?;
    require_non_empty_str(&spec.token.characteristics.toughness, "token.characteristics.toughness", OP)?;
    require_non_empty_str(&spec.token.characteristics.type_line, "token.characteristics.type_line", OP)?;
    require_non_empty_str(&spec.token.controller, "token.controller", OP)?;
    require_non_empty_str(&spec.token.name, "token.name", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 13. gruul_ragebeast_etb_fight
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GruulRagebeastEtbFightSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_gruul_ragebeast_etb_fight_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GruulRagebeastEtbFightSpec> {
    const OP: &str = "gruul_ragebeast_etb_fight";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K13_GRUUL_RAGEBEAST_ETB_FIGHT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K13_GRUUL_RAGEBEAST_ETB_FIGHT_EXACT_KEYS:?}")));
    }
    let spec: GruulRagebeastEtbFightSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 14. entered_this_turn_counters_draw
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnteredThisTurnCountersDrawSpec {
    pub op: String,
}

pub fn parse_entered_this_turn_counters_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EnteredThisTurnCountersDrawSpec> {
    const OP: &str = "entered_this_turn_counters_draw";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K14_ENTERED_THIS_TURN_COUNTERS_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K14_ENTERED_THIS_TURN_COUNTERS_DRAW_EXACT_KEYS:?}")));
    }
    deserialize_strict(node, OP)
}

// ---------------------------------------------------------------------------
// 15. gutter_grime_death_slime_token
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GutterGrimeDeathSlimeTokenSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_gutter_grime_death_slime_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GutterGrimeDeathSlimeTokenSpec> {
    const OP: &str = "gutter_grime_death_slime_token";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K15_GUTTER_GRIME_DEATH_SLIME_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K15_GUTTER_GRIME_DEATH_SLIME_TOKEN_EXACT_KEYS:?}")));
    }
    let spec: GutterGrimeDeathSlimeTokenSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 16. paid_discarded_creature_zombie_copy
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidDiscardedCreatureZombieCopySpec {
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_paid_discarded_creature_zombie_copy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PaidDiscardedCreatureZombieCopySpec> {
    const OP: &str = "paid_discarded_creature_zombie_copy";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K16_PAID_DISCARDED_CREATURE_ZOMBIE_COPY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K16_PAID_DISCARDED_CREATURE_ZOMBIE_COPY_EXACT_KEYS:?}")));
    }
    let spec: PaidDiscardedCreatureZombieCopySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 17. offer_creature_sacrifice_return_monarch
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferCreatureSacrificeReturnMonarchSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_offer_creature_sacrifice_return_monarch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferCreatureSacrificeReturnMonarchSpec> {
    const OP: &str = "offer_creature_sacrifice_return_monarch";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K17_OFFER_CREATURE_SACRIFICE_RETURN_MONARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K17_OFFER_CREATURE_SACRIFICE_RETURN_MONARCH_EXACT_KEYS:?}")));
    }
    let spec: OfferCreatureSacrificeReturnMonarchSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 18. choose_controlled_attachment_set
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseControlledAttachmentSetSpec {
    pub op: String,
    pub schema_version: u32,
    pub target: String,
}

pub fn parse_choose_controlled_attachment_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseControlledAttachmentSetSpec> {
    const OP: &str = "choose_controlled_attachment_set";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K18_CHOOSE_CONTROLLED_ATTACHMENT_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K18_CHOOSE_CONTROLLED_ATTACHMENT_SET_EXACT_KEYS:?}")));
    }
    let spec: ChooseControlledAttachmentSetSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 2 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 2", spec.schema_version)));
    }
    require_non_empty_str(&spec.target, "target", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 19. return_grouped_library_lands_tapped
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGroupedLibraryLandsTappedSpec {
    pub arrivals: String,
    pub graveyard_owner: String,
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_return_grouped_library_lands_tapped_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGroupedLibraryLandsTappedSpec> {
    const OP: &str = "return_grouped_library_lands_tapped";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K19_RETURN_GROUPED_LIBRARY_LANDS_TAPPED_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K19_RETURN_GROUPED_LIBRARY_LANDS_TAPPED_EXACT_KEYS:?}")));
    }
    let spec: ReturnGroupedLibraryLandsTappedSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.arrivals, "arrivals", OP)?;
    require_non_empty_str(&spec.graveyard_owner, "graveyard_owner", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 20. reveal_until_optional_shrine_entry
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilOptionalShrineEntrySpec {
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_reveal_until_optional_shrine_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealUntilOptionalShrineEntrySpec> {
    const OP: &str = "reveal_until_optional_shrine_entry";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K20_REVEAL_UNTIL_OPTIONAL_SHRINE_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K20_REVEAL_UNTIL_OPTIONAL_SHRINE_ENTRY_EXACT_KEYS:?}")));
    }
    let spec: RevealUntilOptionalShrineEntrySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 21. cast_paid_attack_graveyard_spell
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastPaidAttackGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owner_relation: String,
    pub paid_relative_cast_counter_version: u32,
    pub player: String,
}

pub fn parse_cast_paid_attack_graveyard_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastPaidAttackGraveyardSpellSpec> {
    const OP: &str = "cast_paid_attack_graveyard_spell";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K21_CAST_PAID_ATTACK_GRAVEYARD_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K21_CAST_PAID_ATTACK_GRAVEYARD_SPELL_EXACT_KEYS:?}")));
    }
    let spec: CastPaidAttackGraveyardSpellSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    require_non_empty_str(&spec.owner_relation, "owner_relation", OP)?;
    if spec.paid_relative_cast_counter_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported paid_relative_cast_counter_version {}, expected 1", spec.paid_relative_cast_counter_version)));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 22. return_cycling_permanent_cards_from_graveyard
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnCyclingPermanentCardsFromGraveyardCyclingGyBatchReturnSpec {
    pub controller: String,
    pub destination: String,
    pub min_targets: u32,
    pub owner_relation: String,
    pub require_cast: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnCyclingPermanentCardsFromGraveyardSpec {
    pub cycling_gy_batch_return: ReturnCyclingPermanentCardsFromGraveyardCyclingGyBatchReturnSpec,
    pub cycling_gy_batch_return_version: u32,
    pub op: String,
}

pub fn parse_return_cycling_permanent_cards_from_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnCyclingPermanentCardsFromGraveyardSpec> {
    const OP: &str = "return_cycling_permanent_cards_from_graveyard";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K22_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K22_EXACT_KEYS:?}")));
    }
    let nested_2200 = expect_object(&map["cycling_gy_batch_return"], "cycling_gy_batch_return")?;
    if !has_exact_keys(nested_2200, S2200_CYCLING_GY_BATCH_RETURN_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.cycling_gy_batch_return` unexpected keys; expected {S2200_CYCLING_GY_BATCH_RETURN_KEYS:?}")));
    }
    let spec: ReturnCyclingPermanentCardsFromGraveyardSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.cycling_gy_batch_return.controller, "cycling_gy_batch_return.controller", OP)?;
    require_non_empty_str(&spec.cycling_gy_batch_return.destination, "cycling_gy_batch_return.destination", OP)?;
    require_non_empty_str(&spec.cycling_gy_batch_return.owner_relation, "cycling_gy_batch_return.owner_relation", OP)?;
    if spec.cycling_gy_batch_return_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported cycling_gy_batch_return_version {}, expected 1", spec.cycling_gy_batch_return_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 23. hex_parasite_counter_strip_pump
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HexParasiteCounterStripPumpSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_hex_parasite_counter_strip_pump_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<HexParasiteCounterStripPumpSpec> {
    const OP: &str = "hex_parasite_counter_strip_pump";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K23_HEX_PARASITE_COUNTER_STRIP_PUMP_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K23_HEX_PARASITE_COUNTER_STRIP_PUMP_EXACT_KEYS:?}")));
    }
    let spec: HexParasiteCounterStripPumpSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 24. exile_death_then_create_linked_copy
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileDeathThenCreateLinkedCopyReturnAbilityValueSpec {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: u32,
    pub semantic_key: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileDeathThenCreateLinkedCopyReturnAbilitySpec {
    pub kind: String,
    pub value: ExileDeathThenCreateLinkedCopyReturnAbilityValueSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileDeathThenCreateLinkedCopySpec {
    pub op: String,
    pub return_ability: ExileDeathThenCreateLinkedCopyReturnAbilitySpec,
    pub schema_version: u32,
}

pub fn parse_exile_death_then_create_linked_copy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileDeathThenCreateLinkedCopySpec> {
    const OP: &str = "exile_death_then_create_linked_copy";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K24_EXILE_DEATH_THEN_CREATE_LINKED_COPY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K24_EXILE_DEATH_THEN_CREATE_LINKED_COPY_EXACT_KEYS:?}")));
    }
    let nested_2400 = expect_object(&map["return_ability"], "return_ability")?;
    if !has_exact_keys(nested_2400, S2400_RETURN_ABILITY_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.return_ability` unexpected keys; expected {S2400_RETURN_ABILITY_KEYS:?}")));
    }
    let nested_2401 = expect_object(&nested_2400["value"], "return_ability.value")?;
    if !has_exact_keys(nested_2401, S2401_RETURN_ABILITY_VALUE_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.return_ability.value` unexpected keys; expected {S2401_RETURN_ABILITY_VALUE_KEYS:?}")));
    }
    let spec: ExileDeathThenCreateLinkedCopySpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.return_ability.kind, "return_ability.kind", OP)?;
    require_non_empty_str(&spec.return_ability.value.ability_id, "return_ability.value.ability_id", OP)?;
    require_non_empty_str(&spec.return_ability.value.event, "return_ability.value.event", OP)?;
    require_non_empty_str(&spec.return_ability.value.label, "return_ability.value.label", OP)?;
    if spec.return_ability.value.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported return_ability.value.schema_version {}, expected 1", spec.return_ability.value.schema_version)));
    }
    require_non_empty_str(&spec.return_ability.value.semantic_key, "return_ability.value.semantic_key", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 25. hostile_negotiations_piles
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HostileNegotiationsPilesSpec {
    pub controller: String,
    pub life_loss: u32,
    pub op: String,
    pub pile_size: u32,
    pub player: String,
    pub schema_version: u32,
    pub stage: String,
}

pub fn parse_hostile_negotiations_piles_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<HostileNegotiationsPilesSpec> {
    const OP: &str = "hostile_negotiations_piles";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K25_HOSTILE_NEGOTIATIONS_PILES_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K25_HOSTILE_NEGOTIATIONS_PILES_EXACT_KEYS:?}")));
    }
    let spec: HostileNegotiationsPilesSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.controller, "controller", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.stage, "stage", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 26. draw_unless_opponent_sacrifice_or_pay_life
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawUnlessOpponentSacrificeOrPayLifeSpec {
    pub draw_count: u32,
    pub drawer: String,
    pub life_amount: u32,
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_draw_unless_opponent_sacrifice_or_pay_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawUnlessOpponentSacrificeOrPayLifeSpec> {
    const OP: &str = "draw_unless_opponent_sacrifice_or_pay_life";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K26_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K26_EXACT_KEYS:?}")));
    }
    let spec: DrawUnlessOpponentSacrificeOrPayLifeSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.drawer, "drawer", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 27. choose_directional_donations
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDirectionalDonationsSpec {
    pub direction: String,
    pub directional_donation_version: u32,
    pub op: String,
    pub player: String,
}

pub fn parse_choose_directional_donations_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDirectionalDonationsSpec> {
    const OP: &str = "choose_directional_donations";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K27_CHOOSE_DIRECTIONAL_DONATIONS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K27_CHOOSE_DIRECTIONAL_DONATIONS_EXACT_KEYS:?}")));
    }
    let spec: ChooseDirectionalDonationsSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.direction, "direction", OP)?;
    if spec.directional_donation_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported directional_donation_version {}, expected 1", spec.directional_donation_version)));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 28. into_the_wilds_upkeep_top_land
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntoTheWildsUpkeepTopLandSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_into_the_wilds_upkeep_top_land_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntoTheWildsUpkeepTopLandSpec> {
    const OP: &str = "into_the_wilds_upkeep_top_land";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K28_INTO_THE_WILDS_UPKEEP_TOP_LAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K28_INTO_THE_WILDS_UPKEEP_TOP_LAND_EXACT_KEYS:?}")));
    }
    let spec: IntoTheWildsUpkeepTopLandSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 29. choose_budgeted_hand_graveyard_cast
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseBudgetedHandGraveyardCastSpec {
    pub cast_limit: u32,
    pub mana_value_limit: u32,
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_choose_budgeted_hand_graveyard_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseBudgetedHandGraveyardCastSpec> {
    const OP: &str = "choose_budgeted_hand_graveyard_cast";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K29_CHOOSE_BUDGETED_HAND_GRAVEYARD_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K29_CHOOSE_BUDGETED_HAND_GRAVEYARD_CAST_EXACT_KEYS:?}")));
    }
    let spec: ChooseBudgetedHandGraveyardCastSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 30. offer_player_counter_allocation
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferPlayerCounterAllocationSpec {
    pub op: String,
    pub schema_version: u32,
    pub target: String,
}

pub fn parse_offer_player_counter_allocation_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferPlayerCounterAllocationSpec> {
    const OP: &str = "offer_player_counter_allocation";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K30_OFFER_PLAYER_COUNTER_ALLOCATION_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K30_OFFER_PLAYER_COUNTER_ALLOCATION_EXACT_KEYS:?}")));
    }
    let spec: OfferPlayerCounterAllocationSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    require_non_empty_str(&spec.target, "target", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 31. legendary_hand_cast_revealed_prefix
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LegendaryHandCastRevealedPrefixSpec {
    pub op: String,
    pub schema_version: u32,
}

pub fn parse_legendary_hand_cast_revealed_prefix_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LegendaryHandCastRevealedPrefixSpec> {
    const OP: &str = "legendary_hand_cast_revealed_prefix";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K31_LEGENDARY_HAND_CAST_REVEALED_PREFIX_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K31_LEGENDARY_HAND_CAST_REVEALED_PREFIX_EXACT_KEYS:?}")));
    }
    let spec: LegendaryHandCastRevealedPrefixSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 32. variable_kicker_etb_counters
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableKickerEtbCountersVariableKickerEffectSpec {
    pub counter_name: String,
    pub kind: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableKickerEtbCountersSpec {
    pub op: String,
    pub variable_kicker_effect: VariableKickerEtbCountersVariableKickerEffectSpec,
    pub variable_kicker_effects_version: u32,
}

pub fn parse_variable_kicker_etb_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<VariableKickerEtbCountersSpec> {
    const OP: &str = "variable_kicker_etb_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K32_VARIABLE_KICKER_ETB_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K32_VARIABLE_KICKER_ETB_COUNTERS_EXACT_KEYS:?}")));
    }
    let nested_3200 = expect_object(&map["variable_kicker_effect"], "variable_kicker_effect")?;
    if !has_exact_keys(nested_3200, S3200_VARIABLE_KICKER_EFFECT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.variable_kicker_effect` unexpected keys; expected {S3200_VARIABLE_KICKER_EFFECT_KEYS:?}")));
    }
    let spec: VariableKickerEtbCountersSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.variable_kicker_effect.counter_name, "variable_kicker_effect.counter_name", OP)?;
    require_non_empty_str(&spec.variable_kicker_effect.kind, "variable_kicker_effect.kind", OP)?;
    if spec.variable_kicker_effects_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported variable_kicker_effects_version {}, expected 1", spec.variable_kicker_effects_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 33. attacker_controller_draw_lose_life
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackerControllerDrawLoseLifeSpec {
    pub attacker: String,
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_attacker_controller_draw_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttackerControllerDrawLoseLifeSpec> {
    const OP: &str = "attacker_controller_draw_lose_life";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K33_ATTACKER_CONTROLLER_DRAW_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K33_ATTACKER_CONTROLLER_DRAW_LOSE_LIFE_EXACT_KEYS:?}")));
    }
    let spec: AttackerControllerDrawLoseLifeSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.attacker, "attacker", OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 34. sacrifice_if_present
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeIfPresentSpec {
    pub card: String,
    pub op: String,
    pub source_time_reward: String,
}

pub fn parse_sacrifice_if_present_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SacrificeIfPresentSpec> {
    const OP: &str = "sacrifice_if_present";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K34_SACRIFICE_IF_PRESENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K34_SACRIFICE_IF_PRESENT_EXACT_KEYS:?}")));
    }
    let spec: SacrificeIfPresentSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    require_non_empty_str(&spec.source_time_reward, "source_time_reward", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 35. detain_permanents
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DetainPermanentsSpec {
    pub maximum_mana_value: u32,
    pub op: String,
    pub schema_version: u32,
}

pub fn parse_detain_permanents_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DetainPermanentsSpec> {
    const OP: &str = "detain_permanents";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K35_DETAIN_PERMANENTS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K35_DETAIN_PERMANENTS_EXACT_KEYS:?}")));
    }
    let spec: DetainPermanentsSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported schema_version {}, expected 1", spec.schema_version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 36. leyline_phantom_combat_damage_return_to_hand
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LeylinePhantomCombatDamageReturnToHandSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_leyline_phantom_combat_damage_return_to_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LeylinePhantomCombatDamageReturnToHandSpec> {
    const OP: &str = "leyline_phantom_combat_damage_return_to_hand";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K36_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K36_EXACT_KEYS:?}")));
    }
    let spec: LeylinePhantomCombatDamageReturnToHandSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 37. life_of_the_party_etb_goad_copies
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeOfThePartyEtbGoadCopiesSpec {
    pub op: String,
    pub player: String,
    pub version: u32,
}

pub fn parse_life_of_the_party_etb_goad_copies_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeOfThePartyEtbGoadCopiesSpec> {
    const OP: &str = "life_of_the_party_etb_goad_copies";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K37_LIFE_OF_THE_PARTY_ETB_GOAD_COPIES_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K37_LIFE_OF_THE_PARTY_ETB_GOAD_COPIES_EXACT_KEYS:?}")));
    }
    let spec: LifeOfThePartyEtbGoadCopiesSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!("`{OP}` unsupported version {}, expected 1", spec.version)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 38. mill_x_target_player_loses_2_per_creature
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillXTargetPlayerLoses2PerCreatureSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_mill_x_target_player_loses_2_per_creature_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillXTargetPlayerLoses2PerCreatureSpec> {
    const OP: &str = "mill_x_target_player_loses_2_per_creature";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K38_MILL_X_TARGET_PLAYER_LOSES_2_PER_CREATURE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K38_MILL_X_TARGET_PLAYER_LOSES_2_PER_CREATURE_EXACT_KEYS:?}")));
    }
    let spec: MillXTargetPlayerLoses2PerCreatureSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 39. grant_turn_subtype_graveyard_cast_permission
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTurnSubtypeGraveyardCastPermissionSpec {
    pub loyalty_delta: i32,
    pub op: String,
    pub player: String,
    pub subtype: String,
}

pub fn parse_grant_turn_subtype_graveyard_cast_permission_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantTurnSubtypeGraveyardCastPermissionSpec> {
    const OP: &str = "grant_turn_subtype_graveyard_cast_permission";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K39_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K39_EXACT_KEYS:?}")));
    }
    let spec: GrantTurnSubtypeGraveyardCastPermissionSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(&spec.subtype, "subtype", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 40. exile_public_graveyard_card_result
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardResultResultSourceCounterSpec {
    pub amount: u32,
    pub counter: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardResultResultSpec {
    pub card_type: String,
    pub schema_version: u32,
    pub source_counter: ExilePublicGraveyardCardResultResultSourceCounterSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardResultSpec {
    pub card: String,
    pub op: String,
    pub result: ExilePublicGraveyardCardResultResultSpec,
}

pub fn parse_exile_public_graveyard_card_result_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePublicGraveyardCardResultSpec> {
    const OP: &str = "exile_public_graveyard_card_result";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K40_EXILE_PUBLIC_GRAVEYARD_CARD_RESULT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K40_EXILE_PUBLIC_GRAVEYARD_CARD_RESULT_EXACT_KEYS:?}")));
    }
    let nested_4000 = expect_object(&map["result"], "result")?;
    if !has_exact_keys(nested_4000, S4000_RESULT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.result` unexpected keys; expected {S4000_RESULT_KEYS:?}")));
    }
    let nested_4001 = expect_object(&nested_4000["source_counter"], "result.source_counter")?;
    if !has_exact_keys(nested_4001, S4001_RESULT_SOURCE_COUNTER_KEYS) {
        return Err(LoweringError::native(format!("`{OP}.result.source_counter` unexpected keys; expected {S4001_RESULT_SOURCE_COUNTER_KEYS:?}")));
    }
    let spec: ExilePublicGraveyardCardResultSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.card, "card", OP)?;
    require_non_empty_str(&spec.result.card_type, "result.card_type", OP)?;
    if spec.result.schema_version != 2 {
        return Err(LoweringError::native(format!("`{OP}` unsupported result.schema_version {}, expected 2", spec.result.schema_version)));
    }
    require_non_empty_str(&spec.result.source_counter.counter, "result.source_counter.counter", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (10 tests covering all 40 singleton parsers + rejects)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let p0 = json!({ "op": "galvanoth_upkeep_look_top_cast_instant_sorcery", "player": "$controller", "version": 1 });
        assert!(parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(5, &p0).is_err());
        let p0_extra = json!({ "op": "galvanoth_upkeep_look_top_cast_instant_sorcery", "player": "$controller", "version": 1, "extra": true });
        assert!(parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(6, &p0_extra).is_err());

        let p_bare = json!({ "op": "entered_this_turn_counters_draw", "extra": 1 });
        assert!(parse_entered_this_turn_counters_draw_spec(6, &p_bare).is_err());
        assert!(parse_entered_this_turn_counters_draw_spec(5, &json!({ "op": "entered_this_turn_counters_draw" })).is_err());

        let p_nested = json!({
            "card": "$target.0",
            "op": "exile_public_graveyard_card_result",
            "result": { "card_type": "permanent", "schema_version": 2, "source_counter": { "amount": 1, "counter": "+1/+1", "bad": 1 } }
        });
        assert!(parse_exile_public_graveyard_card_result_spec(6, &p_nested).is_err());

        let p_bad_ver = json!({ "op": "detain_permanents", "maximum_mana_value": 4, "schema_version": 99 });
        assert!(parse_detain_permanents_spec(6, &p_bad_ver).is_err());
    }

    #[test]
    fn parses_group_01_to_04() {
        let n1 = json!({
            "op": "galvanoth_upkeep_look_top_cast_instant_sorcery",
            "player": "$controller",
            "version": 1
        });
        let s1 = parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(6, &n1).expect("galvanoth_upkeep_look_top_cast_instant_sorcery");
        assert_eq!(s1.op, "galvanoth_upkeep_look_top_cast_instant_sorcery");
        let n2 = json!({
            "op": "opponent_turn_spell_suspend",
            "origin_zone": "hand",
            "schema_version": 1,
            "source": "$source",
            "spell_types": ["instant", "sorcery"],
            "time_counters": 3,
            "turn_relation": "opponent_turn"
        });
        let s2 = parse_opponent_turn_spell_suspend_spec(6, &n2).expect("opponent_turn_spell_suspend");
        assert_eq!(s2.op, "opponent_turn_spell_suspend");
        let n3 = json!({
            "amount": 1,
            "counter_name": "loyalty",
            "from_ref": "$source",
            "op": "move_planeswalker_entry_loyalty_counter",
            "optional": true,
            "planeswalker_entry_loyalty_counter_version": 1,
            "player": "$controller",
            "to_ref": "$context.card"
        });
        let s3 = parse_move_planeswalker_entry_loyalty_counter_spec(6, &n3).expect("move_planeswalker_entry_loyalty_counter");
        assert_eq!(s3.op, "move_planeswalker_entry_loyalty_counter");
        let n4 = json!({
            "corrupted_opponent_check_version": 1,
            "corrupted_opponent_reanimate": {
                "card_types": ["creature"],
                "controller": "$controller",
                "include_self_graveyard": true,
                "poison_threshold": 3,
                "tapped": false
            },
            "op": "corrupted_opponent_reanimate",
            "targets": "$targets"
        });
        let s4 = parse_corrupted_opponent_reanimate_spec(6, &n4).expect("corrupted_opponent_reanimate");
        assert_eq!(s4.op, "corrupted_opponent_reanimate");
    }

    #[test]
    fn parses_group_05_to_09() {
        let n5 = json!({
            "card": "$target.0",
            "op": "exile_graveyard_card_for_ghost_vacuum"
        });
        let s5 = parse_exile_graveyard_card_for_ghost_vacuum_spec(6, &n5).expect("exile_graveyard_card_for_ghost_vacuum");
        assert_eq!(s5.op, "exile_graveyard_card_for_ghost_vacuum");
        let n6 = json!({
            "op": "goblin_bangchuckers_coin_flip_burn",
            "player": "$controller",
            "version": 1
        });
        let s6 = parse_goblin_bangchuckers_coin_flip_burn_spec(6, &n6).expect("goblin_bangchuckers_coin_flip_burn");
        assert_eq!(s6.op, "goblin_bangchuckers_coin_flip_burn");
        let n7 = json!({
            "battlefield_card": "$target.0",
            "graveyard_card": "$target.1",
            "op": "exchange_artifact_zones",
            "schema_version": 1
        });
        let s7 = parse_exchange_artifact_zones_spec(6, &n7).expect("exchange_artifact_zones");
        assert_eq!(s7.op, "exchange_artifact_zones");
        let n8 = json!({
            "end_step_combat_name_life_loss": {
                "controller": "$controller",
                "source_name": "Gollum, Obsessed Stalker"
            },
            "end_step_combat_name_life_loss_version": 1,
            "op": "each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn"
        });
        let s8 = parse_each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn_spec(6, &n8).expect("each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn");
        assert_eq!(s8.op, "each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn");
        let n9 = json!({
            "etb_if_madness_paid_return_gy": {
                "card_filter": "creature",
                "optional": true,
                "owner_relation": "any"
            },
            "etb_if_madness_paid_return_gy_version": 1,
            "op": "etb_if_madness_paid_return_gy"
        });
        let s9 = parse_etb_if_madness_paid_return_gy_spec(6, &n9).expect("etb_if_madness_paid_return_gy");
        assert_eq!(s9.op, "etb_if_madness_paid_return_gy");
    }

    #[test]
    fn parses_group_10_to_14() {
        let n10 = json!({
            "color": "B",
            "name": "Plaguebearer of Nurgle",
            "op": "create_tokens_per_opponent_less_life",
            "player": "$controller",
            "power": "1",
            "schema_version": 1,
            "subtype": "Demon",
            "toughness": "3"
        });
        let s10 = parse_create_tokens_per_opponent_less_life_spec(6, &n10).expect("create_tokens_per_opponent_less_life");
        assert_eq!(s10.op, "create_tokens_per_opponent_less_life");
        let n11 = json!({
            "op": "grim_contest_toughness_mutual_damage",
            "player": "$controller"
        });
        let s11 = parse_grim_contest_toughness_mutual_damage_spec(6, &n11).expect("grim_contest_toughness_mutual_damage");
        assert_eq!(s11.op, "grim_contest_toughness_mutual_damage");
        let n12 = json!({
            "op": "mill_and_repeat_token_on_subtype",
            "schema_version": 1,
            "subtype": "insect",
            "token": {
                "characteristics": {
                    "colors": ["B", "G"],
                    "literal_token_name_version": 1,
                    "power": "1",
                    "toughness": "1",
                    "type_line": "Token Creature — Insect"
                },
                "controller": "$controller",
                "name": "Insect Token",
                "op": "create_token",
                "quantity": 1
            }
        });
        let s12 = parse_mill_and_repeat_token_on_subtype_spec(6, &n12).expect("mill_and_repeat_token_on_subtype");
        assert_eq!(s12.op, "mill_and_repeat_token_on_subtype");
        let n13 = json!({
            "op": "gruul_ragebeast_etb_fight",
            "player": "$controller",
            "version": 1
        });
        let s13 = parse_gruul_ragebeast_etb_fight_spec(6, &n13).expect("gruul_ragebeast_etb_fight");
        assert_eq!(s13.op, "gruul_ragebeast_etb_fight");
        let n14 = json!({
            "op": "entered_this_turn_counters_draw"
        });
        let s14 = parse_entered_this_turn_counters_draw_spec(6, &n14).expect("entered_this_turn_counters_draw");
        assert_eq!(s14.op, "entered_this_turn_counters_draw");
    }

    #[test]
    fn parses_group_15_to_19() {
        let n15 = json!({
            "op": "gutter_grime_death_slime_token",
            "player": "$controller",
            "version": 1
        });
        let s15 = parse_gutter_grime_death_slime_token_spec(6, &n15).expect("gutter_grime_death_slime_token");
        assert_eq!(s15.op, "gutter_grime_death_slime_token");
        let n16 = json!({
            "op": "paid_discarded_creature_zombie_copy",
            "player": "$controller",
            "schema_version": 1
        });
        let s16 = parse_paid_discarded_creature_zombie_copy_spec(6, &n16).expect("paid_discarded_creature_zombie_copy");
        assert_eq!(s16.op, "paid_discarded_creature_zombie_copy");
        let n17 = json!({
            "op": "offer_creature_sacrifice_return_monarch",
            "player": "$controller",
            "schema_version": 1
        });
        let s17 = parse_offer_creature_sacrifice_return_monarch_spec(6, &n17).expect("offer_creature_sacrifice_return_monarch");
        assert_eq!(s17.op, "offer_creature_sacrifice_return_monarch");
        let n18 = json!({
            "op": "choose_controlled_attachment_set",
            "schema_version": 2,
            "target": "$source.zone_object"
        });
        let s18 = parse_choose_controlled_attachment_set_spec(6, &n18).expect("choose_controlled_attachment_set");
        assert_eq!(s18.op, "choose_controlled_attachment_set");
        let n19 = json!({
            "arrivals": "$context.library_land_arrivals",
            "graveyard_owner": "$context.owner",
            "op": "return_grouped_library_lands_tapped",
            "player": "$controller",
            "schema_version": 1
        });
        let s19 = parse_return_grouped_library_lands_tapped_spec(6, &n19).expect("return_grouped_library_lands_tapped");
        assert_eq!(s19.op, "return_grouped_library_lands_tapped");
    }

    #[test]
    fn parses_group_20_to_24() {
        let n20 = json!({
            "op": "reveal_until_optional_shrine_entry",
            "player": "$controller",
            "schema_version": 1
        });
        let s20 = parse_reveal_until_optional_shrine_entry_spec(6, &n20).expect("reveal_until_optional_shrine_entry");
        assert_eq!(s20.op, "reveal_until_optional_shrine_entry");
        let n21 = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_paid_attack_graveyard_spell",
            "owner_relation": "you",
            "paid_relative_cast_counter_version": 1,
            "player": "$controller"
        });
        let s21 = parse_cast_paid_attack_graveyard_spell_spec(6, &n21).expect("cast_paid_attack_graveyard_spell");
        assert_eq!(s21.op, "cast_paid_attack_graveyard_spell");
        let n22 = json!({
            "cycling_gy_batch_return": {
                "controller": "$controller",
                "destination": "battlefield",
                "min_targets": 0,
                "owner_relation": "you",
                "require_cast": true
            },
            "cycling_gy_batch_return_version": 1,
            "op": "return_cycling_permanent_cards_from_graveyard"
        });
        let s22 = parse_return_cycling_permanent_cards_from_graveyard_spec(6, &n22).expect("return_cycling_permanent_cards_from_graveyard");
        assert_eq!(s22.op, "return_cycling_permanent_cards_from_graveyard");
        let n23 = json!({
            "op": "hex_parasite_counter_strip_pump",
            "player": "$controller",
            "version": 1
        });
        let s23 = parse_hex_parasite_counter_strip_pump_spec(6, &n23).expect("hex_parasite_counter_strip_pump");
        assert_eq!(s23.op, "hex_parasite_counter_strip_pump");
        let n24 = json!({
            "op": "exile_death_then_create_linked_copy",
            "return_ability": {
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n2:granted:token:1",
                    "event": "permanent.leave.self",
                    "label": "When this token leaves the battlefield, return the exiled card to its owner's graveyard.",
                    "schema_version": 1,
                    "semantic_key": "663d451b-f848-41cc-b541-0c6fe37d3d54:trigger:front:n2:granted:token:1"
                }
            },
            "schema_version": 1
        });
        let s24 = parse_exile_death_then_create_linked_copy_spec(6, &n24).expect("exile_death_then_create_linked_copy");
        assert_eq!(s24.op, "exile_death_then_create_linked_copy");
    }

    #[test]
    fn parses_group_25_to_29() {
        let n25 = json!({
            "controller": "$controller",
            "life_loss": 3,
            "op": "hostile_negotiations_piles",
            "pile_size": 3,
            "player": "$controller",
            "schema_version": 1,
            "stage": "start"
        });
        let s25 = parse_hostile_negotiations_piles_spec(6, &n25).expect("hostile_negotiations_piles");
        assert_eq!(s25.op, "hostile_negotiations_piles");
        let n26 = json!({
            "draw_count": 1,
            "drawer": "$controller",
            "life_amount": 3,
            "op": "draw_unless_opponent_sacrifice_or_pay_life",
            "player": "$target.0",
            "schema_version": 1
        });
        let s26 = parse_draw_unless_opponent_sacrifice_or_pay_life_spec(6, &n26).expect("draw_unless_opponent_sacrifice_or_pay_life");
        assert_eq!(s26.op, "draw_unless_opponent_sacrifice_or_pay_life");
        let n27 = json!({
            "direction": "right",
            "directional_donation_version": 1,
            "op": "choose_directional_donations",
            "player": "$controller"
        });
        let s27 = parse_choose_directional_donations_spec(6, &n27).expect("choose_directional_donations");
        assert_eq!(s27.op, "choose_directional_donations");
        let n28 = json!({
            "op": "into_the_wilds_upkeep_top_land",
            "player": "$controller",
            "version": 1
        });
        let s28 = parse_into_the_wilds_upkeep_top_land_spec(6, &n28).expect("into_the_wilds_upkeep_top_land");
        assert_eq!(s28.op, "into_the_wilds_upkeep_top_land");
        let n29 = json!({
            "cast_limit": 2,
            "mana_value_limit": 6,
            "op": "choose_budgeted_hand_graveyard_cast",
            "player": "$controller",
            "schema_version": 1
        });
        let s29 = parse_choose_budgeted_hand_graveyard_cast_spec(6, &n29).expect("choose_budgeted_hand_graveyard_cast");
        assert_eq!(s29.op, "choose_budgeted_hand_graveyard_cast");
    }

    #[test]
    fn parses_group_30_to_34() {
        let n30 = json!({
            "op": "offer_player_counter_allocation",
            "schema_version": 1,
            "target": "$target_group.clause_1.0"
        });
        let s30 = parse_offer_player_counter_allocation_spec(6, &n30).expect("offer_player_counter_allocation");
        assert_eq!(s30.op, "offer_player_counter_allocation");
        let n31 = json!({
            "op": "legendary_hand_cast_revealed_prefix",
            "schema_version": 1
        });
        let s31 = parse_legendary_hand_cast_revealed_prefix_spec(6, &n31).expect("legendary_hand_cast_revealed_prefix");
        assert_eq!(s31.op, "legendary_hand_cast_revealed_prefix");
        let n32 = json!({
            "op": "variable_kicker_etb_counters",
            "variable_kicker_effect": {
                "counter_name": "feather",
                "kind": "counter"
            },
            "variable_kicker_effects_version": 1
        });
        let s32 = parse_variable_kicker_etb_counters_spec(6, &n32).expect("variable_kicker_etb_counters");
        assert_eq!(s32.op, "variable_kicker_etb_counters");
        let n33 = json!({
            "attacker": "$context.player",
            "op": "attacker_controller_draw_lose_life",
            "player": "$controller",
            "schema_version": 1
        });
        let s33 = parse_attacker_controller_draw_lose_life_spec(6, &n33).expect("attacker_controller_draw_lose_life");
        assert_eq!(s33.op, "attacker_controller_draw_lose_life");
        let n34 = json!({
            "card": "$source.zone_object",
            "op": "sacrifice_if_present",
            "source_time_reward": "threshold"
        });
        let s34 = parse_sacrifice_if_present_spec(6, &n34).expect("sacrifice_if_present");
        assert_eq!(s34.op, "sacrifice_if_present");
    }

    #[test]
    fn parses_group_35_to_37() {
        let n35 = json!({
            "maximum_mana_value": 4,
            "op": "detain_permanents",
            "schema_version": 1
        });
        let s35 = parse_detain_permanents_spec(6, &n35).expect("detain_permanents");
        assert_eq!(s35.op, "detain_permanents");
        let n36 = json!({
            "op": "leyline_phantom_combat_damage_return_to_hand",
            "player": "$controller",
            "version": 1
        });
        let s36 = parse_leyline_phantom_combat_damage_return_to_hand_spec(6, &n36).expect("leyline_phantom_combat_damage_return_to_hand");
        assert_eq!(s36.op, "leyline_phantom_combat_damage_return_to_hand");
        let n37 = json!({
            "op": "life_of_the_party_etb_goad_copies",
            "player": "$controller",
            "version": 1
        });
        let s37 = parse_life_of_the_party_etb_goad_copies_spec(6, &n37).expect("life_of_the_party_etb_goad_copies");
        assert_eq!(s37.op, "life_of_the_party_etb_goad_copies");
    }

    #[test]
    fn parses_group_38_to_40() {
        let n38 = json!({
            "op": "mill_x_target_player_loses_2_per_creature",
            "player": "$controller"
        });
        let s38 = parse_mill_x_target_player_loses_2_per_creature_spec(6, &n38).expect("mill_x_target_player_loses_2_per_creature");
        assert_eq!(s38.op, "mill_x_target_player_loses_2_per_creature");
        let n39 = json!({
            "loyalty_delta": -3,
            "op": "grant_turn_subtype_graveyard_cast_permission",
            "player": "$controller",
            "subtype": "zombie"
        });
        let s39 = parse_grant_turn_subtype_graveyard_cast_permission_spec(6, &n39).expect("grant_turn_subtype_graveyard_cast_permission");
        assert_eq!(s39.op, "grant_turn_subtype_graveyard_cast_permission");
        let n40 = json!({
            "card": "$target.0",
            "op": "exile_public_graveyard_card_result",
            "result": {
                "card_type": "permanent",
                "schema_version": 2,
                "source_counter": {
                    "amount": 1,
                    "counter": "+1/+1"
                }
            }
        });
        let s40 = parse_exile_public_graveyard_card_result_spec(6, &n40).expect("exile_public_graveyard_card_result");
        assert_eq!(s40.op, "exile_public_graveyard_card_result");
    }
}
