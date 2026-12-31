//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `e`/`f`,
//! sorted ascending by `oracle_id`, slice `[45:90]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8u_08_bulk_sing_16.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `activated-mana-restricted-fixed-output-v1` (oracle `eb002bbc...`) -> `ActivatedManaRestrictedFixedOutputV1Spec`
//!  2. `skirk_drill_sergeant_goblin_death_flip` (oracle `eb0d97a3...`) -> `SkirkDrillSergeantGoblinDeathFlipSpec`
//!  3. `chandras_fury_damage_and_sweep` (oracle `eb16f188...`) -> `ChandrasFuryDamageAndSweepSpec`
//!  4. `counter_all_subtype` (oracle `ec1e69b1...`) -> `CounterAllSubtypeSpec`
//!  5. `activated-mana-color-set-v1` (oracle `ec3d4466...`) -> `ActivatedManaColorSetV1Spec`
//!  6. `schedule_turn_opponent_graveyard_life_loss` (oracle `ec44ca05...`) -> `ScheduleTurnOpponentGraveyardLifeLossSpec`
//!  7. `public-fixed-spell-cost-modifier-v1` (oracle `ec6195a0...`) -> `PublicFixedSpellCostModifierV1Spec`
//!  8. `copy_stack_item` (oracle `ece44a82...`) -> `CopyStackItemSpec`
//!  9. `fixed-hand-ninjutsu-grant-v1` (oracle `ed1d21ba...`) -> `FixedHandNinjutsuGrantV1Spec`
//! 10. `printed-keyword-list-v1` (oracle `ed43f1f9...`) -> `PrintedKeywordListV1Spec`
//! 11. `morgue_burst_regrow_creature_deal_power_damage` (oracle `ee3b72ac...`) -> `MorgueBurstRegrowCreatureDealPowerDamaSpec`
//! 12. `linked_exile_return` (oracle `ef2e711f...`) -> `LinkedExileReturnSpec`
//! 13. `temporary_protected_attack_payment` (oracle `efd8dc6c...`) -> `TemporaryProtectedAttackPaymentSpec`
//! 14. `create_token` (oracle `f00dfc16...`) -> `CreateTokenSpec`
//! 15. `move` (oracle `f0449cbd...`) -> `MoveSpec`
//! 16. `proliferate_for_controlled_nontoken_arrivals` (oracle `f088817a...`) -> `ProliferateForControlledNontokenArrivalsSpec`
//! 17. `etb_or_attack_draw_exile_foretell` (oracle `f0f7c3df...`) -> `EtbOrAttackDrawExileForetellSpec`
//! 18. `delayed_trigger` (oracle `f19e7c5c...`) -> `DelayedTriggerSpec`
//! 19. `choose_objects` (oracle `f1c2dbe2...`) -> `ChooseObjectsSpec`
//! 20. `zone-entry-optional-tapped-rad-v1` (oracle `f1e03d99...`) -> `ZoneEntryOptionalTappedRadV1Spec`
//! 21. `create_token` (oracle `f1eb489d...`) -> `CreateToken21Spec`
//! 22. `return_grouped_library_lands_tapped` (oracle `f22665cd...`) -> `ReturnGroupedLibraryLandsTappedSpec`
//! 23. `self-spell-cost-public-reduction-v1` (oracle `f290c2e4...`) -> `SelfSpellCostPublicReductionV1Spec`
//! 24. `draw` (oracle `f2f165b6...`) -> `DrawSpec`
//! 25. `create_token` (oracle `f3176779...`) -> `CreateToken25Spec`
//! 26. `dies_create_token_with_upkeep_return_named` (oracle `f34be4b8...`) -> `DiesCreateTokenWithUpkeepReturnNamedSpec`
//! 27. `create_token` (oracle `f36d3d87...`) -> `CreateToken27Spec`
//! 28. `intrinsic-entry-land-discard-v1` (oracle `f3c5978a...`) -> `IntrinsicEntryLandDiscardV1Spec`
//! 29. `exchange_permanent_control` (oracle `f444a0f8...`) -> `ExchangePermanentControlSpec`
//! 30. `activated-mana-restricted-fixed-output-v1` (oracle `f496ff42...`) -> `ActivatedManaRestrictedFixedOutputV130Spec`
//! 31. `single-positive-generic-x-kicker-v2` (oracle `f509ac02...`) -> `SinglePositiveGenericXKickerV2Spec`
//! 32. `linked_exile_return` (oracle `f5479d4f...`) -> `LinkedExileReturn32Spec`
//! 33. `create_damage_prevention_shield` (oracle `f627e125...`) -> `CreateDamagePreventionShieldSpec`
//! 34. `exile` (oracle `f69d65e0...`) -> `ExileSpec`
//! 35. `lose_life` (oracle `f6cf359a...`) -> `LoseLifeSpec`
//! 36. `continuous-fixed-public-state-characteristics-v1` (oracle `f6d8e6cb...`) -> `ContinuousFixedPublicStateCharacteristicSpec`
//! 37. `choose_land_surplus_opponent` (oracle `f6dae324...`) -> `ChooseLandSurplusOpponentSpec`
//! 38. `roll_d4_treasures_and_pass_control_right` (oracle `f70b9eee...`) -> `RollD4TreasuresAndPassControlRightSpec`
//! 39. `create_token_batch` (oracle `f7252190...`) -> `CreateTokenBatchSpec`
//! 40. `exile_public_graveyard_targets` (oracle `f75ac0a3...`) -> `ExilePublicGraveyardTargetsSpec`
//! 41. `intrinsic-matching-companion-minimum-v1` (oracle `f835a8d3...`) -> `IntrinsicMatchingCompanionMinimumV1Spec`
//! 42. `continuous-query-life-power-toughness-definition-v1` (oracle `f90174b3...`) -> `ContinuousQueryLifePowerToughnessDefiniSpec`
//! 43. `counter_stack_target` (oracle `f90cc072...`) -> `CounterStackTargetSpec`
//! 44. `global-source-controller-block-v1` (oracle `f91ef713...`) -> `GlobalSourceControllerBlockV1Spec`
//! 45. `grant_declaration_restriction_until_end_of_turn` (oracle `f9afad36...`) -> `GrantDeclarationRestrictionUntilEndOfTSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_16;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "activated-mana-restricted-fixed-output-v1" => super::w8_bulk_sing_16::parse_activated_mana_restricted_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "skirk_drill_sergeant_goblin_death_flip" => super::w8_bulk_sing_16::parse_skirk_drill_sergeant_goblin_death_flip_spec(ctx.schema_version, node)
//!      - "chandras_fury_damage_and_sweep" => super::w8_bulk_sing_16::parse_chandras_fury_damage_and_sweep_spec(ctx.schema_version, node)
//!      - "counter_all_subtype" => super::w8_bulk_sing_16::parse_counter_all_subtype_spec(ctx.schema_version, node)
//!      - "activated-mana-color-set-v1" => super::w8_bulk_sing_16::parse_activated_mana_color_set_v1_spec(ctx.schema_version, node)
//!      - (... remaining 40 entries in `w8_reports/w8u_08_bulk_sing_16.json`)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_16_SCHEMA_VERSION: u16 = 6;

const K01_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K02_SKIRK_DRILL_SERGEANT_GOBLIN_DEATH_FLIP_KEYS: &[&str] = &["op", "player", "version"];
const K03_CHANDRAS_FURY_DAMAGE_AND_SWEEP_KEYS: &[&str] = &["op", "player"];
const K04_COUNTER_ALL_SUBTYPE_KEYS: &[&str] = &["counter", "exclude_source", "op", "per_object_characteristic", "query", "query_counter_placement", "relation", "source"];
const K05_ACTIVATED_MANA_COLOR_SET_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K06_SCHEDULE_TURN_OPPONENT_GRAVEYARD_LIFE_LOSS_KEYS: &[&str] = &["op"];
const K07_PUBLIC_FIXED_SPELL_COST_MODIFIER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K08_COPY_STACK_ITEM_KEYS: &[&str] = &["op", "permanent_spell_copy", "retain_targets_only", "stack"];
const K09_FIXED_HAND_NINJUTSU_GRANT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K10_PRINTED_KEYWORD_LIST_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K11_MORGUE_BURST_REGROW_CREATURE_DEAL_POWER_DAMA_KEYS: &[&str] = &["op", "player", "version"];
const K12_LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K13_TEMPORARY_PROTECTED_ATTACK_PAYMENT_KEYS: &[&str] = &["cost", "op", "schema_version"];
const K14_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K15_MOVE_KEYS: &[&str] = &["card", "destination", "op", "stack_spell_owner_hand_return"];
const K16_PROLIFERATE_FOR_CONTROLLED_NONTOKEN_ARRIVALS_KEYS: &[&str] = &["op", "player"];
const K17_ETB_OR_ATTACK_DRAW_EXILE_FORETELL_KEYS: &[&str] = &["controller", "etb_or_attack_draw_exile_foretell_v1", "op"];
const K18_DELAYED_TRIGGER_KEYS: &[&str] = &["controller", "op", "same_turn_life_gain_opponent_loss"];
const K19_CHOOSE_OBJECTS_KEYS: &[&str] = &["choose_exiled_void_counter_card", "op", "player", "source"];
const K20_ZONE_ENTRY_OPTIONAL_TAPPED_RAD_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K21_CREATE_TOKEN_21_KEYS: &[&str] = &["characteristics", "linked_vehicle_token", "name", "op", "quantity"];
const K22_RETURN_GROUPED_LIBRARY_LANDS_TAPPED_KEYS: &[&str] = &["arrivals", "graveyard_owner", "op", "player", "schema_version"];
const K23_SELF_SPELL_COST_PUBLIC_REDUCTION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K24_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K25_CREATE_TOKEN_25_KEYS: &[&str] = &["characteristics", "controller", "controller_experience_token_quantity", "name", "op", "quantity"];
const K26_DIES_CREATE_TOKEN_WITH_UPKEEP_RETURN_NAMED_KEYS: &[&str] = &["controller", "dies_create_token_upkeep_return_named_v1", "op", "token"];
const K27_CREATE_TOKEN_27_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K28_INTRINSIC_ENTRY_LAND_DISCARD_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K29_EXCHANGE_PERMANENT_CONTROL_KEYS: &[&str] = &["left", "op", "right", "schema_version", "scope"];
const K30_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_30_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K31_SINGLE_POSITIVE_GENERIC_X_KICKER_V2_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K32_LINKED_EXILE_RETURN_32_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K33_CREATE_DAMAGE_PREVENTION_SHIELD_KEYS: &[&str] = &["damage_kind", "duration", "mode", "op", "source", "subject"];
const K34_EXILE_KEYS: &[&str] = &["op", "stack_spell_exile"];
const K35_LOSE_LIFE_KEYS: &[&str] = &["amount", "op", "player"];
const K36_CONTINUOUS_FIXED_PUBLIC_STATE_CHARACTERISTIC_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K37_CHOOSE_LAND_SURPLUS_OPPONENT_KEYS: &[&str] = &["op", "player"];
const K38_ROLL_D4_TREASURES_AND_PASS_CONTROL_RIGHT_KEYS: &[&str] = &["op", "source"];
const K39_CREATE_TOKEN_BATCH_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K40_EXILE_PUBLIC_GRAVEYARD_TARGETS_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const K41_INTRINSIC_MATCHING_COMPANION_MINIMUM_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K42_CONTINUOUS_QUERY_LIFE_POWER_TOUGHNESS_DEFINI_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K43_COUNTER_STACK_TARGET_KEYS: &[&str] = &["counter_if_controller_creature_count_greater_version", "op", "stack"];
const K44_GLOBAL_SOURCE_CONTROLLER_BLOCK_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "handler_id", "template_id"];
const K45_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_T_KEYS: &[&str] = &["card", "op", "restriction"];

fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.len() == allowed.len() && allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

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
pub struct SkirkDrillSergeantGoblinDeathFlipSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChandrasFuryDamageAndSweepSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterAllSubtypeSpec {
    pub counter: String,
    pub exclude_source: bool,
    pub op: String,
    pub per_object_characteristic: String,
    pub query: Value,
    pub query_counter_placement: i64,
    pub relation: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaColorSetV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnOpponentGraveyardLifeLossSpec {
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicFixedSpellCostModifierV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyStackItemSpec {
    pub op: String,
    pub permanent_spell_copy: Value,
    pub retain_targets_only: bool,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandNinjutsuGrantV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MorgueBurstRegrowCreatureDealPowerDamaSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryProtectedAttackPaymentSpec {
    pub cost: Value,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub stack_spell_owner_hand_return: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateForControlledNontokenArrivalsSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbOrAttackDrawExileForetellSpec {
    pub controller: String,
    pub etb_or_attack_draw_exile_foretell_v1: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub controller: String,
    pub op: String,
    pub same_turn_life_gain_opponent_loss: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub choose_exiled_void_counter_card: Value,
    pub op: String,
    pub player: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneEntryOptionalTappedRadV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken21Spec {
    pub characteristics: Value,
    pub linked_vehicle_token: i64,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGroupedLibraryLandsTappedSpec {
    pub arrivals: String,
    pub graveyard_owner: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCostPublicReductionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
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
pub struct CreateToken25Spec {
    pub characteristics: Value,
    pub controller: String,
    pub controller_experience_token_quantity: i64,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiesCreateTokenWithUpkeepReturnNamedSpec {
    pub controller: String,
    pub dies_create_token_upkeep_return_named_v1: Value,
    pub op: String,
    pub token: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken27Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryLandDiscardV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangePermanentControlSpec {
    pub left: String,
    pub op: String,
    pub right: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV130Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SinglePositiveGenericXKickerV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturn32Spec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpec {
    pub damage_kind: String,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSpec {
    pub op: String,
    pub stack_spell_exile: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousFixedPublicStateCharacteristicSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLandSurplusOpponentSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RollD4TreasuresAndPassControlRightSpec {
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatchSpec {
    pub controller: String,
    pub copy_batch: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub followup: Value,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicMatchingCompanionMinimumV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousQueryLifePowerToughnessDefiniSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub counter_if_controller_creature_count_greater_version: i64,
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GlobalSourceControllerBlockV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub handler_id: String,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTSpec {
    pub card: String,
    pub op: String,
    pub restriction: Value,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_activated_mana_restricted_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K01_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1"
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_skirk_drill_sergeant_goblin_death_flip_spec(schema_version: u16, node: &Value) -> LoweringResult<SkirkDrillSergeantGoblinDeathFlipSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for skirk_drill_sergeant_goblin_death_flip"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for skirk_drill_sergeant_goblin_death_flip")
    })?;
    if !has_exact_keys(map, K02_SKIRK_DRILL_SERGEANT_GOBLIN_DEATH_FLIP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for skirk_drill_sergeant_goblin_death_flip"
        ));
    }
    let spec: SkirkDrillSergeantGoblinDeathFlipSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid skirk_drill_sergeant_goblin_death_flip spec: {err}"))
    })?;
    if spec.op != "skirk_drill_sergeant_goblin_death_flip" {
        return Err(LoweringError::native(
            format!("unexpected op for skirk_drill_sergeant_goblin_death_flip: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_chandras_fury_damage_and_sweep_spec(schema_version: u16, node: &Value) -> LoweringResult<ChandrasFuryDamageAndSweepSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for chandras_fury_damage_and_sweep"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for chandras_fury_damage_and_sweep")
    })?;
    if !has_exact_keys(map, K03_CHANDRAS_FURY_DAMAGE_AND_SWEEP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for chandras_fury_damage_and_sweep"
        ));
    }
    let spec: ChandrasFuryDamageAndSweepSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid chandras_fury_damage_and_sweep spec: {err}"))
    })?;
    if spec.op != "chandras_fury_damage_and_sweep" {
        return Err(LoweringError::native(
            format!("unexpected op for chandras_fury_damage_and_sweep: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_counter_all_subtype_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterAllSubtypeSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for counter_all_subtype"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for counter_all_subtype")
    })?;
    if !has_exact_keys(map, K04_COUNTER_ALL_SUBTYPE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for counter_all_subtype"
        ));
    }
    let spec: CounterAllSubtypeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid counter_all_subtype spec: {err}"))
    })?;
    if spec.op != "counter_all_subtype" {
        return Err(LoweringError::native(
            format!("unexpected op for counter_all_subtype: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_color_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaColorSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-color-set-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-color-set-v1")
    })?;
    if !has_exact_keys(map, K05_ACTIVATED_MANA_COLOR_SET_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-color-set-v1"
        ));
    }
    let spec: ActivatedManaColorSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-color-set-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-color-set-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-color-set-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_schedule_turn_opponent_graveyard_life_loss_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleTurnOpponentGraveyardLifeLossSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for schedule_turn_opponent_graveyard_life_loss"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for schedule_turn_opponent_graveyard_life_loss")
    })?;
    if !has_exact_keys(map, K06_SCHEDULE_TURN_OPPONENT_GRAVEYARD_LIFE_LOSS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for schedule_turn_opponent_graveyard_life_loss"
        ));
    }
    let spec: ScheduleTurnOpponentGraveyardLifeLossSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid schedule_turn_opponent_graveyard_life_loss spec: {err}"))
    })?;
    if spec.op != "schedule_turn_opponent_graveyard_life_loss" {
        return Err(LoweringError::native(
            format!("unexpected op for schedule_turn_opponent_graveyard_life_loss: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_public_fixed_spell_cost_modifier_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PublicFixedSpellCostModifierV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for public-fixed-spell-cost-modifier-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for public-fixed-spell-cost-modifier-v1")
    })?;
    if !has_exact_keys(map, K07_PUBLIC_FIXED_SPELL_COST_MODIFIER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for public-fixed-spell-cost-modifier-v1"
        ));
    }
    let spec: PublicFixedSpellCostModifierV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid public-fixed-spell-cost-modifier-v1 spec: {err}"))
    })?;
    if spec.handler_id != "public-fixed-spell-cost-modifier-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for public-fixed-spell-cost-modifier-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_copy_stack_item_spec(schema_version: u16, node: &Value) -> LoweringResult<CopyStackItemSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for copy_stack_item"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for copy_stack_item")
    })?;
    if !has_exact_keys(map, K08_COPY_STACK_ITEM_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for copy_stack_item"
        ));
    }
    let spec: CopyStackItemSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid copy_stack_item spec: {err}"))
    })?;
    if spec.op != "copy_stack_item" {
        return Err(LoweringError::native(
            format!("unexpected op for copy_stack_item: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_hand_ninjutsu_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedHandNinjutsuGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-hand-ninjutsu-grant-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-hand-ninjutsu-grant-v1")
    })?;
    if !has_exact_keys(map, K09_FIXED_HAND_NINJUTSU_GRANT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-hand-ninjutsu-grant-v1"
        ));
    }
    let spec: FixedHandNinjutsuGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-hand-ninjutsu-grant-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-hand-ninjutsu-grant-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for fixed-hand-ninjutsu-grant-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for printed-keyword-list-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for printed-keyword-list-v1")
    })?;
    if !has_exact_keys(map, K10_PRINTED_KEYWORD_LIST_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for printed-keyword-list-v1"
        ));
    }
    let spec: PrintedKeywordListV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid printed-keyword-list-v1 spec: {err}"))
    })?;
    if spec.handler_id != "printed-keyword-list-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for printed-keyword-list-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_morgue_burst_regrow_creature_deal_power_dama_spec(schema_version: u16, node: &Value) -> LoweringResult<MorgueBurstRegrowCreatureDealPowerDamaSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for morgue_burst_regrow_creature_deal_power_damage"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for morgue_burst_regrow_creature_deal_power_damage")
    })?;
    if !has_exact_keys(map, K11_MORGUE_BURST_REGROW_CREATURE_DEAL_POWER_DAMA_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for morgue_burst_regrow_creature_deal_power_damage"
        ));
    }
    let spec: MorgueBurstRegrowCreatureDealPowerDamaSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid morgue_burst_regrow_creature_deal_power_damage spec: {err}"))
    })?;
    if spec.op != "morgue_burst_regrow_creature_deal_power_damage" {
        return Err(LoweringError::native(
            format!("unexpected op for morgue_burst_regrow_creature_deal_power_damage: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked_exile_return"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_exile_return")
    })?;
    if !has_exact_keys(map, K12_LINKED_EXILE_RETURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked_exile_return"
        ));
    }
    let spec: LinkedExileReturnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_exile_return spec: {err}"))
    })?;
    if spec.op != "linked_exile_return" {
        return Err(LoweringError::native(
            format!("unexpected op for linked_exile_return: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_temporary_protected_attack_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<TemporaryProtectedAttackPaymentSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for temporary_protected_attack_payment"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for temporary_protected_attack_payment")
    })?;
    if !has_exact_keys(map, K13_TEMPORARY_PROTECTED_ATTACK_PAYMENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for temporary_protected_attack_payment"
        ));
    }
    let spec: TemporaryProtectedAttackPaymentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid temporary_protected_attack_payment spec: {err}"))
    })?;
    if spec.op != "temporary_protected_attack_payment" {
        return Err(LoweringError::native(
            format!("unexpected op for temporary_protected_attack_payment: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K14_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token"
        ));
    }
    let spec: CreateTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_move_spec(schema_version: u16, node: &Value) -> LoweringResult<MoveSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for move"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for move")
    })?;
    if !has_exact_keys(map, K15_MOVE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for move"
        ));
    }
    let spec: MoveSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid move spec: {err}"))
    })?;
    if spec.op != "move" {
        return Err(LoweringError::native(
            format!("unexpected op for move: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_proliferate_for_controlled_nontoken_arrivals_spec(schema_version: u16, node: &Value) -> LoweringResult<ProliferateForControlledNontokenArrivalsSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for proliferate_for_controlled_nontoken_arrivals"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for proliferate_for_controlled_nontoken_arrivals")
    })?;
    if !has_exact_keys(map, K16_PROLIFERATE_FOR_CONTROLLED_NONTOKEN_ARRIVALS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for proliferate_for_controlled_nontoken_arrivals"
        ));
    }
    let spec: ProliferateForControlledNontokenArrivalsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid proliferate_for_controlled_nontoken_arrivals spec: {err}"))
    })?;
    if spec.op != "proliferate_for_controlled_nontoken_arrivals" {
        return Err(LoweringError::native(
            format!("unexpected op for proliferate_for_controlled_nontoken_arrivals: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_etb_or_attack_draw_exile_foretell_spec(schema_version: u16, node: &Value) -> LoweringResult<EtbOrAttackDrawExileForetellSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for etb_or_attack_draw_exile_foretell"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for etb_or_attack_draw_exile_foretell")
    })?;
    if !has_exact_keys(map, K17_ETB_OR_ATTACK_DRAW_EXILE_FORETELL_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for etb_or_attack_draw_exile_foretell"
        ));
    }
    let spec: EtbOrAttackDrawExileForetellSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid etb_or_attack_draw_exile_foretell spec: {err}"))
    })?;
    if spec.op != "etb_or_attack_draw_exile_foretell" {
        return Err(LoweringError::native(
            format!("unexpected op for etb_or_attack_draw_exile_foretell: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_delayed_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for delayed_trigger"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for delayed_trigger")
    })?;
    if !has_exact_keys(map, K18_DELAYED_TRIGGER_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for delayed_trigger"
        ));
    }
    let spec: DelayedTriggerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid delayed_trigger spec: {err}"))
    })?;
    if spec.op != "delayed_trigger" {
        return Err(LoweringError::native(
            format!("unexpected op for delayed_trigger: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_choose_objects_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_objects"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K19_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_objects"
        ));
    }
    let spec: ChooseObjectsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_objects: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_zone_entry_optional_tapped_rad_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ZoneEntryOptionalTappedRadV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for zone-entry-optional-tapped-rad-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for zone-entry-optional-tapped-rad-v1")
    })?;
    if !has_exact_keys(map, K20_ZONE_ENTRY_OPTIONAL_TAPPED_RAD_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for zone-entry-optional-tapped-rad-v1"
        ));
    }
    let spec: ZoneEntryOptionalTappedRadV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid zone-entry-optional-tapped-rad-v1 spec: {err}"))
    })?;
    if spec.handler_id != "zone-entry-optional-tapped-rad-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for zone-entry-optional-tapped-rad-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_21_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken21Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K21_CREATE_TOKEN_21_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token"
        ));
    }
    let spec: CreateToken21Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_return_grouped_library_lands_tapped_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnGroupedLibraryLandsTappedSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for return_grouped_library_lands_tapped"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for return_grouped_library_lands_tapped")
    })?;
    if !has_exact_keys(map, K22_RETURN_GROUPED_LIBRARY_LANDS_TAPPED_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for return_grouped_library_lands_tapped"
        ));
    }
    let spec: ReturnGroupedLibraryLandsTappedSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid return_grouped_library_lands_tapped spec: {err}"))
    })?;
    if spec.op != "return_grouped_library_lands_tapped" {
        return Err(LoweringError::native(
            format!("unexpected op for return_grouped_library_lands_tapped: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_self_spell_cost_public_reduction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SelfSpellCostPublicReductionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for self-spell-cost-public-reduction-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for self-spell-cost-public-reduction-v1")
    })?;
    if !has_exact_keys(map, K23_SELF_SPELL_COST_PUBLIC_REDUCTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for self-spell-cost-public-reduction-v1"
        ));
    }
    let spec: SelfSpellCostPublicReductionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid self-spell-cost-public-reduction-v1 spec: {err}"))
    })?;
    if spec.handler_id != "self-spell-cost-public-reduction-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for self-spell-cost-public-reduction-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K24_DRAW_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw"
        ));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(
            format!("unexpected op for draw: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_25_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken25Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K25_CREATE_TOKEN_25_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token"
        ));
    }
    let spec: CreateToken25Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_dies_create_token_with_upkeep_return_named_spec(schema_version: u16, node: &Value) -> LoweringResult<DiesCreateTokenWithUpkeepReturnNamedSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for dies_create_token_with_upkeep_return_named"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for dies_create_token_with_upkeep_return_named")
    })?;
    if !has_exact_keys(map, K26_DIES_CREATE_TOKEN_WITH_UPKEEP_RETURN_NAMED_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for dies_create_token_with_upkeep_return_named"
        ));
    }
    let spec: DiesCreateTokenWithUpkeepReturnNamedSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid dies_create_token_with_upkeep_return_named spec: {err}"))
    })?;
    if spec.op != "dies_create_token_with_upkeep_return_named" {
        return Err(LoweringError::native(
            format!("unexpected op for dies_create_token_with_upkeep_return_named: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_27_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken27Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K27_CREATE_TOKEN_27_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token"
        ));
    }
    let spec: CreateToken27Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_intrinsic_entry_land_discard_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicEntryLandDiscardV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for intrinsic-entry-land-discard-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-entry-land-discard-v1")
    })?;
    if !has_exact_keys(map, K28_INTRINSIC_ENTRY_LAND_DISCARD_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for intrinsic-entry-land-discard-v1"
        ));
    }
    let spec: IntrinsicEntryLandDiscardV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-entry-land-discard-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-entry-land-discard-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for intrinsic-entry-land-discard-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_exchange_permanent_control_spec(schema_version: u16, node: &Value) -> LoweringResult<ExchangePermanentControlSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exchange_permanent_control"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exchange_permanent_control")
    })?;
    if !has_exact_keys(map, K29_EXCHANGE_PERMANENT_CONTROL_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exchange_permanent_control"
        ));
    }
    let spec: ExchangePermanentControlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exchange_permanent_control spec: {err}"))
    })?;
    if spec.op != "exchange_permanent_control" {
        return Err(LoweringError::native(
            format!("unexpected op for exchange_permanent_control: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_v1_30_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV130Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K30_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_30_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1"
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV130Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_single_positive_generic_x_kicker_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<SinglePositiveGenericXKickerV2Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for single-positive-generic-x-kicker-v2"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for single-positive-generic-x-kicker-v2")
    })?;
    if !has_exact_keys(map, K31_SINGLE_POSITIVE_GENERIC_X_KICKER_V2_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for single-positive-generic-x-kicker-v2"
        ));
    }
    let spec: SinglePositiveGenericXKickerV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid single-positive-generic-x-kicker-v2 spec: {err}"))
    })?;
    if spec.handler_id != "single-positive-generic-x-kicker-v2" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for single-positive-generic-x-kicker-v2: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_linked_exile_return_32_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturn32Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked_exile_return"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_exile_return")
    })?;
    if !has_exact_keys(map, K32_LINKED_EXILE_RETURN_32_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked_exile_return"
        ));
    }
    let spec: LinkedExileReturn32Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_exile_return spec: {err}"))
    })?;
    if spec.op != "linked_exile_return" {
        return Err(LoweringError::native(
            format!("unexpected op for linked_exile_return: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_create_damage_prevention_shield_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateDamagePreventionShieldSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_damage_prevention_shield"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_damage_prevention_shield")
    })?;
    if !has_exact_keys(map, K33_CREATE_DAMAGE_PREVENTION_SHIELD_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_damage_prevention_shield"
        ));
    }
    let spec: CreateDamagePreventionShieldSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_damage_prevention_shield spec: {err}"))
    })?;
    if spec.op != "create_damage_prevention_shield" {
        return Err(LoweringError::native(
            format!("unexpected op for create_damage_prevention_shield: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_exile_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile")
    })?;
    if !has_exact_keys(map, K34_EXILE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile"
        ));
    }
    let spec: ExileSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile spec: {err}"))
    })?;
    if spec.op != "exile" {
        return Err(LoweringError::native(
            format!("unexpected op for exile: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_lose_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for lose_life"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for lose_life")
    })?;
    if !has_exact_keys(map, K35_LOSE_LIFE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for lose_life"
        ));
    }
    let spec: LoseLifeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid lose_life spec: {err}"))
    })?;
    if spec.op != "lose_life" {
        return Err(LoweringError::native(
            format!("unexpected op for lose_life: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_fixed_public_state_characteristic_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousFixedPublicStateCharacteristicSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous-fixed-public-state-characteristics-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-fixed-public-state-characteristics-v1")
    })?;
    if !has_exact_keys(map, K36_CONTINUOUS_FIXED_PUBLIC_STATE_CHARACTERISTIC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous-fixed-public-state-characteristics-v1"
        ));
    }
    let spec: ContinuousFixedPublicStateCharacteristicSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-fixed-public-state-characteristics-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-fixed-public-state-characteristics-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous-fixed-public-state-characteristics-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_choose_land_surplus_opponent_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseLandSurplusOpponentSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_land_surplus_opponent"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_land_surplus_opponent")
    })?;
    if !has_exact_keys(map, K37_CHOOSE_LAND_SURPLUS_OPPONENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_land_surplus_opponent"
        ));
    }
    let spec: ChooseLandSurplusOpponentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_land_surplus_opponent spec: {err}"))
    })?;
    if spec.op != "choose_land_surplus_opponent" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_land_surplus_opponent: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_roll_d4_treasures_and_pass_control_right_spec(schema_version: u16, node: &Value) -> LoweringResult<RollD4TreasuresAndPassControlRightSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for roll_d4_treasures_and_pass_control_right"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for roll_d4_treasures_and_pass_control_right")
    })?;
    if !has_exact_keys(map, K38_ROLL_D4_TREASURES_AND_PASS_CONTROL_RIGHT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for roll_d4_treasures_and_pass_control_right"
        ));
    }
    let spec: RollD4TreasuresAndPassControlRightSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid roll_d4_treasures_and_pass_control_right spec: {err}"))
    })?;
    if spec.op != "roll_d4_treasures_and_pass_control_right" {
        return Err(LoweringError::native(
            format!("unexpected op for roll_d4_treasures_and_pass_control_right: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_batch_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenBatchSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token_batch"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token_batch")
    })?;
    if !has_exact_keys(map, K39_CREATE_TOKEN_BATCH_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token_batch"
        ));
    }
    let spec: CreateTokenBatchSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token_batch spec: {err}"))
    })?;
    if spec.op != "create_token_batch" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token_batch: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_exile_public_graveyard_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<ExilePublicGraveyardTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile_public_graveyard_targets"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_public_graveyard_targets")
    })?;
    if !has_exact_keys(map, K40_EXILE_PUBLIC_GRAVEYARD_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile_public_graveyard_targets"
        ));
    }
    let spec: ExilePublicGraveyardTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_public_graveyard_targets spec: {err}"))
    })?;
    if spec.op != "exile_public_graveyard_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for exile_public_graveyard_targets: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_intrinsic_matching_companion_minimum_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicMatchingCompanionMinimumV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for intrinsic-matching-companion-minimum-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-matching-companion-minimum-v1")
    })?;
    if !has_exact_keys(map, K41_INTRINSIC_MATCHING_COMPANION_MINIMUM_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for intrinsic-matching-companion-minimum-v1"
        ));
    }
    let spec: IntrinsicMatchingCompanionMinimumV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-matching-companion-minimum-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-matching-companion-minimum-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for intrinsic-matching-companion-minimum-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_query_life_power_toughness_defini_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousQueryLifePowerToughnessDefiniSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous-query-life-power-toughness-definition-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-query-life-power-toughness-definition-v1")
    })?;
    if !has_exact_keys(map, K42_CONTINUOUS_QUERY_LIFE_POWER_TOUGHNESS_DEFINI_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous-query-life-power-toughness-definition-v1"
        ));
    }
    let spec: ContinuousQueryLifePowerToughnessDefiniSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-query-life-power-toughness-definition-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-query-life-power-toughness-definition-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous-query-life-power-toughness-definition-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for counter_stack_target"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for counter_stack_target")
    })?;
    if !has_exact_keys(map, K43_COUNTER_STACK_TARGET_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for counter_stack_target"
        ));
    }
    let spec: CounterStackTargetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid counter_stack_target spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(
            format!("unexpected op for counter_stack_target: {}", spec.op)
        ));
    }
    Ok(spec)
}

pub fn parse_global_source_controller_block_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<GlobalSourceControllerBlockV1Spec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for global-source-controller-block-v1"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for global-source-controller-block-v1")
    })?;
    if !has_exact_keys(map, K44_GLOBAL_SOURCE_CONTROLLER_BLOCK_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for global-source-controller-block-v1"
        ));
    }
    let spec: GlobalSourceControllerBlockV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid global-source-controller-block-v1 spec: {err}"))
    })?;
    if spec.handler_id != "global-source-controller-block-v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for global-source-controller-block-v1: {}", spec.handler_id)
        ));
    }
    Ok(spec)
}

pub fn parse_grant_declaration_restriction_until_end_of_t_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTSpec> {
    if schema_version < MIN_W8_BULK_SING_16_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for grant_declaration_restriction_until_end_of_turn"
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grant_declaration_restriction_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K45_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_T_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for grant_declaration_restriction_until_end_of_turn"
        ));
    }
    let spec: GrantDeclarationRestrictionUntilEndOfTSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid grant_declaration_restriction_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for grant_declaration_restriction_until_end_of_turn: {}", spec.op)
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 specs)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let n1 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        assert!(parse_activated_mana_restricted_fixed_output_v1_spec(5, &n1).is_err());
        let n2 = json!({
        "op": "skirk_drill_sergeant_goblin_death_flip",
        "player": "$controller",
        "version": 1
});
        assert!(parse_skirk_drill_sergeant_goblin_death_flip_spec(5, &n2).is_err());
        let n3 = json!({
        "op": "chandras_fury_damage_and_sweep",
        "player": "$controller"
});
        assert!(parse_chandras_fury_damage_and_sweep_spec(5, &n3).is_err());
        let n4 = json!({
        "counter": "+1/+1",
        "exclude_source": true,
        "op": "counter_all_subtype",
        "per_object_characteristic": "toughness",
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
        "query_counter_placement": 2,
        "relation": "controller",
        "source": "$source"
});
        assert!(parse_counter_all_subtype_spec(5, &n4).is_err());
        let n5 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-color-set-v1",
        "template_id": "activated-mana-color-set-v1"
});
        assert!(parse_activated_mana_color_set_v1_spec(5, &n5).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let n1 = json!({
        "__unexpected_extra_key__": true,
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        assert!(parse_activated_mana_restricted_fixed_output_v1_spec(6, &n1).is_err());
        let n2 = json!({
        "__unexpected_extra_key__": true,
        "op": "skirk_drill_sergeant_goblin_death_flip",
        "player": "$controller",
        "version": 1
});
        assert!(parse_skirk_drill_sergeant_goblin_death_flip_spec(6, &n2).is_err());
        let n3 = json!({
        "__unexpected_extra_key__": true,
        "op": "chandras_fury_damage_and_sweep",
        "player": "$controller"
});
        assert!(parse_chandras_fury_damage_and_sweep_spec(6, &n3).is_err());
        let n4 = json!({
        "__unexpected_extra_key__": true,
        "counter": "+1/+1",
        "exclude_source": true,
        "op": "counter_all_subtype",
        "per_object_characteristic": "toughness",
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
        "query_counter_placement": 2,
        "relation": "controller",
        "source": "$source"
});
        assert!(parse_counter_all_subtype_spec(6, &n4).is_err());
        let n5 = json!({
        "__unexpected_extra_key__": true,
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-color-set-v1",
        "template_id": "activated-mana-color-set-v1"
});
        assert!(parse_activated_mana_color_set_v1_spec(6, &n5).is_err());
    }

    #[test]
    fn rejects_missing_keys() {
        let n1 = json!({
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        assert!(parse_activated_mana_restricted_fixed_output_v1_spec(6, &n1).is_err());
        let n2 = json!({
        "op": "skirk_drill_sergeant_goblin_death_flip",
        "version": 1
});
        assert!(parse_skirk_drill_sergeant_goblin_death_flip_spec(6, &n2).is_err());
        let n3 = json!({
        "op": "chandras_fury_damage_and_sweep"
});
        assert!(parse_chandras_fury_damage_and_sweep_spec(6, &n3).is_err());
        let n4 = json!({
        "exclude_source": true,
        "op": "counter_all_subtype",
        "per_object_characteristic": "toughness",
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
        "query_counter_placement": 2,
        "relation": "controller",
        "source": "$source"
});
        assert!(parse_counter_all_subtype_spec(6, &n4).is_err());
        let n5 = json!({
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-color-set-v1",
        "template_id": "activated-mana-color-set-v1"
});
        assert!(parse_activated_mana_color_set_v1_spec(6, &n5).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        let arr = json!(["not", "an", "object"]);
        assert!(parse_activated_mana_restricted_fixed_output_v1_spec(6, &arr).is_err());
        assert!(parse_skirk_drill_sergeant_goblin_death_flip_spec(6, &arr).is_err());
        assert!(parse_chandras_fury_damage_and_sweep_spec(6, &arr).is_err());
        assert!(parse_counter_all_subtype_spec(6, &arr).is_err());
        assert!(parse_activated_mana_color_set_v1_spec(6, &arr).is_err());
    }

    #[test]
    fn rejects_wrong_op_or_handler_tag() {
        let n1 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "__wrong_tag__",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        assert!(parse_activated_mana_restricted_fixed_output_v1_spec(6, &n1).is_err());
        let n2 = json!({
        "op": "__wrong_tag__",
        "player": "$controller",
        "version": 1
});
        assert!(parse_skirk_drill_sergeant_goblin_death_flip_spec(6, &n2).is_err());
        let n3 = json!({
        "op": "__wrong_tag__",
        "player": "$controller"
});
        assert!(parse_chandras_fury_damage_and_sweep_spec(6, &n3).is_err());
        let n4 = json!({
        "counter": "+1/+1",
        "exclude_source": true,
        "op": "__wrong_tag__",
        "per_object_characteristic": "toughness",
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
        "query_counter_placement": 2,
        "relation": "controller",
        "source": "$source"
});
        assert!(parse_counter_all_subtype_spec(6, &n4).is_err());
        let n5 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "__wrong_tag__",
        "template_id": "activated-mana-color-set-v1"
});
        assert!(parse_activated_mana_color_set_v1_spec(6, &n5).is_err());
    }

    #[test]
    fn parses_group_1_to_9() {
        let n1 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s1 = parse_activated_mana_restricted_fixed_output_v1_spec(6, &n1).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s1.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n2 = json!({
        "op": "skirk_drill_sergeant_goblin_death_flip",
        "player": "$controller",
        "version": 1
});
        let s2 = parse_skirk_drill_sergeant_goblin_death_flip_spec(6, &n2).expect("skirk_drill_sergeant_goblin_death_flip");
        assert_eq!(s2.op, "skirk_drill_sergeant_goblin_death_flip");
        let n3 = json!({
        "op": "chandras_fury_damage_and_sweep",
        "player": "$controller"
});
        let s3 = parse_chandras_fury_damage_and_sweep_spec(6, &n3).expect("chandras_fury_damage_and_sweep");
        assert_eq!(s3.op, "chandras_fury_damage_and_sweep");
        let n4 = json!({
        "counter": "+1/+1",
        "exclude_source": true,
        "op": "counter_all_subtype",
        "per_object_characteristic": "toughness",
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
        "query_counter_placement": 2,
        "relation": "controller",
        "source": "$source"
});
        let s4 = parse_counter_all_subtype_spec(6, &n4).expect("counter_all_subtype");
        assert_eq!(s4.op, "counter_all_subtype");
        let n5 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-color-set-v1",
        "template_id": "activated-mana-color-set-v1"
});
        let s5 = parse_activated_mana_color_set_v1_spec(6, &n5).expect("activated-mana-color-set-v1");
        assert_eq!(s5.handler_id, "activated-mana-color-set-v1");
        let n6 = json!({
        "op": "schedule_turn_opponent_graveyard_life_loss"
});
        let s6 = parse_schedule_turn_opponent_graveyard_life_loss_spec(6, &n6).expect("schedule_turn_opponent_graveyard_life_loss");
        assert_eq!(s6.op, "schedule_turn_opponent_graveyard_life_loss");
        let n7 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "cast.cost.modify",
        "handler_id": "public-fixed-spell-cost-modifier-v1",
        "template_id": "public-fixed-spell-cost-modifier-v1"
});
        let s7 = parse_public_fixed_spell_cost_modifier_v1_spec(6, &n7).expect("public-fixed-spell-cost-modifier-v1");
        assert_eq!(s7.handler_id, "public-fixed-spell-cost-modifier-v1");
        let n8 = json!({
        "op": "copy_stack_item",
        "permanent_spell_copy": {
                "kind": "nonlegendary",
                "schema_version": 1
        },
        "retain_targets_only": true,
        "stack": "$target.0"
});
        let s8 = parse_copy_stack_item_spec(6, &n8).expect("copy_stack_item");
        assert_eq!(s8.op, "copy_stack_item");
        let n9 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "fixed-hand-ninjutsu-grant-v1",
        "template_id": "fixed-hand-ninjutsu-grant-v1"
});
        let s9 = parse_fixed_hand_ninjutsu_grant_v1_spec(6, &n9).expect("fixed-hand-ninjutsu-grant-v1");
        assert_eq!(s9.handler_id, "fixed-hand-ninjutsu-grant-v1");
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "continuous",
        "handler_id": "printed-keyword-list-v1",
        "template_id": "printed-keyword-list-v1"
});
        let s10 = parse_printed_keyword_list_v1_spec(6, &n10).expect("printed-keyword-list-v1");
        assert_eq!(s10.handler_id, "printed-keyword-list-v1");
        let n11 = json!({
        "op": "morgue_burst_regrow_creature_deal_power_damage",
        "player": "$controller",
        "version": 1
});
        let s11 = parse_morgue_burst_regrow_creature_deal_power_dama_spec(6, &n11).expect("morgue_burst_regrow_creature_deal_power_damage");
        assert_eq!(s11.op, "morgue_burst_regrow_creature_deal_power_damage");
        let n12 = json!({
        "binding_id": "ability-exile:1f167182ea311689be7f4339",
        "cards": "$targets",
        "op": "linked_exile_return",
        "phase": "exile",
        "spec": {
                "batch_departure_scope": "two_target_lands",
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 7,
                "tapped": false,
                "timing": "linked_ability"
        }
});
        let s12 = parse_linked_exile_return_spec(6, &n12).expect("linked_exile_return");
        assert_eq!(s12.op, "linked_exile_return");
        let n13 = json!({
        "cost": {
                "declarations": [
                        "attack"
                ],
                "includes_planeswalkers": true,
                "mana": {
                        "GENERIC": 2
                },
                "printed_cost": "{2}",
                "scope": "source_controller",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-player-planeswalker-v1"
        },
        "op": "temporary_protected_attack_payment",
        "schema_version": 1
});
        let s13 = parse_temporary_protected_attack_payment_spec(6, &n13).expect("temporary_protected_attack_payment");
        assert_eq!(s13.op, "temporary_protected_attack_payment");
        let n14 = json!({
        "characteristics": {
                "colors": [],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Artifact Creature \u{2014} Borg"
        },
        "controller": "$controller",
        "name": "Borg Token",
        "op": "create_token",
        "quantity": 2
});
        let s14 = parse_create_token_spec(6, &n14).expect("create_token");
        assert_eq!(s14.op, "create_token");
        let n15 = json!({
        "card": "$target.0",
        "destination": "hand",
        "op": "move",
        "stack_spell_owner_hand_return": 1
});
        let s15 = parse_move_spec(6, &n15).expect("move");
        assert_eq!(s15.op, "move");
        let n16 = json!({
        "op": "proliferate_for_controlled_nontoken_arrivals",
        "player": "$controller"
});
        let s16 = parse_proliferate_for_controlled_nontoken_arrivals_spec(6, &n16).expect("proliferate_for_controlled_nontoken_arrivals");
        assert_eq!(s16.op, "proliferate_for_controlled_nontoken_arrivals");
        let n17 = json!({
        "controller": "$controller",
        "etb_or_attack_draw_exile_foretell_v1": {
                "draw_count": 1,
                "generic_reduction": 2,
                "schema_version": 1
        },
        "op": "etb_or_attack_draw_exile_foretell"
});
        let s17 = parse_etb_or_attack_draw_exile_foretell_spec(6, &n17).expect("etb_or_attack_draw_exile_foretell");
        assert_eq!(s17.op, "etb_or_attack_draw_exile_foretell");
        let n18 = json!({
        "controller": "$controller",
        "op": "delayed_trigger",
        "same_turn_life_gain_opponent_loss": 1
});
        let s18 = parse_delayed_trigger_spec(6, &n18).expect("delayed_trigger");
        assert_eq!(s18.op, "delayed_trigger");
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
        "choose_exiled_void_counter_card": {
                "schema_version": 1
        },
        "op": "choose_objects",
        "player": "$controller",
        "source": "$source"
});
        let s19 = parse_choose_objects_spec(6, &n19).expect("choose_objects");
        assert_eq!(s19.op, "choose_objects");
        let n20 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "zone-entry-optional-tapped-rad-v1",
        "template_id": "zone-entry-optional-tapped-rad-v1"
});
        let s20 = parse_zone_entry_optional_tapped_rad_v1_spec(6, &n20).expect("zone-entry-optional-tapped-rad-v1");
        assert_eq!(s20.handler_id, "zone-entry-optional-tapped-rad-v1");
        let n21 = json!({
        "characteristics": {
                "colors": [
                        "W",
                        "U",
                        "B",
                        "R",
                        "G"
                ],
                "keywords": [
                        "Flying",
                        "Vigilance",
                        "Trample",
                        "Lifelink",
                        "Haste"
                ],
                "power": "10",
                "toughness": "10",
                "type_line": "Legendary Token Artifact Creature \u{2014} Construct"
        },
        "linked_vehicle_token": 1,
        "name": "Mechtitan",
        "op": "create_token",
        "quantity": 1
});
        let s21 = parse_create_token_21_spec(6, &n21).expect("create_token");
        assert_eq!(s21.op, "create_token");
        let n22 = json!({
        "arrivals": "$context.library_land_arrivals",
        "graveyard_owner": "$context.owner",
        "op": "return_grouped_library_lands_tapped",
        "player": "$controller",
        "schema_version": 1
});
        let s22 = parse_return_grouped_library_lands_tapped_spec(6, &n22).expect("return_grouped_library_lands_tapped");
        assert_eq!(s22.op, "return_grouped_library_lands_tapped");
        let n23 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "cast.cost.modify",
        "handler_id": "self-spell-cost-public-reduction-v1",
        "template_id": "self-spell-cost-public-reduction-v1"
});
        let s23 = parse_self_spell_cost_public_reduction_v1_spec(6, &n23).expect("self-spell-cost-public-reduction-v1");
        assert_eq!(s23.handler_id, "self-spell-cost-public-reduction-v1");
        let n24 = json!({
        "count": 1,
        "op": "draw",
        "player": "$controller",
        "private": true
});
        let s24 = parse_draw_spec(6, &n24).expect("draw");
        assert_eq!(s24.op, "draw");
        let n25 = json!({
        "characteristics": {
                "colors": [
                        "W"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Ally"
        },
        "controller": "$controller",
        "controller_experience_token_quantity": 1,
        "name": "Ally Token",
        "op": "create_token",
        "quantity": 1
});
        let s25 = parse_create_token_25_spec(6, &n25).expect("create_token");
        assert_eq!(s25.op, "create_token");
        let n26 = json!({
        "controller": "$controller",
        "dies_create_token_upkeep_return_named_v1": {
                "grant_duration": "until_end_of_turn",
                "grant_keyword": "haste",
                "granted_condition": {
                        "active_player": "$source.controller",
                        "phase": "beginning",
                        "step": "upkeep"
                },
                "granted_event": "step.begin",
                "sacrifice_token": true,
                "schema_version": 1,
                "target_name_binding": "$source.card_name",
                "target_owner": "controller",
                "target_zone": "graveyard"
        },
        "op": "dies_create_token_with_upkeep_return_named",
        "token": {
                "characteristics": {
                        "colors": [
                                "R"
                        ],
                        "literal_token_name_version": 1,
                        "power": "0",
                        "toughness": "1",
                        "type_line": "Token Creature \u{2014} Elemental"
                },
                "name": "Elemental Token",
                "quantity": 1
        }
});
        let s26 = parse_dies_create_token_with_upkeep_return_named_spec(6, &n26).expect("dies_create_token_with_upkeep_return_named");
        assert_eq!(s26.op, "dies_create_token_with_upkeep_return_named");
        let n27 = json!({
        "characteristics": {
                "ability_fragments": [
                        {
                                "kind": "granted_triggered",
                                "value": {
                                        "ability_id": "trigger:front:n1:granted:token:1",
                                        "event": "creature.blocks",
                                        "label": "Whenever this token blocks a creature, that creature doesn't untap during its controller's next untap step.",
                                        "schema_version": 1,
                                        "semantic_key": "f36d3d87-5596-4c26-b8d0-f2979a166b57:trigger:front:n1:granted:token:1"
                                }
                        }
                ],
                "colors": [
                        "U"
                ],
                "literal_token_name_version": 1,
                "power": "0",
                "toughness": "2",
                "type_line": "Token Creature \u{2014} Illusion"
        },
        "controller": "$controller",
        "name": "Illusion Token",
        "op": "create_token",
        "quantity": 2
});
        let s27 = parse_create_token_27_spec(6, &n27).expect("create_token");
        assert_eq!(s27.op, "create_token");
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "zone.change",
        "handler_id": "intrinsic-entry-land-discard-v1",
        "template_id": "intrinsic-entry-land-discard-v1"
});
        let s28 = parse_intrinsic_entry_land_discard_v1_spec(6, &n28).expect("intrinsic-entry-land-discard-v1");
        assert_eq!(s28.handler_id, "intrinsic-entry-land-discard-v1");
        let n29 = json!({
        "left": "$source.zone_object",
        "op": "exchange_permanent_control",
        "right": "$target.0",
        "schema_version": 1,
        "scope": "source_and_creature"
});
        let s29 = parse_exchange_permanent_control_spec(6, &n29).expect("exchange_permanent_control");
        assert_eq!(s29.op, "exchange_permanent_control");
        let n30 = json!({
        "ability_id": "ability:ab2",
        "active_zone": "battlefield",
        "event": "activate",
        "handler_id": "activated-mana-restricted-fixed-output-v1",
        "template_id": "activated-mana-restricted-fixed-output-v1"
});
        let s30 = parse_activated_mana_restricted_fixed_output_v1_30_spec(6, &n30).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s30.handler_id, "activated-mana-restricted-fixed-output-v1");
        let n31 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "cast.cost",
        "handler_id": "single-positive-generic-x-kicker-v2",
        "template_id": "single-positive-generic-x-kicker-v2"
});
        let s31 = parse_single_positive_generic_x_kicker_v2_spec(6, &n31).expect("single-positive-generic-x-kicker-v2");
        assert_eq!(s31.handler_id, "single-positive-generic-x-kicker-v2");
        let n32 = json!({
        "binding_id": "blink:5beba273b9263a50cd07eae3",
        "cards": "$targets",
        "op": "linked_exile_return",
        "phase": "exile",
        "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 13,
                "tapped": false,
                "timing": "next_end_step"
        }
});
        let s32 = parse_linked_exile_return_32_spec(6, &n32).expect("linked_exile_return");
        assert_eq!(s32.op, "linked_exile_return");
        let n33 = json!({
        "damage_kind": "combat",
        "duration": "until_end_of_turn",
        "mode": "all",
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "subject": "*"
});
        let s33 = parse_create_damage_prevention_shield_spec(6, &n33).expect("create_damage_prevention_shield");
        assert_eq!(s33.op, "create_damage_prevention_shield");
        let n34 = json!({
        "op": "exile",
        "stack_spell_exile": {
                "schema_version": 1,
                "scope": "other_spells_then_all_abilities"
        }
});
        let s34 = parse_exile_spec(6, &n34).expect("exile");
        assert_eq!(s34.op, "exile");
        let n35 = json!({
        "amount": {
                "binding_id": null,
                "characteristic": "mana_value",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_cast_spell_mana_value",
                "schema_version": 8
        },
        "op": "lose_life",
        "player": "$controller"
});
        let s35 = parse_lose_life_spec(6, &n35).expect("lose_life");
        assert_eq!(s35.op, "lose_life");
        let n36 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "characteristics.evaluate",
        "handler_id": "continuous-fixed-public-state-characteristics-v1",
        "template_id": "continuous-fixed-public-state-characteristics-v1"
});
        let s36 = parse_continuous_fixed_public_state_characteristic_spec(6, &n36).expect("continuous-fixed-public-state-characteristics-v1");
        assert_eq!(s36.handler_id, "continuous-fixed-public-state-characteristics-v1");
    }

    #[test]
    fn parses_group_37_to_45() {
        let n37 = json!({
        "op": "choose_land_surplus_opponent",
        "player": "$controller"
});
        let s37 = parse_choose_land_surplus_opponent_spec(6, &n37).expect("choose_land_surplus_opponent");
        assert_eq!(s37.op, "choose_land_surplus_opponent");
        let n38 = json!({
        "op": "roll_d4_treasures_and_pass_control_right",
        "source": "$source"
});
        let s38 = parse_roll_d4_treasures_and_pass_control_right_spec(6, &n38).expect("roll_d4_treasures_and_pass_control_right");
        assert_eq!(s38.op, "roll_d4_treasures_and_pass_control_right");
        let n39 = json!({
        "controller": "$controller",
        "copy_batch": {
                "kind": "controller_creature_tokens",
                "schema_version": 6
        },
        "op": "create_token_batch"
});
        let s39 = parse_create_token_batch_spec(6, &n39).expect("create_token_batch");
        assert_eq!(s39.op, "create_token_batch");
        let n40 = json!({
        "cards": "$targets",
        "followup": {
                "outcome": "create_one_clue",
                "schema_version": 1,
                "scope": "up_to_one"
        },
        "maximum_targets": 1,
        "op": "exile_public_graveyard_targets"
});
        let s40 = parse_exile_public_graveyard_targets_spec(6, &n40).expect("exile_public_graveyard_targets");
        assert_eq!(s40.op, "exile_public_graveyard_targets");
        let n41 = json!({
        "ability_id": "static:front:n2",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "intrinsic-matching-companion-minimum-v1",
        "template_id": "intrinsic-matching-companion-minimum-v1"
});
        let s41 = parse_intrinsic_matching_companion_minimum_v1_spec(6, &n41).expect("intrinsic-matching-companion-minimum-v1");
        assert_eq!(s41.handler_id, "intrinsic-matching-companion-minimum-v1");
        let n42 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "all",
        "event": "continuous",
        "handler_id": "continuous-query-life-power-toughness-definition-v1",
        "template_id": "continuous-query-life-power-toughness-definition-v1"
});
        let s42 = parse_continuous_query_life_power_toughness_defini_spec(6, &n42).expect("continuous-query-life-power-toughness-definition-v1");
        assert_eq!(s42.handler_id, "continuous-query-life-power-toughness-definition-v1");
        let n43 = json!({
        "counter_if_controller_creature_count_greater_version": 1,
        "op": "counter_stack_target",
        "stack": "$target.0"
});
        let s43 = parse_counter_stack_target_spec(6, &n43).expect("counter_stack_target");
        assert_eq!(s43.op, "counter_stack_target");
        let n44 = json!({
        "ability_id": "static:front:n1",
        "active_zone": "battlefield",
        "event": "combat.declaration",
        "handler_id": "global-source-controller-block-v1",
        "template_id": "global-source-controller-block-v1"
});
        let s44 = parse_global_source_controller_block_v1_spec(6, &n44).expect("global-source-controller-block-v1");
        assert_eq!(s44.handler_id, "global-source-controller-block-v1");
        let n45 = json!({
        "card": "$target.0",
        "op": "grant_declaration_restriction_until_end_of_turn",
        "restriction": {
                "except_matching": false,
                "kind": "subtype",
                "quality": "wall",
                "schema_version": 1
        }
});
        let s45 = parse_grant_declaration_restriction_until_end_of_t_spec(6, &n45).expect("grant_declaration_restriction_until_end_of_turn");
        assert_eq!(s45.op, "grant_declaration_restriction_until_end_of_turn");
    }

}
