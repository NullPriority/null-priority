//! W8_HOOKLIST:
//! Additive Wave 8X-5 zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards whose `oracle_id` begins with hex
//! `0` or `1` (excluding `p2_*` and `card_level_only`), mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (slice `[135:180]`, 45/45 matched; see
//! `w8_reports/w8x_05_bulk_2_9_23.json`).
//!
//! Covered families (45 unique cards, tier `2_9`):
//!   1. `modification.cast-cost.targeted-fixed.v1` (`ModificationCastCostTargetedFixedV1Spec`) — Roadside Blowout (03008c7d-c738-473d-a968-1922b2899d1a)
//!   2. `repeat_player_turn_life_change` (`RepeatPlayerTurnLifeChangeSpec`) — Astarion, the Decadent (03048844-32bb-45a2-a754-73f75eaa4566)
//!   3. `reanimate` (`ReanimateSpec`) — Meren of Clan Nel Toth (0310dfdb-0498-488d-9f1a-279f8239e024)
//!   4. `surveil` (`SurveilSpec`) — Lydia Frye (0315f5e7-2867-428e-8e43-66dda0db57a0)
//!   5. `damage` (`DamageSpec`) — Jiwari, the Earth Aflame (03199a9e-3a52-42af-8027-50b455a054d4)
//!   6. `damage__031cfc7d` (`Damage031cfc7dSpec`) — Hired Claw (031cfc7d-8bda-454b-b88a-15d3f5fe47e2)
//!   7. `place_counters` (`PlaceCountersSpec`) — Blood Cultist (031ddf1e-afcf-4b09-8859-4df0f0ab5dcf)
//!   8. `self_zone_move` (`SelfZoneMoveSpec`) — Haunted Dead (03259490-a789-4f96-8c5b-b410425bdd02)
//!   9. `station` (`StationSpec`) — Wedgelight Rammer (03259ab0-caa8-4620-b070-127e2c712252)
//!  10. `grant_ability_fragment` (`GrantAbilityFragmentSpec`) — Summon: Primal Odin (032f59c3-9f47-4db3-a43c-065a99ed7efe)
//!  11. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Yew Spirit (0333cb81-5f44-4f31-9ee7-725e4f6af7b3)
//!  12. `p2_b6_51_engulfing_slagwurm` (`P2B651EngulfingSlagwurmSpec`) — Engulfing Slagwurm (0340cfcb-fc96-40d2-8175-31a0093615bb)
//!  13. `offer_modular_counter_transfer` (`OfferModularCounterTransferSpec`) — Arcbound Wanderer (03436524-197a-4941-a2a1-c7c4b71c4709)
//!  14. `apply_source_characteristics_until_end_of_turn__0347b8b7` (`ApplySourceCharacteristicsUntilEndOfTurn0347b8b7Spec`) — Junk Jet (0347b8b7-0553-4a1f-9677-ad730470c345)
//!  15. `put_card_from_hand` (`PutCardFromHandSpec`) — Curzon Dax, Bound by Blood (035bee4c-6f79-4123-9b6c-feba190052e8)
//!  16. `tap` (`TapSpec`) — Locked in the Cemetery (035f0aae-9c23-4b22-8c87-0d66b84b7962)
//!  17. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) — Frostpeak Yeti (0363363b-a538-4cf6-ae6b-6b45cdabd99a)
//!  18. `damage_fixed_set` (`DamageFixedSetSpec`) — Conduct Electricity (0369627e-3b83-4e5b-a8af-a99f944443b3)
//!  19. `set_public_tap_state` (`SetPublicTapStateSpec`) — Karlach, Fury of Avernus (037355be-71e7-4866-80a6-80352c304970)
//!  20. `earthbend_land` (`EarthbendLandSpec`) — Earth Village Ruffians (0380e99c-18f9-4472-8223-bb208e5f0963)
//!  21. `apply_source_characteristics_until_end_of_turn__0389b48a` (`ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpec`) — Strength of Will (0389b48a-e64c-44fb-8a41-fd571cba237c)
//!  22. `casting.cost.offering.v1` (`CastingCostOfferingV1Spec`) — Patron of the Nezumi (038a8b6b-4529-4e06-bdff-9ee7ba291776)
//!  23. `place_counters_on_set` (`PlaceCountersOnSetSpec`) — Black Sun's Zenith (038c0165-32b6-4e81-8180-604b49905207)
//!  24. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) — Flywheel Racer (0399b932-2a59-471c-828e-2b16614e0dae)
//!  25. `gain_control` (`GainControlSpec`) — Unwilling Recruit (03a0f7ac-de8a-43cf-be15-07d31e9d6188)
//!  26. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Sanguine Spy (03af4b10-900e-4013-bd5d-dd8d132d50fb)
//!  27. `continuous.keyword.other-spider-riot-grant.v1` (`ContinuousKeywordOtherSpiderRiotGrantV1Spec`) — Spider-Punk (03bf7a90-78c1-4e83-8553-e22d85e49876)
//!  28. `exile_all` (`ExileAllSpec`) — Appa, Steadfast Guardian (03c141ca-11e4-4927-a6bd-980ee1203c73)
//!  29. `create_token` (`CreateTokenSpec`) — Baffling End (03c35670-84ac-4825-b395-cefb76ceb89a)
//!  30. `create_damage_redirection` (`CreateDamageRedirectionSpec`) — Heroic Sacrifice (03c47f1c-02a7-428c-a126-9e85325ebc71)
//!  31. `casting.payment.grant.convoke.v1` (`CastingPaymentGrantConvokeV1Spec`) — Party Thrasher (03cd7583-d054-4359-8c94-7776c54198ed)
//!  32. `replacement.zone.linked-card-type.v1` (`ReplacementZoneLinkedCardTypeV1Spec`) — Stenn, Paranoid Partisan (03d2d7dd-54b6-469e-8b1c-c48db8cc0925)
//!  33. `tap__03d32ace` (`Tap03d32aceSpec`) — Freed from the Real (03d32ace-dd99-48c6-bcae-9b915d041aef)
//!  34. `put_graveyard_targets_in_library` (`PutGraveyardTargetsInLibrarySpec`) — Misinformation (03dc8820-ec10-42c1-8200-d323cfcbf2b0)
//!  35. `continuous.characteristics.fixed-public-state.v2` (`ContinuousCharacteristicsFixedPublicStateV2Spec`) — Rune of Sustenance (03ea5632-7d90-4390-8df7-686f63f6b1a3)
//!  36. `mill` (`MillSpec`) — Mesmeric Orb (03efb4f3-b8e2-4441-824f-886dc40712c4)
//!  37. `grant_turn_spell_source_color_protection` (`GrantTurnSpellSourceColorProtectionSpec`) — Autumn's Veil (03f5946b-e000-4b39-a49f-1c31668b51bd)
//!  38. `copy_until_end_of_turn` (`CopyUntilEndOfTurnSpec`) — The Mycosynth Gardens (03f5c566-825c-4c46-9c01-a2f9b1e70a13)
//!  39. `damage__03f96c23` (`Damage03f96c23Spec`) — Meteor Storm (03f96c23-de0b-4b85-81f8-febc850aa621)
//!  40. `life` (`LifeSpec`) — Miren, the Moaning Well (03fe19bb-8e22-4030-8299-2ddd2d5a7eb2)
//!  41. `populate` (`PopulateSpec`) — Rootborn Defenses (04046ae4-5c51-434b-930c-f3b1d348bf4b)
//!  42. `life__0406a534` (`Life0406a534Spec`) — Mourning Thrull (0406a534-c69c-40bb-801f-228a662ac1a2)
//!  43. `search` (`SearchSpec`) — Lore Weaver (040f6f11-7fbe-4635-b935-442e41f1e704)
//!  44. `continuous.anthem.fixed-query.v2` (`ContinuousAnthemFixedQueryV2Spec`) — Gravitational Shift (0411aead-9f77-435d-a343-635f23221cf7)
//!  45. `place_counters__04120095` (`PlaceCounters04120095Spec`) — Brighthearth Banneret (04120095-74a5-4284-bfba-aeb0b509dc84)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_23;`
//! 2. In `instructions.rs` opcode/event/handler dispatch when `ctx.schema_version >= 6`,
//!    route each family above to `super::w8_bulk_2_9_23::dispatch_w8_bulk_2_9_23`
//!    or its individual `parse_<family>_spec(ctx.schema_version, node)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_23_SCHEMA_VERSION: u16 = 6;

const K01_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K02_REPEAT_PLAYER_TURN_LIFE_CHANGE_EXACT_KEYS: &[&str] = &["mode", "op", "player", "schema_version"];
const K03_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "own_graveyard_experience_threshold", "tapped"];
const K04_SURVEIL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K05_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K06_DAMAGE_031CFC7D_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K07_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K08_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K09_STATION_EXACT_KEYS: &[&str] = &["amount", "card", "op", "source"];
const K10_GRANT_ABILITY_FRAGMENT_EXACT_KEYS: &[&str] = &["fragment", "op", "schema_version", "source"];
const K11_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K12_P2_B6_51_ENGULFING_SLAGWURM_EXACT_KEYS: &[&str] = &["op", "p2_b6_51_version", "player"];
const K13_OFFER_MODULAR_COUNTER_TRANSFER_EXACT_KEYS: &[&str] = &["amount", "card", "counter_snapshot", "op", "player", "rule_id", "source"];
const K14_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_0347B8B7_EXACT_KEYS: &[&str] = &["card", "factor", "op", "schema_version", "stat"];
const K15_PUT_CARD_FROM_HAND_EXACT_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const K16_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K17_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];
const K18_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const K19_SET_PUBLIC_TAP_STATE_EXACT_KEYS: &[&str] = &["extra_combat_after_untap", "op", "tapped"];
const K20_EARTHBEND_LAND_EXACT_KEYS: &[&str] = &["amount", "op", "target"];
const K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_0389B48A_EXACT_KEYS: &[&str] = &["ability_fragments", "card", "exclude_source", "keywords", "op", "printed_only", "schema_version"];
const K22_CASTING_COST_OFFERING_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "offering", "requires_complete_card_program", "schema_version"];
const K23_PLACE_COUNTERS_ON_SET_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "set", "source"];
const K24_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K25_GAIN_CONTROL_EXACT_KEYS: &[&str] = &["card", "controller", "duration", "op", "source"];
const K26_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const K27_CONTINUOUS_KEYWORD_OTHER_SPIDER_RIOT_GRANT_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K28_EXILE_ALL_EXACT_KEYS: &[&str] = &["airbend_selected_permanents", "cards", "op"];
const K29_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "name", "op", "quantity", "target"];
const K30_CREATE_DAMAGE_REDIRECTION_EXACT_KEYS: &[&str] = &["consume_on_application", "controller_damage_redirection", "destination", "op", "source"];
const K31_CASTING_PAYMENT_GRANT_CONVOKE_V1_EXACT_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const K32_REPLACEMENT_ZONE_LINKED_CARD_TYPE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K33_TAP_03D32ACE_EXACT_KEYS: &[&str] = &["card", "op"];
const K34_PUT_GRAVEYARD_TARGETS_IN_LIBRARY_EXACT_KEYS: &[&str] = &["cards", "op", "position", "scope"];
const K35_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V2_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K36_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K37_GRANT_TURN_SPELL_SOURCE_COLOR_PROTECTION_EXACT_KEYS: &[&str] = &["colors", "op", "player", "schema_version"];
const K38_COPY_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["announced_artifact_copy_version", "op", "source", "target"];
const K39_DAMAGE_03F96C23_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K40_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K41_POPULATE_EXACT_KEYS: &[&str] = &["op"];
const K42_LIFE_0406A534_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K43_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "optional", "searching_player", "selector", "shuffle_after", "zone"];
const K44_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K45_PLACE_COUNTERS_04120095_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_23_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label}: requires schema_version >= {MIN_W8_BULK_2_9_23_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1SpecModifierTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub mana_value: i64,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1SpecModifier {
    pub generic: i64,
    pub schema_version: i64,
    pub subject: String,
    pub target_schema: ModificationCastCostTargetedFixedV1SpecModifierTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ModificationCastCostTargetedFixedV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatPlayerTurnLifeChangeSpec {
    pub mode: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpecOwnGraveyardExperienceThreshold {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub own_graveyard_experience_threshold: ReanimateSpecOwnGraveyardExperienceThreshold,
    pub tapped: bool,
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
pub struct DamageSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: DamageSpecAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage031cfc7dSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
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
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StationSpec {
    pub amount: String,
    pub card: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAbilityFragmentSpecFragmentValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAbilityFragmentSpecFragment {
    pub kind: String,
    pub value: GrantAbilityFragmentSpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantAbilityFragmentSpec {
    pub fragment: GrantAbilityFragmentSpecFragment,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecPower {
    pub binding_id: String,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecToughness {
    pub binding_id: String,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurnSpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurnSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B651EngulfingSlagwurmSpec {
    pub op: String,
    pub p2_b6_51_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferModularCounterTransferSpec {
    pub amount: String,
    pub card: String,
    pub counter_snapshot: String,
    pub op: String,
    pub player: String,
    pub rule_id: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn0347b8b7SpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn0347b8b7Spec {
    pub card: ApplySourceCharacteristicsUntilEndOfTurn0347b8b7SpecCard,
    pub factor: i64,
    pub op: String,
    pub schema_version: i64,
    pub stat: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpecQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub commander: Option<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_supertypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub mana_value_max: i64,
    pub minimum_color_count: Option<Value>,
    pub numeric_characteristic: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: bool,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpec {
    pub op: String,
    pub player: String,
    pub query: PutCardFromHandSpecQuery,
    pub tapped: bool,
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
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub restriction: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpecFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_role_damage: DamageFixedSetSpecFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetPublicTapStateSpecExtraCombatAfterUntap {
    pub first_combat_attacking_creatures_first_strike: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetPublicTapStateSpec {
    pub extra_combat_after_untap: SetPublicTapStateSpecExtraCombatAfterUntap,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EarthbendLandSpec {
    pub amount: i64,
    pub op: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpecAbilityFragmentsItemValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpecAbilityFragmentsItem {
    pub kind: String,
    pub value: ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpecAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpec {
    pub ability_fragments: Vec<ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpecAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<String>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCostOfferingV1SpecOffering {
    pub schema_version: i64,
    pub subtype: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCostOfferingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub offering: CastingCostOfferingV1SpecOffering,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpecSetQuery {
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
pub struct PlaceCountersOnSetSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: PlaceCountersOnSetSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpec {
    pub amount: PlaceCountersOnSetSpecAmount,
    pub counter: String,
    pub op: String,
    pub set: PlaceCountersOnSetSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityActivationConditionsItemConditionPredicate {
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityActivationConditionsItemCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: AbilityActivatedManaFixedOutputV1SpecAbilityActivationConditionsItemConditionPredicate,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityActivationConditionsItem {
    pub condition: AbilityActivatedManaFixedOutputV1SpecAbilityActivationConditionsItemCondition,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<AbilityActivatedManaFixedOutputV1SpecAbilityActivationConditionsItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV1SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: AbilityActivatedManaFixedOutputV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GainControlSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub op: String,
    pub source: String,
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
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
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
pub struct ContinuousKeywordOtherSpiderRiotGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileAllSpec {
    pub airbend_selected_permanents: i64,
    pub cards: String,
    pub op: String,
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
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamageRedirectionSpec {
    pub consume_on_application: bool,
    pub controller_damage_redirection: String,
    pub destination: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingPaymentGrantConvokeV1SpecGrantPredicate {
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
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingPaymentGrantConvokeV1SpecGrant {
    pub kind: String,
    pub origin: String,
    pub predicate: CastingPaymentGrantConvokeV1SpecGrantPredicate,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingPaymentGrantConvokeV1Spec {
    pub event: String,
    pub grant: CastingPaymentGrantConvokeV1SpecGrant,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneLinkedCardTypeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Tap03d32aceSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Tap03d32aceSpec {
    pub card: Tap03d32aceSpecCard,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutGraveyardTargetsInLibrarySpec {
    pub cards: String,
    pub op: String,
    pub position: String,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2SpecModifierAddAbilityFragmentsItemValue {
    pub event: String,
    pub grant_timestamp: Option<Value>,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: ContinuousCharacteristicsFixedPublicStateV2SpecModifierAddAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2SpecModifier {
    pub add_abilities: Vec<Value>,
    pub add_ability_fragments: Vec<ContinuousCharacteristicsFixedPublicStateV2SpecModifierAddAbilityFragmentsItem>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2SpecSourceConditionPredicate {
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
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2SpecSourceCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: ContinuousCharacteristicsFixedPublicStateV2SpecSourceConditionPredicate,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2SpecTarget {
    pub exclude_source: bool,
    pub kind: String,
    pub predicate: Option<Value>,
    pub target_controller: Option<Value>,
    pub types_all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedPublicStateV2SpecModifier,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsFixedPublicStateV2SpecSourceCondition,
    pub target: ContinuousCharacteristicsFixedPublicStateV2SpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecPlayer {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub op: String,
    pub player: MillSpecPlayer,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTurnSpellSourceColorProtectionSpec {
    pub colors: Vec<String>,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyUntilEndOfTurnSpec {
    pub announced_artifact_copy_version: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage03f96c23Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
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
pub struct PopulateSpec {
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life0406a534SpecDelta {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Life0406a534Spec {
    pub delta: Life0406a534SpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecSelector {
    pub names: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub optional: bool,
    pub searching_player: String,
    pub selector: SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2SpecConditionPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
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
pub struct ContinuousAnthemFixedQueryV2SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAnthemFixedQueryV2SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2SpecModifier {
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2Spec {
    pub condition: ContinuousAnthemFixedQueryV2SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAnthemFixedQueryV2SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters04120095Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (45 families)
// ---------------------------------------------------------------------------

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::modification.cast-cost.targeted-fixed.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::modification.cast-cost.targeted-fixed.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::modification.cast-cost.targeted-fixed.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("modification.cast-cost.targeted-fixed.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::modification.cast-cost.targeted-fixed.v1: expected `handler_id` == 'modification.cast-cost.targeted-fixed.v1', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::modification.cast-cost.targeted-fixed.v1: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_repeat_player_turn_life_change_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RepeatPlayerTurnLifeChangeSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::repeat_player_turn_life_change")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::repeat_player_turn_life_change: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_REPEAT_PLAYER_TURN_LIFE_CHANGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::repeat_player_turn_life_change: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_REPEAT_PLAYER_TURN_LIFE_CHANGE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("repeat_player_turn_life_change") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::repeat_player_turn_life_change: expected `op` == 'repeat_player_turn_life_change', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::repeat_player_turn_life_change: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::reanimate")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_REANIMATE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("reanimate") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::reanimate: expected `op` == 'reanimate', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::reanimate: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_surveil_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SurveilSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::surveil")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::surveil: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_SURVEIL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::surveil: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_SURVEIL_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("surveil") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::surveil: expected `op` == 'surveil', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::surveil: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::damage")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("damage") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage: expected `op` == 'damage', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::damage: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_damage_031cfc7d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage031cfc7dSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::damage__031cfc7d")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::damage__031cfc7d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_DAMAGE_031CFC7D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage__031cfc7d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_DAMAGE_031CFC7D_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("damage") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage__031cfc7d: expected `op` == 'damage', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::damage__031cfc7d: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("place_counters") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters: expected `op` == 'place_counters', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_self_zone_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::self_zone_move")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::self_zone_move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::self_zone_move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_SELF_ZONE_MOVE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("self_zone_move") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::self_zone_move: expected `op` == 'self_zone_move', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::self_zone_move: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_station_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<StationSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::station")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::station: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_STATION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::station: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_STATION_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("station") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::station: expected `op` == 'station', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::station: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_grant_ability_fragment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantAbilityFragmentSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::grant_ability_fragment")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::grant_ability_fragment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_GRANT_ABILITY_FRAGMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_ability_fragment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_GRANT_ABILITY_FRAGMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("grant_ability_fragment") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_ability_fragment: expected `op` == 'grant_ability_fragment', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_ability_fragment: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn: expected `op` == 'apply_source_characteristics_until_end_of_turn', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_p2_b6_51_engulfing_slagwurm_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B651EngulfingSlagwurmSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::p2_b6_51_engulfing_slagwurm")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::p2_b6_51_engulfing_slagwurm: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_P2_B6_51_ENGULFING_SLAGWURM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::p2_b6_51_engulfing_slagwurm: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_P2_B6_51_ENGULFING_SLAGWURM_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("p2_b6_51_engulfing_slagwurm") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::p2_b6_51_engulfing_slagwurm: expected `op` == 'p2_b6_51_engulfing_slagwurm', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::p2_b6_51_engulfing_slagwurm: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_offer_modular_counter_transfer_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferModularCounterTransferSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::offer_modular_counter_transfer")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::offer_modular_counter_transfer: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_OFFER_MODULAR_COUNTER_TRANSFER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::offer_modular_counter_transfer: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_OFFER_MODULAR_COUNTER_TRANSFER_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("offer_modular_counter_transfer") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::offer_modular_counter_transfer: expected `op` == 'offer_modular_counter_transfer', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::offer_modular_counter_transfer: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_0347b8b7_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn0347b8b7Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0347b8b7")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0347b8b7: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_0347B8B7_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0347b8b7: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_0347B8B7_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0347b8b7: expected `op` == 'apply_source_characteristics_until_end_of_turn', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0347b8b7: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_put_card_from_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PutCardFromHandSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::put_card_from_hand")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::put_card_from_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_PUT_CARD_FROM_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::put_card_from_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_PUT_CARD_FROM_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("put_card_from_hand") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::put_card_from_hand: expected `op` == 'put_card_from_hand', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::put_card_from_hand: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_tap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::tap")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::tap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_TAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::tap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_TAP_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("tap") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::tap: expected `op` == 'tap', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::tap: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::grant_declaration_restriction_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::grant_declaration_restriction_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_declaration_restriction_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("grant_declaration_restriction_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_declaration_restriction_until_end_of_turn: expected `op` == 'grant_declaration_restriction_until_end_of_turn', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_declaration_restriction_until_end_of_turn: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_damage_fixed_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSetSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::damage_fixed_set")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::damage_fixed_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage_fixed_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_DAMAGE_FIXED_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("damage_fixed_set") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage_fixed_set: expected `op` == 'damage_fixed_set', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::damage_fixed_set: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_set_public_tap_state_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SetPublicTapStateSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::set_public_tap_state")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::set_public_tap_state: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_SET_PUBLIC_TAP_STATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::set_public_tap_state: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_SET_PUBLIC_TAP_STATE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("set_public_tap_state") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::set_public_tap_state: expected `op` == 'set_public_tap_state', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::set_public_tap_state: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_earthbend_land_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EarthbendLandSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::earthbend_land")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::earthbend_land: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_EARTHBEND_LAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::earthbend_land: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_EARTHBEND_LAND_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("earthbend_land") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::earthbend_land: expected `op` == 'earthbend_land', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::earthbend_land: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_0389b48a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0389b48a")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0389b48a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_0389B48A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0389b48a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_0389B48A_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0389b48a: expected `op` == 'apply_source_characteristics_until_end_of_turn', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::apply_source_characteristics_until_end_of_turn__0389b48a: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_casting_cost_offering_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingCostOfferingV1Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::casting.cost.offering.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::casting.cost.offering.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_CASTING_COST_OFFERING_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::casting.cost.offering.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_CASTING_COST_OFFERING_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("casting.cost.offering.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::casting.cost.offering.v1: expected `handler_id` == 'casting.cost.offering.v1', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::casting.cost.offering.v1: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_place_counters_on_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersOnSetSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::place_counters_on_set")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::place_counters_on_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_PLACE_COUNTERS_ON_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters_on_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_PLACE_COUNTERS_ON_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("place_counters_on_set") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters_on_set: expected `op` == 'place_counters_on_set', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters_on_set: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::ability.activated.mana.fixed-output.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::ability.activated.mana.fixed-output.v1: expected `handler_id` == 'ability.activated.mana.fixed-output.v1', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::ability.activated.mana.fixed-output.v1: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_gain_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GainControlSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::gain_control")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::gain_control: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_GAIN_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::gain_control: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_GAIN_CONTROL_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("gain_control") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::gain_control: expected `op` == 'gain_control', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::gain_control: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::offer_optional_mana_payment")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("offer_optional_mana_payment") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::offer_optional_mana_payment: expected `op` == 'offer_optional_mana_payment', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::offer_optional_mana_payment: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_continuous_keyword_other_spider_riot_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousKeywordOtherSpiderRiotGrantV1Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::continuous.keyword.other-spider-riot-grant.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::continuous.keyword.other-spider-riot-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_CONTINUOUS_KEYWORD_OTHER_SPIDER_RIOT_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.keyword.other-spider-riot-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_CONTINUOUS_KEYWORD_OTHER_SPIDER_RIOT_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("continuous.keyword.other-spider-riot-grant.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.keyword.other-spider-riot-grant.v1: expected `handler_id` == 'continuous.keyword.other-spider-riot-grant.v1', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.keyword.other-spider-riot-grant.v1: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_exile_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileAllSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::exile_all")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::exile_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_EXILE_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::exile_all: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_EXILE_ALL_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("exile_all") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::exile_all: expected `op` == 'exile_all', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::exile_all: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::create_token")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("create_token") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::create_token: expected `op` == 'create_token', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::create_token: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_create_damage_redirection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateDamageRedirectionSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::create_damage_redirection")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::create_damage_redirection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_CREATE_DAMAGE_REDIRECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::create_damage_redirection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_CREATE_DAMAGE_REDIRECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("create_damage_redirection") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::create_damage_redirection: expected `op` == 'create_damage_redirection', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::create_damage_redirection: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_casting_payment_grant_convoke_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingPaymentGrantConvokeV1Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::casting.payment.grant.convoke.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::casting.payment.grant.convoke.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_CASTING_PAYMENT_GRANT_CONVOKE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::casting.payment.grant.convoke.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_CASTING_PAYMENT_GRANT_CONVOKE_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("casting.payment.grant.convoke.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::casting.payment.grant.convoke.v1: expected `handler_id` == 'casting.payment.grant.convoke.v1', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::casting.payment.grant.convoke.v1: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_replacement_zone_linked_card_type_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneLinkedCardTypeV1Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::replacement.zone.linked-card-type.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::replacement.zone.linked-card-type.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_REPLACEMENT_ZONE_LINKED_CARD_TYPE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::replacement.zone.linked-card-type.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_REPLACEMENT_ZONE_LINKED_CARD_TYPE_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("replacement.zone.linked-card-type.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::replacement.zone.linked-card-type.v1: expected `handler_id` == 'replacement.zone.linked-card-type.v1', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::replacement.zone.linked-card-type.v1: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_tap_03d32ace_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Tap03d32aceSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::tap__03d32ace")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::tap__03d32ace: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_TAP_03D32ACE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::tap__03d32ace: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_TAP_03D32ACE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("tap") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::tap__03d32ace: expected `op` == 'tap', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::tap__03d32ace: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_put_graveyard_targets_in_library_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PutGraveyardTargetsInLibrarySpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::put_graveyard_targets_in_library")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::put_graveyard_targets_in_library: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_PUT_GRAVEYARD_TARGETS_IN_LIBRARY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::put_graveyard_targets_in_library: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_PUT_GRAVEYARD_TARGETS_IN_LIBRARY_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("put_graveyard_targets_in_library") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::put_graveyard_targets_in_library: expected `op` == 'put_graveyard_targets_in_library', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::put_graveyard_targets_in_library: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_continuous_characteristics_fixed_public_state_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV2Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::continuous.characteristics.fixed-public-state.v2")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::continuous.characteristics.fixed-public-state.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.characteristics.fixed-public-state.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("continuous.characteristics.fixed-public-state.v2") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.characteristics.fixed-public-state.v2: expected `handler_id` == 'continuous.characteristics.fixed-public-state.v2', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.characteristics.fixed-public-state.v2: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::mill")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("mill") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::mill: expected `op` == 'mill', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::mill: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_grant_turn_spell_source_color_protection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantTurnSpellSourceColorProtectionSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::grant_turn_spell_source_color_protection")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::grant_turn_spell_source_color_protection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_GRANT_TURN_SPELL_SOURCE_COLOR_PROTECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_turn_spell_source_color_protection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_GRANT_TURN_SPELL_SOURCE_COLOR_PROTECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("grant_turn_spell_source_color_protection") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_turn_spell_source_color_protection: expected `op` == 'grant_turn_spell_source_color_protection', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::grant_turn_spell_source_color_protection: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_copy_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CopyUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::copy_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::copy_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_COPY_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::copy_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_COPY_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("copy_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::copy_until_end_of_turn: expected `op` == 'copy_until_end_of_turn', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::copy_until_end_of_turn: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_damage_03f96c23_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage03f96c23Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::damage__03f96c23")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::damage__03f96c23: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_DAMAGE_03F96C23_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage__03f96c23: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_DAMAGE_03F96C23_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("damage") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::damage__03f96c23: expected `op` == 'damage', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::damage__03f96c23: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::life")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("life") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::life: expected `op` == 'life', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::life: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_populate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PopulateSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::populate")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::populate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_POPULATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::populate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_POPULATE_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("populate") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::populate: expected `op` == 'populate', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::populate: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_life_0406a534_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Life0406a534Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::life__0406a534")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::life__0406a534: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_LIFE_0406A534_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::life__0406a534: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_LIFE_0406A534_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("life") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::life__0406a534: expected `op` == 'life', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::life__0406a534: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchSpec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::search")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::search: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::search: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_SEARCH_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("search") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::search: expected `op` == 'search', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::search: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_continuous_anthem_fixed_query_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAnthemFixedQueryV2Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::continuous.anthem.fixed-query.v2")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::continuous.anthem.fixed-query.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.anthem.fixed-query.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("handler_id").and_then(Value::as_str);
    if tag_value != Some("continuous.anthem.fixed-query.v2") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.anthem.fixed-query.v2: expected `handler_id` == 'continuous.anthem.fixed-query.v2', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::continuous.anthem.fixed-query.v2: invalid typed spec: {err}"
        ))
    })
}

pub fn parse_place_counters_04120095_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters04120095Spec> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23::place_counters__04120095")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_23::place_counters__04120095: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_PLACE_COUNTERS_04120095_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters__04120095: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_PLACE_COUNTERS_04120095_EXACT_KEYS
        )));
    }
    let tag_value = obj.get("op").and_then(Value::as_str);
    if tag_value != Some("place_counters") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters__04120095: expected `op` == 'place_counters', got {tag_value:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_23::place_counters__04120095: invalid typed spec: {err}"
        ))
    })
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
pub enum W8Bulk2923Spec {
    ModificationCastCostTargetedFixedV1(ModificationCastCostTargetedFixedV1Spec),
    RepeatPlayerTurnLifeChange(RepeatPlayerTurnLifeChangeSpec),
    Reanimate(ReanimateSpec),
    Surveil(SurveilSpec),
    Damage(DamageSpec),
    Damage031cfc7d(Damage031cfc7dSpec),
    PlaceCounters(PlaceCountersSpec),
    SelfZoneMove(SelfZoneMoveSpec),
    Station(StationSpec),
    GrantAbilityFragment(GrantAbilityFragmentSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    P2B651EngulfingSlagwurm(P2B651EngulfingSlagwurmSpec),
    OfferModularCounterTransfer(OfferModularCounterTransferSpec),
    ApplySourceCharacteristicsUntilEndOfTurn0347b8b7(ApplySourceCharacteristicsUntilEndOfTurn0347b8b7Spec),
    PutCardFromHand(PutCardFromHandSpec),
    Tap(TapSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    DamageFixedSet(DamageFixedSetSpec),
    SetPublicTapState(SetPublicTapStateSpec),
    EarthbendLand(EarthbendLandSpec),
    ApplySourceCharacteristicsUntilEndOfTurn0389b48a(ApplySourceCharacteristicsUntilEndOfTurn0389b48aSpec),
    CastingCostOfferingV1(CastingCostOfferingV1Spec),
    PlaceCountersOnSet(PlaceCountersOnSetSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    GainControl(GainControlSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ContinuousKeywordOtherSpiderRiotGrantV1(ContinuousKeywordOtherSpiderRiotGrantV1Spec),
    ExileAll(ExileAllSpec),
    CreateToken(CreateTokenSpec),
    CreateDamageRedirection(CreateDamageRedirectionSpec),
    CastingPaymentGrantConvokeV1(CastingPaymentGrantConvokeV1Spec),
    ReplacementZoneLinkedCardTypeV1(ReplacementZoneLinkedCardTypeV1Spec),
    Tap03d32ace(Tap03d32aceSpec),
    PutGraveyardTargetsInLibrary(PutGraveyardTargetsInLibrarySpec),
    ContinuousCharacteristicsFixedPublicStateV2(ContinuousCharacteristicsFixedPublicStateV2Spec),
    Mill(MillSpec),
    GrantTurnSpellSourceColorProtection(GrantTurnSpellSourceColorProtectionSpec),
    CopyUntilEndOfTurn(CopyUntilEndOfTurnSpec),
    Damage03f96c23(Damage03f96c23Spec),
    Life(LifeSpec),
    Populate(PopulateSpec),
    Life0406a534(Life0406a534Spec),
    Search(SearchSpec),
    ContinuousAnthemFixedQueryV2(ContinuousAnthemFixedQueryV2Spec),
    PlaceCounters04120095(PlaceCounters04120095Spec),
}

pub fn dispatch_w8_bulk_2_9_23(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2923Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_23")?;
    match family_key {
        "modification.cast-cost.targeted-fixed.v1" => Ok(Some(W8Bulk2923Spec::ModificationCastCostTargetedFixedV1(parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version, value)?))),
        "repeat_player_turn_life_change" => Ok(Some(W8Bulk2923Spec::RepeatPlayerTurnLifeChange(parse_repeat_player_turn_life_change_spec(schema_version, value)?))),
        "reanimate" => Ok(Some(W8Bulk2923Spec::Reanimate(parse_reanimate_spec(schema_version, value)?))),
        "surveil" => Ok(Some(W8Bulk2923Spec::Surveil(parse_surveil_spec(schema_version, value)?))),
        "damage" => Ok(Some(W8Bulk2923Spec::Damage(parse_damage_spec(schema_version, value)?))),
        "damage__031cfc7d" => Ok(Some(W8Bulk2923Spec::Damage031cfc7d(parse_damage_031cfc7d_spec(schema_version, value)?))),
        "place_counters" => Ok(Some(W8Bulk2923Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?))),
        "self_zone_move" => Ok(Some(W8Bulk2923Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, value)?))),
        "station" => Ok(Some(W8Bulk2923Spec::Station(parse_station_spec(schema_version, value)?))),
        "grant_ability_fragment" => Ok(Some(W8Bulk2923Spec::GrantAbilityFragment(parse_grant_ability_fragment_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2923Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "p2_b6_51_engulfing_slagwurm" => Ok(Some(W8Bulk2923Spec::P2B651EngulfingSlagwurm(parse_p2_b6_51_engulfing_slagwurm_spec(schema_version, value)?))),
        "offer_modular_counter_transfer" => Ok(Some(W8Bulk2923Spec::OfferModularCounterTransfer(parse_offer_modular_counter_transfer_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn__0347b8b7" => Ok(Some(W8Bulk2923Spec::ApplySourceCharacteristicsUntilEndOfTurn0347b8b7(parse_apply_source_characteristics_until_end_of_turn_0347b8b7_spec(schema_version, value)?))),
        "put_card_from_hand" => Ok(Some(W8Bulk2923Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, value)?))),
        "tap" => Ok(Some(W8Bulk2923Spec::Tap(parse_tap_spec(schema_version, value)?))),
        "grant_declaration_restriction_until_end_of_turn" => Ok(Some(W8Bulk2923Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, value)?))),
        "damage_fixed_set" => Ok(Some(W8Bulk2923Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?))),
        "set_public_tap_state" => Ok(Some(W8Bulk2923Spec::SetPublicTapState(parse_set_public_tap_state_spec(schema_version, value)?))),
        "earthbend_land" => Ok(Some(W8Bulk2923Spec::EarthbendLand(parse_earthbend_land_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn__0389b48a" => Ok(Some(W8Bulk2923Spec::ApplySourceCharacteristicsUntilEndOfTurn0389b48a(parse_apply_source_characteristics_until_end_of_turn_0389b48a_spec(schema_version, value)?))),
        "casting.cost.offering.v1" => Ok(Some(W8Bulk2923Spec::CastingCostOfferingV1(parse_casting_cost_offering_v1_spec(schema_version, value)?))),
        "place_counters_on_set" => Ok(Some(W8Bulk2923Spec::PlaceCountersOnSet(parse_place_counters_on_set_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2923Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "gain_control" => Ok(Some(W8Bulk2923Spec::GainControl(parse_gain_control_spec(schema_version, value)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2923Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?))),
        "continuous.keyword.other-spider-riot-grant.v1" => Ok(Some(W8Bulk2923Spec::ContinuousKeywordOtherSpiderRiotGrantV1(parse_continuous_keyword_other_spider_riot_grant_v1_spec(schema_version, value)?))),
        "exile_all" => Ok(Some(W8Bulk2923Spec::ExileAll(parse_exile_all_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2923Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "create_damage_redirection" => Ok(Some(W8Bulk2923Spec::CreateDamageRedirection(parse_create_damage_redirection_spec(schema_version, value)?))),
        "casting.payment.grant.convoke.v1" => Ok(Some(W8Bulk2923Spec::CastingPaymentGrantConvokeV1(parse_casting_payment_grant_convoke_v1_spec(schema_version, value)?))),
        "replacement.zone.linked-card-type.v1" => Ok(Some(W8Bulk2923Spec::ReplacementZoneLinkedCardTypeV1(parse_replacement_zone_linked_card_type_v1_spec(schema_version, value)?))),
        "tap__03d32ace" => Ok(Some(W8Bulk2923Spec::Tap03d32ace(parse_tap_03d32ace_spec(schema_version, value)?))),
        "put_graveyard_targets_in_library" => Ok(Some(W8Bulk2923Spec::PutGraveyardTargetsInLibrary(parse_put_graveyard_targets_in_library_spec(schema_version, value)?))),
        "continuous.characteristics.fixed-public-state.v2" => Ok(Some(W8Bulk2923Spec::ContinuousCharacteristicsFixedPublicStateV2(parse_continuous_characteristics_fixed_public_state_v2_spec(schema_version, value)?))),
        "mill" => Ok(Some(W8Bulk2923Spec::Mill(parse_mill_spec(schema_version, value)?))),
        "grant_turn_spell_source_color_protection" => Ok(Some(W8Bulk2923Spec::GrantTurnSpellSourceColorProtection(parse_grant_turn_spell_source_color_protection_spec(schema_version, value)?))),
        "copy_until_end_of_turn" => Ok(Some(W8Bulk2923Spec::CopyUntilEndOfTurn(parse_copy_until_end_of_turn_spec(schema_version, value)?))),
        "damage__03f96c23" => Ok(Some(W8Bulk2923Spec::Damage03f96c23(parse_damage_03f96c23_spec(schema_version, value)?))),
        "life" => Ok(Some(W8Bulk2923Spec::Life(parse_life_spec(schema_version, value)?))),
        "populate" => Ok(Some(W8Bulk2923Spec::Populate(parse_populate_spec(schema_version, value)?))),
        "life__0406a534" => Ok(Some(W8Bulk2923Spec::Life0406a534(parse_life_0406a534_spec(schema_version, value)?))),
        "search" => Ok(Some(W8Bulk2923Spec::Search(parse_search_spec(schema_version, value)?))),
        "continuous.anthem.fixed-query.v2" => Ok(Some(W8Bulk2923Spec::ContinuousAnthemFixedQueryV2(parse_continuous_anthem_fixed_query_v2_spec(schema_version, value)?))),
        "place_counters__04120095" => Ok(Some(W8Bulk2923Spec::PlaceCounters04120095(parse_place_counters_04120095_spec(schema_version, value)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering schema gate, keys, tags, and all 45 families)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_group_01_to_05() {
        let n01: Value = serde_json::from_str(r#"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1", "modifier": {"generic": -2, "schema_version": 2, "subject": "spell_target", "target_schema": {"categories": ["permanent"], "count": 1, "mana_value": 1, "zones": ["battlefield"]}}, "schema_version": 1}"#).expect("valid corpus json");
        let _s01 = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &n01).expect("modification.cast-cost.targeted-fixed.v1");
        let d01 = dispatch_w8_bulk_2_9_23(6, "modification.cast-cost.targeted-fixed.v1", &n01).expect("dispatch ok");
        assert!(matches!(d01, Some(W8Bulk2923Spec::ModificationCastCostTargetedFixedV1(_))));
        let n02: Value = serde_json::from_str(r#"{"mode": "lost", "op": "repeat_player_turn_life_change", "player": "$target.0", "schema_version": 1}"#).expect("valid corpus json");
        let _s02 = parse_repeat_player_turn_life_change_spec(6, &n02).expect("repeat_player_turn_life_change");
        let d02 = dispatch_w8_bulk_2_9_23(6, "repeat_player_turn_life_change", &n02).expect("dispatch ok");
        assert!(matches!(d02, Some(W8Bulk2923Spec::RepeatPlayerTurnLifeChange(_))));
        let n03: Value = serde_json::from_str(r#"{"card": "$target.0", "controller": "$controller", "op": "reanimate", "own_graveyard_experience_threshold": {"kind": "controller_experience_counter_count", "schema_version": 1}, "tapped": false}"#).expect("valid corpus json");
        let _s03 = parse_reanimate_spec(6, &n03).expect("reanimate");
        let d03 = dispatch_w8_bulk_2_9_23(6, "reanimate", &n03).expect("dispatch ok");
        assert!(matches!(d03, Some(W8Bulk2923Spec::Reanimate(_))));
        let n04: Value = serde_json::from_str(r#"{"count": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": ["assassin"], "subtypes_any": [], "supertypes_all": [], "tapped": true, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}, "op": "surveil", "player": "$controller"}"#).expect("valid corpus json");
        let _s04 = parse_surveil_spec(6, &n04).expect("surveil");
        let d04 = dispatch_w8_bulk_2_9_23(6, "surveil", &n04).expect("dispatch ok");
        assert!(matches!(d04, Some(W8Bulk2923Spec::Surveil(_))));
        let n05: Value = serde_json::from_str(r#"{"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "op": "damage", "source": "$source", "target": "$target.0"}"#).expect("valid corpus json");
        let _s05 = parse_damage_spec(6, &n05).expect("damage");
        let d05 = dispatch_w8_bulk_2_9_23(6, "damage", &n05).expect("dispatch ok");
        assert!(matches!(d05, Some(W8Bulk2923Spec::Damage(_))));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06: Value = serde_json::from_str(r#"{"amount": 1, "op": "damage", "source": "$source", "target": "$target.0"}"#).expect("valid corpus json");
        let _s06 = parse_damage_031cfc7d_spec(6, &n06).expect("damage__031cfc7d");
        let d06 = dispatch_w8_bulk_2_9_23(6, "damage__031cfc7d", &n06).expect("dispatch ok");
        assert!(matches!(d06, Some(W8Bulk2923Spec::Damage031cfc7d(_))));
        let n07: Value = serde_json::from_str(r#"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"#).expect("valid corpus json");
        let _s07 = parse_place_counters_spec(6, &n07).expect("place_counters");
        let d07 = dispatch_w8_bulk_2_9_23(6, "place_counters", &n07).expect("dispatch ok");
        assert!(matches!(d07, Some(W8Bulk2923Spec::PlaceCounters(_))));
        let n08: Value = serde_json::from_str(r#"{"destination": "battlefield", "op": "self_zone_move", "origin": "graveyard", "source_form": "card", "tapped": true}"#).expect("valid corpus json");
        let _s08 = parse_self_zone_move_spec(6, &n08).expect("self_zone_move");
        let d08 = dispatch_w8_bulk_2_9_23(6, "self_zone_move", &n08).expect("dispatch ok");
        assert!(matches!(d08, Some(W8Bulk2923Spec::SelfZoneMove(_))));
        let n09: Value = serde_json::from_str(r#"{"amount": "$station.power", "card": "$source.zone_object", "op": "station", "source": "$source"}"#).expect("valid corpus json");
        let _s09 = parse_station_spec(6, &n09).expect("station");
        let d09 = dispatch_w8_bulk_2_9_23(6, "station", &n09).expect("dispatch ok");
        assert!(matches!(d09, Some(W8Bulk2923Spec::Station(_))));
        let n10: Value = serde_json::from_str(r#"{"fragment": {"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n3:granted", "event": "damage.dealt.self", "label": "Whenever this creature deals combat damage to a player, that player loses the game.", "schema_version": 1, "semantic_key": "032f59c3-9f47-4db3-a43c-065a99ed7efe:trigger:front:n3:granted"}}, "op": "grant_ability_fragment", "schema_version": 3, "source": "$source.zone_object"}"#).expect("valid corpus json");
        let _s10 = parse_grant_ability_fragment_spec(6, &n10).expect("grant_ability_fragment");
        let d10 = dispatch_w8_bulk_2_9_23(6, "grant_ability_fragment", &n10).expect("dispatch ok");
        assert!(matches!(d10, Some(W8Bulk2923Spec::GrantAbilityFragment(_))));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str(r#"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": {"binding_id": "front:front:n1:scalar:x:361777dc2e4c9081376db1a2", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": {"binding_id": "front:front:n1:scalar:x:361777dc2e4c9081376db1a2", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}}"#).expect("valid corpus json");
        let _s11 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n11).expect("apply_source_characteristics_until_end_of_turn");
        let d11 = dispatch_w8_bulk_2_9_23(6, "apply_source_characteristics_until_end_of_turn", &n11).expect("dispatch ok");
        assert!(matches!(d11, Some(W8Bulk2923Spec::ApplySourceCharacteristicsUntilEndOfTurn(_))));
        let n12: Value = serde_json::from_str(r#"{"op": "p2_b6_51_engulfing_slagwurm", "p2_b6_51_version": 1, "player": "$controller"}"#).expect("valid corpus json");
        let _s12 = parse_p2_b6_51_engulfing_slagwurm_spec(6, &n12).expect("p2_b6_51_engulfing_slagwurm");
        let d12 = dispatch_w8_bulk_2_9_23(6, "p2_b6_51_engulfing_slagwurm", &n12).expect("dispatch ok");
        assert!(matches!(d12, Some(W8Bulk2923Spec::P2B651EngulfingSlagwurm(_))));
        let n13: Value = serde_json::from_str(r#"{"amount": "$context.modular_counter_count", "card": "$target.0", "counter_snapshot": "$context.modular_counter_snapshot", "op": "offer_modular_counter_transfer", "player": "$controller", "rule_id": "702.43a", "source": "$stack"}"#).expect("valid corpus json");
        let _s13 = parse_offer_modular_counter_transfer_spec(6, &n13).expect("offer_modular_counter_transfer");
        let d13 = dispatch_w8_bulk_2_9_23(6, "offer_modular_counter_transfer", &n13).expect("dispatch ok");
        assert!(matches!(d13, Some(W8Bulk2923Spec::OfferModularCounterTransfer(_))));
        let n14: Value = serde_json::from_str(r#"{"card": {"kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2}, "factor": 2, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 19, "stat": "power"}"#).expect("valid corpus json");
        let _s14 = parse_apply_source_characteristics_until_end_of_turn_0347b8b7_spec(6, &n14).expect("apply_source_characteristics_until_end_of_turn__0347b8b7");
        let d14 = dispatch_w8_bulk_2_9_23(6, "apply_source_characteristics_until_end_of_turn__0347b8b7", &n14).expect("dispatch ok");
        assert!(matches!(d14, Some(W8Bulk2923Spec::ApplySourceCharacteristicsUntilEndOfTurn0347b8b7(_))));
        let n15: Value = serde_json::from_str(r#"{"op": "put_card_from_hand", "player": "$controller", "query": {"colorless": null, "colors_all": [], "colors_any": [], "colors_none": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "mana_value_max": 3, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}, "tapped": false}"#).expect("valid corpus json");
        let _s15 = parse_put_card_from_hand_spec(6, &n15).expect("put_card_from_hand");
        let d15 = dispatch_w8_bulk_2_9_23(6, "put_card_from_hand", &n15).expect("dispatch ok");
        assert!(matches!(d15, Some(W8Bulk2923Spec::PutCardFromHand(_))));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str(r#"{"card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1}, "op": "tap"}"#).expect("valid corpus json");
        let _s16 = parse_tap_spec(6, &n16).expect("tap");
        let d16 = dispatch_w8_bulk_2_9_23(6, "tap", &n16).expect("dispatch ok");
        assert!(matches!(d16, Some(W8Bulk2923Spec::Tap(_))));
        let n17: Value = serde_json::from_str(r#"{"card": "$source", "op": "grant_declaration_restriction_until_end_of_turn", "restriction": "unblockable"}"#).expect("valid corpus json");
        let _s17 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n17).expect("grant_declaration_restriction_until_end_of_turn");
        let d17 = dispatch_w8_bulk_2_9_23(6, "grant_declaration_restriction_until_end_of_turn", &n17).expect("dispatch ok");
        assert!(matches!(d17, Some(W8Bulk2923Spec::GrantDeclarationRestrictionUntilEndOfTurn(_))));
        let n18: Value = serde_json::from_str(r#"{"amount": 8, "fixed_target_role_damage": {"amounts": [6, 2], "maximums": [1, 1], "minimums": [1, 0], "schema_version": 1}, "op": "damage_fixed_set", "source": "$source"}"#).expect("valid corpus json");
        let _s18 = parse_damage_fixed_set_spec(6, &n18).expect("damage_fixed_set");
        let d18 = dispatch_w8_bulk_2_9_23(6, "damage_fixed_set", &n18).expect("dispatch ok");
        assert!(matches!(d18, Some(W8Bulk2923Spec::DamageFixedSet(_))));
        let n19: Value = serde_json::from_str(r#"{"extra_combat_after_untap": {"first_combat_attacking_creatures_first_strike": true, "schema_version": 9}, "op": "set_public_tap_state", "tapped": false}"#).expect("valid corpus json");
        let _s19 = parse_set_public_tap_state_spec(6, &n19).expect("set_public_tap_state");
        let d19 = dispatch_w8_bulk_2_9_23(6, "set_public_tap_state", &n19).expect("dispatch ok");
        assert!(matches!(d19, Some(W8Bulk2923Spec::SetPublicTapState(_))));
        let n20: Value = serde_json::from_str(r#"{"amount": 2, "op": "earthbend_land", "target": "$target.0"}"#).expect("valid corpus json");
        let _s20 = parse_earthbend_land_spec(6, &n20).expect("earthbend_land");
        let d20 = dispatch_w8_bulk_2_9_23(6, "earthbend_land", &n20).expect("dispatch ok");
        assert!(matches!(d20, Some(W8Bulk2923Spec::EarthbendLand(_))));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str(r#"{"ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n1:granted", "event": "damage.received", "label": "Whenever this creature is dealt damage, put that many +1/+1 counters on it.", "schema_version": 1, "semantic_key": "0389b48a-e64c-44fb-8a41-fd571cba237c:trigger:front:n1:granted"}}], "card": "$target.0", "exclude_source": false, "keywords": ["Indestructible"], "op": "apply_source_characteristics_until_end_of_turn", "printed_only": false, "schema_version": 7}"#).expect("valid corpus json");
        let _s21 = parse_apply_source_characteristics_until_end_of_turn_0389b48a_spec(6, &n21).expect("apply_source_characteristics_until_end_of_turn__0389b48a");
        let d21 = dispatch_w8_bulk_2_9_23(6, "apply_source_characteristics_until_end_of_turn__0389b48a", &n21).expect("dispatch ok");
        assert!(matches!(d21, Some(W8Bulk2923Spec::ApplySourceCharacteristicsUntilEndOfTurn0389b48a(_))));
        let n22: Value = serde_json::from_str(r#"{"event": "cast.cost", "handler_id": "casting.cost.offering.v1", "offering": {"schema_version": 1, "subtype": "rat"}, "requires_complete_card_program": true, "schema_version": 1}"#).expect("valid corpus json");
        let _s22 = parse_casting_cost_offering_v1_spec(6, &n22).expect("casting.cost.offering.v1");
        let d22 = dispatch_w8_bulk_2_9_23(6, "casting.cost.offering.v1", &n22).expect("dispatch ok");
        assert!(matches!(d22, Some(W8Bulk2923Spec::CastingCostOfferingV1(_))));
        let n23: Value = serde_json::from_str(r#"{"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "counter": "-1/-1", "op": "place_counters_on_set", "set": {"controller_relation": "any", "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}, "source": "$source"}"#).expect("valid corpus json");
        let _s23 = parse_place_counters_on_set_spec(6, &n23).expect("place_counters_on_set");
        let d23 = dispatch_w8_bulk_2_9_23(6, "place_counters_on_set", &n23).expect("dispatch ok");
        assert!(matches!(d23, Some(W8Bulk2923Spec::PlaceCountersOnSet(_))));
        let n24: Value = serde_json::from_str(r#"{"ability": {"ability_id": "ab2", "activation_conditions": [{"condition": {"amount": null, "counter_name": null, "kind": "source_matches_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "quantity": null, "schema_version": 2}, "kind": "fixed_public_state", "schema_version": 2}], "cost_text": "{T}", "effect_text": "Add one mana of any color. Activate only if this permanent is a creature.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Activate only if this permanent is a creature.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"#).expect("valid corpus json");
        let _s24 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n24).expect("ability.activated.mana.fixed-output.v1");
        let d24 = dispatch_w8_bulk_2_9_23(6, "ability.activated.mana.fixed-output.v1", &n24).expect("dispatch ok");
        assert!(matches!(d24, Some(W8Bulk2923Spec::AbilityActivatedManaFixedOutputV1(_))));
        let n25: Value = serde_json::from_str(r#"{"card": "$target.0", "controller": "$controller", "duration": "until_end_of_turn", "op": "gain_control", "source": "$source"}"#).expect("valid corpus json");
        let _s25 = parse_gain_control_spec(6, &n25).expect("gain_control");
        let d25 = dispatch_w8_bulk_2_9_23(6, "gain_control", &n25).expect("dispatch ok");
        assert!(matches!(d25, Some(W8Bulk2923Spec::GainControl(_))));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str(r#"{"effects": [{"count": 1, "op": "draw", "player": "$controller", "private": true}], "op": "offer_optional_mana_payment", "payment": {"amount": 2, "kind": "life", "predicate": null, "requirements": null, "schema_version": 2}, "player": "$controller", "schema_version": 2}"#).expect("valid corpus json");
        let _s26 = parse_offer_optional_mana_payment_spec(6, &n26).expect("offer_optional_mana_payment");
        let d26 = dispatch_w8_bulk_2_9_23(6, "offer_optional_mana_payment", &n26).expect("dispatch ok");
        assert!(matches!(d26, Some(W8Bulk2923Spec::OfferOptionalManaPayment(_))));
        let n27: Value = serde_json::from_str(r#"{"event": "characteristics.evaluate", "handler_id": "continuous.keyword.other-spider-riot-grant.v1", "schema_version": 1}"#).expect("valid corpus json");
        let _s27 = parse_continuous_keyword_other_spider_riot_grant_v1_spec(6, &n27).expect("continuous.keyword.other-spider-riot-grant.v1");
        let d27 = dispatch_w8_bulk_2_9_23(6, "continuous.keyword.other-spider-riot-grant.v1", &n27).expect("dispatch ok");
        assert!(matches!(d27, Some(W8Bulk2923Spec::ContinuousKeywordOtherSpiderRiotGrantV1(_))));
        let n28: Value = serde_json::from_str(r#"{"airbend_selected_permanents": 1, "cards": "$targets", "op": "exile_all"}"#).expect("valid corpus json");
        let _s28 = parse_exile_all_spec(6, &n28).expect("exile_all");
        let d28 = dispatch_w8_bulk_2_9_23(6, "exile_all", &n28).expect("dispatch ok");
        assert!(matches!(d28, Some(W8Bulk2923Spec::ExileAll(_))));
        let n29: Value = serde_json::from_str(r#"{"characteristics": {"colors": ["G"], "keywords": ["Trample"], "literal_token_name_version": 1, "power": "3", "toughness": "3", "type_line": "Token Creature — Dinosaur"}, "name": "Dinosaur Token", "op": "create_token", "quantity": 1, "target": "$target.0"}"#).expect("valid corpus json");
        let _s29 = parse_create_token_spec(6, &n29).expect("create_token");
        let d29 = dispatch_w8_bulk_2_9_23(6, "create_token", &n29).expect("dispatch ok");
        assert!(matches!(d29, Some(W8Bulk2923Spec::CreateToken(_))));
        let n30: Value = serde_json::from_str(r#"{"consume_on_application": false, "controller_damage_redirection": "targeted_creature", "destination": "$target.0", "op": "create_damage_redirection", "source": "$source"}"#).expect("valid corpus json");
        let _s30 = parse_create_damage_redirection_spec(6, &n30).expect("create_damage_redirection");
        let d30 = dispatch_w8_bulk_2_9_23(6, "create_damage_redirection", &n30).expect("dispatch ok");
        assert!(matches!(d30, Some(W8Bulk2923Spec::CreateDamageRedirection(_))));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str(r#"{"event": "cast.payment.grant", "grant": {"kind": "convoke", "origin": "exile", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["creature"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}}, "handler_id": "casting.payment.grant.convoke.v1", "requires_complete_card_program": true, "schema_version": 1}"#).expect("valid corpus json");
        let _s31 = parse_casting_payment_grant_convoke_v1_spec(6, &n31).expect("casting.payment.grant.convoke.v1");
        let d31 = dispatch_w8_bulk_2_9_23(6, "casting.payment.grant.convoke.v1", &n31).expect("dispatch ok");
        assert!(matches!(d31, Some(W8Bulk2923Spec::CastingPaymentGrantConvokeV1(_))));
        let n32: Value = serde_json::from_str(r#"{"event": "zone.change", "handler_id": "replacement.zone.linked-card-type.v1", "schema_version": 1}"#).expect("valid corpus json");
        let _s32 = parse_replacement_zone_linked_card_type_v1_spec(6, &n32).expect("replacement.zone.linked-card-type.v1");
        let d32 = dispatch_w8_bulk_2_9_23(6, "replacement.zone.linked-card-type.v1", &n32).expect("dispatch ok");
        assert!(matches!(d32, Some(W8Bulk2923Spec::ReplacementZoneLinkedCardTypeV1(_))));
        let n33: Value = serde_json::from_str(r#"{"card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1}, "op": "tap"}"#).expect("valid corpus json");
        let _s33 = parse_tap_03d32ace_spec(6, &n33).expect("tap__03d32ace");
        let d33 = dispatch_w8_bulk_2_9_23(6, "tap__03d32ace", &n33).expect("dispatch ok");
        assert!(matches!(d33, Some(W8Bulk2923Spec::Tap03d32ace(_))));
        let n34: Value = serde_json::from_str(r#"{"cards": "$targets", "op": "put_graveyard_targets_in_library", "position": "top", "scope": "opponent"}"#).expect("valid corpus json");
        let _s34 = parse_put_graveyard_targets_in_library_spec(6, &n34).expect("put_graveyard_targets_in_library");
        let d34 = dispatch_w8_bulk_2_9_23(6, "put_graveyard_targets_in_library", &n34).expect("dispatch ok");
        assert!(matches!(d34, Some(W8Bulk2923Spec::PutGraveyardTargetsInLibrary(_))));
        let n35: Value = serde_json::from_str(r#"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-state.v2", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "static_component", "value": {"event": "characteristics.evaluate", "grant_timestamp": null, "schema_version": 3, "semantic_key": "03ea5632-7d90-4390-8df7-686f63f6b1a3:static:granted:front:n4"}}], "power": 0, "toughness": 0}, "schema_version": 2, "source_condition": {"amount": null, "counter_name": null, "kind": "attached_matches_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["equipment"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "quantity": null, "schema_version": 2}, "target": {"exclude_source": false, "kind": "attached", "predicate": null, "target_controller": null, "types_all": []}}"#).expect("valid corpus json");
        let _s35 = parse_continuous_characteristics_fixed_public_state_v2_spec(6, &n35).expect("continuous.characteristics.fixed-public-state.v2");
        let d35 = dispatch_w8_bulk_2_9_23(6, "continuous.characteristics.fixed-public-state.v2", &n35).expect("dispatch ok");
        assert!(matches!(d35, Some(W8Bulk2923Spec::ContinuousCharacteristicsFixedPublicStateV2(_))));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str(r#"{"count": 1, "op": "mill", "player": {"kind": "occurrence_controller_information", "schema_version": 1}}"#).expect("valid corpus json");
        let _s36 = parse_mill_spec(6, &n36).expect("mill");
        let d36 = dispatch_w8_bulk_2_9_23(6, "mill", &n36).expect("dispatch ok");
        assert!(matches!(d36, Some(W8Bulk2923Spec::Mill(_))));
        let n37: Value = serde_json::from_str(r#"{"colors": ["U", "B"], "op": "grant_turn_spell_source_color_protection", "player": "$controller", "schema_version": 1}"#).expect("valid corpus json");
        let _s37 = parse_grant_turn_spell_source_color_protection_spec(6, &n37).expect("grant_turn_spell_source_color_protection");
        let d37 = dispatch_w8_bulk_2_9_23(6, "grant_turn_spell_source_color_protection", &n37).expect("dispatch ok");
        assert!(matches!(d37, Some(W8Bulk2923Spec::GrantTurnSpellSourceColorProtection(_))));
        let n38: Value = serde_json::from_str(r#"{"announced_artifact_copy_version": 1, "op": "copy_until_end_of_turn", "source": "$source.zone_object", "target": "$target.0"}"#).expect("valid corpus json");
        let _s38 = parse_copy_until_end_of_turn_spec(6, &n38).expect("copy_until_end_of_turn");
        let d38 = dispatch_w8_bulk_2_9_23(6, "copy_until_end_of_turn", &n38).expect("dispatch ok");
        assert!(matches!(d38, Some(W8Bulk2923Spec::CopyUntilEndOfTurn(_))));
        let n39: Value = serde_json::from_str(r#"{"amount": 4, "op": "damage", "source": "$source", "target": "$target.0"}"#).expect("valid corpus json");
        let _s39 = parse_damage_03f96c23_spec(6, &n39).expect("damage__03f96c23");
        let d39 = dispatch_w8_bulk_2_9_23(6, "damage__03f96c23", &n39).expect("dispatch ok");
        assert!(matches!(d39, Some(W8Bulk2923Spec::Damage03f96c23(_))));
        let n40: Value = serde_json::from_str(r#"{"delta": {"binding_id": null, "characteristic": "toughness", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "paid_activation_creature_stat", "schema_version": 13}, "op": "life", "player": "$controller"}"#).expect("valid corpus json");
        let _s40 = parse_life_spec(6, &n40).expect("life");
        let d40 = dispatch_w8_bulk_2_9_23(6, "life", &n40).expect("dispatch ok");
        assert!(matches!(d40, Some(W8Bulk2923Spec::Life(_))));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str(r#"{"op": "populate"}"#).expect("valid corpus json");
        let _s41 = parse_populate_spec(6, &n41).expect("populate");
        let d41 = dispatch_w8_bulk_2_9_23(6, "populate", &n41).expect("dispatch ok");
        assert!(matches!(d41, Some(W8Bulk2923Spec::Populate(_))));
        let n42: Value = serde_json::from_str(r#"{"delta": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "op": "life", "player": "$controller"}"#).expect("valid corpus json");
        let _s42 = parse_life_0406a534_spec(6, &n42).expect("life__0406a534");
        let d42 = dispatch_w8_bulk_2_9_23(6, "life__0406a534", &n42).expect("dispatch ok");
        assert!(matches!(d42, Some(W8Bulk2923Spec::Life0406a534(_))));
        let n43: Value = serde_json::from_str(r#"{"count": {"maximum": 1, "minimum": 0}, "destination": "hand", "op": "search", "optional": true, "searching_player": "$target.0", "selector": {"names": ["Ley Weaver"]}, "shuffle_after": true, "zone": "library"}"#).expect("valid corpus json");
        let _s43 = parse_search_spec(6, &n43).expect("search");
        let d43 = dispatch_w8_bulk_2_9_23(6, "search", &n43).expect("dispatch ok");
        assert!(matches!(d43, Some(W8Bulk2923Spec::Search(_))));
        let n44: Value = serde_json::from_str(r#"{"condition": {"exclude_source": false, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": ["flying"], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "any"}, "event": "characteristics.evaluate", "handler_id": "continuous.anthem.fixed-query.v2", "modifier": {"power": 2, "toughness": 0}, "schema_version": 2}"#).expect("valid corpus json");
        let _s44 = parse_continuous_anthem_fixed_query_v2_spec(6, &n44).expect("continuous.anthem.fixed-query.v2");
        let d44 = dispatch_w8_bulk_2_9_23(6, "continuous.anthem.fixed-query.v2", &n44).expect("dispatch ok");
        assert!(matches!(d44, Some(W8Bulk2923Spec::ContinuousAnthemFixedQueryV2(_))));
        let n45: Value = serde_json::from_str(r#"{"amount": 1, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"#).expect("valid corpus json");
        let _s45 = parse_place_counters_04120095_spec(6, &n45).expect("place_counters__04120095");
        let d45 = dispatch_w8_bulk_2_9_23(6, "place_counters__04120095", &n45).expect("dispatch ok");
        assert!(matches!(d45, Some(W8Bulk2923Spec::PlaceCounters04120095(_))));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid: Value = serde_json::from_str(r#"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1", "modifier": {"generic": -2, "schema_version": 2, "subject": "spell_target", "target_schema": {"categories": ["permanent"], "count": 1, "mana_value": 1, "zones": ["battlefield"]}}, "schema_version": 1}"#).expect("valid corpus json");
        assert!(parse_modification_cast_cost_targeted_fixed_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_23(5, "modification.cast-cost.targeted-fixed.v1", &valid).is_err());
        assert!(matches!(dispatch_w8_bulk_2_9_23(6, "__unknown_family__", &valid).expect("ok"), None));
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_modification_cast_cost_targeted_fixed_v1_spec(6, &extra).is_err());
        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("event");
        assert!(parse_modification_cast_cost_targeted_fixed_v1_spec(6, &missing).is_err());
        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong_tag__".to_string()));
        assert!(parse_modification_cast_cost_targeted_fixed_v1_spec(6, &wrong_tag).is_err());
    }
}
