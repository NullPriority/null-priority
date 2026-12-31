//! W8_HOOKLIST:
//! Additive Wave 8V MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `8`..`f`,
//! sorted ascending by `oracle_id`, slice `[90:135]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_15_bulk_sing_18.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `continuous-equipped-combat-counterpart-first-strike-v1` (oracle `973c49a1...`) -> `ContinuousEquippedCombatCounterpartFirstStSpec`
//!  2. `modify_all_matching_permanents_until_end_of_turn` (oracle `97435e03...`) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//!  3. `place_counters` (oracle `9778dd66...`) -> `PlaceCountersSpec`
//!  4. `dynamic-self-entry-counter-v1` (oracle `97836c48...`) -> `DynamicSelfEntryCounterV1Spec`
//!  5. `tap_targets` (oracle `97e260c9...`) -> `TapTargetsSpec`
//!  6. `fixed_library_selection` (oracle `981b0e21...`) -> `FixedLibrarySelectionSpec`
//!  7. `set_public_tap_state` (oracle `9837287b...`) -> `SetPublicTapStateSpec`
//!  8. `counter_stack_target` (oracle `983caa3f...`) -> `CounterStackTargetSpec`
//!  9. `draw` (oracle `98492d7d...`) -> `DrawSpec`
//! 10. `offer_optional_mana_payment` (oracle `98b88734...`) -> `OfferOptionalManaPaymentSpec`
//! 11. `untap_targets` (oracle `98c389ed...`) -> `UntapTargetsSpec`
//! 12. `dynamic-self-entry-counter-v1` (oracle `991fab9c...`) -> `DynamicSelfEntryCounterV112Spec`
//! 13. `activated-mana-restricted-fixed-output-v1` (oracle `9928773d...`) -> `ActivatedManaRestrictedFixedOutputV1Spec`
//! 14. `source-controller-phyrexian-attack-tax-player-planeswalker-v1` (oracle `9a1fbe72...`) -> `SourceControllerPhyrexianAttackTaxPlayerPlSpec`
//! 15. `static-player-restriction-v1` (oracle `9aace0d3...`) -> `StaticPlayerRestrictionV1Spec`
//! 16. `place_counters` (oracle `9acf2701...`) -> `PlaceCounters16Spec`
//! 17. `continuous-opponent-chosen-color-definition-v1` (oracle `9ae547df...`) -> `ContinuousOpponentChosenColorDefinitionV1Spec`
//! 18. `choose_option` (oracle `9aff3d55...`) -> `ChooseOptionSpec`
//! 19. `fixed-nonrepeating-modal-83ac17698ed25680-v1` (oracle `9b1ae6d8...`) -> `FixedNonrepeatingModal83ac17698ed25680V1Spec`
//! 20. `optional_hand_nonland_plot_three` (oracle `9b3ddd31...`) -> `OptionalHandNonlandPlotThreeSpec`
//! 21. `set_public_tap_state` (oracle `9b93ff69...`) -> `SetPublicTapState21Spec`
//! 22. `draw_then_grant_captured_keyword` (oracle `9b9a10ff...`) -> `DrawThenGrantCapturedKeywordSpec`
//! 23. `fixed_library_selection` (oracle `9babcd0a...`) -> `FixedLibrarySelection23Spec`
//! 24. `rakshasa_vizier_graveyard_exile_growth` (oracle `9bdef081...`) -> `RakshasaVizierGraveyardExileGrowthSpec`
//! 25. `create_token_then_offer_entry_aura_attachment` (oracle `9c77eb0a...`) -> `CreateTokenThenOfferEntryAuraAttachmentSpec`
//! 26. `bounce` (oracle `9c83979a...`) -> `BounceSpec`
//! 27. `artifact_reanimate` (oracle `9cdb1cf6...`) -> `ArtifactReanimateSpec`
//! 28. `ride_down_destroy_blocker_grant_trample` (oracle `9d136448...`) -> `RideDownDestroyBlockerGrantTrampleSpec`
//! 29. `activated-mana-restricted-fixed-output-v1` (oracle `9d293b69...`) -> `ActivatedManaRestrictedFixedOutputV129Spec`
//! 30. `choose_option` (oracle `9d73a51a...`) -> `ChooseOption30Spec`
//! 31. `continuous-fixed-public-state-characteristics-v1` (oracle `9f3941d8...`) -> `ContinuousFixedPublicStateCharacteristicsVSpec`
//! 32. `grant_equipped_and_controlled_subtype_keyword_eot` (oracle `9fd521d5...`) -> `GrantEquippedAndControlledSubtypeKeywordEoSpec`
//! 33. `tap` (oracle `a00e5eb6...`) -> `TapSpec`
//! 34. `intrinsic-entry-number-one-to-ten-v1` (oracle `a019e34d...`) -> `IntrinsicEntryNumberOneToTenV1Spec`
//! 35. `reveal_top_split_hand_graveyard` (oracle `a07ceaca...`) -> `RevealTopSplitHandGraveyardSpec`
//! 36. `place_counters` (oracle `a0be9bb2...`) -> `PlaceCounters36Spec`
//! 37. `life` (oracle `a1a1761c...`) -> `LifeSpec`
//! 38. `protect_stack_spell_from_counter` (oracle `a20a7cf8...`) -> `ProtectStackSpellFromCounterSpec`
//! 39. `choose_objects` (oracle `a20dd48d...`) -> `ChooseObjectsSpec`
//! 40. `offer_optional_effect` (oracle `a33961bb...`) -> `OfferOptionalEffectSpec`
//! 41. `granted-controller-graveyard-creatures-base-v1` (oracle `a34a70b8...`) -> `GrantedControllerGraveyardCreaturesBaseV1Spec`
//! 42. `draw` (oracle `a37387f0...`) -> `Draw42Spec`
//! 43. `announced_x_create_and_destroy_other_creatures` (oracle `a38828be...`) -> `AnnouncedXCreateAndDestroyOtherCreaturesSpec`
//! 44. `intrinsic-color-power-block-prohibition-v1` (oracle `a3b66180...`) -> `IntrinsicColorPowerBlockProhibitionV1Spec`
//! 45. `activated-mana-restricted-fixed-output-v1` (oracle `a3ce0fa9...`) -> `ActivatedManaRestrictedFixedOutputV145Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_18;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "continuous-equipped-combat-counterpart-first-strike-v1" => super::w8_bulk_sing_18::parse_continuous_equipped_combat_counterpart_first_str_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_sing_18::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_sing_18::parse_place_counters_spec(ctx.schema_version, node)
//!      - "dynamic-self-entry-counter-v1" => super::w8_bulk_sing_18::parse_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "tap_targets" => super::w8_bulk_sing_18::parse_tap_targets_spec(ctx.schema_version, node)
//!      - (... remaining 40 entries in `w8_reports/w8v_15_bulk_sing_18.json`)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_18_SCHEMA_VERSION: u16 = 6;

const K01_CONTINUOUS_EQUIPPED_COMBAT_COUNTERPART_FIRST_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K02_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_KEYS: &[&str] = &["creature_cohort_addendum", "op"];
const K03_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K04_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K05_TAP_TARGETS_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K06_FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["life_loss", "op", "player", "repeat_revealed_top_hand_life", "schema_version"];
const K07_SET_PUBLIC_TAP_STATE_KEYS: &[&str] = &["combat_player_land_tap_version", "op", "set", "source", "tapped"];
const K08_COUNTER_STACK_TARGET_KEYS: &[&str] = &["counter_destination", "op", "stack"];
const K09_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K10_OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["declined_effects", "effects", "op", "payment", "player", "schema_version", "source_stack"];
const K11_UNTAP_TARGETS_KEYS: &[&str] = &["grouped_controller_tap_state_version", "op"];
const K12_DYNAMIC_SELF_ENTRY_COUNTER_V1_12_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K13_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K14_SOURCE_CONTROLLER_PHYREXIAN_ATTACK_TAX_PLAYE_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K15_STATIC_PLAYER_RESTRICTION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K16_PLACE_COUNTERS_16_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K17_CONTINUOUS_OPPONENT_CHOSEN_COLOR_DEFINITION_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K18_CHOOSE_OPTION_KEYS: &[&str] = &["hand_or_library_top_creature_reveal", "op", "player"];
const K19_FIXED_NONREPEATING_MODAL_83AC17698ED25680_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K20_OPTIONAL_HAND_NONLAND_PLOT_THREE_KEYS: &[&str] = &["op", "player", "schema_version"];
const K21_SET_PUBLIC_TAP_STATE_21_KEYS: &[&str] = &["op", "set", "source", "tapped", "target_player_creature_untap_snapshot_version"];
const K22_DRAW_THEN_GRANT_CAPTURED_KEYWORD_KEYS: &[&str] = &["op", "player", "query", "schema_version"];
const K23_FIXED_LIBRARY_SELECTION_23_KEYS: &[&str] = &["look_count", "maximum", "minimum", "nonland_source", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const K24_RAKSHASA_VIZIER_GRAVEYARD_EXILE_GROWTH_KEYS: &[&str] = &["op", "player", "version"];
const K25_CREATE_TOKEN_THEN_OFFER_ENTRY_AURA_ATTACHMEN_KEYS: &[&str] = &["aura", "controller", "op", "schema_version", "token", "token_mechanics"];
const K26_BOUNCE_KEYS: &[&str] = &["card", "op"];
const K27_ARTIFACT_REANIMATE_KEYS: &[&str] = &["op", "player"];
const K28_RIDE_DOWN_DESTROY_BLOCKER_GRANT_TRAMPLE_KEYS: &[&str] = &["op", "player", "version"];
const K29_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V_29_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K30_CHOOSE_OPTION_30_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K31_CONTINUOUS_FIXED_PUBLIC_STATE_CHARACTERISTIC_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K32_GRANT_EQUIPPED_AND_CONTROLLED_SUBTYPE_KEYWOR_KEYS: &[&str] = &["card", "controller", "duration", "equipped_combat_subtype_deathtouch_version", "keyword", "op", "subtype"];
const K33_TAP_KEYS: &[&str] = &["card", "op"];
const K34_INTRINSIC_ENTRY_NUMBER_ONE_TO_TEN_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K35_REVEAL_TOP_SPLIT_HAND_GRAVEYARD_KEYS: &[&str] = &["op", "reveal_top_split_hand_graveyard", "reveal_top_split_hand_graveyard_version"];
const K36_PLACE_COUNTERS_36_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K37_LIFE_KEYS: &[&str] = &["combat_dealer_toughness_life", "op", "player"];
const K38_PROTECT_STACK_SPELL_FROM_COUNTER_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K39_CHOOSE_OBJECTS_KEYS: &[&str] = &["op", "owned_face_up_artifact_exile_return", "player"];
const K40_OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const K41_GRANTED_CONTROLLER_GRAVEYARD_CREATURES_BASE_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K42_DRAW_42_KEYS: &[&str] = &["count", "op", "player", "private"];
const K43_ANNOUNCED_X_CREATE_AND_DESTROY_OTHER_CREATUR_KEYS: &[&str] = &["amount", "controller", "minimum", "op", "schema_version", "source", "token", "token_mechanics"];
const K44_INTRINSIC_COLOR_POWER_BLOCK_PROHIBITION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K45_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V_45_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];

fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.len() == allowed.len() && allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousEquippedCombatCounterpartFirstStSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub creature_cohort_addendum: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicSelfEntryCounterV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub life_loss: String,
    pub op: String,
    pub player: String,
    pub repeat_revealed_top_hand_life: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetPublicTapStateSpec {
    pub combat_player_land_tap_version: i64,
    pub op: String,
    pub set: Value,
    pub source: String,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub counter_destination: String,
    pub op: String,
    pub stack: String,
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
pub struct OfferOptionalManaPaymentSpec {
    pub declined_effects: Value,
    pub effects: Value,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
    pub source_stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapTargetsSpec {
    pub grouped_controller_tap_state_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicSelfEntryCounterV112Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceControllerPhyrexianAttackTaxPlayerPlSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticPlayerRestrictionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters16Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousOpponentChosenColorDefinitionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub hand_or_library_top_creature_reveal: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal83ac17698ed25680V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalHandNonlandPlotThreeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetPublicTapState21Spec {
    pub op: String,
    pub set: Value,
    pub source: String,
    pub tapped: bool,
    pub target_player_creature_untap_snapshot_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawThenGrantCapturedKeywordSpec {
    pub op: String,
    pub player: String,
    pub query: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelection23Spec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub nonland_source: bool,
    pub op: String,
    pub player: String,
    pub predicate_groups: Value,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RakshasaVizierGraveyardExileGrowthSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenOfferEntryAuraAttachmentSpec {
    pub aura: String,
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub token: Value,
    pub token_mechanics: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ArtifactReanimateSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RideDownDestroyBlockerGrantTrampleSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV129Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption30Spec {
    pub op: String,
    pub options: Value,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedPublicStateCharacteristicsVSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantEquippedAndControlledSubtypeKeywordEoSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub equipped_combat_subtype_deathtouch_version: i64,
    pub keyword: String,
    pub op: String,
    pub subtype: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryNumberOneToTenV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealTopSplitHandGraveyardSpec {
    pub op: String,
    pub reveal_top_split_hand_graveyard: Value,
    pub reveal_top_split_hand_graveyard_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters36Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub combat_dealer_toughness_life: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectStackSpellFromCounterSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub op: String,
    pub owned_face_up_artifact_exile_return: Value,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantedControllerGraveyardCreaturesBaseV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw42Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXCreateAndDestroyOtherCreaturesSpec {
    pub amount: Value,
    pub controller: String,
    pub minimum: i64,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: Value,
    pub token_mechanics: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicColorPowerBlockProhibitionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV145Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_continuous_equipped_combat_counterpart_first_str_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousEquippedCombatCounterpartFirstStSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for continuous-equipped-combat-counterpart-first-strike-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-equipped-combat-counterpart-first-strike-v1")
    })?;
    if !has_exact_keys(map, K01_CONTINUOUS_EQUIPPED_COMBAT_COUNTERPART_FIRST_KEYS) {
        return Err(LoweringError::native("exact key mismatch for continuous-equipped-combat-counterpart-first-strike-v1"));
    }
    let spec: ContinuousEquippedCombatCounterpartFirstStSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-equipped-combat-counterpart-first-strike-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-equipped-combat-counterpart-first-strike-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for continuous-equipped-combat-counterpart-first-strike-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for modify_all_matching_permanents_until_end_of_turn"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for modify_all_matching_permanents_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K02_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_KEYS) {
        return Err(LoweringError::native("exact key mismatch for modify_all_matching_permanents_until_end_of_turn"));
    }
    let spec: ModifyAllMatchingPermanentsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid modify_all_matching_permanents_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!("unexpected op for modify_all_matching_permanents_until_end_of_turn: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for place_counters"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K03_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native("exact key mismatch for place_counters"));
    }
    let spec: PlaceCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!("unexpected op for place_counters: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for dynamic-self-entry-counter-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for dynamic-self-entry-counter-v1")
    })?;
    if !has_exact_keys(map, K04_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS) {
        return Err(LoweringError::native("exact key mismatch for dynamic-self-entry-counter-v1"));
    }
    let spec: DynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid dynamic-self-entry-counter-v1 spec: {err}"))
    })?;
    if spec.handler_id != "dynamic-self-entry-counter-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for dynamic-self-entry-counter-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_tap_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<TapTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for tap_targets"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for tap_targets")
    })?;
    if !has_exact_keys(map, K05_TAP_TARGETS_KEYS) {
        return Err(LoweringError::native("exact key mismatch for tap_targets"));
    }
    let spec: TapTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid tap_targets spec: {err}"))
    })?;
    if spec.op != "tap_targets" {
        return Err(LoweringError::native(format!("unexpected op for tap_targets: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_library_selection"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_library_selection")
    })?;
    if !has_exact_keys(map, K06_FIXED_LIBRARY_SELECTION_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_library_selection"));
    }
    let spec: FixedLibrarySelectionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_library_selection spec: {err}"))
    })?;
    if spec.op != "fixed_library_selection" {
        return Err(LoweringError::native(format!("unexpected op for fixed_library_selection: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_set_public_tap_state_spec(schema_version: u16, node: &Value) -> LoweringResult<SetPublicTapStateSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for set_public_tap_state"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for set_public_tap_state")
    })?;
    if !has_exact_keys(map, K07_SET_PUBLIC_TAP_STATE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for set_public_tap_state"));
    }
    let spec: SetPublicTapStateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid set_public_tap_state spec: {err}"))
    })?;
    if spec.op != "set_public_tap_state" {
        return Err(LoweringError::native(format!("unexpected op for set_public_tap_state: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for counter_stack_target"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for counter_stack_target")
    })?;
    if !has_exact_keys(map, K08_COUNTER_STACK_TARGET_KEYS) {
        return Err(LoweringError::native("exact key mismatch for counter_stack_target"));
    }
    let spec: CounterStackTargetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid counter_stack_target spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!("unexpected op for counter_stack_target: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for draw"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K09_DRAW_KEYS) {
        return Err(LoweringError::native("exact key mismatch for draw"));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(format!("unexpected op for draw: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for offer_optional_mana_payment"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_mana_payment")
    })?;
    if !has_exact_keys(map, K10_OFFER_OPTIONAL_MANA_PAYMENT_KEYS) {
        return Err(LoweringError::native("exact key mismatch for offer_optional_mana_payment"));
    }
    let spec: OfferOptionalManaPaymentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_mana_payment spec: {err}"))
    })?;
    if spec.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!("unexpected op for offer_optional_mana_payment: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_untap_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<UntapTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for untap_targets"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for untap_targets")
    })?;
    if !has_exact_keys(map, K11_UNTAP_TARGETS_KEYS) {
        return Err(LoweringError::native("exact key mismatch for untap_targets"));
    }
    let spec: UntapTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid untap_targets spec: {err}"))
    })?;
    if spec.op != "untap_targets" {
        return Err(LoweringError::native(format!("unexpected op for untap_targets: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_dynamic_self_entry_counter_v1_12_spec(schema_version: u16, node: &Value) -> LoweringResult<DynamicSelfEntryCounterV112Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for dynamic-self-entry-counter-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for dynamic-self-entry-counter-v1")
    })?;
    if !has_exact_keys(map, K12_DYNAMIC_SELF_ENTRY_COUNTER_V1_12_KEYS) {
        return Err(LoweringError::native("exact key mismatch for dynamic-self-entry-counter-v1"));
    }
    let spec: DynamicSelfEntryCounterV112Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid dynamic-self-entry-counter-v1 spec: {err}"))
    })?;
    if spec.handler_id != "dynamic-self-entry-counter-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for dynamic-self-entry-counter-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K13_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native("exact key mismatch for activated-mana-restricted-fixed-output-v1"));
    }
    let spec: ActivatedManaRestrictedFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_source_controller_phyrexian_attack_tax_player_pl_spec(schema_version: u16, node: &Value) -> LoweringResult<SourceControllerPhyrexianAttackTaxPlayerPlSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for source-controller-phyrexian-attack-tax-player-planeswalker-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for source-controller-phyrexian-attack-tax-player-planeswalker-v1")
    })?;
    if !has_exact_keys(map, K14_SOURCE_CONTROLLER_PHYREXIAN_ATTACK_TAX_PLAYE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for source-controller-phyrexian-attack-tax-player-planeswalker-v1"));
    }
    let spec: SourceControllerPhyrexianAttackTaxPlayerPlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid source-controller-phyrexian-attack-tax-player-planeswalker-v1 spec: {err}"))
    })?;
    if spec.handler_id != "source-controller-phyrexian-attack-tax-player-planeswalker-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for source-controller-phyrexian-attack-tax-player-planeswalker-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_static_player_restriction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<StaticPlayerRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for static-player-restriction-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for static-player-restriction-v1")
    })?;
    if !has_exact_keys(map, K15_STATIC_PLAYER_RESTRICTION_V1_KEYS) {
        return Err(LoweringError::native("exact key mismatch for static-player-restriction-v1"));
    }
    let spec: StaticPlayerRestrictionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid static-player-restriction-v1 spec: {err}"))
    })?;
    if spec.handler_id != "static-player-restriction-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for static-player-restriction-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_place_counters_16_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters16Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for place_counters"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K16_PLACE_COUNTERS_16_KEYS) {
        return Err(LoweringError::native("exact key mismatch for place_counters"));
    }
    let spec: PlaceCounters16Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!("unexpected op for place_counters: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_opponent_chosen_color_definition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousOpponentChosenColorDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for continuous-opponent-chosen-color-definition-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-opponent-chosen-color-definition-v1")
    })?;
    if !has_exact_keys(map, K17_CONTINUOUS_OPPONENT_CHOSEN_COLOR_DEFINITION_KEYS) {
        return Err(LoweringError::native("exact key mismatch for continuous-opponent-chosen-color-definition-v1"));
    }
    let spec: ContinuousOpponentChosenColorDefinitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-opponent-chosen-color-definition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-opponent-chosen-color-definition-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for continuous-opponent-chosen-color-definition-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_choose_option_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for choose_option"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_option")
    })?;
    if !has_exact_keys(map, K18_CHOOSE_OPTION_KEYS) {
        return Err(LoweringError::native("exact key mismatch for choose_option"));
    }
    let spec: ChooseOptionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_option spec: {err}"))
    })?;
    if spec.op != "choose_option" {
        return Err(LoweringError::native(format!("unexpected op for choose_option: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_nonrepeating_modal_83ac17698ed25680_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedNonrepeatingModal83ac17698ed25680V1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed-nonrepeating-modal-83ac17698ed25680-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-nonrepeating-modal-83ac17698ed25680-v1")
    })?;
    if !has_exact_keys(map, K19_FIXED_NONREPEATING_MODAL_83AC17698ED25680_V1_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed-nonrepeating-modal-83ac17698ed25680-v1"));
    }
    let spec: FixedNonrepeatingModal83ac17698ed25680V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-nonrepeating-modal-83ac17698ed25680-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-nonrepeating-modal-83ac17698ed25680-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for fixed-nonrepeating-modal-83ac17698ed25680-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_optional_hand_nonland_plot_three_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalHandNonlandPlotThreeSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for optional_hand_nonland_plot_three"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for optional_hand_nonland_plot_three")
    })?;
    if !has_exact_keys(map, K20_OPTIONAL_HAND_NONLAND_PLOT_THREE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for optional_hand_nonland_plot_three"));
    }
    let spec: OptionalHandNonlandPlotThreeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid optional_hand_nonland_plot_three spec: {err}"))
    })?;
    if spec.op != "optional_hand_nonland_plot_three" {
        return Err(LoweringError::native(format!("unexpected op for optional_hand_nonland_plot_three: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_set_public_tap_state_21_spec(schema_version: u16, node: &Value) -> LoweringResult<SetPublicTapState21Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for set_public_tap_state"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for set_public_tap_state")
    })?;
    if !has_exact_keys(map, K21_SET_PUBLIC_TAP_STATE_21_KEYS) {
        return Err(LoweringError::native("exact key mismatch for set_public_tap_state"));
    }
    let spec: SetPublicTapState21Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid set_public_tap_state spec: {err}"))
    })?;
    if spec.op != "set_public_tap_state" {
        return Err(LoweringError::native(format!("unexpected op for set_public_tap_state: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_draw_then_grant_captured_keyword_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawThenGrantCapturedKeywordSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for draw_then_grant_captured_keyword"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw_then_grant_captured_keyword")
    })?;
    if !has_exact_keys(map, K22_DRAW_THEN_GRANT_CAPTURED_KEYWORD_KEYS) {
        return Err(LoweringError::native("exact key mismatch for draw_then_grant_captured_keyword"));
    }
    let spec: DrawThenGrantCapturedKeywordSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw_then_grant_captured_keyword spec: {err}"))
    })?;
    if spec.op != "draw_then_grant_captured_keyword" {
        return Err(LoweringError::native(format!("unexpected op for draw_then_grant_captured_keyword: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_library_selection_23_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedLibrarySelection23Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_library_selection"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_library_selection")
    })?;
    if !has_exact_keys(map, K23_FIXED_LIBRARY_SELECTION_23_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_library_selection"));
    }
    let spec: FixedLibrarySelection23Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_library_selection spec: {err}"))
    })?;
    if spec.op != "fixed_library_selection" {
        return Err(LoweringError::native(format!("unexpected op for fixed_library_selection: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_rakshasa_vizier_graveyard_exile_growth_spec(schema_version: u16, node: &Value) -> LoweringResult<RakshasaVizierGraveyardExileGrowthSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for rakshasa_vizier_graveyard_exile_growth"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for rakshasa_vizier_graveyard_exile_growth")
    })?;
    if !has_exact_keys(map, K24_RAKSHASA_VIZIER_GRAVEYARD_EXILE_GROWTH_KEYS) {
        return Err(LoweringError::native("exact key mismatch for rakshasa_vizier_graveyard_exile_growth"));
    }
    let spec: RakshasaVizierGraveyardExileGrowthSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid rakshasa_vizier_graveyard_exile_growth spec: {err}"))
    })?;
    if spec.op != "rakshasa_vizier_graveyard_exile_growth" {
        return Err(LoweringError::native(format!("unexpected op for rakshasa_vizier_graveyard_exile_growth: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_create_token_then_offer_entry_aura_attachment_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenThenOfferEntryAuraAttachmentSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for create_token_then_offer_entry_aura_attachment"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token_then_offer_entry_aura_attachment")
    })?;
    if !has_exact_keys(map, K25_CREATE_TOKEN_THEN_OFFER_ENTRY_AURA_ATTACHMEN_KEYS) {
        return Err(LoweringError::native("exact key mismatch for create_token_then_offer_entry_aura_attachment"));
    }
    let spec: CreateTokenThenOfferEntryAuraAttachmentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token_then_offer_entry_aura_attachment spec: {err}"))
    })?;
    if spec.op != "create_token_then_offer_entry_aura_attachment" {
        return Err(LoweringError::native(format!("unexpected op for create_token_then_offer_entry_aura_attachment: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for bounce"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for bounce")
    })?;
    if !has_exact_keys(map, K26_BOUNCE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for bounce"));
    }
    let spec: BounceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid bounce spec: {err}"))
    })?;
    if spec.op != "bounce" {
        return Err(LoweringError::native(format!("unexpected op for bounce: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_artifact_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ArtifactReanimateSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for artifact_reanimate"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for artifact_reanimate")
    })?;
    if !has_exact_keys(map, K27_ARTIFACT_REANIMATE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for artifact_reanimate"));
    }
    let spec: ArtifactReanimateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid artifact_reanimate spec: {err}"))
    })?;
    if spec.op != "artifact_reanimate" {
        return Err(LoweringError::native(format!("unexpected op for artifact_reanimate: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_ride_down_destroy_blocker_grant_trample_spec(schema_version: u16, node: &Value) -> LoweringResult<RideDownDestroyBlockerGrantTrampleSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for ride_down_destroy_blocker_grant_trample"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ride_down_destroy_blocker_grant_trample")
    })?;
    if !has_exact_keys(map, K28_RIDE_DOWN_DESTROY_BLOCKER_GRANT_TRAMPLE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for ride_down_destroy_blocker_grant_trample"));
    }
    let spec: RideDownDestroyBlockerGrantTrampleSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ride_down_destroy_blocker_grant_trample spec: {err}"))
    })?;
    if spec.op != "ride_down_destroy_blocker_grant_trample" {
        return Err(LoweringError::native(format!("unexpected op for ride_down_destroy_blocker_grant_trample: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_v1_29_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV129Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K29_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V_29_KEYS) {
        return Err(LoweringError::native("exact key mismatch for activated-mana-restricted-fixed-output-v1"));
    }
    let spec: ActivatedManaRestrictedFixedOutputV129Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_choose_option_30_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOption30Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for choose_option"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_option")
    })?;
    if !has_exact_keys(map, K30_CHOOSE_OPTION_30_KEYS) {
        return Err(LoweringError::native("exact key mismatch for choose_option"));
    }
    let spec: ChooseOption30Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_option spec: {err}"))
    })?;
    if spec.op != "choose_option" {
        return Err(LoweringError::native(format!("unexpected op for choose_option: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_fixed_public_state_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousFixedPublicStateCharacteristicsVSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for continuous-fixed-public-state-characteristics-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-fixed-public-state-characteristics-v1")
    })?;
    if !has_exact_keys(map, K31_CONTINUOUS_FIXED_PUBLIC_STATE_CHARACTERISTIC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for continuous-fixed-public-state-characteristics-v1"));
    }
    let spec: ContinuousFixedPublicStateCharacteristicsVSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-fixed-public-state-characteristics-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-fixed-public-state-characteristics-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for continuous-fixed-public-state-characteristics-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_grant_equipped_and_controlled_subtype_keyword_eo_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantEquippedAndControlledSubtypeKeywordEoSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for grant_equipped_and_controlled_subtype_keyword_eot"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grant_equipped_and_controlled_subtype_keyword_eot")
    })?;
    if !has_exact_keys(map, K32_GRANT_EQUIPPED_AND_CONTROLLED_SUBTYPE_KEYWOR_KEYS) {
        return Err(LoweringError::native("exact key mismatch for grant_equipped_and_controlled_subtype_keyword_eot"));
    }
    let spec: GrantEquippedAndControlledSubtypeKeywordEoSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid grant_equipped_and_controlled_subtype_keyword_eot spec: {err}"))
    })?;
    if spec.op != "grant_equipped_and_controlled_subtype_keyword_eot" {
        return Err(LoweringError::native(format!("unexpected op for grant_equipped_and_controlled_subtype_keyword_eot: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_tap_spec(schema_version: u16, node: &Value) -> LoweringResult<TapSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for tap"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for tap")
    })?;
    if !has_exact_keys(map, K33_TAP_KEYS) {
        return Err(LoweringError::native("exact key mismatch for tap"));
    }
    let spec: TapSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid tap spec: {err}"))
    })?;
    if spec.op != "tap" {
        return Err(LoweringError::native(format!("unexpected op for tap: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_intrinsic_entry_number_one_to_ten_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicEntryNumberOneToTenV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for intrinsic-entry-number-one-to-ten-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-entry-number-one-to-ten-v1")
    })?;
    if !has_exact_keys(map, K34_INTRINSIC_ENTRY_NUMBER_ONE_TO_TEN_V1_KEYS) {
        return Err(LoweringError::native("exact key mismatch for intrinsic-entry-number-one-to-ten-v1"));
    }
    let spec: IntrinsicEntryNumberOneToTenV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-entry-number-one-to-ten-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-entry-number-one-to-ten-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for intrinsic-entry-number-one-to-ten-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_reveal_top_split_hand_graveyard_spec(schema_version: u16, node: &Value) -> LoweringResult<RevealTopSplitHandGraveyardSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for reveal_top_split_hand_graveyard"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for reveal_top_split_hand_graveyard")
    })?;
    if !has_exact_keys(map, K35_REVEAL_TOP_SPLIT_HAND_GRAVEYARD_KEYS) {
        return Err(LoweringError::native("exact key mismatch for reveal_top_split_hand_graveyard"));
    }
    let spec: RevealTopSplitHandGraveyardSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid reveal_top_split_hand_graveyard spec: {err}"))
    })?;
    if spec.op != "reveal_top_split_hand_graveyard" {
        return Err(LoweringError::native(format!("unexpected op for reveal_top_split_hand_graveyard: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_place_counters_36_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters36Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for place_counters"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K36_PLACE_COUNTERS_36_KEYS) {
        return Err(LoweringError::native("exact key mismatch for place_counters"));
    }
    let spec: PlaceCounters36Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!("unexpected op for place_counters: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for life"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for life")
    })?;
    if !has_exact_keys(map, K37_LIFE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for life"));
    }
    let spec: LifeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid life spec: {err}"))
    })?;
    if spec.op != "life" {
        return Err(LoweringError::native(format!("unexpected op for life: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_protect_stack_spell_from_counter_spec(schema_version: u16, node: &Value) -> LoweringResult<ProtectStackSpellFromCounterSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for protect_stack_spell_from_counter"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for protect_stack_spell_from_counter")
    })?;
    if !has_exact_keys(map, K38_PROTECT_STACK_SPELL_FROM_COUNTER_KEYS) {
        return Err(LoweringError::native("exact key mismatch for protect_stack_spell_from_counter"));
    }
    let spec: ProtectStackSpellFromCounterSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid protect_stack_spell_from_counter spec: {err}"))
    })?;
    if spec.op != "protect_stack_spell_from_counter" {
        return Err(LoweringError::native(format!("unexpected op for protect_stack_spell_from_counter: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_choose_objects_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for choose_objects"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K39_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native("exact key mismatch for choose_objects"));
    }
    let spec: ChooseObjectsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(format!("unexpected op for choose_objects: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for offer_optional_effect"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_effect")
    })?;
    if !has_exact_keys(map, K40_OFFER_OPTIONAL_EFFECT_KEYS) {
        return Err(LoweringError::native("exact key mismatch for offer_optional_effect"));
    }
    let spec: OfferOptionalEffectSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_effect spec: {err}"))
    })?;
    if spec.op != "offer_optional_effect" {
        return Err(LoweringError::native(format!("unexpected op for offer_optional_effect: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_granted_controller_graveyard_creatures_base_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantedControllerGraveyardCreaturesBaseV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for granted-controller-graveyard-creatures-base-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for granted-controller-graveyard-creatures-base-v1")
    })?;
    if !has_exact_keys(map, K41_GRANTED_CONTROLLER_GRAVEYARD_CREATURES_BASE_KEYS) {
        return Err(LoweringError::native("exact key mismatch for granted-controller-graveyard-creatures-base-v1"));
    }
    let spec: GrantedControllerGraveyardCreaturesBaseV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid granted-controller-graveyard-creatures-base-v1 spec: {err}"))
    })?;
    if spec.handler_id != "granted-controller-graveyard-creatures-base-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for granted-controller-graveyard-creatures-base-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_draw_42_spec(schema_version: u16, node: &Value) -> LoweringResult<Draw42Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for draw"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K42_DRAW_42_KEYS) {
        return Err(LoweringError::native("exact key mismatch for draw"));
    }
    let spec: Draw42Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(format!("unexpected op for draw: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_announced_x_create_and_destroy_other_creatures_spec(schema_version: u16, node: &Value) -> LoweringResult<AnnouncedXCreateAndDestroyOtherCreaturesSpec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for announced_x_create_and_destroy_other_creatures"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for announced_x_create_and_destroy_other_creatures")
    })?;
    if !has_exact_keys(map, K43_ANNOUNCED_X_CREATE_AND_DESTROY_OTHER_CREATUR_KEYS) {
        return Err(LoweringError::native("exact key mismatch for announced_x_create_and_destroy_other_creatures"));
    }
    let spec: AnnouncedXCreateAndDestroyOtherCreaturesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid announced_x_create_and_destroy_other_creatures spec: {err}"))
    })?;
    if spec.op != "announced_x_create_and_destroy_other_creatures" {
        return Err(LoweringError::native(format!("unexpected op for announced_x_create_and_destroy_other_creatures: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_intrinsic_color_power_block_prohibition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicColorPowerBlockProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for intrinsic-color-power-block-prohibition-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-color-power-block-prohibition-v1")
    })?;
    if !has_exact_keys(map, K44_INTRINSIC_COLOR_POWER_BLOCK_PROHIBITION_V1_KEYS) {
        return Err(LoweringError::native("exact key mismatch for intrinsic-color-power-block-prohibition-v1"));
    }
    let spec: IntrinsicColorPowerBlockProhibitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-color-power-block-prohibition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-color-power-block-prohibition-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for intrinsic-color-power-block-prohibition-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_v1_45_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV145Spec> {
    if schema_version < MIN_W8_BULK_SING_18_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K45_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V_45_KEYS) {
        return Err(LoweringError::native("exact key mismatch for activated-mana-restricted-fixed-output-v1"));
    }
    let spec: ActivatedManaRestrictedFixedOutputV145Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let n1 = json!({
        "ability_id": "static:front:n3",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-equipped-combat-counterpart-first-strike-v1",
        "template_id": "continuous-equipped-combat-counterpart-first-strike-v1"
});
        assert!(parse_continuous_equipped_combat_counterpart_first_str_spec(5, &n1).is_err());
        assert!(parse_continuous_equipped_combat_counterpart_first_str_spec(0, &n1).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let n = json!({
        "creature_cohort_addendum": 1,
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "__unexpected_extra_key__": true
});
        assert!(parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n).is_err());
    }

    #[test]
    fn rejects_missing_keys() {
        let n = json!({
        "ability_id": "static:front:n3",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-equipped-combat-counterpart-first-strike-v1"
});
        assert!(parse_continuous_equipped_combat_counterpart_first_str_spec(6, &n).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_dynamic_self_entry_counter_v1_spec(6, &json!(null)).is_err());
        assert!(parse_dynamic_self_entry_counter_v1_spec(6, &json!([])).is_err());
        assert!(parse_dynamic_self_entry_counter_v1_spec(6, &json!("bad")).is_err());
    }

    #[test]
    fn rejects_wrong_op_or_handler_tag() {
        let n = json!({
        "announced_target_count": true,
        "cards": "$targets",
        "maximum_targets": {
                "kind": "selected_target_count",
                "schema_version": 1
        },
        "op": "__wrong_tag__"
});
        assert!(parse_tap_targets_spec(6, &n).is_err());
    }

    #[test]
    fn parses_group_1_to_9() {
        let n1 = json!({
        "ability_id": "static:front:n3",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-equipped-combat-counterpart-first-strike-v1",
        "template_id": "continuous-equipped-combat-counterpart-first-strike-v1"
});
        let s1 = parse_continuous_equipped_combat_counterpart_first_str_spec(6, &n1).expect("continuous-equipped-combat-counterpart-first-strike-v1");
        assert_eq!(s1.handler_id, "continuous-equipped-combat-counterpart-first-strike-v1");
        let n2 = json!({
        "creature_cohort_addendum": 1,
        "op": "modify_all_matching_permanents_until_end_of_turn"
});
        let s2 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n2).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s2.op, "modify_all_matching_permanents_until_end_of_turn");
        let n3 = json!({
        "amount": 1,
        "card": "$source.zone_object",
        "counter": "devotion",
        "op": "place_counters",
        "source": "$source"
});
        let s3 = parse_place_counters_spec(6, &n3).expect("place_counters");
        assert_eq!(s3.op, "place_counters");
        let n4 = json!({
        "ability_id": "static:front:n3",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "dynamic-self-entry-counter-v1",
        "template_id": "dynamic-self-entry-counter-v1"
});
        let s4 = parse_dynamic_self_entry_counter_v1_spec(6, &n4).expect("dynamic-self-entry-counter-v1");
        assert_eq!(s4.handler_id, "dynamic-self-entry-counter-v1");
        let n5 = json!({
        "announced_target_count": true,
        "cards": "$targets",
        "maximum_targets": {
                "kind": "selected_target_count",
                "schema_version": 1
        },
        "op": "tap_targets"
});
        let s5 = parse_tap_targets_spec(6, &n5).expect("tap_targets");
        assert_eq!(s5.op, "tap_targets");
        let n6 = json!({
        "life_loss": "revealed_top_mana_value",
        "op": "fixed_library_selection",
        "player": "$controller",
        "repeat_revealed_top_hand_life": {
                "schema_version": 1,
                "stage": "start"
        },
        "schema_version": 13
});
        let s6 = parse_fixed_library_selection_spec(6, &n6).expect("fixed_library_selection");
        assert_eq!(s6.op, "fixed_library_selection");
        let n7 = json!({
        "combat_player_land_tap_version": 1,
        "op": "set_public_tap_state",
        "set": {
                "controller_relation": "target_player",
                "exclude_source": false,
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
                                "land"
                        ],
                        "types_any": [],
                        "zones": [
                                "battlefield"
                        ]
                },
                "target_controller": "$context.target"
        },
        "source": "$source",
        "tapped": true
});
        let s7 = parse_set_public_tap_state_spec(6, &n7).expect("set_public_tap_state");
        assert_eq!(s7.op, "set_public_tap_state");
        let n8 = json!({
        "counter_destination": "exile_with_suspend",
        "op": "counter_stack_target",
        "stack": "$target.0"
});
        let s8 = parse_counter_stack_target_spec(6, &n8).expect("counter_stack_target");
        assert_eq!(s8.op, "counter_stack_target");
        let n9 = json!({
        "count": 3,
        "op": "draw",
        "player": "$controller",
        "private": true
});
        let s9 = parse_draw_spec(6, &n9).expect("draw");
        assert_eq!(s9.op, "draw");
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
        "declined_effects": [
                {
                        "op": "counter_stack_target",
                        "stack": "$context.stack"
                }
        ],
        "effects": [],
        "op": "offer_optional_mana_payment",
        "payment": {
                "amount": 1,
                "kind": "sacrifice",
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
                                "land"
                        ],
                        "types_any": [],
                        "zones": [
                                "battlefield"
                        ]
                },
                "requirements": null,
                "schema_version": 2
        },
        "player": "$controller",
        "schema_version": 6,
        "source_stack": "$context.stack"
});
        let s10 = parse_offer_optional_mana_payment_spec(6, &n10).expect("offer_optional_mana_payment");
        assert_eq!(s10.op, "offer_optional_mana_payment");
        let n11 = json!({
        "grouped_controller_tap_state_version": 1,
        "op": "untap_targets"
});
        let s11 = parse_untap_targets_spec(6, &n11).expect("untap_targets");
        assert_eq!(s11.op, "untap_targets");
        let n12 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "dynamic-self-entry-counter-v1",
        "template_id": "dynamic-self-entry-counter-v1"
});
        let s12 = parse_dynamic_self_entry_counter_v1_12_spec(6, &n12).expect("dynamic-self-entry-counter-v1");
        assert_eq!(s12.handler_id, "dynamic-self-entry-counter-v1");
        let n13 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s13 = parse_activated_mana_restricted_fixed_output_v1_spec(6, &n13).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s13.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n14 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "source-controller-phyrexian-attack-tax-player-planeswalker-v1",
        "template_id": "source-controller-phyrexian-attack-tax-player-planeswalker-v1"
});
        let s14 = parse_source_controller_phyrexian_attack_tax_player_pl_spec(6, &n14).expect("source-controller-phyrexian-attack-tax-player-planeswalker-v1");
        assert_eq!(s14.handler_id, "source-controller-phyrexian-attack-tax-player-planeswalker-v1");
        let n15 = json!({
        "ability_id": "static:front:n2:player-restriction:cast",
        "active_zone": "battlefield",
        "event": "cast.static.rule",
        "handler_id": "static-player-restriction-v1",
        "template_id": "static-player-restriction-v1"
});
        let s15 = parse_static_player_restriction_v1_spec(6, &n15).expect("static-player-restriction-v1");
        assert_eq!(s15.handler_id, "static-player-restriction-v1");
        let n16 = json!({
        "amount": 1,
        "card": "$source.zone_object",
        "counter": "knowledge",
        "op": "place_counters",
        "source": "$source"
});
        let s16 = parse_place_counters_16_spec(6, &n16).expect("place_counters");
        assert_eq!(s16.op, "place_counters");
        let n17 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "all",
        "event": "continuous",
        "handler_id": "continuous-opponent-chosen-color-definition-v1",
        "template_id": "continuous-opponent-chosen-color-definition-v1"
});
        let s17 = parse_continuous_opponent_chosen_color_definition_v1_spec(6, &n17).expect("continuous-opponent-chosen-color-definition-v1");
        assert_eq!(s17.handler_id, "continuous-opponent-chosen-color-definition-v1");
        let n18 = json!({
        "hand_or_library_top_creature_reveal": {
                "schema_version": 1
        },
        "op": "choose_option",
        "player": "$controller"
});
        let s18 = parse_choose_option_spec(6, &n18).expect("choose_option");
        assert_eq!(s18.op, "choose_option");
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
        "ability_id": "trigger:front:n2",
        "active_zone": "battlefield",
        "event": "permanent.enter.self",
        "handler_id": "fixed-nonrepeating-modal-83ac17698ed25680-v1",
        "template_id": "fixed-nonrepeating-modal-83ac17698ed25680-v1"
});
        let s19 = parse_fixed_nonrepeating_modal_83ac17698ed25680_v1_spec(6, &n19).expect("fixed-nonrepeating-modal-83ac17698ed25680-v1");
        assert_eq!(s19.handler_id, "fixed-nonrepeating-modal-83ac17698ed25680-v1");
        let n20 = json!({
        "op": "optional_hand_nonland_plot_three",
        "player": "$controller",
        "schema_version": 1
});
        let s20 = parse_optional_hand_nonland_plot_three_spec(6, &n20).expect("optional_hand_nonland_plot_three");
        assert_eq!(s20.op, "optional_hand_nonland_plot_three");
        let n21 = json!({
        "op": "set_public_tap_state",
        "set": {
                "controller_relation": "target_player",
                "exclude_source": false,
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
                "target_controller": "$target.0"
        },
        "source": "$source",
        "tapped": true,
        "target_player_creature_untap_snapshot_version": 1
});
        let s21 = parse_set_public_tap_state_21_spec(6, &n21).expect("set_public_tap_state");
        assert_eq!(s21.op, "set_public_tap_state");
        let n22 = json!({
        "op": "draw_then_grant_captured_keyword",
        "player": "$controller",
        "query": {
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "controller": "$controller",
                "exclude_ref": null,
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "state_predicate": {
                        "counter_name": "+1/+1",
                        "entered_this_turn": false,
                        "minimum_counter_count": 1,
                        "tapped": null
                },
                "subtypes_all": [],
                "subtypes_any": [],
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
        "schema_version": 1
});
        let s22 = parse_draw_then_grant_captured_keyword_spec(6, &n22).expect("draw_then_grant_captured_keyword");
        assert_eq!(s22.op, "draw_then_grant_captured_keyword");
        let n23 = json!({
        "look_count": 5,
        "maximum": 1,
        "minimum": 1,
        "nonland_source": true,
        "op": "fixed_library_selection",
        "player": "$controller",
        "predicate_groups": [],
        "public_reveal": false,
        "remainder_destination": "library_bottom",
        "remainder_order": "random",
        "schema_version": 35,
        "selected_destination": "exile_face_down_hideaway",
        "selected_reveal": false,
        "selection_policy": "fixed_any"
});
        let s23 = parse_fixed_library_selection_23_spec(6, &n23).expect("fixed_library_selection");
        assert_eq!(s23.op, "fixed_library_selection");
        let n24 = json!({
        "op": "rakshasa_vizier_graveyard_exile_growth",
        "player": "$controller",
        "version": 1
});
        let s24 = parse_rakshasa_vizier_graveyard_exile_growth_spec(6, &n24).expect("rakshasa_vizier_graveyard_exile_growth");
        assert_eq!(s24.op, "rakshasa_vizier_graveyard_exile_growth");
        let n25 = json!({
        "aura": "$event.entry_object",
        "controller": "$controller",
        "op": "create_token_then_offer_entry_aura_attachment",
        "schema_version": 1,
        "token": {
                "characteristics": {
                        "colors": [
                                "W"
                        ],
                        "literal_token_name_version": 1,
                        "power": "2",
                        "toughness": "2",
                        "type_line": "Token Creature \u{2014} Cat"
                },
                "controller": "$controller",
                "name": "Cat Token",
                "op": "create_token",
                "quantity": 1
        },
        "token_mechanics": [
                "cr-111-tokens"
        ]
});
        let s25 = parse_create_token_then_offer_entry_aura_attachment_spec(6, &n25).expect("create_token_then_offer_entry_aura_attachment");
        assert_eq!(s25.op, "create_token_then_offer_entry_aura_attachment");
        let n26 = json!({
        "card": "$target_group.clause_0.0",
        "op": "bounce"
});
        let s26 = parse_bounce_spec(6, &n26).expect("bounce");
        assert_eq!(s26.op, "bounce");
        let n27 = json!({
        "op": "artifact_reanimate",
        "player": "$controller"
});
        let s27 = parse_artifact_reanimate_spec(6, &n27).expect("artifact_reanimate");
        assert_eq!(s27.op, "artifact_reanimate");
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
        "op": "ride_down_destroy_blocker_grant_trample",
        "player": "$controller",
        "version": 1
});
        let s28 = parse_ride_down_destroy_blocker_grant_trample_spec(6, &n28).expect("ride_down_destroy_blocker_grant_trample");
        assert_eq!(s28.op, "ride_down_destroy_blocker_grant_trample");
        let n29 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s29 = parse_activated_mana_restricted_fixed_output_v1_29_spec(6, &n29).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s29.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n30 = json!({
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
                                "keywords": [],
                                "op": "modify_all_matching_permanents_until_end_of_turn",
                                "power": 0,
                                "predicate": {
                                        "colors_all": [
                                                "W"
                                        ],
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
                                "toughness": 0,
                                "white_creature_protection_color": "B"
                        }
                ],
                "G": [
                        {
                                "keywords": [],
                                "op": "modify_all_matching_permanents_until_end_of_turn",
                                "power": 0,
                                "predicate": {
                                        "colors_all": [
                                                "W"
                                        ],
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
                                "toughness": 0,
                                "white_creature_protection_color": "G"
                        }
                ],
                "R": [
                        {
                                "keywords": [],
                                "op": "modify_all_matching_permanents_until_end_of_turn",
                                "power": 0,
                                "predicate": {
                                        "colors_all": [
                                                "W"
                                        ],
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
                                "toughness": 0,
                                "white_creature_protection_color": "R"
                        }
                ],
                "U": [
                        {
                                "keywords": [],
                                "op": "modify_all_matching_permanents_until_end_of_turn",
                                "power": 0,
                                "predicate": {
                                        "colors_all": [
                                                "W"
                                        ],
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
                                "toughness": 0,
                                "white_creature_protection_color": "U"
                        }
                ],
                "W": [
                        {
                                "keywords": [],
                                "op": "modify_all_matching_permanents_until_end_of_turn",
                                "power": 0,
                                "predicate": {
                                        "colors_all": [
                                                "W"
                                        ],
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
                                "toughness": 0,
                                "white_creature_protection_color": "W"
                        }
                ]
        }
});
        let s30 = parse_choose_option_30_spec(6, &n30).expect("choose_option");
        assert_eq!(s30.op, "choose_option");
        let n31 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-fixed-public-state-characteristics-v1",
        "template_id": "continuous-fixed-public-state-characteristics-v1"
});
        let s31 = parse_continuous_fixed_public_state_characteristics_v1_spec(6, &n31).expect("continuous-fixed-public-state-characteristics-v1");
        assert_eq!(s31.handler_id, "continuous-fixed-public-state-characteristics-v1");
        let n32 = json!({
        "card": "$event.permanent_object",
        "controller": "$controller",
        "duration": "until_end_of_turn",
        "equipped_combat_subtype_deathtouch_version": 1,
        "keyword": "Deathtouch",
        "op": "grant_equipped_and_controlled_subtype_keyword_eot",
        "subtype": "zombie"
});
        let s32 = parse_grant_equipped_and_controlled_subtype_keyword_eo_spec(6, &n32).expect("grant_equipped_and_controlled_subtype_keyword_eot");
        assert_eq!(s32.op, "grant_equipped_and_controlled_subtype_keyword_eot");
        let n33 = json!({
        "card": "$target.0",
        "op": "tap"
});
        let s33 = parse_tap_spec(6, &n33).expect("tap");
        assert_eq!(s33.op, "tap");
        let n34 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "intrinsic-entry-number-one-to-ten-v1",
        "template_id": "intrinsic-entry-number-one-to-ten-v1"
});
        let s34 = parse_intrinsic_entry_number_one_to_ten_v1_spec(6, &n34).expect("intrinsic-entry-number-one-to-ten-v1");
        assert_eq!(s34.handler_id, "intrinsic-entry-number-one-to-ten-v1");
        let n35 = json!({
        "op": "reveal_top_split_hand_graveyard",
        "reveal_top_split_hand_graveyard": {
                "bonus_card_type": "artifact",
                "bonus_life_gain": 3,
                "controller": "$controller",
                "hand_count": 1,
                "look_count": 2,
                "public_reveal": true,
                "remainder_destination": "graveyard"
        },
        "reveal_top_split_hand_graveyard_version": 1
});
        let s35 = parse_reveal_top_split_hand_graveyard_spec(6, &n35).expect("reveal_top_split_hand_graveyard");
        assert_eq!(s35.op, "reveal_top_split_hand_graveyard");
        let n36 = json!({
        "amount": 1,
        "card": "$source.zone_object",
        "counter": "+1/+1",
        "op": "place_counters",
        "source": "$source"
});
        let s36 = parse_place_counters_36_spec(6, &n36).expect("place_counters");
        assert_eq!(s36.op, "place_counters");
    }

    #[test]
    fn parses_group_37_to_45() {
        let n37 = json!({
        "combat_dealer_toughness_life": 1,
        "op": "life",
        "player": "$controller"
});
        let s37 = parse_life_spec(6, &n37).expect("life");
        assert_eq!(s37.op, "life");
        let n38 = json!({
        "op": "protect_stack_spell_from_counter",
        "schema_version": 1,
        "stack": "$target.0"
});
        let s38 = parse_protect_stack_spell_from_counter_spec(6, &n38).expect("protect_stack_spell_from_counter");
        assert_eq!(s38.op, "protect_stack_spell_from_counter");
        let n39 = json!({
        "op": "choose_objects",
        "owned_face_up_artifact_exile_return": {
                "rules_scope": "commander",
                "schema_version": 1
        },
        "player": "$controller"
});
        let s39 = parse_choose_objects_spec(6, &n39).expect("choose_objects");
        assert_eq!(s39.op, "choose_objects");
        let n40 = json!({
        "effects": [
                {
                        "destination": "hand",
                        "op": "self_zone_move",
                        "origin": "graveyard",
                        "source_form": "card",
                        "tapped": false,
                        "triggered_graveyard_hand_version": 1
                }
        ],
        "op": "offer_optional_effect",
        "player": "$controller"
});
        let s40 = parse_offer_optional_effect_spec(6, &n40).expect("offer_optional_effect");
        assert_eq!(s40.op, "offer_optional_effect");
        let n41 = json!({
        "ability_id": "static:granted:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "granted-controller-graveyard-creatures-base-v1",
        "template_id": "granted-controller-graveyard-creatures-base-v1"
});
        let s41 = parse_granted_controller_graveyard_creatures_base_v1_spec(6, &n41).expect("granted-controller-graveyard-creatures-base-v1");
        assert_eq!(s41.handler_id, "granted-controller-graveyard-creatures-base-v1");
        let n42 = json!({
        "count": 2,
        "op": "draw",
        "player": "$controller",
        "private": true
});
        let s42 = parse_draw_42_spec(6, &n42).expect("draw");
        assert_eq!(s42.op, "draw");
        let n43 = json!({
        "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
        },
        "controller": "$controller",
        "minimum": 5,
        "op": "announced_x_create_and_destroy_other_creatures",
        "schema_version": 1,
        "source": "$source",
        "token": {
                "characteristics": {
                        "ability_fragments": [
                                {
                                        "kind": "toxic",
                                        "value": {
                                                "schema_version": 1,
                                                "value": 1
                                        }
                                },
                                {
                                        "kind": "declaration_restriction",
                                        "value": {
                                                "applies_when_condition": true,
                                                "condition": null,
                                                "count": 0,
                                                "declarations": [
                                                        "block"
                                                ],
                                                "includes_planeswalkers": false,
                                                "matching": {
                                                        "additional_stats": [],
                                                        "colors_any": [],
                                                        "colors_none": [],
                                                        "enchanted": null,
                                                        "goaded": null,
                                                        "has_any_counter": null,
                                                        "keywords_any": [],
                                                        "keywords_none": [],
                                                        "stat": null,
                                                        "subtypes_any": [],
                                                        "subtypes_none": [],
                                                        "supertypes_any": [],
                                                        "supertypes_none": [],
                                                        "tapped": null,
                                                        "token": null,
                                                        "types_any": [],
                                                        "types_none": []
                                                },
                                                "mode": "prohibit",
                                                "opposing": {
                                                        "additional_stats": [],
                                                        "colors_any": [],
                                                        "colors_none": [],
                                                        "enchanted": null,
                                                        "goaded": null,
                                                        "has_any_counter": null,
                                                        "keywords_any": [],
                                                        "keywords_none": [],
                                                        "stat": null,
                                                        "subtypes_any": [],
                                                        "subtypes_none": [],
                                                        "supertypes_any": [],
                                                        "supertypes_none": [],
                                                        "tapped": null,
                                                        "token": null,
                                                        "types_any": [],
                                                        "types_none": []
                                                },
                                                "option_relation": null,
                                                "scope": "self",
                                                "subject": {
                                                        "additional_stats": [],
                                                        "colors_any": [],
                                                        "colors_none": [],
                                                        "enchanted": null,
                                                        "goaded": null,
                                                        "has_any_counter": null,
                                                        "keywords_any": [],
                                                        "keywords_none": [],
                                                        "stat": null,
                                                        "subtypes_any": [],
                                                        "subtypes_none": [],
                                                        "supertypes_any": [],
                                                        "supertypes_none": [],
                                                        "tapped": null,
                                                        "token": null,
                                                        "types_any": [],
                                                        "types_none": []
                                                },
                                                "template_id": "intrinsic-block-prohibition-v1"
                                        }
                                }
                        ],
                        "colors": [],
                        "keywords": [
                                "Toxic 1"
                        ],
                        "literal_token_name_version": 1,
                        "power": "1",
                        "toughness": "1",
                        "type_line": "Token Artifact Creature \u{2014} Phyrexian Mite"
                },
                "controller": "$controller",
                "name": "Phyrexian Mite Token",
                "op": "create_token",
                "quantity": 1
        },
        "token_mechanics": [
                "cr-111-tokens",
                "toxic",
                "fixed-token-production",
                "fixed-token-declaration-fragment",
                "cr-509-declare-blockers-step"
        ]
});
        let s43 = parse_announced_x_create_and_destroy_other_creatures_spec(6, &n43).expect("announced_x_create_and_destroy_other_creatures");
        assert_eq!(s43.op, "announced_x_create_and_destroy_other_creatures");
        let n44 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "intrinsic-color-power-block-prohibition-v1",
        "template_id": "intrinsic-color-power-block-prohibition-v1"
});
        let s44 = parse_intrinsic_color_power_block_prohibition_v1_spec(6, &n44).expect("intrinsic-color-power-block-prohibition-v1");
        assert_eq!(s44.handler_id, "intrinsic-color-power-block-prohibition-v1");
        let n45 = json!({
        "ability_id": "ability:ab1",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s45 = parse_activated_mana_restricted_fixed_output_v1_45_spec(6, &n45).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s45.handler_id, "activated-mana-restricted-fixed-output-v1");
    }

}
