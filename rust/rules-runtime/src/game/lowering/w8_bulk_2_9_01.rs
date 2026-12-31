//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards whose `oracle_id` begins with hex
//! `0`, `1`, or `2` (excluding `p2_*`, `card_level_only`, and all already-lowered
//! or sibling-covered cards/ops), mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8t_15_bulk_2_9_01.json`).
//!
//! Covered opcode families (45 unique cards, tier `2_9`):
//!  1. `fixed_self_counter_keyword_action` (`FixedSelfCounterKeywordActionSpec`) — Pteramander (00187de2-bc48-4137-97d8-a9a0fafc76c1)
//!  2. `tap` (`TapSpec`) — Waterknot (002100cd-1ab1-44da-93a0-1269d47a712a)
//!  3. `choose_untap_lands` (`ChooseUntapLandsSpec`) — Palinchron (0023888e-7bec-43e0-8dee-d1a4eb94b372)
//!  4. `create_token_then_counters` (`CreateTokenThenCountersSpec`) — Lattice Library (0030578c-afaf-4072-a62b-2510bdceb64a)
//!  5. `life` (`LifeSpec`) — South Wind Avatar (003e5dc6-8b26-4a0a-a50b-5f0806a7bacd)
//!  6. `draw` (`DrawSpec`) — Kindred Discovery (005ee549-1bf5-478f-bc3f-3e791bd7eecf)
//!  7. `damage` (`DamageSpec`) — Goblin Barrage (0071723e-388d-4ae7-bc99-c143dd356c63)
//!  8. `bounce` (`BounceSpec`) — Thopter Assembly (007c110d-4364-41e5-a8bc-6ac05ecbbd00)
//!  9. `destroy` (`DestroySpec`) — Vivisection Evangelist (007f3b20-d58b-4986-8de8-9e419af88628)
//! 10. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Witch's Mark (00807825-88e5-4b88-8527-a49f553a91be)
//! 11. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) — Magma Sliver (008ac258-763c-4379-bfcd-b9cc4d7296dd)
//! 12. `offer_optional_effect` (`OfferOptionalEffectSpec`) — Deem Worthy (008c92bc-3022-4d34-aa04-584576ff8f8e)
//! 13. `remove_counters` (`RemoveCountersSpec`) — Coalition Relic (008cb342-79f5-4df6-a6b7-0e9e22ed693f)
//! 14. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Fear of Falling (00ba96e0-42a7-432a-a500-5e607d75a358)
//! 15. `return_graveyard_card_to_owner_hand` (`ReturnGraveyardCardToOwnerHandSpec`) — Demonic Vigor (00cb93a8-5d33-4c6a-9e2a-4b3560f76f3f)
//! 16. `reanimate` (`ReanimateSpec`) — Puppeteer Clique (00e0b103-892c-49b3-836d-867fff197bbd)
//! 17. `fixed_library_selection` (`FixedLibrarySelectionSpec`) — Lantern of Revealing (00e25126-b807-4753-ba63-9a533755e5ce)
//! 18. `exile_until_instant_or_sorcery` (`ExileUntilInstantOrSorcerySpec`) — Dazzling Sphinx (00e8b4c9-3a79-4864-a730-c0081d397c5b)
//! 19. `place_counter_batch` (`PlaceCounterBatchSpec`) — Sagu Pummeler (00f1d167-c143-471d-bd52-da2a65d087c4)
//! 20. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) — Shrewd Hatchling (011371f0-a7f1-47a5-9883-22a14cfe4de9)
//! 21. `ninjutsu_entry` (`NinjutsuEntrySpec`) — Higure, the Still Wind (01197456-62f1-4bc0-9f2f-127f97f9b05d)
//! 22. `discard_hands_then_draw` (`DiscardHandsThenDrawSpec`) — Heartwarming Redemption (011af4c1-e8ed-44bf-b7b5-dfdc18524cd0)
//! 23. `damage_fixed_set` (`DamageFixedSetSpec`) — Arc Mage (011bb6cc-f1a1-4790-befc-373acabf63b8)
//! 24. `destroy_all` (`DestroyAllSpec`) — Fracturing Gust (011d4f47-c6fd-434b-98f2-2f558fbff40b)
//! 25. `recycle_graveyards_into_libraries` (`RecycleGraveyardsIntoLibrariesSpec`) — Campfire (011ff7a5-6bce-4784-a19b-e74f7b49b8f1)
//! 26. `create_token` (`CreateTokenSpec`) — Tyranid Harridan (01432542-2ea7-45bc-bc90-151516faee0e)
//! 27. `creature_power_damage` (`CreaturePowerDamageSpec`) — Pheres-Band Brawler (01499544-6850-49f0-a66e-113df19c4340)
//! 28. `miracle_cast_choice` (`MiracleCastChoiceSpec`) — Metamorphosis Fanatic (017aa9b3-a8ea-4588-9c50-e914a7d8e4ee)
//! 29. `place_counters` (`PlaceCountersSpec`) — Foe-liage (017cadd8-55ee-497a-84d4-6535173bc1eb)
//! 30. `fixed_hand_inspection` (`FixedHandInspectionSpec`) — Gix's Caress (0180bed7-892a-4af9-ac4b-96c9cd4beb42)
//! 31. `unearth` (`UnearthSpec`) — Royal Warden (0192ba05-6144-4fec-a803-462ecdf64195)
//! 32. `choose_option` (`ChooseOptionSpec`) — Jareth, Leonine Titan (019aa6a6-7be8-4c3d-8f3e-4ccce2b9c3d3)
//! 33. `extort` (`ExtortSpec`) — Syndicate Heavy (01becf76-aa53-4fd5-94c1-665c64674219)
//! 34. `grant_keyword_until_end_of_turn` (`GrantKeywordUntilEndOfTurnSpec`) — Eight-and-a-Half-Tails (01c8d29f-4924-4d55-80bc-0c0c06bcb733)
//! 35. `draw_each_player` (`DrawEachPlayerSpec`) — Master of the Feast (01dc86f3-5ebb-4b10-bf68-8fc9f232c724)
//! 36. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) — Sphinx's Insight (01f675c3-d1c4-45c8-8a2e-75f535db3025)
//! 37. `counter_unless_pay` (`CounterUnlessPaySpec`) — Reasonable Doubt (020503f5-0915-4cd5-a617-1c7bde045e10)
//! 38. `linked_exile_return` (`LinkedExileReturnSpec`) — Justiciar's Portal (0214805d-d207-42da-a25f-2a8e1990904e)
//! 39. `place_counters_on_targets` (`PlaceCountersOnTargetsSpec`) — Greater Werewolf (02847b0d-03a1-4e30-902e-60bdf6952c58)
//! 40. `phase_out_permanent` (`PhaseOutPermanentSpec`) — Blink Dog (02a7d95a-0a45-4aa3-b5b8-01c0b36462d8)
//! 41. `exile_public_graveyard_card` (`ExilePublicGraveyardCardSpec`) — Funeral Pyre (02af53c1-83e6-447f-908b-2757c8aa445c)
//! 42. `encore_tokens` (`EncoreTokensSpec`) — Impulsivity (02b6900b-219f-4832-8f93-6ef27ee76c0c)
//! 43. `choose_creature_type` (`ChooseCreatureTypeSpec`) — Mistform Wall (02c4abd0-9a68-4a85-954b-3f64666c1f8d)
//! 44. `surveil` (`SurveilSpec`) — Lydia Frye (0315f5e7-2867-428e-8e43-66dda0db57a0)
//! 45. `self_zone_move` (`SelfZoneMoveSpec`) — Haunted Dead (03259490-a789-4f96-8c5b-b410425bdd02)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_01;`
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to `super::w8_bulk_2_9_01::parse_<op>_spec(ctx.schema_version, node)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_01_SCHEMA_VERSION: u16 = 6;

const K01_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K02_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K03_CHOOSE_UNTAP_LANDS_EXACT_KEYS: &[&str] = &["controller_scope", "maximum", "op", "player"];
const K04_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "schema_version", "source", "token", "token_mechanics"];
const K05_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K06_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K07_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K08_BOUNCE_EXACT_KEYS: &[&str] = &["card", "op"];
const K09_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K10_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const K11_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K12_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K13_REMOVE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "first_main_charge_removal_mana_version", "op", "source"];
const K14_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "keywords", "op", "power", "remove_keywords", "schema_version", "toughness", "until_controller_next_turn"];
const K15_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "expected_zone_change_counter", "op", "schema_version"];
const K16_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "followup", "op", "schema_version", "tapped"];
const K17_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["entry_tapped", "look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const K18_EXILE_UNTIL_INSTANT_OR_SORCERY_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "supplier"];
const K19_PLACE_COUNTER_BATCH_EXACT_KEYS: &[&str] = &["card", "op", "placements", "source"];
const K20_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];
const K21_NINJUTSU_ENTRY_EXACT_KEYS: &[&str] = &["attack_target", "op"];
const K22_DISCARD_HANDS_THEN_DRAW_EXACT_KEYS: &[&str] = &["actor", "offset", "op", "players", "reduction", "schema_version"];
const K23_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "announced_allocation", "op", "source"];
const K24_DESTROY_ALL_EXACT_KEYS: &[&str] = &["followup", "op", "set", "source"];
const K25_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS: &[&str] = &["op", "player", "recycling"];
const K26_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K27_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K28_MIRACLE_CAST_CHOICE_EXACT_KEYS: &[&str] = &["cost", "op"];
const K29_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K30_FIXED_HAND_INSPECTION_EXACT_KEYS: &[&str] = &["action", "inspection", "op", "player", "predicate", "target"];
const K31_UNEARTH_EXACT_KEYS: &[&str] = &["action", "op"];
const K32_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K33_EXTORT_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];
const K34_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["ability_fragment", "card", "keyword", "op"];
const K35_DRAW_EACH_PLAYER_EXACT_KEYS: &[&str] = &["count", "op", "scope"];
const K36_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K37_COUNTER_UNLESS_PAY_EXACT_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const K38_LINKED_EXILE_RETURN_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K39_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS: &[&str] = &["end_combat_block_counterparts", "op"];
const K40_PHASE_OUT_PERMANENT_EXACT_KEYS: &[&str] = &["op", "schema_version", "subject"];
const K41_EXILE_PUBLIC_GRAVEYARD_CARD_EXACT_KEYS: &[&str] = &["card", "op"];
const K42_ENCORE_TOKENS_EXACT_KEYS: &[&str] = &["copy_snapshot", "copy_source_logical_object_id", "op", "source_zone"];
const K43_CHOOSE_CREATURE_TYPE_EXACT_KEYS: &[&str] = &["card", "excluded", "op", "schema_version"];
const K44_SURVEIL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K45_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    obj.len() == expected.len() && expected.iter().all(|key| obj.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: TapSpecCard,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseUntapLandsSpec {
    pub controller_scope: String,
    pub maximum: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecAmount {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecTokenCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpecToken {
    pub characteristics: CreateTokenThenCountersSpecTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpec {
    pub amount: CreateTokenThenCountersSpecAmount,
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: CreateTokenThenCountersSpecToken,
    pub token_mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecDelta {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: LifeSpecDelta,
    pub op: String,
    pub player: String,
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
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecEffectsItem {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPaymentPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: String,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: OfferOptionalManaPaymentSpecPaymentPredicate,
    pub requirements: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub effects: Vec<OfferOptionalManaPaymentSpecEffectsItem>,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyStatsUntilEndOfTurnSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<OfferOptionalEffectSpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub first_main_charge_removal_mana_version: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub remove_keywords: Vec<String>,
    pub schema_version: i64,
    pub toughness: i64,
    pub until_controller_next_turn: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub expected_zone_change_counter: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpecFollowup {
    pub departure: String,
    pub end_step: String,
    pub haste_duration: String,
    pub power_boost: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub followup: ReanimateSpecFollowup,
    pub op: String,
    pub schema_version: i64,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub look_count: i64,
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
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileUntilInstantOrSorcerySpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub supplier: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounterBatchSpecPlacementsItem {
    pub amount: i64,
    pub counter: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounterBatchSpec {
    pub card: String,
    pub op: String,
    pub placements: Vec<PlaceCounterBatchSpecPlacementsItem>,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub restriction: GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NinjutsuEntrySpec {
    pub attack_target: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardHandsThenDrawSpec {
    pub actor: String,
    pub offset: i64,
    pub op: String,
    pub players: Vec<String>,
    pub reduction: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub announced_allocation: bool,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecFollowupEffect {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecFollowupScopeQuery {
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecFollowupScope {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: DestroyAllSpecFollowupScopeQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecFollowup {
    pub effect: DestroyAllSpecFollowupEffect,
    pub schema_version: i64,
    pub scope: DestroyAllSpecFollowupScope,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSetQuery {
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: DestroyAllSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub followup: DestroyAllSpecFollowup,
    pub op: String,
    pub set: DestroyAllSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsIntoLibrariesSpecRecycling {
    pub return_owned_commanders: bool,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsIntoLibrariesSpec {
    pub op: String,
    pub player: String,
    pub recycling: RecycleGraveyardsIntoLibrariesSpecRecycling,
}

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
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MiracleCastChoiceSpecCostManaCost {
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
pub struct MiracleCastChoiceSpecCost {
    pub cost_text: String,
    pub mana_cost: MiracleCastChoiceSpecCostManaCost,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MiracleCastChoiceSpec {
    pub cost: MiracleCastChoiceSpecCost,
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
pub struct FixedHandInspectionSpecPredicateQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpecPredicate {
    pub excluded_supertypes: Vec<Value>,
    pub mana_value_max: Option<Value>,
    pub mana_value_min: Option<Value>,
    pub query: FixedHandInspectionSpecPredicateQuery,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpec {
    pub action: String,
    pub inspection: String,
    pub op: String,
    pub player: String,
    pub predicate: FixedHandInspectionSpecPredicate,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthSpec {
    pub action: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceBItemAbilityFragmentsItemValue {
    pub quality: Value,
    pub quality_kind: Value,
    pub schema_version: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceBItemAbilityFragmentsItem {
    pub kind: String,
    pub value: ChooseOptionSpecThenByChoiceBItemAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceBItem {
    pub ability_fragments: Vec<ChooseOptionSpecThenByChoiceBItemAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceGItemAbilityFragmentsItemValue {
    pub quality: Value,
    pub quality_kind: Value,
    pub schema_version: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceGItemAbilityFragmentsItem {
    pub kind: String,
    pub value: ChooseOptionSpecThenByChoiceGItemAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceGItem {
    pub ability_fragments: Vec<ChooseOptionSpecThenByChoiceGItemAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceRItemAbilityFragmentsItemValue {
    pub quality: Value,
    pub quality_kind: Value,
    pub schema_version: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceRItemAbilityFragmentsItem {
    pub kind: String,
    pub value: ChooseOptionSpecThenByChoiceRItemAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceRItem {
    pub ability_fragments: Vec<ChooseOptionSpecThenByChoiceRItemAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceUItemAbilityFragmentsItemValue {
    pub quality: Value,
    pub quality_kind: Value,
    pub schema_version: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceUItemAbilityFragmentsItem {
    pub kind: String,
    pub value: ChooseOptionSpecThenByChoiceUItemAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceUItem {
    pub ability_fragments: Vec<ChooseOptionSpecThenByChoiceUItemAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceWItemAbilityFragmentsItemValue {
    pub quality: Value,
    pub quality_kind: Value,
    pub schema_version: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceWItemAbilityFragmentsItem {
    pub kind: String,
    pub value: ChooseOptionSpecThenByChoiceWItemAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceWItem {
    pub ability_fragments: Vec<ChooseOptionSpecThenByChoiceWItemAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoice {
    #[serde(rename = "B")]
    pub b: Vec<ChooseOptionSpecThenByChoiceBItem>,
    #[serde(rename = "G")]
    pub g: Vec<ChooseOptionSpecThenByChoiceGItem>,
    #[serde(rename = "R")]
    pub r: Vec<ChooseOptionSpecThenByChoiceRItem>,
    #[serde(rename = "U")]
    pub u: Vec<ChooseOptionSpecThenByChoiceUItem>,
    #[serde(rename = "W")]
    pub w: Vec<ChooseOptionSpecThenByChoiceWItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: ChooseOptionSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtortSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
    pub stage: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantKeywordUntilEndOfTurnSpecAbilityFragmentValue {
    pub quality: String,
    pub quality_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantKeywordUntilEndOfTurnSpecAbilityFragment {
    pub kind: String,
    pub value: GrantKeywordUntilEndOfTurnSpecAbilityFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantKeywordUntilEndOfTurnSpec {
    pub ability_fragment: GrantKeywordUntilEndOfTurnSpecAbilityFragment,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawEachPlayerSpec {
    pub count: i64,
    pub op: String,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicConditionSpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCost {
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
pub struct CounterUnlessPaySpec {
    pub cost: CounterUnlessPaySpecCost,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpecSpec {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<String>,
    pub schema_version: i64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: LinkedExileReturnSpecSpec,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpecEndCombatBlockCounterparts {
    pub op: String,
    pub result: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub end_combat_block_counterparts: PlaceCountersOnTargetsSpecEndCombatBlockCounterparts,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EncoreTokensSpec {
    pub copy_snapshot: String,
    pub copy_source_logical_object_id: String,
    pub op: String,
    pub source_zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureTypeSpec {
    pub card: String,
    pub excluded: Option<Value>,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurveilSpecCountQuantityQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: bool,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurveilSpecCountQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: SurveilSpecCountQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurveilSpecCount {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: SurveilSpecCountQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SurveilSpec {
    pub count: SurveilSpecCount,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

// ---------------------------------------------------------------------------
// Schema >= 6 Parser / Validator Entrypoints
// ---------------------------------------------------------------------------

pub fn parse_fixed_self_counter_keyword_action_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_self_counter_keyword_action: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::fixed_self_counter_keyword_action: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_self_counter_keyword_action: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::fixed_self_counter_keyword_action: missing string op"))?;
    if op_value != "fixed_self_counter_keyword_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_self_counter_keyword_action: expected op fixed_self_counter_keyword_action, got {op_value}"
        )));
    }
    serde_json::from_value::<FixedSelfCounterKeywordActionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::fixed_self_counter_keyword_action: invalid spec: {err}"))
    })
}

pub fn parse_tap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::tap: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::tap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_TAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::tap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_TAP_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::tap: missing string op"))?;
    if op_value != "tap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::tap: expected op tap, got {op_value}"
        )));
    }
    serde_json::from_value::<TapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::tap: invalid spec: {err}"))
    })
}

pub fn parse_choose_untap_lands_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseUntapLandsSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_untap_lands: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::choose_untap_lands: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_CHOOSE_UNTAP_LANDS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_untap_lands: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_CHOOSE_UNTAP_LANDS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::choose_untap_lands: missing string op"))?;
    if op_value != "choose_untap_lands" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_untap_lands: expected op choose_untap_lands, got {op_value}"
        )));
    }
    serde_json::from_value::<ChooseUntapLandsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::choose_untap_lands: invalid spec: {err}"))
    })
}

pub fn parse_create_token_then_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenThenCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::create_token_then_counters: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::create_token_then_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::create_token_then_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_CREATE_TOKEN_THEN_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::create_token_then_counters: missing string op"))?;
    if op_value != "create_token_then_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::create_token_then_counters: expected op create_token_then_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<CreateTokenThenCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::create_token_then_counters: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::life: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_LIFE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::life: missing string op"))?;
    if op_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::life: expected op life, got {op_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::life: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::draw: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::draw: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::draw: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::draw: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::damage: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_DAMAGE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::damage: missing string op"))?;
    if op_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::damage: expected op damage, got {op_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::damage: invalid spec: {err}"))
    })
}

pub fn parse_bounce_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::bounce: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::bounce: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_BOUNCE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::bounce: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_BOUNCE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::bounce: missing string op"))?;
    if op_value != "bounce" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::bounce: expected op bounce, got {op_value}"
        )));
    }
    serde_json::from_value::<BounceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::bounce: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::destroy: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_DESTROY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::destroy: missing string op"))?;
    if op_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::destroy: expected op destroy, got {op_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::destroy: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::offer_optional_mana_payment: missing string op"))?;
    if op_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {op_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::modify_stats_until_end_of_turn: missing string op"))?;
    if op_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::offer_optional_effect: missing string op"))?;
    if op_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::offer_optional_effect: expected op offer_optional_effect, got {op_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_remove_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RemoveCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::remove_counters: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::remove_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_REMOVE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::remove_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_REMOVE_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::remove_counters: missing string op"))?;
    if op_value != "remove_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::remove_counters: expected op remove_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<RemoveCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::remove_counters: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::apply_source_characteristics_until_end_of_turn: missing string op"))?;
    if op_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::return_graveyard_card_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::return_graveyard_card_to_owner_hand: missing string op"))?;
    if op_value != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {op_value}"
        )));
    }
    serde_json::from_value::<ReturnGraveyardCardToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::reanimate: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_REANIMATE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::reanimate: missing string op"))?;
    if op_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::reanimate: expected op reanimate, got {op_value}"
        )));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::reanimate: invalid spec: {err}"))
    })
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::fixed_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_FIXED_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::fixed_library_selection: missing string op"))?;
    if op_value != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_library_selection: expected op fixed_library_selection, got {op_value}"
        )));
    }
    serde_json::from_value::<FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::fixed_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_exile_until_instant_or_sorcery_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileUntilInstantOrSorcerySpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::exile_until_instant_or_sorcery: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::exile_until_instant_or_sorcery: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_EXILE_UNTIL_INSTANT_OR_SORCERY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::exile_until_instant_or_sorcery: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_EXILE_UNTIL_INSTANT_OR_SORCERY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::exile_until_instant_or_sorcery: missing string op"))?;
    if op_value != "exile_until_instant_or_sorcery" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::exile_until_instant_or_sorcery: expected op exile_until_instant_or_sorcery, got {op_value}"
        )));
    }
    serde_json::from_value::<ExileUntilInstantOrSorcerySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::exile_until_instant_or_sorcery: invalid spec: {err}"))
    })
}

pub fn parse_place_counter_batch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounterBatchSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counter_batch: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::place_counter_batch: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_PLACE_COUNTER_BATCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counter_batch: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_PLACE_COUNTER_BATCH_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::place_counter_batch: missing string op"))?;
    if op_value != "place_counter_batch" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counter_batch: expected op place_counter_batch, got {op_value}"
        )));
    }
    serde_json::from_value::<PlaceCounterBatchSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::place_counter_batch: invalid spec: {err}"))
    })
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::grant_declaration_restriction_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::grant_declaration_restriction_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::grant_declaration_restriction_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::grant_declaration_restriction_until_end_of_turn: missing string op"))?;
    if op_value != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::grant_declaration_restriction_until_end_of_turn: expected op grant_declaration_restriction_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<GrantDeclarationRestrictionUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::grant_declaration_restriction_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_ninjutsu_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<NinjutsuEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::ninjutsu_entry: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::ninjutsu_entry: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_NINJUTSU_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::ninjutsu_entry: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_NINJUTSU_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::ninjutsu_entry: missing string op"))?;
    if op_value != "ninjutsu_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::ninjutsu_entry: expected op ninjutsu_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<NinjutsuEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::ninjutsu_entry: invalid spec: {err}"))
    })
}

pub fn parse_discard_hands_then_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardHandsThenDrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::discard_hands_then_draw: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::discard_hands_then_draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_DISCARD_HANDS_THEN_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::discard_hands_then_draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_DISCARD_HANDS_THEN_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::discard_hands_then_draw: missing string op"))?;
    if op_value != "discard_hands_then_draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::discard_hands_then_draw: expected op discard_hands_then_draw, got {op_value}"
        )));
    }
    serde_json::from_value::<DiscardHandsThenDrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::discard_hands_then_draw: invalid spec: {err}"))
    })
}

pub fn parse_damage_fixed_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::damage_fixed_set: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::damage_fixed_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::damage_fixed_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_DAMAGE_FIXED_SET_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::damage_fixed_set: missing string op"))?;
    if op_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::damage_fixed_set: expected op damage_fixed_set, got {op_value}"
        )));
    }
    serde_json::from_value::<DamageFixedSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::damage_fixed_set: invalid spec: {err}"))
    })
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::destroy_all: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::destroy_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::destroy_all: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_DESTROY_ALL_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::destroy_all: missing string op"))?;
    if op_value != "destroy_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::destroy_all: expected op destroy_all, got {op_value}"
        )));
    }
    serde_json::from_value::<DestroyAllSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::destroy_all: invalid spec: {err}"))
    })
}

pub fn parse_recycle_graveyards_into_libraries_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RecycleGraveyardsIntoLibrariesSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::recycle_graveyards_into_libraries: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::recycle_graveyards_into_libraries: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::recycle_graveyards_into_libraries: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::recycle_graveyards_into_libraries: missing string op"))?;
    if op_value != "recycle_graveyards_into_libraries" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::recycle_graveyards_into_libraries: expected op recycle_graveyards_into_libraries, got {op_value}"
        )));
    }
    serde_json::from_value::<RecycleGraveyardsIntoLibrariesSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::recycle_graveyards_into_libraries: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::create_token: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::create_token: missing string op"))?;
    if op_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::create_token: expected op create_token, got {op_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::create_token: invalid spec: {err}"))
    })
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::creature_power_damage: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::creature_power_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::creature_power_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_CREATURE_POWER_DAMAGE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::creature_power_damage: missing string op"))?;
    if op_value != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::creature_power_damage: expected op creature_power_damage, got {op_value}"
        )));
    }
    serde_json::from_value::<CreaturePowerDamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::creature_power_damage: invalid spec: {err}"))
    })
}

pub fn parse_miracle_cast_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MiracleCastChoiceSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::miracle_cast_choice: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::miracle_cast_choice: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_MIRACLE_CAST_CHOICE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::miracle_cast_choice: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_MIRACLE_CAST_CHOICE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::miracle_cast_choice: missing string op"))?;
    if op_value != "miracle_cast_choice" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::miracle_cast_choice: expected op miracle_cast_choice, got {op_value}"
        )));
    }
    serde_json::from_value::<MiracleCastChoiceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::miracle_cast_choice: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::place_counters: missing string op"))?;
    if op_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counters: expected op place_counters, got {op_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_fixed_hand_inspection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedHandInspectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_hand_inspection: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::fixed_hand_inspection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_FIXED_HAND_INSPECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_hand_inspection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_FIXED_HAND_INSPECTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::fixed_hand_inspection: missing string op"))?;
    if op_value != "fixed_hand_inspection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::fixed_hand_inspection: expected op fixed_hand_inspection, got {op_value}"
        )));
    }
    serde_json::from_value::<FixedHandInspectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::fixed_hand_inspection: invalid spec: {err}"))
    })
}

pub fn parse_unearth_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UnearthSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::unearth: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::unearth: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_UNEARTH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::unearth: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_UNEARTH_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::unearth: missing string op"))?;
    if op_value != "unearth" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::unearth: expected op unearth, got {op_value}"
        )));
    }
    serde_json::from_value::<UnearthSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::unearth: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::choose_option: missing string op"))?;
    if op_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_option: expected op choose_option, got {op_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_extort_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExtortSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::extort: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::extort: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_EXTORT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::extort: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_EXTORT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::extort: missing string op"))?;
    if op_value != "extort" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::extort: expected op extort, got {op_value}"
        )));
    }
    serde_json::from_value::<ExtortSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::extort: invalid spec: {err}"))
    })
}

pub fn parse_grant_keyword_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantKeywordUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::grant_keyword_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::grant_keyword_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::grant_keyword_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::grant_keyword_until_end_of_turn: missing string op"))?;
    if op_value != "grant_keyword_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::grant_keyword_until_end_of_turn: expected op grant_keyword_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<GrantKeywordUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::grant_keyword_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_draw_each_player_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawEachPlayerSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::draw_each_player: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::draw_each_player: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_DRAW_EACH_PLAYER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::draw_each_player: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_DRAW_EACH_PLAYER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::draw_each_player: missing string op"))?;
    if op_value != "draw_each_player" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::draw_each_player: expected op draw_each_player, got {op_value}"
        )));
    }
    serde_json::from_value::<DrawEachPlayerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::draw_each_player: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::apply_if_public_condition: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::apply_if_public_condition: missing string op"))?;
    if op_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::apply_if_public_condition: expected op apply_if_public_condition, got {op_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::counter_unless_pay: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::counter_unless_pay: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_COUNTER_UNLESS_PAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::counter_unless_pay: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_COUNTER_UNLESS_PAY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::counter_unless_pay: missing string op"))?;
    if op_value != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::counter_unless_pay: expected op counter_unless_pay, got {op_value}"
        )));
    }
    serde_json::from_value::<CounterUnlessPaySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::counter_unless_pay: invalid spec: {err}"))
    })
}

pub fn parse_linked_exile_return_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::linked_exile_return: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::linked_exile_return: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_LINKED_EXILE_RETURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::linked_exile_return: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_LINKED_EXILE_RETURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::linked_exile_return: missing string op"))?;
    if op_value != "linked_exile_return" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::linked_exile_return: expected op linked_exile_return, got {op_value}"
        )));
    }
    serde_json::from_value::<LinkedExileReturnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::linked_exile_return: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_on_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counters_on_targets: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::place_counters_on_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counters_on_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::place_counters_on_targets: missing string op"))?;
    if op_value != "place_counters_on_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::place_counters_on_targets: expected op place_counters_on_targets, got {op_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersOnTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::place_counters_on_targets: invalid spec: {err}"))
    })
}

pub fn parse_phase_out_permanent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PhaseOutPermanentSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::phase_out_permanent: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::phase_out_permanent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_PHASE_OUT_PERMANENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::phase_out_permanent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_PHASE_OUT_PERMANENT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::phase_out_permanent: missing string op"))?;
    if op_value != "phase_out_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::phase_out_permanent: expected op phase_out_permanent, got {op_value}"
        )));
    }
    serde_json::from_value::<PhaseOutPermanentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::phase_out_permanent: invalid spec: {err}"))
    })
}

pub fn parse_exile_public_graveyard_card_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePublicGraveyardCardSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::exile_public_graveyard_card: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::exile_public_graveyard_card: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_EXILE_PUBLIC_GRAVEYARD_CARD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::exile_public_graveyard_card: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_EXILE_PUBLIC_GRAVEYARD_CARD_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::exile_public_graveyard_card: missing string op"))?;
    if op_value != "exile_public_graveyard_card" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::exile_public_graveyard_card: expected op exile_public_graveyard_card, got {op_value}"
        )));
    }
    serde_json::from_value::<ExilePublicGraveyardCardSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::exile_public_graveyard_card: invalid spec: {err}"))
    })
}

pub fn parse_encore_tokens_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EncoreTokensSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::encore_tokens: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::encore_tokens: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_ENCORE_TOKENS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::encore_tokens: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_ENCORE_TOKENS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::encore_tokens: missing string op"))?;
    if op_value != "encore_tokens" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::encore_tokens: expected op encore_tokens, got {op_value}"
        )));
    }
    serde_json::from_value::<EncoreTokensSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::encore_tokens: invalid spec: {err}"))
    })
}

pub fn parse_choose_creature_type_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCreatureTypeSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_creature_type: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::choose_creature_type: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_CHOOSE_CREATURE_TYPE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_creature_type: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_CHOOSE_CREATURE_TYPE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::choose_creature_type: missing string op"))?;
    if op_value != "choose_creature_type" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::choose_creature_type: expected op choose_creature_type, got {op_value}"
        )));
    }
    serde_json::from_value::<ChooseCreatureTypeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::choose_creature_type: invalid spec: {err}"))
    })
}

pub fn parse_surveil_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SurveilSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::surveil: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::surveil: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_SURVEIL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::surveil: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_SURVEIL_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::surveil: missing string op"))?;
    if op_value != "surveil" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::surveil: expected op surveil, got {op_value}"
        )));
    }
    serde_json::from_value::<SurveilSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::surveil: invalid spec: {err}"))
    })
}

pub fn parse_self_zone_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::self_zone_move: requires schema_version >= {MIN_W8_BULK_2_9_01_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_01::self_zone_move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::self_zone_move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_SELF_ZONE_MOVE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_01::self_zone_move: missing string op"))?;
    if op_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_01::self_zone_move: expected op self_zone_move, got {op_value}"
        )));
    }
    serde_json::from_value::<SelfZoneMoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_01::self_zone_move: invalid spec: {err}"))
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
        let n1: Value = serde_json::from_str("{\"action\": \"adapt\", \"amount\": 4, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}").expect("valid json");
        let s1 = parse_fixed_self_counter_keyword_action_spec(6, &n1).expect("fixed_self_counter_keyword_action");
        assert_eq!(s1.op, "fixed_self_counter_keyword_action");
        let n2: Value = serde_json::from_str("{\"card\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"creature\", \"schema_version\": 1}, \"op\": \"tap\"}").expect("valid json");
        let s2 = parse_tap_spec(6, &n2).expect("tap");
        assert_eq!(s2.op, "tap");
        let n3: Value = serde_json::from_str("{\"controller_scope\": \"any\", \"maximum\": 7, \"op\": \"choose_untap_lands\", \"player\": \"$controller\"}").expect("valid json");
        let s3 = parse_choose_untap_lands_spec(6, &n3).expect("choose_untap_lands");
        assert_eq!(s3.op, "choose_untap_lands");
        let n4: Value = serde_json::from_str("{\"amount\": {\"binding_id\": \"front:front:n2:scalar:x:37867352bca349df2f4be5a4\", \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"study\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"controller\": \"$controller\", \"op\": \"create_token_then_counters\", \"schema_version\": 1, \"source\": \"$source\", \"token\": {\"characteristics\": {\"colors\": [\"U\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"0\", \"toughness\": \"0\", \"type_line\": \"Token Creature — Fractal\"}, \"controller\": \"$controller\", \"name\": \"Fractal Token\", \"op\": \"create_token\", \"quantity\": 1}, \"token_mechanics\": [\"cr-111-tokens\"]}").expect("valid json");
        let s4 = parse_create_token_then_counters_spec(6, &n4).expect("create_token_then_counters");
        assert_eq!(s4.op, "create_token_then_counters");
        let n5: Value = serde_json::from_str("{\"delta\": {\"binding_id\": null, \"characteristic\": \"toughness\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"event_object_characteristic\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}").expect("valid json");
        let s5 = parse_life_spec(6, &n5).expect("life");
        assert_eq!(s5.op, "life");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s6 = parse_draw_spec(6, &n6).expect("draw");
        assert_eq!(s6.op, "draw");
        let n7: Value = serde_json::from_str("{\"amount\": 4, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target_group.target_0.0\"}").expect("valid json");
        let s7 = parse_damage_spec(6, &n7).expect("damage");
        assert_eq!(s7.op, "damage");
        let n8: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"op\": \"bounce\"}").expect("valid json");
        let s8 = parse_bounce_spec(6, &n8).expect("bounce");
        assert_eq!(s8.op, "bounce");
        let n9: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"destroy\"}").expect("valid json");
        let s9 = parse_destroy_spec(6, &n9).expect("destroy");
        assert_eq!(s9.op, "destroy");
        let n10: Value = serde_json::from_str("{\"effects\": [{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"discard\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": \"$controller\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}").expect("valid json");
        let s10 = parse_offer_optional_mana_payment_spec(6, &n10).expect("offer_optional_mana_payment");
        assert_eq!(s10.op, "offer_optional_mana_payment");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"sliver\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"all_zones\"}, \"schema_version\": 1}, \"toughness\": 0}").expect("valid json");
        let s11 = parse_modify_stats_until_end_of_turn_spec(6, &n11).expect("modify_stats_until_end_of_turn");
        assert_eq!(s11.op, "modify_stats_until_end_of_turn");
        let n12: Value = serde_json::from_str("{\"effects\": [{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("valid json");
        let s12 = parse_offer_optional_effect_spec(6, &n12).expect("offer_optional_effect");
        assert_eq!(s12.op, "offer_optional_effect");
        let n13: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"charge\", \"first_main_charge_removal_mana_version\": 1, \"op\": \"remove_counters\", \"source\": \"$source\"}").expect("valid json");
        let s13 = parse_remove_counters_spec(6, &n13).expect("remove_counters");
        assert_eq!(s13.op, "remove_counters");
        let n14: Value = serde_json::from_str("{\"card\": \"$target.0\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": -2, \"remove_keywords\": [\"Flying\"], \"schema_version\": 11, \"toughness\": 0, \"until_controller_next_turn\": true}").expect("valid json");
        let s14 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n14).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s14.op, "apply_source_characteristics_until_end_of_turn");
        let n15: Value = serde_json::from_str("{\"card\": \"$context.card\", \"expected_zone_change_counter\": \"$context.card_zone_change_counter\", \"op\": \"return_graveyard_card_to_owner_hand\", \"schema_version\": 2}").expect("valid json");
        let s15 = parse_return_graveyard_card_to_owner_hand_spec(6, &n15).expect("return_graveyard_card_to_owner_hand");
        assert_eq!(s15.op, "return_graveyard_card_to_owner_hand");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"followup\": {\"departure\": \"exile\", \"end_step\": \"controllers_next\", \"haste_duration\": \"zone_object\", \"power_boost\": 0}, \"op\": \"reanimate\", \"schema_version\": 4, \"tapped\": false}").expect("valid json");
        let s16 = parse_reanimate_spec(6, &n16).expect("reanimate");
        assert_eq!(s16.op, "reanimate");
        let n17: Value = serde_json::from_str("{\"entry_tapped\": true, \"look_count\": 1, \"maximum\": 1, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"library\"]}]], \"public_reveal\": false, \"remainder_destination\": \"optional_bottom\", \"remainder_order\": \"chosen\", \"schema_version\": 8, \"selected_destination\": \"battlefield\", \"selected_reveal\": false, \"selection_policy\": \"up_to_matching\"}").expect("valid json");
        let s17 = parse_fixed_library_selection_spec(6, &n17).expect("fixed_library_selection");
        assert_eq!(s17.op, "fixed_library_selection");
        let n18: Value = serde_json::from_str("{\"op\": \"exile_until_instant_or_sorcery\", \"player\": \"$controller\", \"schema_version\": 1, \"supplier\": \"$context.target\"}").expect("valid json");
        let s18 = parse_exile_until_instant_or_sorcery_spec(6, &n18).expect("exile_until_instant_or_sorcery");
        assert_eq!(s18.op, "exile_until_instant_or_sorcery");
        let n19: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"place_counter_batch\", \"placements\": [{\"amount\": 2, \"counter\": \"+1/+1\"}, {\"amount\": 1, \"counter\": \"reach\"}], \"source\": \"$source\"}").expect("valid json");
        let s19 = parse_place_counter_batch_spec(6, &n19).expect("place_counter_batch");
        assert_eq!(s19.op, "place_counter_batch");
        let n20: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": {\"kind\": \"source_block_pair\", \"schema_version\": 1}}").expect("valid json");
        let s20 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n20).expect("grant_declaration_restriction_until_end_of_turn");
        assert_eq!(s20.op, "grant_declaration_restriction_until_end_of_turn");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"attack_target\": \"$context.fixed_combat_return\", \"op\": \"ninjutsu_entry\"}").expect("valid json");
        let s21 = parse_ninjutsu_entry_spec(6, &n21).expect("ninjutsu_entry");
        assert_eq!(s21.op, "ninjutsu_entry");
        let n22: Value = serde_json::from_str("{\"actor\": \"$controller\", \"offset\": 1, \"op\": \"discard_hands_then_draw\", \"players\": [\"$controller\"], \"reduction\": \"own\", \"schema_version\": 1}").expect("valid json");
        let s22 = parse_discard_hands_then_draw_spec(6, &n22).expect("discard_hands_then_draw");
        assert_eq!(s22.op, "discard_hands_then_draw");
        let n23: Value = serde_json::from_str("{\"amount\": 2, \"announced_allocation\": true, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("valid json");
        let s23 = parse_damage_fixed_set_spec(6, &n23).expect("damage_fixed_set");
        assert_eq!(s23.op, "damage_fixed_set");
        let n24: Value = serde_json::from_str("{\"followup\": {\"effect\": {\"delta\": 2, \"op\": \"life\", \"player\": \"$controller\"}, \"schema_version\": 1, \"scope\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}}, \"op\": \"destroy_all\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"artifact\", \"enchantment\"], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}").expect("valid json");
        let s24 = parse_destroy_all_spec(6, &n24).expect("destroy_all");
        assert_eq!(s24.op, "destroy_all");
        let n25: Value = serde_json::from_str("{\"op\": \"recycle_graveyards_into_libraries\", \"player\": \"$controller\", \"recycling\": {\"return_owned_commanders\": true, \"schema_version\": 7, \"scope\": \"controller\"}}").expect("valid json");
        let s25 = parse_recycle_graveyards_into_libraries_spec(6, &n25).expect("recycle_graveyards_into_libraries");
        assert_eq!(s25.op, "recycle_graveyards_into_libraries");
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"U\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Tyranid Gargoyle\"}, \"controller\": \"$controller\", \"name\": \"Tyranid Gargoyle Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid json");
        let s26 = parse_create_token_spec(6, &n26).expect("create_token");
        assert_eq!(s26.op, "create_token");
        let n27: Value = serde_json::from_str("{\"kind\": \"fight\", \"op\": \"creature_power_damage\", \"source\": \"$source\", \"source_lki\": \"$context.creature_power_damage_source_lki\", \"target\": \"$target.0\", \"target_must_be_creature\": true}").expect("valid json");
        let s27 = parse_creature_power_damage_spec(6, &n27).expect("creature_power_damage");
        assert_eq!(s27.op, "creature_power_damage");
        let n28: Value = serde_json::from_str("{\"cost\": {\"cost_text\": \"{1}{B}\", \"mana_cost\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 1}, \"op\": \"miracle_cast_choice\"}").expect("valid json");
        let s28 = parse_miracle_cast_choice_spec(6, &n28).expect("miracle_cast_choice");
        assert_eq!(s28.op, "miracle_cast_choice");
        let n29: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s29 = parse_place_counters_spec(6, &n29).expect("place_counters");
        assert_eq!(s29.op, "place_counters");
        let n30: Value = serde_json::from_str("{\"action\": \"discard\", \"inspection\": \"reveal\", \"op\": \"fixed_hand_inspection\", \"player\": \"$controller\", \"predicate\": {\"excluded_supertypes\": [], \"mana_value_max\": null, \"mana_value_min\": null, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}}, \"target\": \"$target.0\"}").expect("valid json");
        let s30 = parse_fixed_hand_inspection_spec(6, &n30).expect("fixed_hand_inspection");
        assert_eq!(s30.op, "fixed_hand_inspection");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"action\": \"return\", \"op\": \"unearth\"}").expect("valid json");
        let s31 = parse_unearth_spec(6, &n31).expect("unearth");
        assert_eq!(s31.op, "unearth");
        let n32: Value = serde_json::from_str("{\"op\": \"choose_option\", \"options\": [{\"id\": \"W\", \"label\": \"White\"}, {\"id\": \"U\", \"label\": \"Blue\"}, {\"id\": \"B\", \"label\": \"Black\"}, {\"id\": \"R\", \"label\": \"Red\"}, {\"id\": \"G\", \"label\": \"Green\"}], \"player\": \"$controller\", \"prompt\": \"Choose a protection color.\", \"then_by_choice\": {\"B\": [{\"ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"B\", \"quality_kind\": \"color\", \"schema_version\": 1}}], \"card\": \"$source.zone_object\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}], \"G\": [{\"ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"G\", \"quality_kind\": \"color\", \"schema_version\": 1}}], \"card\": \"$source.zone_object\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}], \"R\": [{\"ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"R\", \"quality_kind\": \"color\", \"schema_version\": 1}}], \"card\": \"$source.zone_object\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}], \"U\": [{\"ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"U\", \"quality_kind\": \"color\", \"schema_version\": 1}}], \"card\": \"$source.zone_object\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}], \"W\": [{\"ability_fragments\": [{\"kind\": \"protection\", \"value\": {\"quality\": \"W\", \"quality_kind\": \"color\", \"schema_version\": 1}}], \"card\": \"$source.zone_object\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}]}}").expect("valid json");
        let s32 = parse_choose_option_spec(6, &n32).expect("choose_option");
        assert_eq!(s32.op, "choose_option");
        let n33: Value = serde_json::from_str("{\"op\": \"extort\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source\", \"stage\": \"pay\"}").expect("valid json");
        let s33 = parse_extort_spec(6, &n33).expect("extort");
        assert_eq!(s33.op, "extort");
        let n34: Value = serde_json::from_str("{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"W\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}").expect("valid json");
        let s34 = parse_grant_keyword_until_end_of_turn_spec(6, &n34).expect("grant_keyword_until_end_of_turn");
        assert_eq!(s34.op, "grant_keyword_until_end_of_turn");
        let n35: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw_each_player\", \"scope\": \"controller_opponents\"}").expect("valid json");
        let s35 = parse_draw_each_player_spec(6, &n35).expect("draw_each_player");
        assert_eq!(s35.op, "draw_each_player");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"cast_fact\": \"$context.main_phase_cast\", \"condition\": {\"kind\": \"cast_during_own_main_phase\", \"schema_version\": 1}, \"effects\": [{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}, {\"delta\": 2, \"op\": \"life\", \"player\": \"$controller\"}], \"mechanic_ids\": [\"cr-121-drawing-a-card\", \"cr-119-life\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"otherwise_mechanic_ids\": [\"cr-121-drawing-a-card\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 27}").expect("valid json");
        let s36 = parse_apply_if_public_condition_spec(6, &n36).expect("apply_if_public_condition");
        assert_eq!(s36.op, "apply_if_public_condition");
        let n37: Value = serde_json::from_str("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"counter_unless_pay\", \"player\": \"$target_group.clause_0.current_controller.0\", \"schema_version\": 2, \"stack\": \"$target_group.clause_0.0\"}").expect("valid json");
        let s37 = parse_counter_unless_pay_spec(6, &n37).expect("counter_unless_pay");
        assert_eq!(s37.op, "counter_unless_pay");
        let n38: Value = serde_json::from_str("{\"binding_id\": \"blink:e7bca901ade32763b038e5ca\", \"cards\": \"$targets\", \"op\": \"linked_exile_return\", \"phase\": \"exile\", \"spec\": {\"controller\": \"owner\", \"entry_counters\": [], \"keywords\": [\"First Strike\"], \"schema_version\": 1, \"tapped\": false, \"timing\": \"immediate\"}}").expect("valid json");
        let s38 = parse_linked_exile_return_spec(6, &n38).expect("linked_exile_return");
        assert_eq!(s38.op, "linked_exile_return");
        let n39: Value = serde_json::from_str("{\"end_combat_block_counterparts\": {\"op\": \"resolve_end_combat_block_counterparts\", \"result\": \"place_minus_zero_minus_two_counter\", \"schema_version\": 1, \"source\": \"$source\"}, \"op\": \"place_counters_on_targets\"}").expect("valid json");
        let s39 = parse_place_counters_on_targets_spec(6, &n39).expect("place_counters_on_targets");
        assert_eq!(s39.op, "place_counters_on_targets");
        let n40: Value = serde_json::from_str("{\"op\": \"phase_out_permanent\", \"schema_version\": 1, \"subject\": \"source\"}").expect("valid json");
        let s40 = parse_phase_out_permanent_spec(6, &n40).expect("phase_out_permanent");
        assert_eq!(s40.op, "phase_out_permanent");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"exile_public_graveyard_card\"}").expect("valid json");
        let s41 = parse_exile_public_graveyard_card_spec(6, &n41).expect("exile_public_graveyard_card");
        assert_eq!(s41.op, "exile_public_graveyard_card");
        let n42: Value = serde_json::from_str("{\"copy_snapshot\": \"$context.encore_copy_snapshot\", \"copy_source_logical_object_id\": \"$context.encore_copy_source_logical_object_id\", \"op\": \"encore_tokens\", \"source_zone\": \"$context.encore_source_zone\"}").expect("valid json");
        let s42 = parse_encore_tokens_spec(6, &n42).expect("encore_tokens");
        assert_eq!(s42.op, "encore_tokens");
        let n43: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"excluded\": null, \"op\": \"choose_creature_type\", \"schema_version\": 2}").expect("valid json");
        let s43 = parse_choose_creature_type_spec(6, &n43).expect("choose_creature_type");
        assert_eq!(s43.op, "choose_creature_type");
        let n44: Value = serde_json::from_str("{\"count\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [\"assassin\"], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": true, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"op\": \"surveil\", \"player\": \"$controller\"}").expect("valid json");
        let s44 = parse_surveil_spec(6, &n44).expect("surveil");
        assert_eq!(s44.op, "surveil");
        let n45: Value = serde_json::from_str("{\"destination\": \"battlefield\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": true}").expect("valid json");
        let s45 = parse_self_zone_move_spec(6, &n45).expect("self_zone_move");
        assert_eq!(s45.op, "self_zone_move");
    }

    #[test]
    fn rejects_old_schema_and_unknown_keys() {
        let valid: Value = serde_json::from_str("{\"action\": \"adapt\", \"amount\": 4, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}").expect("valid json");
        assert!(parse_fixed_self_counter_keyword_action_spec(5, &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_fixed_self_counter_keyword_action_spec(6, &extra).is_err());
    }
}
