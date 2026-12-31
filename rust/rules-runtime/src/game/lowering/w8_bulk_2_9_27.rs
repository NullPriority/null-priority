//! W8_HOOKLIST:
//! Additive Wave 8Y-8 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 27)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `8` or `9`,
//! sorted by `oracle_id` ascending, slice `[135:180]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_08_bulk_2_9_27.json`).
//!
//! Covered families (45 total):
//!  1. `choose_cards_apnap__83578de7` (`ChooseCardsApnap83578de7Spec`) — Headhunter (83578de7-5488-4952-af47-8fe966897210)
//!  2. `choose_cards_apnap__8358f65a` (`ChooseCardsApnap8358f65aSpec`) — Akki Underminer (8358f65a-7572-430d-b4f0-4fba7a372bd9)
//!  3. `continuous.anthem.fixed-query.v2` (`ContinuousAnthemFixedQueryV2Spec`) — Goblin Oriflamme (836bd011-2da5-443a-a814-19a664b98a1a)
//!  4. `p2_b3_26_cruel_revival` (`P2B326CruelRevivalSpec`) — Cruel Revival (836d074a-8888-42a0-8dce-11ffce00d2f5)
//!  5. `damage_each_opponent` (`DamageEachOpponentSpec`) — Hawkeye's Bow (83798eb8-b14f-4620-bce2-1a6804a24dc7)
//!  6. `incubate` (`IncubateSpec`) — Chrome Host Seedshark (837c5d0e-0a33-4f9d-ae25-68a687bdf640)
//!  7. `offer_optional_effect` (`OfferOptionalEffectSpec`) — Veilborn Ghoul (8381b04a-666b-4e33-b277-6db39fdfe905)
//!  8. `place_counters__83860749` (`PlaceCounters83860749Spec`) — Treebeard, Gracious Host (83860749-1603-46e9-9065-e98001244193)
//!  9. `connive` (`ConniveSpec`) — Raffine's Informant (838c4831-7d5c-4025-92b3-46eee59d6b34)
//! 10. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Clan Guildmage (838eeca8-02f9-44fa-8170-1426622adf30)
//! 11. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Spirit-Sister's Call (83914a83-4de2-4d64-9770-f68a12014167)
//! 12. `fixed-choose-one-modal-3968a1e11235f767-v1` (`FixedChooseOneModal3968a1e11235f767V1Spec`) — Light the Way (83917116-d2d8-4701-a79f-af17486706ae)
//! 13. `cast_targeted_graveyard_spell` (`CastTargetedGraveyardSpellSpec`) — Arcane Heist (839748e7-ccb4-421e-9626-b6d8be9390ab)
//! 14. `lose_life__83a47724` (`LoseLife83a47724Spec`) — Sinkhole Surveyor (83a47724-b8d1-4884-9442-b62aa1510dc3)
//! 15. `casting.alternative-cost.fixed-public.v1` (`CastingAlternativeCostFixedPublicV1Spec`) — Inferno Trap (83a71000-942b-4472-9521-0e1070a3343b)
//! 16. `draw__83abf1d0` (`Draw83abf1d0Spec`) — Dragonfly Swarm (83abf1d0-04e4-49e5-bf63-59f77829ffd1)
//! 17. `create_token__83b43aba` (`CreateToken83b43abaSpec`) — Helm of the Host (83b43aba-bf9c-4da2-967d-9daa632e97d2)
//! 18. `draw__83c0c648` (`Draw83c0c648Spec`) — Vulturous Aven (83c0c648-f000-470d-bcc3-9ec81257d0cd)
//! 19. `create_token__83c61083` (`CreateToken83c61083Spec`) — Verdant Kraken (83c61083-b357-4775-a855-5a9013cc2bdf)
//! 20. `create_token_batch` (`CreateTokenBatchSpec`) — Twinflame (83cf1169-5853-4332-b897-7b17d72d76ab)
//! 21. `replacement.zone.devour-entry.v1` (`ReplacementZoneDevourEntryV1Spec`) — Thorn-Thrash Viashino (83d9a5a2-09b0-44bf-b0b8-82a5fc53b00a)
//! 22. `move_fixed_counter` (`MoveFixedCounterSpec`) — Resourceful Defense (83e78565-e61f-4bbc-b834-f47941f7e3ec)
//! 23. `place_counters__83eb74df` (`PlaceCounters83eb74dfSpec`) — Guy in the Chair (83eb74df-1c77-48b0-83be-55d7aa4d3618)
//! 24. `modification.cast-cost.targeted-fixed.v1` (`ModificationCastCostTargetedFixedV1Spec`) — Revoke Demise (83f0b573-58a0-457d-80e5-6e0b690e5f4e)
//! 25. `place_counters__83f1408e` (`PlaceCounters83f1408eSpec`) — Hero of Bretagard (83f1408e-8270-49b4-9d3f-eacfd3645543)
//! 26. `scry` (`ScrySpec`) — Rumble Arena (83f2470e-2114-4cd9-ab1a-21b76e9cdf63)
//! 27. `attach` (`AttachSpec`) — Barret, Avalanche Leader (83f776d9-f3b6-40c2-8008-1ace4d110825)
//! 28. `grant_cast_cascade` (`GrantCastCascadeSpec`) — Smoldering Stagecoach (83f87884-f0f9-482e-887e-35a8a5c20eb0)
//! 29. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) — Rising Miasma (83fb7dfb-64a4-4320-b544-830c29f24df9)
//! 30. `place_counters__84122d81` (`PlaceCounters84122d81Spec`) — Mossborn Hydra (84122d81-9634-4d3f-85a5-f6cf4303691a)
//! 31. `ability.activated.mana.public-quantity.v1` (`AbilityActivatedManaPublicQuantityV1Spec`) — Viridian Joiner (84244aa6-11be-4940-b102-e029f955fc9a)
//! 32. `damage_fixed_set__842578ca` (`DamageFixedSet842578caSpec`) — Violent Eruption (842578ca-0a86-4e96-bfd5-45931488f7c1)
//! 33. `place_counters_on_targets` (`PlaceCountersOnTargetsSpec`) — Travel Preparations (8432729e-5fd4-4661-8b79-e41b1d03eb7b)
//! 34. `participation.turn-step.skip.v1` (`ParticipationTurnStepSkipV1Spec`) — Eon Hub (84342991-b925-4064-a88f-b6d60fd931e7)
//! 35. `lose_life__8434bdb1` (`LoseLife8434bdb1Spec`) — Emberwilde Caliph (8434bdb1-286b-484e-904e-946d074614e7)
//! 36. `continuous.characteristics.cross-zone-chosen-creature-type.v1` (`ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec`) — Rukarumel, Biologist (84391c32-5bb7-4c36-be50-bbb5f8732156)
//! 37. `damage_fixed_set__843c8485` (`DamageFixedSet843c8485Spec`) — Trick Shot (843c8485-21b8-45ef-9a0c-4967f07278bb)
//! 38. `create_token__8443b8c2` (`CreateToken8443b8c2Spec`) — Baku Altar (8443b8c2-d0ab-4fb1-ad35-7e5e4cb345b6)
//! 39. `fixed-typed-effect-step-trigger-v1` (`FixedTypedEffectStepTriggerV1Spec`) — Glorious Sunrise (844c1024-db80-4287-9770-3b10e53d0fc8)
//! 40. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) — Spider-Byte, Web Warden (845472ca-3fcb-4bcd-953c-96eb8d914af9)
//! 41. `recruit` (`RecruitSpec`) — Esgaroth Garrison (84597236-2cfc-4654-b126-a8ee252f4d14)
//! 42. `create_token__845b40b1` (`CreateToken845b40b1Spec`) — Hazel of the Rootbloom (845b40b1-dc09-44fa-9910-22544c1424ba)
//! 43. `damage` (`DamageSpec`) — Hobbit's Sting (845bbad1-02f9-432b-aca4-13a5ec71fd06)
//! 44. `fixed-permanent-additional-cost-v1` (`FixedPermanentAdditionalCostV1Spec`) — Kinsbaile Aspirant (845d80ee-1cd5-437a-90a5-40dcc657d3aa)
//! 45. `return_graveyard_targets_to_owner_hand` (`ReturnGraveyardTargetsToOwnerHandSpec`) — Divergent Equation (84681f12-2978-4f62-ab89-b579033c5192)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_27;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_27_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_27::dispatch_w8_bulk_2_9_27`
//!      (or directly to `super::w8_bulk_2_9_27::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_27_SCHEMA_VERSION: u16 = 6;

const K01_CHOOSE_CARDS_APNAP_83578DE7_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K02_CHOOSE_CARDS_APNAP_8358F65A_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K03_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K04_P2_B3_26_CRUEL_REVIVAL_EXACT_KEYS: &[&str] = &["op", "p2_b3_26_version"];
const K05_DAMAGE_EACH_OPPONENT_EXACT_KEYS: &[&str] = &["amount", "op", "source"];
const K06_INCUBATE_EXACT_KEYS: &[&str] = &["amount", "controller", "op", "repetitions", "schema_version", "source"];
const K07_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K08_PLACE_COUNTERS_83860749_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K09_CONNIVE_EXACT_KEYS: &[&str] = &["card", "op", "player", "spec"];
const K10_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K11_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "shared_type_return"];
const K12_FIXED_CHOOSE_ONE_MODAL_3968A1E11235F767_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K13_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owner_relation", "player"];
const K14_LOSE_LIFE_83A47724_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K15_CASTING_ALTERNATIVE_COST_FIXED_PUBLIC_V1_EXACT_KEYS: &[&str] = &["alternative_cost", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K16_DRAW_83ABF1D0_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K17_CREATE_TOKEN_83B43ABA_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K18_DRAW_83C0C648_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K19_CREATE_TOKEN_83C61083_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K20_CREATE_TOKEN_BATCH_EXACT_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K21_REPLACEMENT_ZONE_DEVOUR_ENTRY_V1_EXACT_KEYS: &[&str] = &["devour", "event", "handler_id", "schema_version"];
const K22_MOVE_FIXED_COUNTER_EXACT_KEYS: &[&str] = &["form", "from_ref", "op", "player", "schema_version", "to_ref"];
const K23_PLACE_COUNTERS_83EB74DF_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K24_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K25_PLACE_COUNTERS_83F1408E_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K26_SCRY_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K27_ATTACH_EXACT_KEYS: &[&str] = &["attachment_kind", "op", "source", "target", "targeted_equipment_version"];
const K28_GRANT_CAST_CASCADE_EXACT_KEYS: &[&str] = &["op", "player", "schema_version", "scopes"];
const K29_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const K30_PLACE_COUNTERS_84122D81_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K31_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K32_DAMAGE_FIXED_SET_842578CA_EXACT_KEYS: &[&str] = &["amount", "announced_allocation", "op", "source"];
const K33_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const K34_PARTICIPATION_TURN_STEP_SKIP_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "requires_empty_hand", "schema_version", "scope", "step"];
const K35_LOSE_LIFE_8434BDB1_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K36_CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version", "subtype_or_nontoken_creature"];
const K37_DAMAGE_FIXED_SET_843C8485_EXACT_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const K38_CREATE_TOKEN_8443B8C2_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K39_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K40_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K41_RECRUIT_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K42_CREATE_TOKEN_845B40B1_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K43_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K44_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K45_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap83578de7SpecPredicate {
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
pub struct ChooseCardsApnap83578de7Spec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnap83578de7SpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnap8358f65aSpecPredicate {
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
pub struct ChooseCardsApnap8358f65aSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnap8358f65aSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2SpecConditionPredicateStatePredicate {
    pub attacking: bool,
    pub blocking: Option<Value>,
    pub counter_name: Option<Value>,
    pub enchanted: Option<Value>,
    pub entered_this_turn: bool,
    pub equipped: Option<Value>,
    pub minimum_counter_count: Option<Value>,
    pub modified: Option<Value>,
    pub monstrous: Option<Value>,
    pub tapped: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2SpecConditionPredicate {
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
    pub state_predicate: ContinuousAnthemFixedQueryV2SpecConditionPredicateStatePredicate,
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
pub struct P2B326CruelRevivalSpec {
    pub op: String,
    pub p2_b3_26_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpecSource {
    pub event: String,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpec {
    pub amount: i64,
    pub op: String,
    pub source: DamageEachOpponentSpecSource,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IncubateSpecAmount {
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
pub struct IncubateSpec {
    pub amount: IncubateSpecAmount,
    pub controller: String,
    pub op: String,
    pub repetitions: i64,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
    pub triggered_graveyard_hand_version: i64,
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
pub struct PlaceCounters83860749SpecAmount {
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
pub struct PlaceCounters83860749Spec {
    pub amount: PlaceCounters83860749SpecAmount,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpecSpec {
    pub count: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpec {
    pub card: String,
    pub op: String,
    pub player: String,
    pub spec: ConniveSpecSpec,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecCharacteristics {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Vec<String>,
    pub colors: Option<Value>,
    pub creature_subtypes: Vec<String>,
    pub keywords: Vec<String>,
    pub remove_all_abilities: bool,
    pub retain_creature_subtypes: bool,
    pub retain_types: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: ApplySourceCharacteristicsUntilEndOfTurnSpecCharacteristics,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub shared_type_return: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecModesItem {
    pub definition: Option<Value>,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: FixedChooseOneModal3968a1e11235f767V1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedChooseOneModal3968a1e11235f767V1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode1CharacteristicFormsAnyItem {
    pub subtypes_any: Option<Value>,
    pub supertypes_any: Option<Value>,
    pub types_all: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode1 {
    pub categories: Vec<String>,
    pub characteristic_forms_any: Vec<FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode1CharacteristicFormsAnyItem>,
    pub count: i64,
    pub effects: Vec<Value>,
    pub mechanics: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode2EffectsItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode2 {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub effects: Vec<FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode2EffectsItem>,
    pub mechanics: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTargetsModes {
    pub mode_1: FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode1,
    pub mode_2: FixedChooseOneModal3968a1e11235f767V1SpecTargetsModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTargets {
    pub mode_count: i64,
    pub modes: FixedChooseOneModal3968a1e11235f767V1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal3968a1e11235f767V1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<FixedChooseOneModal3968a1e11235f767V1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedChooseOneModal3968a1e11235f767V1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedChooseOneModal3968a1e11235f767V1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedChooseOneModal3968a1e11235f767V1SpecTargets,
    pub timing_permissions: FixedChooseOneModal3968a1e11235f767V1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedChooseOneModal3968a1e11235f767V1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owner_relation: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLife83a47724Spec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAlternativeCostFixedPublicV1SpecAlternativeCostCondition {
    pub basic_land_type: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAlternativeCostFixedPublicV1SpecAlternativeCostManaRequirements {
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
pub struct CastingAlternativeCostFixedPublicV1SpecAlternativeCost {
    pub ability_id: String,
    pub additional_costs: Vec<Value>,
    pub condition: CastingAlternativeCostFixedPublicV1SpecAlternativeCostCondition,
    pub cost_text: String,
    pub kind: String,
    pub line_index: i64,
    pub mana_requirements: CastingAlternativeCostFixedPublicV1SpecAlternativeCostManaRequirements,
    pub oracle_line: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAlternativeCostFixedPublicV1Spec {
    pub alternative_cost: CastingAlternativeCostFixedPublicV1SpecAlternativeCost,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw83abf1d0Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83b43abaSpecCopySpecAttachmentReference {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83b43abaSpecCopySpecException {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<Value>,
    pub add_keywords: Vec<Value>,
    pub add_subtypes: Vec<Value>,
    pub colors: Option<Value>,
    pub creature_subtypes: Option<Value>,
    pub power: Option<Value>,
    pub remove_legendary: bool,
    pub schema_version: i64,
    pub toughness: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83b43abaSpecCopySpec {
    pub attachment_kind: String,
    pub attachment_reference: CreateToken83b43abaSpecCopySpecAttachmentReference,
    pub cleanup: String,
    pub exception: CreateToken83b43abaSpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83b43abaSpec {
    pub controller: String,
    pub copy_spec: CreateToken83b43abaSpecCopySpec,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw83c0c648Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83c61083SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken83c61083Spec {
    pub characteristics: CreateToken83c61083SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatchSpecCopyBatch {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatchSpec {
    pub controller: String,
    pub copy_batch: CreateTokenBatchSpecCopyBatch,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDevourEntryV1SpecDevour {
    pub multiplier: i64,
    pub quality: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDevourEntryV1Spec {
    pub devour: ReplacementZoneDevourEntryV1SpecDevour,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedCounterSpec {
    pub form: String,
    pub from_ref: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub to_ref: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters83eb74dfSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1SpecModifierTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub mana_value_max: i64,
    pub types_any: Vec<String>,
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
pub struct PlaceCounters83f1408eSpec {
    pub amount: String,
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
pub struct AttachSpec {
    pub attachment_kind: String,
    pub op: String,
    pub source: String,
    pub target: String,
    pub targeted_equipment_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantCastCascadeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub scopes: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate {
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub power: i64,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters84122d81SpecAmount {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters84122d81Spec {
    pub amount: PlaceCounters84122d81SpecAmount,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost {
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsModesItem {
    pub bundle: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCosts {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost,
    pub modes: Vec<AbilityActivatedManaPublicQuantityV1SpecAbilityCostsModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount {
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutput {
    pub amount: AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount,
    pub colors: Vec<String>,
    pub kind: String,
    pub restriction: Option<Value>,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbility {
    pub costs: AbilityActivatedManaPublicQuantityV1SpecAbilityCosts,
    pub output: AbilityActivatedManaPublicQuantityV1SpecAbilityOutput,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1Spec {
    pub ability: AbilityActivatedManaPublicQuantityV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet842578caSpec {
    pub amount: i64,
    pub announced_allocation: bool,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ParticipationTurnStepSkipV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_empty_hand: bool,
    pub schema_version: i64,
    pub scope: String,
    pub step: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLife8434bdb1SpecAmount {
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
pub struct LoseLife8434bdb1Spec {
    pub amount: LoseLife8434bdb1SpecAmount,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub subtype_or_nontoken_creature: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet843c8485SpecFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet843c8485Spec {
    pub amount: i64,
    pub fixed_target_role_damage: DamageFixedSet843c8485SpecFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken8443b8c2SpecCharacteristics {
    pub colors: Vec<Value>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken8443b8c2Spec {
    pub characteristics: CreateToken8443b8c2SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecContinuousEffectsItem {
    pub effect_nodes: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecModesItem {
    pub definition: Option<Value>,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeEventConditionAllItem {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeEventCondition {
    pub all: Vec<FixedTypedEffectStepTriggerV1SpecRuntimeEventConditionAllItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: FixedTypedEffectStepTriggerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: FixedTypedEffectStepTriggerV1SpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedTypedEffectStepTriggerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode1EffectsItem {
    pub keywords: Option<Value>,
    pub op: String,
    pub power: i64,
    pub predicate: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode1 {
    pub effects: Vec<FixedTypedEffectStepTriggerV1SpecTargetsModesMode1EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode2EffectsItem {
    pub ability_fragments: Option<Value>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Option<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode2GroupsItem {
    pub categories: Option<Value>,
    pub count: i64,
    pub id: String,
    pub types_any: Option<Value>,
    pub zones: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode2 {
    pub effects: Vec<FixedTypedEffectStepTriggerV1SpecTargetsModesMode2EffectsItem>,
    pub groups: Vec<FixedTypedEffectStepTriggerV1SpecTargetsModesMode2GroupsItem>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode3EffectsItem {
    pub condition: Option<Value>,
    pub effects: Option<Value>,
    pub mechanic_ids: Option<Value>,
    pub op: String,
    pub player: String,
    pub prefix_mechanic_ids: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode3 {
    pub effects: Vec<FixedTypedEffectStepTriggerV1SpecTargetsModesMode3EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode4EffectsItem {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModesMode4 {
    pub effects: Vec<FixedTypedEffectStepTriggerV1SpecTargetsModesMode4EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargetsModes {
    pub mode_1: FixedTypedEffectStepTriggerV1SpecTargetsModesMode1,
    pub mode_2: FixedTypedEffectStepTriggerV1SpecTargetsModesMode2,
    pub mode_3: FixedTypedEffectStepTriggerV1SpecTargetsModesMode3,
    pub mode_4: FixedTypedEffectStepTriggerV1SpecTargetsModesMode4,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedTypedEffectStepTriggerV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTriggersItem {
    pub condition: Option<Value>,
    pub effect_nodes: Option<Value>,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<FixedTypedEffectStepTriggerV1SpecContinuousEffectsItem>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<FixedTypedEffectStepTriggerV1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectStepTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectStepTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedTypedEffectStepTriggerV1SpecTargets,
    pub timing_permissions: FixedTypedEffectStepTriggerV1SpecTimingPermissions,
    pub triggers: Vec<FixedTypedEffectStepTriggerV1SpecTriggersItem>,
    pub trust_closure: FixedTypedEffectStepTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct RecruitSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken845b40b1SpecCopySpecException {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<Value>,
    pub add_keywords: Vec<Value>,
    pub add_subtypes: Vec<Value>,
    pub colors: Option<Value>,
    pub creature_subtypes: Option<Value>,
    pub power: Option<Value>,
    pub remove_legendary: bool,
    pub schema_version: i64,
    pub toughness: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken845b40b1SpecCopySpec {
    pub cleanup: String,
    pub exception: CreateToken845b40b1SpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken845b40b1SpecQuantity {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken845b40b1Spec {
    pub controller: String,
    pub copy_spec: CreateToken845b40b1SpecCopySpec,
    pub op: String,
    pub quantity: CreateToken845b40b1SpecQuantity,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecAmountQuantityTermsItem {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Option<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecAmountQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: Option<Value>,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
    pub terms: Vec<DamageSpecAmountQuantityTermsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecAmount {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: DamageSpecAmountQuantity,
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
pub struct FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem {
    pub kind: String,
    pub options: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCosts {
    pub additional_costs: Vec<FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenanceCardProgramAdmission {
    pub material_residual_count: i64,
    pub oracle_ir_status: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: FixedPermanentAdditionalCostV1SpecRuntimeProvenanceCardProgramAdmission,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: FixedPermanentAdditionalCostV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedPermanentAdditionalCostV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: FixedPermanentAdditionalCostV1SpecCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedPermanentAdditionalCostV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedPermanentAdditionalCostV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedPermanentAdditionalCostV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedPermanentAdditionalCostV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardTargetsToOwnerHandSpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardTargetsToOwnerHandSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: ReturnGraveyardTargetsToOwnerHandSpecMaximumTargets,
    pub op: String,
}

// ---------------------------------------------------------------------------
// Strict Schema-Gated Spec Parsers (45 total)
// ---------------------------------------------------------------------------

pub fn parse_choose_cards_apnap_83578de7_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnap83578de7Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::choose_cards_apnap__83578de7: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::choose_cards_apnap__83578de7: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_CHOOSE_CARDS_APNAP_83578DE7_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::choose_cards_apnap__83578de7: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_CHOOSE_CARDS_APNAP_83578DE7_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::choose_cards_apnap__83578de7: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::choose_cards_apnap__83578de7: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::choose_cards_apnap__83578de7: {err}")))
}

pub fn parse_choose_cards_apnap_8358f65a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnap8358f65aSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::choose_cards_apnap__8358f65a: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::choose_cards_apnap__8358f65a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_CHOOSE_CARDS_APNAP_8358F65A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::choose_cards_apnap__8358f65a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_CHOOSE_CARDS_APNAP_8358F65A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::choose_cards_apnap__8358f65a: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::choose_cards_apnap__8358f65a: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::choose_cards_apnap__8358f65a: {err}")))
}

pub fn parse_continuous_anthem_fixed_query_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAnthemFixedQueryV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::continuous.anthem.fixed-query.v2: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::continuous.anthem.fixed-query.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::continuous.anthem.fixed-query.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_CONTINUOUS_ANTHEM_FIXED_QUERY_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::continuous.anthem.fixed-query.v2: missing string handler_id"))?;
    if tag_value != "continuous.anthem.fixed-query.v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::continuous.anthem.fixed-query.v2: expected handler_id continuous.anthem.fixed-query.v2, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::continuous.anthem.fixed-query.v2: {err}")))
}

pub fn parse_p2_b3_26_cruel_revival_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B326CruelRevivalSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::p2_b3_26_cruel_revival: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::p2_b3_26_cruel_revival: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_P2_B3_26_CRUEL_REVIVAL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::p2_b3_26_cruel_revival: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_P2_B3_26_CRUEL_REVIVAL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::p2_b3_26_cruel_revival: missing string op"))?;
    if tag_value != "p2_b3_26_cruel_revival" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::p2_b3_26_cruel_revival: expected op p2_b3_26_cruel_revival, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::p2_b3_26_cruel_revival: {err}")))
}

pub fn parse_damage_each_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageEachOpponentSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_each_opponent: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::damage_each_opponent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_DAMAGE_EACH_OPPONENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_each_opponent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_DAMAGE_EACH_OPPONENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::damage_each_opponent: missing string op"))?;
    if tag_value != "damage_each_opponent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_each_opponent: expected op damage_each_opponent, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::damage_each_opponent: {err}")))
}

pub fn parse_incubate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IncubateSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::incubate: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::incubate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_INCUBATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::incubate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_INCUBATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::incubate: missing string op"))?;
    if tag_value != "incubate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::incubate: expected op incubate, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::incubate: {err}")))
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::offer_optional_effect: {err}")))
}

pub fn parse_place_counters_83860749_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters83860749Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83860749: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::place_counters__83860749: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_PLACE_COUNTERS_83860749_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83860749: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_PLACE_COUNTERS_83860749_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::place_counters__83860749: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83860749: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::place_counters__83860749: {err}")))
}

pub fn parse_connive_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ConniveSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::connive: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::connive: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_CONNIVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::connive: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_CONNIVE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::connive: missing string op"))?;
    if tag_value != "connive" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::connive: expected op connive, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::connive: {err}")))
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::apply_source_characteristics_until_end_of_turn: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::apply_source_characteristics_until_end_of_turn: {err}")))
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::offer_optional_mana_payment: {err}")))
}

pub fn parse_fixed_choose_one_modal_3968a1e11235f767_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedChooseOneModal3968a1e11235f767V1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-choose-one-modal-3968a1e11235f767-v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::fixed-choose-one-modal-3968a1e11235f767-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_FIXED_CHOOSE_ONE_MODAL_3968A1E11235F767_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-choose-one-modal-3968a1e11235f767-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_FIXED_CHOOSE_ONE_MODAL_3968A1E11235F767_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::fixed-choose-one-modal-3968a1e11235f767-v1: missing string ability_id"))?;
    if tag_value != "spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-choose-one-modal-3968a1e11235f767-v1: expected ability_id spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::fixed-choose-one-modal-3968a1e11235f767-v1: {err}")))
}

pub fn parse_cast_targeted_graveyard_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::cast_targeted_graveyard_spell: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::cast_targeted_graveyard_spell: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::cast_targeted_graveyard_spell: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::cast_targeted_graveyard_spell: missing string op"))?;
    if tag_value != "cast_targeted_graveyard_spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::cast_targeted_graveyard_spell: expected op cast_targeted_graveyard_spell, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::cast_targeted_graveyard_spell: {err}")))
}

pub fn parse_lose_life_83a47724_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLife83a47724Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::lose_life__83a47724: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::lose_life__83a47724: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_LOSE_LIFE_83A47724_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::lose_life__83a47724: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_LOSE_LIFE_83A47724_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::lose_life__83a47724: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::lose_life__83a47724: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::lose_life__83a47724: {err}")))
}

pub fn parse_casting_alternative_cost_fixed_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingAlternativeCostFixedPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::casting.alternative-cost.fixed-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::casting.alternative-cost.fixed-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_CASTING_ALTERNATIVE_COST_FIXED_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::casting.alternative-cost.fixed-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_CASTING_ALTERNATIVE_COST_FIXED_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::casting.alternative-cost.fixed-public.v1: missing string handler_id"))?;
    if tag_value != "casting.alternative-cost.fixed-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::casting.alternative-cost.fixed-public.v1: expected handler_id casting.alternative-cost.fixed-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::casting.alternative-cost.fixed-public.v1: {err}")))
}

pub fn parse_draw_83abf1d0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw83abf1d0Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::draw__83abf1d0: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::draw__83abf1d0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_DRAW_83ABF1D0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::draw__83abf1d0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_DRAW_83ABF1D0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::draw__83abf1d0: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::draw__83abf1d0: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::draw__83abf1d0: {err}")))
}

pub fn parse_create_token_83b43aba_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken83b43abaSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__83b43aba: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::create_token__83b43aba: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CREATE_TOKEN_83B43ABA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__83b43aba: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CREATE_TOKEN_83B43ABA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::create_token__83b43aba: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__83b43aba: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::create_token__83b43aba: {err}")))
}

pub fn parse_draw_83c0c648_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw83c0c648Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::draw__83c0c648: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::draw__83c0c648: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_DRAW_83C0C648_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::draw__83c0c648: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_DRAW_83C0C648_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::draw__83c0c648: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::draw__83c0c648: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::draw__83c0c648: {err}")))
}

pub fn parse_create_token_83c61083_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken83c61083Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__83c61083: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::create_token__83c61083: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_CREATE_TOKEN_83C61083_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__83c61083: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_CREATE_TOKEN_83C61083_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::create_token__83c61083: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__83c61083: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::create_token__83c61083: {err}")))
}

pub fn parse_create_token_batch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenBatchSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token_batch: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::create_token_batch: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_CREATE_TOKEN_BATCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token_batch: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_CREATE_TOKEN_BATCH_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::create_token_batch: missing string op"))?;
    if tag_value != "create_token_batch" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token_batch: expected op create_token_batch, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::create_token_batch: {err}")))
}

pub fn parse_replacement_zone_devour_entry_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneDevourEntryV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::replacement.zone.devour-entry.v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::replacement.zone.devour-entry.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_REPLACEMENT_ZONE_DEVOUR_ENTRY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::replacement.zone.devour-entry.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_REPLACEMENT_ZONE_DEVOUR_ENTRY_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::replacement.zone.devour-entry.v1: missing string handler_id"))?;
    if tag_value != "replacement.zone.devour-entry.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::replacement.zone.devour-entry.v1: expected handler_id replacement.zone.devour-entry.v1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::replacement.zone.devour-entry.v1: {err}")))
}

pub fn parse_move_fixed_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveFixedCounterSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::move_fixed_counter: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::move_fixed_counter: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_MOVE_FIXED_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::move_fixed_counter: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_MOVE_FIXED_COUNTER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::move_fixed_counter: missing string op"))?;
    if tag_value != "move_fixed_counter" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::move_fixed_counter: expected op move_fixed_counter, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::move_fixed_counter: {err}")))
}

pub fn parse_place_counters_83eb74df_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters83eb74dfSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83eb74df: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::place_counters__83eb74df: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_PLACE_COUNTERS_83EB74DF_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83eb74df: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_PLACE_COUNTERS_83EB74DF_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::place_counters__83eb74df: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83eb74df: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::place_counters__83eb74df: {err}")))
}

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::modification.cast-cost.targeted-fixed.v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::modification.cast-cost.targeted-fixed.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::modification.cast-cost.targeted-fixed.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::modification.cast-cost.targeted-fixed.v1: missing string handler_id"))?;
    if tag_value != "modification.cast-cost.targeted-fixed.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::modification.cast-cost.targeted-fixed.v1: expected handler_id modification.cast-cost.targeted-fixed.v1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::modification.cast-cost.targeted-fixed.v1: {err}")))
}

pub fn parse_place_counters_83f1408e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters83f1408eSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83f1408e: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::place_counters__83f1408e: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_PLACE_COUNTERS_83F1408E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83f1408e: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_PLACE_COUNTERS_83F1408E_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::place_counters__83f1408e: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__83f1408e: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::place_counters__83f1408e: {err}")))
}

pub fn parse_scry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScrySpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::scry: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::scry: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_SCRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::scry: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_SCRY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::scry: missing string op"))?;
    if tag_value != "scry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::scry: expected op scry, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::scry: {err}")))
}

pub fn parse_attach_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttachSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::attach: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::attach: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_ATTACH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::attach: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_ATTACH_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::attach: missing string op"))?;
    if tag_value != "attach" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::attach: expected op attach, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::attach: {err}")))
}

pub fn parse_grant_cast_cascade_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantCastCascadeSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::grant_cast_cascade: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::grant_cast_cascade: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_GRANT_CAST_CASCADE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::grant_cast_cascade: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_GRANT_CAST_CASCADE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::grant_cast_cascade: missing string op"))?;
    if tag_value != "grant_cast_cascade" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::grant_cast_cascade: expected op grant_cast_cascade, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::grant_cast_cascade: {err}")))
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::modify_all_matching_permanents_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::modify_all_matching_permanents_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::modify_all_matching_permanents_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::modify_all_matching_permanents_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::modify_all_matching_permanents_until_end_of_turn: expected op modify_all_matching_permanents_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::modify_all_matching_permanents_until_end_of_turn: {err}")))
}

pub fn parse_place_counters_84122d81_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters84122d81Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__84122d81: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::place_counters__84122d81: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_PLACE_COUNTERS_84122D81_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__84122d81: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_PLACE_COUNTERS_84122D81_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::place_counters__84122d81: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters__84122d81: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::place_counters__84122d81: {err}")))
}

pub fn parse_ability_activated_mana_public_quantity_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::ability.activated.mana.public-quantity.v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::ability.activated.mana.public-quantity.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::ability.activated.mana.public-quantity.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::ability.activated.mana.public-quantity.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.public-quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::ability.activated.mana.public-quantity.v1: expected handler_id ability.activated.mana.public-quantity.v1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::ability.activated.mana.public-quantity.v1: {err}")))
}

pub fn parse_damage_fixed_set_842578ca_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSet842578caSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_fixed_set__842578ca: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::damage_fixed_set__842578ca: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_DAMAGE_FIXED_SET_842578CA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_fixed_set__842578ca: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_DAMAGE_FIXED_SET_842578CA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::damage_fixed_set__842578ca: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_fixed_set__842578ca: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::damage_fixed_set__842578ca: {err}")))
}

pub fn parse_place_counters_on_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters_on_targets: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::place_counters_on_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters_on_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::place_counters_on_targets: missing string op"))?;
    if tag_value != "place_counters_on_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::place_counters_on_targets: expected op place_counters_on_targets, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::place_counters_on_targets: {err}")))
}

pub fn parse_participation_turn_step_skip_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ParticipationTurnStepSkipV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::participation.turn-step.skip.v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::participation.turn-step.skip.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_PARTICIPATION_TURN_STEP_SKIP_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::participation.turn-step.skip.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_PARTICIPATION_TURN_STEP_SKIP_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::participation.turn-step.skip.v1: missing string handler_id"))?;
    if tag_value != "participation.turn-step.skip.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::participation.turn-step.skip.v1: expected handler_id participation.turn-step.skip.v1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::participation.turn-step.skip.v1: {err}")))
}

pub fn parse_lose_life_8434bdb1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLife8434bdb1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::lose_life__8434bdb1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::lose_life__8434bdb1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_LOSE_LIFE_8434BDB1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::lose_life__8434bdb1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_LOSE_LIFE_8434BDB1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::lose_life__8434bdb1: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::lose_life__8434bdb1: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::lose_life__8434bdb1: {err}")))
}

pub fn parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::continuous.characteristics.cross-zone-chosen-creature-type.v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::continuous.characteristics.cross-zone-chosen-creature-type.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::continuous.characteristics.cross-zone-chosen-creature-type.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_CONTINUOUS_CHARACTERISTICS_CROSS_ZONE_CHOSEN_CREATURE_TYPE_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::continuous.characteristics.cross-zone-chosen-creature-type.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.cross-zone-chosen-creature-type.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::continuous.characteristics.cross-zone-chosen-creature-type.v1: expected handler_id continuous.characteristics.cross-zone-chosen-creature-type.v1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::continuous.characteristics.cross-zone-chosen-creature-type.v1: {err}")))
}

pub fn parse_damage_fixed_set_843c8485_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSet843c8485Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_fixed_set__843c8485: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::damage_fixed_set__843c8485: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_DAMAGE_FIXED_SET_843C8485_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_fixed_set__843c8485: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_DAMAGE_FIXED_SET_843C8485_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::damage_fixed_set__843c8485: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage_fixed_set__843c8485: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::damage_fixed_set__843c8485: {err}")))
}

pub fn parse_create_token_8443b8c2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken8443b8c2Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__8443b8c2: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::create_token__8443b8c2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_CREATE_TOKEN_8443B8C2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__8443b8c2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_CREATE_TOKEN_8443B8C2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::create_token__8443b8c2: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__8443b8c2: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::create_token__8443b8c2: {err}")))
}

pub fn parse_fixed_typed_effect_step_trigger_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedTypedEffectStepTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-typed-effect-step-trigger-v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::fixed-typed-effect-step-trigger-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-typed-effect-step-trigger-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::fixed-typed-effect-step-trigger-v1: missing string ability_id"))?;
    if tag_value != "trigger:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-typed-effect-step-trigger-v1: expected ability_id trigger:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::fixed-typed-effect-step-trigger-v1: {err}")))
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::return_permanent_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::return_permanent_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::return_permanent_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::return_permanent_targets_to_owner_hand: missing string op"))?;
    if tag_value != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::return_permanent_targets_to_owner_hand: expected op return_permanent_targets_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::return_permanent_targets_to_owner_hand: {err}")))
}

pub fn parse_recruit_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RecruitSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::recruit: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::recruit: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_RECRUIT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::recruit: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_RECRUIT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::recruit: missing string op"))?;
    if tag_value != "recruit" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::recruit: expected op recruit, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::recruit: {err}")))
}

pub fn parse_create_token_845b40b1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken845b40b1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__845b40b1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::create_token__845b40b1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_CREATE_TOKEN_845B40B1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__845b40b1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_CREATE_TOKEN_845B40B1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::create_token__845b40b1: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::create_token__845b40b1: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::create_token__845b40b1: {err}")))
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::damage: {err}")))
}

pub fn parse_fixed_permanent_additional_cost_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedPermanentAdditionalCostV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-permanent-additional-cost-v1: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::fixed-permanent-additional-cost-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-permanent-additional-cost-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::fixed-permanent-additional-cost-v1: missing string ability_id"))?;
    if tag_value != "spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::fixed-permanent-additional-cost-v1: expected ability_id spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::fixed-permanent-additional-cost-v1: {err}")))
}

pub fn parse_return_graveyard_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::return_graveyard_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_27::return_graveyard_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::return_graveyard_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_RETURN_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_27::return_graveyard_targets_to_owner_hand: missing string op"))?;
    if tag_value != "return_graveyard_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::return_graveyard_targets_to_owner_hand: expected op return_graveyard_targets_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("w8_bulk_2_9_27::return_graveyard_targets_to_owner_hand: {err}")))
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2927Spec {
    ChooseCardsApnap83578de7(ChooseCardsApnap83578de7Spec),
    ChooseCardsApnap8358f65a(ChooseCardsApnap8358f65aSpec),
    ContinuousAnthemFixedQueryV2(ContinuousAnthemFixedQueryV2Spec),
    P2B326CruelRevival(P2B326CruelRevivalSpec),
    DamageEachOpponent(DamageEachOpponentSpec),
    Incubate(IncubateSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    PlaceCounters83860749(PlaceCounters83860749Spec),
    Connive(ConniveSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    FixedChooseOneModal3968a1e11235f767V1(FixedChooseOneModal3968a1e11235f767V1Spec),
    CastTargetedGraveyardSpell(CastTargetedGraveyardSpellSpec),
    LoseLife83a47724(LoseLife83a47724Spec),
    CastingAlternativeCostFixedPublicV1(CastingAlternativeCostFixedPublicV1Spec),
    Draw83abf1d0(Draw83abf1d0Spec),
    CreateToken83b43aba(CreateToken83b43abaSpec),
    Draw83c0c648(Draw83c0c648Spec),
    CreateToken83c61083(CreateToken83c61083Spec),
    CreateTokenBatch(CreateTokenBatchSpec),
    ReplacementZoneDevourEntryV1(ReplacementZoneDevourEntryV1Spec),
    MoveFixedCounter(MoveFixedCounterSpec),
    PlaceCounters83eb74df(PlaceCounters83eb74dfSpec),
    ModificationCastCostTargetedFixedV1(ModificationCastCostTargetedFixedV1Spec),
    PlaceCounters83f1408e(PlaceCounters83f1408eSpec),
    Scry(ScrySpec),
    Attach(AttachSpec),
    GrantCastCascade(GrantCastCascadeSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    PlaceCounters84122d81(PlaceCounters84122d81Spec),
    AbilityActivatedManaPublicQuantityV1(AbilityActivatedManaPublicQuantityV1Spec),
    DamageFixedSet842578ca(DamageFixedSet842578caSpec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    ParticipationTurnStepSkipV1(ParticipationTurnStepSkipV1Spec),
    LoseLife8434bdb1(LoseLife8434bdb1Spec),
    ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1(ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1Spec),
    DamageFixedSet843c8485(DamageFixedSet843c8485Spec),
    CreateToken8443b8c2(CreateToken8443b8c2Spec),
    FixedTypedEffectStepTriggerV1(FixedTypedEffectStepTriggerV1Spec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    Recruit(RecruitSpec),
    CreateToken845b40b1(CreateToken845b40b1Spec),
    Damage(DamageSpec),
    FixedPermanentAdditionalCostV1(FixedPermanentAdditionalCostV1Spec),
    ReturnGraveyardTargetsToOwnerHand(ReturnGraveyardTargetsToOwnerHandSpec),
}

pub fn dispatch_w8_bulk_2_9_27(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2927Spec>> {
    if schema_version < MIN_W8_BULK_2_9_27_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_27::{key}: requires schema_version >= {MIN_W8_BULK_2_9_27_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "choose_cards_apnap__83578de7" => W8Bulk2927Spec::ChooseCardsApnap83578de7(parse_choose_cards_apnap_83578de7_spec(schema_version, value)?),
        "choose_cards_apnap__8358f65a" => W8Bulk2927Spec::ChooseCardsApnap8358f65a(parse_choose_cards_apnap_8358f65a_spec(schema_version, value)?),
        "continuous.anthem.fixed-query.v2" => W8Bulk2927Spec::ContinuousAnthemFixedQueryV2(parse_continuous_anthem_fixed_query_v2_spec(schema_version, value)?),
        "p2_b3_26_cruel_revival" => W8Bulk2927Spec::P2B326CruelRevival(parse_p2_b3_26_cruel_revival_spec(schema_version, value)?),
        "damage_each_opponent" => W8Bulk2927Spec::DamageEachOpponent(parse_damage_each_opponent_spec(schema_version, value)?),
        "incubate" => W8Bulk2927Spec::Incubate(parse_incubate_spec(schema_version, value)?),
        "offer_optional_effect" => W8Bulk2927Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?),
        "place_counters__83860749" => W8Bulk2927Spec::PlaceCounters83860749(parse_place_counters_83860749_spec(schema_version, value)?),
        "connive" => W8Bulk2927Spec::Connive(parse_connive_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2927Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2927Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "fixed-choose-one-modal-3968a1e11235f767-v1" => W8Bulk2927Spec::FixedChooseOneModal3968a1e11235f767V1(parse_fixed_choose_one_modal_3968a1e11235f767_v1_spec(schema_version, value)?),
        "cast_targeted_graveyard_spell" => W8Bulk2927Spec::CastTargetedGraveyardSpell(parse_cast_targeted_graveyard_spell_spec(schema_version, value)?),
        "lose_life__83a47724" => W8Bulk2927Spec::LoseLife83a47724(parse_lose_life_83a47724_spec(schema_version, value)?),
        "casting.alternative-cost.fixed-public.v1" => W8Bulk2927Spec::CastingAlternativeCostFixedPublicV1(parse_casting_alternative_cost_fixed_public_v1_spec(schema_version, value)?),
        "draw__83abf1d0" => W8Bulk2927Spec::Draw83abf1d0(parse_draw_83abf1d0_spec(schema_version, value)?),
        "create_token__83b43aba" => W8Bulk2927Spec::CreateToken83b43aba(parse_create_token_83b43aba_spec(schema_version, value)?),
        "draw__83c0c648" => W8Bulk2927Spec::Draw83c0c648(parse_draw_83c0c648_spec(schema_version, value)?),
        "create_token__83c61083" => W8Bulk2927Spec::CreateToken83c61083(parse_create_token_83c61083_spec(schema_version, value)?),
        "create_token_batch" => W8Bulk2927Spec::CreateTokenBatch(parse_create_token_batch_spec(schema_version, value)?),
        "replacement.zone.devour-entry.v1" => W8Bulk2927Spec::ReplacementZoneDevourEntryV1(parse_replacement_zone_devour_entry_v1_spec(schema_version, value)?),
        "move_fixed_counter" => W8Bulk2927Spec::MoveFixedCounter(parse_move_fixed_counter_spec(schema_version, value)?),
        "place_counters__83eb74df" => W8Bulk2927Spec::PlaceCounters83eb74df(parse_place_counters_83eb74df_spec(schema_version, value)?),
        "modification.cast-cost.targeted-fixed.v1" => W8Bulk2927Spec::ModificationCastCostTargetedFixedV1(parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version, value)?),
        "place_counters__83f1408e" => W8Bulk2927Spec::PlaceCounters83f1408e(parse_place_counters_83f1408e_spec(schema_version, value)?),
        "scry" => W8Bulk2927Spec::Scry(parse_scry_spec(schema_version, value)?),
        "attach" => W8Bulk2927Spec::Attach(parse_attach_spec(schema_version, value)?),
        "grant_cast_cascade" => W8Bulk2927Spec::GrantCastCascade(parse_grant_cast_cascade_spec(schema_version, value)?),
        "modify_all_matching_permanents_until_end_of_turn" => W8Bulk2927Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, value)?),
        "place_counters__84122d81" => W8Bulk2927Spec::PlaceCounters84122d81(parse_place_counters_84122d81_spec(schema_version, value)?),
        "ability.activated.mana.public-quantity.v1" => W8Bulk2927Spec::AbilityActivatedManaPublicQuantityV1(parse_ability_activated_mana_public_quantity_v1_spec(schema_version, value)?),
        "damage_fixed_set__842578ca" => W8Bulk2927Spec::DamageFixedSet842578ca(parse_damage_fixed_set_842578ca_spec(schema_version, value)?),
        "place_counters_on_targets" => W8Bulk2927Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, value)?),
        "participation.turn-step.skip.v1" => W8Bulk2927Spec::ParticipationTurnStepSkipV1(parse_participation_turn_step_skip_v1_spec(schema_version, value)?),
        "lose_life__8434bdb1" => W8Bulk2927Spec::LoseLife8434bdb1(parse_lose_life_8434bdb1_spec(schema_version, value)?),
        "continuous.characteristics.cross-zone-chosen-creature-type.v1" => W8Bulk2927Spec::ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1(parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(schema_version, value)?),
        "damage_fixed_set__843c8485" => W8Bulk2927Spec::DamageFixedSet843c8485(parse_damage_fixed_set_843c8485_spec(schema_version, value)?),
        "create_token__8443b8c2" => W8Bulk2927Spec::CreateToken8443b8c2(parse_create_token_8443b8c2_spec(schema_version, value)?),
        "fixed-typed-effect-step-trigger-v1" => W8Bulk2927Spec::FixedTypedEffectStepTriggerV1(parse_fixed_typed_effect_step_trigger_v1_spec(schema_version, value)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2927Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, value)?),
        "recruit" => W8Bulk2927Spec::Recruit(parse_recruit_spec(schema_version, value)?),
        "create_token__845b40b1" => W8Bulk2927Spec::CreateToken845b40b1(parse_create_token_845b40b1_spec(schema_version, value)?),
        "damage" => W8Bulk2927Spec::Damage(parse_damage_spec(schema_version, value)?),
        "fixed-permanent-additional-cost-v1" => W8Bulk2927Spec::FixedPermanentAdditionalCostV1(parse_fixed_permanent_additional_cost_v1_spec(schema_version, value)?),
        "return_graveyard_targets_to_owner_hand" => W8Bulk2927Spec::ReturnGraveyardTargetsToOwnerHand(parse_return_graveyard_targets_to_owner_hand_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded corpus JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n1 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.target\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}");
        let s1 = parse_choose_cards_apnap_83578de7_spec(6, &n1).expect("choose_cards_apnap__83578de7");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "choose_cards_apnap__83578de7", &n1).expect("dispatch"), Some(W8Bulk2927Spec::ChooseCardsApnap83578de7(ref d)) if d == &s1));
        let n2 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.target\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"prompt\": \"Choose the required permanent(s) to sacrifice.\", \"then\": \"sacrifice\", \"zone\": \"battlefield\"}");
        let s2 = parse_choose_cards_apnap_8358f65a_spec(6, &n2).expect("choose_cards_apnap__8358f65a");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "choose_cards_apnap__8358f65a", &n2).expect("dispatch"), Some(W8Bulk2927Spec::ChooseCardsApnap8358f65a(ref d)) if d == &s2));
        let n3 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"attacking\": true, \"blocking\": null, \"counter_name\": null, \"enchanted\": null, \"entered_this_turn\": false, \"equipped\": null, \"minimum_counter_count\": null, \"modified\": null, \"monstrous\": null, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.anthem.fixed-query.v2\", \"modifier\": {\"power\": 1, \"toughness\": 0}, \"schema_version\": 2}");
        let s3 = parse_continuous_anthem_fixed_query_v2_spec(6, &n3).expect("continuous.anthem.fixed-query.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "continuous.anthem.fixed-query.v2", &n3).expect("dispatch"), Some(W8Bulk2927Spec::ContinuousAnthemFixedQueryV2(ref d)) if d == &s3));
        let n4 = sample_payload("{\"op\": \"p2_b3_26_cruel_revival\", \"p2_b3_26_version\": 1}");
        let s4 = parse_p2_b3_26_cruel_revival_spec(6, &n4).expect("p2_b3_26_cruel_revival");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "p2_b3_26_cruel_revival", &n4).expect("dispatch"), Some(W8Bulk2927Spec::P2B326CruelRevival(ref d)) if d == &s4));
        let n5 = sample_payload("{\"amount\": 1, \"op\": \"damage_each_opponent\", \"source\": {\"event\": \"permanent.tap\", \"kind\": \"event_damage_source\", \"schema_version\": 1}}");
        let s5 = parse_damage_each_opponent_spec(6, &n5).expect("damage_each_opponent");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "damage_each_opponent", &n5).expect("dispatch"), Some(W8Bulk2927Spec::DamageEachOpponent(ref d)) if d == &s5));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = sample_payload("{\"amount\": {\"binding_id\": \"front:front:n2:scalar:x:04c7168cb4a244c7b5aef4bb\", \"characteristic\": \"mana_value\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_cast_spell_mana_value\", \"schema_version\": 8}, \"controller\": \"$controller\", \"op\": \"incubate\", \"repetitions\": 1, \"schema_version\": 1, \"source\": \"$source\"}");
        let s6 = parse_incubate_spec(6, &n6).expect("incubate");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "incubate", &n6).expect("dispatch"), Some(W8Bulk2927Spec::Incubate(ref d)) if d == &s6));
        let n7 = sample_payload("{\"effects\": [{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s7 = parse_offer_optional_effect_spec(6, &n7).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "offer_optional_effect", &n7).expect("dispatch"), Some(W8Bulk2927Spec::OfferOptionalEffect(ref d)) if d == &s7));
        let n8 = sample_payload("{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s8 = parse_place_counters_83860749_spec(6, &n8).expect("place_counters__83860749");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "place_counters__83860749", &n8).expect("dispatch"), Some(W8Bulk2927Spec::PlaceCounters83860749(ref d)) if d == &s8));
        let n9 = sample_payload("{\"card\": \"$source\", \"op\": \"connive\", \"player\": \"$source.connive_controller\", \"spec\": {\"count\": 1, \"schema_version\": 1}}");
        let s9 = parse_connive_spec(6, &n9).expect("connive");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "connive", &n9).expect("dispatch"), Some(W8Bulk2927Spec::Connive(ref d)) if d == &s9));
        let n10 = sample_payload("{\"card\": \"$target.0\", \"characteristics\": {\"base_power\": 4, \"base_toughness\": 4, \"card_types\": [\"Creature\"], \"colors\": null, \"creature_subtypes\": [\"Elemental\"], \"keywords\": [\"Haste\"], \"remove_all_abilities\": false, \"retain_creature_subtypes\": true, \"retain_types\": true, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}");
        let s10 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n10).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "apply_source_characteristics_until_end_of_turn", &n10).expect("dispatch"), Some(W8Bulk2927Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"player\": \"$controller\", \"schema_version\": 1, \"shared_type_return\": \"$target.0\"}");
        let s11 = parse_offer_optional_mana_payment_spec(6, &n11).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "offer_optional_mana_payment", &n11).expect("dispatch"), Some(W8Bulk2927Spec::OfferOptionalManaPayment(ref d)) if d == &s11));
        let n12 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"choice.modal.fixed_one\", \"counter.producer.fixed_effect\", \"permanent.return.owner_hand\", \"permanent.untap.effect\", \"resolution.effect_program.bound_references\", \"resolution.effect_program.closed_components\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Light the Way\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"categories\": [\"permanent\"], \"characteristic_forms_any\": [{\"subtypes_any\": [], \"supertypes_any\": [], \"types_all\": [\"creature\"]}, {\"subtypes_any\": [\"vehicle\"], \"supertypes_any\": [], \"types_all\": []}], \"count\": 1, \"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, {\"card\": \"$target.0\", \"op\": \"untap\"}], \"mechanics\": [\"closed-effect-program\", \"bound-effect-program\", \"cr-122-counters\", \"cr-115-targets\", \"tap-and-untap\"], \"zones\": [\"battlefield\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"effects\": [{\"card\": \"$target.0\", \"op\": \"bounce\"}], \"mechanics\": [\"return-to-owner-hand\", \"cr-115-targets\"], \"zones\": [\"battlefield\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-choose-one-modal-spell\", \"closed-effect-program\", \"bound-effect-program\", \"cr-122-counters\", \"cr-115-targets\", \"tap-and-untap\", \"return-to-owner-hand\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"58e76b4137dc89e81dcccdf7cecac55ca7e881d6157831884524b69bdfc3256e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"9598878490f421e5e1fb1c8cd9172387c917133499a77311a44a0d0ddedfedd6\", \"source_oracle_hash\": \"cf6554ef2cde07a473bcb84cf9c4f4bcdae8104301dbd53b734d0a6df33adef6\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 134, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-choose-one-modal-3968a1e11235f767-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-choose-one-modal-3968a1e11235f767-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"83917116-d2d8-4701-a79f-af17486706ae:spell:front\", \"source_span\": {\"end\": 134, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"mode_count\": 1, \"modes\": {\"mode_1\": {\"categories\": [\"permanent\"], \"characteristic_forms_any\": [{\"subtypes_any\": [], \"supertypes_any\": [], \"types_all\": [\"creature\"]}, {\"subtypes_any\": [\"vehicle\"], \"supertypes_any\": [], \"types_all\": []}], \"count\": 1, \"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, {\"card\": \"$target.0\", \"op\": \"untap\"}], \"mechanics\": [\"closed-effect-program\", \"bound-effect-program\", \"cr-122-counters\", \"cr-115-targets\", \"tap-and-untap\"], \"zones\": [\"battlefield\"]}, \"mode_2\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"effects\": [{\"card\": \"$target.0\", \"op\": \"bounce\"}], \"mechanics\": [\"return-to-owner-hand\", \"cr-115-targets\"], \"zones\": [\"battlefield\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"58e76b4137dc89e81dcccdf7cecac55ca7e881d6157831884524b69bdfc3256e\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_one\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_effect\", \"permanent.return.owner_hand\", \"permanent.untap.effect\", \"resolution.effect_program.bound_references\", \"resolution.effect_program.closed_components\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_one\", \"counter.producer.fixed_effect\", \"permanent.return.owner_hand\", \"permanent.untap.effect\", \"resolution.effect_program.bound_references\", \"resolution.effect_program.closed_components\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s12 = parse_fixed_choose_one_modal_3968a1e11235f767_v1_spec(6, &n12).expect("fixed-choose-one-modal-3968a1e11235f767-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "fixed-choose-one-modal-3968a1e11235f767-v1", &n12).expect("dispatch"), Some(W8Bulk2927Spec::FixedChooseOneModal3968a1e11235f767V1(ref d)) if d == &s12));
        let n13 = sample_payload("{\"card\": \"$target.0\", \"exile_on_graveyard\": true, \"op\": \"cast_targeted_graveyard_spell\", \"owner_relation\": \"opponent\", \"player\": \"$controller\"}");
        let s13 = parse_cast_targeted_graveyard_spell_spec(6, &n13).expect("cast_targeted_graveyard_spell");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "cast_targeted_graveyard_spell", &n13).expect("dispatch"), Some(W8Bulk2927Spec::CastTargetedGraveyardSpell(ref d)) if d == &s13));
        let n14 = sample_payload("{\"amount\": 1, \"op\": \"lose_life\", \"player\": \"$controller\"}");
        let s14 = parse_lose_life_83a47724_spec(6, &n14).expect("lose_life__83a47724");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "lose_life__83a47724", &n14).expect("dispatch"), Some(W8Bulk2927Spec::LoseLife83a47724(ref d)) if d == &s14));
        let n15 = sample_payload("{\"alternative_cost\": {\"ability_id\": \"ab1\", \"additional_costs\": [], \"condition\": {\"basic_land_type\": null, \"kind\": \"damaged_by_two_creatures\", \"schema_version\": 6}, \"cost_text\": \"{R}\", \"kind\": \"plain\", \"line_index\": 0, \"mana_requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 1, \"U\": 0, \"W\": 0}, \"oracle_line\": \"If you've been dealt damage by two or more creatures this turn, you may pay {R} rather than pay this spell's mana cost.\", \"schema_version\": 1}, \"event\": \"cast.cost\", \"handler_id\": \"casting.alternative-cost.fixed-public.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s15 = parse_casting_alternative_cost_fixed_public_v1_spec(6, &n15).expect("casting.alternative-cost.fixed-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "casting.alternative-cost.fixed-public.v1", &n15).expect("dispatch"), Some(W8Bulk2927Spec::CastingAlternativeCostFixedPublicV1(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s16 = parse_draw_83abf1d0_spec(6, &n16).expect("draw__83abf1d0");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "draw__83abf1d0", &n16).expect("dispatch"), Some(W8Bulk2927Spec::Draw83abf1d0(ref d)) if d == &s16));
        let n17 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"attachment_kind\": \"equipped\", \"attachment_reference\": {\"kind\": \"source_attachment\", \"relation\": \"equipped_object\", \"required_card_type\": \"creature\", \"schema_version\": 2}, \"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": true, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"source_attachment\", \"schema_version\": 7, \"temporary_keywords\": [\"Haste\"]}, \"op\": \"create_token\", \"quantity\": 1}");
        let s17 = parse_create_token_83b43aba_spec(6, &n17).expect("create_token__83b43aba");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "create_token__83b43aba", &n17).expect("dispatch"), Some(W8Bulk2927Spec::CreateToken83b43aba(ref d)) if d == &s17));
        let n18 = sample_payload("{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s18 = parse_draw_83c0c648_spec(6, &n18).expect("draw__83c0c648");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "draw__83c0c648", &n18).expect("dispatch"), Some(W8Bulk2927Spec::Draw83c0c648(ref d)) if d == &s18));
        let n19 = sample_payload("{\"characteristics\": {\"colors\": [\"G\"], \"literal_token_name_version\": 1, \"power\": \"3\", \"toughness\": \"3\", \"type_line\": \"Token Land Creature \u{2014} Forest Tentacle\"}, \"controller\": \"$controller\", \"name\": \"Forest Tentacle Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s19 = parse_create_token_83c61083_spec(6, &n19).expect("create_token__83c61083");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "create_token__83c61083", &n19).expect("dispatch"), Some(W8Bulk2927Spec::CreateToken83c61083(ref d)) if d == &s19));
        let n20 = sample_payload("{\"controller\": \"$controller\", \"copy_batch\": {\"kind\": \"announced_hasty_copies\", \"schema_version\": 3}, \"op\": \"create_token_batch\"}");
        let s20 = parse_create_token_batch_spec(6, &n20).expect("create_token_batch");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "create_token_batch", &n20).expect("dispatch"), Some(W8Bulk2927Spec::CreateTokenBatch(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"devour\": {\"multiplier\": 2, \"quality\": \"creature\", \"schema_version\": 1}, \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.devour-entry.v1\", \"schema_version\": 1}");
        let s21 = parse_replacement_zone_devour_entry_v1_spec(6, &n21).expect("replacement.zone.devour-entry.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "replacement.zone.devour-entry.v1", &n21).expect("dispatch"), Some(W8Bulk2927Spec::ReplacementZoneDevourEntryV1(ref d)) if d == &s21));
        let n22 = sample_payload("{\"form\": \"chosen_controlled_permanent_quantities\", \"from_ref\": \"$target.0\", \"op\": \"move_fixed_counter\", \"player\": \"$controller\", \"schema_version\": 4, \"to_ref\": \"$target.1\"}");
        let s22 = parse_move_fixed_counter_spec(6, &n22).expect("move_fixed_counter");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "move_fixed_counter", &n22).expect("dispatch"), Some(W8Bulk2927Spec::MoveFixedCounter(ref d)) if d == &s22));
        let n23 = sample_payload("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s23 = parse_place_counters_83eb74df_spec(6, &n23).expect("place_counters__83eb74df");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "place_counters__83eb74df", &n23).expect("dispatch"), Some(W8Bulk2927Spec::PlaceCounters83eb74df(ref d)) if d == &s23));
        let n24 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.targeted-fixed.v1\", \"modifier\": {\"generic\": -2, \"schema_version\": 2, \"subject\": \"spell_target\", \"target_schema\": {\"categories\": [\"card\"], \"count\": 1, \"mana_value_max\": 3, \"types_any\": [\"creature\"], \"zones\": [\"graveyard\"]}}, \"schema_version\": 1}");
        let s24 = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &n24).expect("modification.cast-cost.targeted-fixed.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "modification.cast-cost.targeted-fixed.v1", &n24).expect("dispatch"), Some(W8Bulk2927Spec::ModificationCastCostTargetedFixedV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"amount\": \"$context.count\", \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s25 = parse_place_counters_83f1408e_spec(6, &n25).expect("place_counters__83f1408e");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "place_counters__83f1408e", &n25).expect("dispatch"), Some(W8Bulk2927Spec::PlaceCounters83f1408e(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"count\": 1, \"op\": \"scry\", \"player\": \"$controller\"}");
        let s26 = parse_scry_spec(6, &n26).expect("scry");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "scry", &n26).expect("dispatch"), Some(W8Bulk2927Spec::Scry(ref d)) if d == &s26));
        let n27 = sample_payload("{\"attachment_kind\": \"equipment\", \"op\": \"attach\", \"source\": \"$target_group.target_0\", \"target\": \"$target_group.target_1\", \"targeted_equipment_version\": 1}");
        let s27 = parse_attach_spec(6, &n27).expect("attach");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "attach", &n27).expect("dispatch"), Some(W8Bulk2927Spec::Attach(ref d)) if d == &s27));
        let n28 = sample_payload("{\"op\": \"grant_cast_cascade\", \"player\": \"$controller\", \"schema_version\": 1, \"scopes\": [\"instant\", \"sorcery\"]}");
        let s28 = parse_grant_cast_cascade_spec(6, &n28).expect("grant_cast_cascade");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "grant_cast_cascade", &n28).expect("dispatch"), Some(W8Bulk2927Spec::GrantCastCascade(ref d)) if d == &s28));
        let n29 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": -2, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": -2}");
        let s29 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n29).expect("modify_all_matching_permanents_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "modify_all_matching_permanents_until_end_of_turn", &n29).expect("dispatch"), Some(W8Bulk2927Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(ref d)) if d == &s29));
        let n30 = sample_payload("{\"amount\": {\"kind\": \"existing_named_counter_count\", \"schema_version\": 1}, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s30 = parse_place_counters_84122d81_spec(6, &n30).expect("place_counters__84122d81");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "place_counters__84122d81", &n30).expect("dispatch"), Some(W8Bulk2927Spec::PlaceCounters84122d81(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"ability\": {\"costs\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add an amount of {G} equal to this creature's power.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add an amount of {G} equal to this creature's power.\", \"sacrifice_source\": false, \"tap_source\": true}, \"output\": {\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"colors\": [\"G\"], \"kind\": \"public_quantity_mana\", \"restriction\": null, \"schema_version\": 1, \"selection\": \"fixed\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}");
        let s31 = parse_ability_activated_mana_public_quantity_v1_spec(6, &n31).expect("ability.activated.mana.public-quantity.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "ability.activated.mana.public-quantity.v1", &n31).expect("dispatch"), Some(W8Bulk2927Spec::AbilityActivatedManaPublicQuantityV1(ref d)) if d == &s31));
        let n32 = sample_payload("{\"amount\": 4, \"announced_allocation\": true, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s32 = parse_damage_fixed_set_842578ca_spec(6, &n32).expect("damage_fixed_set__842578ca");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "damage_fixed_set__842578ca", &n32).expect("dispatch"), Some(W8Bulk2927Spec::DamageFixedSet842578ca(ref d)) if d == &s32));
        let n33 = sample_payload("{\"amount\": 1, \"cards\": \"$targets\", \"counter\": \"+1/+1\", \"maximum_targets\": 2, \"op\": \"place_counters_on_targets\", \"source\": \"$source\"}");
        let s33 = parse_place_counters_on_targets_spec(6, &n33).expect("place_counters_on_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "place_counters_on_targets", &n33).expect("dispatch"), Some(W8Bulk2927Spec::PlaceCountersOnTargets(ref d)) if d == &s33));
        let n34 = sample_payload("{\"event\": \"turn.step.skip\", \"handler_id\": \"participation.turn-step.skip.v1\", \"requires_empty_hand\": false, \"schema_version\": 1, \"scope\": \"all_players\", \"step\": \"upkeep\"}");
        let s34 = parse_participation_turn_step_skip_v1_spec(6, &n34).expect("participation.turn-step.skip.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "participation.turn-step.skip.v1", &n34).expect("dispatch"), Some(W8Bulk2927Spec::ParticipationTurnStepSkipV1(ref d)) if d == &s34));
        let n35 = sample_payload("{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"lose_life\", \"player\": \"$controller\"}");
        let s35 = parse_lose_life_8434bdb1_spec(6, &n35).expect("lose_life__8434bdb1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "lose_life__8434bdb1", &n35).expect("dispatch"), Some(W8Bulk2927Spec::LoseLife8434bdb1(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.cross-zone-chosen-creature-type.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1, \"subtype_or_nontoken_creature\": \"sliver\"}");
        let s36 = parse_continuous_characteristics_cross_zone_chosen_creature_type_v1_spec(6, &n36).expect("continuous.characteristics.cross-zone-chosen-creature-type.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "continuous.characteristics.cross-zone-chosen-creature-type.v1", &n36).expect("dispatch"), Some(W8Bulk2927Spec::ContinuousCharacteristicsCrossZoneChosenCreatureTypeV1(ref d)) if d == &s36));
        let n37 = sample_payload("{\"amount\": 8, \"fixed_target_role_damage\": {\"amounts\": [6, 2], \"maximums\": [1, 1], \"minimums\": [1, 0], \"schema_version\": 1}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s37 = parse_damage_fixed_set_843c8485_spec(6, &n37).expect("damage_fixed_set__843c8485");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "damage_fixed_set__843c8485", &n37).expect("dispatch"), Some(W8Bulk2927Spec::DamageFixedSet843c8485(ref d)) if d == &s37));
        let n38 = sample_payload("{\"characteristics\": {\"colors\": [], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Spirit\"}, \"controller\": \"$controller\", \"name\": \"Spirit Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s38 = parse_create_token_8443b8c2_spec(6, &n38).expect("create_token__8443b8c2");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "create_token__8443b8c2", &n38).expect("dispatch"), Some(W8Bulk2927Spec::CreateToken8443b8c2(ref d)) if d == &s38));
        let n39 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"combat.damage.assignment.trample\", \"condition.creature.fixed_numeric_exists\", \"continuous.ability.temporary_land_mana_grant\", \"continuous.ability.temporary_quoted_grant\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"life.change.effect\", \"mana.activated.fixed_output\", \"resolution.effect.public_condition\", \"target.revalidate_resolution\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\", \"zone.draw.library_to_hand\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Glorious Sunrise \u{2014} At the beginning of combat on your turn, choose one \u{2014}\\n\u{2022} Creatures you control get +1/+1 and gain trample until end of turn.\\n\u{2022} Target land gains \\\"{T}: Add {G}{G}{G}\\\" until end of turn.\\n\u{2022} Draw a card if you control a creature with power 3 or greater.\\n\u{2022} You gain 3 life.\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"keywords\": [\"Trample\"], \"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 1, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 1}], \"groups\": [], \"mechanics\": [\"cr-611-continuous-effects\", \"trample\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n3\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {G}{G}{G}.\", \"fixed_mana_outputs\": [{\"G\": 3}], \"mana\": {}, \"mana_ability\": true, \"schema_version\": 1, \"semantic_key\": \"844c1024-db80-4287-9770-3b10e53d0fc8:ability:granted:front:n3\", \"sorcery_speed\": false, \"tap_source\": true}}], \"card\": \"$target.0\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"land\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"temporary-quoted-ability-grant\", \"cr-611-continuous-effects\", \"cr-115-targets\"]}, \"mode_id\": \"mode_2\"}, {\"definition\": {\"effects\": [{\"condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"controller_creature_numeric_exists\", \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"commander\": null, \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [], \"known_to_actor\": null, \"minimum_color_count\": null, \"numeric_characteristic\": {\"characteristic\": \"power\", \"comparison\": \"at_least\", \"value\": 3}, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"quantity\": null, \"schema_version\": 5}, \"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"mechanic_ids\": [\"cr-121-drawing-a-card\"], \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"prefix_mechanic_ids\": []}], \"groups\": [], \"mechanics\": [\"fixed-resolution-public-condition\", \"cr-121-drawing-a-card\"]}, \"mode_id\": \"mode_3\"}, {\"definition\": {\"effects\": [{\"delta\": 3, \"op\": \"life\", \"player\": \"$controller\"}], \"groups\": [], \"mechanics\": [\"cr-119-life\"]}, \"mode_id\": \"mode_4\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"fixed-nonrepeating-modal\", \"cr-611-continuous-effects\", \"trample\", \"temporary-quoted-ability-grant\", \"cr-115-targets\", \"fixed-resolution-public-condition\", \"cr-121-drawing-a-card\", \"cr-119-life\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"player\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"step\", \"op\": \"eq\", \"value\": \"beginning_combat\"}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"ac4ea6f3e12938ea9c40b7d9892c86703836cd20ae588a8b8dbb1ba79f45d6de\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"a4b4cb8e6032254d0efed4d3aaaa5a32f123e97d8b4fd9efd05bc67cd4086d03\", \"source_oracle_hash\": \"ea84b3e0f799775d38417efb6a3df202123280d2a101a429316be1b7e441e460\", \"source_rulings_hash\": \"55c6e9af404b31f9666d3969ba6ba1edde6e7be7b07c9bab5b20c2969de5e3f8\", \"source_span\": {\"end\": 267, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-step-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-step-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"844c1024-db80-4287-9770-3b10e53d0fc8:trigger:front:n1\", \"source_span\": {\"end\": 267, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"keywords\": [\"Trample\"], \"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 1, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 1}], \"groups\": [], \"mechanics\": [\"cr-611-continuous-effects\", \"trample\"]}, \"mode_2\": {\"effects\": [{\"ability_fragments\": [{\"kind\": \"granted_activated\", \"value\": {\"ability_id\": \"ability:granted:front:n3\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {G}{G}{G}.\", \"fixed_mana_outputs\": [{\"G\": 3}], \"mana\": {}, \"mana_ability\": true, \"schema_version\": 1, \"semantic_key\": \"844c1024-db80-4287-9770-3b10e53d0fc8:ability:granted:front:n3\", \"sorcery_speed\": false, \"tap_source\": true}}], \"card\": \"$target.0\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"land\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"temporary-quoted-ability-grant\", \"cr-611-continuous-effects\", \"cr-115-targets\"]}, \"mode_3\": {\"effects\": [{\"condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"controller_creature_numeric_exists\", \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"commander\": null, \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [], \"known_to_actor\": null, \"minimum_color_count\": null, \"numeric_characteristic\": {\"characteristic\": \"power\", \"comparison\": \"at_least\", \"value\": 3}, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"quantity\": null, \"schema_version\": 5}, \"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"mechanic_ids\": [\"cr-121-drawing-a-card\"], \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"prefix_mechanic_ids\": []}], \"groups\": [], \"mechanics\": [\"fixed-resolution-public-condition\", \"cr-121-drawing-a-card\"]}, \"mode_4\": {\"effects\": [{\"delta\": 3, \"op\": \"life\", \"player\": \"$controller\"}], \"groups\": [], \"mechanics\": [\"cr-119-life\"]}}}, \"timing_permissions\": {\"event\": \"step.begin\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"player\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"step\", \"op\": \"eq\", \"value\": \"beginning_combat\"}]}, \"effect_nodes\": [], \"event\": \"step.begin\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"ac4ea6f3e12938ea9c40b7d9892c86703836cd20ae588a8b8dbb1ba79f45d6de\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\", \"condition.creature.fixed_numeric_exists\", \"continuous.ability.temporary_land_mana_grant\", \"continuous.ability.temporary_quoted_grant\", \"continuous.characteristics.fixed_public_state\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"life.change.effect\", \"mana.activated.fixed_output\", \"resolution.effect.public_condition\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\", \"zone.draw.library_to_hand\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"combat.damage.assignment.trample\", \"condition.creature.fixed_numeric_exists\", \"continuous.ability.temporary_land_mana_grant\", \"continuous.ability.temporary_quoted_grant\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"life.change.effect\", \"mana.activated.fixed_output\", \"resolution.effect.public_condition\", \"target.revalidate_resolution\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\", \"zone.draw.library_to_hand\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s39 = parse_fixed_typed_effect_step_trigger_v1_spec(6, &n39).expect("fixed-typed-effect-step-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "fixed-typed-effect-step-trigger-v1", &n39).expect("dispatch"), Some(W8Bulk2927Spec::FixedTypedEffectStepTriggerV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 1, \"op\": \"return_permanent_targets_to_owner_hand\"}");
        let s40 = parse_return_permanent_targets_to_owner_hand_spec(6, &n40).expect("return_permanent_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "return_permanent_targets_to_owner_hand", &n40).expect("dispatch"), Some(W8Bulk2927Spec::ReturnPermanentTargetsToOwnerHand(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"op\": \"recruit\", \"player\": \"$controller\", \"version\": 1}");
        let s41 = parse_recruit_spec(6, &n41).expect("recruit");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "recruit", &n41).expect("dispatch"), Some(W8Bulk2927Spec::Recruit(ref d)) if d == &s41));
        let n42 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"target\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": {\"kind\": \"target_token_squirrel_copy_count\", \"schema_version\": 1}}");
        let s42 = parse_create_token_845b40b1_spec(6, &n42).expect("create_token__845b40b1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "create_token__845b40b1", &n42).expect("dispatch"), Some(W8Bulk2927Spec::CreateToken845b40b1(ref d)) if d == &s42));
        let n43 = sample_payload("{\"amount\": {\"binding_id\": \"front:front:n1:x:2dcf999b1ac8aaa444798b45\", \"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": null, \"reduction\": \"sum_quantities\", \"schema_version\": 3, \"scope\": \"controller_zone\", \"terms\": [{\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"food\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}]}, \"schema_version\": 2}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s43 = parse_damage_spec(6, &n43).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "damage", &n43).expect("dispatch"), Some(W8Bulk2927Spec::Damage(ref d)) if d == &s43));
        let n44 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_behold\", \"casting.additional_cost.fixed_reveal\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"additional_costs\": [{\"kind\": \"alternative_additional_cost\", \"options\": [{\"kind\": \"behold\", \"schema_version\": 1, \"subtype\": \"kithkin\"}, {\"kind\": \"fixed_mana_payment\", \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 1}], \"schema_version\": 1}]}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Kinsbaile Aspirant\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-permanent-additional-cost-declaration\", \"cr-601-casting-spells\"], \"destination\": \"battlefield\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"88697dc734dc68a5043fae3d1b77e082ba3b55152000fc68f53b0cb9789960eb\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_program_admission\": {\"material_residual_count\": 0, \"oracle_ir_status\": \"exact\", \"schema_version\": 1}, \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"4a5bb4330a54eee6c947032738ed8f2638423d304b57826b98fc91c50cfb650e\", \"source_oracle_hash\": \"a563dcd33028b97218c02a39888d3c86b1b428a6d75a294e432f1d3c5221a800\", \"source_rulings_hash\": \"71568e567bba91862eb5be1035e25bda8865943981a3b550dcb68d83762ed3b1\", \"source_span\": {\"end\": 163, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-permanent-additional-cost-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-permanent-additional-cost-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"845d80ee-1cd5-437a-90a5-40dcc657d3aa:spell:front\", \"source_span\": {\"end\": 163, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"88697dc734dc68a5043fae3d1b77e082ba3b55152000fc68f53b0cb9789960eb\", \"profile\": \"commander_review\", \"reachable\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_behold\", \"casting.additional_cost.fixed_reveal\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.fixed_behold\", \"casting.additional_cost.fixed_reveal\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s44 = parse_fixed_permanent_additional_cost_v1_spec(6, &n44).expect("fixed-permanent-additional-cost-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "fixed-permanent-additional-cost-v1", &n44).expect("dispatch"), Some(W8Bulk2927Spec::FixedPermanentAdditionalCostV1(ref d)) if d == &s44));
        let n45 = sample_payload("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"return_graveyard_targets_to_owner_hand\"}");
        let s45 = parse_return_graveyard_targets_to_owner_hand_spec(6, &n45).expect("return_graveyard_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_27(6, "return_graveyard_targets_to_owner_hand", &n45).expect("dispatch"), Some(W8Bulk2927Spec::ReturnGraveyardTargetsToOwnerHand(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.target\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}");
        assert!(parse_choose_cards_apnap_83578de7_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_27(5, "choose_cards_apnap__83578de7", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_choose_cards_apnap_83578de7_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("actor");
        assert!(parse_choose_cards_apnap_83578de7_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_choose_cards_apnap_83578de7_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_27(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
