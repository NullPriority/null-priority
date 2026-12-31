//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! singleton (1-card) non-`p2_` `blocked_native` findings whose `oracle_id`
//! starts with hex `6` or `7`, mined from `np_project_v6_wave7_final/results.jsonl`
//! (skipping all opcodes and cards already covered in sibling `w8_*.rs` modules
//! and `w8_reports/*.json`), joined against `corpus_enriched_jsonl` (45/45 cards
//! matched: 24 singleton effect opcodes + 21 singleton reason instruction
//! specs; see `w8_reports/w8t_04_bulk_sing_04.json`).
//!
//! Covered singleton entries (45 unique cards, oracle_id prefix 6/7):
//!  1. `eq_6591f2` (op=`eq`, `Eq6591f2Spec`) — Altanak, the Thrice-Called (6591f243, singleton_reason_node)
//!  2. `fixed_library_selection_697ac2` (op=`fixed_library_selection`, `FixedLibrarySelection697ac2Spec`) — Ao, the Dawn Sky (697ac261, singleton_reason_node)
//!  3. `choose_objects_6fe9fd` (op=`choose_objects`, `ChooseObjects6fe9fdSpec`) — Ashling, Flame Dancer (6fe9fd59, singleton_reason_node)
//!  4. `place_counters_6f81be` (op=`place_counters`, `PlaceCounters6f81beSpec`) — Assemble the Legion (6f81bef3, singleton_reason_node)
//!  5. `choose_cards_apnap_6cf50e` (op=`choose_cards_apnap`, `ChooseCardsApnap6cf50eSpec`) — Blasphemous Edict (6cf50e21, singleton_reason_node)
//!  6. `cumulative_upkeep_698fea` (op=`cumulative_upkeep`, `CumulativeUpkeep698feaSpec`) — Blizzard (698feaaa, singleton_reason_node)
//!  7. `place_counters_773121` (op=`place_counters`, `PlaceCounters773121Spec`) — Boon of the Spirit Realm (7731217e, singleton_reason_node)
//!  8. `boonweaver_search_aura_attach` (op=`boonweaver_search_aura_attach`, `BoonweaverSearchAuraAttachSpec`) — Boonweaver Giant (79eed0c6, singleton_opcode)
//!  9. `attach_7a98a1` (op=`attach`, `Attach7a98a1Spec`) — Bound by Moonsilver (7a98a1d1, singleton_reason_node)
//! 10. `choose_damage_dealer_token` (op=`choose_damage_dealer_token`, `ChooseDamageDealerTokenSpec`) — Brood Sliver (6b1d178f, singleton_opcode)
//! 11. `create_compiled_emblem_7b2a60` (op=`create_compiled_emblem`, `CreateCompiledEmblem7b2a60Spec`) — Chandra, Awakened Inferno (7b2a600b, singleton_reason_node)
//! 12. `create_token_batch_690bd1` (op=`create_token_batch`, `CreateTokenBatch690bd1Spec`) — Clone Legion (690bd111, singleton_reason_node)
//! 13. `grant_target_graveyard_escape` (op=`grant_target_graveyard_escape`, `GrantTargetGraveyardEscapeSpec`) — Confession Dial (6316158c, singleton_opcode)
//! 14. `choose_option_6fa722` (op=`choose_option`, `ChooseOption6fa722Spec`) — Dawnbreak Reclaimer (6fa7229d, singleton_reason_node)
//! 15. `drain_opponent_73905f` (op=`drain_opponent`, `DrainOpponent73905fSpec`) — Dissection Practice (73905f94, singleton_reason_node)
//! 16. `exile_780196` (op=`exile`, `Exile780196Spec`) — Doom's Time Platform (78019626, singleton_reason_node)
//! 17. `opponent_total_mana_exile_scan` (op=`opponent_total_mana_exile_scan`, `OpponentTotalManaExileScanSpec`) — Dream Harvest (70b9497f, singleton_opcode)
//! 18. `restrict_permanent_actions_until_next_turn` (op=`restrict_permanent_actions_until_next_turn`, `RestrictPermanentActionsUntilNextTurnSpec`) — Edifice of Authority (7c16707e, singleton_opcode)
//! 19. `linked_exile_return_64824a` (op=`linked_exile_return`, `LinkedExileReturn64824aSpec`) — Essence Flux (64824ae5, singleton_reason_node)
//! 20. `choose_option_676935` (op=`choose_option`, `ChooseOption676935Spec`) — Fatespinner (676935c8, singleton_reason_node)
//! 21. `search_cast_x_library_or_graveyard` (op=`search_cast_x_library_or_graveyard`, `SearchCastXLibraryOrGraveyardSpec`) — Finale of Devastation (69872a9a, singleton_opcode)
//! 22. `place_counter_batch_778071` (op=`place_counter_batch`, `PlaceCounterBatch778071Spec`) — Forge of Heroes (77807103, singleton_reason_node)
//! 23. `foul_renewal_regrow_creature_shrink` (op=`foul_renewal_regrow_creature_shrink`, `FoulRenewalRegrowCreatureShrinkSpec`) — Foul Renewal (6beaf310, singleton_opcode)
//! 24. `damage_7dc7d9` (op=`damage`, `Damage7dc7d9Spec`) — Hell to Pay (7dc7d90d, singleton_reason_node)
//! 25. `choose_creature_sacrifice_look_top_x` (op=`choose_creature_sacrifice_look_top_x`, `ChooseCreatureSacrificeLookTopXSpec`) — Industrial Advancement (7a0aa9ea, singleton_opcode)
//! 26. `eq_7532f0` (op=`eq`, `Eq7532f0Spec`) — Item Shopkeep (7532f0ea, singleton_reason_node)
//! 27. `create_token_68cefb` (op=`create_token`, `CreateToken68cefbSpec`) — Jenson Carthalion, Druid Exile (68cefb44, singleton_reason_node)
//! 28. `eq_65ea36` (op=`eq`, `Eq65ea36Spec`) — Jo Grant (65ea3638, singleton_reason_node)
//! 29. `create_token_batch_619e06` (op=`create_token_batch`, `CreateTokenBatch619e06Spec`) — Kambal, Profiteering Mayor (619e0686, singleton_reason_node)
//! 30. `memory_vampire_reflexive_cast` (op=`memory_vampire_reflexive_cast`, `MemoryVampireReflexiveCastSpec`) — Memory Vampire (6031d854, singleton_opcode)
//! 31. `attack_copy_attacking_modified_creatures` (op=`attack_copy_attacking_modified_creatures`, `AttackCopyAttackingModifiedCreaturesSpec`) — Mirror-Style Master (6a871d70, singleton_opcode)
//! 32. `choose_artifact_imprint` (op=`choose_artifact_imprint`, `ChooseArtifactImprintSpec`) — Prototype Portal (7f3b6c25, singleton_opcode)
//! 33. `etb_each_opponent_declaration_token` (op=`etb_each_opponent_declaration_token`, `EtbEachOpponentDeclarationTokenSpec`) — Pursued Whale (6de2d53c, singleton_opcode)
//! 34. `rescue_from_the_underworld_delayed_reanimate` (op=`rescue_from_the_underworld_delayed_reanimate`, `RescueFromTheUnderworldDelayedReanimateSpec`) — Rescue from the Underworld (7217ea53, singleton_opcode)
//! 35. `multi_bounce_roiling_waters` (op=`multi_bounce_roiling_waters`, `MultiBounceRoilingWatersSpec`) — Roiling Waters (77fef82d, singleton_opcode)
//! 36. `attached_attacker_opponent_pump_or_controller_loss` (op=`attached_attacker_opponent_pump_or_controller_loss`, `AttachedAttackerOpponentPumpOrControllerLossSpec`) — Scriv, the Obligator (64c986f0, singleton_opcode)
//! 37. `upkeep_each_mill_exile_copy` (op=`upkeep_each_mill_exile_copy`, `UpkeepEachMillExileCopySpec`) — Shadow Kin (7ecc506e, singleton_opcode)
//! 38. `destroy_sharing_color_with_event_object` (op=`destroy_sharing_color_with_event_object`, `DestroySharingColorWithEventObjectSpec`) — Spreading Plague (6c134ef7, singleton_opcode)
//! 39. `exile_random_graveyard_card_for_cast` (op=`exile_random_graveyard_card_for_cast`, `ExileRandomGraveyardCardForCastSpec`) — Storm of Memories (6f8ca795, singleton_opcode)
//! 40. `apply_other_creature_stat_counter_set` (op=`apply_other_creature_stat_counter_set`, `ApplyOtherCreatureStatCounterSetSpec`) — Summon: Knights of Round (73122880, singleton_opcode)
//! 41. `sycorax_villainous_choice` (op=`sycorax_villainous_choice`, `SycoraxVillainousChoiceSpec`) — Sycorax Commander (78ed3e01, singleton_opcode)
//! 42. `resolve_stack_counter_name_scan` (op=`resolve_stack_counter_name_scan`, `ResolveStackCounterNameScanSpec`) — Tibalt's Trickery (6623cb85, singleton_opcode)
//! 43. `offer_dies_distribute_source_counters` (op=`offer_dies_distribute_source_counters`, `OfferDiesDistributeSourceCountersSpec`) — Vastwood Hydra (7f10540f, singleton_opcode)
//! 44. `offer_revealed_top_copy` (op=`offer_revealed_top_copy`, `OfferRevealedTopCopySpec`) — Vesuvan Drifter (727ef984, singleton_opcode)
//! 45. `land_search_recipient` (op=`land_search_recipient`, `LandSearchRecipientSpec`) — Yavimaya Dryad (6d1a1ea3, singleton_opcode)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder/stub macros, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_04;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each singleton payload above to its corresponding
//!    `super::w8_bulk_sing_04::parse_<key>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_04_SCHEMA_VERSION: u16 = 6;
const K01_EQ_6591F2_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K02_FIXED_LIBRARY_SELECTION_697AC2_EXACT_KEYS: &[&str] = &["entry_tapped", "look_count", "mana_value_limit", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy", "total_mana_value_max"];
const K03_CHOOSE_OBJECTS_6FE9FD_EXACT_KEYS: &[&str] = &["magecraft_rummage_ordinal", "op", "second", "third"];
const K04_PLACE_COUNTERS_6F81BE_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K05_CHOOSE_CARDS_APNAP_6CF50E_EXACT_KEYS: &[&str] = &["actor", "count", "op", "order_graveyard_arrivals", "players", "predicate", "prompt", "then", "zone"];
const K06_CUMULATIVE_UPKEEP_698FEA_EXACT_KEYS: &[&str] = &["cost_per_counter", "op", "player", "source"];
const K07_PLACE_COUNTERS_773121_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K08_BOONWEAVER_SEARCH_AURA_ATTACH_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K09_ATTACH_7A98A1_EXACT_KEYS: &[&str] = &["attachment_kind", "op", "source", "target"];
const K10_CHOOSE_DAMAGE_DEALER_TOKEN_EXACT_KEYS: &[&str] = &["committed_damage_dealer_subtype", "op", "player", "token"];
const K11_CREATE_COMPILED_EMBLEM_7B2A60_EXACT_KEYS: &[&str] = &["controller", "each_opponent_upkeep_damage_emblem_version", "emblem", "op"];
const K12_CREATE_TOKEN_BATCH_690BD1_EXACT_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K13_GRANT_TARGET_GRAVEYARD_ESCAPE_EXACT_KEYS: &[&str] = &["card", "op", "schema_version"];
const K14_CHOOSE_OPTION_6FA722_EXACT_KEYS: &[&str] = &["graveyard_return_pair", "op", "player"];
const K15_DRAIN_OPPONENT_73905F_EXACT_KEYS: &[&str] = &["amount", "op", "target"];
const K16_EXILE_780196_EXACT_KEYS: &[&str] = &["card", "cast_spell_suspend_version", "op", "with_time_counters"];
const K17_OPPONENT_TOTAL_MANA_EXILE_SCAN_EXACT_KEYS: &[&str] = &["minimum_total", "op", "player", "schema_version", "scope"];
const K18_RESTRICT_PERMANENT_ACTIONS_UNTIL_NEXT_TURN_EXACT_KEYS: &[&str] = &["card", "op", "schema_version"];
const K19_LINKED_EXILE_RETURN_64824A_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K20_CHOOSE_OPTION_676935_EXACT_KEYS: &[&str] = &["op", "options", "player", "upkeep_skip_choice"];
const K21_SEARCH_CAST_X_LIBRARY_OR_GRAVEYARD_EXACT_KEYS: &[&str] = &["op", "player", "search"];
const K22_PLACE_COUNTER_BATCH_778071_EXACT_KEYS: &[&str] = &["card", "commander_entry_counter_riders", "op", "source"];
const K23_FOUL_RENEWAL_REGROW_CREATURE_SHRINK_EXACT_KEYS: &[&str] = &["op", "player"];
const K24_DAMAGE_7DC7D9_EXACT_KEYS: &[&str] = &["amount", "excess_damage_treasure", "op", "source", "target"];
const K25_CHOOSE_CREATURE_SACRIFICE_LOOK_TOP_X_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K26_EQ_7532F0_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K27_CREATE_TOKEN_68CEFB_EXACT_KEYS: &[&str] = &["cast_spell_all_colors_bonus_version", "characteristics", "controller", "name", "op", "quantity"];
const K28_EQ_65EA36_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K29_CREATE_TOKEN_BATCH_619E06_EXACT_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K30_MEMORY_VAMPIRE_REFLEXIVE_CAST_EXACT_KEYS: &[&str] = &["evidence_amount", "op", "player", "players", "schema_version"];
const K31_ATTACK_COPY_ATTACKING_MODIFIED_CREATURES_EXACT_KEYS: &[&str] = &["attack_copy_modified_version", "attacking", "cleanup", "controller", "op", "tapped"];
const K32_CHOOSE_ARTIFACT_IMPRINT_EXACT_KEYS: &[&str] = &["imprint_token_pair", "op", "player", "schema_version"];
const K33_ETB_EACH_OPPONENT_DECLARATION_TOKEN_EXACT_KEYS: &[&str] = &["etb_each_opponent_effect", "etb_each_opponent_effect_version", "op"];
const K34_RESCUE_FROM_THE_UNDERWORLD_DELAYED_REANIMATE_EXACT_KEYS: &[&str] = &["op", "player"];
const K35_MULTI_BOUNCE_ROILING_WATERS_EXACT_KEYS: &[&str] = &["op", "player"];
const K36_EXACT_KEYS: &[&str] = &["attacker_controller", "op", "player", "schema_version"];
const K37_UPKEEP_EACH_MILL_EXILE_COPY_EXACT_KEYS: &[&str] = &["op", "upkeep_each_mill_exile_copy_spec", "upkeep_each_mill_exile_copy_version"];
const K38_DESTROY_SHARING_COLOR_WITH_EVENT_OBJECT_EXACT_KEYS: &[&str] = &["event_card", "event_colors", "event_identity", "op", "regeneration_prohibited", "schema_version"];
const K39_EXILE_RANDOM_GRAVEYARD_CARD_FOR_CAST_EXACT_KEYS: &[&str] = &["count", "op", "player", "scope", "selection"];
const K40_APPLY_OTHER_CREATURE_STAT_COUNTER_SET_EXACT_KEYS: &[&str] = &["counter", "op", "power", "schema_version", "toughness"];
const K41_SYCORAX_VILLAINOUS_CHOICE_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K42_RESOLVE_STACK_COUNTER_NAME_SCAN_EXACT_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K43_OFFER_DIES_DISTRIBUTE_SOURCE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "counter_snapshot", "dies_distribute_source_counters", "dies_distribute_source_counters_version", "op", "player", "source"];
const K44_OFFER_REVEALED_TOP_COPY_EXACT_KEYS: &[&str] = &["add_keyword", "duration", "model", "op", "player", "receiver", "schema_version"];
const K45_LAND_SEARCH_RECIPIENT_EXACT_KEYS: &[&str] = &["land_search_recipient", "land_search_recipient_version", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_04_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires schema_version >= {MIN_W8_BULK_SING_04_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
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
// 1. eq_6591f2 [op=eq] (Altanak, the Thrice-Called)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Eq6591f2Spec {
    pub field: String,
    pub op: String,
    pub value: String,
}

pub fn parse_eq_6591f2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Eq6591f2Spec> {
    const OP: &str = "eq";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K01_EQ_6591F2_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K01_EQ_6591F2_EXACT_KEYS:?}")));
    }
    let spec: Eq6591f2Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. fixed_library_selection_697ac2 [op=fixed_library_selection] (Ao, the Dawn Sky)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelection697ac2Spec {
    pub entry_tapped: bool,
    pub look_count: i64,
    pub mana_value_limit: Option<Value>,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
    pub total_mana_value_max: i64,
}

pub fn parse_fixed_library_selection_697ac2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedLibrarySelection697ac2Spec> {
    const OP: &str = "fixed_library_selection";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K02_FIXED_LIBRARY_SELECTION_697AC2_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K02_FIXED_LIBRARY_SELECTION_697AC2_EXACT_KEYS:?}")));
    }
    let spec: FixedLibrarySelection697ac2Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. choose_objects_6fe9fd [op=choose_objects] (Ashling, Flame Dancer)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjects6fe9fdSecond {
    pub amount: i64,
    pub groups: Vec<Value>,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjects6fe9fdThird {
    pub amount: i64,
    pub color: String,
    pub op: String,
    pub player: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjects6fe9fdSpec {
    pub magecraft_rummage_ordinal: i64,
    pub op: String,
    pub second: ChooseObjects6fe9fdSecond,
    pub third: ChooseObjects6fe9fdThird,
}

pub fn parse_choose_objects_6fe9fd_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseObjects6fe9fdSpec> {
    const OP: &str = "choose_objects";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K03_CHOOSE_OBJECTS_6FE9FD_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K03_CHOOSE_OBJECTS_6FE9FD_EXACT_KEYS:?}")));
    }
    let spec: ChooseObjects6fe9fdSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. place_counters_6f81be [op=place_counters] (Assemble the Legion)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters6f81beSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_6f81be_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters6f81beSpec> {
    const OP: &str = "place_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K04_PLACE_COUNTERS_6F81BE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K04_PLACE_COUNTERS_6F81BE_EXACT_KEYS:?}")));
    }
    let spec: PlaceCounters6f81beSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. choose_cards_apnap_6cf50e [op=choose_cards_apnap] (Blasphemous Edict)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap6cf50ePredicate {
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
pub struct ChooseCardsApnap6cf50eSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub order_graveyard_arrivals: bool,
    pub players: String,
    pub predicate: ChooseCardsApnap6cf50ePredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_6cf50e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnap6cf50eSpec> {
    const OP: &str = "choose_cards_apnap";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K05_CHOOSE_CARDS_APNAP_6CF50E_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K05_CHOOSE_CARDS_APNAP_6CF50E_EXACT_KEYS:?}")));
    }
    let spec: ChooseCardsApnap6cf50eSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. cumulative_upkeep_698fea [op=cumulative_upkeep] (Blizzard)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CumulativeUpkeep698feaCostPerCounter {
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
pub struct CumulativeUpkeep698feaSpec {
    pub cost_per_counter: CumulativeUpkeep698feaCostPerCounter,
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_cumulative_upkeep_698fea_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CumulativeUpkeep698feaSpec> {
    const OP: &str = "cumulative_upkeep";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K06_CUMULATIVE_UPKEEP_698FEA_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K06_CUMULATIVE_UPKEEP_698FEA_EXACT_KEYS:?}")));
    }
    let spec: CumulativeUpkeep698feaSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. place_counters_773121 [op=place_counters] (Boon of the Spirit Realm)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters773121Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_773121_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters773121Spec> {
    const OP: &str = "place_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K07_PLACE_COUNTERS_773121_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K07_PLACE_COUNTERS_773121_EXACT_KEYS:?}")));
    }
    let spec: PlaceCounters773121Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. boonweaver_search_aura_attach [op=boonweaver_search_aura_attach] (Boonweaver Giant)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoonweaverSearchAuraAttachSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_boonweaver_search_aura_attach_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BoonweaverSearchAuraAttachSpec> {
    const OP: &str = "boonweaver_search_aura_attach";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K08_BOONWEAVER_SEARCH_AURA_ATTACH_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K08_BOONWEAVER_SEARCH_AURA_ATTACH_EXACT_KEYS:?}")));
    }
    let spec: BoonweaverSearchAuraAttachSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. attach_7a98a1 [op=attach] (Bound by Moonsilver)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Attach7a98a1Spec {
    pub attachment_kind: String,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_attach_7a98a1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Attach7a98a1Spec> {
    const OP: &str = "attach";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K09_ATTACH_7A98A1_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K09_ATTACH_7A98A1_EXACT_KEYS:?}")));
    }
    let spec: Attach7a98a1Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. choose_damage_dealer_token [op=choose_damage_dealer_token] (Brood Sliver)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageDealerTokenPlayer {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageDealerTokenTokenCharacteristics {
    pub colors: Vec<Value>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageDealerTokenTokenController {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageDealerTokenToken {
    pub characteristics: ChooseDamageDealerTokenTokenCharacteristics,
    pub controller: ChooseDamageDealerTokenTokenController,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageDealerTokenSpec {
    pub committed_damage_dealer_subtype: String,
    pub op: String,
    pub player: ChooseDamageDealerTokenPlayer,
    pub token: ChooseDamageDealerTokenToken,
}

pub fn parse_choose_damage_dealer_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageDealerTokenSpec> {
    const OP: &str = "choose_damage_dealer_token";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K10_CHOOSE_DAMAGE_DEALER_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K10_CHOOSE_DAMAGE_DEALER_TOKEN_EXACT_KEYS:?}")));
    }
    let spec: ChooseDamageDealerTokenSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 11. create_compiled_emblem_7b2a60 [op=create_compiled_emblem] (Chandra, Awakened Inferno)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblem7b2a60EmblemAbilitiesItem {
    pub capabilities: Vec<String>,
    pub event: String,
    pub kind: String,
    pub semantic_key: String,
    pub text: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblem7b2a60Emblem {
    pub abilities: Vec<CreateCompiledEmblem7b2a60EmblemAbilitiesItem>,
    pub oracle_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblem7b2a60Spec {
    pub controller: String,
    pub each_opponent_upkeep_damage_emblem_version: i64,
    pub emblem: CreateCompiledEmblem7b2a60Emblem,
    pub op: String,
}

pub fn parse_create_compiled_emblem_7b2a60_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateCompiledEmblem7b2a60Spec> {
    const OP: &str = "create_compiled_emblem";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K11_CREATE_COMPILED_EMBLEM_7B2A60_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K11_CREATE_COMPILED_EMBLEM_7B2A60_EXACT_KEYS:?}")));
    }
    let spec: CreateCompiledEmblem7b2a60Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 12. create_token_batch_690bd1 [op=create_token_batch] (Clone Legion)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatch690bd1CopyBatch {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatch690bd1Spec {
    pub controller: String,
    pub copy_batch: CreateTokenBatch690bd1CopyBatch,
    pub op: String,
}

pub fn parse_create_token_batch_690bd1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenBatch690bd1Spec> {
    const OP: &str = "create_token_batch";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K12_CREATE_TOKEN_BATCH_690BD1_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K12_CREATE_TOKEN_BATCH_690BD1_EXACT_KEYS:?}")));
    }
    let spec: CreateTokenBatch690bd1Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 13. grant_target_graveyard_escape [op=grant_target_graveyard_escape] (Confession Dial)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardEscapeSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_grant_target_graveyard_escape_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantTargetGraveyardEscapeSpec> {
    const OP: &str = "grant_target_graveyard_escape";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K13_GRANT_TARGET_GRAVEYARD_ESCAPE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K13_GRANT_TARGET_GRAVEYARD_ESCAPE_EXACT_KEYS:?}")));
    }
    let spec: GrantTargetGraveyardEscapeSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 14. choose_option_6fa722 [op=choose_option] (Dawnbreak Reclaimer)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption6fa722GraveyardReturnPair {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption6fa722Spec {
    pub graveyard_return_pair: ChooseOption6fa722GraveyardReturnPair,
    pub op: String,
    pub player: String,
}

pub fn parse_choose_option_6fa722_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOption6fa722Spec> {
    const OP: &str = "choose_option";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K14_CHOOSE_OPTION_6FA722_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K14_CHOOSE_OPTION_6FA722_EXACT_KEYS:?}")));
    }
    let spec: ChooseOption6fa722Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 15. drain_opponent_73905f [op=drain_opponent] (Dissection Practice)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrainOpponent73905fSpec {
    pub amount: i64,
    pub op: String,
    pub target: String,
}

pub fn parse_drain_opponent_73905f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrainOpponent73905fSpec> {
    const OP: &str = "drain_opponent";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K15_DRAIN_OPPONENT_73905F_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K15_DRAIN_OPPONENT_73905F_EXACT_KEYS:?}")));
    }
    let spec: DrainOpponent73905fSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 16. exile_780196 [op=exile] (Doom's Time Platform)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Exile780196Spec {
    pub card: String,
    pub cast_spell_suspend_version: i64,
    pub op: String,
    pub with_time_counters: i64,
}

pub fn parse_exile_780196_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Exile780196Spec> {
    const OP: &str = "exile";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K16_EXILE_780196_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K16_EXILE_780196_EXACT_KEYS:?}")));
    }
    let spec: Exile780196Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 17. opponent_total_mana_exile_scan [op=opponent_total_mana_exile_scan] (Dream Harvest)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentTotalManaExileScanSpec {
    pub minimum_total: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub scope: String,
}

pub fn parse_opponent_total_mana_exile_scan_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentTotalManaExileScanSpec> {
    const OP: &str = "opponent_total_mana_exile_scan";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K17_OPPONENT_TOTAL_MANA_EXILE_SCAN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K17_OPPONENT_TOTAL_MANA_EXILE_SCAN_EXACT_KEYS:?}")));
    }
    let spec: OpponentTotalManaExileScanSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 18. restrict_permanent_actions_until_next_turn [op=restrict_permanent_actions_until_next_turn] (Edifice of Authority)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictPermanentActionsUntilNextTurnSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_restrict_permanent_actions_until_next_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RestrictPermanentActionsUntilNextTurnSpec> {
    const OP: &str = "restrict_permanent_actions_until_next_turn";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K18_RESTRICT_PERMANENT_ACTIONS_UNTIL_NEXT_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K18_RESTRICT_PERMANENT_ACTIONS_UNTIL_NEXT_TURN_EXACT_KEYS:?}")));
    }
    let spec: RestrictPermanentActionsUntilNextTurnSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 19. linked_exile_return_64824a [op=linked_exile_return] (Essence Flux)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturn64824aSpec19_1 {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<Value>,
    pub schema_version: i64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturn64824aSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: LinkedExileReturn64824aSpec19_1,
}

pub fn parse_linked_exile_return_64824a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LinkedExileReturn64824aSpec> {
    const OP: &str = "linked_exile_return";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K19_LINKED_EXILE_RETURN_64824A_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K19_LINKED_EXILE_RETURN_64824A_EXACT_KEYS:?}")));
    }
    let spec: LinkedExileReturn64824aSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 20. choose_option_676935 [op=choose_option] (Fatespinner)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption676935OptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption676935Spec {
    pub op: String,
    pub options: Vec<ChooseOption676935OptionsItem>,
    pub player: String,
    pub upkeep_skip_choice: i64,
}

pub fn parse_choose_option_676935_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOption676935Spec> {
    const OP: &str = "choose_option";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K20_CHOOSE_OPTION_676935_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K20_CHOOSE_OPTION_676935_EXACT_KEYS:?}")));
    }
    let spec: ChooseOption676935Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 21. search_cast_x_library_or_graveyard [op=search_cast_x_library_or_graveyard] (Finale of Devastation)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCastXLibraryOrGraveyardSearchMaximumManaValue {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCastXLibraryOrGraveyardSearch {
    pub maximum_mana_value: SearchCastXLibraryOrGraveyardSearchMaximumManaValue,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCastXLibraryOrGraveyardSpec {
    pub op: String,
    pub player: String,
    pub search: SearchCastXLibraryOrGraveyardSearch,
}

pub fn parse_search_cast_x_library_or_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchCastXLibraryOrGraveyardSpec> {
    const OP: &str = "search_cast_x_library_or_graveyard";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K21_SEARCH_CAST_X_LIBRARY_OR_GRAVEYARD_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K21_SEARCH_CAST_X_LIBRARY_OR_GRAVEYARD_EXACT_KEYS:?}")));
    }
    let spec: SearchCastXLibraryOrGraveyardSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 22. place_counter_batch_778071 [op=place_counter_batch] (Forge of Heroes)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounterBatch778071Spec {
    pub card: String,
    pub commander_entry_counter_riders: i64,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counter_batch_778071_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounterBatch778071Spec> {
    const OP: &str = "place_counter_batch";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K22_PLACE_COUNTER_BATCH_778071_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K22_PLACE_COUNTER_BATCH_778071_EXACT_KEYS:?}")));
    }
    let spec: PlaceCounterBatch778071Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 23. foul_renewal_regrow_creature_shrink [op=foul_renewal_regrow_creature_shrink] (Foul Renewal)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FoulRenewalRegrowCreatureShrinkSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_foul_renewal_regrow_creature_shrink_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FoulRenewalRegrowCreatureShrinkSpec> {
    const OP: &str = "foul_renewal_regrow_creature_shrink";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K23_FOUL_RENEWAL_REGROW_CREATURE_SHRINK_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K23_FOUL_RENEWAL_REGROW_CREATURE_SHRINK_EXACT_KEYS:?}")));
    }
    let spec: FoulRenewalRegrowCreatureShrinkSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 24. damage_7dc7d9 [op=damage] (Hell to Pay)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage7dc7d9Amount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage7dc7d9ExcessDamageTreasureTokenCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage7dc7d9ExcessDamageTreasureToken {
    pub characteristics: Damage7dc7d9ExcessDamageTreasureTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage7dc7d9ExcessDamageTreasure {
    pub schema_version: i64,
    pub token: Damage7dc7d9ExcessDamageTreasureToken,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage7dc7d9Spec {
    pub amount: Damage7dc7d9Amount,
    pub excess_damage_treasure: Damage7dc7d9ExcessDamageTreasure,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_7dc7d9_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage7dc7d9Spec> {
    const OP: &str = "damage";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K24_DAMAGE_7DC7D9_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K24_DAMAGE_7DC7D9_EXACT_KEYS:?}")));
    }
    let spec: Damage7dc7d9Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 25. choose_creature_sacrifice_look_top_x [op=choose_creature_sacrifice_look_top_x] (Industrial Advancement)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureSacrificeLookTopXSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_choose_creature_sacrifice_look_top_x_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCreatureSacrificeLookTopXSpec> {
    const OP: &str = "choose_creature_sacrifice_look_top_x";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K25_CHOOSE_CREATURE_SACRIFICE_LOOK_TOP_X_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K25_CHOOSE_CREATURE_SACRIFICE_LOOK_TOP_X_EXACT_KEYS:?}")));
    }
    let spec: ChooseCreatureSacrificeLookTopXSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 26. eq_7532f0 [op=eq] (Item Shopkeep)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Eq7532f0Spec {
    pub field: String,
    pub op: String,
    pub value: String,
}

pub fn parse_eq_7532f0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Eq7532f0Spec> {
    const OP: &str = "eq";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K26_EQ_7532F0_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K26_EQ_7532F0_EXACT_KEYS:?}")));
    }
    let spec: Eq7532f0Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 27. create_token_68cefb [op=create_token] (Jenson Carthalion, Druid Exile)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken68cefbCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken68cefbSpec {
    pub cast_spell_all_colors_bonus_version: i64,
    pub characteristics: CreateToken68cefbCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_68cefb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken68cefbSpec> {
    const OP: &str = "create_token";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K27_CREATE_TOKEN_68CEFB_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K27_CREATE_TOKEN_68CEFB_EXACT_KEYS:?}")));
    }
    let spec: CreateToken68cefbSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 28. eq_65ea36 [op=eq] (Jo Grant)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Eq65ea36Spec {
    pub field: String,
    pub op: String,
    pub value: String,
}

pub fn parse_eq_65ea36_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Eq65ea36Spec> {
    const OP: &str = "eq";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K28_EQ_65EA36_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K28_EQ_65EA36_EXACT_KEYS:?}")));
    }
    let spec: Eq65ea36Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 29. create_token_batch_619e06 [op=create_token_batch] (Kambal, Profiteering Mayor)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatch619e06CopyBatch {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatch619e06Spec {
    pub controller: String,
    pub copy_batch: CreateTokenBatch619e06CopyBatch,
    pub op: String,
}

pub fn parse_create_token_batch_619e06_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenBatch619e06Spec> {
    const OP: &str = "create_token_batch";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K29_CREATE_TOKEN_BATCH_619E06_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K29_CREATE_TOKEN_BATCH_619E06_EXACT_KEYS:?}")));
    }
    let spec: CreateTokenBatch619e06Spec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 30. memory_vampire_reflexive_cast [op=memory_vampire_reflexive_cast] (Memory Vampire)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryVampireReflexiveCastSpec {
    pub evidence_amount: i64,
    pub op: String,
    pub player: String,
    pub players: String,
    pub schema_version: i64,
}

pub fn parse_memory_vampire_reflexive_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MemoryVampireReflexiveCastSpec> {
    const OP: &str = "memory_vampire_reflexive_cast";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K30_MEMORY_VAMPIRE_REFLEXIVE_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K30_MEMORY_VAMPIRE_REFLEXIVE_CAST_EXACT_KEYS:?}")));
    }
    let spec: MemoryVampireReflexiveCastSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 31. attack_copy_attacking_modified_creatures [op=attack_copy_attacking_modified_creatures] (Mirror-Style Master)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackCopyAttackingModifiedCreaturesCleanup {
    pub action: String,
    pub kind: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackCopyAttackingModifiedCreaturesSpec {
    pub attack_copy_modified_version: i64,
    pub attacking: bool,
    pub cleanup: AttackCopyAttackingModifiedCreaturesCleanup,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

pub fn parse_attack_copy_attacking_modified_creatures_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttackCopyAttackingModifiedCreaturesSpec> {
    const OP: &str = "attack_copy_attacking_modified_creatures";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K31_ATTACK_COPY_ATTACKING_MODIFIED_CREATURES_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K31_ATTACK_COPY_ATTACKING_MODIFIED_CREATURES_EXACT_KEYS:?}")));
    }
    let spec: AttackCopyAttackingModifiedCreaturesSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 32. choose_artifact_imprint [op=choose_artifact_imprint] (Prototype Portal)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseArtifactImprintSpec {
    pub imprint_token_pair: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_choose_artifact_imprint_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseArtifactImprintSpec> {
    const OP: &str = "choose_artifact_imprint";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K32_CHOOSE_ARTIFACT_IMPRINT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K32_CHOOSE_ARTIFACT_IMPRINT_EXACT_KEYS:?}")));
    }
    let spec: ChooseArtifactImprintSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 33. etb_each_opponent_declaration_token [op=etb_each_opponent_declaration_token] (Pursued Whale)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentDeclarationTokenEtbEachOpponentEffect {
    pub cant_block: bool,
    pub colors: Vec<String>,
    pub controlled_attack_each_combat: bool,
    pub controller: String,
    pub power: String,
    pub quantity: i64,
    pub subtype: String,
    pub toughness: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentDeclarationTokenSpec {
    pub etb_each_opponent_effect: EtbEachOpponentDeclarationTokenEtbEachOpponentEffect,
    pub etb_each_opponent_effect_version: i64,
    pub op: String,
}

pub fn parse_etb_each_opponent_declaration_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbEachOpponentDeclarationTokenSpec> {
    const OP: &str = "etb_each_opponent_declaration_token";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K33_ETB_EACH_OPPONENT_DECLARATION_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K33_ETB_EACH_OPPONENT_DECLARATION_TOKEN_EXACT_KEYS:?}")));
    }
    let spec: EtbEachOpponentDeclarationTokenSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 34. rescue_from_the_underworld_delayed_reanimate [op=rescue_from_the_underworld_delayed_reanimate] (Rescue from the Underworld)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RescueFromTheUnderworldDelayedReanimateSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_rescue_from_the_underworld_delayed_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RescueFromTheUnderworldDelayedReanimateSpec> {
    const OP: &str = "rescue_from_the_underworld_delayed_reanimate";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K34_RESCUE_FROM_THE_UNDERWORLD_DELAYED_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K34_RESCUE_FROM_THE_UNDERWORLD_DELAYED_REANIMATE_EXACT_KEYS:?}")));
    }
    let spec: RescueFromTheUnderworldDelayedReanimateSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 35. multi_bounce_roiling_waters [op=multi_bounce_roiling_waters] (Roiling Waters)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MultiBounceRoilingWatersSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_multi_bounce_roiling_waters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MultiBounceRoilingWatersSpec> {
    const OP: &str = "multi_bounce_roiling_waters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K35_MULTI_BOUNCE_ROILING_WATERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K35_MULTI_BOUNCE_ROILING_WATERS_EXACT_KEYS:?}")));
    }
    let spec: MultiBounceRoilingWatersSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 36. attached_attacker_opponent_pump_or_controller_loss [op=attached_attacker_opponent_pump_or_controller_loss] (Scriv, the Obligator)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedAttackerOpponentPumpOrControllerLossAttackerController {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedAttackerOpponentPumpOrControllerLossSpec {
    pub attacker_controller: AttachedAttackerOpponentPumpOrControllerLossAttackerController,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_attached_attacker_opponent_pump_or_controller_loss_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttachedAttackerOpponentPumpOrControllerLossSpec> {
    const OP: &str = "attached_attacker_opponent_pump_or_controller_loss";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K36_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K36_EXACT_KEYS:?}")));
    }
    let spec: AttachedAttackerOpponentPumpOrControllerLossSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 37. upkeep_each_mill_exile_copy [op=upkeep_each_mill_exile_copy] (Shadow Kin)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepEachMillExileCopyUpkeepEachMillExileCopySpec {
    pub card_type: String,
    pub controller: String,
    pub keep_this_ability: bool,
    pub mill_count: i64,
    pub optional: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepEachMillExileCopySpec {
    pub op: String,
    pub upkeep_each_mill_exile_copy_spec: UpkeepEachMillExileCopyUpkeepEachMillExileCopySpec,
    pub upkeep_each_mill_exile_copy_version: i64,
}

pub fn parse_upkeep_each_mill_exile_copy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UpkeepEachMillExileCopySpec> {
    const OP: &str = "upkeep_each_mill_exile_copy";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K37_UPKEEP_EACH_MILL_EXILE_COPY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K37_UPKEEP_EACH_MILL_EXILE_COPY_EXACT_KEYS:?}")));
    }
    let spec: UpkeepEachMillExileCopySpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 38. destroy_sharing_color_with_event_object [op=destroy_sharing_color_with_event_object] (Spreading Plague)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySharingColorWithEventObjectSpec {
    pub event_card: String,
    pub event_colors: String,
    pub event_identity: String,
    pub op: String,
    pub regeneration_prohibited: bool,
    pub schema_version: i64,
}

pub fn parse_destroy_sharing_color_with_event_object_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySharingColorWithEventObjectSpec> {
    const OP: &str = "destroy_sharing_color_with_event_object";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K38_DESTROY_SHARING_COLOR_WITH_EVENT_OBJECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K38_DESTROY_SHARING_COLOR_WITH_EVENT_OBJECT_EXACT_KEYS:?}")));
    }
    let spec: DestroySharingColorWithEventObjectSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 39. exile_random_graveyard_card_for_cast [op=exile_random_graveyard_card_for_cast] (Storm of Memories)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileRandomGraveyardCardForCastSelection {
    pub maximum_mana_value: i64,
    pub schema_version: i64,
    pub subject: String,
    pub subtype: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileRandomGraveyardCardForCastSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub scope: String,
    pub selection: ExileRandomGraveyardCardForCastSelection,
}

pub fn parse_exile_random_graveyard_card_for_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileRandomGraveyardCardForCastSpec> {
    const OP: &str = "exile_random_graveyard_card_for_cast";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K39_EXILE_RANDOM_GRAVEYARD_CARD_FOR_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K39_EXILE_RANDOM_GRAVEYARD_CARD_FOR_CAST_EXACT_KEYS:?}")));
    }
    let spec: ExileRandomGraveyardCardForCastSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 40. apply_other_creature_stat_counter_set [op=apply_other_creature_stat_counter_set] (Summon: Knights of Round)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyOtherCreatureStatCounterSetSpec {
    pub counter: String,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
}

pub fn parse_apply_other_creature_stat_counter_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyOtherCreatureStatCounterSetSpec> {
    const OP: &str = "apply_other_creature_stat_counter_set";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K40_APPLY_OTHER_CREATURE_STAT_COUNTER_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K40_APPLY_OTHER_CREATURE_STAT_COUNTER_SET_EXACT_KEYS:?}")));
    }
    let spec: ApplyOtherCreatureStatCounterSetSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 41. sycorax_villainous_choice [op=sycorax_villainous_choice] (Sycorax Commander)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SycoraxVillainousChoiceSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_sycorax_villainous_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SycoraxVillainousChoiceSpec> {
    const OP: &str = "sycorax_villainous_choice";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K41_SYCORAX_VILLAINOUS_CHOICE_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K41_SYCORAX_VILLAINOUS_CHOICE_EXACT_KEYS:?}")));
    }
    let spec: SycoraxVillainousChoiceSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 42. resolve_stack_counter_name_scan [op=resolve_stack_counter_name_scan] (Tibalt's Trickery)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterNameScanSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

pub fn parse_resolve_stack_counter_name_scan_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ResolveStackCounterNameScanSpec> {
    const OP: &str = "resolve_stack_counter_name_scan";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K42_RESOLVE_STACK_COUNTER_NAME_SCAN_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K42_RESOLVE_STACK_COUNTER_NAME_SCAN_EXACT_KEYS:?}")));
    }
    let spec: ResolveStackCounterNameScanSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 43. offer_dies_distribute_source_counters [op=offer_dies_distribute_source_counters] (Vastwood Hydra)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferDiesDistributeSourceCountersDiesDistributeSourceCounters {
    pub controller_relation: String,
    pub counter_name: String,
    pub optional: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferDiesDistributeSourceCountersSpec {
    pub amount: String,
    pub counter_snapshot: String,
    pub dies_distribute_source_counters: OfferDiesDistributeSourceCountersDiesDistributeSourceCounters,
    pub dies_distribute_source_counters_version: i64,
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_offer_dies_distribute_source_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferDiesDistributeSourceCountersSpec> {
    const OP: &str = "offer_dies_distribute_source_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K43_OFFER_DIES_DISTRIBUTE_SOURCE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K43_OFFER_DIES_DISTRIBUTE_SOURCE_COUNTERS_EXACT_KEYS:?}")));
    }
    let spec: OfferDiesDistributeSourceCountersSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 44. offer_revealed_top_copy [op=offer_revealed_top_copy] (Vesuvan Drifter)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferRevealedTopCopySpec {
    pub add_keyword: String,
    pub duration: String,
    pub model: String,
    pub op: String,
    pub player: String,
    pub receiver: String,
    pub schema_version: i64,
}

pub fn parse_offer_revealed_top_copy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferRevealedTopCopySpec> {
    const OP: &str = "offer_revealed_top_copy";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K44_OFFER_REVEALED_TOP_COPY_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K44_OFFER_REVEALED_TOP_COPY_EXACT_KEYS:?}")));
    }
    let spec: OfferRevealedTopCopySpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 45. land_search_recipient [op=land_search_recipient] (Yavimaya Dryad)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandSearchRecipientLandSearchRecipient {
    pub controller: String,
    pub land_subtype: String,
    pub optional: bool,
    pub tapped: bool,
    pub target_player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandSearchRecipientSpec {
    pub land_search_recipient: LandSearchRecipientLandSearchRecipient,
    pub land_search_recipient_version: i64,
    pub op: String,
}

pub fn parse_land_search_recipient_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LandSearchRecipientSpec> {
    const OP: &str = "land_search_recipient";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, K45_LAND_SEARCH_RECIPIENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!("`{OP}` unexpected keys; expected {K45_LAND_SEARCH_RECIPIENT_EXACT_KEYS:?}")));
    }
    let spec: LandSearchRecipientSpec = deserialize_strict(node, OP)?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_group_01_to_05() {
        let n1 = json!({
            "field": "card",
            "op": "eq",
            "value": "$source.ref"
        });
        let s1 = parse_eq_6591f2_spec(6, &n1).expect("eq_6591f2");
        assert_eq!(s1.op, "eq");
        let n2 = json!({
            "entry_tapped": false,
            "look_count": 7,
            "mana_value_limit": null,
            "maximum": 7,
            "minimum": 0,
            "op": "fixed_library_selection",
            "player": "$controller",
            "predicate_groups": [
                [
                    {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [
                            "land"
                        ],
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
                            "artifact",
                            "battle",
                            "creature",
                            "enchantment",
                            "planeswalker"
                        ],
                        "zones": [
                            "library"
                        ]
                    }
                ]
            ],
            "public_reveal": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "schema_version": 51,
            "selected_destination": "battlefield",
            "selected_reveal": true,
            "selection_policy": "up_to_matching",
            "total_mana_value_max": 4
        });
        let s2 = parse_fixed_library_selection_697ac2_spec(6, &n2).expect("fixed_library_selection_697ac2");
        assert_eq!(s2.op, "fixed_library_selection");
        let n3 = json!({
            "magecraft_rummage_ordinal": 1,
            "op": "choose_objects",
            "second": {
                "amount": 2,
                "groups": [
                    {
                        "kind": "players",
                        "relation": "opponents"
                    },
                    {
                        "controller_relation": "opponents",
                        "kind": "permanents",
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
                        "target_controller": null
                    }
                ],
                "op": "damage_fixed_set",
                "source": "$source"
            },
            "third": {
                "amount": 4,
                "color": "R",
                "op": "mana",
                "player": "$controller",
                "source": "$source"
            }
        });
        let s3 = parse_choose_objects_6fe9fd_spec(6, &n3).expect("choose_objects_6fe9fd");
        assert_eq!(s3.op, "choose_objects");
        let n4 = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "muster",
            "op": "place_counters",
            "source": "$source"
        });
        let s4 = parse_place_counters_6f81be_spec(6, &n4).expect("place_counters_6f81be");
        assert_eq!(s4.op, "place_counters");
        let n5 = json!({
            "actor": "$controller",
            "count": 13,
            "op": "choose_cards_apnap",
            "order_graveyard_arrivals": true,
            "players": "all",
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
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        let s5 = parse_choose_cards_apnap_6cf50e_spec(6, &n5).expect("choose_cards_apnap_6cf50e");
        assert_eq!(s5.op, "choose_cards_apnap");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = json!({
            "cost_per_counter": {
                "B": 0,
                "C": 0,
                "G": 0,
                "GENERIC": 2,
                "R": 0,
                "U": 0,
                "W": 0
            },
            "op": "cumulative_upkeep",
            "player": "$controller",
            "source": "$source"
        });
        let s6 = parse_cumulative_upkeep_698fea_spec(6, &n6).expect("cumulative_upkeep_698fea");
        assert_eq!(s6.op, "cumulative_upkeep");
        let n7 = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "blessing",
            "op": "place_counters",
            "source": "$source"
        });
        let s7 = parse_place_counters_773121_spec(6, &n7).expect("place_counters_773121");
        assert_eq!(s7.op, "place_counters");
        let n8 = json!({
            "op": "boonweaver_search_aura_attach",
            "player": "$controller",
            "schema_version": 1
        });
        let s8 = parse_boonweaver_search_aura_attach_spec(6, &n8).expect("boonweaver_search_aura_attach");
        assert_eq!(s8.op, "boonweaver_search_aura_attach");
        let n9 = json!({
            "attachment_kind": "aura",
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0"
        });
        let s9 = parse_attach_7a98a1_spec(6, &n9).expect("attach_7a98a1");
        assert_eq!(s9.op, "attach");
        let n10 = json!({
            "committed_damage_dealer_subtype": "sliver",
            "op": "choose_damage_dealer_token",
            "player": {
                "kind": "damage_dealer_controller_information",
                "schema_version": 2
            },
            "token": {
                "characteristics": {
                    "colors": [],
                    "literal_token_name_version": 1,
                    "power": "1",
                    "toughness": "1",
                    "type_line": "Token Creature \u{2014} Sliver"
                },
                "controller": {
                    "kind": "damage_dealer_controller_information",
                    "schema_version": 2
                },
                "name": "Sliver Token",
                "op": "create_token",
                "quantity": 1
            }
        });
        let s10 = parse_choose_damage_dealer_token_spec(6, &n10).expect("choose_damage_dealer_token");
        assert_eq!(s10.op, "choose_damage_dealer_token");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = json!({
            "controller": "$each_opponent",
            "each_opponent_upkeep_damage_emblem_version": 1,
            "emblem": {
                "abilities": [
                    {
                        "capabilities": [
                            "damage.amount.positive",
                            "damage.result.player_life",
                            "object.emblem.compiled_abilities",
                            "object.emblem.each_opponent_upkeep_damage",
                            "trigger.effect.fixed_event",
                            "trigger.placement.apnap"
                        ],
                        "event": "step.begin",
                        "kind": "triggered",
                        "semantic_key": "7b2a600b-d6c8-45ff-a7fc-06105d27111f:trigger:front:n2:granted:emblem:1",
                        "text": "At the beginning of your upkeep, this emblem deals 1 damage to you."
                    }
                ],
                "oracle_id": "7b2a600b-d6c8-45ff-a7fc-06105d27111f",
                "schema_version": 1
            },
            "op": "create_compiled_emblem"
        });
        let s11 = parse_create_compiled_emblem_7b2a60_spec(6, &n11).expect("create_compiled_emblem_7b2a60");
        assert_eq!(s11.op, "create_compiled_emblem");
        let n12 = json!({
            "controller": "$controller",
            "copy_batch": {
                "kind": "target_player_creatures",
                "schema_version": 1
            },
            "op": "create_token_batch"
        });
        let s12 = parse_create_token_batch_690bd1_spec(6, &n12).expect("create_token_batch_690bd1");
        assert_eq!(s12.op, "create_token_batch");
        let n13 = json!({
            "card": "$target.0",
            "op": "grant_target_graveyard_escape",
            "schema_version": 1
        });
        let s13 = parse_grant_target_graveyard_escape_spec(6, &n13).expect("grant_target_graveyard_escape");
        assert_eq!(s13.op, "grant_target_graveyard_escape");
        let n14 = json!({
            "graveyard_return_pair": {
                "schema_version": 1
            },
            "op": "choose_option",
            "player": "$controller"
        });
        let s14 = parse_choose_option_6fa722_spec(6, &n14).expect("choose_option_6fa722");
        assert_eq!(s14.op, "choose_option");
        let n15 = json!({
            "amount": 1,
            "op": "drain_opponent",
            "target": "$target_group.clause_0.0"
        });
        let s15 = parse_drain_opponent_73905f_spec(6, &n15).expect("drain_opponent_73905f");
        assert_eq!(s15.op, "drain_opponent");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = json!({
            "card": "$target.0",
            "cast_spell_suspend_version": 3,
            "op": "exile",
            "with_time_counters": 2
        });
        let s16 = parse_exile_780196_spec(6, &n16).expect("exile_780196");
        assert_eq!(s16.op, "exile");
        let n17 = json!({
            "minimum_total": 5,
            "op": "opponent_total_mana_exile_scan",
            "player": "$controller",
            "schema_version": 20,
            "scope": "opponents_total_mana_free_cast"
        });
        let s17 = parse_opponent_total_mana_exile_scan_spec(6, &n17).expect("opponent_total_mana_exile_scan");
        assert_eq!(s17.op, "opponent_total_mana_exile_scan");
        let n18 = json!({
            "card": "$target.0",
            "op": "restrict_permanent_actions_until_next_turn",
            "schema_version": 1
        });
        let s18 = parse_restrict_permanent_actions_until_next_turn_spec(6, &n18).expect("restrict_permanent_actions_until_next_turn");
        assert_eq!(s18.op, "restrict_permanent_actions_until_next_turn");
        let n19 = json!({
            "binding_id": "blink:post-return-spirit-counter",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 17,
                "tapped": false,
                "timing": "immediate"
            }
        });
        let s19 = parse_linked_exile_return_64824a_spec(6, &n19).expect("linked_exile_return_64824a");
        assert_eq!(s19.op, "linked_exile_return");
        let n20 = json!({
            "op": "choose_option",
            "options": [
                {
                    "id": "draw",
                    "label": "Draw step"
                },
                {
                    "id": "main",
                    "label": "Main phase"
                },
                {
                    "id": "combat",
                    "label": "Combat phase"
                }
            ],
            "player": "$context.player",
            "upkeep_skip_choice": 1
        });
        let s20 = parse_choose_option_676935_spec(6, &n20).expect("choose_option_676935");
        assert_eq!(s20.op, "choose_option");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = json!({
            "op": "search_cast_x_library_or_graveyard",
            "player": "$controller",
            "search": {
                "maximum_mana_value": {
                    "coefficient": 1,
                    "kind": "cast_x_effect_amount",
                    "schema_version": 1
                },
                "schema_version": 1
            }
        });
        let s21 = parse_search_cast_x_library_or_graveyard_spec(6, &n21).expect("search_cast_x_library_or_graveyard");
        assert_eq!(s21.op, "search_cast_x_library_or_graveyard");
        let n22 = json!({
            "card": "$target.0",
            "commander_entry_counter_riders": 1,
            "op": "place_counter_batch",
            "source": "$source"
        });
        let s22 = parse_place_counter_batch_778071_spec(6, &n22).expect("place_counter_batch_778071");
        assert_eq!(s22.op, "place_counter_batch");
        let n23 = json!({
            "op": "foul_renewal_regrow_creature_shrink",
            "player": "$controller"
        });
        let s23 = parse_foul_renewal_regrow_creature_shrink_spec(6, &n23).expect("foul_renewal_regrow_creature_shrink");
        assert_eq!(s23.op, "foul_renewal_regrow_creature_shrink");
        let n24 = json!({
            "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "excess_damage_treasure": {
                "schema_version": 1,
                "token": {
                    "characteristics": {
                        "activated_ability_profile": "tap_sac_any_color_mana_v1",
                        "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
                        "literal_token_name_version": 1,
                        "type_line": "Token Artifact \u{2014} Treasure"
                    },
                    "controller": "$controller",
                    "name": "Treasure Token",
                    "op": "create_token",
                    "quantity": 1,
                    "tapped": true
                }
            },
            "op": "damage",
            "source": "$source",
            "target": "$target.0"
        });
        let s24 = parse_damage_7dc7d9_spec(6, &n24).expect("damage_7dc7d9");
        assert_eq!(s24.op, "damage");
        let n25 = json!({
            "op": "choose_creature_sacrifice_look_top_x",
            "player": "$controller",
            "schema_version": 1
        });
        let s25 = parse_choose_creature_sacrifice_look_top_x_spec(6, &n25).expect("choose_creature_sacrifice_look_top_x");
        assert_eq!(s25.op, "choose_creature_sacrifice_look_top_x");
    }

    #[test]
    fn parses_group_26_to_29() {
        let n26 = json!({
            "field": "controller",
            "op": "eq",
            "value": "$source.controller"
        });
        let s26 = parse_eq_7532f0_spec(6, &n26).expect("eq_7532f0");
        assert_eq!(s26.op, "eq");
        let n27 = json!({
            "cast_spell_all_colors_bonus_version": 1,
            "characteristics": {
                "colors": [
                    "W"
                ],
                "keywords": [
                    "Flying",
                    "Vigilance"
                ],
                "literal_token_name_version": 1,
                "power": "4",
                "toughness": "4",
                "type_line": "Token Creature \u{2014} Angel"
            },
            "controller": "$controller",
            "name": "Angel Token",
            "op": "create_token",
            "quantity": 1
        });
        let s27 = parse_create_token_68cefb_spec(6, &n27).expect("create_token_68cefb");
        assert_eq!(s27.op, "create_token");
        let n28 = json!({
            "field": "player",
            "op": "eq",
            "value": "$source.controller"
        });
        let s28 = parse_eq_65ea36_spec(6, &n28).expect("eq_65ea36");
        assert_eq!(s28.op, "eq");
        let n29 = json!({
            "controller": "$controller",
            "copy_batch": {
                "kind": "opposing_entered_tokens_tapped",
                "schema_version": 7
            },
            "op": "create_token_batch"
        });
        let s29 = parse_create_token_batch_619e06_spec(6, &n29).expect("create_token_batch_619e06");
        assert_eq!(s29.op, "create_token_batch");
    }

    #[test]
    fn parses_group_30_to_33() {
        let n30 = json!({
            "evidence_amount": 9,
            "op": "memory_vampire_reflexive_cast",
            "player": "$controller",
            "players": "$targets",
            "schema_version": 1
        });
        let s30 = parse_memory_vampire_reflexive_cast_spec(6, &n30).expect("memory_vampire_reflexive_cast");
        assert_eq!(s30.op, "memory_vampire_reflexive_cast");
        let n31 = json!({
            "attack_copy_modified_version": 1,
            "attacking": true,
            "cleanup": {
                "action": "exile",
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "timing": "end_of_combat"
            },
            "controller": "$controller",
            "op": "attack_copy_attacking_modified_creatures",
            "tapped": true
        });
        let s31 = parse_attack_copy_attacking_modified_creatures_spec(6, &n31).expect("attack_copy_attacking_modified_creatures");
        assert_eq!(s31.op, "attack_copy_attacking_modified_creatures");
        let n32 = json!({
            "imprint_token_pair": "ability-exile:7adfd2262d640f3bcbcf608b",
            "op": "choose_artifact_imprint",
            "player": "$controller",
            "schema_version": 1
        });
        let s32 = parse_choose_artifact_imprint_spec(6, &n32).expect("choose_artifact_imprint");
        assert_eq!(s32.op, "choose_artifact_imprint");
        let n33 = json!({
            "etb_each_opponent_effect": {
                "cant_block": true,
                "colors": [
                    "R"
                ],
                "controlled_attack_each_combat": true,
                "controller": "$controller",
                "power": "1",
                "quantity": 1,
                "subtype": "Pirate",
                "toughness": "1"
            },
            "etb_each_opponent_effect_version": 1,
            "op": "etb_each_opponent_declaration_token"
        });
        let s33 = parse_etb_each_opponent_declaration_token_spec(6, &n33).expect("etb_each_opponent_declaration_token");
        assert_eq!(s33.op, "etb_each_opponent_declaration_token");
    }

    #[test]
    fn parses_group_34_to_37() {
        let n34 = json!({
            "op": "rescue_from_the_underworld_delayed_reanimate",
            "player": "$controller"
        });
        let s34 = parse_rescue_from_the_underworld_delayed_reanimate_spec(6, &n34).expect("rescue_from_the_underworld_delayed_reanimate");
        assert_eq!(s34.op, "rescue_from_the_underworld_delayed_reanimate");
        let n35 = json!({
            "op": "multi_bounce_roiling_waters",
            "player": "$controller"
        });
        let s35 = parse_multi_bounce_roiling_waters_spec(6, &n35).expect("multi_bounce_roiling_waters");
        assert_eq!(s35.op, "multi_bounce_roiling_waters");
        let n36 = json!({
            "attacker_controller": {
                "kind": "occurrence_controller_information",
                "schema_version": 1
            },
            "op": "attached_attacker_opponent_pump_or_controller_loss",
            "player": "$controller",
            "schema_version": 1
        });
        let s36 = parse_attached_attacker_opponent_pump_or_controller_loss_spec(6, &n36).expect("attached_attacker_opponent_pump_or_controller_loss");
        assert_eq!(s36.op, "attached_attacker_opponent_pump_or_controller_loss");
        let n37 = json!({
            "op": "upkeep_each_mill_exile_copy",
            "upkeep_each_mill_exile_copy_spec": {
                "card_type": "creature",
                "controller": "$source.controller",
                "keep_this_ability": true,
                "mill_count": 3,
                "optional": true
            },
            "upkeep_each_mill_exile_copy_version": 1
        });
        let s37 = parse_upkeep_each_mill_exile_copy_spec(6, &n37).expect("upkeep_each_mill_exile_copy");
        assert_eq!(s37.op, "upkeep_each_mill_exile_copy");
    }

    #[test]
    fn parses_group_38_to_41() {
        let n38 = json!({
            "event_card": "$context.card",
            "event_colors": "$context.colors",
            "event_identity": "$context.card_object_identity",
            "op": "destroy_sharing_color_with_event_object",
            "regeneration_prohibited": true,
            "schema_version": 1
        });
        let s38 = parse_destroy_sharing_color_with_event_object_spec(6, &n38).expect("destroy_sharing_color_with_event_object");
        assert_eq!(s38.op, "destroy_sharing_color_with_event_object");
        let n39 = json!({
            "count": 1,
            "op": "exile_random_graveyard_card_for_cast",
            "player": "$controller",
            "scope": "random_own_graveyard_exile_cast",
            "selection": {
                "maximum_mana_value": 3,
                "schema_version": 2,
                "subject": "instant or sorcery card",
                "subtype": null
            }
        });
        let s39 = parse_exile_random_graveyard_card_for_cast_spec(6, &n39).expect("exile_random_graveyard_card_for_cast");
        assert_eq!(s39.op, "exile_random_graveyard_card_for_cast");
        let n40 = json!({
            "counter": "indestructible",
            "op": "apply_other_creature_stat_counter_set",
            "power": 2,
            "schema_version": 1,
            "toughness": 2
        });
        let s40 = parse_apply_other_creature_stat_counter_set_spec(6, &n40).expect("apply_other_creature_stat_counter_set");
        assert_eq!(s40.op, "apply_other_creature_stat_counter_set");
        let n41 = json!({
            "op": "sycorax_villainous_choice",
            "player": "$controller",
            "schema_version": 1
        });
        let s41 = parse_sycorax_villainous_choice_spec(6, &n41).expect("sycorax_villainous_choice");
        assert_eq!(s41.op, "sycorax_villainous_choice");
    }

    #[test]
    fn parses_group_42_to_45() {
        let n42 = json!({
            "op": "resolve_stack_counter_name_scan",
            "schema_version": 1,
            "stack": "$target.0"
        });
        let s42 = parse_resolve_stack_counter_name_scan_spec(6, &n42).expect("resolve_stack_counter_name_scan");
        assert_eq!(s42.op, "resolve_stack_counter_name_scan");
        let n43 = json!({
            "amount": "$context.dies_distribute_source_counter_count",
            "counter_snapshot": "$context.dies_distribute_source_counter_snapshot",
            "dies_distribute_source_counters": {
                "controller_relation": "you",
                "counter_name": "+1/+1",
                "optional": true
            },
            "dies_distribute_source_counters_version": 1,
            "op": "offer_dies_distribute_source_counters",
            "player": "$controller",
            "source": "$stack"
        });
        let s43 = parse_offer_dies_distribute_source_counters_spec(6, &n43).expect("offer_dies_distribute_source_counters");
        assert_eq!(s43.op, "offer_dies_distribute_source_counters");
        let n44 = json!({
            "add_keyword": "Flying",
            "duration": "until_end_of_turn",
            "model": "revealed_library_top_creature",
            "op": "offer_revealed_top_copy",
            "player": "$controller",
            "receiver": "$source.zone_object",
            "schema_version": 1
        });
        let s44 = parse_offer_revealed_top_copy_spec(6, &n44).expect("offer_revealed_top_copy");
        assert_eq!(s44.op, "offer_revealed_top_copy");
        let n45 = json!({
            "land_search_recipient": {
                "controller": "$controller",
                "land_subtype": "forest",
                "optional": true,
                "tapped": true,
                "target_player": "$target.0"
            },
            "land_search_recipient_version": 1,
            "op": "land_search_recipient"
        });
        let s45 = parse_land_search_recipient_spec(6, &n45).expect("land_search_recipient");
        assert_eq!(s45.op, "land_search_recipient");
        assert!(parse_resolve_stack_counter_name_scan_spec(5, &n42).is_err());
    }
}
