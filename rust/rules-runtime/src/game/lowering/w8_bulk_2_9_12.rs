//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards whose `oracle_id` begins with hex
//! `a` or `b` (excluding `p2_*` and `card_level_only`), sorted by `oracle_id`
//! ascending, slice `[45:90]`, mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_11_bulk_2_9_12.json`).
//!
//! Covered opcode families (45 unique cards, tier `2_9`):
//!  1. `create_token` (`CreateTokenSpec`) — Pride Sovereign (a131c32d-2b4f-4ee4-aab2-ab05ab010978)
//!  2. `eq` (`EqSpec`) — Ink Dissolver (a138ca33-6ea4-468e-9cfb-c908ee62c516)
//!  3. `reanimate` (`ReanimateSpec`) — Phyrexian Delver (a13cbac0-4c76-4970-b61e-5f4e020ee95c)
//!  4. `intrinsic_attack_each_combat_if_able_v1` (`IntrinsicAttackEachCombatIfAbleV1Spec`) — Underworld Rage-Hound (a1418e8d-dea5-43e1-b041-3f6a88f9a6d7)
//!  5. `eq` (`EqSpec2`) — Armix, Filigree Thrasher (a1464164-fbda-43b5-988e-6e1da9bd9eef)
//!  6. `printed_keyword_list_v1` (`PrintedKeywordListV1Spec`) — Thundermane Dragon (a1602bd0-f346-43cf-86ec-1dd300a7f2ed)
//!  7. `activated_mana_fixed_result_v2` (`ActivatedManaFixedResultV2Spec`) — Peat Bog (a176924c-78fc-4151-b2b5-1547b1114a40)
//!  8. `eq` (`EqSpec3`) — The Gaffer (a177295e-3b58-4e46-a1cb-fc003a7a0848)
//!  9. `untap` (`UntapSpec`) — Zephyr Scribe (a1841bcc-738e-4f4b-a88f-571a93c59ad7)
//! 10. `intrinsic_entry_card_name_v1` (`IntrinsicEntryCardNameV1Spec`) — Pithing Needle (a188fe7e-68de-4c7c-806c-bfe8fc7b44bf)
//! 11. `truthy` (`TruthySpec`) — Ikra Shidiqi, the Usurper (a1a1761c-88e5-40b4-ba4c-60735c054b09)
//! 12. `exile_permanent` (`ExilePermanentSpec`) — Selesnya Charm (a1a49639-bcc4-4522-8862-c9fb13d40880)
//! 13. `place_counters` (`PlaceCountersSpec`) — Brave Brawler (a1a791be-71e6-4c1f-8717-08ca62d40de2)
//! 14. `scry` (`ScrySpec`) — The Grey Havens (a1a9695e-073b-4a65-b3ec-2cfddc23202a)
//! 15. `destroy` (`DestroySpec`) — Hope Charm (a1b5c83e-cf8b-4644-8315-35387a4f491f)
//! 16. `exile_self_and_nonflying_attacker` (`ExileSelfAndNonflyingAttackerSpec`) — Hunting Kavu (a1b7fbfc-c510-4b1c-a2b9-c1204c699393)
//! 17. `activated_mana_fixed_output_v1` (`ActivatedManaFixedOutputV1Spec`) — Eye of Ramos (a1bdea9f-56d0-411a-9da8-601dd6dc6d32)
//! 18. `discover` (`DiscoverSpec`) — Hidden Volcano (a1c7cd7a-0795-4135-b787-effeb981d95b)
//! 19. `eq` (`EqSpec4`) — Delver's Torch (a1c8b833-8c74-4f95-8a47-1dd41ef99361)
//! 20. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) — Baral's Expertise (a1cdcb8c-1e12-4d39-aa4a-db678a80df9c)
//! 21. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) — Seismic Stomp (a1d02a70-2543-45c6-a9a1-c1941f2f68f3)
//! 22. `proliferate` (`ProliferateSpec`) — Yawgmoth, Thran Physician (a1e232c0-dc38-47be-a5a0-f68bc1d86a29)
//! 23. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) — Echoing Decay (a1e46cc7-47da-4165-8c6b-f1cd2aa79aa5)
//! 24. `gt` (`GtSpec`) — Regenerations Restored (a1e691f3-a3e9-4cfa-a761-d7e020364dfa)
//! 25. `gt` (`GtSpec2`) — Venomous Fangs (a1ee715e-bab5-4edc-89ba-610cf71bb048)
//! 26. `eq` (`EqSpec5`) — Prickly Marmoset (a1ef3b31-b996-48ea-967a-2b56fb2fb22b)
//! 27. `p2_b6_50_wizard_mentor` (`P2B650WizardMentorSpec`) — Wizard Mentor (a1fb1b77-a49f-4447-bbe0-156407f192e2)
//! 28. `eq` (`EqSpec6`) — Identity Thief (a200daec-983c-4ea6-ae98-1c963b50fbb1)
//! 29. `activated_mana_fixed_output_v1` (`ActivatedManaFixedOutputV1Spec2`) — Sunbillow Verge (a202276b-1f1b-4277-95ee-26877a204f5e)
//! 30. `protect_stack_spell_from_counter` (`ProtectStackSpellFromCounterSpec`) — Vexing Shusher (a20a7cf8-2075-47ad-9229-36264b112e61)
//! 31. `choose_objects` (`ChooseObjectsSpec`) — Karn, the Great Creator (a20dd48d-d344-4db1-b0e9-a2b71c3cc9d1)
//! 32. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) — Brood Butcher (a20edb8d-219d-4d0f-8346-0c31064eb49f)
//! 33. `place_counters` (`PlaceCountersSpec2`) — Wren's Run Hydra (a2196bc3-2fe6-49d4-8c79-d6beb3d6c5d8)
//! 34. `eq` (`EqSpec7`) — Kithkin Mourncaller (a21e773e-1f23-42af-a1bf-b92c84b7436e)
//! 35. `life` (`LifeSpec`) — Professor of Zoomancy (a22b8220-b41d-4b58-aa68-2c65ce37c517)
//! 36. `eq` (`EqSpec8`) — Slagstone Refinery (a23c4378-9242-46a0-9f62-ca91f0baa428)
//! 37. `eq` (`EqSpec9`) — Curse of Chaos (a242af4b-5de6-4961-b684-f4bd809977c6)
//! 38. `eq` (`EqSpec10`) — Key to the City (a242c9bf-dab6-4996-bb3a-b4356f9ed0c9)
//! 39. `eq` (`EqSpec11`) — Conversion (a24e05fb-dffb-4400-b4ca-22fdde45e7a7)
//! 40. `ne` (`NeSpec`) — HYDRA Assault Robot (a2558476-5506-4a09-93fc-b8ab33c98985)
//! 41. `place_counters` (`PlaceCountersSpec3`) — Volcanic Villain (a257426d-70c9-4d58-bd8b-97ec38f6e133)
//! 42. `draw` (`DrawSpec`) — Óin the Brave (a25ba5cc-6ff8-4215-b70d-7e86e15e3c1a)
//! 43. `bounce` (`BounceSpec`) — Blinking Spirit (a26f6958-9bc8-46f8-8ca7-7f55098e1291)
//! 44. `eq` (`EqSpec12`) — Shared Animosity (a27445db-33f2-4571-98b5-83206b797484)
//! 45. `fixed_self_cast_restriction_v1` (`FixedSelfCastRestrictionV1Spec`) — Hewed Stone Retainers (a27938d2-9a15-4a87-9e77-dea37347cf62)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_12;`
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to `super::w8_bulk_2_9_12::parse_<op>_spec(ctx.schema_version, node)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_12_SCHEMA_VERSION: u16 = 6;

const K01_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K02_EQ_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K03_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K04_INTRINSIC_ATTACK_EACH_COMBAT_IF_ABLE_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const K05_EQ_2_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K06_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const K07_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const K08_EQ_3_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K09_UNTAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K10_INTRINSIC_ENTRY_CARD_NAME_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const K11_TRUTHY_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K12_EXILE_PERMANENT_EXACT_KEYS: &[&str] = &["card", "op"];
const K13_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K14_SCRY_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K15_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K16_EXILE_SELF_AND_NONFLYING_ATTACKER_EXACT_KEYS: &[&str] = &["exile_self_and_nonflying_attacker", "exile_self_and_nonflying_attacker_version", "op"];
const K17_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const K18_DISCOVER_EXACT_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K19_EQ_4_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K20_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K21_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "restriction", "set"];
const K22_PROLIFERATE_EXACT_KEYS: &[&str] = &["op", "proliferate_order_version"];
const K23_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "same_name_set_version", "toughness"];
const K24_GT_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K25_GT_2_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K26_EQ_5_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K27_P2_B6_50_WIZARD_MENTOR_EXACT_KEYS: &[&str] = &["op", "p2_b6_50_version", "player"];
const K28_EQ_6_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K29_ACTIVATED_MANA_FIXED_OUTPUT_V1_2_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];
const K30_PROTECT_STACK_SPELL_FROM_COUNTER_EXACT_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K31_CHOOSE_OBJECTS_EXACT_KEYS: &[&str] = &["op", "owned_face_up_artifact_exile_return", "player"];
const K32_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K33_PLACE_COUNTERS_2_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K34_EQ_7_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K35_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K36_EQ_8_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K37_EQ_9_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K38_EQ_10_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K39_EQ_11_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K40_NE_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K41_PLACE_COUNTERS_3_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K42_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K43_BOUNCE_EXACT_KEYS: &[&str] = &["card", "op"];
const K44_EQ_12_EXACT_KEYS: &[&str] = &["field", "op", "value"];
const K45_FIXED_SELF_CAST_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "op", "template_id"];

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    obj.len() == expected.len() && expected.iter().all(|key| obj.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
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
pub struct EqSpec {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicAttackEachCombatIfAbleV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec2 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedResultV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec3 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCardNameV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TruthySpec {
    pub field: String,
    pub op: String,
    pub value: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScrySpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSelfAndNonflyingAttackerSpecExileSelfAndNonflyingAttacker {
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSelfAndNonflyingAttackerSpec {
    pub exile_self_and_nonflying_attacker: ExileSelfAndNonflyingAttackerSpecExileSelfAndNonflyingAttacker,
    pub exile_self_and_nonflying_attacker_version: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoverSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec4 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpecSetQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<String>,
    pub known_to_actor: Option<Value>,
    pub minimum_color_count: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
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
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: GrantDeclarationRestrictionUntilEndOfTurnSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub op: String,
    pub restriction: String,
    pub set: GrantDeclarationRestrictionUntilEndOfTurnSpecSet,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateSpec {
    pub op: String,
    pub proliferate_order_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub same_name_set_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GtSpec {
    pub field: String,
    pub op: String,
    pub value: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GtSpec2 {
    pub field: String,
    pub op: String,
    pub value: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec5 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B650WizardMentorSpec {
    pub op: String,
    pub p2_b6_50_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec6 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1Spec2 {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectStackSpellFromCounterSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpecOwnedFaceUpArtifactExileReturn {
    pub rules_scope: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub op: String,
    pub owned_face_up_artifact_exile_return: ChooseObjectsSpecOwnedFaceUpArtifactExileReturn,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec2Amount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec2 {
    pub amount: PlaceCountersSpec2Amount,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec7 {
    pub field: String,
    pub op: String,
    pub value: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec8 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec9 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec10 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec11 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NeSpec {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec3 {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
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
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec12 {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCastRestrictionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub op: String,
    pub template_id: String,
}

// ---------------------------------------------------------------------------
// Schema-Versioned Strict Parsers
// ---------------------------------------------------------------------------

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::create_token: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::create_token: missing string op"))?;
    if op_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::create_token: expected op create_token, got {op_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::create_token: invalid spec: {err}"))
    })
}

pub fn parse_eq_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_EQ_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_EQ_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::reanimate: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_REANIMATE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::reanimate: missing string op"))?;
    if op_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::reanimate: expected op reanimate, got {op_value}"
        )));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::reanimate: invalid spec: {err}"))
    })
}

pub fn parse_intrinsic_attack_each_combat_if_able_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicAttackEachCombatIfAbleV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::intrinsic_attack_each_combat_if_able_v1: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::intrinsic_attack_each_combat_if_able_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_INTRINSIC_ATTACK_EACH_COMBAT_IF_ABLE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::intrinsic_attack_each_combat_if_able_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_INTRINSIC_ATTACK_EACH_COMBAT_IF_ABLE_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::intrinsic_attack_each_combat_if_able_v1: missing string op"))?;
    if op_value != "intrinsic_attack_each_combat_if_able_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::intrinsic_attack_each_combat_if_able_v1: expected op intrinsic_attack_each_combat_if_able_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<IntrinsicAttackEachCombatIfAbleV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::intrinsic_attack_each_combat_if_able_v1: invalid spec: {err}"))
    })
}

pub fn parse_eq_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec2> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_2: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_EQ_2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_EQ_2_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_2: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_2: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec2>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_2: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::printed_keyword_list_v1: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::printed_keyword_list_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::printed_keyword_list_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::printed_keyword_list_v1: missing string op"))?;
    if op_value != "printed_keyword_list_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::printed_keyword_list_v1: expected op printed_keyword_list_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::printed_keyword_list_v1: invalid spec: {err}"))
    })
}

pub fn parse_activated_mana_fixed_result_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivatedManaFixedResultV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_result_v2: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::activated_mana_fixed_result_v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_result_v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::activated_mana_fixed_result_v2: missing string op"))?;
    if op_value != "activated_mana_fixed_result_v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_result_v2: expected op activated_mana_fixed_result_v2, got {op_value}"
        )));
    }
    serde_json::from_value::<ActivatedManaFixedResultV2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::activated_mana_fixed_result_v2: invalid spec: {err}"))
    })
}

pub fn parse_eq_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec3> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_3: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_EQ_3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_EQ_3_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_3: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_3: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec3>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_3: invalid spec: {err}"))
    })
}

pub fn parse_untap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UntapSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::untap: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::untap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_UNTAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::untap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_UNTAP_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::untap: missing string op"))?;
    if op_value != "untap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::untap: expected op untap, got {op_value}"
        )));
    }
    serde_json::from_value::<UntapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::untap: invalid spec: {err}"))
    })
}

pub fn parse_intrinsic_entry_card_name_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicEntryCardNameV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::intrinsic_entry_card_name_v1: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::intrinsic_entry_card_name_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_INTRINSIC_ENTRY_CARD_NAME_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::intrinsic_entry_card_name_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_INTRINSIC_ENTRY_CARD_NAME_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::intrinsic_entry_card_name_v1: missing string op"))?;
    if op_value != "intrinsic_entry_card_name_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::intrinsic_entry_card_name_v1: expected op intrinsic_entry_card_name_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<IntrinsicEntryCardNameV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::intrinsic_entry_card_name_v1: invalid spec: {err}"))
    })
}

pub fn parse_truthy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TruthySpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::truthy: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::truthy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_TRUTHY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::truthy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_TRUTHY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::truthy: missing string op"))?;
    if op_value != "truthy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::truthy: expected op truthy, got {op_value}"
        )));
    }
    serde_json::from_value::<TruthySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::truthy: invalid spec: {err}"))
    })
}

pub fn parse_exile_permanent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePermanentSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::exile_permanent: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::exile_permanent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_EXILE_PERMANENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::exile_permanent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_EXILE_PERMANENT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::exile_permanent: missing string op"))?;
    if op_value != "exile_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::exile_permanent: expected op exile_permanent, got {op_value}"
        )));
    }
    serde_json::from_value::<ExilePermanentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::exile_permanent: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::place_counters: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_scry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScrySpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::scry: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::scry: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_SCRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::scry: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_SCRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::scry: missing string op"))?;
    if op_value != "scry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::scry: expected op scry, got {op_value}"
        )));
    }
    serde_json::from_value::<ScrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::scry: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::destroy: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_DESTROY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::destroy: missing string op"))?;
    if op_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::destroy: expected op destroy, got {op_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::destroy: invalid spec: {err}"))
    })
}

pub fn parse_exile_self_and_nonflying_attacker_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileSelfAndNonflyingAttackerSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::exile_self_and_nonflying_attacker: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::exile_self_and_nonflying_attacker: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_EXILE_SELF_AND_NONFLYING_ATTACKER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::exile_self_and_nonflying_attacker: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_EXILE_SELF_AND_NONFLYING_ATTACKER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::exile_self_and_nonflying_attacker: missing string op"))?;
    if op_value != "exile_self_and_nonflying_attacker" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::exile_self_and_nonflying_attacker: expected op exile_self_and_nonflying_attacker, got {op_value}"
        )));
    }
    serde_json::from_value::<ExileSelfAndNonflyingAttackerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::exile_self_and_nonflying_attacker: invalid spec: {err}"))
    })
}

pub fn parse_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_output_v1: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::activated_mana_fixed_output_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_output_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::activated_mana_fixed_output_v1: missing string op"))?;
    if op_value != "activated_mana_fixed_output_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_output_v1: expected op activated_mana_fixed_output_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<ActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::activated_mana_fixed_output_v1: invalid spec: {err}"))
    })
}

pub fn parse_discover_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscoverSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::discover: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::discover: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_DISCOVER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::discover: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_DISCOVER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::discover: missing string op"))?;
    if op_value != "discover" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::discover: expected op discover, got {op_value}"
        )));
    }
    serde_json::from_value::<DiscoverSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::discover: invalid spec: {err}"))
    })
}

pub fn parse_eq_4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec4> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_4: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_EQ_4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_4: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_EQ_4_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_4: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_4: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec4>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_4: invalid spec: {err}"))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::return_permanent_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::return_permanent_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::return_permanent_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::return_permanent_targets_to_owner_hand: missing string op"))?;
    if op_value != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::return_permanent_targets_to_owner_hand: expected op return_permanent_targets_to_owner_hand, got {op_value}"
        )));
    }
    serde_json::from_value::<ReturnPermanentTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::return_permanent_targets_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::grant_declaration_restriction_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::grant_declaration_restriction_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::grant_declaration_restriction_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::grant_declaration_restriction_until_end_of_turn: missing string op"))?;
    if op_value != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::grant_declaration_restriction_until_end_of_turn: expected op grant_declaration_restriction_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<GrantDeclarationRestrictionUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::grant_declaration_restriction_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_proliferate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProliferateSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::proliferate: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::proliferate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_PROLIFERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::proliferate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_PROLIFERATE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::proliferate: missing string op"))?;
    if op_value != "proliferate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::proliferate: expected op proliferate, got {op_value}"
        )));
    }
    serde_json::from_value::<ProliferateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::proliferate: invalid spec: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::modify_all_matching_permanents_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::modify_all_matching_permanents_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::modify_all_matching_permanents_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::modify_all_matching_permanents_until_end_of_turn: missing string op"))?;
    if op_value != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::modify_all_matching_permanents_until_end_of_turn: expected op modify_all_matching_permanents_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<ModifyAllMatchingPermanentsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::modify_all_matching_permanents_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_gt_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GtSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::gt: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::gt: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_GT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::gt: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_GT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::gt: missing string op"))?;
    if op_value != "gt" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::gt: expected op gt, got {op_value}"
        )));
    }
    serde_json::from_value::<GtSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::gt: invalid spec: {err}"))
    })
}

pub fn parse_gt_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GtSpec2> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::gt_2: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::gt_2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_GT_2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::gt_2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_GT_2_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::gt_2: missing string op"))?;
    if op_value != "gt" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::gt_2: expected op gt, got {op_value}"
        )));
    }
    serde_json::from_value::<GtSpec2>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::gt_2: invalid spec: {err}"))
    })
}

pub fn parse_eq_5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec5> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_5: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_5: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_EQ_5_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_5: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_EQ_5_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_5: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_5: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec5>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_5: invalid spec: {err}"))
    })
}

pub fn parse_p2_b6_50_wizard_mentor_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B650WizardMentorSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::p2_b6_50_wizard_mentor: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::p2_b6_50_wizard_mentor: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_P2_B6_50_WIZARD_MENTOR_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::p2_b6_50_wizard_mentor: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_P2_B6_50_WIZARD_MENTOR_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::p2_b6_50_wizard_mentor: missing string op"))?;
    if op_value != "p2_b6_50_wizard_mentor" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::p2_b6_50_wizard_mentor: expected op p2_b6_50_wizard_mentor, got {op_value}"
        )));
    }
    serde_json::from_value::<P2B650WizardMentorSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::p2_b6_50_wizard_mentor: invalid spec: {err}"))
    })
}

pub fn parse_eq_6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec6> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_6: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_EQ_6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_EQ_6_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_6: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_6: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec6>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_6: invalid spec: {err}"))
    })
}

pub fn parse_activated_mana_fixed_output_v1_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivatedManaFixedOutputV1Spec2> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_output_v1_2: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::activated_mana_fixed_output_v1_2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_ACTIVATED_MANA_FIXED_OUTPUT_V1_2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_output_v1_2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_ACTIVATED_MANA_FIXED_OUTPUT_V1_2_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::activated_mana_fixed_output_v1_2: missing string op"))?;
    if op_value != "activated_mana_fixed_output_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::activated_mana_fixed_output_v1_2: expected op activated_mana_fixed_output_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<ActivatedManaFixedOutputV1Spec2>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::activated_mana_fixed_output_v1_2: invalid spec: {err}"))
    })
}

pub fn parse_protect_stack_spell_from_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProtectStackSpellFromCounterSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::protect_stack_spell_from_counter: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::protect_stack_spell_from_counter: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_PROTECT_STACK_SPELL_FROM_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::protect_stack_spell_from_counter: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_PROTECT_STACK_SPELL_FROM_COUNTER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::protect_stack_spell_from_counter: missing string op"))?;
    if op_value != "protect_stack_spell_from_counter" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::protect_stack_spell_from_counter: expected op protect_stack_spell_from_counter, got {op_value}"
        )));
    }
    serde_json::from_value::<ProtectStackSpellFromCounterSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::protect_stack_spell_from_counter: invalid spec: {err}"))
    })
}

pub fn parse_choose_objects_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::choose_objects: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::choose_objects: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_CHOOSE_OBJECTS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::choose_objects: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_CHOOSE_OBJECTS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::choose_objects: missing string op"))?;
    if op_value != "choose_objects" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::choose_objects: expected op choose_objects, got {op_value}"
        )));
    }
    serde_json::from_value::<ChooseObjectsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::choose_objects: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::modify_stats_until_end_of_turn: missing string op"))?;
    if op_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec2> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters_2: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::place_counters_2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_PLACE_COUNTERS_2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters_2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_PLACE_COUNTERS_2_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::place_counters_2: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters_2: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec2>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::place_counters_2: invalid spec: {err}"))
    })
}

pub fn parse_eq_7_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec7> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_7: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_7: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_EQ_7_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_7: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_EQ_7_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_7: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_7: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec7>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_7: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::life: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_LIFE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::life: missing string op"))?;
    if op_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::life: expected op life, got {op_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::life: invalid spec: {err}"))
    })
}

pub fn parse_eq_8_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec8> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_8: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_8: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_EQ_8_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_8: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_EQ_8_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_8: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_8: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec8>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_8: invalid spec: {err}"))
    })
}

pub fn parse_eq_9_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec9> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_9: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_9: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_EQ_9_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_9: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_EQ_9_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_9: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_9: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec9>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_9: invalid spec: {err}"))
    })
}

pub fn parse_eq_10_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec10> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_10: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_10: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_EQ_10_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_10: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_EQ_10_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_10: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_10: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec10>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_10: invalid spec: {err}"))
    })
}

pub fn parse_eq_11_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec11> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_11: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_11: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_EQ_11_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_11: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_EQ_11_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_11: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_11: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec11>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_11: invalid spec: {err}"))
    })
}

pub fn parse_ne_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<NeSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::ne: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::ne: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_NE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::ne: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_NE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::ne: missing string op"))?;
    if op_value != "ne" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::ne: expected op ne, got {op_value}"
        )));
    }
    serde_json::from_value::<NeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::ne: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec3> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters_3: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::place_counters_3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_PLACE_COUNTERS_3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters_3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_PLACE_COUNTERS_3_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::place_counters_3: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::place_counters_3: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec3>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::place_counters_3: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::draw: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::draw: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::draw: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::draw: invalid spec: {err}"))
    })
}

pub fn parse_bounce_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::bounce: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::bounce: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_BOUNCE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::bounce: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_BOUNCE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::bounce: missing string op"))?;
    if op_value != "bounce" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::bounce: expected op bounce, got {op_value}"
        )));
    }
    serde_json::from_value::<BounceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::bounce: invalid spec: {err}"))
    })
}

pub fn parse_eq_12_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EqSpec12> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_12: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::eq_12: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_EQ_12_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_12: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_EQ_12_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::eq_12: missing string op"))?;
    if op_value != "eq" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::eq_12: expected op eq, got {op_value}"
        )));
    }
    serde_json::from_value::<EqSpec12>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::eq_12: invalid spec: {err}"))
    })
}

pub fn parse_fixed_self_cast_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCastRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::fixed_self_cast_restriction_v1: requires schema_version >= {MIN_W8_BULK_2_9_12_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_12::fixed_self_cast_restriction_v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_FIXED_SELF_CAST_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::fixed_self_cast_restriction_v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_FIXED_SELF_CAST_RESTRICTION_V1_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_12::fixed_self_cast_restriction_v1: missing string op"))?;
    if op_value != "fixed_self_cast_restriction_v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_12::fixed_self_cast_restriction_v1: expected op fixed_self_cast_restriction_v1, got {op_value}"
        )));
    }
    serde_json::from_value::<FixedSelfCastRestrictionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_12::fixed_self_cast_restriction_v1: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 entries + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_group_01_to_05() {
        let n1: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [\"Lifelink\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Cat\"}, \"controller\": \"$controller\", \"name\": \"Cat Token\", \"op\": \"create_token\", \"quantity\": 2}").expect("valid json");
        let s1 = parse_create_token_spec(6, &n1).expect("create_token");
        assert_eq!(s1.op, "create_token");
        let n2: Value = serde_json::from_str("{\"field\": \"step\", \"op\": \"eq\", \"value\": \"upkeep\"}").expect("valid json");
        let s2 = parse_eq_spec(6, &n2).expect("eq");
        assert_eq!(s2.op, "eq");
        let n3: Value = serde_json::from_str("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": false}").expect("valid json");
        let s3 = parse_reanimate_spec(6, &n3).expect("reanimate");
        assert_eq!(s3.op, "reanimate");
        let n4: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"active_zone\": \"battlefield\", \"event\": \"combat.declaration\", \"op\": \"intrinsic_attack_each_combat_if_able_v1\", \"template_id\": \"intrinsic-attack-each-combat-if-able-v1\"}").expect("valid json");
        let s4 = parse_intrinsic_attack_each_combat_if_able_v1_spec(6, &n4).expect("intrinsic_attack_each_combat_if_able_v1");
        assert_eq!(s4.op, "intrinsic_attack_each_combat_if_able_v1");
        let n5: Value = serde_json::from_str("{\"field\": \"card\", \"op\": \"eq\", \"value\": \"$source.ref\"}").expect("valid json");
        let s5 = parse_eq_2_spec(6, &n5).expect("eq_2");
        assert_eq!(s5.op, "eq");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"active_zone\": \"battlefield\", \"event\": \"continuous\", \"op\": \"printed_keyword_list_v1\", \"template_id\": \"printed-keyword-list-v1\"}").expect("valid json");
        let s6 = parse_printed_keyword_list_v1_spec(6, &n6).expect("printed_keyword_list_v1");
        assert_eq!(s6.op, "printed_keyword_list_v1");
        let n7: Value = serde_json::from_str("{\"ability_id\": \"ability:ab2\", \"active_zone\": \"battlefield\", \"event\": \"activate\", \"op\": \"activated_mana_fixed_result_v2\", \"template_id\": \"activated-mana-fixed-result-v2\"}").expect("valid json");
        let s7 = parse_activated_mana_fixed_result_v2_spec(6, &n7).expect("activated_mana_fixed_result_v2");
        assert_eq!(s7.op, "activated_mana_fixed_result_v2");
        let n8: Value = serde_json::from_str("{\"field\": \"step\", \"op\": \"eq\", \"value\": \"end_step\"}").expect("valid json");
        let s8 = parse_eq_3_spec(6, &n8).expect("eq_3");
        assert_eq!(s8.op, "eq");
        let n9: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"op\": \"untap\"}").expect("valid json");
        let s9 = parse_untap_spec(6, &n9).expect("untap");
        assert_eq!(s9.op, "untap");
        let n10: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"active_zone\": \"all\", \"event\": \"zone.change\", \"op\": \"intrinsic_entry_card_name_v1\", \"template_id\": \"intrinsic-entry-card-name-v1\"}").expect("valid json");
        let s10 = parse_intrinsic_entry_card_name_v1_spec(6, &n10).expect("intrinsic_entry_card_name_v1");
        assert_eq!(s10.op, "intrinsic_entry_card_name_v1");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"field\": \"combat\", \"op\": \"truthy\", \"value\": true}").expect("valid json");
        let s11 = parse_truthy_spec(6, &n11).expect("truthy");
        assert_eq!(s11.op, "truthy");
        let n12: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"exile_permanent\"}").expect("valid json");
        let s12 = parse_exile_permanent_spec(6, &n12).expect("exile_permanent");
        assert_eq!(s12.op, "exile_permanent");
        let n13: Value = serde_json::from_str("{\"amount\": 2, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s13 = parse_place_counters_spec(6, &n13).expect("place_counters");
        assert_eq!(s13.op, "place_counters");
        let n14: Value = serde_json::from_str("{\"count\": 1, \"op\": \"scry\", \"player\": \"$controller\"}").expect("valid json");
        let s14 = parse_scry_spec(6, &n14).expect("scry");
        assert_eq!(s14.op, "scry");
        let n15: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"destroy\"}").expect("valid json");
        let s15 = parse_destroy_spec(6, &n15).expect("destroy");
        assert_eq!(s15.op, "destroy");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"exile_self_and_nonflying_attacker\": {\"source\": \"$source.zone_object\", \"target\": \"$target.0\"}, \"exile_self_and_nonflying_attacker_version\": 1, \"op\": \"exile_self_and_nonflying_attacker\"}").expect("valid json");
        let s16 = parse_exile_self_and_nonflying_attacker_spec(6, &n16).expect("exile_self_and_nonflying_attacker");
        assert_eq!(s16.op, "exile_self_and_nonflying_attacker");
        let n17: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"active_zone\": \"battlefield\", \"event\": \"activate\", \"op\": \"activated_mana_fixed_output_v1\", \"template_id\": \"activated-mana-fixed-output-v1\"}").expect("valid json");
        let s17 = parse_activated_mana_fixed_output_v1_spec(6, &n17).expect("activated_mana_fixed_output_v1");
        assert_eq!(s17.op, "activated_mana_fixed_output_v1");
        let n18: Value = serde_json::from_str("{\"amount\": 4, \"op\": \"discover\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        let s18 = parse_discover_spec(6, &n18).expect("discover");
        assert_eq!(s18.op, "discover");
        let n19: Value = serde_json::from_str("{\"field\": \"source_attachment_target_ref\", \"op\": \"eq\", \"value\": \"$context.card\"}").expect("valid json");
        let s19 = parse_eq_4_spec(6, &n19).expect("eq_4");
        assert_eq!(s19.op, "eq");
        let n20: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 3, \"op\": \"return_permanent_targets_to_owner_hand\"}").expect("valid json");
        let s20 = parse_return_permanent_targets_to_owner_hand_spec(6, &n20).expect("return_permanent_targets_to_owner_hand");
        assert_eq!(s20.op, "return_permanent_targets_to_owner_hand");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": \"cant_block\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}}").expect("valid json");
        let s21 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n21).expect("grant_declaration_restriction_until_end_of_turn");
        assert_eq!(s21.op, "grant_declaration_restriction_until_end_of_turn");
        let n22: Value = serde_json::from_str("{\"op\": \"proliferate\", \"proliferate_order_version\": 1}").expect("valid json");
        let s22 = parse_proliferate_spec(6, &n22).expect("proliferate");
        assert_eq!(s22.op, "proliferate");
        let n23: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": -2, \"same_name_set_version\": 1, \"toughness\": -2}").expect("valid json");
        let s23 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n23).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s23.op, "modify_all_matching_permanents_until_end_of_turn");
        let n24: Value = serde_json::from_str("{\"field\": \"amount\", \"op\": \"gt\", \"value\": 0}").expect("valid json");
        let s24 = parse_gt_spec(6, &n24).expect("gt");
        assert_eq!(s24.op, "gt");
        let n25: Value = serde_json::from_str("{\"field\": \"amount\", \"op\": \"gt\", \"value\": 0}").expect("valid json");
        let s25 = parse_gt_2_spec(6, &n25).expect("gt_2");
        assert_eq!(s25.op, "gt");
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"field\": \"player\", \"op\": \"eq\", \"value\": \"$source.controller\"}").expect("valid json");
        let s26 = parse_eq_5_spec(6, &n26).expect("eq_5");
        assert_eq!(s26.op, "eq");
        let n27: Value = serde_json::from_str("{\"op\": \"p2_b6_50_wizard_mentor\", \"p2_b6_50_version\": 1, \"player\": \"$controller\"}").expect("valid json");
        let s27 = parse_p2_b6_50_wizard_mentor_spec(6, &n27).expect("p2_b6_50_wizard_mentor");
        assert_eq!(s27.op, "p2_b6_50_wizard_mentor");
        let n28: Value = serde_json::from_str("{\"field\": \"attacker\", \"op\": \"eq\", \"value\": \"$source\"}").expect("valid json");
        let s28 = parse_eq_6_spec(6, &n28).expect("eq_6");
        assert_eq!(s28.op, "eq");
        let n29: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"active_zone\": \"battlefield\", \"event\": \"activate\", \"op\": \"activated_mana_fixed_output_v1\", \"template_id\": \"activated-mana-fixed-output-v1\"}").expect("valid json");
        let s29 = parse_activated_mana_fixed_output_v1_2_spec(6, &n29).expect("activated_mana_fixed_output_v1_2");
        assert_eq!(s29.op, "activated_mana_fixed_output_v1");
        let n30: Value = serde_json::from_str("{\"op\": \"protect_stack_spell_from_counter\", \"schema_version\": 1, \"stack\": \"$target.0\"}").expect("valid json");
        let s30 = parse_protect_stack_spell_from_counter_spec(6, &n30).expect("protect_stack_spell_from_counter");
        assert_eq!(s30.op, "protect_stack_spell_from_counter");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"op\": \"choose_objects\", \"owned_face_up_artifact_exile_return\": {\"rules_scope\": \"commander\", \"schema_version\": 1}, \"player\": \"$controller\"}").expect("valid json");
        let s31 = parse_choose_objects_spec(6, &n31).expect("choose_objects");
        assert_eq!(s31.op, "choose_objects");
        let n32: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -2, \"toughness\": -2}").expect("valid json");
        let s32 = parse_modify_stats_until_end_of_turn_spec(6, &n32).expect("modify_stats_until_end_of_turn");
        assert_eq!(s32.op, "modify_stats_until_end_of_turn");
        let n33: Value = serde_json::from_str("{\"amount\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s33 = parse_place_counters_2_spec(6, &n33).expect("place_counters_2");
        assert_eq!(s33.op, "place_counters");
        let n34: Value = serde_json::from_str("{\"field\": \"permanent_state_version\", \"op\": \"eq\", \"value\": 1}").expect("valid json");
        let s34 = parse_eq_7_spec(6, &n34).expect("eq_7");
        assert_eq!(s34.op, "eq");
        let n35: Value = serde_json::from_str("{\"delta\": 1, \"op\": \"life\", \"player\": \"$controller\"}").expect("valid json");
        let s35 = parse_life_spec(6, &n35).expect("life");
        assert_eq!(s35.op, "life");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"field\": \"to\", \"op\": \"eq\", \"value\": \"exile\"}").expect("valid json");
        let s36 = parse_eq_8_spec(6, &n36).expect("eq_8");
        assert_eq!(s36.op, "eq");
        let n37: Value = serde_json::from_str("{\"field\": \"source_attached_player\", \"op\": \"eq\", \"value\": \"$context.defender\"}").expect("valid json");
        let s37 = parse_eq_9_spec(6, &n37).expect("eq_9");
        assert_eq!(s37.op, "eq");
        let n38: Value = serde_json::from_str("{\"field\": \"card\", \"op\": \"eq\", \"value\": \"$source.ref\"}").expect("valid json");
        let s38 = parse_eq_10_spec(6, &n38).expect("eq_10");
        assert_eq!(s38.op, "eq");
        let n39: Value = serde_json::from_str("{\"field\": \"step\", \"op\": \"eq\", \"value\": \"upkeep\"}").expect("valid json");
        let s39 = parse_eq_11_spec(6, &n39).expect("eq_11");
        assert_eq!(s39.op, "eq");
        let n40: Value = serde_json::from_str("{\"field\": \"card\", \"op\": \"ne\", \"value\": \"$source.ref\"}").expect("valid json");
        let s40 = parse_ne_spec(6, &n40).expect("ne");
        assert_eq!(s40.op, "ne");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"amount\": 2, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s41 = parse_place_counters_3_spec(6, &n41).expect("place_counters_3");
        assert_eq!(s41.op, "place_counters");
        let n42: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s42 = parse_draw_spec(6, &n42).expect("draw");
        assert_eq!(s42.op, "draw");
        let n43: Value = serde_json::from_str("{\"card\": \"$source\", \"op\": \"bounce\"}").expect("valid json");
        let s43 = parse_bounce_spec(6, &n43).expect("bounce");
        assert_eq!(s43.op, "bounce");
        let n44: Value = serde_json::from_str("{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}").expect("valid json");
        let s44 = parse_eq_12_spec(6, &n44).expect("eq_12");
        assert_eq!(s44.op, "eq");
        let n45: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"active_zone\": \"playable\", \"event\": \"cast.restriction\", \"op\": \"fixed_self_cast_restriction_v1\", \"template_id\": \"fixed-self-cast-restriction-v1\"}").expect("valid json");
        let s45 = parse_fixed_self_cast_restriction_v1_spec(6, &n45).expect("fixed_self_cast_restriction_v1");
        assert_eq!(s45.op, "fixed_self_cast_restriction_v1");
    }

    #[test]
    fn rejects_old_schema_and_unknown_keys() {
        let valid: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [\"Lifelink\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Cat\"}, \"controller\": \"$controller\", \"name\": \"Cat Token\", \"op\": \"create_token\", \"quantity\": 2}").expect("valid json");
        assert!(parse_create_token_spec(5, &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_create_token_spec(6, &extra).is_err());
    }
}
